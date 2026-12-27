import time,uuid,httpx
from pathlib import Path
if not Path('.runtime/isolated-qa').exists():raise RuntimeError('仅允许在专用测试副本内运行，请先检查端口和数据库')
creds=dict(x.split('=') for x in Path('.runtime/first-login.txt').read_text().splitlines())
base='http://127.0.0.1:19480/api/'
uid=lambda:uuid.uuid4().hex
def check(r,expect=200):
    assert r.status_code==expect,(r.request.url,r.status_code,r.text[:280])
    if not r.content:return
    return r.json()
def login(name,password=None):
    c=httpx.Client(base_url=base,timeout=125,trust_env=False,headers={'X-Shijing':'studio'})
    check(c.post('login',json=dict(username=name,password=password or creds[name])))
    return c

from concurrent.futures import ThreadPoolExecutor
def post(c,path,b,expect=200,key=None):
    return check(c.post(path,json=b,headers={'Idempotency-Key':key or uid()}),expect)
def wait(c,i,state):
    for _ in range(240):
        row=check(c.get('flows/'+i))
        if row['state']==state and (state!='approved' or row['movie']['state']=='ready'):return row
        assert row['state']!='failed',row['reason']
        time.sleep(1)
    raise TimeoutError(i)
def main():
    check(httpx.get(base+'catalog',trust_env=False),401)
    owner,editor,reviewer,ops=[login(k) for k in ['owner','editor','reviewer','ops']]
    print('online',check(editor.get('health')),flush=True)
    check(ops.get('catalog'),403)
    check(editor.get('members'),403)
    login2='s'+uid()[:10]
    secret=uid()
    post(ops,'shops',dict(name='qa-test',username=login2,password=secret))
    other=login(login2,secret)
    b=dict(username='u'+uid()[:10],kind='editor',password=uid())
    post(owner,'members',b)
    member=login(b['username'],b['password'])
    check(member.get('me'))
    post(owner,'members',dict(username=b['username'],kind='reviewer',enabled=0,rev=1))
    check(member.get('me'),401)
    t=check(editor.get('catalog'))
    assert len(t['media'])>=4
    check(other.get('catalog'))
    p=post(editor,'catalog/products',dict(name='示例商品',brand='Demo',active=True))
    post(reviewer,'catalog/products',p,403)
    post(other,'catalog/products',p,404)
    img=check(editor.post('images',files={'file':('product.jpg',Path('../assets/lookbook.png').read_bytes()+uid().encode())}))['asset']
    check(other.get('images/'+img),404)
    assert editor.get('images/'+img).status_code==200
    print('PASS role, session invalidation, shop boundary, upload, MinIO',flush=True)
    order=post(owner,'orders',dict(pkg='basic'))
    post(owner,'orders/'+order['id'],dict(action='pay'),403)
    payment=dict(action='pay',fen=order['fen'],refno=uid())
    post(ops,'orders/'+order['id'],dict(payment,fen=1),422)
    with ThreadPoolExecutor(6) as pool:list(pool.map(lambda n:post(ops,'orders/'+order['id'],payment),range(6)))
    w=check(owner.get('wallet'))
    assert len([l for l in w['ledger'] if l['ref']==order['id']])==1
    order2=post(owner,'orders',dict(pkg='basic'))
    post(ops,'orders/'+order2['id'],payment,409)
    post(owner,'orders/'+order2['id'],dict(action='cancel'))
    assert check(owner.get('wallet'))['shops'][0]['points']==w['shops'][0]['points']
    print('PASS six concurrent settlements, wrong price, duplicate reference rollback, cancel',flush=True)
    req=dict(sku='oat',brief='清晨通勤，短句',music=True,mode='manual',route='local')
    post(editor,'flows',dict(req,route='auto'),422)
    missing=post(editor,'flows',dict(req,sku='black'))['id']
    m=wait(editor,missing,'missing')
    post(editor,'flows/'+missing,dict(rev=m['rev'],action='cancel'))
    nonce=uid()
    i=post(editor,'flows',req,key=nonce)['id']
    assert post(editor,'flows',req,key=nonce)['id']==i
    path='flows/'+i
    check(other.get(path),404)
    assert check(other.get('catalog/audit/'+i))==[]
    row=wait(editor,i,'review')
    plan=row['result']['plan']
    post(editor,path,dict(action='submit',rev=row['rev'],confirmed=True,plan=plan))
    pending=wait(reviewer,i,'pending')
    post(editor,path,dict(action='approve',rev=pending['rev'],confirmed=True,estimate=0),403)
    post(reviewer,path,dict(action='reject',rev=pending['rev'],note='替换镜头 1 的标题'))
    row=wait(editor,i,'review')
    assert row['note']=='替换镜头 1 的标题'
    plan['shots'][0]['caption']='晨光里的通勤包'
    post(editor,path,dict(action='submit',rev=row['rev'],confirmed=True,plan=plan))
    pending=wait(reviewer,i,'pending')
    approve=dict(action='approve',rev=pending['rev'],confirmed=True,estimate=0)
    post(reviewer,path,dict(approve,plan=plan),422)
    with ThreadPoolExecutor(4) as pool:
        assert sorted(pool.map(lambda _:reviewer.post(path,json=approve).status_code,range(4)))==[200,409,409,409]
    print('PASS submit, separation, return and re-submit, concurrency, rendering',i,flush=True)
    row=wait(reviewer,i,'approved')
    assert row['charge']==2
    check(other.get('video/'+i),404)
    assert editor.get('video/'+i,headers={'Range':'bytes=0-63'}).status_code==206
    assert len(editor.get('video/'+i).content)>1000000
    lines=[x for x in check(owner.get('wallet'))['ledger'] if x['ref']==i]
    assert len(lines)==2 and sum(x['delta'] for x in lines)==-2
    pic=next(m for m in t['media'] if m['asset']=='demo1')
    new=post(editor,'catalog/media',dict(pic,rights='revoked'))
    check(editor.get('video/'+i),409)
    post(editor,'catalog/media',dict(new,rights='ok'))
    print('PASS private MP4, range playback, credit conservation, revocation',flush=True)
if __name__=='__main__':main()
