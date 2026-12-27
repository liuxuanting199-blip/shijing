from acceptance import *
import json, zipfile, io
from pathlib import Path

owner,ed,rev,ops=map(login,['owner','editor','reviewer','ops'])
routes=check(ed.get('routes'))
assert all(v.get('mock') for k,v in routes.items() if k!='local') and len(routes)==7,routes
def wallet():return check(owner.get('wallet'))
def personal():return next((a['points'] for a in wallet()['allowances'] if a['username']=='editor'),0)
def common():return wallet()['shops'][0]['points']
def cash():return check(owner.get('cash'))
def transfer(n):
    b=dict(delta=n,nonce=uid(),username='editor')
    post(owner,'allocate',b)
    post(owner,'allocate',b)
def release(i):
    return next(v for v in check(owner.get('releases')) if v['id']==i)

login2='t'+uid()[:10]
secret=uid()
post(ops,'shops',dict(name='qa-unified',username=login2,password=secret))
other=login(login2,secret)
check(other.get('catalog'))
check(ed.get('catalog'))
check(ed.get('cash'),403)
check(rev.get('cash'),403)
post(rev,'social/list',{},403)
assert len(post(ed,'social/recipes',{})['items'])==199
asset=check(ed.post('social/media',files=dict(file=('a.jpg',ed.get('images/demo1').content))))['asset']
p=dict(name='隔离测试',kind='post',ratio='3:4',pages=[dict(title='通勤包',asset=asset)])
pr=post(ed,'social/save',dict(project=p))
post(other,'social/read',pr,404)
post(other,'social/save',dict(project=p),422)
assert post(owner,'social/read',pr)['project']['name']==p['name']
x=post(ed,'social/export',dict(project=p))
for n in range(45):
    if post(ed,'social/status',x)['progress']==100:break
    time.sleep(1)
path='social/files/'+x['file']
check(other.get(path),404)
assert '01.png' in zipfile.ZipFile(io.BytesIO(ed.get(path).content)).namelist()
report=check(ed.post('reference?vision=false',files=dict(file=('r.mp4',ed.get('video/demo').content))))
assert sum(report['seconds'])==15 and len(report['groups'])==4
print('PASS social isolated / reference / ZIP / 199 recipes',flush=True)
if common()<170:
    order=post(owner,'orders',dict(pkg='growth'))
    post(ops,'orders/'+order['id'],dict(action='pay',fen=order['fen'],refno=uid()))
before=common()+personal()
transfer(165)
transfer(-5)
assert common()+personal()==before
post(ed,'allocate',dict(nonce=uid(),username='editor',delta=1),403)
post(owner,'allocate',dict(nonce=uid(),username='editor',delta=-999999),409)
post(owner,'budget',dict(cap=0))
req=dict(sku='oat',brief='展示通勤包',music=False,mode='manual',consent=True,timing=[3,4,4,4])
post(ed,'flows',dict(req,route='wan',timing=[6,3,3,3]),422)
post(ed,'flows',dict(req,route='wan',consent=False),422)
runs=[]
for route in ('auto','wan','hailuo','seedance','kling','vidu'):
    i=post(ed,'flows',dict(req,route=route))['id']
    j=wait(ed,i,'review')
    post(ed,'flows/'+i,dict(action='submit',rev=j['rev'],confirmed=True,plan=j['result']['plan']))
    pending=wait(rev,i,'pending')
    approve=dict(action='approve',rev=pending['rev'],confirmed=True,estimate=routes[route]['fen'])
    if route=='auto':
        a=personal()
        post(rev,'flows/'+i,approve,409)
        assert personal()==a
        post(owner,'budget',dict(cap=5000))
    post(rev,'flows/'+i,approve)
    j=wait(ed,i,'approved')
    assert j['provider']==('hailuo' if route=='auto' else route) and j['charge']==20,j
    assert '离线模拟' in j['reason']
    assert len(ed.get('video/'+i).content)>200000
    assert wallet()['shops'][0]['frozen']==0
    print('PASS',route,j['provider'],j['reason'],flush=True)
    runs.append(i)
    if route=='auto':
        Path('.runtime/unified.mp4').write_bytes(ed.get('video/'+i).content)
        post(rev,'releases',{'movie':i},403)
        key=post(ed,'releases',{'movie':i})['id']
        assert key==post(ed,'releases',{'movie':i})['id']
        assert not check(other.get('releases'))
        def change(user,act,code=200,**kw):
            return post(user,'releases/'+key,dict(action=act,rev=release(key)['rev'],**kw),code)
        change(ed,'accept',403,note='自审')
        change(rev,'reject',note='重审')
        change(ed,'resubmit',note='已确认')
        change(rev,'accept',note='通过')
        change(ed,'register',channel='内测',post=uid())
        ref=uid()
        change(ed,'collect',403,receipt=ref,cents=600)
        change(owner,'collect',receipt=ref,cents=600)
        change(owner,'collect',409,receipt=ref,cents=601)
        assert release(key)['paid']==600 and 'paid' not in next(t for t in check(ed.get('releases')) if t['id']==key)
        assert len(check(rev.get('catalog/audit/'+key)))==6
        avail=cash()['available']
        def draw(cents):return post(owner,'cash',dict(cents=cents,nonce=uid()))['id']
        w=draw(100)
        post(owner,'cash/'+w,dict(action='cancel'))
        assert cash()['available']==avail
        w=draw(100)
        post(ops,'cash/'+w,dict(action='reject',note='资料补全'))
        assert cash()['available']==avail
        with ThreadPoolExecutor(4) as pool:
            replies=list(pool.map(lambda _:owner.post('cash',json=dict(nonce=uid(),cents=avail)),range(4)))
        assert sorted(v.status_code for v in replies)==[200,409,409,409]
        w=next(v.json()['id'] for v in replies if v.status_code==200)
        assert cash()['frozen']==avail
        post(owner,'cash/'+w,dict(action='approve',note='no'),403)
        post(ops,'cash/'+w,dict(action='approve',note='核对通过'))
        post(ops,'cash/'+w,dict(action='pay',refno=uid(),cents=avail+1),422)
        post(ops,'cash/'+w,dict(action='pay',refno=uid(),cents=avail))
        assert cash()['available']==cash()['frozen']==0 and cash()['paid']==cash()['earned']
        print('PASS edition, 6 audits, receipts, concurrent cash freeze, cancel/reject/pay',flush=True)
assert common()+personal()==before-120
print('PASS member settlement conservation, no cloud payment',flush=True)

