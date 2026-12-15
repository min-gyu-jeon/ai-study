"""Bounded automatic routing. No model output can enable external calls."""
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
    previous=[s for s in job.get('modelStats',[]) if s.get('role')==2]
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
        if writing and retry and team.CHAT_MODEL in available and model==team.Q4:
            model,reason=team.CHAT_MODEL,'오류 재검토'
        elif not job.get('modelsPinned') and role in (1,2,3,4):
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
    think=role in (2,3,4) and (job.get('thinking') or hard or retry>0 or (review and count>=3))
    return model,(job.get('effort') or effort) if effort else None,bool(think),reason


def review_groups(diffs,limit=9500):
    group={}
    size=0
    for file in diffs:
        name=file['file']
        text='\n'.join(file['lines'])
        for pos in range(0,len(text),limit):
            chunk=text[pos:pos+limit]
            if size+len(chunk)>limit or name in group:
                yield group
                group={}
                size=0
            group[name]=chunk
            size+=len(chunk)
    if group:
        yield group


def repair_targets(job,report,failure,originals):
    names=list(originals)
    direct=next((line for line in failure.splitlines() if re.search('수정.{0,5}파일|대상 파일',line)), '')
    exact=[n for n in names if n in direct] or [n for n in names if n in failure]
    suspects=report.get('failedFiles') or exact
    if not suspects:
        suspects=[n for n in names if n.endswith(('.css','.html'))] if '가로 넘침' in failure else []
    if not suspects:
        suspects=[n for n in names if n.endswith(('.js','.ts','.tsx','.jsx','.html'))] if report['kind']=='Playwright' else []
    if not suspects:
        suspects=names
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
