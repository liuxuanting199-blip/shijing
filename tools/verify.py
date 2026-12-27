import httpx, time, json, uuid, subprocess as sp
from pathlib import Path
import imageio_ffmpeg
import sys
isolated='--isolated' in sys.argv
base='http://127.0.0.1:19280/api' if isolated else 'http://127.0.0.1:18280/api'
home=Path('trial' if isolated else 'data')
c=httpx.Client(base_url=base,trust_env=False,timeout=90,headers={'X-Shijing':'studio'})
def test_render():
    assert c.get('/health').json()['ready']
    plan=c.get('/demo').json()
    r=c.post('/images', files={'file':('good.png', (home/'images/demo3.jpg').read_bytes())})
    assert r.status_code==200,r
    plan['name']='燕麦白 · 静音版'
    plan['shots'][2].update(asset=r.json()['asset'],caption='把喜欢的装进包里')
    plan['music']=False
    plan['style']='fresh'
    headers={'Idempotency-Key':uuid.uuid4().hex}
    for i in range(2):
        r=c.post('/movies',json=plan,headers=headers)
        assert r.status_code==202,r.text
        if i: assert job==r.json()['id']
        job=r.json()['id']
    assert c.post('/movies',json=dict(plan,name="different"),headers=headers).status_code==409
    for _ in range(150):
        m=c.get('/movies/'+job).json()
        if m['state'] in ('ready','failed'): break
        time.sleep(1)
    assert m['state']=='ready',m
    url='/video/'+job
    assert c.get(url,headers={'Range':'bytes=0-31'}).status_code==206
    assert c.get(url).content==(home/'renders'/(job+'.mp4')).read_bytes()
    print(job, 'upload, deduplication, conflict, progress, download OK',flush=True)
    return job
def probe(path,music):
    import re
    p=sp.run([imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-i',str(path),'-f','null','-'],capture_output=True)
    s=p.stderr.decode(errors='replace')
    assert p.returncode==0 and '1080x1920' in s and '30 fps' in s and '00:00:15.00' in s and re.search(r'frame=\s*450',s)
    assert ('Audio: aac' in s)==music
    print('Decoded 450 frames, 1080x1920, audio=',music)
if __name__=='__main__':
    probe('assets/demo.mp4',True)
    probe(home/'renders'/(test_render()+'.mp4'),False)
