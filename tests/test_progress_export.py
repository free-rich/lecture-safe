import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from progress_export import Exporter, build_status, read_all


def job(i, status, hours, folder='A', paused=False):
    return dict(id=str(i), status=status, duration=hours * 3600, output=f'/out/{folder}/f{i}.mkv', user_paused=paused, sources=[dict(path=f'/in/{folder}/s{i}.mkv')])


class StatusTests(unittest.TestCase):
    def snap(self, **control):
        jobs = [job(1, 'done', 2), job(2, 'encoding', 2), job(3, 'pending', 4, 'B'), job(4, 'pending', 1, 'B', True)]
        return dict(platform='win32', jobs=jobs, active_progress={'2': dict(percent=50, speed='3.0x')}, queue_control=dict(control))

    def test_hours_percent_and_folders(self):
        doc, _ = build_status(self.snap(), 'PC', now=1000)
        t = doc['totals']
        self.assertEqual((t['hours_total'], t['hours_done'], t['percent']), (9.0, 3.0, 33.3))
        self.assertEqual(t['counts'], {'done': 1, 'encoding': 1, 'pending': 1, 'paused': 1})
        self.assertEqual({f['folder']: f['jobs'] for f in doc['folders']}, {'A': 2, 'B': 2})
        self.assertEqual(doc['active'][0]['percent'], 50.0); self.assertEqual(doc['active'][0]['name'], 's2.mkv')

    def test_eta_from_rate_and_ignores_hold(self):
        _, state = build_status(self.snap(), 'PC', now=1000)
        snap2 = self.snap(); snap2['active_progress']['2']['percent'] = 100
        doc, state2 = build_status(snap2, 'PC', now=1000 + 3600, previous=state)   # +1 h of video in 1 h
        self.assertAlmostEqual(state2['rate'], 1.0, places=3)
        self.assertEqual(doc['totals']['eta_seconds'], 5 * 3600)
        doc3, s3 = build_status(self.snap(hold=True, hold_mode='suspend', hold_reason='녹화'), 'PC', now=9999, previous=state2)
        self.assertEqual(s3['rate'], state2['rate']); self.assertTrue(doc3['hold']['on'])

    def test_finished_has_zero_eta(self):
        doc, _ = build_status(dict(jobs=[job(1, 'done', 1)], queue_control={}), 'Mac', now=5)
        self.assertEqual((doc['totals']['percent'], doc['totals']['eta_seconds']), (100.0, 0))


class ExportTests(unittest.TestCase):
    def test_write_read_and_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'state'; root.mkdir(); share = Path(tmp) / 'share'; share.mkdir()
            engine = SimpleNamespace(root=root, snapshot=lambda: dict(jobs=[job(1, 'done', 1)], queue_control={}))
            ex = Exporter(engine, interval=60); ex.configure('PC', str(share))
            ex.write_once(now=100)
            devices = read_all(share, now=100 + 10)
            self.assertEqual((devices[0]['device'], devices[0]['stale']), ('PC', False))
            self.assertTrue(read_all(share, now=100 + 500)[0]['stale'])
            self.assertEqual(json.loads((root / 'progress-export.json').read_text())['device'], 'PC')
            self.assertEqual(Exporter(engine).device, 'PC')

    def test_rejects_bad_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            ex = Exporter(SimpleNamespace(root=Path(tmp), snapshot=dict))
            with self.assertRaises(ValueError): ex.configure('../x', tmp)
            with self.assertRaises(ValueError): ex.configure('PC', str(Path(tmp) / 'missing'))


if __name__ == '__main__':
    unittest.main()
