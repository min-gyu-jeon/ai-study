"""Run team-office missions end to end in a throwaway folder.

Usage: .venv/bin/python benchmarks/office.py [--crew path/to/crew.py] [case ...]
Real models are called (Codex, local servers). Nothing touches the real
database or projects: DATA and the project root point at a temporary directory.
"""
import importlib.util
import json
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from automation import projects  # noqa: E402
from benchmarks.workflow import CALC, CASES, TEST  # noqa: E402

DONE = ('승인 대기', '완료', '오류', '취소')


def load(path):
    if not path:
        from automation import crew
        return crew
    spec = importlib.util.spec_from_file_location('crew_under_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(crew, name, text, project, limit=900):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        source = root/'projects'
        (source/'shop/tests').mkdir(parents=True)
        (source/'shop/cart.py').write_text(CALC)
        (source/'shop/tests/test_cart.py').write_text(TEST)
        (root/'data').mkdir()
        with patch.object(crew, 'DATA', root/'data'), patch.object(projects, 'ROOT', source):
            crew.running.clear()
            started = time.monotonic()
            key = crew.create(text, project)['id']
            while time.monotonic()-started < limit:
                crew.step()
                mission = crew.load(key)
                if mission['state'] in DONE and not crew.running:
                    break
                time.sleep(0.5)
            mission = crew.load(key)
            cards = mission['cards']
            return dict(case=name, seconds=round(time.monotonic()-started, 1), state=mission['state'],
                        check=(mission.get('check') or {}).get('ok'), checkKind=(mission.get('check') or {}).get('kind'),
                        cards=len(cards), failed=sum(c['state'] == '실패' for c in cards),
                        owners=[c.get('owner') for c in cards], repairs=mission.get('repairs', 0),
                        review=(mission.get('review') or {}).get('verdict'),
                        handoffs=sum('인계' in e['text'] for e in mission['events']),
                        error=mission.get('error'), changed=[c['file'] for c in mission.get('changed') or []],
                        log=((mission.get('check') or {}).get('log') or '')[-300:],
                        detail=[dict(title=c['title'], files=c['files'], who=c['who'], owner=c.get('owner'), state=c['state'],
                                     depends=c['depends'], hard=c.get('hard'), notes=[n[:300] for n in c.get('notes', [])])
                                for c in cards] if '--detail' in sys.argv else None)


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if a != '--detail']
    path = None
    if args[:1] == ['--crew']:
        path, args = args[1], args[2:]
    crew = load(path)
    for case in CASES:
        if not args or case[0] in args:
            print(json.dumps(run(crew, *case), ensure_ascii=False), flush=True)
