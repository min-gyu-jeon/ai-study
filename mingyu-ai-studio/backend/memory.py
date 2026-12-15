"""Project notes are separate from transient conversation history."""
import re
import time

def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS memories(
        id TEXT PRIMARY KEY, project TEXT NOT NULL, text TEXT NOT NULL, created REAL NOT NULL)""")
    db.execute('CREATE INDEX IF NOT EXISTS by_project ON memories(project,created)')

def rows(db,project):
    return [dict(id=k,text=t,created=c) for k,t,c in db.execute(
        'SELECT id,text,created FROM memories WHERE project=? ORDER BY created DESC',(project,))]

def record(db,job):
    project=job.get('artifact') or job['project']
    if not project or job['state'] not in ('적용 완료','완료','복원 완료'):
        return
    if job['state']=='복원 완료':
        db.execute('DELETE FROM memories WHERE id=?',(job['id'],))
        return
    if job['state']=='적용 완료':
        result='저장한 파일 '+', '.join(d['file'] for d in job.get('diffs',[]))
    else:
        result=job.get('final','')
    updates=' / '.join(job.get('directions',[]))[-160:]
    text=' '.join((job['title'][:270]+' '+updates+' → '+result[:330]).split())
    if re.search(r'password|secret|api[_-]?key|access.token|private key|비밀번호|인증키|\x60{3}',text,re.I):
        return
    db.execute('INSERT OR IGNORE INTO memories VALUES(?,?,?,?)',(job['id'],project,text,time.time()))


def terms(text):
    aliases={'로그인':'인증','로그온':'인증','login':'인증','모바일':'휴대폰','스마트폰':'휴대폰',
             '결제':'지불','payment':'지불','회원가입':'가입','색상':'컬러','버튼':'button'}
    ignored=set('이번 지난 이전 확인 다시 작업 요청 관련 파일 저장한 프로젝트 해줘 알려줘 만들어줘 수정해줘 추가해줘 어떻게 부탁해 주세요 변경 수정 기능 추가 구현 적용 완료'.split())
    result=set()
    for word in re.findall(r'\w{2,}',text.lower()):
        key=re.sub(r'(?<=[가-힣])(?:으로|에서|에는|까지|부터|하고|을|를|와|과|은|는|이|가|에|의|도)$','',word)
        if key not in ignored and len(key)>1:
            result.add(aliases.get(key,key))
    return result


def similarities(query,notes):
    import json,math,urllib.request
    from agents import team
    payload=dict(model='qwen3:4b',input=[query[:400],*[n['text'][:340] for n in notes]],
                 keep_alive='30s',options=dict(num_gpu=0,num_ctx=1024))
    req=urllib.request.Request(team.BASE+'embed',json.dumps(payload).encode(),{'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=12) as response:
        q,*vectors=json.load(response)['embeddings']
    if len(vectors)!=len(notes) or not q:
        raise ValueError('임베딩 개수 오류')
    return [sum(a*b for a,b in zip(q,v,strict=True))/max(1e-9,math.hypot(*q)*math.hypot(*v)) for v in vectors]


def recall(db,job):
    if not job['project'] or job['engine']!='local':
        return []
    query=' '.join([job['title'],*job.get('directions',[])])
    keys=terms(query)
    if not keys:
        return []
    notes=[r for r in latest(rows(db,job['project'])) if r['id'] not in (job.get('parent'),job.get('id'))]
    scored=[(len(keys & terms(n['text'])),n) for n in notes]
    scored.sort(key=lambda pair:-pair[0])
    scores=[0.0]*len(scored)
    job['memorySearch']='키워드'
    if scored and job.get('semantic'):
        try:
            vectors=similarities(query,[n for _,n in scored[:12]])
            scores[:len(vectors)]=vectors
            job['memorySearch']='Qwen3 의미 검색'
        except (OSError,ValueError,TypeError,KeyError):
            job['memorySearch']='임베딩 연결 실패 · 키워드'
    ranked=[(count+score,n['text']) for (count,n),score in zip(scored,scores) if count or score>=0.83]
    return [text for _,text in sorted(ranked,key=lambda pair:-pair[0])[:4]]


def latest(notes):
    """Keep history editable but suppress superseded decisions in prompts."""
    seen=set()
    for note in notes:
        text=note['text'].split('→')[0].strip()
        match=re.match(r'^(.{2,60}?)(?:은 |는 |: | = |을 |를 )',text)
        topic=tuple(sorted(terms(match[1]))) if match else ()
        key=('topic',topic) if topic else ('exact',text)
        if key in seen:
            continue
        seen.add(key)
        yield note
