import errno
import os
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from publication import publish,retire_staging_copy

class Publication(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name);self.part=self.root/'media.partial';self.target=self.root/'media.mkv';self.data=b'original video bytes'*100;self.part.write_bytes(self.data)
 def test_hardlink_success_removes_only_part(self):
  self.assertEqual(publish(self.part,self.target),[]);self.assertEqual(self.target.read_bytes(),self.data);self.assertFalse(self.part.exists())
 def test_exfat_copy_hash_and_cleanup(self):
  with patch('publication.os.link',side_effect=OSError(errno.ENOTSUP,'exfat')):self.assertEqual(publish(self.part,self.target),[])
  self.assertEqual(self.target.read_bytes(),self.data);self.assertFalse(self.part.exists())
 def test_windows_unsupported_link_mapping_uses_copy(self):
  error=OSError(errno.EINVAL,'unsupported filesystem');error.winerror=50
  with patch('publication.os.link',side_effect=error):self.assertEqual(publish(self.part,self.target),[])
  self.assertEqual(self.target.read_bytes(),self.data)
 def test_copy_collision_preserves_both_files(self):
  self.target.write_bytes(b'existing')
  with patch('publication.os.link',side_effect=OSError(errno.ENOTSUP,'exfat')):
   with self.assertRaises(FileExistsError):publish(self.part,self.target)
  self.assertEqual(self.target.read_bytes(),b'existing');self.assertEqual(self.part.read_bytes(),self.data)
 def test_hash_failure_keeps_part_and_removes_owned_incomplete_copy(self):
  with patch('publication.os.link',side_effect=OSError(errno.ENOTSUP,'exfat')),patch('publication.sha256',return_value='bad'):
   with self.assertRaises(ValueError):publish(self.part,self.target)
  self.assertTrue(self.part.exists());self.assertFalse(self.target.exists())
 def test_copy_cancellation_keeps_part(self):
  calls=iter([False,True])
  with patch('publication.os.link',side_effect=OSError(errno.ENOTSUP,'exfat')):
   with self.assertRaises(RuntimeError):publish(self.part,self.target,lambda:next(calls))
  self.assertTrue(self.part.exists());self.assertFalse(self.target.exists())
 def test_part_cleanup_failure_does_not_invalidate_result(self):
  original=Path.unlink
  def unlink(p,*a,**kw):
   if p==self.part:raise PermissionError('locked')
   return original(p,*a,**kw)
  with patch.object(Path,'unlink',unlink):self.assertTrue(publish(self.part,self.target))
  self.assertEqual(self.target.read_bytes(),self.data)

@unittest.skipIf(os.name=='nt','Legacy reference-link retirement is a Mac migration helper')
class RetireStaging(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);r=Path(self.temp.name);self.stage=r/'stage';self.out=r/'ssd';self.stage.mkdir();self.out.mkdir();self.a=self.stage/'video.mkv';self.b=self.out/'video.mkv';self.data=b'validated result';self.a.write_bytes(self.data);self.b.write_bytes(self.data);self.digest=hashlib.sha256(self.data).hexdigest()
 def retire(self,**kw):return retire_staging_copy(self.a,self.b,self.digest,self.stage,self.out,**kw)
 def test_verified_copy_is_replaced_by_reference_not_a_second_video(self):
  self.assertEqual(self.retire(),len(self.data));self.assertTrue(self.a.is_symlink());self.assertEqual(self.a.read_bytes(),self.data);self.assertEqual(self.b.read_bytes(),self.data);self.assertEqual(self.retire(),0)
 def test_bad_destination_never_removes_staging(self):
  self.b.write_bytes(b'bad')
  with self.assertRaises(ValueError):self.retire()
  self.assertFalse(self.a.is_symlink());self.assertEqual(self.a.read_bytes(),self.data)
 def test_original_input_never_removed(self):
  with self.assertRaises(ValueError):self.retire(protected_inputs=[self.a])
  self.assertFalse(self.a.is_symlink())
 def test_outside_staging_is_rejected(self):
  with self.assertRaises(ValueError):retire_staging_copy(self.a,self.b,self.digest,self.stage/'other',self.out)
  self.assertFalse(self.a.is_symlink())
 def test_changed_source_between_hash_and_replace_is_rejected(self):
  from publication import sha256
  def changed(p,*args):
   result=sha256(p,*args)
   if p==self.b:self.a.write_bytes(b'changed')
   return result
  with patch('publication.sha256',side_effect=changed):
   with self.assertRaises(ValueError):self.retire()
  self.assertFalse(self.a.is_symlink());self.assertEqual(self.b.read_bytes(),self.data)
