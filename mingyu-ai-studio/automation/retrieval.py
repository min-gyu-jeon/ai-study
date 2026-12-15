"""Local incremental retrieval over selectable, versioned source excerpts."""
import ast
import hashlib
import json
import math
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from automation import projects

HINTS={
 '로그인':'login auth session', '인증':'auth token login', '대화':'chat conversation parent',
 '직원':'staff role team', '예약':'schedule scheduler due repeat', '검색':'search retrieval index',
 '작업':'job task dispatch', '취소':'cancel stop', '화면':'frontend render jsx',
 '버튼':'button click', '미리보기':'preview iframe', '검토':'review approved',
 '스타일':'css style', '모델':'model ollama', '저장':'save apply', '파일':'file path',
 '오류':'error exception', '서버':'backend api', '테스트':'test unittest', '회의':'meeting feedback',
}


def words(text):
    split=re.sub(r'([a-z])([A-Z])',r'\1 \2',text)
    tokens=re.findall(r'[a-z0-9]{2,}|[가-힣]{2,}',split.lower())
    return tokens+[w[i:i+2] for w in tokens if '가'<=w[0]<='힣' and len(w)>2 for i in range(len(w)-1)]


def analyse(name,text):
    symbols=[]
    imports=set()
    if name.endswith('.py'):
        try:
            for node in ast.walk(ast.parse(text)):
                if isinstance(node,(ast.FunctionDef,ast.ClassDef,ast.AsyncFunctionDef)):
                    symbols.append((node.lineno,node.name))
                if isinstance(node,(ast.ImportFrom,ast.Import)):
                    imports.update(n.name.split('.')[-1] for n in node.names)
                    if getattr(node,'module',None):
                        imports.add(node.module.split('.')[-1])
        except (SyntaxError,RecursionError):
            pass
    else:
        for i,line in enumerate(text.splitlines(),1):
            match=re.search(r'\b(?:function|class|const)\s+(\w+)',line)
            if match:
                symbols.append((i,match[1]))
        imports.update(Path(ref).stem for ref in re.findall(r"""(?:from\s*|import\s*)['"]([^'"]+)""",text))
    chunks=[]
    for start in range(0,len(text),1450):
        line=text.count('\n',0,start)+1
        part=text[start:start+1800]
        labels=[s for n,s in symbols if line<=n<=line+part.count('\n')]
        counts=Counter(words(part))
        counts.update(words(' '.join(labels))*3+words(name)*2)
        chunks.append(dict(start=start,line=line,terms=counts,symbols=labels[:10]))
    return dict(chunks=chunks,imports=sorted(imports)[:100],symbols=sorted(symbols)[:200])


def retrieve(folder,project,query,selected=(),refresh=False,semantic=False):
    names=projects.search(project,'*',browse=True)
    if selected:
        if not set(selected)<=set(names):
            raise ValueError('선택한 파일이 검색 대상에서 제외되었습니다.')
        names=list(dict.fromkeys(selected))
    if not names:
        raise ValueError('검색 가능한 소스가 없습니다.')
    items={}
    changes=0
    with closing(sqlite3.connect(folder/'knowledge.db',timeout=15)) as db,db:
        db.execute('CREATE TABLE IF NOT EXISTS idx(project TEXT,name TEXT,hash TEXT,features TEXT,PRIMARY KEY(project,name))')
        previous={n:(h,f) for n,h,f in db.execute('SELECT name,hash,features FROM idx WHERE project=?',(project,))}
        if not selected:
            db.executemany('DELETE FROM idx WHERE project=? AND name=?',[(project,n) for n in set(previous)-set(names)])
        for name in names:
            path=projects.ROOT/project/name
            if path.resolve()!=path or path.stat().st_nlink!=1 or path.stat().st_size>320000:
                continue
            raw=path.read_bytes()
            version=hashlib.sha256(raw).hexdigest()
            text=raw.decode()
            if not refresh and previous.get(name,(None,))[0]==version:
                data=json.loads(previous[name][1])
            else:
                data=analyse(name,text)
                db.execute('INSERT OR REPLACE INTO idx VALUES(?,?,?,?)',(project,name,version,json.dumps(data,ensure_ascii=False)))
                changes+=1
            items[name]=(version,text,data)
        if (changes or (not selected and set(previous)-set(names))) and db.execute("SELECT name FROM sqlite_master WHERE name='vectors'").fetchone():
            db.execute('DELETE FROM vectors WHERE project=?',(project,))
    freq=Counter()
    lengths=[]
    for _,_,data in items.values():
        for c in data['chunks']:
            freq.update(c['terms'].keys())
            lengths.append(sum(c['terms'].values()))
    total=len(lengths)
    mean=max(1,sum(lengths)/max(total,1))
    terms=set(words(query+' '+' '.join(v for k,v in HINTS.items() if k in query)))
    candidates=[]
    for name,(version,text,data) in items.items():
        for c in data['chunks']:
            v=c['terms']
            scale=1.4*(0.25+0.75*sum(v.values())/mean)
            score=sum(math.log((total+1)/(freq[t]+0.5))*v[t]*2.4/(v[t]+scale) for t in terms.intersection(v))
            if name.lower() in query.lower() or Path(name).name.lower() in query.lower():
                score+=50
            if name.endswith('.md') and '문서' not in query:
                score*=0.65
            candidates.append((score,name,c))
    candidates.sort(key=lambda x:-x[0])
    links=set(items[candidates[0][1]][2]['imports']) if candidates else set()
    candidates.sort(key=lambda x:-(x[0]+(1.8 if Path(x[1]).stem in links else 0)))
    dense={}
    if semantic and candidates:
        try:
            dense['embedded']=rerank(folder,project,query,candidates,items)
        except (OSError,ValueError,KeyError,TypeError,IndexError):
            dense['fallback']='Qwen3 임베딩 연결 실패 · 기본 검색 사용'
    hits=[]
    for score,name,c in candidates:
        if any(h['target']['file']==name for h in hits):
            continue
        version,text,data=items[name]
        start=text.rfind('\n',0,c['start'])+1
        if c['start']-start>300:
            start=c['start']
        part=text[start:start+(2100 if len(selected)>3 else 3100)]
        hits.append(dict(target=dict(project=project,file=name,version=version),excerpt=part,
                         source=dict(file=name,line=text.count('\n',0,start)+1,score=round(score,2),symbols=c['symbols'])))
        if len(hits)>=(len(selected) or 3):
            break
    if not hits or (selected and len(hits)!=len(names)):
        raise ValueError('파일을 다시 선택하세요.')
    return hits,dict(files=len(items),chunks=total,updated=changes,
                     symbols=sum(len(v[2]['symbols']) for v in items.values()),
                     sources=[h['source'] for h in hits],**dense)


def rerank(folder,project,query,candidates,items):
    """Use loopback Ollama for optional dense reranking of the lexical shortlist."""
    import array
    import urllib.request
    from agents import team,control
    model='qwen3:4b'
    sample=candidates[:8]
    keys=[]
    texts={}
    with closing(sqlite3.connect(folder/'knowledge.db',timeout=10)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS vectors(project TEXT, id TEXT, data BLOB, PRIMARY KEY(project,id))')
        vectors={}
        for score,name,c in sample:
            version,text,_=items[name]
            key=hashlib.sha256(f"{model}/{name}/{version}/{c['start']}".encode()).hexdigest()
            keys.append(key)
            cached=db.execute('SELECT data FROM vectors WHERE project=? AND id=?',(project,key)).fetchone()
            if cached:
                vectors[key]=array.array('f',cached[0])
            else:
                texts[key]=name+' '+' '.join(c['symbols'])+' '+text[c['start']:c['start']+240]
        payload=dict(model=model,input=[query[:400],*texts.values()],keep_alive='30s',options=dict(num_gpu=0,num_ctx=1024))
        req=urllib.request.Request(team.BASE+'embed',json.dumps(payload).encode(),{'Content-Type':'application/json'})
        with control.local_request(req) as response:
            rows=json.load(response)['embeddings']
        q=rows[0]
        if not q or len(rows)!=len(texts)+1:
            raise ValueError('임베딩 형식 오류')
        for key,values in zip(texts,rows[1:]):
            vectors[key]=array.array('f',values)
            db.execute('INSERT OR REPLACE INTO vectors VALUES(?,?,?)',(project,key,vectors[key].tobytes()))
        def cosine(vec):
            denom=math.sqrt(sum(x*x for x in q)*sum(x*x for x in vec))
            return sum(x*y for x,y in zip(q,vec))/max(denom,1e-10)
        sims=[cosine(vectors[key]) for key in keys]
        order=sorted(range(len(keys)),key=lambda i:-sims[i])
        scaled=max(1,max(row[0] for row in sample))
        ranks=sorted(range(len(keys)),key=lambda i:-(sample[i][0]/scaled+0.45*(1-order.index(i)/len(keys))))
        candidates[:len(sample)]=[sample[i] for i in ranks]
        return len(texts)
