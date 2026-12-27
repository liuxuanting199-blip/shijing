import logging, threading, tempfile, traceback
from pathlib import Path
from engine import api, agent
from engine.movie import encode, Plan
from .store import *
from . import providers

logging.basicConfig(level=logging.INFO)
logging.getLogger('httpx').setLevel(logging.WARNING)
def pulse():
    while True:
        try:queue.set('sj:alive','1',ex=40)
        except Exception:logging.warning('Heartbeat delayed')
        time.sleep(10)

def claim(i):
    with db() as c:
        sql="select * from jobs where stage in ('planning','rendering') and (until_ms is null or until_ms<%s)"
        row=one(c,sql+(' and id=%s' if i else '')+' order by changed limit 1 for update skip locked',*([now(),i] if i else [now()]))
        if not row:return
        row['lease']=uid()
        c.execute('update jobs set lease=%s,until_ms=%s,attempts=attempts+1 where id=%s',(row['lease'],now()+120000,row['id']))
        return row

def touch(row,sql,*args):
    with db() as c:
        n=c.execute('update jobs set '+sql+',until_ms=%s where id=%s and lease=%s',(*args,now()+120000,row['id'],row['lease']))
        if n!=1 and not one(c,'select id from jobs where id=%s and lease=%s',row['id'],row['lease']):
            raise RuntimeError('lease lost')

def maintain(row,stop):
    while not stop.wait(25):
        try:touch(row,'progress=progress')
        except Exception:logging.warning('lease renewal interrupted')

def settle(row,stage,res,provider=None,cost=0,reason=None):
    with db() as c:
        lock(c,row['shop'])
        live=job(c,row['shop'],row['id'],True)
        if row['lease']!=live['lease']:return
        if stage=='ready':
            try:current(c,live,True)
            except HTTPException:
                stage,reason='failed','资料已变更，停止交付并退回积分'
        charge=0
        if live['reserved']:
            charge=(2 if provider=='local' else live['reserved']) if stage=='ready' else 0
            delta=live['reserved']-charge
            member=one(c,'select * from member_holds where job_id=%s',live['id'])
            if member:
                c.execute('update allowances set points=points+%s where shop=%s and username=%s',(delta,live['shop'],member['username']))
            c.execute('update shops set points=points+%s,frozen=frozen-%s,spent=spent+%s where id=%s',
                      (0 if member else delta,live['estimate'],cost,live['shop']))
            ledger(c,live,'refund' if not charge else 'settle',delta,'worker')
        c.execute("""update jobs set result=%s,stage=%s,lease=null,until_ms=null,charge=%s,
                     provider=%s,reason=%s,rev=rev+1,changed=%s,progress=%s where id=%s""",
                  (dump(res),stage,charge,provider,reason,now(),100 if stage=='ready' else 0,row['id']))
        audit(c,row['shop'],'worker',row['id'],stage,{'provider':provider,'charge':charge,'costFen':cost,'reason':reason,
                'plan':res.get('plan'),'usage':res.get('usage',[])})

def validated_frames(path,image,shot):
    from PIL import Image,ImageOps,ImageStat,ImageChops
    with Image.open(image) as src:
        ref=ImageOps.fit(src.convert("RGB"),(90,160)).resize((6,10))
    stream=providers.opening(path,shot.seconds)
    try:
        for n,frame in enumerate(stream):
            if n%30==0:
                diff=ImageChops.difference(ref,frame.resize(ref.size))
                if sum(ImageStat.Stat(diff).mean)/3>90:
                    raise ValueError("visual drift")
            yield frame
    finally:stream.close()

def execute(row):
    i=row['id']
    result=json.loads(row['result'])
    rendering=row['stage']=='rendering'
    stop=threading.Event()
    threading.Thread(target=maintain,args=(row,stop),daemon=True).start()
    try:
        if row['attempts']>=3:raise RuntimeError('retry limit')
        cmd=json.loads(row['cmd'])
        if rendering:
            with db() as c:current(c,row,True)
        result=agent.execute(i,agent.Request(**cmd),STORE)
        if not rendering:
            if result['phase'] not in ('review','missing'):raise ValueError()
            settle(row,result['phase'],result)
            return
        if result['phase']!='approved' or result['plan']!=cmd['plan']:raise ValueError('plan mismatch')
        plan=Plan.model_validate(result['plan'])
        images=[fetch(row['shop'],s.asset) for s in plan.shots]
        def record(name,ident):
            with db() as c:current(c,row,True)
            touch(row,'provider=%s,remote_id=%s',name,ident)
            row['provider']=name
            with db() as c:audit(c,row['shop'],'worker',i,'provider',{'provider':name,'task':ident})
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'out.mp4'
            clip=Path(temp)/'opening.mp4'
            if row['route']!='local' and json.loads(row['original']).get('productionMode')!=env.get('SJ_CLOUD','off'):
                raise ValueError('mode changed')
            multi="director" in cmd and row["route"]!="local"
            streams={}
            if multi:
                if row.get("provider"):raise ValueError("interrupted cloud job")
                selected=[i for i,t in enumerate(plan.shots) if t.cloud]
                cost=0
                notes=[]
                for index in selected:
                    shot=plan.shots[index]
                    part=Path(temp)/f"{index}.mp4"
                    single=plan.model_copy(update={"shots":[shot]})
                    request=dict(row,provider=None,estimate=row["estimate"]//len(selected))
                    name,fee,msg=providers.create(request,single,images[index],part,record)
                    if name=="local":raise ValueError("shot unavailable")
                    cost+=fee
                    notes.append(f"第{index+1}镜 {name}")
                    streams[index]=validated_frames(part,images[index],shot)
                note="、".join(notes)+" · 已抽检色彩与构图，请人工核对商品细节"
                if env.get("SJ_CLOUD")=="mock":note="离线模拟 · "+note
            else:
                name,cost,note=providers.create(row,plan,images[0],clip,record)
            def progress(v):
                if v%10==0:touch(row,'progress=%s',v)
            if multi:
                try:encode(plan,p,progress,opening=streams)
                finally:
                    for stream in streams.values():stream.close()
            elif name!='local':
                stream=providers.opening(clip,plan.shots[0].seconds)
                try:encode(plan,p,progress,opening=stream)
                except Exception:
                    name,note='local','云端片段解码失败，已回退，需核对供应商账单'
                finally:stream.close()
            if name=='local':encode(plan,p,progress)
            with db() as c:current(c,row,True)
            from .creative import inspect_video
            result['inspection']=inspect_video(p,plan,images,env.get('SJ_CLOUD')=='on')
            s3.fput_object(bucket,row['shop']+'/videos/'+i+'.mp4',str(p),content_type='video/mp4')
            settle(row,'ready',result,name,cost,note)
    except Exception as exc:
        logging.error('job %s failed %s at %s',i,type(exc).__name__,traceback.extract_tb(exc.__traceback__)[-1].name)
        settle(row,'failed',result,row.get('provider'),row['estimate'] if row.get('provider') else 0,
            '合成失败，已退回冻结积分，请重新创建任务' if rendering else str(exc) if isinstance(exc,agent.PlanningError) else '处理失败，请检查资料后重试')
    finally:stop.set()

if __name__=='__main__':
    threading.Thread(target=pulse,daemon=True).start()
    while True:
        try:
            try:msg=queue.brpop('sj:work',timeout=2)
            except redis.RedisError:msg=None;time.sleep(2)
            row=claim(msg[1] if msg else None)
            if row:execute(row)
        except Exception as e:
            logging.warning('worker waiting: %s',type(e).__name__)
            time.sleep(3)
