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
from fastapi.responses import JSONResponse, FileResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agents import team, manager
from automation import projects, checks, retrieval
from agents import control
from automation import autopilot, routing, guidance as project_guidance
from backend import services, memory, verified, office
from agents import skills as staff_skills
import subprocess
import logging

DATA = Path(__file__).resolve().parents[1]/'database'
DATA.mkdir(exist_ok=True)
lock = threading.RLock()
def initialize():
    with closing(connect()) as db:
        memory.initialize(db)
        db.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, created REAL, body TEXT)')
        if 'brief' not in [r[1] for r in db.execute('PRAGMA table_info(jobs)')]:
            db.execute('ALTER TABLE jobs ADD COLUMN brief TEXT')
        with db:
            for key,body in db.execute('SELECT id,body FROM jobs WHERE brief IS NULL').fetchall():
                db.execute('UPDATE jobs SET brief=? WHERE id=?',(json.dumps(summary(json.loads(body))),key))
    for old in history():
        if old['state'] in ('진행 중','취소 중'):
            job=get(old['id'])
            recover=old['state']=='진행 중' and not job.get('pauseRequested') and job.get('autopilot') and 'stages' in job and job.get('recoveries',0)<2
            job.update(state='대기' if recover else ('일시정지' if job.pop('pauseRequested',False) else '중단'),role=None,stream='')
            if recover:
                job['recoveries']=job.get('recoveries',0)+1
            checkpoint(job,'서버 재시작 · 자동 복구 대기' if recover else '서버 중단')
    
    

@asynccontextmanager
async def lifespan(app):
    initialize()
    stop=threading.Event()
    threading.Thread(target=scheduler,args=(stop,),daemon=True).start()
    office.start(stop)
    try:
        yield
    finally:
        stop.set()


app = FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
app.include_router(office.router)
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
        if job.get('state') in ('완료','적용 완료','복원 완료') and job.get('projectMemory',True):
            memory.record(db,job)
        db.execute('INSERT OR REPLACE INTO jobs(id,created,body,brief) VALUES(?,?,?,?)',(job['id'],job['time'],json.dumps(job,ensure_ascii=False),json.dumps(summary(job),ensure_ascii=False)))


def get(key):
    with closing(connect()) as db:
        row = db.execute('SELECT body FROM jobs WHERE id=?',(key,)).fetchone()
    if not row:
        raise HTTPException(404,'작업이 없습니다.')
    return json.loads(row[0])


def summary(job):
    return {k:job.get(k) for k in ('id','time','title','project','state','role','mode','route','due','priority','ended','parent','calls','seconds','repeat','modelStats','createdBy','started','activeName','engine','direct','round','autopilot','artifact','repair','usedSkills','localOnly','allowCodex','reviewParts','hasSnapshot','restoreFrom','lessons','archived')}


def history():
    with closing(connect()) as db:
        return [json.loads(row[0]) for row in db.execute('SELECT brief FROM jobs ORDER BY created DESC')]


@app.get('/studio')
def studio(local:bool=False):
    available=team.models()
    catalog=projects.catalog()
    return dict(agentGuides=[p for p,names in catalog.items() if "AGENTS.md" in names],githubSkills=staff_skills.BUILTINS,codexModels={} if local else manager.catalog(),codex=False if local else manager.ready(),staff=team.STAFF,models=available,qwen4=team.Q4,chatModel=team.chat_default(available,None),qwenReady=team.Q4 in available,projects={k:len(v) for k,v in catalog.items()})


@app.get('/jobs')
def jobs():
    return history()


def recover_build(job):
    return (job.get('state')=='오류' and not job.get('autopilot') and job.get('meeting')
            and job.get('mode')=='질문' and job.get('direct',-1)<0 and not job.get('project')
            and not job.get('repeat') and routing.build_request(job['title'])
            and job.get('error')=='모델 응답이 중단됐거나 잘렸습니다.')


@app.get('/jobs/{key}')
def detail(key:str):
    j=get(key)
    if j.get('state')=='오류' and j.get('autopilot') and j.get('error','').startswith(('Extra data:', '파일 응답 형식 오류')):
        j['errorDetail']=j['error']
        j['error']=f"{j.get('phase','자동 작업')} 단계에서 모델 응답 형식이 맞지 않아 멈췄습니다. 원본은 변경되지 않았습니다."
    j['verifiedKind']=verified.check_kind(DATA,key)
    recovering=recover_build(j)
    if recovering:
        j['errorDetail']=j['error']
        j['error']=f"{j.get('activeName') or '담당자'} 응답 중단 · 이어서 실행하면 완료한 기획을 활용해 로컬 자동 개발로 전환합니다. 저장 전 승인이 필요합니다."
    j['canRevise']=autopilot.revisable(j)
    j['canResume']=recovering or j['canRevise'] or j['state']=='일시정지' or ('stages' in j and j['state'] in ('오류','중단'))
    return {k:v for k,v in j.items() if k not in ('drafts','records','profiles','skills','memory','priorDrafts','recalled','stages','baseTargets','lastFailure','snapshot','copyVersions')}


@app.get('/conversation/{key}')
def conversation(key:str):
    turns=[]
    seen=set()
    while key and key not in seen:
        seen.add(key)
        item=get(key)
        turns.append({k:item.get(k) for k in ('id','title','final','error','state','direct','project','artifact','directions','appliedDirections')})
        key=item.get('parent')
    return turns[::-1]


class Task(BaseModel):
    title:str=Field(min_length=1,max_length=3000)
    project:str=''
    mode:Literal['질문','디자인','코드 검토','수정안']='질문'
    models:list[str]=Field(default_factory=list)
    auto:bool=False
    autopilot:bool=False
    forkProject:bool=False
    thinking:bool=False
    allowCodex:bool=False
    localOnly:bool=False
    modelsPinned:bool=False
    callLimit:int=Field(default=3,ge=0,le=30)
    engine:Literal['hybrid','local']='hybrid'
    leader:str=Field(default='',max_length=150)
    revisions:int=Field(default=0,ge=0,le=3)
    meeting:bool=False
    direct:int=Field(default=-1,ge=-1,le=len(team.STAFF)-1)
    rag:bool=True
    semantic:bool=False
    selected:list[str]=Field(default_factory=list,max_length=6)
    newFile:str=Field(default='',max_length=220)
    parent:str=''
    disabledSkills:list[str]=Field(default_factory=list,max_length=32)
    projectMemory:bool=True
    memory:str=Field(default='',max_length=2000)
    due:float=Field(default=0,ge=0,le=4102444800)
    priority:int=Field(default=0,ge=0,le=2)
    repeat:Literal[0,1,7]=0
    check:Literal['','python','build']=''
    helpers:list[int]=Field(default_factory=list,max_length=8,strict=True)
    profiles:list[dict]=Field(default_factory=list,max_length=15)
    skills:list[dict]=Field(default_factory=list,max_length=20)
    codexModel:str=''
    effort:str=Field(default='',max_length=32)


def check_edits(hits, answer):
    drafts=projects.proposals(hits,answer)
    if not drafts:
        raise ValueError('원본과 정확히 일치하는 변경이 없습니다.')
    diffs,checks=[],[]
    for d in drafts:
        name=d['target']['file']
        original='' if d['target'].get('create') else projects.load(d['target'])[3]['source']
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
        diffs.append(dict(file=name,created=bool(d["target"].get("create")),lines=list(diff)))
    return drafts,diffs,checks


class Stopped(Exception):
    pass


cancelled=set()
pausing=set()


def checkpoint(job, message='', persist=True):
    with lock:
        if job['id'] in cancelled or job['id'] in pausing:
            raise Stopped()
        if message:
            job.setdefault('events',[]).append(dict(time=time.time(),message=message))
        if persist:
            # Retrieval checkpoints can race with directions received before the planner starts.
            if job.get('autopilot') and job['state']=='진행 중' and 'appliedDirections' not in job:
                job['directions']=get(job['id']).get('directions',[])
            save(job)


class Note(BaseModel):
    text:str=Field(min_length=1,max_length=800)

@app.get('/memories')
def memories(project:str):
    with closing(connect()) as db:
        return memory.rows(db,project)

@app.post('/memories')
def remember(project:str,note:Note,key:str=''):
    if not note.text.strip() or not project:
        raise HTTPException(400,'프로젝트와 내용을 확인하세요.')
    with closing(connect()) as db, db:
        if key:
            if not db.execute("UPDATE memories SET text=?,created=? WHERE id=? AND project=?",(note.text,time.time(),key,project)).rowcount:
                raise HTTPException(404,'기억을 찾지 못했습니다.')
        else:
            db.execute('INSERT INTO memories VALUES(?,?,?,?)',(uuid.uuid4().hex,project,note.text,time.time()))
        return memory.rows(db,project)

@app.post('/forget')
def forget(project:str,key:str):
    with closing(connect()) as db, db:
        db.execute('DELETE FROM memories WHERE id=? AND project=?',(key,project))
        return memory.rows(db,project)

class Direction(BaseModel):
    text:str=Field(min_length=1,max_length=1000)

@app.post('/steer/{key}')
def steer(key:str,body:Direction):
    with lock:
        j=get(key)
        if not j.get('autopilot') or j['state'] not in ('대기','진행 중'):
            raise HTTPException(409,'자동 작업이 종료됐습니다. 후속 요청으로 보내세요.')
        items=j.setdefault('directions',[])
        if not body.text.strip() or len(items)>=6:
            raise HTTPException(400,'한 작업에 추가 지시를 6건까지 보낼 수 있습니다.')
        if items and items[-1]==body.text.strip():
            return detail(key)
        items.append(body.text.strip())
        save(j)
        return detail(key)

class Replan(Exception):
    pass

def retrieve_context(job,notify=checkpoint):
    if job.get('projectMemory',True):
        with closing(connect()) as db:
            job['recalled']=memory.recall(db,job)
        job['memoryCount']=len(job['recalled'])
    if job['project'] and job.get('rag'):
        query=' '.join([job['title'],*job.get('directions',[])])
        if job.get('parent'):
            query+=' '+get(job['parent'])['title'][:300]
        if job.get('semantic'):
            notify(job,'로컬 임베딩 검색')
        hits,job['retrieval']=retrieval.retrieve(DATA,job['project'],query,job['selected'],semantic=job.get('semantic',False))
        if job['retrieval'].get('fallback'):
            notify(job,job['retrieval']['fallback'])
        notify(job,f"프로젝트 검색 · {job['retrieval']['files']}개 파일 중 {len(hits)}개 참조")
    else:
        hits=projects.search(job['project'],' '.join([job['title'],*job.get('directions',[])]),job['selected']) if job['project'] else []
    if job['newFile']:
        hits.append(dict(target=projects.new_target(job['project'],job['newFile']),excerpt=''))
    return hits


def run_auto(job,hits):
    # The endpoint and worker share the lock through the last revision check and save.
    def sync(current,message='',persist=True):
        with lock:
            checkpoint(current,persist=False)
            if len(get(current['id']).get('directions',[]))>len(current.get('directions',[])):
                raise Replan()
            if message=='검증 통과' and current.get('drafts'):
                verified.archive(DATA,current['id'],current['drafts'],current['reports'][-1])
            checkpoint(current,message,persist)
    while True:
        try:
            with lock:
                if 'stages' in job and len(get(job['id']).get('directions',[]))>job.get('appliedDirections',0):
                    raise Replan()
                job['directions']=get(job['id']).get('directions',[])
                job['appliedDirections']=len(job['directions'])
                sync(job,'추가 지시 반영 · 다시 계획' if job['directions'] else '자동 작업 시작')
            hits=retrieve_context(job,sync)
            job['files']=[h['target']['file'] for h in hits]
            sync(job)
            autopilot.advance(job,hits,sync,context(job))
            with lock:
                job.update(role=None,ended=time.time(),seconds=round(time.time()-job['started'],1))
                sync(job,job['state'])
            return
        except Replan:
            job.setdefault('priorDrafts',{}).update({d['target']['file']:d['draft'] for d in job.get('drafts',[])})
            for k in ('copyVersions','copiedFiles','snapshot','hasSnapshot','steps','dependencies','suspects','reviewParts','stages','pendingFiles','baseTargets','lastFailure','plannedFiles','webAvailable','plan','drafts','diffs','approved','final','artifact','reports','meetingEnded','ended','seconds','batch','repair','batchCount','phase','activeName','activeModel','meeting'):
                job.pop(k,None)
            job.update(state='진행 중',answers=[],route=[],stream='',role=5)

def context(job):
    chain=[]
    key=job.get('parent')
    while key and len(chain)<5:
        old=get(key)
        if old['project']!=job['project'] and not (old.get('artifact')==job['project'] and old['state']=='적용 완료'):
            if chain:
                break
            raise ValueError('같은 프로젝트에서만 대화를 이어갈 수 있습니다.')
        original=old['title'][:500]
        if old.get('directions'):
            original+=' · 추가 지시 '+ ' / '.join(old['directions'])[-500:]
        chain.append(dict(요청=original,결과=(old.get('final') or next((a['text'] for a in reversed(old['answers'])),''))[:1200],상태=old['state']))
        key=old.get('parent')
    return chain[::-1]


def lead(job,work,options,final=False):
    checkpoint(job,persist=False)
    if job.get('engine')!='local':
        job['calls']+=1
        start=time.monotonic()
        try:
            return manager.decide(work,**options,**({'final':True} if final else {}))
        finally:
            job.setdefault('modelStats',[]).append(dict(role=5,model=manager.NAME+' '+(options.get('model') or '기본'),external=True,seconds=round(time.monotonic()-start,2)))
    model=job['models'][5]
    mode=job['mode']
    if final and mode=='수정안':
        guide='독립적으로 원문, 변경안, 검사와 검토 의견을 대조하세요. 요청을 충족할 때만 첫 줄에 [승인], 그 외 [보류]. 다음 줄에 근거를 쓰세요. 아직 저장되지 않았습니다.'
    elif final:
        guide='담당자의 의견을 종합하고 오류를 교정해 최종 답변을 작성하세요.'
    elif mode=='질문' and not job.get('meeting') and not job.get('helpers'):
        guide='코드를 인용할 때만 근거가 된 파일 경로를 명시하세요.'
    else:
        guide='요청을 분석해 팀이 수행할 구체적인 단계와 검증 기준만 짧게 작성하세요.'
    if mode!='질문' or job.get('meeting'):
        guide+='\n'+staff_skills.guidance(job,5)
    last=0
    def emit(text):
        nonlocal last
        if time.time()-last>0.6:
            last=time.time()
            job['stream']=text[-4000:]
            checkpoint(job)
    start=time.time()
    stats={}
    for attempt in range(2):
        try:
            result=team.ask(5,model,work,instructions=guide,emit=emit,stats=stats,
                            conversation=mode=="질문" and not final and not job.get("meeting") and not job.get("helpers"))
            break
        except ValueError as exc:
            if attempt or not isinstance(exc.__cause__,OSError):
                raise
            checkpoint(job,'로컬 총괄 연결 오류 · 재시도')
    job['stream']=''
    job.setdefault('modelStats',[]).append(dict(role=5,model=model,seconds=round(time.time()-start,1),**stats))
    if final:
        return ('approve' if result.splitlines()[0].strip()=='[승인]' else 'hold'),result
    return 'direct',result


def execute(job,hits):
    with control.active(job['id']):
        _execute(job,hits)


def _execute(job,hits):
    try:
        job['started']=time.time()
        job['files']=[h['target']['file'] for h in hits if not h['target'].get('create')]
        work={'모드':job['mode'],'요청':job['title'],'관련 파일':{m['target']['file']:m['excerpt'] for m in hits}}
        if project_guidance.attach(job,work):
            checkpoint(job,'AGENTS.md 적용 · '+str(job['agentGuideChars'])+'자')
        if job.get('recalled'):
            work['프로젝트 기억']=job['recalled']
        if job.get('parent'):
            work['이전 대화']=context(job)
            job['conversation']=work['이전 대화']
        if job.get('memory'):
            work['프로젝트 지침']=job['memory']
        if job.get('newFile'):
            work['새 파일 생성 경로']=job['newFile']
        if job.get('engine')!='local' and job.get('project') and not job.get('selected') and 'selected' in job:
            work['탐색 후보']=[n for n in projects.search(job['project'],'*',browse=True) if n not in job['files']][:80]
            if not work['탐색 후보']:
                del work['탐색 후보']
        options=dict(model=job.get('codexModel',''),effort=job.get('effort',''))
        job['calls']=0
        job['round']=1
        direct=job.get('direct',-1)
        if job.get('retrieval'):
            work['참조 위치']=[(r['file'],r['line']) for r in job['retrieval']['sources']]
        if job.get('meeting'):
            work['회의 지침']='다른 직원의 의견과 대조하고 이견과 해결책을 구체적으로 제안하세요. 개발자 JSON과 검토 판정 형식을 유지하세요.'
        checkpoint(job,'요청 분석 시작 · 참조 '+str(len(hits))+'개')
        choice,plan=('direct','') if direct>=0 else lead(job,work,options)
        work.pop('탐색 후보',None)
        paths=list(dict.fromkeys(work.pop('추가 경로',[])))
        if paths:
            extra=projects.search(job['project'],job['title'],paths)
            for h in extra:
                name=h['target']['file']
                h['excerpt']=h['excerpt'][:1600]
                work['관련 파일'][name]=h['excerpt']
                job['files'].append(name)
                hits.append(h)
            checkpoint(job,'추가 탐색 · '+', '.join(paths))
            if choice=='direct':
                choice='review'
        if direct<0:
            checkpoint(job,'총괄 분석 완료')
        editing=job['mode']=='수정안'
        if editing:
            choice='edit'
        elif job['mode']!='질문':
            choice={'디자인':'design','코드 검토':'review'}[job['mode']]
        elif choice=='edit':
            choice='review'
        roles={'edit':[0,2,4],'design':[3],'review':[4],'research':[1],'direct':[]}[choice]
        helpers=job.get('helpers',[])+[i for i in (1,3) if {1:'리서처',3:'디자이너'}[i] in work.get('협업',[])]
        roles=list(dict.fromkeys([*helpers,*roles]))
        if not editing and 4 in roles:
            roles=[i for i in roles if i!=4]+[4]
        if editing:
            roles=[i for i in roles if i not in (0,2,4)]+[0,2,4]
        if job.get('meeting'):
            roles=list(dict.fromkeys([0,1,*[r for r in roles if r!=4],4]))
        if direct>=0:
            roles=[direct]
        else:
            job['answers'].append(dict(role=manager.ROLE,text=plan))
        if not roles:
            job.update(state='완료',final=plan)
            return
        job['route']=roles if direct>=0 else [manager.ROLE,*roles,manager.ROLE]
        work['총괄 지시']=plan
        available=team.models()
        if team.Q4 in available and team.CHAT_MODEL not in available:
            for r in roles:
                if job['models'][r]==team.CHAT_MODEL:
                    job['models'][r]=team.Q4
        missing=sorted({job['models'][r] for r in roles}-set(available))
        if missing:
            raise ValueError('사용할 수 없는 모델 · '+', '.join(missing)+' · 설정에서 서버 연결을 확인하세요.')
        while True:
            for role in roles:
                checkpoint(job,persist=False)
                job['role']=role
                start=time.time()
                profiles=job.get('profiles',[])
                profile=next((p for p in profiles if p['role']==role and p.get('active')), {})
                name=profile.get('name') or team.STAFF[role][0]
                job['activeName']=name
                skills=[s for s in job.get('skills',[]) if role in s['roles'] and (not s.get('keyword') or s['keyword'].lower() in job['title'].lower())]
                guidance=(profile.get('prompt','')+'\n'+staff_skills.guidance(job,role))[:6000]
                checkpoint(job,name+' · '+team.STAFF[role][1]+' 시작'+(' · '+', '.join(s['name'] for s in skills) if skills else ''))
                edit=editing and role==2
                last=0
                def emit(text):
                    nonlocal last
                    if time.time()-last>0.7:
                        last=time.time()
                        job['stream']=text[-4000:]
                        checkpoint(job)
                usage={}
                def ask():
                    usage.clear()
                    began=time.time()
                    job['stream']=''
                    if role==1 and direct<0:
                        return team.research(job['models'][role],work,job=job,available=available,
                                             checkpoint=checkpoint,optional=choice!='research' and len(roles)>1,
                                             instructions=guidance,emit=emit,stats=usage)
                    for attempt in range(2):
                        try:
                            out=team.ask(role,job['models'][role],work,edit,instructions=guidance,emit=emit,stats=usage,conversation=direct>=0)
                            break
                        except ValueError as exc:
                            if attempt or not isinstance(exc.__cause__,OSError):
                                raise
                            checkpoint(job,'로컬 연결 오류 · 한 번 다시 시도합니다')
                    if usage.get('tokens') and not usage.get('rate'):
                        usage['effective']=round(usage['tokens']/max(0.001,time.time()-began),1)
                    job['stream']=''
                    checkpoint(job,persist=False)
                    return out
                def validate():
                    drafts,diffs,notes=check_edits(hits,answer)
                    if job.get('newFile') and not any(d['created'] for d in diffs):
                        raise ValueError('지정한 파일 생성이 누락됐습니다.')
                    if job.get('check'):
                        checkpoint(job,'격리 검사 · '+job['check'])
                        report=checks.run(job['project'],job['check'],drafts)
                        job.setdefault('reports',[]).append(report)
                        if not report['ok']:
                            raise ValueError('격리 검사 실패 · '+report['log'][-900:])
                        notes.append(job['check']+' 검사 통과')
                    return drafts,diffs,notes
                answer=ask()
                if edit:
                    try:
                        validated=validate()
                    except ValueError as exc:
                        job['retry']=str(exc)
                        checkpoint(job,'수정안 재작성')
                        work['재시도']='이전 오류를 반영해 원본 기준으로 다시 작성하세요. '+str(exc)
                        answer=ask()
                        validated=validate()
                    job['drafts'],job['diffs'],job['checks']=validated
                    work['검사 결과']=job['checks']
                work[team.STAFF[role][1]]=answer
                elapsed=round(time.time()-start,1)
                job['answers'].append(dict(role=role,text=answer,name=name,seconds=elapsed))
                job.setdefault('modelStats',[]).append(dict(role=role,model=usage.pop('model',job['models'][role]),seconds=elapsed,**usage))
                checkpoint(job,f'{name} 완료 · {elapsed}초')
            if direct>=0:
                job.update(final=answer,state='완료')
                return
            job['role']=manager.ROLE
            job['activeName']=None
            checkpoint(job,'최종 검토 시작')
            decision,final=lead(job,work,options,True)
            checkpoint(job,persist=False)
            job['answers'].append(dict(role=manager.ROLE,text=final))
            job['final']=final
            if not editing:
                job['state']='완료'
                return
            job['approved']=decision=='approve' and answer.splitlines()[0].strip()=='[승인]'
            if job['approved'] or job['round']>job.get('revisions',0):
                break
            feedback=answer[:1200]+'\n'+final[:1200]
            if feedback==work.get('보류 사유'):
                job['retry']='같은 보류 사유가 반복되어 중지했습니다.'
                break
            job['round']+=1
            work['보류 사유']=feedback
            work['재시도']='보류 사유를 해결하세요. 직전 초안을 원본에 적용하지 않았습니다. 반드시 원본 기준으로 전체 수정안을 다시 작성하세요.'
            work['직전 초안']=work.pop('개발자','')[:2000]
            work.pop('검토자',None)
            work.pop('검사 결과',None)
            for k in ('drafts','diffs','final','checks'):
                job.pop(k,None)
            roles=[2,4]
            job['route'].extend([2,4,manager.ROLE])
            checkpoint(job,f"보류 의견 전달 · {job['round']}차 검토")
        if not job['approved']:
            job.update(state='보류',notice='검토자와 총괄의 승인이 모두 필요합니다. 원본은 유지됩니다.')
        elif job['auto']:
            with lock:
                checkpoint(job,persist=False)
                if job.get('artifact'):
                    autopilot.install(job)
                else:
                    job['records']=projects.apply_batch(job['drafts'],DATA/'backups')
                job['state']='적용 완료'
        else:
            job['state']='검토 대기'
    except Stopped:
        job['state']='취소'
    except Exception as exc:
        job.update(state='오류',error=str(exc))
    finally:
        with lock:
            if job['id'] in cancelled and job['state']!='적용 완료':
                job.update(state='취소',approved=False)
            cancelled.discard(job['id'])
            job.update(role=None,stream='',ended=time.time(),seconds=round(time.time()-job['started'],1))
            checkpoint(job,job['state'])


def enqueue(task,models,origin=None):
    now=time.time()
    job=dict(**task.model_dump(exclude={'models'}),id=uuid.uuid4().hex,time=now,role=None,
             route=[],models=models,answers=[],files=[],state='대기',createdBy=origin)
    job['due']=max(task.due,now)
    checkpoint(job,'예약 접수' if job['due']>now else '대기열 등록')
    return summary(job)


def dispatch():
    with lock:
        rows=history()
        if any(j['state'] in ('진행 중','취소 중') for j in rows):
            return
        ready=[j for j in rows if j['state']=='대기' and j['due']<=time.time()]
        if not ready:
            return
        job=get(min(ready,key=lambda j:(-j['priority'],j['due']))['id'])
        initial=job['direct'] if job.get('direct',-1)>=0 else manager.ROLE
        job.update(state='진행 중',role=initial,route=[initial])
        checkpoint(job,'파일 확인')
    try:
        with control.active(job['id']):
            hits=[] if job.get('autopilot') else retrieve_context(job)
        if job.get('autopilot'):
            job['started']=time.time()
            job['experience']=routing.experience(rows[:100])
            job['appliedLessons']=routing.project_lessons(rows[:100],job)
            with control.active(job['id']):
                run_auto(job,hits)
        else:
            execute(job,hits)
    except Exception as exc:
        with lock:
            job['directions']=get(job['id']).get('directions',[])
            aborted=job['id'] in cancelled
            cancelled.discard(job['id'])
            paused=job['id'] in pausing
            pausing.discard(job['id'])
            job.pop('pauseRequested',None)
            job.update(state='일시정지' if paused else '취소' if aborted else '오류',error='' if aborted or paused else str(exc),role=None,ended=time.time(),stream='')
            checkpoint(job,'일시정지' if paused else '작업 취소' if aborted else '실행 오류')
    with lock:
        if job['repeat'] and job['state'] not in ('일시정지','취소','오류'):
            task=Task.model_validate(job)
            while task.due<=time.time():
                task.due+=task.repeat*86400
            enqueue(task,job['models'],job['id'])


def scheduler(stop):
    while not stop.wait(1):
        try:
            dispatch()
        except Exception:
            logging.exception('작업 대기열 확인 실패')


@app.post('/cancel/{key}')
def cancel(key:str):
    with lock:
        job=get(key)
        if job['state']=='대기':
            job.update(state='취소',ended=time.time())
            checkpoint(job,'예약 취소')
        elif job['state']=='진행 중':
            job['state']='취소 중'
            checkpoint(job,'실행 중단 요청')
            cancelled.add(key)
            control.stop(key)
        else:
            raise HTTPException(409,'이미 종료된 작업입니다.')
        return detail(key)


@app.post('/jobs')
def create(task:Task):
    with lock:
        if (not task.autopilot and task.meeting and task.mode=='질문' and task.direct<0
                and not task.project and not task.repeat and not task.parent and routing.build_request(task.title)):
            task.autopilot=True
            task.localOnly=True
        if task.localOnly:
            task.allowCodex=False
            task.engine='local'
        if task.forkProject and not (task.autopilot and task.project):
            raise HTTPException(400,'확장 원본 프로젝트를 선택하세요.')
        if task.autopilot:
            task.engine='local'
            task.mode='질문'
            task.direct=-1
            task.auto=False
        workers=set(range(len(team.STAFF)))-{manager.ROLE}
        if task.direct==manager.ROLE:
            raise HTTPException(400,'총괄은 일반 대화를 사용하세요.')
        if any(p.get('role') not in workers or not isinstance(p.get('prompt'),str) or not isinstance(p.get('name'),str) for p in task.profiles):
            raise HTTPException(400,'프로필을 확인하세요.')
        if task.skills and any(not isinstance(s.get('roles'),list) or not isinstance(s.get('text'),str) or not isinstance(s.get('name'),str) or len(s['name'])>100 or len(s['text'])>60000 for s in task.skills):
            raise HTTPException(400,'스킬을 확인하세요.')
        if task.skills and sum(len(s.get('text','')) for s in task.skills)>200000:
            raise HTTPException(400,'스킬 전체 길이를 확인하세요.')
        if task.auto and (task.repeat or task.skills or task.profiles or task.due):
            raise HTTPException(400,'스킬, 사용자 지침, 예약 작업은 직접 승인 후 저장하세요.')
        if task.newFile and task.mode!='수정안':
            raise HTTPException(400,'수정안에서만 생성할 수 있습니다.')
        if not set(task.helpers)<=workers:
            raise HTTPException(400,'직원을 확인하세요.')
        if task.parent:
            parent=get(task.parent)
            if parent['project']!=task.project and not (parent.get('artifact')==task.project and parent['state']=='적용 완료'):
                raise HTTPException(400,'프로젝트를 확인하세요.')
        if task.selected and not task.project:
            raise HTTPException(400,'먼저 프로젝트를 선택하세요.')
        if task.project and task.project not in projects.catalog():
            raise HTTPException(400,'프로젝트를 확인하세요.')
        if not task.title.strip() or (task.mode=='수정안' and not task.project):
            raise HTTPException(400,'요청과 대상 프로젝트를 확인하세요.')
        if task.direct>=0 and (task.mode!='질문' or task.engine!='local'):
            raise HTTPException(400,'직접 대화는 로컬 질문에서만 사용할 수 있습니다.')
        if task.engine=='local':
            if not (task.autopilot and task.allowCodex):
                task.codexModel=task.effort=''
            available=team.models()
            task.leader=task.leader or team.chat_default(available,team.Q4)
            if task.direct<0 and task.leader not in available:
                raise HTTPException(400,'선택한 로컬 총괄 모델을 사용할 수 없습니다. 모니터링에서 연결 상태를 확인하세요.')
            if task.auto:
                raise HTTPException(400,'로컬 모드는 수정안을 확인한 뒤 저장하세요.')
        if task.codexModel or task.effort:
            levels=manager.catalog().get(task.codexModel) if task.codexModel else ('low','medium','high')
            if levels is None or (task.effort and task.effort not in levels):
                raise HTTPException(400,manager.NAME+' 모델과 추론 강도를 다시 선택하세요.')
        if task.engine!='local' and not manager.ready():
            raise HTTPException(503,manager.NAME+' 로그인이 필요합니다. 터미널에서 '+('codex login' if manager.PROVIDER=='codex' else 'claude')+'를 실행해 로그인하세요.')
        models=(task.models or [s[2] for s in team.STAFF])[:manager.ROLE]
        if len(models)!=manager.ROLE:
            raise HTTPException(400,'직원별 모델을 확인하세요.')
        if task.engine=='local' and team.Q4 in available and team.CHAT_MODEL not in available:
            models=[team.Q4 if m==team.CHAT_MODEL else m for m in models]
        models.append(task.leader if task.engine=='local' else task.codexModel or manager.NAME)
        try:
            if task.newFile:
                projects.new_target(task.project,task.newFile)
        except ValueError as exc:
            raise HTTPException(400,str(exc))
        for i in range(manager.ROLE+1,len(team.STAFF)):
            chosen=task.models[i] if task.models and i<len(task.models) else team.STAFF[i][2]
            models.append(chosen if task.engine!="local" or chosen in available else team.chat_default(available,team.Q4))
        return enqueue(task,models)


BUSY=('진행 중','취소 중','대기')


def thread(key,rows):
    """All jobs in the conversation that contains key (root and every follow-up)."""
    parent={j['id']:j.get('parent') for j in rows}
    root=key
    while parent.get(root) in parent:
        root=parent[root]
    members,changed={root},True
    while changed:
        changed=False
        for j in rows:
            if j.get('parent') in members and j['id'] not in members:
                members.add(j['id'])
                changed=True
    return members


def archive(keys,value):
    for k in keys:
        job=get(k)
        if value:
            job['archived']=time.time()
        else:
            job.pop('archived',None)
        save(job)


@app.post('/jobs/archive-finished')
def archive_finished():
    """Hide every conversation whose jobs have all ended."""
    with lock:
        rows=history()
        done,count=set(),0
        for j in rows:
            if j['id'] in done or j.get('archived'):
                continue
            members=thread(j['id'],rows)
            done|=members
            states=[x['state'] for x in rows if x['id'] in members]
            if any(s in BUSY or s=='일시정지' for s in states):
                continue
            archive([x['id'] for x in rows if x['id'] in members and not x.get('archived')],True)
            count+=1
        return dict(archived=count)


@app.post('/jobs/{key}/{action}')
def change(key:str,action:Literal['apply','undo','resume','pause','archive','unarchive']):
    with lock:
        job=get(key)
        if action in ('archive','unarchive'):
            rows=history()
            members=thread(key,rows)
            if action=='archive' and any(x['state'] in BUSY for x in rows if x['id'] in members):
                raise HTTPException(409,'진행 중인 대화는 끝난 뒤에 보관하세요.')
            archive(members,action=='archive')
            return dict(ok=True,count=len(members))
        if action=='pause':
            if not job.get('autopilot') or job['state'] not in ('진행 중','대기') or job.get('pauseRequested'):
                raise HTTPException(409,'일시정지할 수 없습니다.')
            if job['state']=='대기':
                job['state']='일시정지'
                checkpoint(job,'일시정지')
            else:
                job['pauseRequested']=True
                checkpoint(job,'일시정지 요청')
                pausing.add(key)
                control.stop(key)
            return detail(key)
        if action=='resume':
            if recover_build(job):
                available=team.models()
                leader=team.chat_default(available,team.Q4)
                if leader not in available:
                    raise HTTPException(409,'로컬 모델이 준비되면 다시 시도하세요.')
                planning=next((a['text'] for a in job['answers'] if a['role']==0),'')
                job.update(autopilot=True,engine='local',localOnly=True,allowCodex=False,
                           auto=False,leader=leader,codexModel='',effort='',calls=0,
                           stages={'팀 회의 · 기획':planning} if planning else {})
                job['models'][5]=leader
                checkpoint(job,'이전 기획 유지 · 로컬 자동 개발로 전환')
            revising=autopilot.revisable(job)
            if revising:
                autopilot.revise(job)
            elif not job.get('autopilot') or (job['state']!='일시정지' and (job['state'] not in ('중단','오류') or 'stages' not in job)):
                raise HTTPException(409,'이어서 실행할 자동 작업이 없습니다.')
            job.update(state='대기',due=time.time(),role=None,stream='',error='',recoveries=0)
            job.pop('ended',None)
            checkpoint(job,'보류 의견을 반영해 다시 수정' if revising else '체크포인트에서 이어서 실행')
            return detail(key)
        if any(j['state'] in ('진행 중','취소 중') for j in history()):
            raise HTTPException(409,'진행 중인 작업이 있습니다.')
        try:
            if action=='apply' and job['state']=='검토 대기' and job.get('approved'):
                if job.get('artifact'):
                    autopilot.install(job)
                else:
                    job['records']=projects.apply_batch(job['drafts'],DATA/'backups')
                job['state']='적용 완료'
            elif action=='undo' and job['state']=='적용 완료':
                if job.get('artifact'):
                    autopilot.undo(job)
                else:
                    projects.undo_batch(job['records'],DATA/'backups')
                job['state']='복원 완료'
            else:
                raise HTTPException(409,'이미 처리했거나 변경할 수 없는 작업입니다.')
        except (ValueError,OSError) as exc:
            raise HTTPException(409,str(exc))
        checkpoint(job,job['state'])
        return detail(key)


@app.get('/files')
def browse(project:str,q:str='*',name:str=''):
    try:
        if name:
            projects.search(project,name,[name])
            return projects.load(dict(project=project,file=name))[3]
        return projects.search(project,q or '*',browse=True)
    except (ValueError,OSError) as exc:
        raise HTTPException(400,str(exc))


@app.get('/metrics')
def metrics():
    return services.metrics()


@app.post('/skill')
def skill(body:dict):
    return services.import_skill(body.get('url',''))


@app.post('/check')
def check(body:dict):
    try:
        return checks.run(body['project'],body['kind'])
    except (KeyError,OSError,ValueError) as exc:
        raise HTTPException(400,str(exc))


@app.post('/publish/{key}')
def publish(key:str,body:dict):
    try:
        return dict(url=services.publish(get(key),body))
    except (KeyError,OSError,ValueError) as exc:
        raise HTTPException(400,str(exc))


@app.get('/verified/{key}')
def verified_download(key:str):
    job=get(key)
    path=verified.location(DATA,key)
    if not path.is_file():
        raise HTTPException(404,'보관된 검사 통과본이 없습니다.')
    name='project-draft' if job.get('artifact') else 'changed-files'
    return FileResponse(path,filename=f'{name}-{key[:8]}.zip',media_type='application/zip',
                        headers={'Cache-Control':'no-store'})


@app.get('/preview/{key}')
def preview(key:str,index:int):
    drafts=get(key).get('drafts',[])
    if not 0<=index<len(drafts):
        raise HTTPException(404,'미리보기가 없습니다.')
    return dict(text=drafts[index]['draft'])


@app.post('/model')
def model_action(body:dict):
    name=body.get('model')
    with lock:
        if any(j['state'] in ('진행 중','취소 중') for j in history()):
            raise HTTPException(409,'실행 중인 작업이 끝난 뒤 변경하세요.')
        if name==team.Q4 or name not in team.ollama_models():
            raise HTTPException(400,'설치된 Ollama 모델만 선택하세요.')
        services.request(team.BASE+'generate',dict(model=name,stream=False,keep_alive='5m' if body.get('load') else 0),timeout=120)
        return dict(ok=True)


@app.post('/knowledge')
def knowledge(body:dict):
    try:
        hits,report=retrieval.retrieve(DATA,body['project'],body.get('query') or '프로젝트 구조',refresh=bool(body.get('refresh')),semantic=bool(body.get('semantic')))
        return dict(**report,excerpts=[h['excerpt'][:550] for h in hits])
    except (ValueError,OSError,KeyError) as exc:
        raise HTTPException(400,str(exc))


@app.post('/web-preview')
def web_preview(body:dict):
    try:
        project=body['project']
        drafts=[]
        if body.get('key'):
            job=get(body['key'])
            if job['project']!=project or not job.get('drafts'):
                raise ValueError('이 프로젝트의 수정안이 없습니다.')
            if job['state']!='적용 완료':
                drafts=job['drafts']
        return checks.run(project,'preview',drafts)
    except (ValueError,KeyError,OSError) as exc:
        raise HTTPException(400,str(exc))


class Follow(BaseModel):
    title:str=Field(min_length=1,max_length=3000)


@app.post('/follow/{key}')
def follow(key:str,body:Follow):
    job=get(key)
    if job['state'] in ('진행 중','대기','취소 중'):
        raise HTTPException(409,'작업 종료 후 다시 보내세요.')
    project=job.get('artifact') if job.get('artifact') and job['state']=='적용 완료' else job['project']
    task=Task.model_validate(dict(job,title=body.title,parent=key,project=project,mode='질문',newFile='',check='',
                                  auto=False,allowCodex=False,repeat=0,due=0,priority=0,helpers=[]))
    return create(task)


@app.get('/source-version')
def source_version(project:str):
    import hashlib
    digest=hashlib.sha256()
    files=projects.catalog().get(project)
    if not files:
        raise HTTPException(400,'프로젝트를 찾을 수 없습니다.')
    for name in files:
        path=projects.ROOT/project/name
        try:
            info=path.stat()
        except OSError:
            continue
        digest.update(f'{name}:{info.st_mtime_ns}:{info.st_size}'.encode())
    return digest.hexdigest()


@app.get('/artifact/{key}')
def artifact(key:str):
    import tempfile
    from automation import webpreview
    job=get(key)
    if not job.get('autopilot') or not job.get('drafts'):
        raise HTTPException(404,'미리볼 결과물이 없습니다.')
    try:
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            autopilot.materialize(root,job['drafts'])
            return dict(html=webpreview.page(root,None if job.get('artifact') else projects.ROOT/job['project']))
    except (OSError,ValueError) as exc:
        raise HTTPException(400,str(exc))


@app.post('/versions/{key}')
def version(key:str,before:bool=False):
    """Prepare a historical file set as a new diff, never write on preview."""
    with lock:
        source=get(key)
        if source['state'] not in ('적용 완료','복원 완료') or not source.get('drafts'):
            raise HTTPException(409,'저장된 버전이 없습니다.')
        restoring=before
        project=source.get('artifact') or source['project']
        names=projects.catalog().get(project)
        if not names:
            raise HTTPException(409,'복원할 프로젝트가 없습니다.')
        drafts=[]
        diffs=[]
        try:
            for d in (source.get('snapshot',[]) if before else source['drafts']):
                name=d['target']['file']
                if name in names:
                    target=dict(project=project,file=name)
                    info=projects.load(target)[3]
                    target['version']=info['version']
                    before=info['source']
                else:
                    target=projects.new_target(project,name)
                    before=''
                if before.replace('\r\n','\n')==d['draft'].replace('\r\n','\n'):
                    continue
                drafts.append(dict(target=target,draft=d['draft']))
                diffs.append(dict(file=name,created=target.get('create',False),lines=list(difflib.unified_diff(
                    before.splitlines(),d['draft'].splitlines(),fromfile=name,tofile=name,lineterm=''))))
        except (OSError,ValueError,KeyError) as exc:
            raise HTTPException(409,str(exc))
        if not drafts:
            raise HTTPException(409,'현재 내용과 동일합니다.')
        now=time.time()
        j=dict(id=uuid.uuid4().hex,time=now,ended=now,project=project,title=('작업 전 복원 · ' if restoring else '버전 복원 · ')+source['title'][:280],
               restoreFrom=key,state='검토 대기',mode='수정안',engine='local',role=None,route=[],answers=[],files=[],
               models=source.get('models',[]),drafts=drafts,diffs=diffs,approved=True,autopilot=True,localOnly=True,
               final='이 버전에서 변경한 파일만 복원합니다. 현재 프로젝트에서 재검증되지 않았습니다. 변경 내용을 확인하세요.')
        checkpoint(j,'버전 비교 · 저장 전')
        return detail(j['id'])
