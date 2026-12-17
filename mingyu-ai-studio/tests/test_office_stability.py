import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agents import budget, control, team
from automation import crew


class Stability(unittest.TestCase):
    def test_cancel_between_chunks(self):
        def generate(*args, **kwargs):
            control.stop('card')
            raise team.IncompleteResponse('q', 'length', 'cut', 3)

        with control.active('card'), patch.object(crew, 'available', return_value=[team.Q4]), \
                patch.object(team, 'ask', side_effect=generate) as ask:
            with self.assertRaises(RuntimeError):
                crew.new_file('qwen', {}, {})
            self.assertEqual(ask.call_count, 1)

    def test_invalid_second_file(self):
        with TemporaryDirectory() as root, patch.object(crew, 'card_prompt', return_value=''), \
                patch.object(crew, 'new_file', side_effect=['x=1', '{']):
            with self.assertRaises(ValueError):
                crew.run_local('qwen', {}, dict(files=['a.py','b.json']), Path(root))
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_python_boundary(self):
        left = 'def a():\n    return 1234567890\n'
        self.assertEqual(crew.split_point(left+'@cache\ndef b(): pass\n','x.py'), len(left))

    def test_history(self):
        with TemporaryDirectory() as root, patch.object(crew, 'DATA', Path(root)):
            for i in range(62):
                crew.save(dict(id=str(i), time=i, cards=[], state='완료', text=str(i)))
            self.assertEqual(len(crew.history()),62)
            self.assertEqual(crew.history()[-1]['id'],'0')

    def test_totals(self):
        with patch.object(budget, 'totals', {}):
            budget.record('qwen', dict(prompt=9,tokens=2), 1.5, True)
            budget.record('qwen', dict(tokens=4), 2, False)
            self.assertEqual(budget.totals['qwen'], dict(tokens=15,seconds=3.5,retries=1,calls=2))

    def test_rollback_after_write_failure(self):
        with TemporaryDirectory() as root:
            first = Path(root)/'a'
            first.write_bytes(b'old')
            second = Path(root)/'b'
            write = Path.write_text
            def fail_second(path, *args, **kwargs):
                if path == second:
                    raise OSError('write failed')
                return write(path, *args, **kwargs)
            with patch.object(Path, 'write_text', fail_second), self.assertRaises(OSError):
                crew.commit_files({first:(b'old','new'),second:(None,'new')})
            self.assertEqual(first.read_bytes(),b'old')
            self.assertFalse(second.exists())

    def test_cancel_after_final_response(self):
        with TemporaryDirectory() as root, control.active('last'), patch.object(crew, 'card_prompt', return_value=''), \
                patch.object(crew, 'new_file', side_effect=lambda *a: control.stop('last') or 'ok'):
            with self.assertRaises(RuntimeError):
                crew.run_local('qwen', {}, dict(files=['a.txt']), Path(root))
            self.assertFalse((Path(root)/'a.txt').exists())

    def test_cancel_before_planning(self):
        with patch.object(crew, 'running', {'qwen':('id','plan')}), \
                patch.object(crew,'load',return_value=dict(state='취소')), patch.object(crew,'plan') as plan:
            crew.background('id','plan','qwen')
            plan.assert_not_called()
            self.assertFalse(crew.running)
