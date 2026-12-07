"""Serve Robinet and keep Zhihu and DeepSeek credentials on the server."""
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener

from flask import Flask, abort, g, jsonify, redirect, request, session
from local.agent import (AgentError, LiveProvider, NoRedirect, build_plan, fetch_document,
                         make_messages, select_document_urls, split_claims, validate_output)

WEB = Path(__file__).resolve().parents[1] / 'web'
FIXTURES = json.loads((WEB / 'fixtures.json').read_text())
CALLBACK = '/auth/zhihu/callback'


def upstream(url, data=None, headers=None):
    req = Request(url, data=data, headers=headers or {})
    try:
        with build_opener(NoRedirect()).open(req, timeout=65) as response:
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError()
            obj = json.loads(raw)
            if not isinstance(obj, dict):
                raise ValueError()
            return obj
    except Exception:
        raise AgentError('上游服务未返回可用结果，请检查服务端凭据及额度。') from None


def assess(claims, plan, cfg):
    sources = [dict(e, retrieval_kind='dated_official_snapshot') for e in FIXTURES['evidence']
               if e['family'] in plan['families']]
    searches = []
    if cfg.get('ZHIHU_ACCESS_SECRET'):
        provider = LiveProvider(cfg['ZHIHU_ACCESS_SECRET'])
        for q in plan['queries']:
            searches.append(provider.search(q['group'], q['query']))
    trace = [{'stage':'search','message':f'完成 {len(searches)} 次实时搜索。'}]
    for i, src in enumerate(select_document_urls(searches, sources, claims[0]['target_scope']), 1):
        try:
            doc = fetch_document(src['url'], plan['queries'][0]['query'])
            doc.update(id=f'LIVE{i}', family=next((e['family'] for e in sources if e['url']==src['url']),claims[0]['family']),
                       retrieval_kind='live_official_document')
            if src.get('scope'):
                doc['scope'] = src['scope']
            sources.append(doc)
            trace.append({'stage':'evidence','message':'已读取 '+src['url']})
        except Exception:
            trace.append({'stage':'evidence','message':'正文读取失败，保留有日期的快照。'})
    payload = {'model':cfg.get('DEEPSEEK_MODEL') or 'deepseek-flash','stream':False,'max_tokens':4096,
               'messages':make_messages(claims,sources),'response_format':{'type':'json_object'}}
    reply = upstream('https://api.deepseek.com/chat/completions', json.dumps(payload).encode(),
                     {'Authorization':'Bearer '+cfg['DEEPSEEK_API_KEY'],'Content-Type':'application/json'})
    try:
        raw = reply['choices'][0]['message']['content']
    except (IndexError, KeyError, TypeError):
        raise AgentError('模型响应缺少文本。') from None
    checked = validate_output(raw, claims, sources)
    trace.append({'stage':'validate','message':f"引用校验通过 {len(checked['suggestions'])} 条。"})
    return dict(claims=claims,evidence=sources,model_assessment=checked,searches=searches,trace=trace)


def zhihu_tutorials(query, secret):
    """Return a small, attributed preview of Zhihu's search results."""
    provider = LiveProvider(secret)
    path = '/api/v1/content/zhihu_search?' + urlencode({'Query':query,'Count':5})
    reply = provider._business('zhihu_search', path)
    if reply.get('Code') != 0 or not isinstance(reply.get('Data'), dict):
        raise AgentError('知乎搜索失败，请稍后重试。')
    items = reply['Data'].get('Items')
    if not isinstance(items, list):
        raise AgentError('知乎搜索返回的数据格式不符合预期。')
    results = []
    for item in items[:5]:
        if not isinstance(item, dict):
            continue
        url, title, excerpt = item.get('Url'), item.get('Title'), item.get('ContentText')
        if not all(isinstance(v, str) for v in (url, title, excerpt)):
            continue
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or parsed.hostname not in ('www.zhihu.com','zhuanlan.zhihu.com','zhihu.com') or parsed.username or parsed.password or parsed.port not in (None,443):
            continue
        results.append({'title':title[:200], 'excerpt':excerpt[:1800], 'url':url,
                        'author':str(item.get('AuthorName') or '')[:100],
                        'published_at':item.get('EditTime') if type(item.get('EditTime')) is int else None})
    return results


def create_app(config=None):
    app = Flask(__name__, static_folder=str(WEB), static_url_path='')
    app.config.update({k:v for k,v in os.environ.items() if k.startswith(('ROBINET_','DEEPSEEK_','ZHIHU_'))})
    app.config.update(config or {})
    cfg = app.config
    app.secret_key = cfg.get('ROBINET_SESSION_SECRET')
    if not app.secret_key or len(app.secret_key)<32:
        raise ValueError('请设置至少 32 字符的 ROBINET_SESSION_SECRET')
    cfg.update(SESSION_COOKIE_SECURE=True,SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE='Lax',MAX_CONTENT_LENGTH=100000)
    db_path = Path(cfg.get('ROBINET_DB','instance/robinet.sqlite3')).resolve()
    if db_path.is_relative_to(WEB):
        raise ValueError('统计数据库必须存放在公开目录以外')
    db_path.parent.mkdir(parents=True,exist_ok=True)
    search_lock = threading.Lock()

    def db():
        if 'db' not in g:
            g.db = sqlite3.connect(db_path, timeout=30)
        return g.db

    @app.teardown_appcontext
    def close(_):
        if 'db' in g:
            g.db.close()

    with app.app_context(), db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS totals(day TEXT PRIMARY KEY, pv INTEGER DEFAULT 0, calls INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS visitors(day TEXT, user TEXT, PRIMARY KEY(day,user));
        CREATE TABLE IF NOT EXISTS authenticated_visitors(day TEXT, visitor TEXT, PRIMARY KEY(day,visitor));
        CREATE TABLE IF NOT EXISTS search_cache(query TEXT PRIMARY KEY, result TEXT NOT NULL, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS oauth_pending(state_hash TEXT PRIMARY KEY, expires INTEGER NOT NULL);
        """)
        if 'searches' not in {row[1] for row in conn.execute('PRAGMA table_info(totals)')}:
            conn.execute('ALTER TABLE totals ADD COLUMN searches INTEGER NOT NULL DEFAULT 0')

    uri = cfg.get('ZHIHU_OAUTH_REDIRECT_URI','')
    try:
        parts = urlsplit(uri)
        valid_uri = (parts.scheme == 'https' and bool(parts.hostname) and parts.path == CALLBACK
                     and not parts.query and not parts.fragment and not parts.username and not parts.password
                     and parts.port in (None,443))
    except ValueError:
        valid_uri = False
    oauth = bool(cfg.get('ZHIHU_OAUTH_APP_ID') and cfg.get('ZHIHU_OAUTH_APP_KEY') and valid_uri)

    def logged_in():
        return bool(session.get('zhihu_authorized') and session.get('zhihu_expires',0) > time.time())

    @app.after_request
    def privacy(resp):
        resp.headers['Referrer-Policy'] = 'no-referrer'
        if request.path == '/' or request.path.startswith(('/api/','/auth/')):
            resp.headers['Cache-Control'] = 'no-store'
        return resp

    @app.get('/index.html')
    def index_alias():
        return '', 302, {'Location':'/'}

    @app.get('/')
    def home():
        visitor = session.setdefault('visitor', secrets.token_urlsafe(24))
        with db() as conn:
            conn.execute("INSERT INTO totals(day,pv) VALUES(date('now','+8 hours'),1) ON CONFLICT(day) DO UPDATE SET pv=pv+1")
            conn.execute("INSERT OR IGNORE INTO visitors VALUES(date('now','+8 hours'),?)",(visitor,))
            if logged_in():
                conn.execute("INSERT OR IGNORE INTO authenticated_visitors VALUES(date('now','+8 hours'),?)",(visitor,))
        return (WEB/'index.html').read_text().replace('<head>','<head><meta name="robinet-service" content="1">',1)

    @app.get('/api/session')
    def status():
        return jsonify(search=bool(cfg.get('ZHIHU_ACCESS_SECRET')), model=bool(cfg.get('DEEPSEEK_API_KEY')),
                       login=oauth, user=logged_in(),
                       csrf=session.setdefault('csrf',secrets.token_urlsafe(32)))

    @app.get('/auth/zhihu')
    def zhihu_login():
        if not oauth:
            abort(503)
        state = secrets.token_urlsafe(32)
        session['oauth_state'] = state
        session['oauth_started'] = int(time.time())
        sharecode = request.args.get('sharecode','')
        if re.fullmatch(r'[A-Za-z0-9_-]{1,64}',sharecode):
            session['oauth_sharecode'] = sharecode
        else:
            session.pop('oauth_sharecode',None)
        with db() as conn:
            conn.execute('DELETE FROM oauth_pending WHERE expires<=?',(int(time.time()),))
            conn.execute('INSERT INTO oauth_pending VALUES(?,?)',
                         (hashlib.sha256(state.encode()).hexdigest(),int(time.time())+600))
        return redirect('https://openapi.zhihu.com/authorize?'+urlencode({
            'redirect_uri':uri,'app_id':cfg['ZHIHU_OAUTH_APP_ID'],
            'response_type':'code','state':state}))

    @app.get(CALLBACK)
    def zhihu_callback():
        if not oauth:
            abort(503)
        expected = session.pop('oauth_state',None)
        started = session.pop('oauth_started',0)
        returned = request.args.get('state','')
        code = request.args.get('authorization_code') or request.args.get('code')
        if (not isinstance(expected,str) or not isinstance(started,int) or
                time.time()-started > 600 or not returned or
                not secrets.compare_digest(expected,returned) or not code or len(code)>2048):
            abort(400)
        with db() as conn:
            if not conn.execute('DELETE FROM oauth_pending WHERE state_hash=? AND expires>?',
                                (hashlib.sha256(expected.encode()).hexdigest(),int(time.time()))).rowcount:
                abort(400)
        token = upstream('https://openapi.zhihu.com/access_token',urlencode({
            'app_id':cfg['ZHIHU_OAUTH_APP_ID'],'app_key':cfg['ZHIHU_OAUTH_APP_KEY'],
            'grant_type':'authorization_code','redirect_uri':uri,'code':code}).encode(),
            {'Content-Type':'application/x-www-form-urlencoded'})
        if not isinstance(token.get('access_token'),str) or not token['access_token']:
            abort(502)
        expires_in = token.get('expires_in')
        if type(expires_in) is not int or expires_in <= 0:
            abort(502)
        visitor = session.get('visitor') or secrets.token_urlsafe(24)
        sharecode = session.get('oauth_sharecode')
        session.clear()
        session.update(visitor=visitor,zhihu_authorized=True,
                       zhihu_expires=time.time()+min(expires_in,86400))
        return redirect('/?'+urlencode({'sharecode':sharecode}) if sharecode else '/')

    def csrf():
        if not session.get('csrf') or request.headers.get('X-Robinet-CSRF') != session['csrf']:
            abort(403)

    @app.post('/api/logout')
    def logout():
        csrf()
        visitor = session.get('visitor')
        session.clear()
        if visitor:
            session['visitor'] = visitor
        return '',204

    @app.errorhandler(AgentError)
    def failed(exc):
        return jsonify(error=exc.code),502

    @app.post('/api/tutorials/search')
    def search_tutorials():
        csrf()
        secret = cfg.get('ZHIHU_ACCESS_SECRET')
        if not secret:
            abort(503)
        body = request.get_json(silent=True)
        if not isinstance(body,dict) or not isinstance(body.get('query'),str):
            abort(400)
        query = ' '.join(body['query'].split())
        if not 2 <= len(query) <= 120:
            return jsonify(error='请输入 2 至 120 字的技术主题。'),400
        cache_key = hashlib.sha256(query.casefold().encode()).hexdigest()
        with search_lock:
            with db() as conn:
                cached = conn.execute('SELECT result FROM search_cache WHERE query=? AND expires>unixepoch()',(cache_key,)).fetchone()
                if cached:
                    return jsonify(results=json.loads(cached[0]), cached=True)
                conn.execute("INSERT OR IGNORE INTO totals(day) VALUES(date('now','+8 hours'))")
                if not conn.execute("UPDATE totals SET searches=searches+1 WHERE day=date('now','+8 hours') AND searches<?",
                                    (int(cfg.get('ROBINET_DAILY_SEARCHES',20)),)).rowcount:
                    return jsonify(error='今日搜索次数已用完，请使用现有样例。'),429
            results = zhihu_tutorials(query, secret)
            with db() as conn:
                conn.execute('INSERT OR REPLACE INTO search_cache VALUES(?,?,unixepoch()+900)',
                             (cache_key,json.dumps(results,ensure_ascii=False)))
            return jsonify(results=results,cached=False)

    @app.post('/api/assess')
    def model():
        csrf()
        if not cfg.get('DEEPSEEK_API_KEY'):
            abort(503)
        body = request.get_json(silent=True)
        if not isinstance(body,dict) or not all(isinstance(body.get(k,''),str) and len(body.get(k,''))<=500 for k in ('target','original')):
            abort(400)
        try:
            claims,total = split_claims(body.get('text'),body.get('target',''),body.get('original',''))
        except AgentError:
            abort(400)
        plan = build_plan(claims,body.get('target',''))
        if total>24 or not plan['families']:
            return jsonify(error='请按支持的主题输入，每批最多 24 条。'),400
        with db() as conn:
            conn.execute("INSERT OR IGNORE INTO totals(day) VALUES(date('now','+8 hours'))")
            if not conn.execute("UPDATE totals SET calls=calls+1 WHERE day=date('now','+8 hours') AND calls<?",
                                (int(cfg.get('ROBINET_DAILY_CALLS',20)),)).rowcount:
                return jsonify(error='今日实时任务预算已用完。'),429
        return jsonify(assess(claims,plan,cfg))
    return app
