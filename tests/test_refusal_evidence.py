"""Regression for the pinned ledger's exact CLI claim denial contract."""
import io
from contextlib import redirect_stdout
import json
import os
import subprocess
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
from workflow.__main__ import GateError, demo, main, require_claim_refusal

ROOT=Path(__file__).resolve().parents[1]
FIX=json.loads((ROOT/'examples/demo.json').read_text())
K=FIX['task']['key']; K2=K+'-competitor'
STATE=f"{K!r} is unknown; expected queued"
RESOURCE=f"resource 'fixture-budget-pool' is locked by {K!r}"
def completed(code=1,error=STATE,stdout='',stderr=None):
    return subprocess.CompletedProcess([],code,stdout,stderr if stderr is not None else json.dumps({'error':error}))
class RefusalTests(unittest.TestCase):
    def assert_unproved(self,r,expected=STATE):
        with self.assertRaisesRegex(GateError,'ledger_refusal_unverified'):
            require_claim_refusal(r,expected)
    def test_exact_task_and_resource(self):
        self.assertTrue(require_claim_refusal(completed(),STATE))
        self.assertTrue(require_claim_refusal(completed(error=RESOURCE),RESOURCE))
    def test_accepted_exit_not_refusal(self):
        with self.assertRaisesRegex(GateError,'expected_duplicate_refusal_missing'):
            require_claim_refusal(completed(code=0),STATE)
    def test_sqlite_lock(self):self.assert_unproved(completed(error='database is locked'))
    def test_argparse(self):self.assert_unproved(completed(code=2,stderr='usage: ...'))
    def test_wrong_exit_even_exact_error(self):self.assert_unproved(completed(code=2))
    def test_transport_signal(self):self.assert_unproved(completed(code=-15))
    def test_wrong_state(self):self.assert_unproved(completed(error=f"{K!r} is received; expected queued"))
    def test_wrong_task(self):self.assert_unproved(completed(error=f"{K2!r} is unknown; expected queued"))
    def test_wrong_resource(self):self.assert_unproved(completed(error=f"resource 'fixture-foreground' is locked by {K!r}"),RESOURCE)
    def test_wrong_owner(self):self.assert_unproved(completed(error=f"resource 'fixture-budget-pool' is locked by {K2!r}"),RESOURCE)
    def test_invalid_json(self):self.assert_unproved(completed(stderr='not JSON'))
    def test_duplicate_json_key(self):self.assert_unproved(completed(stderr='{"error":"wrong","error":'+json.dumps(STATE)+'}'))
    def test_extra_field(self):self.assert_unproved(completed(stderr=json.dumps({'error':STATE,'extra':True})))
    def test_extra_document(self):self.assert_unproved(completed(stderr=json.dumps({'error':STATE})+'\n{}'))
    def test_unexpected_stdout(self):self.assert_unproved(completed(stdout='{"ok":true}'))
    def test_all_real_scenarios_exact_expected_denials(self):
        dependency=os.environ.get('LEDGER_ROOT');self.assertTrue(dependency)
        actual=subprocess.run
        for scenario,state in [('unknown','unknown'),('tampered','received'),('success','accepted')]:
            with self.subTest(scenario=scenario):
                seen=[]
                def trace(*a,**kw):
                    r=actual(*a,**kw)
                    if r.returncode!=0:
                        seen.append((r.returncode,r.stdout, json.loads(r.stderr)))
                    return r
                with patch('workflow.__main__.subprocess.run',side_effect=trace):
                    r=demo(FIX,dependency,scenario)
                self.assertEqual(r['actual_provider_calls'],0)
                expected=[(1,'',{'error':f"{K!r} is {state}; expected queued"})]
                if scenario!='success':expected.append((1,'',{'error':RESOURCE}))
                self.assertEqual(seen,expected)
                self.assertTrue(r['same_task_retry_refused'])
                if scenario=='success':self.assertTrue(r['next_competitor_claimed'])
                else:self.assertTrue(r['competing_resource_refused'])
    def test_every_scenario_unrelated_failure_is_indeterminate(self):
        dependency=os.environ.get('LEDGER_ROOT');self.assertTrue(dependency)
        actual=subprocess.run
        for scenario in ('unknown','tampered','success'):
            with self.subTest(scenario=scenario):
                def trace(*a,**kw):
                    r=actual(*a,**kw)
                    if r.returncode!=0:
                        return completed(error='database is locked')
                    return r
                with patch('workflow.__main__.subprocess.run',side_effect=trace):
                    with self.assertRaisesRegex(GateError,'ledger_refusal_unverified'):
                        demo(FIX,dependency,scenario)
    def test_main_reports_indeterminate_without_positive_booleans(self):
        args=['workflow','--fixture',str(ROOT/'examples/demo.json'),'--ledger-root','fixture-ledger','--scenario','unknown']
        out=io.StringIO()
        with patch.object(sys,'argv',args),patch('workflow.__main__.demo',side_effect=GateError('ledger_refusal_unverified')),redirect_stdout(out):
            self.assertEqual(main(),2)
        self.assertEqual(json.loads(out.getvalue()),{'fixture':True,'status':'BLOCKED_OR_INDETERMINATE','reason':'ledger_refusal_unverified','actual_provider_calls':0})
    def test_competitor_unrelated_failure_not_true(self):
        dependency=os.environ.get('LEDGER_ROOT');self.assertTrue(dependency)
        actual=subprocess.run
        def trace(*a,**kw):
            r=actual(*a,**kw)
            if r.returncode!=0 and K2 in a[0]:
                return completed(error='database is locked')
            return r
        with patch('workflow.__main__.subprocess.run',side_effect=trace):
            with self.assertRaisesRegex(GateError,'ledger_refusal_unverified'):
                demo(FIX,dependency,'unknown')
if __name__=='__main__':unittest.main()
