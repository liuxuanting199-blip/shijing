"""One billable opening shot per film. Never replay an ambiguous submission."""
import base64, io, os, time, re, subprocess, ipaddress, socket
from urllib.parse import urlsplit
from PIL import Image, ImageOps
import httpx
from imageio_ffmpeg import get_ffmpeg_exe

import hashlib, hmac, json
PROVIDERS={'wan':('通义万相','DASHSCOPE_API_KEY'), 'hailuo':('MiniMax 海螺','MINIMAX_API_KEY'),
           'seedance':('即梦 Seedance','ARK_API_KEY'), 'vidu':('Vidu','VIDU_API_KEY'), 'kling':('可灵','KLING_ACCESS_KEY')}
ARK='https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks'
VIDU='https://api.vidu.com/ent/v2/'
KLING='https://api-singapore.klingai.com/v1/videos/image2video'

def kling_token(access):
    def enc(raw):
        return base64.urlsafe_b64encode(raw).rstrip(b'=').decode()
    now=int(time.time())
    header=enc(b'{"alg":"HS256","typ":"JWT"}')
    claims=enc(json.dumps(dict(iss=access,exp=now+1800,nbf=now-5)).encode())
    body=header+'.'+claims
    return body+'.'+enc(hmac.new(os.environ['KLING_SECRET_KEY'].encode(),body.encode(),hashlib.sha256).digest())

def routes():
    out={'local':dict(label='本地合成',points=2,fen=0)}
    mock=os.getenv('SJ_CLOUD')=='mock'
    prefix='模拟 · ' if mock else ''
    if mock or os.getenv('SJ_CLOUD')=='on':
        for index,(k,(label,_)) in enumerate(PROVIDERS.items()):
            price=100+index*20 if mock else int(os.getenv(k.upper()+'_FEN','0'))
            if 0<price<=100000:
                out[k]=dict(label=prefix+label,points=20,fen=price,mock=mock)
        if len(out)>1:out['auto']=dict(label=prefix+'云端优选',mock=mock,points=20,fen=max(x['fen'] for x in out.values()))
    return out

class Declined(Exception):pass

def payload(file):
    out=io.BytesIO()
    with Image.open(file) as im:
        ImageOps.fit(im.convert('RGB'),(720,1280)).save(out,format='JPEG',quality=92)
    return 'data:image/jpeg;base64,'+base64.b64encode(out.getvalue()).decode()

def submit(client,name,key,image,prompt):
    headers={'Authorization':'Bearer '+key}
    if name=='wan':
        url=os.environ['WAN_API'].rstrip('/')+'/services/aigc/video-generation/video-synthesis'
        headers['X-DashScope-Async']='enable'
        body={'model':'wan2.2-i2v-flash','input':{'img_url':image,'prompt':prompt},
              'parameters':{'resolution':'720P','duration':5,'prompt_extend':False}}
    elif name=='seedance':
        url=ARK
        body=dict(model=os.getenv('SEEDANCE_MODEL','doubao-seedance-1-0-pro-250528'),
                  content=[dict(type='text',text=prompt),dict(type='image_url',image_url=dict(url=image))],
                  duration=5,ratio='9:16',resolution='720p',watermark=True)
    elif name=='vidu':
        url=VIDU+'img2video'
        headers['Authorization']='Token '+key
        body=dict(model='viduq1',images=[image],duration=5,resolution='1080p',prompt=prompt)
    elif name=='kling':
        url=KLING
        body=dict(model_name='kling-v2-6',image=image.split(',',1)[1],duration='5',mode='pro',prompt=prompt)
    else:
        url='https://api.minimax.io/v1/video_generation'
        body={'model':'MiniMax-Hailuo-2.3','first_frame_image':image,'prompt':prompt,
              'duration':6,'resolution':'768P','prompt_optimizer':False}
    res=client.post(url,headers=headers,json=body)
    if res.status_code in (400,401,403,404,422,429):raise Declined()
    data=res.raise_for_status().json()
    if name=='kling' and data.get('code',0)!=0:raise Declined()
    ident=data.get('id') if name=='seedance' else data.get('data',data.get('output',data)).get('task_id')
    if not ident and data.get('base_resp',{}).get('status_code',0):raise Declined()
    if not ident or not re.fullmatch(r'[a-zA-Z0-9_-]{1,140}',str(ident)):raise ValueError('no id')
    return str(ident)

def poll(client,name,key,ident,sleep=time.sleep):
    def get(url,**params):
        return client.get(url,params=params,headers={'Authorization':('Token ' if name=='vidu' else 'Bearer ')+key}).raise_for_status().json()
    for turn in range(54):
        sleep(min(10,turn+2))
        if name=='wan':
            result=get(os.environ['WAN_API'].rstrip('/')+'/tasks/'+ident)['output']
            if result['task_status']=='SUCCEEDED':return result['video_url']
            if result['task_status'] in ('FAILED','CANCELED'):raise ValueError('remote failure')
        elif name=='vidu':
            result=get(VIDU+'tasks/'+ident+'/creations')
            if result['state']=='success':return result['creations'][0]['url']
            if result['state']=='failed':raise ValueError('remote failure')
        elif name=='seedance':
            result=get(ARK+'/'+ident)
            if result['status']=='succeeded':return result['content']['video_url']
            if result['status'] in ('failed','expired','cancelled'):raise ValueError('remote failure')
        elif name=='kling':
            result=get(KLING+'/'+ident)['data']
            if result['task_status']=='succeed':return result['task_result']['videos'][0]['url']
            if result['task_status']=='failed':raise ValueError('remote failure')
        else:
            result=get('https://api.minimax.io/v1/query/video_generation',task_id=ident)
            if result['status']=='Success':
                return get('https://api.minimax.io/v1/files/retrieve',file_id=result['file_id'])['file']['download_url']
            if result['status']=='Fail':raise ValueError('remote failure')
    raise TimeoutError()

def download(client,url,dest):
    address=urlsplit(url)
    if address.scheme!='https' or not address.hostname or address.username or address.port not in (None,443):
        raise ValueError('invalid provider link')
    for addr in socket.getaddrinfo(address.hostname,443):
        if not ipaddress.ip_address(addr[4][0]).is_global:raise ValueError('private destination')
    with client.stream('GET',url) as res,dest.open('wb') as out:
        res.raise_for_status()
        for chunk in res.iter_bytes(65536):
            if out.tell()+len(chunk)>80*1024*1024:raise ValueError('size')
            out.write(chunk)

def opening(dest,seconds=3):
    cmd=[get_ffmpeg_exe(),'-nostdin','-v','error','-protocol_whitelist','file,pipe','-f','mov','-i',str(dest),'-an',
         '-vf','fps=30,scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920','-frames:v',str(seconds*30),
         '-f','rawvideo','-pix_fmt','rgb24','pipe:1']
    with subprocess.Popen(cmd,stdout=subprocess.PIPE) as p:
        try:
            for _ in range(seconds*30):
                b=p.stdout.read(1080*1920*3)
                if len(b)!=1080*1920*3:raise ValueError('short video')
                yield Image.frombytes('RGB',(1080,1920),b)
        finally:
            if p.poll() is None:p.kill()
            p.wait()

def create(row,plan,image,dest,record,client=None,sleep=time.sleep):
    """Return provider, budget to count, operational message. record persists every intent before POST."""
    if row['route']=='local':return 'local',0,None
    if row.get('provider'):
        return 'local',row['estimate'],'云端处理曾中断，未重复提交，请核对供应商账单'
    if os.getenv('SJ_CLOUD')=='mock' and client is None:
        from .simulation import simulate
        return simulate(row,plan,image,dest,record)
    if client is None:
        with httpx.Client(timeout=40,trust_env=False,follow_redirects=False) as http:
            return create(row,plan,image,dest,record,http,sleep)
    prompt='电商竖屏商品展示，商品的轮廓、颜色、配件保持不变，不添加字幕。'+{'push':'缓慢推进。','pull':'向后拉远。','still':'固定机位。','slide':'水平横移。'}.get(getattr(plan.shots[0],'motion','auto'),'')+ (getattr(plan.shots[0],'direction','') or plan.shots[0].caption)
    data=payload(image)
    attempted=[]
    for name in (list(PROVIDERS) if row['route']=='auto' else [row['route']]):
        cfg=routes().get(name)
        mock=os.getenv('SJ_CLOUD')=='mock'
        key='simulated' if mock else os.getenv(PROVIDERS[name][1])
        if name=='kling' and not mock and key:key=kling_token(key)
        if not cfg or not key or cfg['fen']>row['estimate']:continue
        record(name,None)
        try:
            ident=submit(client,name,key,data,prompt)
        except Declined:
            attempted.append(name)
            continue
        except Exception:
            return 'local',cfg['fen'],name+' 提交结果未知，未重投，按预估占用预算，请核对'
        record(name,ident)
        try:
            url=poll(client,name,key,ident,sleep)
            if mock:
                from .simulation import fake_clip
                fake_clip(image,dest)
            else:download(client,url,dest)
            return name,cfg['fen'],('已从 '+','.join(attempted)+' 切换' if attempted else None)
        except Exception:
            return 'local',cfg['fen'],name+' 已受理，获取结果失败，请核对账单'
    return 'local',0,'云端配置不可用或供应商明确拒绝，已回退本地'
