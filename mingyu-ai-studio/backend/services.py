"""Explicit, user-initiated integrations. Credentials stay on the API service."""
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from urllib.parse import urlparse,quote
from pathlib import Path
from fastapi import HTTPException
from automation import projects
from agents import team


class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def request(url,data=None,headers=None,limit=2_000_000,raw=False,timeout=15):
    req=urllib.request.Request(url,json.dumps(data).encode() if data is not None else None,
                               {'Content-Type':'application/json',**(headers or {})})
    try:
        with urllib.request.build_opener(Direct).open(req,timeout=timeout) as res:
            value=res.read(limit+1)
            if len(value)>limit:
                raise HTTPException(400,'응답 크기 제한을 초과했습니다.')
            return value.decode() if raw else json.loads(value)
    except urllib.error.HTTPError as exc:
        raise HTTPException(400,f'외부 서비스 응답 {exc.code} · 주소, 인증 및 권한을 확인하세요.')
    except (OSError,ValueError):
        raise HTTPException(502,'서비스에 연결할 수 없거나 응답을 읽을 수 없습니다.')


def import_skill(url):
    link=urlparse(url)
    parts=link.path.strip('/').split('/')
    if (link.scheme!='https' or link.hostname not in ('github.com','raw.githubusercontent.com')
            or any(not re.fullmatch(r'[\w.-]+',x) or x in ('.','..') for x in parts)):
        raise HTTPException(400,'GitHub의 공개 SKILL.md 파일 주소를 입력하세요.')
    if link.hostname=='github.com' and parts[2:3] in (['blob'],['tree']):
        parts.pop(2)
    if parts[-1]!='SKILL.md':
        parts.append('SKILL.md')
    if len(parts)<4:
        raise HTTPException(400,'브랜치와 SKILL.md 경로를 포함하세요.')
    return dict(name=parts[-2],text=request('https://raw.githubusercontent.com/'+quote('/'.join(parts)),raw=True,limit=60000))


def metrics():
    result=dict(github=bool(os.getenv('STUDIO_GITHUB_TOKEN')),notion=bool(os.getenv('STUDIO_NOTION_TOKEN')),loaded=[])
    try:
        info={line.split(':')[0]:int(line.split()[1]) for line in Path('/proc/meminfo').read_text().splitlines()}
        result['ram']=[round((info['MemTotal']-info['MemAvailable'])/1048576,1),round(info['MemTotal']/1048576,1)]
        result['gpu']=subprocess.check_output(['nvidia-smi','--query-gpu=name,utilization.gpu,memory.used,memory.total','--format=csv,noheader,nounits'],timeout=3,text=True).strip().splitlines()
    except (ValueError,OSError,subprocess.SubprocessError,KeyError):
        pass
    try:
        result['loaded']=[m['name'] for m in request(team.BASE+'ps')['models']]
    except (HTTPException,KeyError):
        pass
    return result


def publish(job,body):
    if not body.get('confirm'):
        raise HTTPException(400,'전송할 내용을 먼저 확인하세요.')
    if body.get('service')=='notion':
        page=body.get('target','').replace('-','')
        token=os.getenv('STUDIO_NOTION_TOKEN')
        text=body.get('text','').strip()
        if not token or not re.fullmatch('[a-fA-F0-9]{32}',page) or not 0<len(text)<=40000:
            raise HTTPException(400,'Notion 토큰, 상위 페이지 ID 및 본문을 확인하세요.')
        def rich(value):
            return [dict(type='text',text=dict(content=value[i:i+1000])) for i in range(0,len(value),1000)]
        data=dict(parent=dict(page_id=page),properties=dict(title=dict(title=rich(body.get('title','Studio')[:100]))),
                  children=[dict(object='block',type='paragraph',paragraph=dict(rich_text=rich(text)))])
        return request('https://api.notion.com/v1/pages',data,{'Authorization':'Bearer '+token,'Notion-Version':'2022-06-28'})['url']
    if body.get('service')!='github':
        raise HTTPException(400,'외부 서비스를 선택하세요.')
    repo=body.get('target','')
    token=os.getenv('STUDIO_GITHUB_TOKEN')
    if not token or not re.fullmatch(r'[\w-]+/[\w.-]+',repo) or job['state']!='적용 완료':
        raise HTTPException(400,'GitHub 토큰과 owner/repo를 확인하세요. 저장 완료된 파일만 전송합니다.')
    prefix=body.get('prefix','').strip('/')
    if prefix and not re.fullmatch(r'[\w-]+(?:/[\w-]+)*',prefix):
        raise HTTPException(400,'원격 폴더 경로를 확인하세요.')
    def gh(path,payload=None):
        return request('https://api.github.com/repos/'+repo+path,payload,{'Authorization':'Bearer '+token})
    base=gh('')['default_branch']
    original=gh('/commits/'+quote(base,safe=''))
    entries=[]
    import hashlib
    for record in job['records']:
        t=record['target']
        path=(prefix+'/' if prefix else '')+t['file']
        _,raw,_,_=projects.load(t)
        backup=Path(record['backup']).read_bytes()
        try:
            remote=gh('/contents/'+quote(path)+'?ref='+original['sha'])
        except HTTPException as exc:
            if not t.get('create') or '404' not in exc.detail:
                raise
        else:
            if t.get('create') or remote.get('sha')!=hashlib.sha1(b'blob '+str(len(backup)).encode()+b'\0'+backup).hexdigest():
                raise HTTPException(409,'원격 원본이 다릅니다 · '+path)
        if hashlib.sha256(raw).hexdigest()!=t['version']:
            raise HTTPException(409,'파일 변경 감지')
        entries.append(dict(path=path,mode='100644',type='blob',content=raw.decode()))
    tree=gh('/git/trees',dict(base_tree=original['commit']['tree']['sha'],tree=entries))
    title=body.get('title','Studio')[:100]
    commit=gh('/git/commits',dict(message=title,tree=tree['sha'],parents=[original['sha']]))
    branch='studio/'+job['id'][:12]
    gh('/git/refs',dict(ref='refs/heads/'+branch,sha=commit['sha']))
    try:
        return gh('/pulls',dict(title=title,head=branch,base=base,draft=True))['html_url']
    except HTTPException:
        return 'https://github.com/'+repo+'/compare/'+branch+'?expand=1'
