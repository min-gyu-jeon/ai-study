"""Only reviewed guidance from pinned GitHub skills enters prompts."""
from pathlib import Path
REF='ecb02268b515947916b88e818aa253de7cab48e0'
ROOT=Path(__file__).parent/'github'/'skills'
RULES=[
 ('breakdown-feature-prd','요구사항 정의',[29],'사용자 문제, 필수 요건, 제외 범위와 확인 가능한 완료 기준을 구분하세요.'),
 ('build-evidence-map','근거 분석',[7,8],'제공된 근거의 출처, 반례와 확인되지 않은 부분을 구분하세요.'),
 ('structured-autonomy-implement','계획 기반 개발',[13],'현재 파일 목표와 연관 파일 인터페이스를 지키고 무관한 코드는 보존하세요.'),
 ('premium-frontend-ui','화면 설계',[18],'글자 위계, 반응형 배치, 키보드 접근성과 동작 감소를 고려하세요.'),
 ('breakdown-test','위험 기반 검증',[17,18],'경계·오류 경로와 회귀를 확인하고 재현 조건을 명시하세요. 실행 결과와 추정을 구분하세요.'),
 ('breakdown-plan','계획과 업무 분배',[16,17,19],'결과물을 의존성 순서대로 나누고 단계별로 검증 가능한 목표를 정하세요.')]
SPECIAL=[
 (0,'breakdown-epic-pm','기능 범위와 우선순위',[25,26,27],'기능을 사용자 목표와 우선순위로 나누세요.','기능 기획 요구사항 서비스 mvp'),
 (1,'doublecheck','출처 교차 검증',[23],'숫자와 사실을 근거와 대조하고 확인 불가한 항목을 표시하세요.','근거 분석 비교 조사 검증 자료'),
 (2,'refactor','리팩터링',[28],'기존 동작을 보존하며 변경 범위를 좁히세요.','리팩터 리팩토 refactor 구조 정리 개선'),
 (3,'web-design-reviewer','반응형 화면 검토',[122,123,124],'좁은 화면에서 잘림과 터치 영역을 확인하세요.','반응형 모바일 화면 웹 .html .css .tsx .jsx'),
 (4,'playwright-generate-test','웹 동작 테스트',[12],'입력과 클릭 전후의 기대 상태를 실제 검사 로그와 구분하세요.','클릭 브라우저 웹 .html .js .tsx .jsx'),
 (5,'create-architectural-decision-record','아키텍처 결정',[23,24],'기술 선택의 대안과 장단점, 결정 근거를 남기세요.','설계 아키텍처 기술스택 구조 adr'),
 (4,'pytest-coverage','Python 테스트 범위',[26],'미검증 경계 조건과 예외 분기를 찾으세요. 커버리지 수치를 추정하지 마세요.','파이썬 python pytest .py'),
 (2,'react-container-presentation-component','React 컴포넌트 설계',[82],'상태와 렌더링의 책임을 분리하세요.','리액트 react .tsx .jsx')]
BUILTINS=[]
for role,name,title,lines,guide,keywords in [(i,*r,'') for i,r in enumerate(RULES)]+SPECIAL:
    source=(ROOT/name/'SKILL.md').read_text(encoding='utf-8').splitlines()
    BUILTINS.append(dict(role=role,name=name,title=title,guide=guide,keywords=keywords,
        excerpt=' '.join(source[n] for n in lines),
        url=f'https://github.com/github/awesome-copilot/blob/{REF}/skills/{name}/SKILL.md'))

def guidance(job,role,task=True):
    parts={}
    context=' '.join([job['title'],*job.get('directions',[]),*job.get('plannedFiles',[]),*job.get('files',[])]).lower()
    for item in BUILTINS:
        if not task or item['role'] not in {role,{6:2,7:4,8:2}.get(role,role)} or item['name'] in job.get('disabledSkills',[]):
            continue
        if item['keywords'] and not any(k in context for k in item['keywords'].split()):
            continue
        parts[item['name']]=item['guide']+' '+item['excerpt']
    for s in job.get('skills',[]):
        if role in s['roles'] and (not s.get('keyword') or s['keyword'].lower() in job['title'].lower()):
            parts[s['name']]=s['text']
    for name in parts:
        use=dict(role=role,name=name)
        used=job.setdefault('usedSkills',[])
        if use not in used:
            used.append(use)
    return '\n'.join(parts.values())[:4000]
