import threading,unittest
from desktop import CloseController
class Closing(unittest.TestCase):
    def test_callback_returns_while_confirmation_waits_and_coalesces(self):
        entered=threading.Event();release=threading.Event();calls=[]
        def confirm():
            calls.append(threading.current_thread().name);entered.set();release.wait(3);return True
        c=CloseController(lambda:True,confirm,lambda:calls.append('cleanup'),lambda:calls.append('destroy'))
        self.assertFalse(c.request());self.assertTrue(entered.wait(1))
        self.assertFalse(c.request());self.assertEqual(len(calls),1)
        release.set();c.worker.join(2);self.assertFalse(c.worker.is_alive())
        self.assertEqual(calls,['desktop-close','cleanup','destroy']);self.assertTrue(c.request())
    def test_cancel_preserves_work_and_allows_retry(self):
        calls=[];answers=iter([False,True])
        c=CloseController(lambda:True,lambda:next(answers),lambda:calls.append('cleanup'),lambda:calls.append('destroy'))
        self.assertFalse(c.request());c.worker.join(2);self.assertEqual(calls,[]);self.assertFalse(c.approved)
        self.assertFalse(c.request());c.worker.join(2);self.assertEqual(calls,['cleanup','destroy'])
    def test_idle_skips_dialog_and_waits_off_ui_thread(self):
        entered=threading.Event();release=threading.Event();calls=[]
        def cleanup():entered.set();release.wait(3);calls.append('cleanup')
        c=CloseController(lambda:False,lambda:self.fail('idle confirmation'),cleanup,lambda:calls.append('destroy'))
        self.assertFalse(c.request());self.assertTrue(entered.wait(1));self.assertFalse(c.approved)
        self.assertFalse(c.request());release.set();c.worker.join(2);self.assertEqual(calls,['cleanup','destroy'])
    def test_cleanup_failure_keeps_window_and_can_retry(self):
        errors=[];destroyed=[]
        def fail():raise OSError('test cleanup failure')
        c=CloseController(lambda:False,lambda:True,fail,lambda:destroyed.append(True),error=errors.append)
        self.assertFalse(c.request());c.worker.join(2);self.assertEqual(len(errors),1)
        self.assertFalse(c.pending);self.assertFalse(c.approved);self.assertEqual(destroyed,[])
        c.cleanup=lambda:None;c.request();c.worker.join(2);self.assertEqual(destroyed,[True])
