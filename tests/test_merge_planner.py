import os
import csv
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock

import plan_import
from merge_planner import plan_merges, parse_start
from scheduling import Scheduler, identity


def row(name, minutes, w=1920, h=1080, folder='X:/강의'):
    return dict(path=f'{folder}/{name}', duration=minutes * 60, width=w, height=h)


class PlannerTests(unittest.TestCase):
    def one(self, rows):
        clusters = plan_merges(rows)
        self.assertEqual(len(clusters), 1, [c['files'] for c in clusters])
        return clusters[0]

    def test_parse(self):
        self.assertEqual(parse_start('a/2022-12-18 20-36-53.mkv')[0].hour, 20)
        self.assertEqual(parse_start('a/no date.mp4'), (None, False))
        self.assertFalse(parse_start('a/2022-12-18.mp4')[1])

    def test_back_to_back_is_auto(self):
        c = self.one([row('2022-12-18 20-00-00.mkv', 60), row('2022-12-18 21-02-00.mkv', 30)])
        self.assertEqual(c['status'], 'auto'); self.assertFalse(c['midnight'])

    def test_midnight_continuation(self):
        c = self.one([row('2022-12-18 23-40-00.mkv', 40), row('2022-12-19 00-21-00.mkv', 30)])
        self.assertEqual(c['status'], 'auto'); self.assertTrue(c['midnight'])

    def test_short_break_same_day_is_auto(self):
        c = self.one([row('2022-12-18 10-00-00.mkv', 60), row('2022-12-18 11-40-00.mkv', 30)])
        self.assertEqual(c['status'], 'auto')

    def test_long_gap_same_day_needs_review(self):
        c = self.one([row('2022-12-18 08-00-00.mkv', 60), row('2022-12-18 20-00-00.mkv', 30)])
        self.assertEqual(c['status'], 'review'); self.assertIn('long_gap', c['review_reasons'])

    def test_overlap_needs_review(self):
        c = self.one([row('2022-12-18 10-00-00.mkv', 60), row('2022-12-18 10-30-00.mkv', 30)])
        self.assertEqual(c['status'], 'review'); self.assertIn('overlap', c['review_reasons'])

    def test_different_days_are_separate(self):
        self.assertEqual(len(plan_merges([row('2022-12-18 10-00-00.mkv', 60), row('2022-12-19 10-00-00.mkv', 60)])), 2)

    def test_same_date_without_time_needs_review(self):
        c = self.one([row('2022-12-18 a.mp4', 30), row('2022-12-18 b.mp4', 30)])
        self.assertEqual(c['status'], 'review'); self.assertIn('no_time', c['review_reasons'])

    def test_format_mismatch_needs_review(self):
        c = self.one([row('2022-12-18 20-00-00.mkv', 60), row('2022-12-18 21-00-00.mkv', 30, 1280, 720)])
        self.assertEqual(c['status'], 'review'); self.assertIn('format', c['review_reasons'])

    def test_too_long_needs_review(self):
        c = self.one([row('2022-12-18 00-00-00.mkv', 400), row('2022-12-18 06-41-00.mkv', 400)])
        self.assertEqual(c['status'], 'review'); self.assertIn('too_long', c['review_reasons'])

    def test_undated_file_is_single(self):
        c = self.one([row('lecture.mp4', 30)])
        self.assertEqual(c['status'], 'single'); self.assertFalse(c['merge'])

    def test_chain_of_three(self):
        c = self.one([row('2022-12-18 22-00-00.mkv', 60), row('2022-12-18 23-00-00.mkv', 60), row('2022-12-19 00-00-00.mkv', 30)])
        self.assertEqual((c['status'], len(c['files'])), ('auto', 3))


class FakeEngine:
    def __init__(self, root):
        root.mkdir(); self.root = root; self.jobs = []; self.worker = None; self.lock = threading.RLock()
        self.output_folders = set(); self.catalog = []; self.candidates = []; self.message = ''; self.input_root = None; self.start = Mock()
    def remember_output(self, p): self.output_folders.add(str(p))
    def validate_output(self, out, inp):
        if out == inp or inp.is_relative_to(out): raise ValueError('overlap')
    def probe(self, p): return identity(p)


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve(); self.src = self.base/'src'; self.src.mkdir()
        self.out = self.base/'out'/'강의A'
        names = [('2022-12-18 23-40-00.mkv', 40), ('2022-12-19 00-21-00.mkv', 30), ('2022-12-25 10-00-00.mkv', 60),
                 ('2022-12-25 20-00-00.mkv', 30), ('misc.mp4', 10)]
        self.rows = []
        for name, minutes in names:
            (self.src/name).write_bytes(b'x')
            self.rows.append({'배치': '1', '카테고리': '강의', '강의': '강의A', '원본경로': str(self.src/name), '길이(분)': str(minutes),
                              '해상도': '1920x1080', '출력폴더': str(self.out)})
        self.csv = self.base/'plan.csv'
        with open(self.csv, 'w', encoding='utf-8-sig', newline='') as h:
            w = csv.DictWriter(h, fieldnames=list(self.rows[0])); w.writeheader(); w.writerows(self.rows)

    def test_build_summary(self):
        plan = plan_import.build(plan_import.load_rows(self.csv))
        s = plan['summary']
        self.assertEqual((s['auto_merges'], s['review_merges'], s['singles'], s['midnight']), (1, 1, 1, 1))
        view = plan_import.public(plan)
        self.assertEqual(len(view['review']), 1)

    def test_apply_approves_only_clear_merges(self):
        sched = Scheduler(FakeEngine(self.base/'state'), threading.Lock(), clock=lambda: 2_000_000_000)
        created = plan_import.apply(sched, plan_import.build(plan_import.load_rows(self.csv)), device='mac')
        self.assertEqual((created['approved_merges'], created['review_merges'], created['single_files']), (1, 1, 1))
        lib = sched.data['library']
        merges = [g for g in lib if g['merge']]
        self.assertEqual(sorted(g['approved'] for g in merges), [False, True])
        self.assertTrue(all(g['options']['encoder'] == 'hevc_quality_videotoolbox' for g in lib))
        self.assertEqual(len(created['schedules']), 1)

    def test_macos_metadata_files_are_never_planned(self):
        rows = self.rows + [dict(self.rows[0], 원본경로=str(self.src/'._2022-12-25 10-00-00.mkv')),
                            dict(self.rows[0], 원본경로=str(self.src/'.DS_Store'))]
        plan = plan_import.build(rows)
        names = [Path(f).name for c in plan['clusters'] for f in c['files']]
        self.assertFalse([n for n in names if n.startswith('._') or n == '.DS_Store'])
        self.assertEqual(plan['summary']['files'], 5)

    def test_same_recording_on_several_drives_is_planned_once(self):
        a = dict(self.rows[2], 원본경로='K:\\보관\\2022-12-25 10-00-00.mkv')
        b = dict(self.rows[2], 원본경로='E:\\강의\\2022-12-25 10-00-00.mkv')
        kept, dropped = plan_import.dedupe_copies([a, b], lambda r: r['원본경로'])
        self.assertEqual([r['원본경로'][0] for r in kept], ['E'])
        self.assertEqual(len(dropped), 1)

    def test_files_already_in_a_schedule_are_registered_once(self):
        sched = Scheduler(FakeEngine(self.base/'state'), threading.Lock(), clock=lambda: 2_000_000_000)
        plan = plan_import.build(plan_import.load_rows(self.csv))
        first = plan_import.apply(sched, plan, device='pc')
        again = plan_import.apply(sched, plan, device='pc')
        self.assertEqual(len(again['schedules']), 0)
        self.assertEqual(again['groups'], 0)
        self.assertEqual(again['skipped_registered'], 5)
        self.assertEqual(len(sched.data['schedules']), len(first['schedules']))

    def test_failed_import_leaves_no_partial_groups(self):
        sched = Scheduler(FakeEngine(self.base/'state'), threading.Lock(), clock=lambda: 2_000_000_000)
        plan = plan_import.build(plan_import.load_rows(self.csv))
        real = sched.create
        sched.create = lambda **kw: (_ for _ in ()).throw(ValueError('boom'))
        with self.assertRaises(ValueError):
            plan_import.apply(sched, plan, device='pc')
        sched.create = real
        self.assertEqual(sched.data['library'], [])
        self.assertEqual(sched.data['schedules'], [])

    def test_path_map_for_mac(self):
        self.assertEqual(plan_import.map_path('H:\\강의\\a.mkv', [('H:\\', '/Volumes/H/')]), '/Volumes/H/강의/a.mkv')
        pairs = [['H:\\', '/Volumes/H/'], ['F:\\', '/Volumes/F/']]   # JSON lists from the dashboard
        self.assertEqual(plan_import.map_path('f:\\out\\x', pairs), '/Volumes/F/out/x')
        self.assertEqual(plan_import.map_path('D:\\keep\\a.mkv', pairs), 'D:\\keep\\a.mkv')
        self.assertEqual(plan_import.map_path('H:\\a.mkv', []), 'H:\\a.mkv')

    def test_fit_unicode_prefers_existing_spelling(self):
        import unicodedata
        nfd = self.base/unicodedata.normalize('NFD', '강의 폴더')
        nfd.mkdir(exist_ok=True)
        (nfd/unicodedata.normalize('NFD', '한글.mkv')).write_bytes(b'x')
        composed = unicodedata.normalize('NFC', str(nfd/'한글.mkv'))
        fitted = plan_import.fit_unicode(composed)
        self.assertTrue(os.path.exists(fitted))
        self.assertEqual(plan_import.fit_unicode('/no/such/한글.mkv'), '/no/such/한글.mkv')   # unknown stays unchanged

    def test_low_bitrate_helper(self):
        self.assertTrue(plan_import.is_low_bitrate(20 * 1048576, 300, 1920, 1080))     # ~560 kbit/s
        self.assertFalse(plan_import.is_low_bitrate(500 * 1048576, 600, 1920, 1080))   # ~7 Mbit/s
        self.assertFalse(plan_import.is_low_bitrate(20 * 1048576, 0, 1920, 1080))      # unknown duration
        self.assertFalse(plan_import.is_low_bitrate(0, 300, 1920, 1080))               # unknown size

    def test_low_bitrate_groups_are_copied_not_encoded(self):
        files = {}
        for folder, name in (('a', 'small.mp4'), ('b', 'big.mp4')):
            (self.base/folder).mkdir(exist_ok=True)
            files[name] = self.base/folder/name
            files[name].write_bytes(b'x')

        def csv_row(name, mb, minutes, out):
            return {'배치': '1', '카테고리': 'c', '강의': 'a', '원본경로': str(files[name]), '크기MB': mb, '길이(분)': minutes,
                    '해상도': '1920x1080', '출력폴더': str(self.base/'out'/out)}
        plan = plan_import.build([csv_row('small.mp4', '20', '5', 'a'), csv_row('big.mp4', '500', '10', 'b')])
        low = {Path(c['files'][0]).name: c['low'] for c in plan['clusters']}
        self.assertEqual(low, {'small.mp4': True, 'big.mp4': False})
        self.assertEqual(plan['summary']['low_copy'], 1)
        sched = Scheduler(FakeEngine(self.base/'state3'), threading.Lock(), clock=lambda: 2_000_000_000)
        created = plan_import.apply(sched, plan, device='mac')
        self.assertEqual(created['copied_groups'], 1)
        self.assertFalse(any(s['auto_start'] for s in sched.data['schedules']))
        self.assertTrue(all(s['tail_policy']=='auto' for s in sched.data['schedules']))
        self.assertTrue(sched.data['library'] and all(g['tail_policy']=='auto' for g in sched.data['library']))
        sched2 = Scheduler(FakeEngine(self.base/'state4'), threading.Lock(), clock=lambda: 2_000_000_000)
        plan_import.apply(sched2, plan, device='mac', run_now=True)
        self.assertTrue(all(s['auto_start'] and s['requested'] for s in sched2.data['schedules']))
        by_name = {Path(g['files'][0]['path'] if isinstance(g['files'][0], dict) else g['files'][0]).name: g for g in sched.data['library']}
        self.assertEqual(by_name['small.mp4']['options'], {'encoder': 'hevc_videotoolbox', 'strategy': 'copy', 'audio_mode': 'preserve'})
        self.assertEqual(by_name['big.mp4']['options']['encoder'], 'hevc_quality_videotoolbox')
        self.assertEqual(by_name['big.mp4']['options']['audio_mode'], 'mono')

    def test_checkbox_decisions(self):
        plan = plan_import.build(plan_import.load_rows(self.csv))
        auto = next(c for c in plan['clusters'] if c['status'] == 'auto'); review = next(c for c in plan['clusters'] if c['status'] == 'review')
        self.assertEqual(len({c['key'] for c in plan['clusters']}), len(plan['clusters']))
        out = plan_import.decide(plan, {auto['key']: 'split', review['key']: 'merge', 'unknown': 'split'})
        s = out['summary']
        self.assertEqual((s['auto_merges'], s['review_merges'], s['singles']), (1, 0, 3))   # auto split in 2, review approved
        self.assertEqual(plan_import.decide(plan, None)['summary'], plan['summary'])
        sched = Scheduler(FakeEngine(self.base/'state2'), threading.Lock(), clock=lambda: 2_000_000_000)
        created = plan_import.apply(sched, out)
        self.assertEqual((created['approved_merges'], created['review_merges']), (1, 0))

    def test_groups_carry_tail_policy_and_no_option_leaks(self):
        for row, mb in zip(self.rows, (10, 10, 4000, 4000, 4000)):
            row['크기MB'] = str(mb)
        p = self.base/'sized2.csv'
        with open(p, 'w', encoding='utf-8-sig', newline='') as h:
            w = csv.DictWriter(h, fieldnames=list(self.rows[0])); w.writeheader(); w.writerows(self.rows)
        sched = Scheduler(FakeEngine(self.base/'state4'), threading.Lock(), clock=lambda: 2_000_000_000)
        plan_import.apply(sched, plan_import.build(plan_import.load_rows(p)), device='mac')
        self.assertTrue(sched.data['library'])
        self.assertTrue(all(g['tail_policy'] == 'auto' for g in sched.data['library']))   # a group's own 'off' would override the schedule
        self.assertEqual(sched.data['schedules'][0]['options'], {})   # crf 55 must not reach hevc_videotoolbox

    def test_bad_csv(self):
        bad = self.base/'bad.csv'; bad.write_text('a,b\n1,2\n', encoding='utf-8')
        with self.assertRaises(ValueError): plan_import.load_rows(bad)


if __name__ == '__main__':
    unittest.main()
