"""Compare 64-token response windows while the Studio job queue is idle."""
import json
import statistics
import sys
import time
from urllib.request import urlopen
from chat import call

def jobs():
    with urlopen('http://127.0.0.1:8000/jobs',timeout=10) as r:
        return json.load(r)

def busy(rows):
    return any(j['state'] in ('진행 중','취소 중') for j in rows)

for name in sys.argv[1:]:
    samples=[]
    deadline=time.monotonic()+600
    while len(samples)<4 and time.monotonic()<deadline:
        if busy(jobs()):
            time.sleep(4)
            continue
        started=time.time()
        row=call(name,'개발자가 일정과 품질을 함께 관리할 수 있도록 구체적인 예를 들어 조언 10개를 써 줘.',64,system='한국어로 답하세요.')
        after=jobs()
        if busy(after) or any((j.get('ended') or 0)>started for j in after):
            continue
        if row['complete'] or not row['first']:
            raise RuntimeError('Expected a full 64-token sample')
        row.pop('text')
        samples.append(row)
    if len(samples)<4:
        raise TimeoutError('Studio was busy')
    print(json.dumps(dict(model=name,samples=samples[1:],first=statistics.median(s['first'] for s in samples[1:]),elapsed=statistics.median(s['elapsed'] for s in samples[1:]))),flush=True)
