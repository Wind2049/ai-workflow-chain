"""Local synthetic workflow. Existing ledger is the sole lock/receipt writer."""
import argparse
import hashlib
import json
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
import re
import subprocess
import sys
import tempfile

class GateError(ValueError):
    pass

def need(cond, reason):
    if not cond:
        raise GateError(reason)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def when(value):
    try:
        x = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if x.tzinfo is None:
            raise ValueError
        return x
    except (ValueError, TypeError, AttributeError):
        raise GateError('invalid_timestamp') from None

def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()

def plan(f):
    """Pure, fail-closed fixture planning. Fixture evidence is not live authority."""
    need(isinstance(f, dict) and f.get('fixture') is True, 'fixture_only')
    t, s, q, delta = (f.get(k) for k in ('task', 'skill', 'quota', 'shot_delta'))
    need(all(isinstance(x, dict) for x in (t,s,q,delta)), 'missing_contract')
    need(t.get('authorized') is True and q.get('authorized') is True, 'authorization_missing')
    need(t.get('state') == 'queued', 'task_not_queued')
    need(isinstance(t.get('key'), str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', t['key']), 'invalid_task_key')
    need(t.get('kind') in ('image','video') and q.get('capability') == t['kind'], 'capability_mismatch')
    need(q.get('adapter') == 'mock-offline' and q.get('account_pool') == 'fixture-pool', 'unsupported_adapter')
    need(q.get('source') == 'synthetic_fixture' and q.get('fee_ceiling') == 0 and type(q.get('fee_ceiling')) is int and q.get('hard_stop') is True, 'zero_fee_unverified')
    need(q.get('unit') == 'requests' and type(q.get('remaining')) is int and type(t.get('cost_upper')) is int and 0 < t['cost_upper'] <= q['remaining'], 'free_quota_unknown_or_insufficient')
    now, observed, expiry = (when(v) for v in (f.get('now'),q.get('observed_at'),q.get('expires_at')))
    need(timedelta(0) <= now-observed <= timedelta(minutes=15), 'quota_stale')
    need(expiry > now and expiry-now >= timedelta(minutes=5), 'quota_expiring_or_expired')
    need(s.get('approved') is True and s.get('revision') == 'fixture-v1', 'skill_unapproved')
    locked=s.get('locked')
    need(isinstance(locked, dict) and set(locked) == {'aspect_ratio','reference_roles','quality','format'}, 'locked_contract_invalid')
    need(locked.get('aspect_ratio') in ('16:9','9:16') and isinstance(locked.get('reference_roles'),dict) and bool(locked['reference_roles']), 'reference_or_format_invalid')
    need(set(delta)=={'scene','action','camera'} and all(isinstance(v,str) and 0<len(v)<=300 for v in delta.values()), 'shot_delta_invalid')
    need(all(isinstance(x,str) and x for x in (locked.get('quality'),locked.get('format'))), 'locked_quality_invalid')
    need(all(isinstance(k,str) and isinstance(v,str) and k.startswith('synthetic-') and bool(v) for k,v in locked['reference_roles'].items()), 'fixture_reference_only')
    prompt={'contract':locked,'shot_delta':delta,'skill_revision':s['revision'],'kind':t['kind']}
    return {'task_key':t['key'],'candidate':q['adapter'],'resources':['fixture-budget-pool','fixture-foreground'],'dispatch':False,'prompt':prompt,'prompt_sha256':sha(encode(prompt))}

def archive_preflight(artifact, declared, approved):
    """Only immutable in-memory synthetic bytes; no arbitrary path or actual archive."""
    if not isinstance(artifact,bytes) or not artifact or approved is not True or not isinstance(declared,str) or sha(artifact)!=declared:
        raise GateError('archive_unverified')
    return {'artifact_kind':'synthetic_text_not_media','size_bytes':len(artifact),'sha256':declared,'verified_fixture_bytes':True,'actual_media_archived':False}

def require_claim_refusal(result, expected_error):
    """Only the exact pinned Ledger CLI denial proves the expected fixture lock."""
    need(result.returncode != 0, 'expected_duplicate_refusal_missing')
    need(result.returncode == 1 and not result.stdout.strip(), 'ledger_refusal_unverified')
    def unique_object(pairs):
        value = {}
        for key, item in pairs:
            need(key not in value, 'ledger_refusal_unverified')
            value[key] = item
        return value
    try:
        denial = json.loads(result.stderr, object_pairs_hook=unique_object)
    except (ValueError, TypeError):
        raise GateError('ledger_refusal_unverified') from None
    need(isinstance(denial, dict) and set(denial) == {'error'}
         and denial['error'] == expected_error, 'ledger_refusal_unverified')
    return True

def demo(f, ledger_root, scenario='success'):
    """One temporary ledger and one synthetic adapter. Never uses a provider."""
    try:
        p=plan(f)
    except GateError as e:
        return {'fixture':True,'status':'BLOCKED','reason':str(e),'adapter_calls':0,'actual_provider_calls':0}
    if scenario not in ('success','unknown','tampered'):
        raise GateError('unsupported_scenario')
    root=Path(ledger_root).resolve()
    need((root/'agent_receipt_ledger'/'__main__.py').is_file(),'ledger_dependency_missing')
    env=os.environ.copy()
    # Only invoke the explicitly chosen local, audited public dependency.
    # Never allow caller PYTHONPATH or current project code to shadow it.
    env.pop('PYTHONPATH',None)
    env.pop('PYTHONHOME',None)
    calls=0
    with tempfile.TemporaryDirectory(prefix='workflow-fixture-') as td:
        temp=Path(td).resolve()
        def cli(*args, token=None, expected_error=None):
            if token: args+=('--token-stdin',)
            r=subprocess.run([sys.executable,'-B','-m','agent_receipt_ledger','--db',str(temp/'ledger.sqlite'),*args],input=token+'\n' if token else None,check=False,capture_output=True,text=True,cwd=root,env=env,timeout=8)
            if expected_error is not None:
                return require_claim_refusal(r, expected_error)
            need(r.returncode==0,'ledger_rejected_'+args[0])
            try: return json.loads(r.stdout)
            except (ValueError,TypeError): raise GateError('invalid_ledger_receipt') from None
        k=p['task_key']; k2=k+'-competitor'
        cli('init')
        resources=[]
        for item in p['resources']: resources.extend(['--resource',item])
        def add(key):
            cli('add','--key',key,'--goal','synthetic creative brief','--source','fixture-only','--acceptance','fixture byte verification',*resources)
        def claim(key, expected_error=None):
            return cli('claim',key,'--authorization','synthetic approval','--reason','offline demo',expected_error=expected_error)
        def state_denial(state):
            return f"{k!r} is {state}; expected queued"
        # Ledger sorts resources on add and checks them in that order.
        # A denial on a later resource suggests fixture state drift; it is
        # not the expected evidence. This verifies refusal, not every lock.
        resource_denial = f"resource {sorted(p['resources'])[0]!r} is locked by {k!r}"
        add(k);add(k2)
        t=claim(k)['token']
        cli('start',k,'--attempt-id','mock-attempt-1','--provider','mock-offline','--payload-sha256',p['prompt_sha256'],token=t)
        calls+=1
        result={'fixture':True,'task_key':k,'adapter':'mock-offline','adapter_calls':calls,'actual_provider_calls':0,'prompt_sha256':p['prompt_sha256']}
        if scenario=='unknown':
            cli('unknown',k,token=t)
            result.update(status='UNKNOWN',same_task_retry_refused=claim(k,state_denial('unknown')),competing_resource_refused=claim(k2,resource_denial),actual_media_archived=False)
            return result
        cli('receipt',k,'--ref','mock-run-1',token=t)
        b=encode({'synthetic_output':True,'prompt_sha256':p['prompt_sha256']})
        h=sha(b)
        try:
            pre=archive_preflight(b if scenario=='success' else b+b'changed',h,True)
        except GateError:
            result.update(status='RECEIVED_UNVERIFIED',reason='archive_unverified',same_task_retry_refused=claim(k,state_denial('received')),competing_resource_refused=claim(k2,resource_denial),actual_media_archived=False)
            return result
        (temp/'output.txt').write_bytes(b)
        intent={'task_id':k,'attempt_id':'mock-attempt-1','provider':'mock-offline','payload_sha256':p['prompt_sha256'],'provider_run_id':'mock-run-1'}
        def event(n,kind,**kw):
            return {**intent,'event_id':str(n),'kind':kind,'verified':True,**kw}
        events=[event(1,'terminal',terminal_reason='completed'),event(2,'artifact',artifact_sha256=h,artifact_complete=True),event(3,'budget',zero_extra_cost=True),event(4,'quality',artifact_sha256=h,independent_quality_pass=True)]
        proof=encode({'intent':intent,'events':events,'artifact_path':'output.txt','resource_locks':p['resources'],'seat':'coordinator'})
        (temp/'review.json').write_bytes(proof)
        cli('accept',k,'--proof-root',str(temp),'--proof-file','review.json','--proof-sha256',sha(proof),'--review-ref','synthetic review only',token=t)
        result.update(status='ACCEPTED_FIXTURE',archive_preflight=pre,same_task_retry_refused=claim(k,state_denial('accepted')),next_competitor_claimed=bool(claim(k2)),synthetic_run_id='mock-run-1')
        return result

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--fixture', required=True, type=Path,help='local synthetic JSON fixture')
    ap.add_argument('--ledger-root',required=True,type=Path,help='reviewed public Agent Receipt Ledger checkout')
    ap.add_argument('--scenario',choices=('success','unknown','tampered'),default='success')
    x=ap.parse_args()
    try:
        need(x.fixture.is_file() and x.fixture.stat().st_size<=65536,'invalid_fixture')
        data=json.loads(x.fixture.read_text())
        result=demo(data,x.ledger_root,x.scenario)
    except (GateError,ValueError,OSError,subprocess.TimeoutExpired) as e:
        reason=str(e) if isinstance(e,GateError) else 'fixture_or_ledger_error'
        result={'fixture':True,'status':'BLOCKED_OR_INDETERMINATE','reason':reason,'actual_provider_calls':0}
    print(json.dumps(result,ensure_ascii=False,sort_keys=True))
    return 0 if result['status']=='ACCEPTED_FIXTURE' else 2

if __name__=='__main__':
    raise SystemExit(main())
