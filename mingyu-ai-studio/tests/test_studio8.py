import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents import team
from automation import autopilot, dependencies, projects, routing
from backend import main


class Studio8(unittest.TestCase):
    def test_specialists(self):
        files=['api.py','theme.css','app.jsx','tests/test_api.py','benchmarks/speed.py','app.spec.ts']
        self.assertEqual([routing.owner(f) for f in files],[2,3,6,7,8,7])
        self.assertEqual(team.STAFF[5][0],'민규')

    def test_edit_unique(self):
        replace=json.dumps({'changes':[dict(old='x',new='y')]})
        self.assertEqual(autopilot.patch_content(replace,'x=1'),'y=1')
        for text in ('xx','z'):
            with self.assertRaises(ValueError):
                autopilot.patch_content(replace,text)

    def test_imports(self):
        files={'src/App.jsx':dict(draft='import Icons from "./Icons"'),
               'test.py':dict(draft='from backend.memory import get'),
               'backend/memory.py':dict(draft='def save(): pass')}
        self.assertEqual(set(dependencies.diagnose(files)),{'src/App.jsx','backend/memory.py'})
        files['backend/memory.py']['draft']='def get(): pass'
        self.assertFalse(dependencies.diagnose(files,['src/Icons.tsx']))

    def test_workload(self):
        task=dict(title='버튼 추가',plannedFiles=['f']*7)
        self.assertFalse(routing.select(task,6,'작성 · a.jsx',team.Q4,[team.Q4])[2])
        self.assertTrue(routing.select(task,4,'결과 검토',team.Q4,[team.Q4])[2])

    def test_fork_approval_and_undo(self):
        with tempfile.TemporaryDirectory() as d, patch.object(main,'DATA',Path(d)), \
                patch.object(projects,'ROOT',Path(d)/'projects'),patch.object(team,'models',return_value=[team.Q4]):
            main.initialize()
            root=projects.ROOT/'base'
            root.mkdir(parents=True)
            (root/'core.py').write_text('x=1')
            (root/'keep.py').write_text('y=2')
            (root/'package.json').write_text('{}')
            (root/'private.py').symlink_to(root/'core.py')
            plan=dict(intent='edit',files=[dict(path='core.py',goal='x=2')])
            with patch.object(team,'ask',side_effect=[json.dumps(plan),'{"changes":[{"old":"1","new":"2"}]}','[승인]']):
                key=main.create(main.Task(title='x 변경',project='base',forkProject=True,autopilot=True,rag=False))['id']
                main.dispatch()
            dest=projects.ROOT/'studio-extension'
            self.assertEqual(main.get(key)['state'],'검토 대기',main.get(key).get('error'))
            self.assertFalse(dest.exists())
            main.change(key,'apply')
            self.assertEqual((dest/'core.py').read_text(),'x=2')
            self.assertTrue((dest/'package.json').exists())
            self.assertFalse((dest/'private.py').exists())
            self.assertEqual((dest/'keep.py').read_text(),'y=2')
            main.change(key,'undo')
            self.assertFalse(dest.exists())
            self.assertEqual((root/'core.py').read_text(),'x=1')
