import json,unittest
from unittest.mock import patch
from environment import discover
from timing import profile,estimate
class Hardware(unittest.TestCase):
    def test_actual_multiple_gpus_are_queried_not_assumed(self):
        cim=json.dumps({'cpu':'Intel test CPU','gpus':[{'Name':'Intel UHD test','DriverVersion':'1'},{'Name':'NVIDIA RTX test','DriverVersion':'2'}]})
        outputs=[cim,'0, NVIDIA RTX test, GPU-secret-a, 580.00\n1, NVIDIA GTX test, GPU-secret-b, 580.00','ffmpeg version test']
        discover.cache_clear()
        try:
            with patch('environment.sys.platform','win32'),patch('environment.shutil.which',return_value='/test/nvidia-smi'),patch('environment.Path.is_file',return_value=True),patch('environment.run',side_effect=outputs):info=discover('test-ffmpeg')
        finally:discover.cache_clear()
        self.assertEqual(info['cpu'],'Intel test CPU');self.assertEqual([g['index'] for g in info['nvidia']],[0,1])
        self.assertEqual(info['nvidia'][0]['name'],'NVIDIA RTX test')
        self.assertNotIn('GPU-secret',json.dumps(info));self.assertNotIn('1050',json.dumps(info))
    def test_pc_gpu_and_disk_changes_invalidate_measurement(self):
        base={'sources':[{'streams':[{'codec_type':'video','codec_name':'h264','width':1920,'height':1080,'r_frame_rate':'30/1'}]}],'encoder':'hevc_nvenc','environment_id':'machine-a','storage_id':'disk-a','gpu_index':0,'duration':100,'bitrate':2500}
        reference={'status':'done','profile':profile(base),'duration':100,'encode_seconds':20,'validation_seconds':5}
        self.assertTrue(estimate(base,[reference])['known'])
        for key,value in [('environment_id','machine-b'),('gpu_index',1),('storage_id','disk-b')]:self.assertFalse(estimate(dict(base,**{key:value}),[reference])['known'])
