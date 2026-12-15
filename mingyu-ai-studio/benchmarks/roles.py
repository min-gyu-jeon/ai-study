"""Paired local role tasks. Only score the visible answer; discard private reasoning."""
import json
import time
import statistics
import urllib.request as http
from chat import MODELS

cases=[
('기획','필수 조건은 로그인과 검색, 선택 사항은 공유와 결제야. 이번 배포는 필수 두 개와 선택 한 개까지 가능해. 공유는 다음 달에만 가능하고 결제는 로그인이 필요해. 이번에 가능한 최대 기능을 원문 순서로 쉼표로 연결해.','로그인,검색,결제'),
('조사','자료 A는 방문자 100명 중 결제 8명, 자료 B는 방문자 200명 중 결제 12명이다. 어느 쪽 전환율이 몇 퍼센트포인트 높나? 예시 형식 B/3','A/2'),
('개발','파이썬 fs=[lambda x: x*i for i in range(4)] 실행 후 sum(f(2) for f in fs[:3])의 정수 결과는?','18'),
('디자인','가로 390px에서 좌우 여백이 각각 15px이다. 카드 최소 폭이 110px, 사이 간격이 12px일 때 한 줄에 최대로 배치한 동일한 폭 카드의 개수와 실제 폭(px)을 2/100 형식으로 구해.','3/112'),
('검토','요구사항은 18세 이상만 입장 가능이다. 구현은 age > 18 이다. 입력 17,18,19,20 중 실패한 나이만 골라.','18'),
('총괄','A 4분, B 7분, C 3분, D 6분. A와 B 동시 시작, C는 A 뒤에, D는 B와 C 모두 끝난 뒤 시작. 최소 완료 시간은 몇 분? 숫자만.','13')]
def idle():
    for _ in range(120):
        with http.urlopen('http://127.0.0.1:8000/jobs',timeout=8) as res:
            if not any(j['state'] in ('진행 중','취소 중') for j in json.load(res)):
                return
        time.sleep(3)
    raise RuntimeError('Studio busy')

def ask(name,thinking,question):
    idle()
    port,model=MODELS[name]
    data=dict(model=model,messages=[dict(role='system',content='문제 조건을 확인한 후 최종 답만 단위와 설명 없이 출력하세요.'),dict(role='user',content=question)],
              max_tokens=1024,temperature=0,seed=42,stream=False,chat_template_kwargs=dict(enable_thinking=thinking))
    start=time.monotonic()
    with http.urlopen(http.Request('http://127.0.0.1:%d/v1/chat/completions'%port,json.dumps(data).encode(),{'Content-Type':'application/json'}),timeout=240) as res:
        packet=json.load(res)
    choice=packet['choices'][0]
    msg=choice['message']
    text=msg.get('content') or ''
    reasoning=bool(msg.get('reasoning_content') or msg.get('reasoning') or '</think>' in text)
    final=text.rsplit('</think>',1)[-1].strip() if choice['finish_reason']=='stop' and '<think>' not in text.split('</think>')[-1] else ''
    return dict(model=name,thinking=thinking,observed=reasoning,seconds=round(time.monotonic()-start,3),tokens=packet['usage']['completion_tokens'],answer=final if len(final)<60 else '',stop=choice['finish_reason'])

if __name__=='__main__':
    for model in ('qwen','gemma'):
        ask(model,False,'1+1은?')
        for i,(role,q,expected) in enumerate(cases):
            for mode in ([False,True] if i%2==0 else [True,False]):
                row=ask(model,mode,q)
                print(json.dumps(dict(**row,role=role,ok=row['answer'].replace(' ','')==expected),ensure_ascii=False),flush=True)
