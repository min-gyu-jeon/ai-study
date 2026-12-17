"""Find bounded source excerpts in the mission copy, including completed cards."""
import re
from pathlib import Path
from automation import retrieval
from agents import control

EXCLUDE = re.compile(r'secret|credential|password|private.key|api.key|token[._]|package-lock.json|\.min\.', re.I)
DEFINITION = re.compile(r'^[ \t]*(?:export\s+)?(?:async\s+)?(?:class|def|function|const)\s+([\w$]+)',re.M)
COMMON = set('파일 프로젝트 수정 작업 구현 작성 만들어줘 알려줘 확인 방법 코드 설명'.split())


def search(folder, mission, question, exclude=(), limit=9000):
    names = set(mission.get('base', {}))
    for card in mission.get('cards', []):
        if card['state'] == '완료':
            names.update(card['files'])
    query = question.lower()
    words = set(retrieval.words(question)) - COMMON
    hints = {term for key, values in retrieval.HINTS.items() if key in question for term in values.split()}
    candidates = []
    for name in sorted(names.difference(exclude)):
        control.checkpoint()
        path = folder/name
        if EXCLUDE.search(name) or path.suffix in ('.ipynb', '.lock'):
            continue
        try:
            if folder not in path.parents or path.resolve()!=path or not path.is_file() or path.stat().st_nlink!=1:
                continue
            text = path.read_text(encoding='utf-8')
        except (OSError, UnicodeError):
            continue
        if not text.strip() or '\x00' in text:
            continue
        direct = path.name.lower() in query
        doc = name.lower().endswith(('.md','.txt'))
        filename = set(retrieval.words(name))
        base = 60*direct + 5*len(filename & words) + 3*len(filename & hints)
        best = (-1,0)
        # Overlap so names and declarations on the edge remain searchable.
        for pos in range(0,len(text),1200):
            part = text[pos:pos+1600]
            control.checkpoint()
            declarations = list(DEFINITION.finditer(part))
            labels = [m[1] for m in declarations]
            exact = next((m for m in declarations if len(m[1])>2 and m[1].lower() in query),None)
            symbols = set(retrieval.words(' '.join(labels)))
            keys = set(retrieval.words(part))
            score = (base + 2*len(words & keys) + len(hints & keys) +
                     6*len(words & symbols) + 4*len(hints & symbols) +
                     30*bool(exact))
            if score > best[0]:
                best = (score,pos+exact.start() if exact else pos)
        score, pos = best
        if not score and not doc:
            continue
        start = 0 if doc and len(text)<=4000 else pos
        start = max(start-250,text.rfind('\n',0,start)+1)
        end = start + (4000 if doc else 2050)
        candidates.append((score,name,text.count('\n',0,start)+1,text[start:end],len(text)>end or start>0))
    if any(score and not name.endswith(('.md','.txt')) for score,name,*_ in candidates):
        candidates = [row for row in candidates if row[0]]
    sources, parts = [], []
    for score,name,line,body,partial in sorted(candidates,key=lambda c:-c[0]):
        if limit<200 or len(sources)>=8:
            break
        label = f'{name}:{line}'
        sources.append(label)
        if partial or len(body)>limit:
            label += ' (일부)'
        parts.append(label+'\n'+body[:limit])
        limit -= len(body)
    return sources, '\n\n'.join(parts)
