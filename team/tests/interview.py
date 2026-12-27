"""Seed a new, local interview workspace through its authenticated product APIs."""
import time
from pathlib import Path
import httpx

root = Path('.runtime/interview')
done = root / 'initialized-v1'
credentials = dict(line.split('=', 1) for line in (root/'first-login.txt').read_text().splitlines())


def login(user):
    client = httpx.Client(base_url='http://127.0.0.1:18480/api/',timeout=60,trust_env=False,
                          headers={'X-Shijing':'studio'})
    session = client.post('login',json=dict(username=user,password=credentials[user])).raise_for_status().json()
    if not session.get('demo') or session['user']['kind']!=user:
        raise RuntimeError('Expected an isolated interview workspace')
    return client


def post(client,path,body,key=None):
    res = client.post(path,json=body,headers={'Idempotency-Key':key} if key else {})
    if res.status_code!=200:
        raise RuntimeError((path,res.status_code,res.text[:160]))
    return res.json() if res.content else None


def get(client,path):
    return client.get(path).raise_for_status().json()


def run():
    if done.exists():
        print('Existing demo workspace, preserving edits')
        return
    owner,editor,reviewer = map(login,('owner','editor','reviewer'))
    routes = get(owner,'routes')
    if not routes.get('auto',{}).get('mock') or any(not v.get('mock') for k,v in routes.items() if k!='local'):
        raise RuntimeError('Expected cloud simulation')
    get(editor,'catalog')
    post(owner,'budget',dict(cap=1500))
    demos=[
        ('早八通勤｜一只托特包装下出门必备', 'recorded', 'ai', 'local'),
        ('材质特写｜从帆布纹理切到焦糖色提手', 'accepted','manual','auto'),
        ('周末出行｜把手账和耳机装进通勤包', 'review','manual','local'),
        ('办公室穿搭｜突出上肩效果，结尾给到正面', 'pending','manual','local'),
        ('通勤收纳｜把零散小物按使用场景展示', 'returned','manual','local'),
        ('深色系列｜曜石黑大号新品预热', 'missing','manual','local'),
    ]
    for ix,(title,goal,mode,route) in enumerate(demos):
        marker=root/f'case-{ix}'
        if marker.exists():
            continue
        req=dict(brief=title,sku='black' if goal=='missing' else 'oat',mode=mode,route=route,
                 music=ix!=1,timing=[3,4,4,4],consent=route!='local')
        flow=post(editor,'flows',req,key=f'interview-v1-task-{ix}')['id']
        path='flows/'+flow
        for _ in range(320):
            j=get(editor,path)
            state=j['state']
            if state=='missing' and goal=='missing':
                break
            if state=='review':
                if goal=='returned' and j['note']:
                    break
                plan=j['result']['plan']
                if ix in (1,2):
                    caps=['通勤里的细节','焦糖色提手','随身物品各就各位','燕麦白帆布'] if ix==1 else ['周末，轻装出门','手边的焦糖色','装下手账和耳机','一只通勤托特包']
                    for shot,caption in zip(plan['shots'],caps):
                        shot['caption']=caption
                post(editor,path,dict(action='submit',rev=j['rev'],confirmed=True,plan=plan))
            elif state=='pending':
                if goal=='pending':
                    break
                if goal=='returned':
                    post(reviewer,path,dict(action='reject',rev=j['rev'],note='第三镜请明确展示耳机和钥匙，避免泛化容量描述。'))
                else:
                    post(reviewer,path,dict(action='approve',rev=j['rev'],confirmed=True,estimate=routes[route]['fen']))
            elif state=='approved' and j['movie']['state']=='ready':
                eid=post(editor,'releases',dict(movie=flow,series='通勤灵感',episode=ix+1))['id']
                def release():
                    return next(x for x in get(owner,'releases') if x['id']==eid)
                sub='releases/'+eid
                if goal!='review' and release()['stage']=='review':
                    post(reviewer,sub,dict(action='accept',rev=release()['rev'],note='已核对实物颜色、手柄细节与分镜时长。'))
                if goal=='recorded':
                    if release()['stage']=='accepted':
                        post(owner,sub,dict(action='register',channel='演示渠道',post='DEMO-POST-01',rev=release()['rev']))
                    if not release()['paid']:
                        post(owner,sub,dict(action='collect',cents=16800,receipt='DEMO-RECEIPT-01',rev=release()['rev']))
                break
            elif state in ('failed','cancelled','missing'):
                raise RuntimeError((title,state,j.get('reason')))
            else:
                time.sleep(1)
        else:
            raise TimeoutError(title)
        marker.write_text(flow)
        print('Prepared',ix+1,goal,flush=True)
    done.write_text('created via authenticated API')
    for client in (owner,editor,reviewer):
        client.post('logout',json={})
        client.close()


if __name__=='__main__':
    run()
