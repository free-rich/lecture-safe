import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from local_picker import browse,create_folder,roots


class LocalPickerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
    def test_folder_listing_keeps_unicode_and_never_returns_files(self):
        (self.root/'한글 폴더').mkdir();(self.root/'.hidden').mkdir();(self.root/'video.mkv').write_bytes(b'original')
        s=browse(str(self.root));self.assertEqual(s['items'],[{'name':'한글 폴더','path':str(self.root/'한글 폴더'),'directory':True}]);self.assertEqual((self.root/'video.mkv').read_bytes(),b'original')
        self.assertEqual(len(browse(str(self.root),show_hidden=True)['items']),2)
    def test_video_filter_pagination_and_search(self):
        (self.root/'folder').mkdir()
        for i in range(205):(self.root/(f'강의{i:03}.MKV')).write_bytes(b'x')
        (self.root/'other.txt').write_bytes(b'x')
        s=browse(str(self.root),kind='files');self.assertEqual(len(s['items']),200);self.assertTrue(s['items'][0]['directory']);self.assertTrue(s['more'])
        second=browse(str(self.root),kind='files',offset=200);self.assertEqual(len(second['items']),6);self.assertFalse(second['more'])
        self.assertEqual(len(browse(str(self.root),kind='files',query='강의204')['items']),1)
    def test_empty_folder_can_be_selected_and_parent_navigation_works(self):
        empty=self.root/'empty';empty.mkdir();s=browse(str(empty));self.assertEqual(s['items'],[]);self.assertEqual(s['path'],str(empty));self.assertEqual(s['parent'],str(self.root))
    def test_invalid_paths_and_modes_fail_without_modifying_files(self):
        with self.assertRaises(FileNotFoundError):browse(str(self.root/'missing'))
        with self.assertRaises(ValueError):browse(str(self.root),kind='invalid')
        with self.assertRaises(ValueError):browse(str(self.root),offset=-1)
        self.assertEqual(list(self.root.iterdir()),[])
    def test_create_folder_does_not_overwrite_or_escape(self):
        result=create_folder(str(self.root),'변환 결과');self.assertTrue(Path(result['path']).is_dir())
        for name in ('../escape','a/b','a\\b','..','.','CON','LPT1','bad?','trailing.',''):
            with self.assertRaises(ValueError,msg=name):create_folder(str(self.root),name)
        with self.assertRaises(FileExistsError):create_folder(str(self.root),'변환 결과')
        self.assertEqual(len(list(self.root.iterdir())),1)
    def test_permission_failure_has_a_useful_message(self):
        with patch('local_picker.os.scandir',side_effect=PermissionError):
            with self.assertRaisesRegex(ValueError,'권한'):browse(str(self.root))
    def test_platform_root_list_and_home_default(self):
        self.assertTrue(all(Path(r['path']).is_dir() for r in roots()))
        self.assertEqual(browse()['path'],str(Path.home()))
    def test_browser_buttons_are_present_without_bridge_event(self):
        # Contract: all supported local entry points must exist in a plain browser.
        html=Path(__file__).resolve().parents[1].joinpath('dashboard.html').read_text(encoding='utf-8')
        self.assertNotIn('class="desktopOnly" hidden',html);self.assertIn('/file-picker.js?token=',html)
        self.assertIn('chooseLocalFolder',html);self.assertIn('chooseLocalFiles',html)

if __name__=='__main__':unittest.main()
