"""Evidence collected from a mission copy. Never import a project's modules here."""
import ast
import importlib.util
import re
import sys
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin, unquote

from automation import checks, webpreview


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'script' and attrs.get('src'):
            self.links.append(attrs['src'])
        if tag == 'link' and 'stylesheet' in (attrs.get('rel') or '') and attrs.get('href'):
            self.links.append(attrs['href'])


def dependencies(files):
    names = {p.split('/')[0].removesuffix('.py') for p in files}
    aliases = {'PIL':'pillow','cv2':'opencv-python','yaml':'pyyaml','sklearn':'scikit-learn',
               'bs4':'beautifulsoup4','dotenv':'python-dotenv','dateutil':'python-dateutil'}
    declared = set(re.findall(r'(?m)^\s*([\w.-]+)',files.get('requirements.txt','').lower().replace('_','-')))
    for name, text in files.items():
        if not name.endswith('.py'):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            modules = []
            if isinstance(node, ast.Import):
                modules = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level:
                modules = [node.module]
            for module in modules:
                root = module.split('.')[0]
                package = aliases.get(root,root.lower().replace('_','-'))
                if root not in sys.stdlib_module_names and root not in names and package not in declared:
                    yield name, package


def inspect(folder, paths, rows, cards, report):
    files = {n:p.read_text(errors='replace') for n,p in paths.items()
             if n.endswith(('.py','.html','.js','.css','.txt','.toml')) and p.stat().st_size<500000}
    stages = [dict(name=report['kind'],ok=report['ok'],detail=report['log'][-1800:])]
    targets = []
    environment = []
    def add(name, ok, detail, *affected):
        stages.append(dict(name=name,ok=ok,detail=detail[:1400]))
        if ok is False:
            targets.extend(affected)

    mocks = [n for n,t in files.items() if 'test' in n and re.search(r'unittest.mock|\b(?:patch|MagicMock|monkeypatch|Mock)\b',t)]
    if mocks:
        add('모의 테스트 코드 포함',None,', '.join(mocks)+' · 실제 연동 증거에서 제외')
    if any(n.endswith('.py') for n in paths):
        missing = sorted(set(dependencies(files)))
        if 'pyproject.toml' in paths and 'requirements.txt' not in paths:
            add('설치 목록',None,'pyproject.toml 의존성은 수동 확인 필요')
        else:
            add('Python 설치 목록',not missing,'\n'.join(f'{n} → requirements.txt 누락 후보 {p}' for n,p in missing)
                or '정적 import 대조 완료 · 설치 여부와 버전 호환성은 별도 확인','requirements.txt',*(n for n,_ in missing))
    linked = set()
    for name, source in files.items():
        if not name.endswith('.html'):
            continue
        parser = Assets()
        try:
            parser.feed(source)
            links = [unquote(urlsplit(urljoin('/'+name,u)).path).lstrip('/') for u in parser.links
                     if not urlsplit(u).scheme and not urlsplit(u).netloc]
        except ValueError as exc:
            add('HTML 연결',False,str(exc),name)
            continue
        linked.update(links)
        absent = sorted(set(links)-paths.keys())
        add('HTML 연결 · '+name,not absent,('리소스 누락 '+', '.join(absent)) if absent else ', '.join(links) or '외부 파일 참조 없음',name)
    if 'index.html' in paths and 'package.json' not in paths:
        for row in rows:
            name = row['file']
            if name.endswith(('.css','.js')) and name not in linked and '/' not in name and not any(
                    name in t for n,t in files.items() if n!=name and n.endswith(('.html','.css','.js'))):
                add('화면 연결',False,name+' 참조를 찾지 못함','index.html',name)
    entry = next((n for n in ('server.py','app.py','main.py','cli.py') if '__main__' in files.get(n,'')),None)
    web = entry and re.search(r'serve_forever|app\.run\(|uvicorn.run\(',files[entry])
    if entry:
        src = files[entry]
        spec = dict(projects='/api/projects' in src, xlsx='/api/export' in src and 'xlsx' in src,
                    ocr='/api/recognize' in src, role='?role=' in src)
        try:
            result = checks.run('workspace','python',source_root=folder,runtime=(entry,'web' if web else 'cli',spec))
            if spec['ocr'] and '실패 · /api/recognize HTTP 503' in result['log'] and not missing and not checks.ocr_ready():
                environment = [n for n in ('PIL','easyocr') if re.search(r'\b(?:from|import) '+n+r'\b',src)
                               and importlib.util.find_spec(n) is None]
                if environment:
                    add('실행 환경',False,'검사 환경에 설치되지 않은 모듈 · '+', '.join(environment))
            add('실제 실행 · '+entry+(' · HTTP' if web else ' --help'),result['ok'],result['log'] or '정상 종료',entry)
        except ValueError as exc:
            add('실제 실행',False,str(exc),entry)
    if not web and 'index.html' in paths:
        try:
            html = webpreview.page(folder)
            result = webpreview.browser(html)
            add('Playwright · 화면',result['ok'],result['log'],'index.html')
        except (ValueError, RuntimeError, OSError) as exc:
            add('Playwright',False,str(exc),'index.html')
    elif not entry:
        add('실제 실행',None,'지원되는 진입점 없음')
    for card in cards:
        if card.get('repair') or not card.get('files'):
            continue
        absent = [n for n in card['files'] if n not in paths]
        ok = False if absent and not card.get('optionalFiles') else None
        add('요구사항 · '+card['title'],ok,('파일 없음 '+', '.join(absent)) if absent else
            '파일 확인 · '+', '.join(card['files'])+' · 기능 충족 여부는 교차 검토 대상',*absent)
    failed = [s for s in stages if s['ok'] is False]
    log = '\n'.join(s['name']+' · '+s['detail'] for s in failed)
    if failed:
        advice = '실패 단계별로 재현하고 입력과 실제 출력을 비교하세요. '
        if '누락 후보' in log or 'ModuleNotFoundError' in log:
            advice += '설치 선언과 런타임 패키지를 구분하고 대체 동작으로 오류를 숨기지 마세요.'
        elif 'HTTP' in log:
            advice += '호출 URL, 서버 라우팅, 상태 코드와 응답 본문을 대조하세요.'
        elif '연결' in log:
            advice += 'HTML 참조와 실제 정적 파일 경로를 대조하세요.'
        else:
            advice += '최초 실패 지점과 이전 수정의 영향을 추적해 회귀 테스트를 추가하세요.'
        add('원인 재분석',None,advice)
        log += '\n'+advice
    return dict(ok=not failed,kind=report['kind'],log=(log or report['log'])[-3000:],stages=stages,
                environment=environment,targets=list(dict.fromkeys(targets))[:2])
