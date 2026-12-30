import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from workflow.__main__ import GateError, archive_preflight, plan, sha

ROOT=Path(__file__).resolve().parents[1]
FIX=json.loads((ROOT/'examples/demo.json').read_text())

class GateTests(unittest.TestCase):
    def f(self): return copy.deepcopy(FIX)
    def rejects(self, section, key, value, reason):
        f=self.f();f[section][key]=value
        with self.assertRaisesRegex(GateError,reason): plan(f)
    def test_valid(self):
        c=plan(self.f());self.assertFalse(c['dispatch']);self.assertEqual(c['candidate'],'mock-offline')
    def test_authorization(self): self.rejects('task','authorized',False,'authorization_missing')
    def test_provider_authorization(self): self.rejects('quota','authorized',False,'authorization_missing')
    def test_unknown_quota(self): self.rejects('quota','remaining',None,'free_quota_unknown_or_insufficient')
    def test_exhausted(self): self.rejects('quota','remaining',0,'free_quota_unknown_or_insufficient')
    def test_unknown_fee(self): self.rejects('quota','fee_ceiling',None,'zero_fee_unverified')
    def test_paid(self): self.rejects('quota','fee_ceiling',1,'zero_fee_unverified')
    def test_hardstop(self): self.rejects('quota','hard_stop',False,'zero_fee_unverified')
    def test_incompatible_unit(self): self.rejects('quota','unit','tokens','free_quota_unknown_or_insufficient')
    def test_expired(self): self.rejects('quota','expires_at','2026-01-01T00:09:00Z','quota_expiring_or_expired')
    def test_nearly_expired(self): self.rejects('quota','expires_at','2026-01-01T00:14:59Z','quota_expiring_or_expired')
    def test_stale(self): self.rejects('quota','observed_at','2025-12-31T23:50:00Z','quota_stale')
    def test_future_observation(self): self.rejects('quota','observed_at','2026-01-01T00:11:00Z','quota_stale')
    def test_capability(self): self.rejects('quota','capability','image','capability_mismatch')
    def test_unknown_state(self): self.rejects('task','state','unknown','task_not_queued')
    def test_skill_revision(self): self.rejects('skill','revision','fuzzy','skill_unapproved')
    def test_no_skill_approval(self): self.rejects('skill','approved',False,'skill_unapproved')
    def test_locked_override(self):
        f=self.f();f['shot_delta']['aspect_ratio']='1:1'
        with self.assertRaisesRegex(GateError,'shot_delta_invalid'): plan(f)
    def test_contract_stable(self):
        f=self.f();before=plan(f);f['shot_delta']['action']='new action';after=plan(f)
        self.assertEqual(before['prompt']['contract'],after['prompt']['contract']);self.assertNotEqual(before['prompt_sha256'],after['prompt_sha256'])
    def test_unknown_live_fixture_rejected(self):
        f=self.f();f['fixture']=False
        with self.assertRaisesRegex(GateError,'fixture_only'): plan(f)
    def test_bad_reference(self):
        f=self.f();f['skill']['locked']['reference_roles']['real-account()=' ]='identity'
        with self.assertRaisesRegex(GateError,'fixture_reference_only'): plan(f)
    def test_archive(self): self.assertTrue(archive_preflight(b'fixture',sha(b'fixture'),True)['verified_fixture_bytes'])
    def test_archive_mismatch(self):
        with self.assertRaisesRegex(GateError,'archive_unverified'): archive_preflight(b'changed',sha(b'fixture'),True)
    def test_archive_permission(self):
        with self.assertRaisesRegex(GateError,'archive_unverified'): archive_preflight(b'fixture',sha(b'fixture'),False)

class IntegrationTests(unittest.TestCase):
    def run_cli(self,scenario):
        path=os.environ.get('LEDGER_ROOT')
        self.assertTrue(path,'LEDGER_ROOT must point to reviewed public checkout for integration tests')
        r=subprocess.run([sys.executable,'-B','-m','workflow','--fixture','examples/demo.json','--ledger-root',path,'--scenario',scenario],cwd=ROOT,text=True,capture_output=True,check=False)
        a=json.loads(r.stdout);self.assertEqual(a['actual_provider_calls'],0)
        return r.returncode,a
    def test_success(self):
        rc,a=self.run_cli('success');self.assertEqual(rc,0);self.assertEqual(a['status'],'ACCEPTED_FIXTURE');self.assertTrue(a['same_task_retry_refused']);self.assertTrue(a['next_competitor_claimed']);self.assertEqual(a['adapter_calls'],1);self.assertFalse(a['archive_preflight']['actual_media_archived'])
    def test_unknown(self):
        rc,a=self.run_cli('unknown');self.assertEqual(rc,2);self.assertEqual(a['status'],'UNKNOWN');self.assertTrue(a['same_task_retry_refused']);self.assertTrue(a['competing_resource_refused']);self.assertEqual(a['adapter_calls'],1)
    def test_blocked_cli(self):
        fixture=copy.deepcopy(FIX);fixture['quota']['remaining']=None
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/'blocked.json';f.write_text(json.dumps(fixture))
            r=subprocess.run([sys.executable,'-B','-m','workflow','--fixture',str(f),'--ledger-root',str(Path(td)/'nonexistent-ledger')],cwd=ROOT,text=True,capture_output=True)
            a=json.loads(r.stdout)
            self.assertEqual(r.returncode,2);self.assertEqual(a['status'],'BLOCKED')
            self.assertEqual(a['reason'],'free_quota_unknown_or_insufficient');self.assertEqual(a['adapter_calls'],0)
    def test_fee_ceiling_json_type_recovery(self):
        fixture = copy.deepcopy(FIX)
        path = os.environ.get('LEDGER_ROOT')
        self.assertTrue(path)
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / 'fee.json'
            def run(value):
                fixture['quota']['fee_ceiling'] = value
                f.write_text(json.dumps(fixture))
                r = subprocess.run([sys.executable, '-B', '-m', 'workflow',
                                    '--fixture', str(f), '--ledger-root', path],
                                   cwd=ROOT, text=True, capture_output=True, check=False)
                self.assertEqual(r.stderr, '')
                return r.returncode, json.loads(r.stdout)
            for value in ('0', False, 0.0):
                with self.subTest(value=value):
                    rc, a = run(value)
                    self.assertEqual((rc, a['status'], a['reason'], a['adapter_calls'],
                                      a['actual_provider_calls']),
                                     (2, 'BLOCKED', 'zero_fee_unverified', 0, 0))
            rc, a = run(0)
            self.assertEqual((rc, a['status'], a['adapter_calls'], a['actual_provider_calls']),
                             (0, 'ACCEPTED_FIXTURE', 1, 0))
            self.assertEqual(fixture, FIX)
            self.assertFalse(a['archive_preflight']['actual_media_archived'])

    def test_tampered(self):
        rc,a=self.run_cli('tampered');self.assertEqual(rc,2);self.assertEqual(a['status'],'RECEIVED_UNVERIFIED');self.assertTrue(a['competing_resource_refused']);self.assertTrue(a['same_task_retry_refused']);self.assertFalse(a['actual_media_archived'])
if __name__=='__main__':unittest.main()
