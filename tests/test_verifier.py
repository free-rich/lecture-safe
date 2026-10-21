import hashlib, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verifier import Verifier
class Rechecks(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.file=self.root/'done.mkv';self.file.write_bytes(b'media')
  self.v=Verifier(self.root/'verify','http://127.0.0.1:1','test')
  self.j={'id':'test','status':'done','output':str(self.file),'result_bytes':5,'duration':2}
 def tearDown(self): self.tmp.cleanup()
 def test_completed_recheck_preserves_media_and_encoder_queue(self):
  queue=self.root/'queue.json';queue.write_text('encoder untouched')
  with patch.object(self.v,'jobs',return_value=[self.j]),patch.object(self.v.engine,'validate',return_value={}) as validate:
   self.v.enqueue('test');self.v.thread.join(5)
  self.assertEqual(self.v.checks['test']['status'],'passed');validate.assert_called_once()
  self.assertEqual(self.file.read_bytes(),b'media');self.assertEqual(queue.read_text(),'encoder untouched')
 def test_size_change_rejected(self):
  self.file.write_bytes(b'truncated')
  with self.assertRaisesRegex(ValueError,'크기'):self.v.check({'job':self.j})
 def test_prior_hash_mismatch_rejected(self):
  with patch.object(self.v.engine,'validate',return_value={}):
   with self.assertRaisesRegex(ValueError,'SHA-256'):self.v.check({'job':self.j,'previous_sha256':'bad'})
 def test_incomplete_jobs_cannot_be_rechecked(self):
  with patch.object(self.v,'jobs',return_value=[dict(self.j,status='encoding')]):
   with self.assertRaises(ValueError):self.v.enqueue('test')
 def test_decode_failure_is_reported(self):
  with patch.object(self.v,'jobs',return_value=[self.j]),patch.object(self.v.engine,'validate',side_effect=ValueError('decode corruption')):
   self.v.enqueue('test');self.v.thread.join(5)
  self.assertEqual(self.v.checks['test']['status'],'failed');self.assertIn('decode',self.v.checks['test']['error'])
