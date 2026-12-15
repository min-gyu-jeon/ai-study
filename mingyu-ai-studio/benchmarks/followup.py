"""Conversational holdout. Score meaning, without a line-format requirement."""
import json
import sys
from chat import call

questions=[
    ['시안은 화요일, 개발은 목요일, 검토는 금요일이야.', '알겠어요.', '시안과 개발을 서로 바꾸고 검토는 하루 앞당겼어. 이제 목요일에 겹치는 업무가 뭔지 한 문장으로 알려줘.'],
    ['예산은 10만 원이야. A는 월 4만 원, B는 월 7만 원이야.', '네.', '예산을 2만 원 늘리고 두 개 다 쓸게. 한 달 뒤 남은 예산은 얼마야? 한 문장으로 답해줘.'],
    ['개발은 준, 기획은 하루, 검토는 테오야.', '확인했어요.', '기획과 개발을 교체하고, 그 후 개발과 검토를 교체했어. 지금 하루가 맡은 일은 뭐야? 한 문장으로 답해줘.'],
    ['이번 주에는 새 기능 대신 로그인 오류와 결제 오류를 고치자.', '네.', '결제 오류는 다음 주로 미뤄 줘. 이번 주에 처리할 일만 한 문장으로 정리해줘.']
]
for name in sys.argv[1:]:
    for i,turns in enumerate(questions):
        row=call(name,turns,200,system='한국어로 이전 대화에서 변경된 조건을 반영해 자연스럽게 답하세요.')
        print(json.dumps(dict(model=name,case=i+1,**row),ensure_ascii=False),flush=True)
