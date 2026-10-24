import tempfile,unittest
from pathlib import Path
from naming import stem_for,allocate
class Names(unittest.TestCase):
    def test_source_name_and_modes(self):
        self.assertEqual(stem_for('마케팅 강의.mp4'),'마케팅 강의')
        self.assertEqual(stem_for('2026-05-21.mkv'),'2026-05-21')
        self.assertEqual(stem_for('강의.mkv',mode='병합'),'강의-병합')
        self.assertEqual(stem_for('강의.mkv',mode='미리보기'),'강의-미리보기')
        self.assertEqual(stem_for('a.mkv','수업_{n}_{mode}',4,'압축'),'수업_4_압축')
        self.assertEqual(stem_for('a.mkv','직접 설정.mkv'),'직접 설정')
    def test_portable_and_template_validation(self):
        self.assertEqual(stem_for('CON.mkv'),'_CON')
        self.assertEqual(stem_for('bad:name?.mkv'),'bad_name_')
        for template in ('{unknown}','{name.__class__}','{n:9999999}','{name!r}','', 'foo.mp4'):
            with self.assertRaises(ValueError):stem_for('a.mkv',template)
    def test_literal_braces_and_parentheses(self):
        self.assertEqual(stem_for('원본.mkv','({name})_{{완료}}'),'('+'원본'+')_{완료}')
        self.assertEqual(stem_for('원본.mkv','[강의] ({n})_{name}',3),'[강의] (3)_원본')
        self.assertEqual(stem_for('원본.mkv','{{{name}}}'),'{원본}')
        for template in ('{','{name','완료}','{강의}'):
            with self.assertRaisesRegex(ValueError,'두 번'):stem_for('원본.mkv',template)
    def test_collision_reservations_sidecars_and_unicode(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp).resolve();(out/'강의.mkv').write_bytes(b'keep')
            (out/'강의 (2).mkv.partial').write_bytes(b'keep')
            target=allocate(out,'강의',[out/'강의 (3).mkv'])
            self.assertEqual(target.name,'강의 (4).mkv')
            self.assertEqual((out/'강의.mkv').read_bytes(),b'keep')
            (out/'Lecture.mkv').write_bytes(b'keep')
            self.assertEqual(allocate(out,'lecture',[]).name,'lecture (2).mkv')
            self.assertLessEqual(len(allocate(out,'강의'*200,[]).name.encode('utf-8')),220)
