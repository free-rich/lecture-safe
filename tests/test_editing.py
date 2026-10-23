import unittest
from editing import apply_ranges, kept_duration, trailing_interval
class Ranges(unittest.TestCase):
    def test_bounds_and_explicit_approval(self):
        row={'path':'a','duration':100}
        for cut in [{'start':0,'end':80},{'start':-1,'end':80,'approved':True},{'start':90,'end':120,'approved':True},{'start':80,'end':80.1,'approved':True}]:
            with self.assertRaises(ValueError):apply_ranges([row],{'a':cut})
        out=apply_ranges([row],{'a':{'start':10,'end':80,'approved':True}})[0]
        self.assertEqual(kept_duration(out),70);self.assertNotIn('trim_start',row)
        with self.assertRaises(ValueError):apply_ranges([row],{'other':{'start':0,'end':80}})
    def test_nontrailing_silence_and_freeze_not_used(self):
        self.assertIsNone(trailing_interval('silence_start: 10\nsilence_end: 20','silence',100))
        self.assertEqual(trailing_interval('silence_start: 10\nsilence_end: 100','silence',100),10)
        self.assertIsNone(trailing_interval('freeze_start: 10\nfreeze_end: 30','freeze',100))
        self.assertEqual(trailing_interval('freeze_start: 10\nfreeze_end: 30\nfreeze_start: 80','freeze',100),80)
