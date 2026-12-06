"""Serve the same-origin Robinet UI, OAuth callback and bounded DeepSeek checks."""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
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
    def db():
        if 'db' not in g:
            g.db=sqlite3.connect(db_path)
        return g.db
    @app.teardown_appcontext
    def close(_):
        if 'db' in g:g.db.close()
    with app.app_context(), db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS totals(day TEXT PRIMARY KEY, pv INTEGER DEFAULT 0, calls INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS visitors(day TEXT, user TEXT, PRIMARY KEY(day,user));
        CREATE TABLE IF NOT EXISTS pending(state TEXT PRIMARY KEY, expires INTEGER);
        """)
    uri = cfg.get('ZHIHU_OAUTH_REDIRECT_URI','')
    parts = urlsplit(uri)
    oauth = bool(cfg.get('ZHIHU_OAUTH_APP_ID') and cfg.get('ZHIHU_OAUTH_APP_KEY') and parts.scheme=='https' and parts.netloc and parts.path==CALLBACK and not parts.query and not parts.fragment)
    def identity():
        return session.get('user') if session.get('expires',0)>time.time() else None
    @app.after_request
    def privacy(resp):
        resp.headers['Referrer-Policy']='no-referrer'
        if request.path=='/' or request.path.startswith(('/api/','/auth/')):
            resp.headers['Cache-Control']='no-store'
        return resp
    @app.get('/index.html')
    def index_alias():
        return redirect('/')
    @app.get('/')
    def home():
        if request.method=='GET':
            with db() as c:
                c.execute("INSERT INTO totals(day,pv) VALUES(date('now','+8 hours'),1) ON CONFLICT(day) DO UPDATE SET pv=pv+1")
                if identity():c.execute("INSERT OR IGNORE INTO visitors VALUES(date('now','+8 hours'),?)",(identity(),))
        return (WEB/'index.html').read_text().replace('<head>','<head><meta name="robinet-service" content="1">',1)
    @app.get('/api/session')
    def status():
        return jsonify(login=oauth,user=bool(identity()),model=bool(cfg.get('DEEPSEEK_API_KEY')),csrf=session.setdefault('csrf',secrets.token_urlsafe(32)))
    @app.get('/auth/zhihu')
    def login():
        if not oauth:abort(503)
        state=secrets.token_urlsafe(32); session['state']=state
        with db() as c:
            c.execute('DELETE FROM pending WHERE expires<=?',(int(time.time()),))
            c.execute('INSERT INTO pending VALUES(?,?)',(state,int(time.time())+600))
        return redirect('https://openapi.zhihu.com/authorize?'+urlencode(dict(app_id=cfg['ZHIHU_OAUTH_APP_ID'],redirect_uri=uri,response_type='code',state=state)))
    @app.get(CALLBACK)
    def callback():
        state=session.pop('state',''); code=request.args.get('authorization_code') or request.args.get('code')
        if not oauth or not code or not state or not secrets.compare_digest(state.encode(),request.args.get('state','').encode()):abort(400)
        with db() as c:
            if not c.execute('DELETE FROM pending WHERE state=? AND expires>?',(state,int(time.time()))).rowcount:abort(400)
        token=upstream('https://openapi.zhihu.com/access_token',urlencode(dict(code=code,grant_type='authorization_code',redirect_uri=uri,app_id=cfg['ZHIHU_OAUTH_APP_ID'],app_key=cfg['ZHIHU_OAUTH_APP_KEY'])).encode())
        if not isinstance(token.get('access_token'),str) or not token['access_token']:abort(502)
        user=upstream('https://openapi.zhihu.com/user',headers={'Authorization':'Bearer '+token['access_token']})
        if not user.get('uid'):abort(502)
        session.clear()
        session['user']=hmac.new(app.secret_key.encode(),str(user['uid']).encode(),hashlib.sha256).hexdigest()
        session['expires']=time.time()+min(int(token.get('expires_in',3600)),86400)
        return redirect('/')
    def csrf():
        if not session.get('csrf') or request.headers.get('X-Robinet-CSRF')!=session['csrf']:abort(403)
    @app.post('/api/logout')
    def logout():
        csrf();session.clear();return '',204
    @app.errorhandler(AgentError)
    def failed(exc):
        return jsonify(error=exc.code),502
    @app.post('/api/assess')
    def model():
        csrf()
        if not identity():abort(401)
        if not cfg.get('DEEPSEEK_API_KEY'):abort(503)
        body=request.get_json()
        if not isinstance(body,dict) or not all(isinstance(body.get(k,''),str) and len(body.get(k,''))<=500 for k in ('target','original')):abort(400)
        try:claims,total=split_claims(body.get('text'),body.get('target',''),body.get('original',''))
        except AgentError:abort(400)
        plan=build_plan(claims,body.get('target',''))
        if total>24 or not plan['families']:return jsonify(error='请按支持的主题输入，每批最多 24 条。'),400
        with db() as c:
            c.execute("INSERT OR IGNORE INTO totals(day) VALUES(date('now','+8 hours'))")
            if not c.execute("UPDATE totals SET calls=calls+1 WHERE day=date('now','+8 hours') AND calls<?",(int(cfg.get('ROBINET_DAILY_CALLS',1)),)).rowcount:
                return jsonify(error='今日实时任务预算已用完。'),429
        return jsonify(assess(claims,plan,cfg))
    return app
