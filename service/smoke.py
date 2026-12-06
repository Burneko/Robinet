"""Run exactly one DeepSeek assessment with an explicit terminal invocation."""
import getpass
import os
from local.agent import build_plan, split_claims
from service.app import assess

if __name__ == '__main__':
    claims,_=split_claims('只要包含 version 字段，现代 Docker Compose 就拒绝执行文件。','现代 Docker Compose')
    config=dict(os.environ)
    if not config.get('DEEPSEEK_API_KEY'):
        config['DEEPSEEK_API_KEY']=getpass.getpass('DeepSeek API Key（隐藏输入）: ')
    if not config['DEEPSEEK_API_KEY']:raise SystemExit('缺少密钥，未调用接口。')
    result=assess(claims,build_plan(claims,claims[0]['target_scope']),config)
    assessment=result['model_assessment']
    for item in result['trace']:print(item['message'])
    print('结构有效:',assessment['structure_valid'],'校验问题:',assessment['issues'])
    raise SystemExit(0 if assessment['suggestions'] else 1)
