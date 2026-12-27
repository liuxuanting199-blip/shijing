from acceptance import login,post,wait,check
o=login('owner')
r=login('reviewer')
from acceptance import uid
assert check(o.get('routes'))['wan']['mock']
order=post(o,'orders',dict(pkg='basic'))
post(login('ops'),'orders/'+order['id'],dict(action='pay',fen=order['fen'],refno=uid()))
post(o,'budget',dict(cap=5000))
i=post(o,'flows',dict(sku='oat',brief='温暖通勤，六个镜头，先看包内细节，再走上街头',mode='ai',music=True,route='wan',consent=True,director=6))['id']
path='flows/'+i
a=wait(o,i,'review')
p=a['result']['plan']
print(i,a['result']['usage'],a['result']['warnings'],len(p['shots']),flush=True)
assert len(p['shots'])==4 and len({x['asset'] for x in p['shots']})==4
assert a['result']['campaign']['script'] and a['result']['warnings']
import copy
bad=copy.deepcopy(p)
bad['shots'][1]['caption']=bad['shots'][0]['caption']
bad['shots'][0]['cloud']=True
post(o,path,dict(action='submit',rev=a['rev'],confirmed=True,plan=bad),422)
post(o,path,dict(action='rewrite',rev=a['rev'],note='第三镜慢慢拉远',locked=[0,1,3],plan=p))
b=wait(o,i,'review')
v=b['result']['plan']
assert all(v['shots'][j]==p['shots'][j] for j in [0,1,3])
for j in [1,3]:v['shots'][j]['cloud']=True
post(o,path,dict(action='submit',rev=b['rev'],confirmed=True,plan=v))
a=wait(r,i,'pending')
for fee in [100,200]:post(r,path,dict(action='approve',rev=a['rev'],confirmed=True,estimate=fee),409 if fee==100 else 200)
z=wait(o,i,'approved')
print(z['charge'],z['reason'])
assert z['charge']==40 and len(o.get('video/'+i).content)>10000

