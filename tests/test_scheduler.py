import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from workflow.scheduler import (
    Task, Seat, Grant, Assignment, ScheduleError, schedule,
)


def case():
    tasks = [Task('first', 'image', 5, ('screen',)), Task('second', 'image', 4, ('screen',)),
             Task('third', 'text', 2, ('cpu',)), Task('after', 'text', 10, ('other',), ('first',))]
    seats = [Seat('a', 'local', ('image',)), Seat('b', 'local', ('image',)),
             Seat('c', 'local', ('text',))]
    grants = [Grant(t.key, s.name, s.adapter, True) for t in tasks for s in seats if t.kind in s.capabilities]
    states = {t.key: 'queued' for t in tasks}
    return tasks, seats, states, {}, grants


class SchedulingTests(unittest.TestCase):
    def test_priority_and_independent_parallel(self):
        p = schedule(*case())
        self.assertEqual([a.task for a in p.assignments], ['first', 'third'])
        self.assertEqual(p.blocked, {'after': 'dependency_not_accepted', 'second': 'resource_conflict'})

    def test_unknown_keeps_lock_and_other_work(self):
        t,s,states,l,g = case()
        states['first']='unknown'
        l.update(screen='first', **{'seat:a':'first'})
        p=schedule(t,s,states,l,g)
        self.assertEqual([a.task for a in p.assignments],['third'])
        self.assertEqual(p.blocked['second'],'resource_conflict')

    def test_accepted_dependency_unlocks_only_next(self):
        t,s,states,l,g=case();states['first']='accepted'
        self.assertEqual([a.task for a in schedule(t,s,states,l,g).assignments],['after','second'])

    def test_no_grant_no_assignment(self):
        t,s,states,l,g=case()
        self.assertFalse(schedule(t,s,states,l,[]).assignments)

    def test_exact_grants_not_transferred(self):
        t,s,states,l,g=case()
        p=schedule(t,s,states,l,[Grant('first','b','local',True)])
        self.assertEqual([(a.task,a.seat) for a in p.assignments],[('first','b')])

    def test_conflicting_grants(self):
        t,s,states,l,g=case()
        with self.assertRaisesRegex(ScheduleError,'conflicting_grants'):
            schedule(t,s,states,l,g+[Grant('first','a','local',False)])

    def test_unknown_grant(self):
        t,s,states,l,g=case()
        with self.assertRaises(ScheduleError):
            schedule(t,s,states,l,g+[Grant('first','a','other',True)])

    def test_bad_lock_is_not_ignored(self):
        t,s,states,l,g=case();states['first']='unknown'
        with self.assertRaisesRegex(ScheduleError,'active_task_lock_snapshot_incomplete'):
            schedule(t,s,states,l,g)

    def test_missing_dependency(self):
        with self.assertRaisesRegex(ScheduleError,'missing_dependency'):
            schedule([Task('x','text',1,(),('y',))],[],{'x':'queued'},{},[])

    def test_cycle(self):
        with self.assertRaisesRegex(ScheduleError,'dependency_cycle'):
            schedule([Task('x','text',1,(),('y',)),Task('y','text',1,(),('x',))],[],{'x':'queued','y':'queued'},{},[])

    def test_strict_types_and_duplicate_resources(self):
        with self.assertRaises(ScheduleError): Grant('x','s','a',1)
        with self.assertRaises(ScheduleError): Task('x','text',True,())
        with self.assertRaises(ScheduleError): Task('x','text',1,('r','r'))

    def test_duplicate_key_and_incomplete_snapshot(self):
        t,s,states,l,g=case()
        with self.assertRaises(ScheduleError):schedule(t+[t[0]],s,states,l,g)
        del states['first']
        with self.assertRaises(ScheduleError):schedule(t,s,states,l,g)


class ActualLedgerTests(unittest.TestCase):
    def test_distinct_claims_and_unknown_recovery_original(self):
        root=os.environ.get('LEDGER_ROOT')
        if not root:self.skipTest('LEDGER_ROOT must point to reviewed v0.1.0 checkout')
        with tempfile.TemporaryDirectory() as d:
            db=str(Path(d)/'ledger.sqlite')
            env=os.environ.copy();env.pop('PYTHONPATH',None);env.pop('PYTHONHOME',None)
            def cli(*a,token=None,fail=False):
                if token:a+=('--token-stdin',)
                r=subprocess.run([sys.executable,'-B','-m','agent_receipt_ledger','--db',db,*a],cwd=root,env=env,input=token+'\n' if token else None,text=True,capture_output=True,timeout=10)
                if fail:
                    self.assertNotEqual(r.returncode,0);return
                self.assertEqual(r.returncode,0,r.stderr)
                return json.loads(r.stdout)
            cli('init')
            t,s,states,l,g=case();p=schedule(t,s,states,l,g)
            first,third=p.assignments
            for k,rs in [('first',first.resources),('third',third.resources),('second',('screen','seat:b'))]:
                cli('add','--key',k,'--goal','fictional','--source','fixture','--acceptance','independent evidence',*[z for x in rs for z in ('--resource',x)])
            claim=cli('claim','first','--authorization','fixture approval','--reason','synthetic','--seat','a')
            token=claim['token']
            cli('claim','second','--authorization','fixture approval','--reason','synthetic','--seat','b',fail=True)
            cli('claim','third','--authorization','fixture approval','--reason','synthetic','--seat','c')
            # The production scheduler cannot submit anything. This test alone
            # simulates a known, isolated synthetic attempt through the existing
            # Ledger fixture API, with no adapter, import hook or provider call.
            attempt='attempt-1'
            payload_digest=hashlib.sha256(b'fictional').hexdigest()
            cli('start','first','--attempt-id',attempt,'--provider','local',
                '--payload-sha256',payload_digest,token=token)
            self.assertEqual(cli('show','first')['status'],'started')
            cli('unknown','first',token=token)
            self.assertEqual(cli('show','first')['status'],'unknown')
            cli('claim','first','--authorization','fixture approval','--reason','synthetic',fail=True)
            cli('claim','second','--authorization','fixture approval','--reason','synthetic',fail=True)
            cli('receipt','first','--ref','run-1',token=token)
            self.assertEqual(cli('show','first')['status'],'received')
            cli('claim','second','--authorization','fixture approval','--reason','synthetic',fail=True)
            self.assertEqual(cli('show','third')['status'],'claimed')
            # A separate fictional reviewer verifies the recovered original.
            # The transport does not create quality or terminal authorization.
            proof_root=Path(d).resolve()/'review';proof_root.mkdir()
            artifact=b'synthetic reviewed output'
            digest=hashlib.sha256(artifact).hexdigest()
            (proof_root/'artifact.txt').write_bytes(artifact)
            intent={'task_id':'first','attempt_id':attempt,'provider':'local',
                    'payload_sha256':payload_digest,'provider_run_id':'run-1'}
            events=[{**intent,'event_id':str(i),'kind':kind,'verified':True,**fields}
                    for i,(kind,fields) in enumerate([
                        ('terminal',{'terminal_reason':'completed'}),
                        ('artifact',{'artifact_sha256':digest,'artifact_complete':True}),
                        ('budget',{'zero_extra_cost':True}),
                        ('quality',{'artifact_sha256':digest,'independent_quality_pass':True})
                    ])]
            proof=json.dumps({'intent':intent,'events':events,'artifact_path':'artifact.txt',
                              'resource_locks':list(first.resources),'seat':'a'}).encode()
            (proof_root/'proof.json').write_bytes(proof)
            cli('accept','first','--proof-root',str(proof_root),'--proof-file','proof.json',
                '--proof-sha256',hashlib.sha256(proof).hexdigest(),'--review-ref',
                'independent synthetic review',token=token)
            self.assertEqual(cli('show','first')['status'],'accepted')
            cli('claim','second','--authorization','fixture approval','--reason','synthetic','--seat','b')


class PublicCLITests(unittest.TestCase):
    def run_cli(self,data):
        return subprocess.run([sys.executable,'-B','-m','workflow.scheduler'],input=data,
                              capture_output=True,timeout=10)

    def test_fixture_cli(self):
        fixture=Path(__file__).resolve().parents[1]/'examples/scheduler.json'
        r=self.run_cli(fixture.read_bytes())
        self.assertEqual(r.returncode,0)
        output=json.loads(r.stdout)
        self.assertEqual(output['status'],'PLAN_ONLY')
        self.assertIs(output['dispatch'],False)
        self.assertEqual([a['task'] for a in output['assignments']],['draft-a','notes'])

    def test_duplicate_invalid_and_oversized(self):
        for raw in (b'{"tasks":[],"tasks":[]}',b'['*2000+b']'*2000,b' '*65537):
            r=self.run_cli(raw)
            self.assertEqual(r.returncode,2)
            self.assertIs(json.loads(r.stdout)['dispatch'],False)

    def test_active_seat_cannot_disappear(self):
        t,s,states,l,g=case();states['first']='received';l['screen']='first'
        with self.assertRaisesRegex(ScheduleError,'active_task_lock_snapshot_incomplete'):
            schedule(t,s,states,l,g)


class AdvisorySecurityTests(unittest.TestCase):
    def test_no_public_dispatch_or_ledger_bridge_even_approved(self):
        import importlib.util
        import workflow.scheduler as module
        self.assertFalse(hasattr(module,'dispatch_once'))
        self.assertFalse(hasattr(module,'Admission'))
        self.assertIsNone(importlib.util.find_spec('workflow.ledger_boundary'))
        # An explicitly approved exact route returns only advisory data,
        # never a claim token, start permission, provider invocation or receipt.
        p=schedule(*case())
        self.assertTrue(p.assignments)
        self.assertEqual(set(vars(p.assignments[0])),{'task','seat','adapter','resources'})

    def test_snapshot_cannot_inject_provider_or_fee_or_token(self):
        from workflow.scheduler import fixture_plan
        fixture=Path(__file__).resolve().parents[1]/'examples/scheduler.json'
        for field,value in [('provider_endpoint','https://example.invalid/'),('claim_token','fictional'),('fee_ceiling',0)]:
            data=json.loads(fixture.read_text())
            data['grants'][0][field]=value
            with self.assertRaises(ScheduleError):fixture_plan(data)

    def test_seat_namespace_reserved(self):
        with self.assertRaisesRegex(ScheduleError,'reserved_seat_namespace'):
            Task('x','text',1,('seat:a',))
        with self.assertRaisesRegex(ScheduleError,'reserved_seat_namespace'):
            Seat('x','local',('text',),('seat:a',))

    def test_two_concurrent_claims_one_lock_owner(self):
        from concurrent.futures import ThreadPoolExecutor
        root=os.environ.get('LEDGER_ROOT')
        if not root:self.skipTest('reviewed existing Ledger checkout required')
        with tempfile.TemporaryDirectory() as d:
            db=str(Path(d).resolve()/'ledger.sqlite')
            env=os.environ.copy();env.pop('PYTHONPATH',None);env.pop('PYTHONHOME',None)
            def cli(*a):
                return subprocess.run([sys.executable,'-B','-m','agent_receipt_ledger','--db',db,*a],
                                      cwd=root,env=env,text=True,capture_output=True,timeout=10)
            self.assertEqual(cli('init').returncode,0)
            for key in ('a','b'):
                self.assertEqual(cli('add','--key',key,'--goal','fictional','--source','fixture',
                                     '--acceptance','independent','--resource','shared').returncode,0)
            # Two advisory snapshots intentionally overlap; actual Ledger must
            # serialize conflicting claims. There is no transport invocation.
            def claim(k):
                return cli('claim',k,'--authorization','fixture approval','--reason','synthetic')
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(claim,('a','b')))
            self.assertEqual(sorted(r.returncode for r in results),[0,1])
            self.assertEqual(sorted(json.loads(cli('show',k).stdout)['status'] for k in ('a','b')),
                             ['claimed','queued'])
