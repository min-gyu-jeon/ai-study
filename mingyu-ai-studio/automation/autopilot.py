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
from automation import routing
from automation import checks, projects, webpreview


def decode(text):
    text = re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$', '', text)
    return json.loads(text)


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
    if job.get('recalled'):
        request['프로젝트 기억']=job['recalled']
    if job.get('directions'):
        request['목표']+='\n추가 지시 (충돌 시 최신 우선)\n'+'\n'.join(job['directions'])
    names = projects.catalog().get(job['project'],[])
    request['파일_목록'] = names[:150]
    saved=job.setdefault('stages',{})
    job['route'] = []
    job.setdefault('calls',0)

    def stage(role, label, data, instructions, parser=lambda text:text, conversation=False):
        model = job['models'][role]
        if conversation:
            model = team.chat_default(available,model)
        profile=next((p for p in job.get('profiles',[]) if p['role']==role and p.get('active')), {})
        notes=skills.guidance(job,role,task=not conversation)
        if role in (2,3,4) and job.get('appliedLessons'):
            notes+='\n지난 검사에서 발견한 주의점 · '+' '.join(job['appliedLessons'])
        instructions='\n'.join([profile.get('prompt','')[:1000],notes,instructions]).strip()
        if model not in available:
            model = leader
        model,effort,thinking,reason=routing.select(job,role,label,model,available)
        job['routeReason']=reason
        job['route'].append(role)
        job['role'] = role
        job.update(activeName=profile.get('name') or team.STAFF[role][0],activeModel=('Codex · '+effort if effort else model),
                   phase=label,phaseStarted=time.time())
        cacheable=label=='업무 계획' or label.startswith('팀 회의')
        if cacheable and label in saved:
            return parser(saved[label])
        checkpoint(job, label)
        transport_failed=False
        for attempt in range(2):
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
                        checkpoint(job,'Codex · '+effort+' · '+reason)
                        try:
                            _,result=manager.decide(data,model=job.get('codexModel',''),effort=effort,stage=instructions)
                            external=True
                            stats.update(external=True,effort=effort)
                        except ValueError:
                            job.update(externalDown=True,activeModel=model)
                            checkpoint(job,'Codex 연결 실패 · 로컬로 계속')
                    if not external:
                        job['activeModel']=model
                        result=team.ask(role,model,data,instructions=instructions,conversation=conversation,
                                        thinking=thinking,emit=emit if conversation else None,stats=stats,
                                        file_output=parser is file_content and (not attempt or not transport_failed))
                    used=('Codex '+(job.get('codexModel') or '기본')) if external else model
                finally:
                    job['stream']=''
                job.setdefault('modelStats',[]).append(dict(role=role,model=used,seconds=round(time.monotonic()-start,2),**stats))
                checkpoint(job,persist=False)
                value = parser(result)
                break
            except ValueError as exc:
                if attempt:
                    raise
                transport_failed='호출 실패' in str(exc)
                if parser is file_content and not transport_failed:
                    thinking=False
                    if not job.get('modelsPinned') and model==team.Q4 and team.CHAT_MODEL in available:
                        model=team.CHAT_MODEL
                        job['activeModel']=model
                if thinking and ('잘렸습니다' in str(exc) or '호출 실패' in str(exc)):
                    thinking=False
                    checkpoint(job,label+' · 응답 재시도 시 추론 끄기')
                data = dict(data,정정=str(exc)[:500])
                checkpoint(job, label+' · 재시도')
        job['answers'].append(dict(role=role,text=result,label=label,model=used,name=job['activeName']))
        if cacheable:
            saved[label]=result
        checkpoint(job, label+' 완료')
        return value

    def parse_plan(text):
        plan = decode(text)
        if not isinstance(plan,dict) or plan.get('intent') not in ('answer','edit','create','design','review'):
            raise ValueError('계획의 작업 종류를 확인할 수 없습니다.')
        if plan['intent'] in ('answer','design','review'):
            return plan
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
            filename(entry.get('path'))
            deps=entry.get('depends',[])
            if not isinstance(deps,list) or not all(isinstance(x,str) for x in deps):
                raise ValueError('depends는 파일명 배열입니다.')
            entry['goal']=entry['goal'][:220]
        if plan['intent']=='create' and not job.get('directions') and re.search(r'index\.html\s*(?:파일\s*)?(?:하나|한\s*개|한\s*파일|만)', request['목표'], re.I) and [e['path'] for e in entries]!=['index.html']:
            raise ValueError('요청대로 files에 index.html 하나만 넣으세요.')
        if len({entry['path'] for entry in entries}) != len(entries):
            raise ValueError('파일 경로가 중복됩니다.')
        list(batches(entries))
        validate_steps(plan.get('steps',[]))
        if any(e['path'].endswith(('.html','.jsx','.tsx')) for e in entries) and re.search('클릭|버튼을 누|장바구니에|입력하고',request['목표']):
            if not any(step['action'] in ('fill','click') for step in plan.get('steps',[])):
                raise ValueError('사용자 동작과 기대 결과를 steps에 포함하세요.')
        return plan

    plan = stage(5,'업무 계획',request,
                 'JSON 객체만 출력. intent는 질문/조사/제안이면 answer, 디자인 제안이면 design, 코드 검토이면 review, 명시적 기존 코드 수정이면 edit, '
                 '새 앱 제작이면 create. 팀 논의가 필요하면 meeting, 자료 조사나 근거 비교가 필요하면 research를 true로 지정. project에는 create일 때만 영문 슬러그. '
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
    job['meeting']=plan.get('meeting') is True or plan.get('research') is True or (building and len(plan['files'])>1)
    if job['meeting']:
        request['기획 의견']=stage(0,'팀 회의 · 기획',request,'담당자에게 전달할 필수 요건과 완료 기준을 400자 이내로 정리하세요.')[:700]
        if hits or plan.get('research') is True:
            request['자료 분석']=stage(1,'팀 회의 · 조사',request,'기획과 검색 근거를 대조해 개발 시 제약을 400자 이내로 전달하세요.')[:700]
        if building and any(x['path'].endswith(('.html','.css','.jsx','.tsx')) for x in plan['files']):
            request['디자인 지침']=stage(3,'팀 회의 · 디자인',request,'기획에 맞춰 화면 구성과 상호작용 기준을 400자 이내로 개발자에게 전달하세요.')[:700]
        request['검토 의견']=stage(4,'팀 회의 · 검토',request,'팀 의견의 충돌과 해결책, 테스트 조건을 400자 이내로 제안하세요.')[:700]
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
    groups=list(batches(plan['files']))
    job['batchCount']=len(groups)
    job['plan']=[dict(path=e['path'],goal=e['goal'],state='대기',batch=i)
                 for i,group in enumerate(groups,1) for e in group]
    request['계획']=plan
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
            originals[name]=(target,'')

    versions={n:t for n,(t,_) in originals.items()}
    if job.setdefault('baseTargets',versions)!=versions:
        raise ValueError('복구 시 원본 파일이 변경되었습니다. 새 요청으로 다시 계획하세요.')
    job['snapshot']=[dict(target=t,draft=text) for t,text in originals.values() if not t.get('create') and text.strip()]
    job['hasSnapshot']=bool(job['snapshot'])
    drafts={d['target']['file']:d for d in job.get('drafts',[])}
    job['webAvailable']=not creating and 'index.html' in names
    failure=job.get('lastFailure','')
    pending=job.setdefault('pendingFiles',list(originals))
    for retry in range(job.get('repair',0),3):
        job['repair']=retry
        for step in job['plan']:
            name=step['path']
            if name not in pending:
                step['state']='초안 완료' if name in drafts else '변경 없음'
                continue
            job['batch']=step['batch']
            step['state']='작성 중'
            target,original=originals[name]
            data=dict(request,파일=name,완료_기준=step['goal'],원본=original,
                      연관_변경={n:d['draft'][:max(240,6000//max(1,len(drafts)))] for n,d in drafts.items() if n!=name},
                      이전_초안=drafts.get(name,{}).get('draft',job.get('priorDrafts',{}).get(name,''))[:4000],검증_오류=failure)
            content=stage(2,'작성 · '+name,data,
                '이 파일의 완전한 내용을 JSON 객체 {"content":"전체 코드"}로만 출력. '
                '파일 경로와 계획의 인터페이스, steps의 선택자 및 동작을 지키세요. 현재 요청한 파일 하나만 작성하고 다른 파일이나 부연 설명을 출력하지 마세요.',file_content)
            if content.splitlines()!=original.splitlines():
                drafts[name]=dict(target=target,draft=content)
            else:
                drafts.pop(name,None)
            step['state']='초안 완료' if name in drafts else '변경 없음'
            job['drafts']=list(drafts.values())
            job['diffs']=[dict(file=n,created=d['target'].get('create',False),lines=list(difflib.unified_diff(
                originals[n][1].splitlines(),d['draft'].splitlines(),fromfile=n,tofile=n,lineterm=''))) for n,d in drafts.items()]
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
        lesson=routing.lesson(report)
        if lesson and job.get('projectMemory',True) and lesson not in job.setdefault('lessons',[]):
            job['lessons'].append(lesson)
        job.setdefault('reports',[]).append(report)
        job['answers'].append(dict(role=4,text=report['log'],label='자동 검증'))
        checkpoint(job,'검증 통과' if report['ok'] else '검증 실패')
        if report['ok']:
            groups=list(routing.review_groups(job['diffs']))
            verdicts=[]
            review_context={k:v for k,v in request.items() if k in ('목표','프로젝트_지침','계획')}
            review_context['저장_위치']=job.get('artifact') or job['project']
            review_context['경로_규칙']='모든 변경 파일 경로는 저장 위치 기준 상대 경로입니다. 승인 시 Studio가 프로젝트 루트에 저장하므로 폴더명을 경로 앞에 중복하지 않습니다.'
            for i,group in enumerate(groups,1):
                label='결과 검토' if len(groups)==1 else f'결과 검토 {i}/{len(groups)}'
                verdicts.append(stage(4,label,dict(review_context,검토_범위=f'{i}/{len(groups)}',변경안=group,검사=report['log'][-1200:]),
                          '사용자의 최신 명시적 목표와 이 변경 diff의 결함을 검토하세요. 팀의 선택 제안과 다른 묶음에 있는 내용은 보류 사유가 아닙니다. 첫 줄은 [승인] 또는 [보류]. 보류 시 둘째 줄은 수정 파일 목록만 적고 근거는 250자 이내로 쓰세요.'))
            held=[v for v in verdicts if v.strip().splitlines()[0]!='[승인]']
            verdict='\n'.join(held or verdicts)
            job['reviewParts']=len(groups)
            if verdict.strip().splitlines()[0]=='[승인]' or retry==2:
                break
            failure=verdict[:1600]
        else:
            failure=report['log'][-1600:]
        if retry<2:
            pending[:]=routing.repair_targets(job,report,failure,originals)
            job.update(lastFailure=failure,repair=retry+1)
            checkpoint(job,'자동 수정 '+str(retry+1)+'차 · '+', '.join(pending))
    job.pop('priorDrafts',None)
    if not report['ok']:
        job.update(state='보류',final='자동 검사에 실패했습니다.\n\n'+failure)
        return
    job.update(final=verdict,approved=verdict.strip().splitlines()[0]=='[승인]')
    job['state']='검토 대기' if job['approved'] else '보류'


def materialize(root,drafts):
    for item in drafts:
        path=root/filename(item['target']['file'])
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(item['draft'],encoding='utf-8')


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


def install(job):
    root=projects.ROOT/project_name(job['artifact'])
    root.mkdir()
    records=[]
    try:
        for item in job['drafts']:
            name=filename(item['target']['file'])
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


def undo(job):
    root=projects.ROOT/project_name(job['artifact'])
    expected={filename(d['target']['file']):hashlib.sha256(d['draft'].encode()).hexdigest() for d in job['drafts']}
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
