from acceptance import *
from pathlib import Path
owner,editor,reviewer,ops=map(login,['owner','editor','reviewer','ops'])
def wallet(who):
    return check(who.get('wallet'))
w=wallet(editor)
print('Usage:',w['usage'],flush=True)
assert w['usage']['tokensIn']>0 and w['usage']['tokensOut']>0
assert wallet(owner)['usage']['tokensIn']>=w['usage']['tokensIn']
assert wallet(reviewer)['usage']['calls']==0
assert not wallet(reviewer)['memberEvents']
b=dict(nonce=uid(),username='editor',delta=-1)
post(owner,'allocate',b)
post(owner,'allocate',b)
post(owner,'allocate',dict(b,delta=1),409)
post(owner,'allocate',dict(b,nonce=uid(),delta=1))
after=wallet(editor)
assert w['allowances']==after['allowances']
assert [v['delta'] for v in after['memberEvents'][:2]]==[1,-1]
assert all(v['username']=='editor' for v in after['memberEvents'])
print('PASS allowance ledger, idempotent transfer and per-user token totals')
items=check(editor.get('releases'))
episode=next(r for r in items if r['series']=='早晨通勤')
assert episode['episode']==1 and episode['stage']=='recorded'
j=check(editor.get('flows/'+episode['flow']))
assert j['result']['usage'] and j['provider']=='local'
video=editor.get('video/'+episode['flow'])
assert video.status_code==200 and len(video.content)>1000000
Path('.runtime/team-local.mp4').write_bytes(video.content)
print('PASS episode release and H.264 artifact',len(video.content))

