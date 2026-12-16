"""Run whole Studio jobs against the local model servers in a throwaway workspace.

Nothing is written to the real database or projects. Wall time includes planning,
meetings, writing, deterministic checks, repairs and review.
"""
import json
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from automation import projects
from backend import main

CALC='''"""장바구니 합계를 계산합니다."""


def subtotal(items):
    return sum(i["price"] * i["count"] for i in items)


def total(items, discount=0):
    """discount는 0~100 사이의 퍼센트입니다."""
    return subtotal(items) - discount
'''
TEST='''import unittest
from cart import subtotal, total


class CartTest(unittest.TestCase):
    def test_subtotal(self):
        self.assertEqual(subtotal([dict(price=1000, count=3)]), 3000)

    def test_discount(self):
        self.assertEqual(total([dict(price=1000, count=2)], 10), 1800)


if __name__ == "__main__":
    unittest.main()
'''
CASES=[
    ('chat','너는 어떤 모델로 동작해?',''),
    ('confused','뭐야 어떻게 하라고','shop'),
    ('bugfix','할인율 계산이 틀렸어. 테스트가 통과하게 고쳐줘','shop'),
    ('python','수입과 지출을 JSON 파일에 저장하고 월별 합계를 보여주는 가계부 CLI 프로그램을 만들어줘. 테스트도 포함해줘',''),
    ('web','할 일을 추가하고 완료 표시하고 삭제할 수 있는 웹앱을 만들어줘',''),
]


def run(name,title,project):
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder).resolve()
        source=root/'projects'
        (source/'shop/tests').mkdir(parents=True)
        (source/'shop/cart.py').write_text(CALC)
        (source/'shop/tests/test_cart.py').write_text(TEST)
        with patch.object(main,'DATA',root),patch.object(projects,'ROOT',source):
            main.initialize()
            started=time.monotonic()
            key=main.create(main.Task(title=title,project=project,autopilot=True,localOnly=True))['id']
            main.dispatch()
            job=main.get(key)
            stats=job.get('modelStats',[])
            return dict(case=name,seconds=round(time.monotonic()-started,1),state=job['state'],mode=job['mode'],
                        calls=len(stats),tokens=sum(s.get('tokens') or 0 for s in stats),repair=job.get('repair'),
                        checks=[r['ok'] for r in job.get('reports',[])],
                        retries=[e['message'][:170] for e in job['events'] if '재시도' in e['message']],
                        stages=[(s.get('label'),s['model'].split(':')[0],s['seconds'],s.get('tokens'),s.get('cachedTokens')) for s in stats],
                        error=job.get('error'),final=(job.get('final') or '')[:700])


if __name__=='__main__':
    wanted=set(sys.argv[1:])
    for case in CASES:
        if not wanted or case[0] in wanted:
            print(json.dumps(run(*case),ensure_ascii=False),flush=True)
