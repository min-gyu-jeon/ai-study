"""Measure full-file vs targeted edits. Only compare text, never execute generated code."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agents import team
from automation.autopilot import file_content, patch_content

for i in range(3):
    source=''.join(f'VALUE_{n} = {n}\n' for n in range(60))
    old=f'VALUE_{24+i} = {24+i}'
    new=f'VALUE_{24+i} = 100'
    task={'목표':old+' 한 줄만 '+new+' 로 바꾸고 나머지 줄을 유지하세요.','원본':source}
    for partial in ([True,False] if i%2 else [False,True]):
        stats={}
        start=time.monotonic()
        prompt=('최소 수정으로 {"changes":[{"old":"원문에서 유일한 문자열","new":"대체 문자열"}]} 형태의 JSON만 출력하세요.'
                if partial else 'JSON 객체 {"content":"전체 코드"}만 출력하세요.')
        try:
            text=team.ask(2,team.Q4,task,instructions=prompt,stats=stats,file_output=not partial)
            output=patch_content(text,source) if partial else file_content(text)
            ok=output.splitlines()==source.replace(old,new).splitlines()
        except ValueError:
            ok=False
        print(json.dumps(dict(case=i,partial=partial,seconds=round(time.monotonic()-start,3),ok=ok,**stats)),flush=True)
