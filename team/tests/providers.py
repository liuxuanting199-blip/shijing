"""Run inside the engine image via stdin. No provider credentials or network required."""
from pipeline import providers as p
import os,httpx,tempfile
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

os.environ.update(SJ_CLOUD='on',WAN_FEN='110',HAILUO_FEN='180',WAN_API='https://example.invalid/api/v1',DASHSCOPE_API_KEY='fake',MINIMAX_API_KEY='fake')
plan=SimpleNamespace(shots=[SimpleNamespace(caption='测试')])
with tempfile.TemporaryDirectory() as td:
    dest=Path(td)/'mock.mp4'
    def trial(kind):
        posted=[]
        def handler(req):
            if req.method=='POST':
                posted.append(req.url.host)
                if kind=='timeout':raise httpx.ReadTimeout('mock')
                if kind=='all' or kind=='switch' and len(posted)==1:return httpx.Response(429)
                return httpx.Response(200,json={'output':{'task_id':'ok'}} if kind=='wan' else {'task_id':'ok'})
            if req.url.path.endswith('/retrieve'):return httpx.Response(200,json={'file':{'download_url':'https://example.invalid/a'}})
            return httpx.Response(200,json={'output':{'task_status':'SUCCEEDED','video_url':'https://example.invalid/a'},'status':'Success','file_id':'abc'})
        with httpx.Client(transport=httpx.MockTransport(handler)) as c,patch.object(p,'download') as get:
            name,money,_=p.create({'route':'auto','estimate':180},plan,Path('assets/lookbook.png'),dest,lambda *x:None,c,lambda s:None)
            assert (name,money,len(posted),get.call_count)=={'wan':('wan',110,1,1),'switch':('hailuo',180,2,1),'all':('local',0,2,0),'timeout':('local',110,1,0)}[kind]
    for mode in ['wan','switch','all','timeout']:trial(mode)
print('PASS mocked Wan, MiniMax failover, explicit rejects, ambiguous timeout without resubmit')
