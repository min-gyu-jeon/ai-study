"""Bounded planning and file operations for Studio's automatic mode."""
import ast
import difflib
import hashlib
import json
import re
import tempfile
import time
from pathlib import Path

from agents import team, skills, manager
from automation import routing, dependencies, guidance
from automation import checks, projects, webpreview


def decode(text):
    text = re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$', '', text)
    return json.loads(text)


def first_object(text):
    """Planning replies sometimes append a note or a second object. Only the first one counts."""
    text=re.sub(r'^\s*```(?:json)?\s*','',text)
    start=text.find('{')
    if start<0:
        raise ValueError('JSON 객체가 없습니다.')
    return json.JSONDecoder().raw_decode(text[start:])[0]


def project_name(name):
    if not isinstance(name,str) or not re.fullmatch(r'[a-z][a-z0-9-]{1,49}',name):
        raise ValueError('새 프로젝트 이름은 영문 소문자로 시작하는 2~50자여야 합니다.')
    if name in projects.SKIP:
        raise ValueError('사용할 수 없는 프로젝트 이름입니다.')
    return name


def available_name(name):
    name=project_name(name)
    for i in range(1,1001):
        suffix='' if i==1 else '-'+str(i)
        candidate=name[:50-len(suffix)]+suffix
        path=projects.ROOT/candidate
        if not path.exists() and not path.is_symlink():
            return candidate
    raise ValueError('비어 있는 새 프로젝트 이름이 필요합니다.')


def file_content(text):
    try:
        data=decode(text)
    except json.JSONDecodeError as exc:
        raise ValueError('파일 응답 형식 오류 · 설명이나 추가 객체 없이 content 하나만 담은 JSON을 반환하세요.') from exc
    content=data.get('content') if isinstance(data,dict) and set(data)=={'content'} else None
    if not isinstance(content,str) or not content.strip() or len(content)>35000 or '\0' in content:
        raise ValueError('유효한 파일 본문이 필요합니다.')
    return content


def replace_unique(source,old,new):
    count=source.count(old)
    if old and count==1:
        return source.replace(old,new,1)
    if count>1:
        raise ValueError(f'old 문자열이 {count}곳에 있습니다. 앞뒤 줄을 포함해 한 곳만 가리키게 하세요 · {old[:80]}')
    # Models often drop trailing spaces or the base indentation. Accept that only when unambiguous.
    lines=source.splitlines(keepends=True)
    wanted=[line.strip() for line in old.strip('\n').splitlines()]
    if any(wanted):
        size=len(wanted)
        found=[i for i in range(len(lines)-size+1) if [line.strip() for line in lines[i:i+size]]==wanted]
        if len(found)==1:
            block=lines[found[0]:found[0]+size]
            indent=lambda line:line[:len(line)-len(line.lstrip())]
            actual,given=indent(block[0]),indent(old.strip('\n').splitlines()[0])
            fixed=[]
            for line in new.strip('\n').splitlines():
                if line.strip() and actual!=given:
                    line=actual+(line.removeprefix(given) if line.startswith(given) else line.lstrip())
                fixed.append(line)
            ending='\n' if block[-1].endswith('\n') and fixed else ''
            return ''.join(lines[:found[0]])+'\n'.join(fixed)+ending+''.join(lines[found[0]+size:])
    raise ValueError('old 문자열을 원문에서 찾지 못했습니다. 원문을 그대로 복사하세요 · '+old[:80])


def patch_content(text,source,optional=False):
    obj=decode(text)
    if not isinstance(obj,dict) or 'changes' not in obj:
        return file_content(text)
    changes=obj['changes']
    if optional and changes==[]:
        return source
    if not isinstance(changes,list) or not 1<=len(changes)<=8:
        raise ValueError('치환은 1~8개가 필요합니다.')
    for change in changes:
        if not isinstance(change,dict) or not isinstance(change.get('old'),str) or not isinstance(change.get('new'),str):
            raise ValueError('old와 new 문자열이 필요합니다.')
        source=replace_unique(source,change['old'],change['new'])
    return file_content(json.dumps({'content':source}))


def patch_schema(optional=False):
    change=dict(type='object',properties={k:dict(type='string') for k in ('old','new')},
                required=['old','new'],additionalProperties=False)
    return dict(type='object',properties=dict(changes=dict(type='array',items=change,minItems=0 if optional else 1,maxItems=8)),
                required=['changes'],additionalProperties=False)


def plan_schema(create):
    def obj(**properties):
        return dict(type='object',properties=properties,required=list(properties),additionalProperties=False)
    string=dict(type='string',maxLength=160)
    flag=dict(type='boolean')
    path=dict(type='string',pattern=r'^[a-zA-Z0-9_-]+(/[a-zA-Z0-9_-]+)*\.(py|js|jsx|ts|tsx|html|css|md|json)$')
    entry=obj(path=path,goal=string,depends=dict(type='array',items=path))
    action=obj(action=dict(type='string',enum=['fill','click','contains','absent']),selector=string,value=string)
    if create:
        return obj(intent=dict(type='string',enum=['create']),
                   project=dict(type='string',pattern='^[a-z][a-z0-9-]{1,49}$'),
                   files=dict(type='array',items=entry,minItems=1,maxItems=24),
                   steps=dict(type='array',items=action,maxItems=10))
    return obj(intent=dict(type='string',enum=['answer','edit','create','design','review']),
               project=dict(type='string',pattern='^([a-z][a-z0-9-]{1,49})?$'),
               meeting=flag,research=flag,
               files=dict(type='array',items=entry,maxItems=24),
               steps=dict(type='array',items=action,maxItems=10))


def filename(name):
    if not isinstance(name,str) or len(name)>160 or not re.fullmatch(r'[\w-]+(?:/[\w-]+)*\.(?:py|js|jsx|ts|tsx|html|css|md|json)',name):
        raise ValueError('지원하는 상대 파일 경로를 사용하세요.')
    if set(Path(name).parts)&projects.SKIP:
        raise ValueError('사용할 수 없는 파일 경로입니다.')
    return name


def batches(entries):
    """Stable dependency order, with at most six independent files per batch."""
    done=set()
    while len(done)<len(entries):
        ready=[e for e in entries if e['path'] not in done and set(e.get('depends',[]))<=done][:6]
        if not ready:
            raise ValueError('파일 의존성이 순환하거나 계획에 없는 파일을 참조합니다.')
        done.update(e['path'] for e in ready)
        yield ready


def untangle(entries):
    """Order is only a writing hint, so repair a bad order instead of planning again."""
    names={e['path'] for e in entries}
    for entry in entries:
        entry['depends']=[p for p in dict.fromkeys(entry.get('depends',[])) if p in names and p!=entry['path']]
    done=set()
    while len(done)<len(entries):
        waiting=[e for e in entries if e['path'] not in done]
        ready=[e for e in waiting if set(e['depends'])<=done]
        if not ready:
            loose=min(waiting,key=lambda e:len(set(e['depends'])-done))
            loose['depends']=[p for p in loose['depends'] if p in done]
            ready=[loose]
        done.update(e['path'] for e in ready)
    return entries


def validate_steps(steps):
    if not isinstance(steps,list) or len(steps)>10:
        raise ValueError('steps는 최대 10개입니다.')
    for step in steps:
        if (not isinstance(step,dict) or step.get('action') not in ('fill','click','contains','absent')
            or not isinstance(step.get('selector'),str) or not 1<=len(step['selector'].strip())<=150
            or not isinstance(step.get('value',''),str) or len(step.get('value',''))>120
            or (step['action'] in ('contains','fill') and not step.get('value','').strip())):
            raise ValueError('검증 동작과 CSS 선택자를 확인하세요.')
    if steps and steps[-1]['action'] not in ('contains','absent'):
        raise ValueError('마지막 동작은 결과 확인이 필요합니다.')


def advance(job, hits, checkpoint, history):
    available = team.models()
    leader = job['models'][5]
    if leader not in available and (team.CHAT_MODEL in available or team.Q4 in available):
        leader=team.chat_default(available,team.Q4)
        job['models'][5]=leader
        checkpoint(job,'총괄 모델 연결 실패 · '+leader+' 사용')
    if leader not in available:
        raise ValueError('자동 모드의 로컬 총괄 모델에 연결할 수 없습니다.')
    request = dict(목표=job['title'], 프로젝트=job['project'],
                   프로젝트_지침=job.get('memory',''), 이전_대화=history,
                   검색_근거={h['target']['file']:h['excerpt'][:1000] for h in hits})
    guide=guidance.attach(job,request)
    if guide:
        checkpoint(job,'AGENTS.md 적용 · '+str(len(guide))+'자')
    if job.get('recalled'):
        request['프로젝트 기억']=job['recalled']
    if job.get('directions'):
        request['목표']+='\n추가 지시 (충돌 시 최신 우선)\n'+'\n'.join(job['directions'])
    names = projects.catalog().get(job['project'],[])
    request['파일_목록'] = names[:150]
    fork=job.get('forkProject',False)
    if fork:
        request['확장 방식']='새 폴더에 원본 소스를 복사합니다. create로 계획하고 변경할 파일만 지정하세요.'
    continuing=bool(guide and not fork and re.fullmatch(
        r'(?:이어서|계속|남은작업)(?:개발|구현|진행|작업)?(?:해줘|해|해주세요)?[.!]*',
        re.sub(r'\s+','',request['목표'])))
    if continuing:
        request['작업 방식']='AGENTS.md에 따라 기존 파일을 확인하고 미완료 기능을 구현하세요. intent=edit, 변경 파일만 계획하세요.'
    explicit_build=not job['project'] and routing.build_request(request['목표'])
    if explicit_build:
        request['작업 방식']='실제 파일 생성 요청입니다. intent=create, project, files가 필요합니다. 조사도 필요하면 research=true로 설정하세요.'
    saved=job.setdefault('stages',{})
    quick=not explicit_build and not continuing and routing.quick_question(job)
    job['route'] = []
    job.setdefault('calls',0)

    def stage(role, label, data, instructions, parser=lambda text:text, conversation=False, *, writing=None, partial=False, optional=False, volatile=(), max_output=0):
        model = job['models'][role] if role<len(job['models']) else team.STAFF[role][2]
        if conversation:
            model = team.chat_default(available,model)
        profile=next((p for p in job.get('profiles',[]) if p['role']==role and p.get('active')), {})
        notes=skills.guidance(job,role,task=not conversation)
        if role in (2,3,4,6,7,8) and job.get('appliedLessons'):
            notes+='\n지난 검사에서 발견한 주의점 · '+' '.join(job['appliedLessons'])
        instructions='\n'.join([profile.get('prompt','')[:1000],notes,instructions]).strip()
        if model not in available:
            model = leader
        model,effort,thinking,reason=routing.select(job,role,label,model,available)
        job['routeReason']=reason
        job['route'].append(role)
        job['role'] = role
        job.update(activeName=profile.get('name') or team.STAFF[role][0],activeModel=(manager.NAME+' · '+effort if effort else model),
                   phase=label,phaseStarted=time.time())
        cacheable=label=='업무 계획' or label.startswith('팀 회의')
        if cacheable and label in saved:
            return parser(saved[label])
        checkpoint(job, label)
        transport_failed=False
        if partial and not optional:
            thinking=False
        planning=label=='업무 계획'
        attempts=4 if planning else 3 if writing is not None else 2
        for attempt in range(attempts):
            try:
                stats={}
                start=time.monotonic()
                last=0
                def emit(text):
                    nonlocal last
                    if time.monotonic()-last>=0.5:
                        last=time.monotonic()
                        job['stream']=text[-4000:]
                        checkpoint(job)
                try:
                    external=False
                    if effort and job['calls']<job['callLimit'] and not job.get('externalDown'):
                        job['calls']+=1
                        checkpoint(job,manager.NAME+' · '+effort+' · '+reason)
                        try:
                            _,result=manager.decide(data,model=job.get('codexModel',''),effort=effort,stage=instructions)
                            external=True
                            stats.update(external=True,effort=effort)
                        except ValueError:
                            job.update(externalDown=True,activeModel=model)
                            checkpoint(job,manager.NAME+' 연결 실패 · 로컬로 계속')
                    if not external and label=='팀 회의 · 조사':
                        result=team.research(model,data,max_output=max_output,job=job,available=available,checkpoint=checkpoint,
                                             optional=building,instructions=instructions,stats=stats)
                    elif not external:
                        job['activeModel']=model
                        full_retry=partial and attempt==2
                        guide=instructions
                        if full_retry:
                            guide+='\n이번에는 치환 목록 대신 {"content":"수정한 파일 전체"}만 출력하세요.'
                        result=team.ask(role,model,data,instructions=guide,conversation=conversation,
                                        thinking=thinking,emit=emit if conversation else None,stats=stats,
                                        volatile=(*volatile,'정정'),max_output=max_output,
                                        output_schema=(plan_schema(explicit_build) if planning and attempt<3
                                                       else patch_schema(optional) if partial and not full_retry else None),
                                        file_output=full_retry or (writing is not None and not partial and (not attempt or not transport_failed)))
                    used=(manager.NAME+' '+(job.get('codexModel') or '기본')) if external else stats.pop('model',model)
                finally:
                    job['stream']=''
                job.setdefault('modelStats',[]).append(dict(role=role,label=label,model=used,seconds=round(time.monotonic()-start,2),**stats))
                checkpoint(job,persist=False)
                value = parser(result)
                break
            except ValueError as exc:
                partial_text=exc.partial.strip() if isinstance(exc,team.IncompleteResponse) else ''
                verdict_ready=label.startswith('결과 검토') and partial_text.startswith(('[승인]','[보류]'))
                advisory=label.startswith('팀 회의') and label!='팀 회의 · 조사'
                if verdict_ready or (advisory and (partial_text or attempt+1>=attempts)):
                    # Advice is optional and a verdict comes first, so a cut-off tail must not end the job.
                    result=value=partial_text or '의견 없음 · 응답을 받지 못했습니다.'
                    used=model
                    checkpoint(job,label+' · 일부 응답으로 계속')
                    break
                if attempt+1>=attempts or label=='팀 회의 · 조사':
                    raise
                if planning:
                    if not job.get('modelsPinned'):
                        model=next((m for m in (team.Q4,team.CHAT_MODEL) if m!=model and m in available),model)
                    effort=None
                    if attempt>=1:
                        instructions+=' 최소 실행 단위로 다시 계획하세요. 명시된 파일 수가 없으면 1~4개로 간소화하고 의존성 순으로 작성하세요.'
                if writing is not None:
                    writing['retryReason']=str(exc)[:120]
                transport_failed='호출 실패' in str(exc)
                if label.startswith('작성 ·') and not transport_failed:
                    thinking=False
                    if not job.get('modelsPinned'):
                        model=next((m for m in (team.Q4,team.CHAT_MODEL) if m!=model and m in available),model)
                        job['activeModel']=model
                if thinking and (isinstance(exc,team.IncompleteResponse) or '잘렸습니다' in str(exc) or '호출 실패' in str(exc)):
                    thinking=False
                    checkpoint(job,label+' · 응답 재시도 시 추론 끄기')
                data = dict(data,정정=str(exc)[:500])
                checkpoint(job,f'{label} · 자동 재시도 {attempt+1}/{attempts-1} · {model} · {str(exc)[:160]}')
        job['answers'].append(dict(role=role,text=result,label=label,model=used,name=job['activeName']))
        if cacheable:
            saved[label]=result
        checkpoint(job, label+' 완료')
        return value

    def parse_plan(text):
        plan = first_object(text)
        if not isinstance(plan,dict) or plan.get('intent') not in ('answer','edit','create','design','review'):
            raise ValueError('계획의 작업 종류를 확인할 수 없습니다.')
        if continuing and plan['intent']!='edit':
            raise ValueError('이어서 개발하는 요청입니다. edit 계획과 변경할 파일이 필요합니다.')
        if explicit_build and plan['intent']!='create':
            raise ValueError('신규 프로젝트 생성 요청입니다. create와 실행 가능한 파일 계획이 필요합니다.')
        if plan['intent'] in ('answer','design','review'):
            return plan
        if plan['intent']=='create' and job['project'] and not fork and not routing.build_request(request['목표']) and not plan.get('project'):
            plan['intent']='edit'
        if fork and plan['intent']=='edit':
            plan.update(intent='create',project='studio-extension')
        if plan['intent']=='edit' and not job['project']:
            raise ValueError('기존 프로젝트를 수정하려면 먼저 프로젝트를 선택해야 합니다.')
        if plan['intent']=='create':
            project_name(plan.get('project'))
        entries = plan.get('files')
        if not isinstance(entries,list) or not 1<=len(entries)<=24:
            raise ValueError('파일 계획은 1~24개여야 합니다.')
        for entry in entries:
            if not isinstance(entry,dict) or not isinstance(entry.get('goal'),str):
                raise ValueError('파일별 완료 조건이 필요합니다.')
            try:
                filename(entry.get('path'))
            except ValueError as exc:
                raise ValueError(f"파일 경로 오류 {str(entry.get('path'))[:100]!r} · {exc} 허용 확장자 py js jsx ts tsx html css md json") from exc
            deps=entry.get('depends',[])
            if not isinstance(deps,list) or not all(isinstance(x,str) for x in deps):
                raise ValueError('depends는 파일명 배열입니다.')
            entry['goal']=entry['goal'][:220]
        if plan['intent']=='create' and not job.get('directions') and re.search(r'index\.html\s*(?:파일\s*)?(?:하나|한\s*개|한\s*파일|만)', request['목표'], re.I) and [e['path'] for e in entries]!=['index.html']:
            raise ValueError('요청대로 files에 index.html 하나만 넣으세요.')
        if len({entry['path'] for entry in entries}) != len(entries):
            raise ValueError('파일 경로가 중복됩니다.')
        list(batches(untangle(entries)))
        page=any(e['path'].endswith(('.html','.jsx','.tsx','.js','.ts','.css')) for e in entries)
        interactive=any(e['path'].endswith(('.html','.jsx','.tsx')) for e in entries) and re.search('클릭|버튼을 누|장바구니에|입력하고',request['목표'])
        try:
            validate_steps(plan.get('steps',[]))
        except ValueError:
            if interactive:
                raise
            plan['steps']=[]
        if not page:
            plan['steps']=[]
        if interactive:
            if not any(step['action'] in ('fill','click') for step in plan.get('steps',[])):
                raise ValueError('사용자 동작과 기대 결과를 steps에 포함하세요.')
        return plan

    if quick:
        checkpoint(job,'질문으로 판단 · 계획 단계 생략')
    plan = dict(intent='answer') if quick else stage(5,'업무 계획',request,
                 'JSON 객체만 출력. intent는 질문/조사/제안이면 answer, 디자인 제안이면 design, 코드 검토이면 review, 명시적 기존 코드 수정이면 edit, '
                 '선택 프로젝트 확장·고도화는 edit, 독립적인 새 앱 제작 또는 명시적 새 폴더 복제만 create. 팀 논의가 필요하면 meeting, 자료 조사나 근거 비교가 필요하면 research를 true로 지정. project에는 create일 때만 영문 슬러그. '
                 '파일은 프로젝트명 접두사 없이 상대 경로만 사용. 영문, 숫자, 밑줄, 하이픈과 폴더 구분자만 쓰고 확장자는 py js jsx ts tsx html css md json 중 하나. '
                 '숨김 폴더, 설정용 점 파일, requirements.txt, yml, yaml, sh, 디렉터리 항목은 제외. 실행 지침은 README.md에 기록하세요. '
                 '파일 수가 지정되지 않으면 핵심 동작에 필요한 최소 파일로 구성하고 steps는 비대화형이면 []로 지정하세요. '
                 'files에는 순서대로 최대 24개 {"path":"파일","goal":"완료 기준","depends":[]}. '
                 'depends에는 이 계획 내 선행 파일 경로만 넣으세요. 파일 수나 이름 지정은 반드시 준수. 단일 index.html 요청은 CSS와 JS를 HTML에 포함하세요. 새 웹은 외부 의존성 없이 작성하고, '
                 '상호작용 웹은 steps에 완료 기준을 검증할 순차 동작 최대 10개를 넣으세요. 예시 [{"action":"fill","selector":"#q","value":"사과"},{"action":"click","selector":"#add"},{"action":"contains","selector":"#list","value":"사과"}]. CSS 선택자 사용. 마지막은 contains 또는 absent. '
                 '새 Python 프로그램은 표준 라이브러리와 테스트 파일을 포함하세요.',parse_plan)
    if plan['intent']=='create':
        original=plan['project']
        unique=available_name(original)
        if original!=unique:
            plan['project']=unique
            saved['업무 계획']=json.dumps(plan,ensure_ascii=False)
            job['artifact']=unique
            checkpoint(job,'기존 폴더 보존 · 새 프로젝트 '+unique)
    intent=plan['intent']
    job['mode']={'design':'디자인','review':'코드 검토','answer':'질문'}.get(intent,'수정안')
    building=intent in ('create','edit')
    if building:
        request['계획']=plan
    job['plannedFiles']=[x['path'] for x in plan['files']] if building else []
    if explicit_build and re.search('깃허브|github|조사',request['목표'],re.I):
        plan['research']=True
    job['meeting']=job.get('meeting',False) or plan.get('meeting') is True or plan.get('research') is True or (building and len(plan['files'])>=4)
    if job['meeting']:
        request['기획 의견']=stage(0,'팀 회의 · 기획',request,'담당자에게 전달할 필수 요건과 완료 기준을 400자 이내로 정리하세요.',max_output=600)[:700]
        if hits or plan.get('research') is True:
            request['자료 분석']=stage(1,'팀 회의 · 조사',request,'기획과 검색 근거를 대조해 개발 시 제약을 400자 이내로 전달하세요.',max_output=600)[:700]
        if building and any(x['path'].endswith(('.html','.css','.jsx','.tsx')) for x in plan['files']):
            request['디자인 지침']=stage(3,'팀 회의 · 디자인',request,'기획에 맞춰 화면 구성과 상호작용 기준을 400자 이내로 개발자에게 전달하세요.',max_output=600)[:700]
        request['검토 의견']=stage(4,'팀 회의 · 검토',request,'팀 의견의 충돌과 해결책, 테스트 조건을 400자 이내로 제안하세요.',max_output=600)[:700]
        job['meetingEnded']=True
    if intent in ('answer','design','review'):
        role,label={'answer':(5,'질문 답변'),'design':(3,'디자인 제안'),'review':(4,'코드 검토')}[intent]
        job['final']=stage(role,label,request,'코드나 자료를 검토했다면 확인한 범위를 밝히세요.',conversation=intent=='answer')
        job['state']='완료'
        return

    creating=plan['intent']=='create'
    if creating:
        job['artifact']=plan['project']
    job['steps']=plan.get('steps',[])
    job['dependencies']={e['path']:e.get('depends',[]) for e in plan['files']}
    previous={s['path']:s for s in job.get('plan',[])}
    groups=list(batches(plan['files']))
    job['batchCount']=len(groups)
    job['plan']=[dict(path=e['path'],goal=e['goal'],state='대기',batch=i,role=routing.owner(e['path']),owner=team.STAFF[routing.owner(e['path'])][0])
                 for i,group in enumerate(groups,1) for e in group]
    request['계획']=plan
    for step in job['plan']:
        old=previous.get(step['path'],{})
        for key in ('seconds','retryReason'):
            if key in old:
                step[key]=old[key]
        override=next((p for p in job.get('profiles',[]) if p.get('active') and p.get('role')==step['role']),{})
        step['owner']=override.get('name') or step['owner']
    copied=dependencies.extension_sources(job['project'],names) if fork else {}
    if fork:
        versions={n:hashlib.sha256(s.encode()).hexdigest() for n,s in copied.items()}
        if job.setdefault('copyVersions',versions)!=versions:
            raise ValueError('확장 원본이 변경됐습니다. 다시 계획하세요.')
    originals={}
    for entry in plan['files']:
        name=entry['path']
        if not creating and name in names:
            projects.search(job['project'],name,[name])
            _,_,_,info=projects.load(dict(project=job['project'],file=name))
            if len(info['source'])>12000:
                raise ValueError(name+' 파일이 자동 편집 범위(1만 2천 자)를 넘습니다.')
            target=dict(project=job['project'],file=name,version=info['version'])
            originals[name]=(target,info['source'])
        else:
            target=dict(file=name,create=True) if creating else projects.new_target(job['project'],name)
            originals[name]=(target,copied.get(name,''))

    versions={n:t for n,(t,_) in originals.items()}
    if job.setdefault('baseTargets',versions)!=versions:
        raise ValueError('복구 시 원본 파일이 변경되었습니다. 새 요청으로 다시 계획하세요.')
    job['snapshot']=[dict(target=t,draft=text) for t,text in originals.values() if not t.get('create') and text.strip()]
    job['hasSnapshot']=bool(job['snapshot'])
    drafts={d['target']['file']:d for d in job.get('drafts',[])}
    if fork:
        for path,text in copied.items():
            if path not in originals:
                drafts[path]=dict(target=dict(file=path,create=True),draft=text)
        job['copiedFiles']=[n for n in copied if n not in originals]
    job['webAvailable']=(not creating or fork) and 'index.html' in names
    failure=job.get('lastFailure','')
    pending=job.setdefault('pendingFiles',list(originals))
    reports=job.get('reports',[])
    if pending and drafts and reports and job.get('repair') and reports[-1].get('kind')=='python':
        targets=routing.traceback_targets(reports[-1]['log'],originals)
        if targets and not set(pending).intersection(targets):
            pending.clear()
            checkpoint(job,'원인 파일 수정 완료 · 테스트 변경 전 재검증')
    max_repairs=5 if creating else 2
    strict=creating and not fork
    changing=('파일','완료_기준','원본','연관_변경','이전_초안','검증_오류')
    shared={k:v for k,v in request.items() if k!='파일_목록' and not (creating and k=='이전_대화')}
    context=project_sources(job) if not creating else {}
    baseline=set(dependencies.interfaces({**context,**{n:t for n,(_,t) in originals.items() if t}},job['plannedFiles']).values())
    def verify_interfaces(name,content):
        if not name.endswith('.py'):
            return
        current={**context,**{n:d['draft'] for n,d in drafts.items()},name:content}
        broken=[m for f,m in dependencies.interfaces(current,job['plannedFiles']).items() if f==name and m not in baseline]
        if broken:
            raise ValueError('다른 파일이 사용하는 메서드가 없어졌습니다. 기존 메서드와 별칭을 지우지 말고 유지하세요 · '+' / '.join(broken)[:400])
    def verify_imports(name,content):
        unknown=dependencies.external(content,originals) if strict and name.endswith('.py') else []
        if unknown:
            raise ValueError('표준 라이브러리와 계획된 내부 모듈만 사용할 수 있습니다. 사용할 수 없는 모듈 · '+', '.join(unknown))
    for retry in range(job.get('repair',0),max_repairs+1):
        job['repair']=retry
        for step in job['plan']:
            name=step['path']
            if name not in pending:
                step['state']='초안 완료' if name in drafts else '변경 없음'
                continue
            job['batch']=step['batch']
            step['state']='작성 중'
            target,original=originals[name]
            data=dict(shared,파일=name,완료_기준=step['goal'],원본=original,
                      이전_초안=drafts.get(name,{}).get('draft',job.get('priorDrafts',{}).get(name,''))[:4000],검증_오류=failure)
            started=time.monotonic()
            if retry:
                step['retryReason']=failure[:120]
            source=drafts.get(name,{}).get('draft',original)
            partial=bool(source)
            if partial:
                data['원본']=source
                data.pop('이전_초안',None)
            sources={n:d['draft'] for n,d in drafts.items() if n in originals}
            direct={n for n in job['dependencies'].get(name,[])}
            if routing.owner(name)==7:
                direct|={n for n in sources if routing.owner(n)!=7}
            if retry:
                direct|={n for n in sources if n in failure}
            data['연관_변경']=dependencies.related(name,sources,direct,max(600,min(5000,9000-dependencies.weight(data))))
            prompt='파일 경로, 인터페이스, steps를 지키세요. JSON 객체 {"content":"전체 코드"}만 출력하세요.'
            if partial:
                prompt='최소 수정으로 {"changes":[{"old":"원문에서 유일한 문자열","new":"대체 문자열"}]} 형태의 JSON만 출력하세요. 불가능하면 '+prompt
            optional=partial and bool(retry)
            if optional:
                prompt+=' 검증_오류의 원인이 이 파일에 있을 때만 고치고, 원인이 다른 파일이면 {"changes":[]}를 출력하세요.'
                if routing.owner(name)==7:
                    prompt+=' 테스트가 요청과 다르게 작성된 경우에만 테스트를 고치고 검사를 약화하지 마세요.'
            def parse_draft(text):
                content=patch_content(text,source,optional) if partial else file_content(text)
                try:
                    if name.endswith('.py'):
                        ast.parse(content,filename=name)
                        verify_imports(name,content)
                        verify_interfaces(name,content)
                    elif name.endswith('.json'):
                        json.loads(content)
                except SyntaxError as exc:
                    raise ValueError(str(exc)) from exc
                return content
            if strict and name.endswith('.py'):
                prompt+=' Python 표준 라이브러리와 계획된 내부 모듈만 사용하세요. requests, bs4 등 외부 패키지는 사용할 수 없습니다.'
            content=stage(step['role'],'작성 · '+name,data,prompt,parse_draft,writing=step,partial=partial,optional=optional,volatile=changing)
            step['seconds']=round(step.get('seconds',0)+time.monotonic()-started,2)
            if creating or content.splitlines()!=original.splitlines():
                drafts[name]=dict(target=target,draft=content)
            else:
                drafts.pop(name,None)
            step['state']='초안 완료' if name in drafts else '변경 없음'
            job['drafts']=list(drafts.values())
            job['diffs']=[dict(file=n,created=d['target'].get('create',False),lines=list(difflib.unified_diff(
                originals[n][1].splitlines(),d['draft'].splitlines(),fromfile=n,tofile=n,lineterm=''))) for n,d in drafts.items() if n in originals]
            job['draftVersion']=job.get('draftVersion',0)+1
            pending.remove(name)
            checkpoint(job,'초안 갱신 · '+name)
        job.update(role=4,activeName=team.STAFF[4][0],activeModel='로컬 검사',phase='자동 검증',phaseStarted=time.time())
        job['route'].append(4)
        checkpoint(job,'자동 검증 실행')
        try:
            report=verify(job,drafts,creating)
        except (ValueError,OSError,SyntaxError) as exc:
            report=dict(kind='자동 검사',ok=False,log=str(exc))
        report['seconds']=round(time.time()-job['phaseStarted'],2)
        lesson=routing.lesson(report)
        if lesson and job.get('projectMemory',True) and lesson not in job.setdefault('lessons',[]):
            job['lessons'].append(lesson)
        job.setdefault('reports',[]).append(report)
        job['answers'].append(dict(role=4,text=report['log'],label='자동 검증'))
        checkpoint(job,'검증 통과' if report['ok'] else '검증 실패')
        if report['ok']:
            groups=list(routing.review_groups(job['diffs']))
            if not groups:
                job.update(state='보류',approved=False,final='검토할 변경 사항이 없습니다.')
                return
            verdicts=[]
            review_context={k:v for k,v in request.items() if k in ('목표','프로젝트_지침','계획',guidance.FIELD)}
            review_context['전체 파일']=list(drafts)
            review_context['Python 공개 정의']={}
            for path,item in drafts.items():
                if path.endswith('.py'):
                    tree=ast.parse(item['draft'])
                    review_context['Python 공개 정의'][path]=[entry for node in tree.body
                        if isinstance(node,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)) and not node.name.startswith('_')
                        for entry in [node.name]+[node.name+'.'+m.name for m in getattr(node,'body',[]) if isinstance(node,ast.ClassDef)
                                                  and isinstance(m,(ast.FunctionDef,ast.AsyncFunctionDef))]][:40]
            review_context['실제 검사 결과']=report['kind']+' 통과. 제공된 로그는 실행 결과이며 테스트하지 않은 동작은 추정하지 마세요.'
            review_context['저장_위치']=job.get('artifact') or job['project']
            review_context['경로_규칙']='모든 변경 파일 경로는 저장 위치 기준 상대 경로입니다. 승인 시 Studio가 프로젝트 루트에 저장하므로 폴더명을 경로 앞에 중복하지 않습니다.'
            for i,group in enumerate(groups,1):
                label='결과 검토' if len(groups)==1 else f'결과 검토 {i}/{len(groups)}'
                verdicts.append(stage(4,label,dict(review_context,검토_범위=f'{i}/{len(groups)}',변경안=group,검사=report['log'][-1200:]),
                          '사용자의 최신 명시적 목표와 이 변경 diff의 결함을 검토하세요. 팀의 선택 제안과 다른 묶음에 있는 내용은 보류 사유가 아닙니다. 전체 파일 목록과 공개 정의에 있는 구현을 누락으로 판단하지 마세요. 첫 줄은 [승인] 또는 [보류]. 보류 시 둘째 줄은 수정 파일 목록만 적고 근거는 250자 이내로 쓰세요. 보류는 변경안의 코드를 직접 인용해 잘못된 동작을 설명할 수 있을 때만 가능합니다. 확인하지 못한 추측이나 취향은 보류 사유가 아니라 참고 의견으로 쓰세요.',
                          volatile=('검토_범위','변경안','검사'),max_output=700))
            held=[v for v in verdicts if not approval(v)]
            verdict='\n'.join(held or verdicts)
            job['reviewParts']=len(groups)
            # A model review must not overwrite the version that passed deterministic checks.
            if held:
                job.update(approved=False,state='보류',
                           final=f"{report['kind']} 통과 · 검토 의견 {len(held)}건 · 초안 보존, 미저장\n\n"+verdict)
                return
            break
        failure=routing.digest(report['log'])
        if retry<max_repairs:
            if retry>=2 and report['kind']!='python':
                break
            same=sum(not old['ok'] and routing.signature(old['log'])==routing.signature(report['log']) for old in job['reports'][job.get('reportBase',0):-1])
            job['repeated']=same>0
            if same>1:
                checkpoint(job,'같은 검사 오류 3회 · 중복 수정 중지')
                break
            pending[:]=routing.repair_targets(job,report,failure,originals)
            job.update(lastFailure=failure,repair=retry+1)
            checkpoint(job,'자동 수정 '+str(retry+1)+'차 · '+', '.join(pending))
    job.pop('priorDrafts',None)
    if not report['ok']:
        job.update(state='보류',final='자동 검사에 실패했습니다.\n\n'+failure)
        return
    job.update(final=verdict,approved=True)
    job['state']='검토 대기' if job['approved'] else '보류'


def approval(text):
    """The verdict is the first line. Accept markdown or a trailing reason, never a missing verdict."""
    lines=text.strip().splitlines()
    first=re.sub(r'^[\s#*`>]+','',lines[0]) if lines else ''
    return first.startswith('[승인]') and '[보류]' not in first


def revisable(job):
    return bool(job.get('autopilot') and job['state']=='보류' and job.get('drafts') and job.get('plan')
                and 'stages' in job and job.get('reports') and job.get('revisionCount',0)<3)


def revise(job):
    """Give a held job another bounded round that starts from its last failure or review."""
    report=job['reports'][-1]
    feedback=job.get('lastFailure','') if not report['ok'] else job.get('final','')
    if not report['ok']:
        feedback=routing.digest(report['log'])
    originals=job['plannedFiles']
    job.update(repeated=True,reportBase=len(job['reports']),repair=1,lastFailure=feedback[:2400],
               revisionCount=job.get('revisionCount',0)+1)
    job['pendingFiles']=list(routing.repair_targets(job,report if not report['ok'] else dict(kind='검토',ok=False,log=feedback),feedback,originals))
    for key in ('approved','final','reviewParts'):
        job.pop(key,None)


def materialize(root,drafts):
    for item in drafts:
        path=root/filename(item['target']['file'])
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(item['draft'],encoding='utf-8')


def project_sources(job):
    """Existing Python files of the project, so unchanged tests count as callers."""
    result={}
    for name in projects.catalog().get(job.get('project'),[])[:300]:
        if not name.endswith('.py'):
            continue
        path=projects.ROOT/job['project']/name
        try:
            if path.resolve()==path and path.stat().st_size<=200_000:
                result[name]=path.read_text(encoding='utf-8')
        except (OSError,UnicodeError):
            continue
    return result


def verify(job,drafts,creating):
    if not drafts:
        raise ValueError('변경된 파일이 없습니다.')
    from agents import control
    failures={}
    for name,item in drafts.items():
        try:
            if name.endswith('.py'):
                ast.parse(item['draft'],filename=name)
            elif name.endswith('.json'):
                json.loads(item['draft'])
            elif name.endswith(('.js','.ts','.tsx','.jsx')):
                cmd=[webpreview.node(),'--check','--input-type=module']
                if not name.endswith('.js'):
                    cmd=[webpreview.node(),'-e',"require('esbuild').transformSync(require('fs').readFileSync(0,'utf8'),{loader:process.argv[1]})",name.rsplit('.',1)[1]]
                check=control.run(cmd,input=item['draft'],text=True,timeout=10,capture_output=True,
                                  cwd=Path(__file__).resolve().parents[1]/'frontend')
                if check.returncode:
                    raise ValueError(check.stderr[:550])
        except (ValueError,SyntaxError) as exc:
            failures[name]=str(exc)
    if failures:
        return dict(kind='구문 검사',ok=False,failedFiles=list(failures),log='\n'.join(n+' · '+e for n,e in failures.items()))
    problems=dependencies.diagnose(drafts,() if creating else projects.catalog().get(job['project'],[]))
    if problems:
        targets=[n for n in problems if n in job.get('plannedFiles',[])]
        return dict(kind='의존성 검사',ok=False,failedFiles=targets,log='\n'.join(problems.values()))
    sources={**(project_sources(job) if not creating else {}),**{n:d['draft'] for n,d in drafts.items()}}
    problems=dependencies.interfaces(sources,job.get('plannedFiles',[]))
    if problems:
        return dict(kind='인터페이스 검사',ok=False,failedFiles=[n for n in problems if n in job.get('plannedFiles',[])],
                    log='\n'.join(problems.values()))
    base=None if creating else projects.ROOT/job['project']
    logs=[]
    html=None
    if base and ((base/'frontend/node_modules/vite').is_dir() or (base/'node_modules/vite').is_dir()):
        result=checks.run(job['project'],'preview',list(drafts.values()))
        if not result['ok']:
            return result
        html=result['html']
        logs.append('Vite 빌드 통과')
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory)
        materialize(root,drafts.values())
        if job.get('forkProject'):
            parent=projects.ROOT/job['project']
            if any((parent/p/'node_modules/vite').is_dir() for p in ('frontend','.')):
                result=checks.run(job['artifact'],'preview',source_root=root,dependency_root=parent)
                if not result['ok']:
                    return result
                html=result['html']
                logs.append('확장 프로젝트 Vite 빌드 통과')
        if (creating and any(p.name.startswith('test_') for p in root.rglob('*.py'))) or (base and ((base/'tests').is_dir() or list(base.glob('test_*.py')))):
            result=checks.run(job['artifact'],'python',source_root=root) if creating else checks.run(job['project'],'python',list(drafts.values()))
            if not result['ok']:
                return result
            logs.append(result['log'])
        if html is None and ((root/'index.html').is_file() or (base and (base/'index.html').is_file())):
            html=webpreview.page(root,base)
        if html is not None:
            report=webpreview.browser(html,job.get('steps',[]))
            report['log']='\n'.join(logs+[report['log']])
            return report
        if logs:
            return dict(kind='실행 검사',ok=True,log='\n'.join(logs))
    return dict(kind='구문 검사',ok=True,log='파일 경로와 지원되는 구문을 검사했습니다. 실행 테스트는 구성되지 않았습니다.')


def install(job, *, validate=filename):
    root=projects.ROOT/project_name(job['artifact'])
    root.mkdir()
    records=[]
    try:
        for item in job['drafts']:
            name=validate(item['target']['file'])
            path=root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('x',encoding='utf-8') as fp:
                records.append(name)
                fp.write(item['draft'])
    except Exception:
        for name in reversed(records):
            (root/name).unlink()
        for base in sorted((p for p in root.rglob('*') if p.is_dir()),key=lambda p:len(p.parts),reverse=True):
            base.rmdir()
        root.rmdir()
        raise


def undo(job, *, validate=filename):
    root=projects.ROOT/project_name(job['artifact'])
    expected={validate(d['target']['file']):hashlib.sha256(d['draft'].encode()).hexdigest() for d in job['drafts']}
    if root.resolve()!=root or not root.is_dir():
        raise ValueError('생성한 프로젝트를 찾을 수 없습니다.')
    actual={str(p.relative_to(root)):p for p in root.rglob('*') if not p.is_dir() or p.is_symlink()}
    if set(actual)!=set(expected) or any(p.resolve()!=p or not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=expected[n] for n,p in actual.items()):
        raise ValueError('저장 이후 프로젝트가 변경되어 자동 복원할 수 없습니다.')
    for p in actual.values():
        p.unlink()
    for p in sorted(root.rglob('*'),key=lambda p:len(p.parts),reverse=True):
        p.rmdir()
    root.rmdir()
