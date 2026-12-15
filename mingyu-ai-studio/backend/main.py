import difflib
import json
import sqlite3
import threading
import time
import uuid
from contextlib import closing, asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agents import team, manager
from automation import projects

DATA = Path(__file__).resolve().parents[1]/'database'
DATA.mkdir(exist_ok=True)
lock = threading.RLock()
def initialize():
    with closing(connect()) as db:
        db.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, created REAL, body TEXT)')
    for old in history():
        if old['state']=='진행 중':
            save(dict(get(old['id']),state='중단',role=None))
    
    

@asynccontextmanager
async def lifespan(app):
    initialize()
    yield


app = FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
origins = ['http://localhost:3001','http://127.0.0.1:3001']
app.add_middleware(CORSMiddleware, allow_origins=origins,allow_methods=['GET','POST'],allow_headers=['Content-Type'])
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1','localhost'])


@app.middleware('http')
async def guard(request: Request, call_next):
    if request.method=='POST' and (request.headers.get('origin') not in origins or
            request.headers.get('content-type','').split(';')[0]!='application/json'):
        return JSONResponse({'detail':'허용되지 않은 요청입니다.'},403)
    return await call_next(request)


def connect():
    return sqlite3.connect(DATA/'studio.db',timeout=5)


def save(job):
    with closing(connect()) as db, db:
        db.execute('INSERT OR REPLACE INTO jobs VALUES(?,?,?)',(job['id'],job['time'],json.dumps(job,ensure_ascii=False)))


def get(key):
    with closing(connect()) as db:
        row = db.execute('SELECT body FROM jobs WHERE id=?',(key,)).fetchone()
    if not row:
        raise HTTPException(404,'작업이 없습니다.')
    return json.loads(row[0])


def summary(job):
    return {k:job.get(k) for k in ('id','time','title','project','state','role','mode','route')}


def history():
    with closing(connect()) as db:
        return [summary(json.loads(row[0])) for row in db.execute('SELECT body FROM jobs ORDER BY created DESC')]


@app.get('/studio')
def studio():
    available=team.models()
    return dict(codex=manager.ready(),staff=team.STAFF,models=available,qwen4=team.Q4,qwenReady=team.Q4 in available,projects={k:len(v) for k,v in projects.catalog().items()})


@app.get('/jobs')
def jobs():
    return history()


@app.get('/jobs/{key}')
def detail(key:str):
    j=get(key)
    return {k:v for k,v in j.items() if k not in ('drafts','records')}


class Task(BaseModel):
    title:str=Field(min_length=1,max_length=3000)
    project:str=''
    mode:Literal['질문','디자인','코드 검토','수정안']='질문'
    models:list[str]=Field(default_factory=list)
    auto:bool=False


def check_edits(hits, answer):
    drafts=projects.proposals(hits,answer)
    if not drafts:
        raise ValueError('원본과 정확히 일치하는 변경이 없습니다.')
    diffs,checks=[],[]
    for d in drafts:
        name=d['target']['file']
        original=projects.load(d['target'])[3]['source']
        if not d['draft'].strip() or len(d['draft'])>80000 or chr(0) in d['draft'] or original==d['draft']:
            raise ValueError(f'{name} 변경이 없거나 유효하지 않습니다.')
        if name.endswith('.py'):
            try:
                compile(d['draft'],name,'exec',dont_inherit=True)
            except SyntaxError as e:
                raise ValueError(f'{name} {e.lineno}행 구문 오류 · {e.msg}') from e
            checks.append(name+' · Python 구문 검사 통과')
        else:
            checks.append(name+' · 원본 대조만 완료')
        diff=difflib.unified_diff(original.splitlines(),d['draft'].splitlines(),lineterm='')
        diffs.append(dict(file=name,lines=list(diff)))
    return drafts,diffs,checks


def execute(job,hits):
    work={'모드':job['mode'],'요청':job['title'],'관련 파일':{m['target']['file']:m['excerpt'] for m in hits}}
    try:
        choice,plan=manager.decide(work)
        editing=job['mode']=='수정안'
        if editing:
            choice='edit'
        elif job['mode']!='질문':
            choice={'디자인':'design','코드 검토':'review'}[job['mode']]
        elif choice=='edit':
            choice='review'
        roles={'edit':[0,2,4],'design':[3],'review':[4],'research':[1],'direct':[]}[choice]
        job['answers'].append(dict(role=manager.ROLE,text=plan))
        if not roles:
            job.update(state='완료',final=plan)
            return
        job['route']=[manager.ROLE,*roles,manager.ROLE]
        work['총괄 지시']=plan
        available=team.models()
        missing=sorted({job['models'][r] for r in roles}-set(available))
        if missing:
            raise ValueError('사용할 수 없는 모델 · '+', '.join(missing)+' · 설정에서 서버 연결을 확인하세요.')
        for role in roles:
            job['role']=role
            save(job)
            edit=editing and role==2
            answer=team.ask(role,job['models'][role],work,edit)
            if edit:
                try:
                    validated=check_edits(hits,answer)
                except ValueError as exc:
                    job['retry']=str(exc)
                    save(job)
                    work['재시도']='이전 오류를 반영해 원본 기준으로 다시 작성하세요. '+str(exc)
                    answer=team.ask(role,job['models'][role],work,True)
                    validated=check_edits(hits,answer)
                job['drafts'],job['diffs'],job['checks']=validated
                work['검사 결과']=job['checks']
            work[team.STAFF[role][1]]=answer
            job['answers'].append(dict(role=role,text=answer))
        job['role']=manager.ROLE
        save(job)
        decision,final=manager.decide(work,final=True)
        job['answers'].append(dict(role=manager.ROLE,text=final))
        job['final']=final
        if not editing:
            job['state']='완료'
            return
        job['approved']=decision=='approve' and answer.splitlines()[0].strip()=='[승인]'
        if not job['approved']:
            job.update(state='보류',notice='검토자와 총괄의 승인이 모두 필요합니다. 원본은 유지됩니다.')
        elif job['auto']:
            with lock:
                job['records']=projects.apply_batch(job['drafts'],DATA/'backups')
                job['state']='적용 완료'
        else:
            job['state']='검토 대기'
    except Exception as exc:
        job.update(state='오류',error=str(exc))
    finally:
        job['role']=None
        save(job)


@app.post('/jobs')
def create(task:Task):
    with lock:
        if any(j['state']=='진행 중' for j in history()):
            raise HTTPException(409,'현재 작업이 끝나면 다시 요청하세요.')
        if not task.title.strip() or (task.mode=='수정안' and not task.project):
            raise HTTPException(400,'요청과 대상 프로젝트를 확인하세요.')
        if not manager.ready():
            raise HTTPException(503,'Codex 로그인이 필요합니다. 터미널에서 codex login을 실행하세요.')
        route=[manager.ROLE]
        models=(task.models or [s[2] for s in team.STAFF])[:manager.ROLE]
        if len(models)!=manager.ROLE:
            raise HTTPException(400,'직원별 모델을 확인하세요.')
        models.append('Codex')
        try:
            hits=projects.search(task.project,task.title) if task.project else []
        except (OSError,ValueError) as exc:
            raise HTTPException(400,str(exc))
        job=dict(id=uuid.uuid4().hex,time=time.time(),title=task.title,project=task.project,mode=task.mode,
                 route=route,role=route[0],models=models,answers=[],files=[h['target']['file'] for h in hits],
                 auto=task.auto and task.mode=='수정안',state='진행 중')
        save(job)
        threading.Thread(target=execute,args=(job,hits),daemon=True).start()
        return summary(job)


@app.post('/jobs/{key}/{action}')
def change(key:str,action:Literal['apply','undo']):
    with lock:
        job=get(key)
        if any(j['state']=='진행 중' for j in history()):
            raise HTTPException(409,'진행 중인 작업이 있습니다.')
        try:
            if action=='apply' and job['state']=='검토 대기' and job.get('approved'):
                job['records']=projects.apply_batch(job['drafts'],DATA/'backups')
                job['state']='적용 완료'
            elif action=='undo' and job['state']=='적용 완료':
                projects.undo_batch(job['records'],DATA/'backups')
                job['state']='복원 완료'
            else:
                raise HTTPException(409,'이미 처리했거나 변경할 수 없는 작업입니다.')
        except (ValueError,OSError) as exc:
            raise HTTPException(409,str(exc))
        save(job)
        return detail(key)
