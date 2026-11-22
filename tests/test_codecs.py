import unittest
from codec_presets import SPECS,spec,settings,video_options,profiles
class CodecOptions(unittest.TestCase):
    def test_defaults_and_platform(self):
        self.assertEqual(settings('libx264')['crf'],24);self.assertEqual(settings('libx264')['preset'],'veryfast')
        self.assertEqual(settings('libaom-av1')['crf'],32)
        self.assertEqual(spec('prores_videotoolbox_sw')['extension'],'mov')
        p=profiles(list(SPECS),'win32');self.assertFalse(p['h264_videotoolbox']['available']);self.assertTrue(p['h264_nvenc']['available'])
        for key in SPECS:video_options(dict(settings(key),encoder=key))
    def test_software_hardware_and_rate_controls(self):
        for key in ('h264_videotoolbox','prores_videotoolbox'):
            hw=video_options(dict(settings(key),encoder=key));sw=video_options(dict(settings(key+'_sw'),encoder=key+'_sw'))
            self.assertEqual(hw[hw.index('-allow_sw')+1],'0');self.assertEqual(sw[sw.index('-require_sw')+1],'1')
        a=video_options(dict(settings('libaom-av1'),encoder='libaom-av1'))
        self.assertIn('-cpu-used',a);self.assertNotIn('-preset',a)
        p=video_options(dict(settings('prores_ks'),encoder='prores_ks'))
        self.assertNotIn('-b:v',p);self.assertNotIn('-crf',p)
        with self.assertRaises(ValueError):settings('libx264',preset='p4')
        with self.assertRaises(ValueError):settings('libx264',crf=60)
        self.assertEqual(settings('libaom-av1',crf=60)['crf'],60)
