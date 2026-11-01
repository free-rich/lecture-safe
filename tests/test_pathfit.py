import os
import tempfile
import unicodedata
import unittest
from pathlib import Path

import pathfit


class PathFitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.nfc = lambda s: unicodedata.normalize('NFC', s)
        self.nfd = lambda s: unicodedata.normalize('NFD', s)

    def test_existing_decomposed_folder_is_reused_for_composed_path(self):
        (self.base / self.nfd('강의보관')).mkdir()
        made = pathfit.make_dirs(self.base / self.nfc('강의보관') / '부동산' / '스터디')
        self.assertTrue(made.is_dir())
        self.assertEqual(made.name, '스터디')
        top = os.listdir(self.base)
        self.assertEqual(len(top), 1, top)          # no second folder with the other spelling
        self.assertEqual(unicodedata.normalize('NFC', top[0]), self.nfc('강의보관'))

    def test_second_call_with_same_path_is_harmless(self):
        first = pathfit.make_dirs(self.base / self.nfc('가') / self.nfc('나'))
        second = pathfit.make_dirs(self.base / self.nfc('가') / self.nfc('나'))
        self.assertEqual(first, second)

    def test_mixed_spelling_is_rebuilt_from_the_listing(self):
        folder = self.base / self.nfd('아마존관련')
        folder.mkdir()
        (folder / self.nfd('챕터9.mp4')).write_bytes(b'x')
        mixed = self.base / self.nfd('아마존관련') / self.nfc('챕터9.mp4')      # parent decomposed, file composed
        fitted = pathfit.fit_existing(mixed)
        self.assertTrue(fitted.exists())
        self.assertEqual(self.nfc(fitted.name), self.nfc('챕터9.mp4'))     # whichever spelling the volume stores

    def test_unknown_paths_stay_unchanged(self):
        missing = self.base / 'nothing' / self.nfc('한글.mkv')
        self.assertEqual(pathfit.fit_existing(missing), missing)

    def test_file_in_the_way_is_an_error(self):
        (self.base / 'f').write_text('x')
        with self.assertRaises(FileExistsError):
            pathfit.make_dirs(self.base / 'f' / 'sub')


if __name__ == '__main__':
    unittest.main()
