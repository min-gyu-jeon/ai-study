"""Summarize only completed runs. Run after chat.py and speed.py."""
import json
import sys
from pathlib import Path
from chat import CASES, MODELS

def read(path):
    with path.open() as source:
        return [json.loads(line) for line in source]

folder=Path(sys.argv[1])
speeds={r['model']:r for r in read(folder/'mgchat-speed.log')}
grades=json.loads((folder/'followup-grades.json').read_text())
results=[]
for name in ('qwen','gemma','exa'):
    row={'model':MODELS[name][1]}
    for suffix,label in (('', 'direct'),('-checked','checked')):
        run=read(folder/f'mgchat-{name}{suffix}.jsonl')
        cases=run[1:-1]
        assert [c['tag'] for c in cases]==[tag for tag,_,_ in CASES]
        assert run[-1]['model']==name and run[-1]['score']==sum(c['ok'] for c in cases)
        row[label]=run[-1]['score']
        if label=='checked':
            row['cutoff']=sum(not r['complete'] for r in cases)
    row['followup']=sum(grades[name])
    speed=speeds[name]
    assert all(s['generated']==64 for s in speed['samples'])
    row.update(first=speed['first'],elapsed=speed['elapsed'])
    results.append(row)
print(json.dumps(results,ensure_ascii=False,indent=2))
