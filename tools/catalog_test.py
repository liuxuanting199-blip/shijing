"""Destructive to its own fixtures only. Run against isolated 19280 integration database."""
import httpx, time, json, uuid, io
from pathlib import Path
from PIL import Image
from concurrent.futures import ThreadPoolExecutor

c=httpx.Client(base_url='http://127.0.0.1:19280/api/',trust_env=False,timeout=124,headers={'X-Shijing':'studio'})
key=lambda:uuid.uuid4().hex

def post(path,body,expected=200,nonce=None):
    r=c.post(path,json=body,headers={'Idempotency-Key':nonce or key()})
    assert r.status_code==expected,(path,r.status_code,r.text[:500])
    return r.json()

def poll(id,phase):
    for _ in range(215):
        r=c.get('flows/'+id).raise_for_status().json()
        if r['state']!='running':
            assert r['state']==phase,(r['state'],r['result'])
            return r
        time.sleep(1)
    raise TimeoutError(id)

def save(kind,item,**changes):
    item.update(changes)
    item.update(post('catalog/'+kind,item))
    return item

def action(row,name,expect,**kwargs):
    post('flows/'+row['id'],dict(action=name,rev=row['rev'],**kwargs),202)
    return poll(row['id'],expect)

def upload(i):
    b=io.BytesIO()
    with Image.open('trial/images/demo'+str(i)+'.jpg') as im:im.save(b,format='JPEG',quality=94,comment=key().encode())
    return c.post('images',files={'file':('sample.jpg',b.getvalue())}).raise_for_status().json()['asset']

def test():
    p=save('products',dict(name='测试通勤包',brand='STUDIO',active=True))
    s=save('skus',dict(product=p['id'],code=key()[:10],color='白',spec='小',facts='白色帆布｜可放手账｜焦糖色提手',active=True))
    b=save('skus',dict(product=p['id'],code=key()[:10],color='黑',spec='大',facts='黑色帆布',active=True))
    post('catalog/skus',dict(b,id=None,code=s['code'],spec='中'),409)
    old=s.copy()
    save('skus',s,spec='S')
    post('catalog/skus',old,409)
    print('1 product creation, variants, duplicate and stale update OK',flush=True)
    def media(i,sku,angle,**extra):
        m=dict(sku=sku['id'],angle=angle,tags='自有图片',asset=upload(i),rights='ok',source='local test')
        return save('media',m,**extra)
    a=media(1,s,'场景',tags='街拍 通勤')
    other=media(1,s,'场景',tags='室内')
    d=media(2,s,'细节',rights='pending')
    u=media(3,s,'功能',expires='2020-02-02')
    black=media(4,b,'主图')
    post('catalog/media',dict(a,id=None,sku=b['id']),409)
    req=dict(sku=s['id'],brief='上班 街拍',mode='manual',music=False)
    nonce=key()
    first=post('flows',req,202,nonce)
    assert post('flows',req,202,nonce)['id']==first['id']
    post('flows',dict(req,sku=b['id']),409,nonce)
    row=poll(first['id'],'missing')
    assert row['result']['missing']==['细节','功能','主图']
    post('flows/'+row['id'],dict(rev=row['rev'],action='approve'),409)
    print('2 cross-SKU, pending, expired, missing and request idempotence OK',flush=True)
    save('media',d,rights='ok')
    save('media',u,expires='2099-02-02')
    hero=media(4,s,'主图')
    row=action(row,'refresh','review')
    plan=row['result']['plan']
    assert plan['shots'][0]['asset']==a['asset'] and plan['shots'][3]['asset']==hero['asset']
    assert row['result']['choices'][0]['options'][0]['score']>0
    print('3 after supplement, keyword ranking OK',flush=True)
    post('movies',plan,409)
    req2=dict(rev=row['rev'],action='approve',plan=plan,confirmed=True)
    post('flows/'+row['id'],dict(req2,confirmed=False),422)
    plan['shots'][3]['asset']=black['asset']
    post('flows/'+row['id'],req2,409)
    plan['shots'][3]['asset']=hero['asset']
    before=plan['shots'][3]['detail']
    plan['shots'][3]['detail']='超大容量'
    post('flows/'+row['id'],req2,409)
    plan['shots'][3]['detail']=before
    save('media',d,rights='revoked')
    post('flows/'+row['id'],req2,409)
    assert c.get('flows/'+row['id']).json()['stale']
    row=action(row,'refresh','missing')
    save('media',d,rights='ok')
    row=action(row,'refresh','review')
    print('4 rejected bypass, wrong SKU, mutated evidence, revoked rights OK',flush=True)
    plan=row['result']['plan']
    plan['shots'][0].update(caption='保留这个镜头',asset=other['asset'])
    post('flows/'+row['id'],dict(action='rewrite',rev=row['rev'],note='test',locked=[0,1,2,3],plan=plan),422)
    row=action(row,'rewrite','review',note='更有通勤感',locked=[0],plan=plan)
    assert row['result']['plan']['shots'][0]==plan['shots'][0]
    plan=row['result']['plan']
    plan['shots'][0]['caption']='新的一天'
    req3=dict(rev=row['rev'],action='approve',plan=plan,confirmed=True)
    def approve(_):return c.post('flows/'+row['id'],json=req3).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(approve,[1,2]))==[202,409]
    row=poll(row['id'],'approved')
    for _ in range(120):
        row=c.get('flows/'+row['id']).json()
        if row.get('movie',{}).get('state')=='ready':break
        time.sleep(1)
    assert row['movie']['state']=='ready',row
    url='video/'+row['movie']['id']
    assert c.get(url,headers={'Range':'bytes=0-47'}).status_code==206
    save('media',hero,rights='revoked')
    assert c.get(url).status_code==409
    assert c.get('flows/'+row['id']).json()['blocked']
    save('products',p,active=False)
    post('flows',req,409)
    save('products',p,active=True)
    save('skus',s,active=False)
    post('flows',req,409)
    save('skus',s,active=True)
    events=c.get('catalog/audit/'+row['id']).json()
    assert any(e['action']=='rewrite' for e in events)
    row=poll(post('flows',req,202)['id'],'missing')
    action(row,'cancel','cancelled')
    print('5 concurrency, render, previous link blocked, archive, audit, cancel OK',flush=True)
    print('INTEGRATION PASS',flush=True)
if __name__=='__main__':test()
