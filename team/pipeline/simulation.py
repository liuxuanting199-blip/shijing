"""Explicit offline rehearsal. All calls stay in memory. No cloud credentials."""
import httpx, json, subprocess, uuid
from . import providers as p

def fake_clip(src,dest):
    subprocess.run([p.get_ffmpeg_exe(),'-loglevel','error','-nostdin','-y','-i',str(src),
        '-vf',"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,zoompan=z='1+on*0.0006':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=150:s=720x1280:fps=30",
        '-frames:v','150','-threads','2','-pix_fmt','yuv420p','-c:v','libx264','-preset','veryfast',str(dest)],check=True,timeout=75)

def simulate(row,plan,image,dest,record):
    ident='sim-'+uuid.uuid4().hex
    url='https://simulator.invalid/clip.mp4'
    def reply(req):
        if req.method=='POST':
            body=json.loads(req.content)
            if row['route']=='auto' and 'input' in body:return httpx.Response(429)
            if 'model_name' in body:data={'code':0,'data':{'task_id':ident}}
            elif 'content' in body:data={'id':ident}
            elif 'input' in body:data={'output':{'task_id':ident}}
            else:data={'task_id':ident}
        elif '/retrieve' in req.url.path:data={'file':{'download_url':url}}
        elif 'minimax' in req.url.host:data={'status':'Success','file_id':'sim'}
        elif 'vidu' in req.url.host:data={'state':'success','creations':[{'url':url}]}
        elif 'kling' in req.url.host:data={'data':{'task_status':'succeed','task_result':{'videos':[{'url':url}]}}}
        elif 'volces' in req.url.host:data={'status':'succeeded','content':{'video_url':url}}
        else:data={'output':{'task_status':'SUCCEEDED','video_url':url}}
        return httpx.Response(200,json=data)
    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        name,_,note=p.create(row,plan,image,dest,record,client,lambda _:None)
        return name,0,'离线模拟，动态首镜由本地生成，未调用云服务。'+(note or '')

