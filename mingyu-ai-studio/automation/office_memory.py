"""Extractive summaries of completed office exchanges. No additional model calls."""
import re
from backend.memory import terms, latest

SENSITIVE = re.compile(r'password|secret|api[ _-]?key|access[ _.-]?token|private key|bearer\s+|sk-[\w-]{12,}|비밀번호|인증키|비밀키|암호키|접근 토큰', re.I)
DECISION = re.compile('결정|합의|확정|선택|채택|기억해|앞으로|하기로|우선순위|선호|사용하자|유지하자|하지 말')
RECALL = re.compile('기억|지난번|예전|지난 대화|결정|합의|정했|정한|뭐였|앞서|전에 |그때|선호')


def extract(text, limit):
    clean = re.sub(r'```[\s\S]*?(?:```|$)', ' ', text)
    lines = [s.strip(' #*-\t') for s in re.split(r'\n+|(?<=[.!?])\s+', clean)]
    lines = [s for s in lines if s and not re.fullmatch(r'[|: -]+', s)]
    ranked = sorted(range(len(lines)), key=lambda i: (not DECISION.search(lines[i]), i))
    chosen = []
    remaining = limit
    for i in ranked:
        if remaining < 12 or len(chosen) == 3:
            break
        line = lines[i]
        part = line if len(line) <= remaining else line[:remaining-1]+'…'
        chosen.append((i, part))
        remaining -= len(part)+1
    return ' '.join(t for _, t in sorted(chosen))


def summarize(item):
    if (item.get('state') not in ('완료','반영 완료') or not item.get('report') or
            item.get('archived') or not item.get('remember', True)):
        return ''
    question, answer = item.get('text',''), item['report']
    if SENSITIVE.search(question+' '+answer):
        return ''
    q, a = extract(question, 140), extract(answer, 230)
    return f'{q} → {a}' if q and a else ''


def index(db, item):
    key = item['id']
    text = summarize(item)
    if not text:
        db.execute('DELETE FROM office_notes WHERE id=?', (key,))
        return
    project = item.get('project') or (item.get('artifact') if item['state']=='반영 완료' else '') or ''
    db.execute('INSERT OR REPLACE INTO office_notes VALUES(?,?,?,?,?)',
               (key, project, bool(item.get('local')), item['time'], text))


def rows(db, project, local, parent):
    if project:
        data = db.execute('SELECT id, created, text FROM office_notes WHERE project=? AND local=? ORDER BY created DESC',
                          (project, bool(local)))
    elif parent:
        # Unnamed conversations never share notes across independent threads.
        data = db.execute("""WITH RECURSIVE chain(id) AS (
            SELECT ? UNION SELECT json_extract(body,'$.parent') FROM missions JOIN chain USING(id)
            WHERE coalesce(json_extract(body,'$.project'),'')=''
              AND coalesce(json_extract(body,'$.local'),0)=?
              AND NOT coalesce(json_extract(body,'$.archived'),0))
            SELECT id,created,text FROM office_notes JOIN chain USING(id)
            WHERE project='' AND local=? ORDER BY created DESC""", (parent,bool(local),bool(local)))
    else:
        return []
    return [dict(id=k,time=t,text=s) for k,t,s in data]


def select(item, notes, recent):
    query = item['text']
    keys = terms(query)
    recall = RECALL.search(query)
    ranked = []
    fallback = []
    for n in latest(notes):
        if n['id'] in recent or n['id']==item['id']:
            continue
        text = n['text']
        overlap = len(keys & terms(text))
        decision = bool(DECISION.search(text))
        if overlap:
            ranked.append((overlap*3 + int(decision), n))
        elif recall or (decision and item.get('parent')):
            fallback.append((int(decision), n))
    if not ranked:
        ranked = fallback
    ranked.sort(key=lambda pair: -pair[0])
    return [n['id'] for _,n in ranked[:4]]
