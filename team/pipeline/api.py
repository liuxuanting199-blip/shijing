import asyncio, hmac, io, logging, json
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse,StreamingResponse,PlainTextResponse
from engine import api as core, agent
from engine.movie import Plan, split_demo
from .store import *
from .providers import routes
from .delivery import router as delivery
from .board import router as board
from engine import reference,social
from fastapi.responses import FileResponse
from pathlib import Path

@asynccontextmanager
async def boot(app):
    split_demo()
    for attempt in range(20):
        try:
            if not s3.bucket_exists(bucket):s3.make_bucket(bucket)
            for i in range(1,5):
                asset=f'demo{i}'
                s3.fput_object(bucket,path('',asset),str(STORE/'images'/(asset+'.jpg')),content_type='image/jpeg')
            break
        except Exception:
            if attempt>=19:raise
            await asyncio.sleep(2)
    yield

app=FastAPI(lifespan=boot,docs_url=None,redoc_url=None,openapi_url=None)

app.include_router(delivery)
app.include_router(board)
app.include_router(social.router)
app.include_router(reference.router)

@app.get('/social/files/{key}')
def exported(key:str):
    require(re.fullmatch(r'[0-9a-f]{32}\.(mp4|zip)',key),'文件编号错误',422)
    f=social.render.root()/key
    require(f.is_file(),'文件不存在',404)
    return FileResponse(f)

@app.middleware('http')
async def check(r:Request,next):
    if r.url.path!='/metrics':
        if not hmac.compare_digest(r.headers.get('x-engine-key',''),env['SJ_TOKEN']):
            return JSONResponse({'message':'未授权'},403)
        r.state.shop=r.headers['x-shop']
        r.state.actor=r.headers['x-actor']
        r.state.role=r.headers['x-role']
        if r.url.path.startswith(('/social/','/reference')):
            if r.state.role not in ('editor','owner') or not re.fullmatch('[a-f0-9]{32}',r.state.shop):
                return JSONResponse({'message':'无权创作'},403)
            social.render.workspace.set(STORE/'social'/r.state.shop)
    return await next(r)

@app.exception_handler(HTTPException)
async def error(r,exc):return JSONResponse({'message':exc.detail},exc.status_code)
@app.exception_handler(pymysql.IntegrityError)
async def duplicate(r,exc):return JSONResponse({'message':'记录或凭证已登记，请检查'},409)

@app.get('/metrics')
def metrics():
    with db() as c:
        c.execute("select stage,count(*) as total,sum(charge) as points from jobs group by stage")
        rows=c.fetchall()
        age=one(c,"select min(changed) as t from jobs where stage in ('planning','rendering')")['t']
    lines=['shijing_worker_up '+str(int(bool(queue.exists('sj:alive')))),
           'shijing_oldest_task_seconds '+str((now()-(age or now()))//1000),
           'shijing_jobs_total_count '+str(sum(row['total'] for row in rows))]
    for row in rows:
        lines.append('shijing_jobs{stage="'+row['stage']+'"} '+str(row['total']))
    return PlainTextResponse('\n'.join(lines)+'\n',media_type='text/plain; version=0.0.4')

@app.get('/health')
def health():
    with db() as c:one(c,'select 1')
    return {**core.health(),'ready':bool(queue.exists('sj:alive')) and s3.bucket_exists(bucket)}
@app.get('/routes')
def choices():return routes()

@app.get('/catalog')
def listing(r:Request):
    with db() as c:seed(c,r.state.shop)
    with db() as c:return catalog(c,r.state.shop)

@app.get('/catalog/audit/{target}')
def trail(target:str,r:Request):
    with db() as c:
        c.execute('select actor,action,detail,created as time from activity where shop=%s and subject=%s order by seq desc limit 100',(r.state.shop,target))
        return [dict(x,detail=json.loads(x['detail'])) for x in c.fetchall()]

@app.post('/catalog/{kind}')
def edit(kind:str,b:dict,r:Request):
    require(r.state.role in ['editor','owner'])
    with db() as c:
        lock(c,r.state.shop)
        return save(c,r.state.shop,r.state.actor,kind,b)

@app.post('/images')
async def upload(r:Request):
    require(r.state.role in ['editor','owner'])
    source=(await core.upload(r))['asset']
    shop=r.state.shop
    asset=hashlib.sha256((shop+source).encode()).hexdigest()
    def store():
        s3.fput_object(bucket,path(shop,asset),str(STORE/'images'/(source+'.jpg')),content_type='image/jpeg')
        with db() as c:c.execute('insert ignore into uploads values(%s,%s)',(shop,asset))
    await asyncio.to_thread(store)
    return {'asset':asset}

from . import creative

@app.post('/match')
def match_visual(r:Request,b:dict):
    require(r.state.role in ('editor','owner'))
    return creative.search(r,b)

@app.post('/scene')
async def scene(r:Request,b:dict):
    return await creative.generate(r,b,upload)

@app.post('/still')
def still(r:Request,b:dict):
    import base64
    from engine.movie import frames
    with db() as c:
        row=job(c,r.state.shop,b['id'])
        require(row['stage']=='review' and row['rev']==b['rev'],'请刷新分镜',409)
        current(c,row)
    plan=Plan.model_validate(checked(b['plan'],json.loads(row['result'])))
    i=b['index']
    require(type(i)==int and 0<=i<len(plan.shots),'镜号错误',422)
    fetch(r.state.shop,plan.shots[i].asset)
    slides=[img.resize((270,480)) for img in frames(plan,preview_index=i,animate=True)]
    buf=io.BytesIO()
    slides[0].save(buf,format='WEBP',quality=78,save_all=True,append_images=slides[1:],duration=167,loop=0)
    return {'image':base64.b64encode(buf.getvalue()).decode()}

@app.post('/vision')
def vision(req:agent.VisionRequest,r:Request):
    with db() as c:verify_image(c,r.state.shop,req.asset)
    fetch(r.state.shop,req.asset)
    return agent.inspect(req)

def stream(key,r,media):
    size=s3.stat_object(bucket,key).size
    hdr={'Accept-Ranges':'bytes'}
    start,end,status=0,size-1,200
    if 'range' in r.headers:
        match=re.fullmatch('bytes=([0-9]{1,12})-([0-9]{0,12})',r.headers['range'])
        require(match,'无效分段',416)
        start=int(match[1])
        if match[2]:end=min(end,int(match[2]))
        require(start<=end,'无效分段',416)
        hdr['Content-Range']=f'bytes {start}-{end}/{size}'
        status=206
    hdr['Content-Length']=str(end-start+1)
    def parts():
        obj=s3.get_object(bucket,key,offset=start,length=end-start+1)
        try:yield from obj.stream(131072)
        finally:obj.close();obj.release_conn()
    return StreamingResponse(parts(),media_type=media,headers=hdr,status_code=status)

@app.get('/images/{a}')
def image(a:str,r:Request):
    with db() as c:verify_image(c,r.state.shop,a)
    return stream(path(r.state.shop,a),r,'image/jpeg')

@app.get('/video/{i}')
def movie(i:str,r:Request):
    if i=='demo':return FileResponse('assets/demo.mp4',media_type='video/mp4')
    with db() as c:
        row=job(c,r.state.shop,i)
        require(row['stage']=='ready','成片未就绪',409)
        current(c,row,True)
    return stream(row['shop']+'/videos/'+row['id']+'.mp4',r,'video/mp4')

def wake(i):
    try:queue.lpush('sj:work',i)
    except redis.RedisError:logging.warning('Redis unavailable, SQL recovery pending')

def show(c,row):
    result=json.loads(row['result'])
    data={k:row[k] for k in ('id','sku','rev','changed','author','reviewer','route','charge','provider','reason','reserved','estimate','note')}
    data.update(state=row['stage'],command=json.loads(row['cmd']),result=result)
    if row['stage']=='ready':
        data.update(state='approved',movie={'id':row['id'],'plan':result['plan'],'state':'ready'})
    if row['stage']=='rendering':
        data.update(state='approved',movie={'id':row['id'],'progress':row['progress'],'state':'running'})
    if row['stage']=='planning':data['state']='running'
    try:current(c,row,row['stage'] in ('ready','rendering'))
    except HTTPException as e:data['blocked' if row['stage']=='ready' else 'stale']=e.detail
    return data

@app.get('/flows')
def jobs(r:Request):
    with db() as c:
        c.execute('select id,sku,stage as state,rev,changed,original,author from jobs where shop=%s order by changed desc limit 100',(r.state.shop,))
        return [dict(x,brief=json.loads(x.pop('original'))['brief']) for x in c.fetchall()]

@app.get('/flows/{i}')
def get(i:str,r:Request):
    with db() as c:return show(c,job(c,r.state.shop,i))

@app.post('/flows')
def begin(b:dict,r:Request):
    s=r.state
    require(s.role in ('owner','editor'))
    nonce=r.headers['idempotency-key']
    text=b.get('brief')
    require(isinstance(text,str),'请填写创作要求',422)
    brief=' '.join(text.split())
    require(brief and len(brief)<=200 and brief.isprintable(),'创作要求请填写 1 至 200 字，可换行，请去除不可见控制字符',422)
    b['brief']=brief
    b['productionMode']=env.get('SJ_CLOUD','off')
    with db() as c:
        lock(c,s.shop)
        old=one(c,'select * from jobs where shop=%s and nonce=%s',s.shop,nonce)
        if old:
            require(old['author']==s.actor and json.loads(old['original'])==b,'重复请求的内容不同',409)
            return show(c,old)
        sku=field(b,'sku',32)
        route=b.get('route','local')
        require(route in routes() and b.get('mode') in ('ai','manual') and isinstance(b.get('music'),bool),'生产方式未启用',422)
        require(route=='local' or b.get('consent') is True,'请选择允许发送首图至云端',422)
        snap=snapshot(c,s.shop,sku)
        cmd=dict(action='start',mode=b['mode'],music=b['music'],snapshot=snap,brief=field(b,'brief',200),turn=1)
        if "director" in b:
            require(b["mode"]=="ai" and "timing" not in b and type(b["director"]) is int and b["director"] in (0,3,4,5,6,7),"导演参数错误",422)
            cmd.update(director=b["director"])
        if 'timing' in b:
            timing=b['timing']
            require(isinstance(timing,list) and len(timing)==4 and all(type(t)==int and 2<=t<=9 for t in timing) and sum(timing)==15,'请核对四镜时长',422)
            require(route=='local' or timing[0]<=5,'云端首镜最长 5 秒',422)
            cmd.update(timing=timing)
            if 'preferred' in b:
                refs=b['preferred']
                require(type(refs)==list and len(refs)==4 and all(a is None or any(m['usable'] and m['angle']==angles[i] and m['asset']==a for m in snap['materials']) for i,a in enumerate(refs)),'参考素材已变更，请重新检索',409)
                cmd['preferred']=refs
        i=uid()
        require(one(c,"select count(*) as n from jobs where shop=%s and stage in ('planning','rendering')",s.shop)['n']<10,'店铺任务队列已满',429)
        c.execute("insert into jobs(id,shop,author,sku,nonce,original,cmd,result,stage,changed,created,route) values(%s,%s,%s,%s,%s,%s,%s,'{}','planning',%s,%s,%s)",
                  (i,s.shop,s.actor,sku,nonce,dump(b),dump(cmd),now(),now(),route))
        audit(c,s.shop,s.actor,i,'start',b)
    wake(i)
    return {'id':i}

def quality(plan):
    import re
    shots=plan['shots']
    unique={s['asset'] for s in shots}
    captions={re.sub(r'\W','',s['caption']).casefold() for s in shots}
    require(len(unique)==len(shots),'重复画面，请换图或减少分镜后再提交',422)
    require('' not in captions and len(captions)==len(shots),'字幕重复或无有效文字，请逐镜修改',422)

def checked(plan,res):
    try:p=Plan.model_validate(plan).model_dump()
    except ValueError:raise HTTPException(422,'请检查标题、素材与时长')
    orig=res['plan']
    require(all(p[k]==orig[k] for k in ['brand','name','style']),'商品或模板不匹配',409)
    require(len(p["shots"])==len(orig["shots"]),"镜头数量已变更",409)
    for n,shot in enumerate(p['shots']):
        choice=res['choices'][n]
        require(shot['asset'] in [m['asset'] for m in choice['options']] and shot['detail']==choice['fact']
          and shot['seconds']==orig['shots'][n]['seconds'],'分镜超出候选集或卖点已改变',409)
    return p

@app.post('/flows/{i}')
def action(i:str,b:dict,r:Request):
    s=r.state
    a=field(b,'action',12)
    with db() as c:
        wallet=lock(c,s.shop)
        row=job(c,s.shop,i,True)
        state=row['stage']
        require(row['rev']==b.get('rev'),'任务版本已改变，请刷新',409)
        author=row['author']==s.actor
        cmd=json.loads(row['cmd'])
        result=json.loads(row['result'])
        note=None
        reviewer=None
        changes={}
        if a in ('approve','reject'):
            require(s.role in ('owner','reviewer') and not author,'须由另一位审核员或店主审核')
            require(state=='pending','当前任务没有待审稿',409)
            reviewer=s.actor
            if a=='reject':
                note=field(b,'note',160)
                state='review'
            else:
                require(b.get('confirmed') is True and 'plan' not in b,'仅能批准已提交的版本',422)
                current(c,row)
                require(row['route']=='local' or json.loads(row['original']).get('productionMode')==env.get('SJ_CLOUD','off'),'生产环境已切换，请重新发起任务',409)
                quality(result['plan'])
                quote=routes().get(row['route'])
                if quote and "director" in cmd and row["route"]!="local":
                    units=sum(t["cloud"] for t in result["plan"]["shots"])
                    require(units>0,"尚未选择云端镜头",422)
                    quote=dict(quote,points=quote["points"]*units,fen=quote["fen"]*units)
                require(quote and b.get('estimate')==quote['fen'],'报价已变更，请刷新',409)
                amount=quote['points']
                fen=quote['fen']
                member=one(c,'select * from allowances where shop=%s and username=%s for update',s.shop,row['author'])
                if member:
                    require(member['points']>=amount,'创作者专属积分不足，请联系店主划拨',409)
                    c.execute('update allowances set points=points-%s where shop=%s and username=%s',(amount,s.shop,row['author']))
                    c.execute('insert into member_holds values(%s,%s,%s)',(i,s.shop,row['author']))
                else:require(wallet['points']>=amount,'店铺积分不足，请联系店主',409)
                require(wallet['cap']>=wallet['spent']+wallet['frozen']+fen,'云端预算不足',409)
                c.execute('update shops set points=points-%s,frozen=frozen+%s where id=%s',(0 if member else amount,fen,s.shop))
                ledger(c,row,'hold',-amount,s.actor)
                c.execute("update jobs set reserved=%s,estimate=%s where id=%s",(amount,fen,i))
                if result.get('order'):cmd.update(order=result['order'])
                cmd.update(action='approve' ,turn=cmd['turn']+1,plan=result['plan'],music=result['plan']['music'])
                cmd.pop('locked',None)
                state='rendering'
        else:
            require(author and s.role in ('editor','owner'),'只能操作本人创建的任务')
            require(state in ('missing','review','pending','failed'),'当前状态不能操作',409)
            if a=='cancel':
                state='cancelled'
            elif a=='submit':
                require(state=='review' and b.get('confirmed') is True,'请确认待审稿',409)
                current(c,row)
                result['plan']=checked(b.get('plan'),result)
                if "director" in cmd:
                    require(any(t["cloud"] for t in result["plan"]["shots"])==(row["route"]!="local"),"云端任务请至少选择一镜，本地任务不可选择云端",422)
                quality(result['plan'])
                count=len(result['plan']['shots'])
                order=b.get('order',list(range(count)))
                require(isinstance(order,list) and all(type(i)==int for i in order) and sorted(order)==list(range(count)),'时间轴顺序无效',422)
                prior=result.get('order',list(range(count)))
                result['order']=[prior[i] for i in order]
                result['plan']['shots']=[result['plan']['shots'][i] for i in order]
                result['choices']=[result['choices'][i] for i in order]
                state='pending'  
            elif a=='retry':
                require(state=='failed' and cmd['action']!='approve','请重新发起创作',409)
                state='planning'
            else:
                require(a=='refresh' and state in ('missing','review') or a=='rewrite' and state=='review','操作无效',409)
                for k in ['plan','locked','note','order']:cmd.pop(k,None)
                if a=='refresh':cmd.update(snapshot=snapshot(c,s.shop,row['sku']))
                else:
                    current(c,row)
                    locked=b.get('locked',[])
                    require(isinstance(locked,list) and len(locked)<len(result['plan']['shots']) and all(type(n)==int and 0<=n<len(result['plan']['shots']) for n in locked),'保留镜头无效',422)
                    if result.get('order'):cmd.update(order=result['order'])
                    cmd.update(note=field(b,'note',160),locked=locked,plan=checked(b.get('plan'),result))
                    cmd['music']=cmd['plan']['music']
                require(cmd['turn']<12,'已达修改轮数上限，请另建任务',409)
                cmd.update(action=a,turn=cmd['turn']+1)
                state='planning'
        c.execute("update jobs set stage=%s,cmd=%s,result=%s,note=%s,reviewer=%s,lease=null,until_ms=0,attempts=0,reason=null,changed=%s,rev=rev+1 where shop=%s and id=%s",
                  (state,dump(cmd),dump(result),note,reviewer,now(),s.shop,i))
        audit(c,s.shop,s.actor,i,a,b)
    if state in ('planning','rendering'):wake(i)
    return {'id':i}
