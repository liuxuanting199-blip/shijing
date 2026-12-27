"""Run ONLY on isolated mock project. Pause its worker during targeted failure injection."""
from acceptance import *
import subprocess
ed,owner,rev=map(login,('editor','owner','reviewer'))
routes=check(ed.get('routes'))
assert routes['wan']['mock']
compose=['docker','compose','-p','sj-unified-qa','--env-file','.runtime/team.env']
def run(*args,**opts):subprocess.run(compose+list(args),check=True,**opts)
def balance():
    w=check(owner.get('wallet'))
    assert not w['shops'][0]['frozen']
    return next(x['points'] for x in w['allowances'] if x['username']=='editor')
if balance()<20:
    order=post(owner,'orders',dict(pkg='basic'))
    post(login('ops'),'orders/'+order['id'],dict(action='pay',fen=order['fen'],refno=uid()))
    post(owner,'allocate',dict(nonce=uid(),username='editor',delta=40))
for scenario in ['failure','decline']:
    before=balance()
    i=post(ed,'flows',dict(sku='oat',brief='测试退款',music=False,mode='manual',route='wan',consent=True))['id']
    j=wait(ed,i,'review')
    post(ed,'flows/'+i,dict(action='submit',confirmed=True,plan=j['result']['plan'],rev=j['rev']))
    row=wait(rev,i,'pending')
    run('stop','worker')
    try:
        post(rev,'flows/'+i,dict(action='approve',confirmed=True,rev=row['rev'],estimate=routes['wan']['fen']))
        script=f"""
from pipeline import worker as w
from unittest.mock import patch
assert w.env['SJ_CLOUD']=='mock'
r=w.claim('{i}')
assert r and r['stage']=='rendering'
if '{scenario}'=='failure':
    with patch.object(w.providers,'create',side_effect=ValueError('test')):w.execute(r)
else:
    with patch.object(w.providers,'submit',side_effect=w.providers.Declined()):w.execute(r)
"""
        run('exec','-T','engine','python','-',input=script.encode())
        row=check(ed.get('flows/'+i))
        if scenario=='failure':
            assert row['state']=='failed' and balance()==before
        else:
            assert row['provider']=='local' and row['charge']==2 and balance()==before-2
        lines=[x for x in check(owner.get('wallet'))['ledger'] if x['ref']==i]
        assert len(lines)==2 and sum(x['delta'] for x in lines)==-row['charge']
        print('PASS',scenario,[(x['kind'],x['delta']) for x in lines],flush=True)
    finally:run('start','worker')

