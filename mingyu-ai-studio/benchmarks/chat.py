"""Local Korean chat comparison. Run from project root, e.g. python benchmarks/chat.py qwen."""
import json
import os
import re
import statistics
import sys
import time
from urllib import request,error

MODELS={
    'qwen':(11442,'qwen4:35b-a3b-q4_K_M'),
    'gemma':(int(os.getenv('GEMMA_PORT','11444')),'gemma4:31b'),
    'exa':(11444,'exaone4:32b'),
    'deepseek':(11434,'deepseek-r1:32b'),
    'coder':(11434,'qwen2.5-coder:32b'),
    'small':(11434,'qwen3:4b'),
}
CASES=[
    ('일정','A는 4분, B는 7분, C는 3분, D는 6분 걸려. A와 B는 동시에 시작 가능하고 C는 A가 끝나면, D는 B와 C 모두 끝나면 시작해. 인력 제한 없이 최소 몇 분?', '13'),
    ('확률','공 10개 중 빨강 4개, 파랑 6개. 복원 없이 2개를 뽑았는데 적어도 하나가 빨강이래. 둘 다 빨강일 조건부 확률을 기약분수로 써줘.', '1/5'),
    ('코드','파이썬에서 a=[[0]]*3; b=a[:]; b[1].append(2); a[0]=[9] 이후 sum(map(sum,b)) 값은?', '6'),
    ('순서','ABCD 네 작업을 한 번씩 순서대로 해. B 바로 다음에 D, C는 B보다 앞, A는 C보다 뒤지만 마지막은 안 돼. 순서를 영문 네 글자로 써줘.', 'CABD'),
    ('비용','월 15만원 예산이야. 고정비 3만원, 1건당 850원이고 고정비와 건당 요금의 합계에 부가세 10%가 붙어. 최대 몇 건 가능해?', '125'),
    ('논리','세 명 중 한 명만 배포했어. A는 “B가 했다”, B는 “내가 안 했다”, C는 “A가 안 했다”고 해. 정확히 한 명만 참을 말했다면 배포자는? A,B,C 중 하나.', 'A'),
    ('수정',['기획은 하루, 개발은 준, 검토는 테오. 금요일에 배포해.','알겠어요.','개발과 검토 담당을 맞바꾸고 배포를 하루 당겨줘.','반영했어요.','기획은 그대로 두고 배포만 다시 이틀 미뤄. 최종 개발자와 배포 요일을 이름/요일 형식으로 써줘.'], '테오/토요일'),
    ('상태',['초안 v1에서 버튼은 파랑, 배경은 흰색이야.','네.','v2에서 버튼을 빨강으로 바꾸고 v3에서 배경을 회색으로 바꿨어.','네.','v2로 되돌린 다음 버튼만 초록으로 변경했어. 최종 버튼/배경은? 색 이름은 내가 쓴 그대로 써줘.'], '초록/흰색'),
    ('동시성','서버 3대가 각각 한 번에 작업 하나씩 처리해. 순서 변경 가능하고 작업 시간은 8,7,6,5,4,3,2,1분. 작업 분할 없이 최소 완료 시간은 몇 분?', '12'),
    ('조합','0,1,2,3,4 중 서로 다른 숫자 세 개로 만드는 세 자리 짝수는 몇 개야?', '30'),
    ('디버깅','Python에서 fs=[lambda x: x*i for i in range(4)] 실행 후 sum(f(2) for f in fs[:3])은?', '18'),
    ('제약','첫째 날부터 7일 동안 서로 다른 3일을 골라 백업해. 연속한 두 날짜를 동시에 고르면 안 되고 4일째는 제외해. 가능한 선택은 몇 가지?', '6'),
]
SYSTEM='한국어로 답하세요. 첫 줄에 요청한 정답 값만 단위나 마크다운 없이 쓰고, 다음 줄에 판단 근거를 두 문장 이내로 설명하세요.'

CHECKED='한국어로 답하세요. 문제의 조건을 모두 반영해 계산하거나 경우를 검증하고, 판단 근거를 두 문장 이내로 설명하세요. 마지막 줄에 정답 값만 단위나 마크다운 없이 쓰세요.'

def call(name,turns,limit=320,checked=False,system=None):
    port,model=MODELS[name]
    turns=[turns] if isinstance(turns,str) else turns
    msgs=[dict(role='system',content=system or (CHECKED if checked else SYSTEM))]+[dict(role=('user','assistant')[i%2],content=v) for i,v in enumerate(turns)]
    data=dict(model=model,messages=msgs,stream=True)
    if port in (11442,11444,11445):
        path='/v1/chat/completions'
        data.update(temperature=0,seed=42,max_tokens=limit,chat_template_kwargs={'enable_thinking':False})
    else:
        path='/api/chat'
        data.update(options=dict(num_ctx=16384,num_predict=limit,temperature=0,seed=42),keep_alive='5m')
        if name not in ('exa','coder'):
            data['think']=False
    req=request.Request(f'http://127.0.0.1:{port}'+path,json.dumps(data).encode(),{'Content-Type':'application/json'})
    timings={}
    start=time.monotonic()
    first=None
    text=''
    stop=False
    try:
        with request.urlopen(req,timeout=150) as response:
            for line in response:
                line=line.decode().strip().removeprefix('data:').strip()
                if not line or line=='[DONE]': continue
                d=json.loads(line)
                timings=d.get('timings') or timings
                if d.get('error'): raise RuntimeError(d['error'])
                r=d['choices'][0] if port in (11442,11444,11445) else d
                piece=(r.get('delta') or r.get('message') or {}).get('content') or ''
                if piece and first is None: first=time.monotonic()-start
                text+=piece
                stop=stop or r.get('finish_reason',r.get('done_reason'))=='stop'
    except error.HTTPError as e:
        raise RuntimeError(e.read().decode()) from e
    return dict(generated=timings.get('predicted_n'),rate=timings.get('predicted_per_second'),first=round(first,3) if first else None,elapsed=round(time.monotonic()-start,3),complete=stop,text=text.strip())

def run(name,checked=False):
    warm=call(name,'1 더하기 1은?',64,checked)
    print(json.dumps(dict(model=name,warmup=warm),ensure_ascii=False),flush=True)
    results=[]
    for tag,question,answer in CASES:
        row=call(name,question,checked=checked)
        value=re.sub(r'[ *.。]','',row['text'].split('\n')[-1 if checked else 0])
        row.update(tag=tag,expected=answer,ok=row['complete'] and value==answer)
        print(json.dumps(row,ensure_ascii=False),flush=True)
        results.append(row)
    print(json.dumps(dict(model=name,checked=checked,score=sum(r['ok'] for r in results),n=len(results),
        median=statistics.median(r['elapsed'] for r in results),
        first=statistics.median(r['first'] for r in results if r['first'] is not None),
        total=round(sum(r['elapsed'] for r in results),2))),flush=True)
if __name__=='__main__':
    run(sys.argv[1],'--checked' in sys.argv)
