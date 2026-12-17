import unittest
from automation import office_chat


class OfficeChat(unittest.TestCase):
    def setUp(self):
        self.rows = {str(i): dict(id=str(i), parent=str(i-1), text='질문'+str(i), report='가'*1500,
                                  time=i, reporter='gemma', project='shop', local=True) for i in range(16)}

    def test_pages_and_model_budget(self):
        latest = self.rows['15']
        page = office_chat.transcript(latest, self.rows.__getitem__)
        self.assertTrue(page['older'])
        self.assertEqual([m['time'] for m in page['messages']], list(range(3,15)))
        self.assertEqual(len(page['messages'][0]['answer']),1500)
        page = office_chat.transcript(self.rows['3'], self.rows.__getitem__)
        self.assertFalse(page['older'])
        self.assertEqual([m['time'] for m in page['messages']], [0,1,2])
        turns = office_chat.turns(latest, self.rows.__getitem__)
        self.assertEqual(len(turns),4)
        self.assertEqual(len(turns[0]['answer']),1000)

    def test_boundaries(self):
        for change in (dict(project='other'),dict(local=False),dict(archived=True),dict(report='')):
            rows = dict(self.rows)
            rows['14'] = dict(rows['14'], **change)
            self.assertEqual(office_chat.transcript(rows['15'], rows.__getitem__)['messages'], [])
        self.rows['14']['parent']='15'
        self.assertEqual(len(office_chat.transcript(self.rows['15'], self.rows.__getitem__)['messages']), 1)
