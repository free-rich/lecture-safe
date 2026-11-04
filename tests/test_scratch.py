import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scratch import workspace

class ScratchTests(unittest.TestCase):
    def test_retry_and_unique_ownership(self):
        import shutil
        with tempfile.TemporaryDirectory() as base:
            root=Path(base);legacy=root/'.smart-test';legacy.mkdir();(legacy/'keep').write_text('keep')
            job={'id':'test','output':str(root/'final.mkv')};real=shutil.rmtree;calls=[]
            def transient(path,**kwargs):
                calls.append(path)
                if len(calls)==1:raise PermissionError('transient Windows lock')
                real(path)
            with patch('scratch.shutil.rmtree',side_effect=transient),patch('scratch.time.sleep'):
                with workspace(job,root/'test.log') as directory:
                    (directory/'sample.mkv').write_bytes(b'synthetic')
            self.assertEqual(len(calls),2);self.assertFalse(directory.exists());self.assertTrue((legacy/'keep').exists())
            self.assertNotIn('cleanup_warnings',job)

    def test_cleanup_and_log_errors_preserve_primary_error(self):
        with tempfile.TemporaryDirectory() as base:
            job={'id':'failure','output':str(Path(base)/'final.mkv')}
            with patch('scratch.shutil.rmtree',side_effect=PermissionError('locked')),patch('scratch.time.sleep'),patch('scratch.Path.open',side_effect=PermissionError('log locked')):
                with self.assertRaisesRegex(RuntimeError,'primary failure'):
                    with workspace(job,Path(base)/'test.log'):
                        raise RuntimeError('primary failure')
            self.assertEqual(len(job['cleanup_warnings']),1)

    @unittest.skipUnless(os.name=='nt','Windows read-only directory attribute')
    def test_readonly_scratch_tree_is_removed(self):
        import stat
        with tempfile.TemporaryDirectory() as base:
            job={'id':'readonly','output':str(Path(base)/'final.mkv')}
            with workspace(job,Path(base)/'test.log') as directory:
                clip=directory/'sample.mkv';clip.write_bytes(b'synthetic')
                os.chmod(clip,stat.S_IREAD)
                os.chmod(directory,stat.S_IREAD)
                self.assertTrue(directory.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)
            self.assertFalse(directory.exists())
            self.assertNotIn('cleanup_warnings',job)

    @unittest.skipUnless(os.name=='nt','Windows directory sharing semantics')
    def test_actual_windows_directory_lock(self):
        import ctypes
        from ctypes import wintypes
        api=ctypes.WinDLL('kernel32',use_last_error=True)
        api.CreateFileW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
        api.CreateFileW.restype=wintypes.HANDLE
        api.CloseHandle.argtypes=[wintypes.HANDLE]
        with tempfile.TemporaryDirectory() as base:
            job={'id':'lock','output':str(Path(base)/'final.mkv')};handle=None
            try:
                with workspace(job,Path(base)/'test.log') as directory:
                    handle=api.CreateFileW(str(directory),0x80000000,3,None,3,0x02000000,None)
                    self.assertNotEqual(handle,wintypes.HANDLE(-1).value)
                    (directory/'sample.mkv').write_bytes(b'synthetic')
                self.assertTrue(directory.exists());self.assertEqual(len(job['cleanup_warnings']),1)
            finally:
                if handle is not None:api.CloseHandle(handle)
            directory.rmdir()


class MissingOutputFolder(unittest.TestCase):
    def test_workspace_recreates_missing_output_folder(self):
        import tempfile
        from pathlib import Path
        from scratch import workspace
        with tempfile.TemporaryDirectory() as base:
            job = {'id': 'abc', 'output': str(Path(base) / 'gone' / 'sub' / 'x.mkv')}
            with workspace(job, Path(base) / 'log.txt') as directory:
                self.assertTrue(directory.is_dir())
