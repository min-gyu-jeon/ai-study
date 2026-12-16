"""Team office: Codex leads, Gemma and Qwen work locally.

Work happens on a copy of the project. Nothing reaches the real project until the
user approves the finished mission. Free members pull cards from the board; a member
that hits its usage limit hands the card back with notes so someone else continues.
"""
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from contextlib import closing
from pathlib import Path

from agents import control, manager, skills as copilot, team
from automation import autopilot, checks, dependencies, projects, routing

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/'database'
CODEX = str(Path.home()/'.local/bin/codex') if (Path.home()/'.local/bin/codex').is_file() else shutil.which('codex')
TIMEOUT = int(os.environ.get('STUDIO_CARD_TIMEOUT', 900))
TOOL_FILES = ('.py', '.js', '.jsx', '.ts', '.tsx', '.html', '.css', '.md', '.json', '.yaml', '.yml', '.toml', '.txt', '.sh')

MEMBERS = [
    dict(id='codex', name='Codex', title='팀장', kind='codex', model='', color='#10a37f'),
    dict(id='gemma', name='Gemma', title='직원', kind='local', model=team.CHAT_MODEL, color='#4f8ef7'),
    dict(id='qwen', name='Qwen', title='직원', kind='local', model=team.Q4, color='#8b5cf6'),
]
BY_ID = {m['id']: m for m in MEMBERS}

# Skills come from pinned copies of public GitHub repositories (agents/github/...).
# Codex reads the whole SKILL.md; local models get a short Korean guide to save tokens.
ANTHROPIC = Path(__file__).resolve().parents[1]/'agents'/'github'/'anthropic-skills'
ANTHROPIC_REF = (ANTHROPIC/'REF').read_text().strip() if (ANTHROPIC/'REF').is_file() else 'main'
WEB = 'html css jsx tsx vue svelte 화면 디자인 웹 ui ux 페이지 랜딩 스타일 레이아웃 버튼'
SKILLS = [
    dict(id='frontend-design', title='프론트엔드 디자인', repo='anthropics/skills', members=['codex', 'gemma', 'qwen'],
         keywords=WEB, path=ANTHROPIC/'frontend-design'/'SKILL.md',
         short='템플릿 같은 기본값을 피하고 주제에 맞는 색 4~6개, 글꼴, 배치를 먼저 정하세요. 강조는 한 곳에만 쓰고 반응형, 키보드 초점, 동작 줄이기 설정을 지키세요. 문구는 사용자가 이해하는 쉬운 말로 쓰세요.'),
    dict(id='webapp-testing', title='웹앱 테스트 (Playwright)', repo='anthropics/skills', members=['codex'],
         keywords='웹 브라우저 클릭 playwright e2e 화면 테스트 html jsx tsx', path=ANTHROPIC/'webapp-testing'/'SKILL.md',
         short='페이지가 다 그려진 뒤(networkidle) 요소를 찾고, 화면을 확인한 다음 동작을 검사하세요.'),
]
for item in copilot.BUILTINS:
    if item['name'] in ('pytest-coverage', 'refactor', 'breakdown-test', 'web-design-reviewer', 'react-container-presentation-component', 'structured-autonomy-implement'):
        SKILLS.append(dict(id=item['name'], title=item['title'], repo='github/awesome-copilot',
                           members=['codex', 'gemma', 'qwen'], keywords=item['keywords'],
                           path=copilot.ROOT/item['name']/'SKILL.md', short=item['guide']+' '+item['excerpt']))
SKILL_BY_ID = {k['id']: k for k in SKILLS}


def skill_url(item):
    ref = ANTHROPIC_REF if item['repo'] == 'anthropics/skills' else copilot.REF
    return f"https://github.com/{item['repo']}/blob/{ref}/skills/{item['id']}/SKILL.md"


def skills_for(member, mission, card):
    """Skills that fit this card, by file extension and words in the order."""
    text = ' '.join([mission['text'], card['title'], card['goal'], *card['files']]).lower()
    exts = {Path(f).suffix for f in card['files']}
    picked = []
    for item in SKILLS:
        if member not in item['members'] or item['id'] in mission.get('disabledSkills', []):
            continue
        words = item['keywords'].split()
        if any(w in text for w in words if not w.startswith('.')) or any(e and e.lstrip('.') in words for e in exts) or any(w in exts for w in words):
            picked.append(item)
    return picked[:3]


def skill_text(member, picked):
    if not picked:
        return ''
    full = BY_ID[member]['kind'] != 'local'
    parts = []
    for item in picked:
        body = item['short']
        if full and item['path'].is_file():
            body = item['path'].read_text(encoding='utf-8')[:12000]
        parts.append(f"## 스킬: {item['title']} ({item['repo']})\n{body}")
    return '\n\n'.join(parts)
lock = threading.RLock()
running = {}          # member id -> (mission id, card id)
logs = {m['id']: [] for m in MEMBERS}
quota = {}            # member id -> dict(five=..., week=..., fiveReset=..., weekReset=..., limited=..., checked=...)


class Limited(Exception):
    """The member ran out of its usage window."""


# ---------------------------------------------------------------- storage

def connect():
    db = __import__('sqlite3').connect(DATA/'studio.db', timeout=5)
    db.execute('CREATE TABLE IF NOT EXISTS missions(id TEXT PRIMARY KEY, created REAL, body TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS crew(id TEXT PRIMARY KEY, body TEXT)')
    return db


def save(mission):
    with lock, closing(connect()) as db, db:
        db.execute('INSERT OR REPLACE INTO missions VALUES(?,?,?)',
                   (mission['id'], mission['time'], json.dumps(mission, ensure_ascii=False)))


def load(key):
    with closing(connect()) as db:
        row = db.execute('SELECT body FROM missions WHERE id=?', (key,)).fetchone()
    if not row:
        raise KeyError(key)
    return json.loads(row[0])


def missions(limit=30):
    with closing(connect()) as db:
        return [json.loads(b) for (b,) in db.execute('SELECT body FROM missions ORDER BY created DESC LIMIT ?', (limit,))]


def remember_quota():
    with closing(connect()) as db, db:
        for key, value in quota.items():
            db.execute('INSERT OR REPLACE INTO crew VALUES(?,?)', (key, json.dumps(value)))


def restore():
    with closing(connect()) as db:
        for key, body in db.execute('SELECT id,body FROM crew'):
            quota[key] = json.loads(body)
        rows = [json.loads(b) for (b,) in db.execute('SELECT body FROM missions')]
    for mission in rows:
        changed = False
        for card in mission.get('cards', []):
            if card.get('who') == 'claude' and card['state'] in ('할 일', '진행'):
                card['who'] = 'codex'
                changed = True
            if card['state'] == '진행':
                card.update(state='할 일', owner=None)
                card.setdefault('notes', []).append('서버 재시작 · 다시 배정')
                changed = True
        if mission['state'] in ('계획 중', '검사 중', '보고 중'):
            mission['state'] = {'계획 중': '계획 대기', '검사 중': '진행', '보고 중': '진행'}[mission['state']]
            changed = True
        if changed:
            save(mission)


def note(mission, text):
    mission.setdefault('events', []).append(dict(time=time.time(), text=text[:300]))
    mission['events'] = mission['events'][-120:]


def log(member, mission, title, prompt, reply):
    entry = dict(time=time.time(), mission=mission, title=title[:120], prompt=prompt[:1500], reply=reply[:3000])
    with lock:
        logs[member] = (logs[member] + [entry])[-40:]


# ---------------------------------------------------------------- usage limits

def status(member, mission=None):
    """작업 중, 대기, 휴식(5시간 한도), 휴가(주간 한도), 연결 안 됨, 제외(로컬 전용 지시)."""
    m = BY_ID[member]
    if mission and mission.get('local') and m['kind'] != 'local':
        return '제외'

    if member in running:
        return '작업 중'
    q = quota.get(member, {})
    now = time.time()
    if q.get('weekReset', 0) > now and (q.get('week', 0) >= 0.99 or q.get('limited') == 'week'):
        return '휴가'
    if q.get('fiveReset', 0) > now and (q.get('five', 0) >= 0.99 or q.get('limited') == 'five'):
        return '휴식'
    if m['kind'] == 'local':
        return '대기' if selected(mission, member)['model'] in available() else '연결 안 됨'
    if not CODEX:
        return '연결 안 됨'
    return '대기'


_models = [0.0, []]


def available():
    if time.monotonic()-_models[0] > 20:
        _models[:] = [time.monotonic(), team.models()]
    return _models[1]


def find_limits(value):
    if isinstance(value, dict):
        if isinstance(value.get('rate_limits'), dict):
            return value['rate_limits']
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            found = find_limits(item)
            if found:
                return found
    return None


def codex_quota(thread=None):
    """Codex writes its usage windows into each saved session file. Reading it costs nothing."""
    base = Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex')/'sessions'
    try:
        files = sorted(base.rglob('*.jsonl'), key=lambda p: p.stat().st_mtime, reverse=True)[:20]
    except OSError:
        return
    if thread:
        files = [p for p in files if thread in p.name] or files
    for path in files:
        try:
            lines = path.read_text(errors='replace').splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            if '"rate_limits"' not in line:
                continue
            try:
                data = find_limits(json.loads(line))
            except ValueError:
                continue
            if not data:
                continue
            p, s = data.get('primary') or {}, data.get('secondary') or {}
            q = quota.setdefault('codex', {})
            q.update(checked=time.time(), plan=data.get('plan_type'),
                     five=(p.get('used_percent') or 0)/100, fiveReset=p.get('resets_at') or 0,
                     week=(s.get('used_percent') or 0)/100, weekReset=s.get('resets_at') or 0)
            reached = data.get('rate_limit_reached_type')
            if reached:
                q['limited'] = 'week' if re.search('second|week', str(reached)) else 'five'
            else:
                q.pop('limited', None)
            return


def model_options():
    choices = {'codex': {'': ['low', 'medium', 'high'], **manager.codex_catalog()}}
    for member in ('gemma', 'qwen'):
        names = [BY_ID[member]['model'], *available()]
        choices[member] = {
            name: (['fast', 'deep'] if name in (team.CHAT_MODEL, team.Q4) or name.startswith('qwen3:') else ['fast'])
            for name in names if name.startswith(('gemma', 'qwen')) and 'embed' not in name.lower()
        }
    return choices


def selections(settings, local):
    if set(settings) - BY_ID.keys():
        raise ValueError('팀원을 확인하세요.')
    choices = model_options() if settings else {}
    result = {}
    for member, info in BY_ID.items():
        if local and member == 'codex':
            continue
        value = settings.get(member, {})
        model = value.get('model', info['model'])
        effort = value.get('effort', '' if member == 'codex' else 'fast')
        if settings:
            levels = choices[member].get(model)
            if levels is None or (effort not in levels and not (member == 'codex' and not effort)):
                raise ValueError(info['name']+' 모델과 추론 강도를 다시 선택하세요.')
        result[member] = dict(model=model, effort=effort)
    return result


def selected(mission, member):
    return ((mission or {}).get('settings') or {}).get(member, dict(model=BY_ID[member]['model'], effort=''))


def codex_read(prompt, *, mission, system, schema=None):
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = None
        if schema:
            path = Path(tmp)/'schema.json'
            path.write_text(json.dumps(schema))
        reply = codex_call(system+'\n\n'+prompt, workspace(mission), 'read-only', mission=mission, schema=path)
        return autopilot.first_object(reply) if schema else reply


def codex_call(prompt, cwd, sandbox='workspace-write', *, mission=None, schema=None):
    if not CODEX:
        raise ValueError('Codex CLI를 찾지 못했습니다.')
    args = [CODEX, 'exec', '--json', '--skip-git-repo-check', '--ignore-user-config',
            '--sandbox', sandbox, '-C', str(cwd)]
    config = selected(mission, 'codex')
    if config['model']:
        args.extend(['--model', config['model']])
    if config['effort']:
        args.extend(['-c', 'model_reasoning_effort='+json.dumps(config['effort'])])
    if sandbox == 'read-only':
        args.extend(['--disable', 'shell_tool'])
    if schema:
        args.extend(['--output-schema', str(schema)])
    args.append('-')
    try:
        out = control.run(args, cwd=cwd, input=prompt, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise ValueError('Codex 응답 시간 초과') from exc
    thread, texts, errors = None, [], []
    for line in out.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get('type') == 'thread.started':
            thread = event.get('thread_id')
        item = event.get('item') or {}
        if item.get('type') == 'agent_message' and item.get('text'):
            texts.append(item['text'])
        if event.get('type') in ('error', 'turn.failed'):
            errors.append(json.dumps(event, ensure_ascii=False)[:400])
    with lock:
        codex_quota(thread)
        remember_quota()
    failure = ' '.join(errors)+out.stderr[-400:]
    if not texts and (re.search(r'usage limit|rate.?limit|quota', failure, re.I) or quota.get('codex', {}).get('limited')):
        with lock:
            quota.setdefault('codex', {}).setdefault('limited', 'five')
        raise Limited('Codex 사용 한도 도달')
    if out.returncode and not texts:
        raise ValueError('Codex 실행 실패 · '+failure[:300])
    return (texts[-1] if schema and texts else '\n'.join(texts)).strip()


def local_call(member, prompt_data, instructions, *, mission, schema=None, file_output=False):
    config = selected(mission, member)
    model = config['model']
    if model not in available():
        raise ValueError(BY_ID[member]['name']+' 서버에 연결할 수 없습니다.')
    return team.ask(2, model, prompt_data, instructions=instructions, output_schema=schema,
                    file_output=file_output, thinking=config['effort']=='deep', max_output=6000 if file_output else 2500)


# ---------------------------------------------------------------- workspace

def workspace(mission):
    return DATA/'workspaces'/mission['id']


def prepare(mission):
    folder = workspace(mission)
    folder.mkdir(parents=True, exist_ok=True)
    base = {}
    if mission.get('project'):
        names = projects.catalog().get(mission['project'], [])
        extra = [n for n in ('package.json', 'requirements.txt', 'pyproject.toml') if (projects.ROOT/mission['project']/n).is_file()]
        budget = 30_000_000
        for name in sorted(set(names+extra))[:600]:
            source = projects.ROOT/mission['project']/name
            if name.endswith('.ipynb') or source.is_symlink() or not source.is_file():
                continue
            raw = source.read_bytes()
            budget -= len(raw)
            if budget < 0:
                raise ValueError('프로젝트가 30MB를 넘어 팀 오피스에서 다룰 수 없습니다.')
            target = folder/name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
            base[name] = hashlib.sha256(raw).hexdigest()
    mission['base'] = base


def office_filename(name):
    if not isinstance(name, str) or len(name) > 4096 or any(
        not part or part.startswith('.') or part in projects.SKIP or '\\' in part
        or ':' in part or not part.isprintable() for part in name.split('/')
    ):
        raise ValueError(f'안전한 프로젝트 내부 경로가 아닙니다 · {name!r}')
    path = Path(name)
    if path.suffix not in TOOL_FILES and path.name not in ('Dockerfile', 'Makefile'):
        raise ValueError(f'팀 오피스에서 지원하지 않는 파일 형식입니다 · {name}')
    return name


def snapshot(folder):
    result = {}
    for path in folder.rglob('*'):
        rel = path.relative_to(folder)
        if path.is_file() and not path.is_symlink() and not any(p.startswith('.') or p in projects.SKIP for p in rel.parts):
            if path.suffix in TOOL_FILES or path.name in ('Dockerfile', 'Makefile'):
                result[office_filename(str(rel))] = path
    return result


def changes(mission):
    folder = workspace(mission)
    rows = []
    current = snapshot(folder) if folder.is_dir() else {}
    for name, path in sorted(current.items()):
        raw = path.read_bytes()
        if mission['base'].get(name) == hashlib.sha256(raw).hexdigest():
            continue
        try:
            text = raw.decode('utf-8')
        except UnicodeError:
            continue
        before = ''
        if name in mission['base'] and mission.get('project'):
            before = (projects.ROOT/mission['project']/name).read_text(encoding='utf-8', errors='replace')
        rows.append(dict(file=name, created=name not in mission['base'], draft=text,
                         lines=list(difflib.unified_diff(before.splitlines(), text.splitlines(), name, name, lineterm=''))))
    removed = [n for n in mission['base'] if n not in current]
    return rows, removed


# ---------------------------------------------------------------- mission flow

PLAN_SCHEMA = dict(type='object', additionalProperties=False, required=['summary', 'project', 'cards'], properties=dict(
    summary=dict(type='string'),
    project=dict(type='string'),
    cards=dict(type='array', maxItems=8, items=dict(type='object', additionalProperties=False,
        required=['title', 'goal', 'files', 'who', 'depends'], properties=dict(
            title=dict(type='string'), goal=dict(type='string'),
            files=dict(type='array', maxItems=6, items=dict(type='string')),
            who=dict(type='string', enum=['codex', 'gemma', 'qwen', 'any']),
            depends=dict(type='array', items=dict(type='integer')))))))

PLAN_RULES = ('당신은 Mingyu Studio 팀 오피스의 팀장입니다. 사용자 지시를 칸반 카드 1~8장으로 나누세요. '
              '팀원: codex(팀장, 설계와 구현, 테스트 담당), '
              'gemma(로컬, 문서·화면 문구·리뷰), qwen(로컬, 빠른 단일 파일 구현). 로컬 팀원은 한도가 없습니다. '
              'files에는 그 카드가 만들거나 고칠 상대 경로만 넣고, 같은 파일을 두 카드에 나누지 마세요. '
              'depends에는 먼저 끝나야 하는 카드 번호(0부터)만 넣으세요. who는 맞는 팀원 또는 any. '
              '짧은 질문은 카드 하나로 답하세요. 조사·추천·비교는 gemma의 사용자 관점 분석과 qwen의 기술 검토를 서로 독립된 카드로 나누세요. '
              '새 단일 파일 구현은 qwen, 문서와 화면 문구는 gemma가 맡습니다. '
              '카드 하나는 파일 1~2개만 맡고, 파일 하나는 300줄 이하로 설계하세요. '
              '코드를 바꾸면 unittest 테스트 카드를 codex에게 먼저 맡기고, 구현 카드는 테스트 카드에 depends로 연결하세요. '
              '테스트 파일은 최상위 tests/ 폴더에 test_*.py로 두고, 패키지 폴더에는 __init__.py를 포함하세요. '
              '기존 코드 수정, 버그 수정, 여러 파일에 걸친 구현은 codex에게 맡기세요. '
              'project는 새 프로젝트를 만들 때만 영문 소문자 슬러그, 기존 프로젝트 작업이면 빈 문자열. 한국어로 쓰세요.')


RESEARCH = re.compile(r'아이디어|추천|비교|장단점|조사|분석|찾아|알아봐|브레인스토밍|기획|제안|대안|brainstorm|research|compare|recommend', re.I)


def distribute(cards, mission):
    """Allocate independent work after validating the planner's file assignments."""
    if not any(c['files'] for c in cards) and RESEARCH.search(mission['text']):
        mission['research'] = True
        if len(cards) == 1:
            source = cards[0]
            roles = [('gemma', '사용자 관점과 후보 제안', '사용 목적과 실제 활용 사례를 기준으로 후보와 선택 근거를 제시하세요.'),
                     ('qwen', '기술 검토와 구현 가능성', '독립적으로 후보를 검토하고 구현 방법, 비용, 제약과 위험을 정리하세요.')]
            return [dict(source, id=i, who=member, title=title, goal=source['goal']+'\n'+goal,
                         depends=[], notes=[]) for i, (member, title, goal) in enumerate(roles)]
        for i, card in enumerate(cards):
            card['who'] = ('gemma', 'qwen')[i % 2]
    for card in cards:
        if card.get('hard') or len(card['files']) != 1:
            continue
        name = card['files'][0]
        if is_test(name):
            continue
        if name.endswith(('.md', '.txt', '.css', '.html')):
            card['who'] = 'gemma'
        elif name.endswith(CODE) and name not in mission['base']:
            card['who'] = 'qwen'
    return cards


def create(text, project='', to='leader', local=False, settings=None):
    if project and project not in projects.catalog():
        raise ValueError('프로젝트를 확인하세요.')
    if to != 'leader' and to not in BY_ID:
        raise ValueError('받는 사람을 확인하세요.')
    if local and to != 'leader' and BY_ID[to]['kind'] != 'local':
        raise ValueError('로컬 전용에서는 Gemma나 Qwen에게만 지시할 수 있습니다.')
    now = time.time()
    mission = dict(id=uuid.uuid4().hex, time=now, text=text.strip()[:4000], project=project, to=to, local=bool(local),
                   settings=selections(settings or {}, local), state='계획 대기', cards=[], events=[], base={})
    if to == 'leader' and not RESEARCH.search(text) and routing.quick_question(dict(title=text)):
        # a plain question needs no plan and no report: one member answers directly
        who = 'gemma' if local or status('codex') in ('휴식', '휴가', '연결 안 됨') else 'codex'
        mission.update(state='진행', quick=True, summary='질문 · 바로 답변',
                       cards=[dict(id=0, title=text.strip()[:80], goal=text.strip(), files=[], who=who, depends=[],
                                   state='할 일', owner=None, notes=[])])
    elif to != 'leader':
        mission.update(state='진행', summary=BY_ID[to]['name']+'에게 직접 지시',
                       cards=[dict(id=0, title=text.strip()[:80], goal=text.strip(), files=[], who=to, depends=[],
                                   state='할 일', owner=None, notes=[], fixed=True)])
    prepare(mission)
    note(mission, '지시 접수 · '+('팀장' if to == 'leader' else BY_ID[to]['name'])+(' · 로컬 전용' if local else ''))
    save(mission)
    return mission


def plan(mission, leader):
    files = sorted(mission['base'])[:200]
    request = '사용자 지시\n'+mission['text']+'\n\n프로젝트: '+(mission['project'] or '(없음 · 새로 만들기)')+'\n파일 목록\n'+'\n'.join(files)
    try:
        if leader == 'codex':
            data = codex_read(request, mission=mission, schema=PLAN_SCHEMA, system=PLAN_RULES)
        else:
            note(mission, 'Codex 대신 · '+BY_ID[leader]['name']+'가 계획')
            data = autopilot.first_object(local_call(leader, {'지시': request}, PLAN_RULES+' JSON만 출력하세요.', schema=PLAN_SCHEMA, mission=mission))
    finally:
        with lock:
            running.pop(leader, None)
    log(leader, mission['id'], '업무 계획', request, json.dumps(data, ensure_ascii=False))
    cards = data.get('cards') or []
    if not cards:
        cards = [dict(title=mission['text'][:80], goal=mission['text'], files=[], who='any', depends=[])]
    mission['summary'] = data.get('summary', '')
    if not mission['project'] and data.get('project'):
        mission['artifact'] = autopilot.available_name(re.sub(r'[^a-z0-9-]', '-', data['project'].lower()).strip('-')[:50] or 'team-project')
    cards = [dict(id=i, title=c['title'][:100], goal=c['goal'][:1500],
                  files=[f for f in c['files'] if re.fullmatch(r'[\w.-]+(?:/[\w.-]+)*', f) and '..' not in f][:6],
                  who=c['who'] if c['who'] in BY_ID or c['who'] == 'any' else 'any',
                  depends=[d for d in c['depends'] if isinstance(d, int) and 0 <= d < len(cards) and d != i],
                  state='할 일', owner=None, notes=[]) for i, c in enumerate(cards[:8])]
    mission['cards'] = distribute(arrange(cards, mission), mission)
    mission['planner'] = leader
    note(mission, BY_ID[leader]['name']+' 계획 · 카드 '+str(len(mission['cards']))+'장')


CODE = ('.py', '.js', '.jsx', '.ts', '.tsx', '.mjs')
HARD_WORDS = re.compile(r'버그|오류|에러|고쳐|수정|리팩터|리팩토|fix|bug|refactor|마이그레이션', re.I)


def is_test(name):
    base = Path(name).name
    return base.startswith('test_') or base.endswith('_test.py') or '.test.' in base or '.spec.' in base


def arrange(cards, mission):
    """Make the plan safe regardless of how well the planner followed the rules.

    Cards hold at most two files, test cards come first, hard cards go to Codex.
    """
    # split cards with more than two files; dependencies follow the pieces
    pieces, owner = [], {}
    for card in cards:
        groups = [card['files'][i:i+2] for i in range(0, len(card['files']), 2)] or [[]]
        for n, files in enumerate(groups):
            piece = dict(card, files=files, title=card['title'] if len(groups) == 1 else f"{card['title']} ({n+1}/{len(groups)})",
                         notes=[], origin=card['id'])
            owner.setdefault(card['id'], []).append(len(pieces))
            pieces.append(piece)
    for i, piece in enumerate(pieces):
        piece['id'] = i
        piece['depends'] = sorted({j for d in piece['depends'] for j in owner.get(d, []) if j != i})
    # tests first: add a test card when code changes and nobody writes tests
    code = [c for c in pieces if any(f.endswith('.py') and not is_test(f) for f in c['files'])]
    tests = [c for c in pieces if any(is_test(f) for f in c['files'])]
    if code and not tests and len(pieces) < 10:
        first = next(f for c in code for f in c['files'] if f.endswith('.py') and not is_test(f))
        folder = 'tests/' if any(n.startswith('tests/') for n in mission.get('base', {})) else ''
        name = folder+'test_'+Path(first).stem+'.py'
        if name not in mission.get('base', {}):
            card = dict(id=len(pieces), title='테스트 먼저 작성', files=[name], who='codex', depends=[], state='할 일', owner=None, notes=[],
                        goal=f"구현 전에 unittest로 {', '.join(sorted({f for c in code for f in c['files']}))}의 기대 동작을 검사하는 테스트를 작성하세요. "
                             '사용자 지시에 적힌 동작과 경계 조건만 검사하고, 아직 없는 함수 이름은 지시에 맞게 정하세요. 전체 지시: '+mission['text'][:600])
            pieces.append(card)
            tests = [card]
    impl = sorted({f for c in code for f in c['files'] if f.endswith('.py') and not is_test(f) and not f.endswith('__main__.py')})
    if tests and impl:
        paths = ', '.join(f"{f} → from {dotted(f)} import ..." for f in impl[:8])
        for c in tests:
            c['goal'] = c['goal']+'\n구현 파일과 import 경로 (반드시 이대로): '+paths+'. 테스트는 프로젝트 최상위 폴더에서 python -m unittest discover로 실행됩니다.'
    if tests:
        test_ids = {c['id'] for c in tests}
        for c in pieces:
            if c['id'] in test_ids:
                c['depends'] = [d for d in c['depends'] if d in test_ids and d < c['id']]
                if c['who'] in ('gemma', 'qwen', 'any'):
                    c['who'] = 'codex'
            elif c in code:
                c['depends'] = sorted(set(c['depends'])|test_ids)
    # hard cards: existing code, bug fixes, several code files
    for c in pieces:
        files = [f for f in c['files'] if f.endswith(CODE)]
        existing = [f for f in files if f in mission.get('base', {})]
        if existing or len(files) > 1 or (files and HARD_WORDS.search(c['title']+' '+c['goal'])):
            c['hard'] = True
            if c['who'] in ('gemma', 'qwen', 'any'):
                c['who'] = 'codex'
    return pieces


CARD_RULES = ('당신은 Mingyu Studio 팀 오피스의 팀원입니다. 현재 폴더는 프로젝트의 작업용 복사본이며 사용자가 승인하기 전에는 원본에 반영되지 않습니다. '
              '맡은 카드의 목표만 수행하고 다른 파일은 건드리지 마세요. 명령 실행이나 인터넷은 사용할 수 없습니다. '
              '끝나면 한 일, 바꾼 파일, 확인하지 못한 점을 한국어로 5줄 이내로 보고하세요.')


CODEX_RULES = CARD_RULES.replace('명령 실행이나 인터넷은 사용할 수 없습니다.',
                                 '명령은 이 폴더 안에서만 쓰고 인터넷은 사용할 수 없습니다. 파일을 고친 뒤 내용을 다시 열어 확인하세요.')


ABOUT = ('Mingyu Studio는 사용자의 컴퓨터에서 도는 AI 개발 도구입니다. 팀 오피스에서 Codex(팀장, Codex CLI), '
         'Gemma와 Qwen(로컬 모델)이 함께 일합니다. '
         '팀장이 지시를 칸반 카드로 나누면 쉬는 팀원이 카드를 가져가 프로젝트 복사본에서 작업하고, 카드마다 검사, 최종 테스트, '
         '자동 수리(최대 2회), 교차 검토를 거친 뒤 사용자가 승인하면 원본에 반영됩니다. 질문은 계획 없이 바로 답합니다. '
         '로컬 전용 모드에서는 Gemma와 Qwen만 일하고 외부로 아무것도 보내지 않습니다. 한도에 걸린 팀원은 쉬고 카드는 다른 팀원에게 인계됩니다.')


def card_prompt(mission, card):
    done = [f"- {c['title']} ({BY_ID.get(c.get('owner'), {}).get('name', '?')}): {c.get('result', '')[:300]}"
            for c in mission['cards'] if c['state'] == '완료']
    parts = (['이 도구에 대해 (사용자가 Studio 자체를 물으면 참고)\n'+ABOUT] if mission.get('quick') else [])+[
             '전체 지시\n'+mission['text'], '팀장 요약\n'+mission.get('summary', ''),
             f"내 카드 #{card['id']} {card['title']}\n목표: {card['goal']}",
             '담당 파일: '+(', '.join(card['files']) or '(파일 변경 없음 · 답변만)')]
    if done:
        parts.append('끝난 카드\n'+'\n'.join(done))
    if card.get('notes'):
        parts.append('이전 담당자의 인계 메모 (이어서 진행)\n'+'\n'.join(card['notes'][-4:]))
    return '\n\n'.join(parts)


def run_local(member, mission, card, folder, guide=''):
    reports = []
    for name in card['files'][:4]:
        path = folder/name
        if path.resolve() != path or not str(path).startswith(str(folder)):
            raise ValueError('허용되지 않은 경로 · '+name)
        source = path.read_text(encoding='utf-8') if path.is_file() else ''
        data = {'지시': card_prompt(mission, card), '파일': name, '원본': source}
        if guide:
            data['스킬'] = guide
        if source:
            reply = local_call(member, data, CARD_RULES+' 최소 수정으로 {"changes":[{"old":"원문에서 유일한 문자열","new":"대체 문자열"}]} JSON만 출력하세요.',
                               schema=autopilot.patch_schema(), mission=mission)
            content = autopilot.patch_content(reply, source)
        else:
            content = autopilot.file_content(local_call(member, data, CARD_RULES+' JSON 객체 {"content":"파일 전체"}만 출력하세요.', file_output=True, mission=mission))
        if name.endswith('.py'):
            compile(content, name, 'exec', dont_inherit=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        reports.append(name+' 작성')
    if not card['files']:
        rules = ('사용자 지시에 맞춰 본인 분석을 구체적으로 작성하세요. 검색하거나 실행했다고 주장하지 말고 확인이 필요한 사실을 구분하세요.'
                 if mission.get('research') else CARD_RULES)
        return local_call(member, {'지시': card_prompt(mission, card)}, rules, mission=mission)
    return ' · '.join(reports)


def sources(folder, limit=400_000):
    found = {}
    for name, path in sorted(snapshot(folder).items()):
        if name.endswith('.py') and path.stat().st_size < 200_000 and limit > 0:
            text = path.read_text(encoding='utf-8', errors='replace')
            limit -= len(text)
            found[name] = text
    return found


def original_sources(mission):
    if not mission.get('project'):
        return {}
    root = projects.ROOT/mission['project']
    return {n: (root/n).read_text(encoding='utf-8', errors='replace') for n in mission['base'] if n.endswith('.py') and (root/n).is_file()}


def dotted(path):
    return path.removesuffix('.py').removesuffix('/__init__').replace('/', '.')


def planned_files(mission, folder=None):
    names = set(mission.get('base', {}))|{f for c in mission['cards'] for f in c['files']}
    if folder is not None:
        names |= set(snapshot(folder))
    return names


def unresolved_imports(source, known):
    """Project imports in a test that point at no planned or existing file, with the right path when one exists."""
    import ast
    import sys as system
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            modules.add(node.module)
    py = {f for f in known if f.endswith('.py')}
    folders = {str(Path(f).parent) for f in py}
    problems = []
    for module in sorted(modules):
        top = module.split('.')[0]
        if top in system.stdlib_module_names:
            continue
        path = module.replace('.', '/')
        if any(f in py for f in (path+'.py', path+'/__init__.py', 'tests/'+path+'.py')) or path in folders or 'tests/'+path in folders:
            continue
        matches = [f for f in py if Path(f).stem == module.split('.')[-1] and not is_test(f)]
        if matches:
            problems.append(f"'{module}'를 가져오지만 그런 파일이 없습니다. 구현 파일은 {matches[0]}이니 'from {dotted(matches[0])} import ...'로 쓰세요.")
        elif any(Path(f).parts[0] == top or Path(f).stem == top for f in py):
            problems.append(f"'{module}' 경로에 해당하는 파일이 계획에 없습니다.")
    return problems


def cause(log, limit=1500):
    """The lines that say what broke, without unittest loader frames."""
    keep = []
    for line in log.splitlines():
        text = line.strip()
        if (re.match(r'(FAIL|ERROR):', text) or re.search(r'\w+(Error|Exception)\b', text) and not text.startswith('File "/python')
                or re.match(r'File "/(?:work|source)/', text) or text.startswith(('self.assert', 'assert', 'from ', 'import '))):
            if text not in keep:
                keep.append(text)
    return '\n'.join(keep)[:limit] or routing.digest(log, limit)


def failing_modules(log):
    names = set(re.findall(r'^(?:FAIL|ERROR): \w+ \(([\w.]+)\.\w+(?:\.\w+)?\)', log, re.M))
    names |= set(re.findall(r'Failed to import test module: ([\w.]+)', log))
    return {n.split('.')[0] if '.' in n and not n.startswith('tests.') else n for n in names}


def module_file(name, files):
    tail = name.split('.')[-1]+'.py'
    return next((f for f in files if f == name.replace('.', '/')+'.py' or Path(f).name == tail), None)


def verify_card(mission, card, folder):
    """Check one finished card right away. Returns a problem description or ''."""
    problems = []
    for name in card['files']:
        path = folder/name
        if not path.is_file():
            if card['files'] and not card.get('optionalFiles'):
                problems.append(f'{name} 파일이 만들어지지 않았습니다.')
            continue
        text = path.read_text(encoding='utf-8', errors='replace')
        if name.endswith('.py'):
            try:
                compile(text, name, 'exec', dont_inherit=True)
            except SyntaxError as exc:
                problems.append(f'{name} {exc.lineno}행 구문 오류 · {exc.msg}')
        elif name.endswith('.json'):
            try:
                json.loads(text)
            except ValueError as exc:
                problems.append(f'{name} JSON 오류 · {exc}')
    if problems:
        return '\n'.join(problems)
    tests = [f for f in card['files'] if f.endswith('.py') and is_test(f) and (folder/f).is_file()]
    known = planned_files(mission, folder)
    wrong = [f"{t}: {m}" for t in tests for m in unresolved_imports((folder/t).read_text(encoding='utf-8', errors='replace'), known)]
    if wrong:
        return '테스트가 가져오는 경로가 구현 파일과 다릅니다\n'+'\n'.join(wrong)[:900]
    code = [f for f in card['files'] if f.endswith('.py') and not is_test(f)]
    if not code:
        return ''
    current = sources(folder)
    baseline = set(dependencies.interfaces(original_sources(mission)).values()) if mission.get('project') else set()
    broken = [m for f, m in dependencies.interfaces(current).items() if f in code and m not in baseline]
    if broken:
        return '다른 파일이 호출하는 메서드가 없습니다 · '+' / '.join(broken)[:600]
    # run tests that import this card's files, once the test cards are done
    pending_tests = [c for c in mission['cards'] if c['id'] != card['id'] and c['state'] in ('할 일', '진행') and any(is_test(f) for f in c['files'])]
    unfinished = [f for c in mission['cards'] if c['id'] != card['id'] and c['state'] in ('할 일', '진행') for f in c['files'] if f.endswith('.py')]
    # tests that also need files from unfinished cards would fail for reasons outside this card
    related = [t for t, text in current.items() if is_test(t) and any(routing.imports(text, f) for f in code)
               and not any(routing.imports(text, f) for f in unfinished)]
    if pending_tests or not related:
        return ''
    try:
        report = checks.run(mission.get('project') or 'workspace', 'python', source_root=folder)
    except ValueError as exc:
        return '테스트 실행 실패 · '+str(exc)[:300]
    log = report.get('log', '')
    if report['ok'] or 'NO TESTS RAN' in log:
        # nothing ran: the layout is checked once more at the end
        return ''
    failing = {module_file(n, current) for n in failing_modules(log)}
    if failing & set(related) or not failing:
        return '관련 테스트 실패\n'+cause(log)
    return ''


def work(member, key, card_id):
    """Run one card in a worker thread. Limits hand the card back with a note."""
    with control.active(key+':'+str(card_id)):
        mission = load(key)
        card = mission['cards'][card_id]
        folder = workspace(mission)
        prompt = card_prompt(mission, card)
        picked = skills_for(member, mission, card)
        guide = skill_text(member, picked)
        started = time.time()
        try:
            kind = BY_ID[member]['kind']
            if kind == 'codex':
                result = codex_call(CODEX_RULES+('\n\n'+guide if guide else '')+'\n\n'+prompt, folder, mission=mission)
            else:
                result = run_local(member, mission, card, folder, guide)
            problem = verify_card(load(key), card, folder)
            outcome = ('검사 실패', problem) if problem else ('완료', result)
        except Limited as exc:
            outcome = ('한도', str(exc))
        except Exception as exc:  # noqa: BLE001 - a card failure must not stop the office
            outcome = ('실패', str(exc)[:400])
        log(member, key, f"#{card_id} {card['title']}", prompt, outcome[1])
        with lock:
            running.pop(member, None)
            mission = load(key)
            card = mission['cards'][card_id]
            card['seconds'] = round(card.get('seconds', 0)+time.time()-started, 1)
            card['skills'] = sorted(set(card.get('skills', []))|{k['id'] for k in picked})
            name = BY_ID[member]['name']
            if mission['state'] == '취소':
                card.update(state='취소', owner=None)
            elif outcome[0] == '완료':
                card.update(state='완료', result=outcome[1][:12000])
                note(mission, f"{name} · #{card_id} 완료")
            elif outcome[0] == '한도':
                card.update(state='할 일', owner=None)
                card['notes'].append(f"{name}: 사용 한도로 중단. 작업 폴더에 남은 변경을 확인하고 이어서 진행하세요.")
                card.setdefault('tried', []).append(member)
                note(mission, f"{name} 한도 도달 · #{card_id} 인계 대기")
            else:
                tried = card.setdefault('tried', [])
                tried.append(member)
                card['notes'].append(f"{name} {outcome[0]}: {outcome[1][:900]}")
                if len(tried) >= 2 or card.get('fixed'):
                    card.update(state='실패', owner=None, result=outcome[1][:2000])
                    note(mission, f"#{card_id} 실패 · {outcome[1][:120]}")
                else:
                    # the next attempt goes to a strong member, whoever was wanted before
                    card.update(state='할 일', owner=None, who='any', hard=True)
                    note(mission, f"{name} {outcome[0]} · #{card_id} 다른 팀원에게 인계")
            save(mission)


def suitable(member, card, mission):
    if card['state'] != '할 일':
        return False
    if any(mission['cards'][d]['state'] not in ('완료', '실패') for d in card['depends']):
        return False
    if card.get('fixed'):
        return card['who'] == member
    if member in card.get('tried', []) and len(card['tried']) < 3:
        return False
    if card.get('hard') and BY_ID[member]['kind'] == 'local' and 'codex' not in card.get('tried', []) and status('codex', mission) in ('대기', '작업 중'):
        # strong members are only busy, not gone: wait for them
        return False
    busy = {f for c in mission['cards'] if c['state'] == '진행' for f in c['files']}
    if busy & set(card['files']):
        return False
    wanted = card['who']
    if wanted in (member, 'any'):
        return True
    # Hand over only when the wanted member cannot take it now.
    return status(wanted, mission) in ('휴식', '휴가', '연결 안 됨', '제외')


REPAIRS = 2
REVIEW_SCHEMA = dict(type='object', additionalProperties=False, required=['verdict', 'issues'], properties=dict(
    verdict=dict(type='string', enum=['승인', '수정 필요']),
    issues=dict(type='array', maxItems=6, items=dict(type='object', additionalProperties=False,
        required=['file', 'quote', 'problem'], properties=dict(
            file=dict(type='string'), quote=dict(type='string'), problem=dict(type='string'))))))
REVIEW_RULES = ('당신은 다른 팀원이 쓴 변경을 검토합니다. 실제로 동작이 틀리거나 지시를 어긴 결함만 지적하세요. '
                '취향, 가능성, 추측은 지적하지 마세요. 지적할 때는 quote에 문제 코드 한 줄을 그대로 옮기고 problem에 이유와 고칠 방향을 한국어로 쓰세요. '
                '결함이 없으면 verdict는 승인, issues는 빈 배열입니다.')


def free(member, mission=None):
    return status(member, mission) == '대기'


def reviewer_for(mission):
    authors = {c.get('owner') for c in mission['cards'] if c['state'] == '완료' and c['files']}
    if authors & {'gemma', 'qwen'}:
        order = ['codex', 'gemma', 'qwen']
    elif authors == {'codex'}:
        order = ['gemma', 'qwen']
    else:
        order = ['gemma', 'qwen', 'codex']
    # everyone wrote something: the strongest free member still reviews the others' work
    return next((m for m in order if m not in authors and free(m, mission)), None) or next((m for m in ('codex', 'gemma', 'qwen') if free(m, mission)), None)


def review(mission, rows, folder):
    with lock:
        who = reviewer_for(mission)
        if who:
            running[who] = (mission['id'], 'review')
    if not who:
        note(mission, '교차 검토 생략 · 쉬는 팀원 없음')
        return dict(by=None, verdict='생략', issues=[])
    diff = '\n\n'.join('\n'.join(r['lines'])[:6000] for r in rows)[:16000]
    request = '사용자 지시\n'+mission['text']+'\n\n변경 내용 (unified diff)\n'+diff+'\n\n최종 검사: '+mission['check']['kind']+(' 통과' if mission['check']['ok'] else ' 실패')
    try:
        kind = BY_ID[who]['kind']
        if kind == 'codex':
            data = codex_read(request, mission=mission, schema=REVIEW_SCHEMA, system=REVIEW_RULES)
        else:
            data = autopilot.first_object(local_call(who, {'검토 자료': request}, REVIEW_RULES+' JSON만 출력하세요.', schema=REVIEW_SCHEMA, mission=mission))
    except Limited:
        note(mission, BY_ID[who]['name']+' 한도 도달 · 교차 검토 생략')
        return dict(by=who, verdict='생략', issues=[])
    except Exception as exc:  # noqa: BLE001
        note(mission, '교차 검토 실패 · '+str(exc)[:150])
        return dict(by=who, verdict='생략', issues=[])
    finally:
        with lock:
            running.pop(who, None)
    log(who, mission['id'], '교차 검토', request, json.dumps(data, ensure_ascii=False))
    drafts = {r['file']: r['draft'] for r in rows}
    issues, ignored = [], 0
    for item in (data.get('issues') or [])[:6]:
        quote = (item.get('quote') or '').strip()
        name = item.get('file', '')
        # an issue counts only when the quoted code really is in that file
        if name in drafts and len(quote) >= 4 and quote in drafts[name]:
            issues.append(dict(file=name, quote=quote[:200], problem=(item.get('problem') or '')[:400]))
        else:
            ignored += 1
    verdict = '수정 필요' if data.get('verdict') == '수정 필요' and issues else '승인'
    note(mission, f"{BY_ID[who]['name']} 교차 검토 · {verdict}"+(f" (근거 없는 지적 {ignored}건 제외)" if ignored else ''))
    return dict(by=who, verdict=verdict, issues=issues, ignored=ignored)


def repair_files(log, rows, folder):
    names = [r['file'] for r in rows]
    missing = re.findall(r"No module named '([\w.]+)'", log)
    if missing:
        drafts = {r['file']: r['draft'] for r in rows}
        importers = [n for n in names if is_test(n) and n.endswith('.py') and unresolved_imports(drafts[n], set(names))]
        if importers:
            return importers[:2]
    seen = []
    for path in re.findall(r'File "([^"]+)"', log):
        rel = re.split(r'/(?:work|source)/', path, maxsplit=1)[-1]
        if rel in names and rel not in seen:
            seen.append(rel)
    code = [n for n in seen if not is_test(n)]
    if not code:
        # an assertion failure only shows the test: fix what that test imports
        drafts = {r['file']: r['draft'] for r in rows}
        failing = {module_file(n, names) for n in failing_modules(log)} - {None}
        code = [n for n in names if n.endswith('.py') and not is_test(n) and not n.endswith(('__init__.py', '__main__.py'))
                and any(routing.imports(drafts.get(t, ''), n) for t in failing)]
    if not code:
        code = [n for n in names if n.endswith('.py') and not is_test(n) and not n.endswith(('__init__.py', '__main__.py'))]
    return (code or names)[:2]


def add_repair(mission, title, goal, files):
    mission['repairs'] = mission.get('repairs', 0)+1
    who = 'codex' if status('codex', mission) not in ('휴식', '휴가', '연결 안 됨', '제외') else 'any'
    card = dict(id=len(mission['cards']), title=f"{title} {mission['repairs']}/{REPAIRS}", goal=goal[:3000], files=files, who=who,
                depends=[], state='할 일', owner=None, notes=[], hard=True, repair=True, optionalFiles=True)
    mission['cards'].append(card)
    mission['state'] = '진행'
    note(mission, f"{card['title']} 카드 추가 · {BY_ID.get(who, {}).get('name', '누구나')}")


def finish(mission):
    folder = workspace(mission)
    rows, removed = changes(mission)
    report = dict(kind='변경 없음', ok=True, log='바뀐 파일이 없습니다.')
    if rows:
        tests = [p for p in folder.rglob('test_*.py')]
        problems = []
        for row in rows:
            if row['file'].endswith('.py'):
                try:
                    compile(row['draft'], row['file'], 'exec', dont_inherit=True)
                except SyntaxError as exc:
                    problems.append(f"{row['file']} {exc.lineno}행 · {exc.msg}")
        if problems:
            report = dict(kind='구문 검사', ok=False, log='\n'.join(problems))
        elif tests:
            try:
                report = checks.run(mission.get('project') or 'workspace', 'python', source_root=folder)
            except ValueError as exc:
                report = dict(kind='python', ok=False, log=str(exc))
        else:
            report = dict(kind='구문 검사', ok=True, log='Python 구문 확인 · 실행할 테스트가 없습니다.')
    mission['check'] = dict(kind=report.get('kind'), ok=report['ok'], log=report.get('log', '')[-3000:])
    mission['changed'] = [dict(file=r['file'], created=r['created'], lines=len(r['lines'])) for r in rows]
    mission['removed'] = removed
    if rows and not report['ok'] and mission.get('repairs', 0) < REPAIRS:
        files = repair_files(report.get('log', ''), rows, folder)
        hint = '\n'.join(m for f in files if is_test(f) for m in unresolved_imports((folder/f).read_text(encoding='utf-8', errors='replace'), {r['file'] for r in rows}))
        add_repair(mission, '검사 실패 수리', '최종 검사가 실패했습니다. 테스트를 약화하거나 지우지 말고 원인을 고치세요.\n'
                   +(hint+'\n' if hint else '')+cause(report.get('log', ''), 2000), files)
        return
    mission['review'] = None
    if rows and report['ok'] and mission.get('to') == 'leader':
        result = review(mission, rows, folder)
        mission['review'] = result
        if result['verdict'] == '수정 필요' and mission.get('repairs', 0) < REPAIRS:
            goal = '교차 검토에서 다음 결함이 나왔습니다. 지적된 부분만 고치고 기존 테스트가 계속 통과하게 하세요.\n'+'\n'.join(
                f"- {i['file']}: `{i['quote']}` · {i['problem']}" for i in result['issues'])
            add_repair(mission, '검토 의견 반영', goal, sorted({i['file'] for i in result['issues']})[:2])
            return
    result_limit = 3500 if mission.get('research') else 500
    lines = [f"#{c['id']} {c['title']} · {BY_ID.get(c.get('owner'), {}).get('name', '-')} · {c['state']}\n{c.get('result', '')[:result_limit]}"
             for c in mission['cards']]
    request = ('사용자 지시\n'+mission['text']+'\n\n카드 결과\n'+'\n\n'.join(lines)+
               '\n\n바뀐 파일: '+(', '.join(r['file'] for r in rows) or '없음')+
               '\n\n작업 위치: 작업용 복사본. 사용자가 승인하면 '+(f"프로젝트 {mission['project']}에 반영" if mission.get('project') else '새 프로젝트로 설치')+'됩니다.'+
               f"\n\nStudio가 직접 실행한 최종 검사 (사실로 취급): {report.get('kind')} {'통과' if report['ok'] else '실패'}\n{report.get('log', '')[-800:]}"+
               (f"\n\n교차 검토 ({BY_ID.get(mission['review']['by'], {}).get('name', '-')}): {mission['review']['verdict']}\n"+
                '\n'.join(f"- {i['file']}: {i['problem']}" for i in mission['review']['issues']) if mission.get('review') else '')+
               (f"\n\n자동 수리 {mission['repairs']}회 진행" if mission.get('repairs') else ''))
    rules = ('팀장으로서 사용자에게 보고서를 쓰세요. 결론 한 줄, 한 일, 바뀐 파일, 검사 결과, 사용자가 확인할 점 순서로 '
             '한국어 마크다운 15줄 이내. 검사 결과는 Studio가 직접 실행한 최종 검사를 근거로 쓰고, 카드 보고에만 있는 주장은 그렇다고 밝히세요. 확인하지 않은 것을 확인했다고 쓰지 마세요.')
    if mission.get('research') and not rows:
        request = '사용자 지시\n'+mission['text']+'\n\n팀원 분석\n'+'\n\n'.join(lines)
        rules = ('팀원 분석을 비교하고 중복과 오류를 걸러 사용자 질문에 직접 답하세요. 추천 순위와 근거, 제약, 다음 행동을 제시하세요. '
                 '인터넷에서 직접 확인하지 않은 정보와 추정은 명시하고 출처를 지어내지 마세요.')
    answers = [c for c in mission['cards'] if c['state'] == '완료' and c.get('result')]
    if not rows and len(mission['cards']) == 1 and answers:
        mission.update(report=answers[0]['result'], reporter=answers[0].get('owner'), state='완료')
        note(mission, '답변 완료')
        return
    with lock:
        writer = next((m for m in BY_ID if free(m, mission)), None)
        if writer:
            running[writer] = (mission['id'], 'report')
    try:
        if writer == 'codex':
            text = codex_read(request, mission=mission, system=rules)
        elif writer:
            text = local_call(writer, {'보고 자료': request}, rules, mission=mission)
        else:
            text = request
    except Exception as exc:  # noqa: BLE001
        text = request+'\n\n(보고서 작성 실패: '+str(exc)[:200]+')'
    finally:
        if writer:
            with lock:
                running.pop(writer, None)
    if writer:
        log(writer, mission['id'], '보고서', request, text)
    mission['report'] = text
    mission['reporter'] = writer
    mission['state'] = '승인 대기' if rows else '완료'
    note(mission, '보고서 작성 · '+('승인 대기' if rows else '변경 없음'))


def step():
    """Assign free members, start planning and finish missions. Called every second."""
    with lock:
        active = [m for m in missions(50) if m['state'] in ('계획 대기', '진행')]
        for mission in active:
            if mission['state'] == '계획 대기' and not any(v[1] == 'plan' for v in running.values()):
                leader = next((m for m in BY_ID if free(m, mission)), None)
                if not leader:
                    continue
                mission['state'] = '계획 중'
                save(mission)
                running[leader] = (mission['id'], 'plan')
                threading.Thread(target=background, args=(mission['id'], 'plan', leader), daemon=True).start()
                continue
            if mission['state'] != '진행':
                continue
            if all(c['state'] in ('완료', '실패', '취소') for c in mission['cards']):
                if not any(v[0] == mission['id'] for v in running.values()):
                    mission['state'] = '보고 중'
                    save(mission)
                    threading.Thread(target=background, args=(mission['id'], 'finish'), daemon=True).start()
                continue
            for member in BY_ID:
                if status(member, mission) != '대기':
                    continue
                card = next((c for c in mission['cards'] if suitable(member, c, mission)), None)
                if card:
                    card.update(state='진행', owner=member)
                    note(mission, f"{BY_ID[member]['name']} · #{card['id']} 시작")
                    running[member] = (mission['id'], card['id'])
                    save(mission)
                    threading.Thread(target=work, args=(member, mission['id'], card['id']), daemon=True).start()
                    mission = load(mission['id'])


def background(key, action, leader=None):
    try:
        mission = load(key)
        if action == 'plan':
            plan(mission, leader)
            mission['state'] = '진행'
        else:
            finish(mission)
    except Exception as exc:  # noqa: BLE001
        mission = load(key)
        mission['state'] = '오류'
        mission['error'] = str(exc)[:500]
        note(mission, '오류 · '+str(exc)[:200])
    with lock:
        current = load(key)
        if current['state'] == '취소':
            return
        mission['events'] = current.get('events', [])+[e for e in mission.get('events', []) if e not in current.get('events', [])]
        save(mission)


def loop(stop):
    restore()
    with lock:
        codex_quota()
    while not stop.wait(1):
        try:
            step()
        except Exception:  # noqa: BLE001
            import logging
            logging.exception('팀 오피스 배정 실패')


# ---------------------------------------------------------------- user actions

def cancel(key):
    with lock:
        mission = load(key)
        if mission['state'] in ('완료', '반영 완료', '되돌림', '버림'):
            raise ValueError('이미 끝난 지시입니다.')
        mission['state'] = '취소'
        for card in mission['cards']:
            if card['state'] in ('할 일', '진행'):
                control.stop(key+':'+str(card['id']))
                card['state'] = '취소'
        note(mission, '사용자 취소')
        save(mission)
        return mission


def approve(key):
    with lock:
        mission = load(key)
        if mission['state'] != '승인 대기':
            raise ValueError('승인할 변경이 없습니다.')
        rows, _ = changes(mission)
        if mission.get('project'):
            drafts = []
            for row in rows:
                if row['created']:
                    target = projects.ROOT/mission['project']/row['file']
                    target.parent.mkdir(parents=True, exist_ok=True)
                    drafts.append(dict(target=projects.new_target(mission['project'], row['file']), draft=row['draft']))
                else:
                    drafts.append(dict(target=dict(project=mission['project'], file=row['file'], version=mission['base'][row['file']]), draft=row['draft']))
            mission['records'] = projects.apply_batch(drafts, DATA/'backups')
        else:
            mission['artifact'] = mission.get('artifact') or autopilot.available_name('team-project')
            job = dict(artifact=mission['artifact'], drafts=[dict(target=dict(file=r['file']), draft=r['draft']) for r in rows])
            autopilot.install(job, validate=office_filename)
            mission['installed'] = job['drafts']
        mission['state'] = '반영 완료'
        note(mission, '사용자 승인 · '+str(len(rows))+'개 파일 반영 · '+(mission.get('project') or mission['artifact']))
        save(mission)
        return mission


def discard(key):
    with lock:
        mission = load(key)
        if mission['state'] not in ('승인 대기', '오류', '취소', '완료'):
            raise ValueError('진행 중인 지시는 먼저 취소하세요.')
        shutil.rmtree(workspace(mission), ignore_errors=True)
        mission['state'] = '버림'
        note(mission, '작업 복사본 삭제')
        save(mission)
        return mission


def revert(key):
    with lock:
        mission = load(key)
        if mission['state'] != '반영 완료':
            raise ValueError('되돌릴 반영이 없습니다.')
        if mission.get('records'):
            projects.undo_batch(mission['records'], DATA/'backups')
        else:
            autopilot.undo(dict(artifact=mission['artifact'], drafts=mission['installed']), validate=office_filename)
        mission['state'] = '되돌림'
        note(mission, '반영 되돌림')
        save(mission)
        return mission


def archive(key, value=True):
    with lock:
        mission = load(key)
        if value and mission['state'] in ('계획 대기', '계획 중', '진행', '보고 중'):
            raise ValueError('진행 중인 지시는 끝난 뒤에 보관하세요.')
        if value:
            mission['archived'] = time.time()
        else:
            mission.pop('archived', None)
        save(mission)
        return mission


def archive_finished():
    count = 0
    with lock:
        for mission in missions(500):
            if not mission.get('archived') and mission['state'] in ('완료', '반영 완료', '되돌림', '버림', '취소', '오류'):
                mission['archived'] = time.time()
                save(mission)
                count += 1
    return count


def view():
    with lock:
        members = []
        for m in MEMBERS:
            q = quota.get(m['id'], {})
            job = running.get(m['id'])
            members.append(dict(m, state=status(m['id']), quota=q, job=job, log=logs[m['id']][-12:],
                                skills=[k['id'] for k in SKILLS if m['id'] in k['members']]))
        catalog = [dict(id=k['id'], title=k['title'], repo=k['repo'], url=skill_url(k), members=k['members']) for k in SKILLS]
        return dict(members=members, modelOptions=model_options(), skills=catalog, missions=[summary(x) for x in missions(60)])


def summary(mission):
    return {k: mission.get(k) for k in ('id', 'time', 'text', 'project', 'artifact', 'to', 'state', 'summary', 'cards',
                                        'events', 'report', 'check', 'changed', 'removed', 'error', 'planner', 'reporter',
                                        'review', 'repairs', 'local', 'quick', 'archived', 'settings')}
