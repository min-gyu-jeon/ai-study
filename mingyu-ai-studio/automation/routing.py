"""Bounded automatic routing. No model output can enable external calls."""
import ast
import re
from agents import team


def experience(rows):
    scores={}
    for row in rows:
        if row.get('state') not in ('완료','적용 완료','검토 대기','보류','오류'):
            continue
        for key in {(x.get('role'),x['model']) for x in (row.get('modelStats') or []) if x.get('role') is not None}:
            count,good=scores.get(key,(0,0))
            scores[key]=(count+1,good+int(row['state'] in ('완료','적용 완료','검토 대기') and not row.get('repair')))
    return [dict(role=k[0],model=k[1],count=v[0],good=v[1]) for k,v in scores.items()]


def select(job,role,label,model,available):
    task=' '.join([job['title'],*job.get('directions',[])])
    count=len(job.get('plannedFiles',[]))
    hard=bool(re.search('아키텍처|대규모|복잡|마이그레이션|동시성|성능 최적화|전체 재설계',task)) or count>=6
    retry=job.get('repair',0)
    writing=label.startswith('작성 ·')
    review=label.startswith('결과 검토')
    previous=[s for s in job.get('modelStats',[]) if s.get('role') in (2,3,6,7,8)]
    codex_written=any(s.get('external') for s in previous)
    effort=None
    reason='역할 기본'
    if writing and (hard or retry>=2):
        effort,reason='high','복잡한 개발 또는 반복 오류'
    elif writing and count>=2:
        effort,reason='medium','다중 파일 구현'
    elif writing and re.search('구현|기능|개발|만들|제작',task):
        effort,reason='low','단일 기능 구현'
    elif (review and not codex_written and (hard or retry)) or (label=='업무 계획' and hard):
        effort,reason='high','고난도 계획·교차 검토'
    elif role==3 and hard:
        effort,reason='medium','복합 화면 설계'
    if not job.get('allowCodex') or job.get('localOnly') or job.get('externalDown') or job.get('calls',0)>=job.get('callLimit',0):
        effort=None
    if not effort:
        if label.startswith('팀 회의') and not job.get('modelsPinned') and team.Q4 in available:
            model,reason=team.Q4,'짧은 의견 · 빠른 모델'
        elif writing and not retry and not job.get('modelsPinned') and role in (0,3) and team.Q4 in available:
            model,reason=team.Q4,'문서·스타일 초안 · 빠른 모델'
        elif writing and retry and team.CHAT_MODEL in available and model==team.Q4:
            model,reason=team.CHAT_MODEL,'오류 재검토'
        elif not job.get('modelsPinned') and role in (1,2,3,4,6,7,8):
            records={s['model']:s for s in job.get('experience',[]) if s['role']==role and s['count']>=5 and s['model'] in available}
            if model in records:
                rate=lambda m:records[m]['good']/records[m]['count']
                best=max(records,key=rate)
                if rate(best)>rate(model)+.1:
                    model,reason=best,'최근 첫 시도 성공률'
        if review and previous and previous[-1]['model']==model:
            alt=next((m for m in (team.CHAT_MODEL,team.Q4) if m in available and m!=model),None)
            if alt:
                model,reason=alt,'다른 모델로 교차 검토'
    complexity=bool(re.search('아키텍처|복잡|마이그레이션|동시성|성능 최적화|전체 재설계',task))
    think=role in (2,3,4,6,7,8) and (job.get('thinking') or retry>0 or
            (writing and complexity and not label.endswith('.css')) or (review and (hard or count>=3)))
    return model,(job.get('effort') or effort) if effort else None,bool(think),reason


def review_groups(diffs,limit=15000):
    group={}
    size=0
    for file in diffs:
        name=file['file']
        text='\n'.join(file['lines'])
        # Korean text takes roughly twice the tokens of source code per character.
        step=limit if text.isascii() else int(limit/(1+sum(not c.isascii() for c in text)/len(text)))
        for pos in range(0,len(text),step):
            chunk=text[pos:pos+step]
            if size+len(chunk)>limit or name in group:
                yield group
                group={}
                size=0
            group[name]=chunk
            size+=len(chunk)
    if group:
        yield group


def imports(source,path):
    module=path.removesuffix('.py').removesuffix('/__init__').replace('/','.')
    try:
        nodes=list(ast.walk(ast.parse(source)))
    except SyntaxError:
        return False
    found=set()
    for node in nodes:
        if isinstance(node,ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node,ast.ImportFrom) and node.module:
            found.add(node.module)
            found.update(node.module+'.'+a.name for a in node.names)
    return module in found or ('.' in module and module.rsplit('.',1)[1] in found)


def signature(log):
    """Compare failures without timings, addresses and temporary paths."""
    log=re.sub(r'\bin \d+\.\d+s|\d+(?:\.\d+)?\s?ms\b|0x[0-9a-f]+|/tmp/\S+','',log)
    return re.sub(r'\s+',' ',log).strip()


def digest(log,limit=2400):
    """Keep the cause of every distinct failure instead of only the end of the log."""
    blocks=log.split('Traceback (most recent call last):')[1:]
    if not blocks:
        return log[-limit:]
    seen=[]
    for block in blocks:
        text=block.split('\n======')[0].split('\n------')[0].strip()
        if text not in seen:
            seen.append(text)
    share=max(300,limit//len(seen))
    return '\n\n'.join(t[-share:] for t in seen)[:limit]


def quick_question(job):
    """Plain questions skip planning. Anything that may ask for work is still planned."""
    title=job['title'].strip()
    if job.get('directions') or job.get('meeting') or job.get('forkProject') or len(title)>200:
        return False
    if re.search('만들|만드|추가|수정|고쳐|고치|구현|개발|변경|바꿔|바꾸|삭제|제거|지워|생성|작성|적용|리팩|저장|진행|이어서|계속|'
                 '테스트|검토|리뷰|디자인|조사|찾아|분석|회의|정리|보고|개선|고도화|설계|해결|해줘봐|fix|build|create|add|review',title,re.I):
        return False
    return bool(re.search(r'\?\s*$|뭐야|뭔데|뭐지|무엇|왜|어떻게|어때|누구|언제|어디|인가요|있을까|할까|알려|설명|맞아|아니야|거야|거임|잖아|추천',title))


def traceback_targets(log,names):
    # Earlier frames often include the importing test. Use the innermost project frame.
    targets=[]
    for block in log.split('Traceback (most recent call last):')[1:]:
        frames=[p for p in re.findall(r'File "/work/([^"]+\.py)", line \d+',block) if p in names]
        if frames and frames[-1] not in targets:
            targets.append(frames[-1])
    return targets


def repair_targets(job,report,failure,originals):
    names=list(originals)
    from automation import dependencies
    sources={d['target']['file']:d['draft'] for d in job.get('drafts',[])}
    named=[n for n in dependencies.defining(report.get('log') or failure,sources) if n in names]
    if report.get('kind')=='검토':
        # A held verdict lists the files to change on the line after [보류].
        lines=failure.splitlines()
        listed=[n for i,line in enumerate(lines[:-1]) if line.strip().startswith('[보류]') for n in names if n in lines[i+1]]
        if listed:
            job['suspects']=list(dict.fromkeys(listed))
            return job['suspects']
    if named and not report.get('failedFiles'):
        job['suspects']=named
        return named
    if not report.get('ok') and report.get('kind')=='python':
        targets=traceback_targets(report.get('log') or failure,names)
        if targets and all(owner(n)==7 for n in targets):
            # A failed assertion ends in the test file, but the defect is usually in what it calls.
            sources={d['target']['file']:d['draft'] for d in job.get('drafts',[])}
            called=[n for n in names if owner(n)!=7 and n.endswith('.py') and any(imports(sources.get(t,''),n) for t in targets)]
            if called:
                targets=called+targets if job.get('repeated') else called
        if targets:
            job['suspects']=targets
            return targets
    direct=next((line for line in failure.splitlines() if re.search('수정.{0,5}파일|대상 파일',line)), '')
    exact=[n for n in names if n in direct] or [n for n in names if n in failure]
    suspects=report.get('failedFiles') or exact
    if not suspects:
        suspects=[n for n in names if n.endswith(('.css','.html'))] if '가로 넘침' in failure else []
    if not suspects:
        suspects=[n for n in names if n.endswith(('.js','.ts','.tsx','.jsx','.html'))] if report['kind']=='Playwright' else []
    if not suspects:
        suspects=names
    if report.get('kind')!='검토':
        # Documentation never causes a failed check.
        suspects=[n for n in suspects if not n.endswith('.md')] or suspects
    if job.get('repair') and suspects==job.get('suspects') and not report.get('failedFiles'):
        suspects=list(dict.fromkeys(suspects+[x for n in suspects for x in job.get('dependencies',{}).get(n,[])]))
    job['suspects']=suspects
    return suspects


def lesson(report):
    """Store a fixed diagnostic category only, never copied project content."""
    if report.get('ok'):
        return None
    log=report.get('log','')
    if '가로 넘침' in log:
        return '모바일에서 고정 폭과 가로 넘침을 확인하세요.'
    if report.get('kind')=='Playwright':
        return '선택자와 이벤트, 동작 후 상태 표시를 함께 확인하세요.'
    if report.get('kind')=='구문 검사':
        return '작성 후 괄호, 따옴표, 들여쓰기와 파일 구문을 확인하세요.'
    if report.get('kind')=='python':
        return 'Python 테스트의 경계 조건과 예외 경로를 확인하세요.'
    return None


def project_lessons(rows,job):
    project=job.get('project')
    if not project or not job.get('projectMemory',True):
        return []
    prior=[s for row in rows if row.get('id')!=job.get('id') and (row.get('artifact') or row.get('project'))==project
           for s in row.get('lessons') or []]
    return list(dict.fromkeys(prior))[:3]


def owner(path):
    name=path.lower()
    base=name.split('/')[-1]
    if ('tests' in name.split('/') or base.startswith('test_') or
            re.search(r'(_test\.py|\.(spec|test)\.[jt]sx?)$',base)):
        return 7
    if name.endswith('.css'):
        return 3
    if name.startswith('benchmarks/') or re.search(r'(^|/)(llm|inference|ollama|model_server|gpu|benchmark)[_.]',name):
        return 8
    if name.endswith(('.jsx','.tsx','.html')) or (name.endswith(('.js','.ts')) and not name.startswith(('server/','backend/'))):
        return 6
    if name.endswith('.md'):
        return 0
    return 2


def build_request(title):
    """Only explicit creation requests. Leave advice, reviews and negation alone."""
    s=re.sub(r'\s+','',title.lower())
    if re.search(r'만들지|하지마|말고|방법|가능할|가능해|어떻게|기획만|설계만|추천|설명|예시|알려|조사만|검토만|아이디어|계획만|코드없이|\?',s):
        return False
    return bool(re.search(r'(프로젝트|웹앱|웹사이트|홈페이지|어플|앱|프로그램|사이트).{0,60}(만들어주|만들어줘|만들어봐|제작해줘|개발해줘|구현해줘|생성해줘)',s))
