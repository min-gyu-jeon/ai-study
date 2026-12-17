import unittest
from unittest.mock import patch
from automation import crew
from agents import skills


class OfficeSkills(unittest.TestCase):
    def test_all_reviewed_skills(self):
        self.assertEqual({s['name'] for s in skills.BUILTINS},
                         {s['id'] for s in crew.SKILLS if s['repo']=='github/awesome-copilot'})
        self.assertEqual(len(crew.SKILL_BY_ID),20)

    def test_local_cards(self):
        for member in ('gemma','qwen'):
            for text, expected in [('랜딩 디자인','premium-frontend-ui'),('브라우저 클릭','playwright-generate-test'),
                    ('아키텍처','create-architectural-decision-record'),('개발 계획','breakdown-plan'),
                    ('기획','breakdown-epic-pm'),('요구사항','breakdown-feature-prd'),
                    ('비교 조사','build-evidence-map'),('근거 분석','doublecheck')]:
                card = dict(title=text, goal='', files=[])
                chosen = crew.skills_for(member, dict(text=text), card)
                self.assertIn(expected, [s['id'] for s in chosen])
                self.assertLessEqual(len(chosen),3)
                with patch.object(crew,'card_prompt',return_value=text), patch.object(crew,'local_call') as call:
                    crew.run_local(member, {}, card, None, crew.skill_text(member, chosen))
                    self.assertIn(crew.SKILL_BY_ID[expected]['short'],call.call_args.args[1]['스킬'])

    def test_plan_and_review(self):
        m = dict(id='test', base={}, project='existing', text='아키텍처 설계', disabledSkills=['breakdown-feature-prd'])
        with patch.object(crew,'log'), patch.object(crew,'local_call',return_value='{"cards":[]}') as call:
            crew.plan(m,'gemma')
            rules = call.call_args.args[2]
            self.assertIn(crew.SKILL_BY_ID['breakdown-plan']['short'],rules)
            self.assertNotIn(crew.SKILL_BY_ID['breakdown-feature-prd']['short'],rules)
            m['check'] = dict(kind='python',ok=True)
            with patch.object(crew,'reviewer_for',return_value='qwen'):
                crew.review(m,[dict(file='a.py',lines=[],draft='')],None)
            self.assertIn(crew.SKILL_BY_ID['pytest-coverage']['short'],call.call_args.args[2])

    def test_workspace_references_updated_files(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from automation.office_search import search
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root/'lib.py').write_text('# blank\n'*800+'def compute_refund(total):\n    return total//2\n')
            (root/'other.md').write_text('관련 없는 문서')
            (root/'private.py').symlink_to(root/'lib.py')
            m = dict(base={'private.py':'','other.md':''},cards=[dict(state='완료', files=['lib.py'])])
            refs, excerpt = search(root,m,'compute_refund')
            self.assertEqual(refs,['lib.py:801'])
            self.assertIn('total//2',excerpt)
            (root/'lib.py').write_text('def compute_refund(total): return total//3')
            self.assertIn('total//3',search(root,m,'compute_refund')[1])
