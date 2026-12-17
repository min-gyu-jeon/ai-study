import sys
import unittest
from unittest.mock import Mock, patch
from io import BytesIO
from PIL import Image
from app import read_ledger, RecognitionError


def cell(left, right, y, value, score=.99):
    return ([(left,y),(right,y),(right,y+10),(left,y+10)],value,score)


def layout(role, *cells):
    model = Mock()
    model.Reader.return_value.readtext.return_value = cells
    data = BytesIO()
    photo = Image.new('RGB',(300,120),'white')
    photo.putpixel((0,0),(0,0,0))
    photo.save(data,format='PNG')
    with patch.dict(sys.modules, {'easyocr':model}):
        return read_ledger(data.getvalue(),role)


class LayoutTests(unittest.TestCase):
    def test_close_item(self):
        row, = layout('expense',cell(68,82,0,'식비'),cell(84,96,0,'500'))
        self.assertEqual((row['item'],row['expense']),('식비','500'))

    def test_right_aligned_amounts(self):
        rows = layout('income',cell(90,100,0,'1'),cell(36,100,22,'123,456'))
        self.assertEqual([r['income'] for r in rows],['1','123,456'])

    def test_separate_columns_with_gaps(self):
        rows = layout('income,balance',cell(90,100,0,'1'),cell(151,220,0,'100,001'),
                      cell(178,220,25,'1,500'),cell(30,100,50,'123,456'))
        self.assertEqual(rows[0]['balance'],'100,001')
        self.assertEqual(rows[1]['balance'],'1,500')
        self.assertEqual(rows[2]['income'],'123,456')
        self.assertNotIn('expense',rows[0])

    def test_ambiguous_roles(self):
        with self.assertRaises(RecognitionError):
            layout('income',cell(60,80,0,'10'),cell(90,110,0,'30'))

    def test_weak_header_and_date(self):
        row, = layout('',cell(0,30,0,'날짜'),cell(70,90,0,'항목'),cell(140,160,0,'수입',.6),
                      cell(0,45,22,'2026-12-17'),cell(70,90,22,'판매'),cell(140,160,22,'120'))
        self.assertEqual((row['date'],row['item'],row['income']),('2026-12-17','판매','120'))
        self.assertIn('income',row['uncertain'])
