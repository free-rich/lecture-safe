import copy
import json
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock
import test_scheduling as fixtures
from scheduling import identity, key, Scheduler
from automation import chapter


class AutomationTests(unittest.TestCase):
    setUp=fixtures.SchedulingTests.setUp
    file=fixtures.SchedulingTests.file
    create=fixtures.SchedulingTests.create
    run_schedule=fixtures.SchedulingTests.run_schedule
    def group(self,files,**kw):
        return self.s.library.save(name='강의 A',files=files,merge=len(files)>1,approved=True,**kw)
    def managed(self,g,**kw):
        return self.s.create(group_ids=[g['id']],output=str(self.folder/'converted'),**kw)
    def test_missing_edit_targets_have_actionable_errors(self):
        before=copy.deepcopy(self.s.data)
        for action in ('update','run','remove'):
            with self.assertRaisesRegex(ValueError,'새로고침'):
                self.s.action(action,'deleted')
        with self.assertRaisesRegex(ValueError,'다시 선택'):
            self.s.library.find('deleted')
        self.assertEqual(self.s.data,before)

    def test_group_edit_supersedes_unqueued_tail_review_only(self):
        a=self.file('a.mkv');b=self.file('b.mkv');g=self.group([a,b]);s=self.managed(g)
        candidate=dict(id='tail',library_id=g['id'],files=g['files'],status='tail_review')
        queued=dict(id='queued',library_id=g['id'],files=g['files'],status='queued',jobs=['existing'])
        live=self.s.find(s['id']);live['groups']=[candidate,queued]
        self.s.library.save(gid=g['id'],files=[b,a],merge=True,approved=True)
        self.assertEqual(candidate['status'],'superseded')
        self.assertEqual(queued['status'],'queued')
        self.assertEqual(queued['jobs'],['existing'])

    def test_cross_date_saved_group_has_one_approval_and_keeps_order(self):
        a=self.file('2026-01-01.mkv');b=self.file('2026-02-02.mkv');g=self.group([b,a],normalize=True,options={'encoder':'libx265','crf':26})
        s=self.managed(g,run_now=True,auto_start=True);self.s.tick()
        self.assertEqual(self.e.jobs[0]['paths'],[b,a]);self.assertTrue(self.e.jobs[0]['normalize']);self.assertEqual(self.e.jobs[0]['crf'],26)
        self.assertEqual(self.s.find(s['id'])['groups'][0]['status'],'queued');self.e.start.assert_called_once()
    def test_group_edit_never_changes_an_existing_job(self):
        a=self.file('a.mkv');b=self.file('b.mkv');g=self.group([a,b]);s=self.managed(g,run_now=True);self.s.tick();before=copy.deepcopy(self.e.jobs)
        edited=self.s.library.save(gid=g['id'],name='수정',files=[b,a],merge=True,approved=False)
        self.assertFalse(edited['approved']);self.assertEqual(self.e.jobs,before);self.assertTrue(Path(a).exists())
    def test_unapproved_group_waits(self):
        a=self.file('a.mkv');b=self.file('b.mkv');g=self.s.library.save(files=[a,b],merge=True)
        s=self.managed(g,run_now=True);self.s.tick();self.assertFalse(self.e.jobs);self.assertEqual(self.s.find(s['id'])['groups'][0]['status'],'review')
    def test_folder_does_not_steal_files_from_an_unapproved_group(self):
        a=self.file('a.mkv');b=self.file('b.mkv');g=self.s.library.save(files=[a,b],merge=True)
        s=self.s.create(group_ids=[g['id']],folders=[str(self.folder)],output=str(self.folder/'converted'),run_now=True)
        self.s.tick();self.assertFalse(self.e.jobs);self.assertEqual(len(self.s.find(s['id'])['groups']),1)
    def test_split_groups_reset_approval_and_keep_originals(self):
        files=[self.file(x+'.mkv') for x in ('a','b','c')];g=self.group(files)
        new=self.s.library.split(g['id'],[files[2]])
        self.assertFalse(self.s.library.find(g['id'])['approved']);self.assertFalse(new['approved']);self.assertFalse(new['merge'])
        self.assertTrue(all(Path(p).exists() for p in files))
    def test_delete_group_and_schedule_preserve_jobs(self):
        a=self.file('a.mkv');g=self.group([a]);s=self.managed(g,run_now=True);self.s.tick();before=copy.deepcopy(self.e.jobs)
        self.s.action('group-remove',gid=g['id']);self.s.action('remove',s['id'])
        self.assertEqual(self.e.jobs,before);self.assertTrue(Path(a).exists());self.assertFalse(self.s.snapshot()['library'])
    def test_explicit_cancel_only_pending_jobs_releases_claim(self):
        a=self.file('a.mkv');g=self.group([a]);s=self.managed(g,run_now=True);self.s.tick()
        self.e.jobs.append(dict(id='active',status='encoding',schedule_origin={'schedule_id':s['id']},output='active.mkv'))
        self.s.action('cancel-pending',s['id']);self.assertEqual(self.e.jobs[0]['status'],'cancelled');self.assertEqual(self.e.jobs[1]['status'],'encoding');self.assertNotIn(key(identity(a)),self.s.data['ledger'])
    def test_duplicate_selected_groups_rejected(self):
        a=self.file('a.mkv');g=self.group([a]);h=self.group([a])
        with self.assertRaisesRegex(ValueError,'중복'):self.s.create(group_ids=[g['id'],h['id']],output=str(self.folder/'converted'))
    def test_schedule_update_keeps_identity_and_existing_jobs(self):
        a=self.file('a.mkv');s=self.create(files=[a],folders=[],run_now=True);self.s.tick();before=copy.deepcopy(self.e.jobs)
        self.s.action('update',s['id'],name='수정된 스케줄',files=[a],output=str(self.folder/'new-output'),normalize=True,options={'encoder':'libx265','crf':22})
        updated=self.s.find(s['id']);self.assertEqual(updated['name'],'수정된 스케줄');self.assertEqual(updated['options']['crf'],22);self.assertEqual(self.e.jobs,before)
        self.assertEqual(len(self.s.data['schedules']),1)
    def test_failed_candidate_can_be_approved_again_in_place(self):
        a=self.file('a.mkv');b=self.file('b.mkv');s=self.create(files=[a,b],folders=[],custom_merge=True,normalize=True);self.run_schedule(s['id']);g=self.s.find(s['id'])['groups'][0]
        self.assertTrue(g['normalize']);g.update(status='failed',error='이전 실패')
        self.s.action('approve',s['id'],group=g['id'],paths=[a,b],merge=True,approved=True,normalize=True);self.s.tick()
        self.assertEqual(g['status'],'queued');self.assertNotIn('error',g);self.assertTrue(self.e.jobs[0]['normalize'])
    def test_visible_exclusions_and_confirmed_reprocessing(self):
        a=self.file('a.mkv');s=self.create();self.run_schedule(s['id']);self.run_schedule(s['id']);saved=self.s.find(s['id'])
        self.assertEqual(len(saved['excluded']),1);self.assertIn('제외 1개',saved['message'])
        with self.assertRaisesRegex(ValueError,'진행 중'):self.s.action('reprocess',s['id'],confirmed=True)
        self.e.jobs[0]['status']='done';self.s.action('reprocess',s['id'],confirmed=True);self.s.tick();self.assertEqual(len(self.e.jobs),2)
    def test_chapter_names_split_same_day_and_parent_folder_output_is_preserved(self):
        self.file('강의/2026-01-01_chapter1_01.mkv');self.file('강의/2026-01-01_chapter1_02.mkv');self.file('강의/2026-01-01_chapter2_01.mkv')
        s=self.create();self.run_schedule(s['id']);groups=self.s.find(s['id'])['groups'];self.assertEqual(len(groups),2);self.assertIn('챕터 1',groups[0]['label']);self.assertEqual(chapter('a_챕터2.mkv'),'챕터 2')
        # Only one chapter2 source: individual output remains in its relative folder.
        self.assertEqual(Path(self.e.jobs[0]['output']).parent,self.folder/'converted'/'강의')
    def test_individual_folder_rule_never_merges_same_day(self):
        self.file('2026-01-01 a.mkv');self.file('2026-01-01 b.mkv');s=self.create(grouping='individual');self.run_schedule(s['id']);self.assertEqual(len(self.e.jobs),2)
    def test_tail_automation_applies_only_eligible_ranges_and_filters_per_file_cuts(self):
        a=self.file('a.mkv');b=self.file('b.mkv');self.e.probe=lambda p:dict(identity(p),duration=100)
        self.e.analyze_tails=Mock(return_value={'status':'done','cuts':{a:{'start':0,'end':70,'approved':True}},'review':0,'failed':0})
        g=self.group([a,b],tail_policy='auto');s=self.managed(g,run_now=True);self.s.tick()
        self.assertEqual(self.e.jobs[0]['cuts'],{a:{'start':0,'end':70,'approved':True}})
        self.assertEqual(self.e.analyze_tails.call_args.kwargs['auto_apply'],True)
    def test_tail_review_pauses_only_candidate_until_approved(self):
        a=self.file('a.mkv');self.e.probe=lambda p:dict(identity(p),duration=100)
        self.e.analyze_tails=Mock(return_value={'status':'done','cuts':{a:{'start':0,'end':70,'approved':False}},'review':0,'failed':0})
        g=self.group([a],tail_policy='review');s=self.managed(g,run_now=True);self.s.tick();candidate=self.s.find(s['id'])['groups'][0]
        self.assertFalse(self.e.jobs);self.assertEqual(candidate['status'],'tail_review');self.assertEqual(candidate['tail_durations'][a],100)
        self.s.action('approve-tail',s['id'],group=candidate['id'],cuts={a:{'start':0,'end':70,'approved':True}},approved=True);self.s.tick();self.assertEqual(len(self.e.jobs),1)
    def test_group_state_survives_restart(self):
        g=self.group([self.file('a.mkv')]);restored=Scheduler(self.e,self.busy,clock=lambda:self.now)
        self.assertEqual(restored.snapshot()['library'][0]['id'],g['id'])
    def test_cancelled_claim_is_not_recovered_after_restart(self):
        a=self.file('a.mkv');g=self.group([a]);s=self.managed(g,run_now=True);self.s.tick();self.s.action('cancel-pending',s['id'])
        restored=Scheduler(self.e,self.busy,clock=lambda:self.now);self.assertNotIn(key(identity(a)),restored.data['ledger'])
    def test_missing_group_does_not_block_other_groups(self):
        a=self.file('a.mkv');b=self.file('b.mkv');g=self.group([a]);h=self.group([b]);Path(a).unlink()
        s=self.s.create(group_ids=[g['id'],h['id']],output=str(self.folder/'converted'),run_now=True)
        self.s.tick();self.assertEqual(self.e.jobs[0]['paths'],[b]);self.assertEqual(self.s.find(s['id'])['groups'][0]['status'],'failed')
    def test_auto_start_prepares_one_group_at_a_time(self):
        a=self.file('a.mkv');b=self.file('b.mkv');g=self.group([a]);h=self.group([b])
        self.s.create(group_ids=[g['id'],h['id']],output=str(self.folder/'converted'),run_now=True)
        self.s.tick();self.assertEqual(len(self.e.jobs),1);self.e.jobs[0]['status']='done';self.s.tick();self.assertEqual(len(self.e.jobs),2)
    def test_schedule_group_output_inside_another_source_is_rejected(self):
        a=self.file('first/a.mkv');b=self.file('second/b.mkv');g=self.group([a,b])
        with self.assertRaises(ValueError):self.s.create(group_ids=[g['id']],output=str(self.folder/'second'))

    def test_unsupported_tail_rule_fails_before_state_changes(self):
        a=self.file('a.mkv')
        with self.assertRaises(ValueError):self.group([a],tail_policy='bad')
        self.assertFalse(self.s.data['library'])
