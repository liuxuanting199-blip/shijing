import os
from unittest.mock import patch
import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

os.environ.setdefault('SJ_TOKEN','test')
from . import api, agent, reference as ref, movie
from .test_agent import start


def test_framing_rejects_product_claims():
    with pytest.raises(ValidationError):
        ref.Framing(angle='俯拍',scale='特写',layout='居中',material='皮革')
    with pytest.raises(ValidationError):
        ref.Framing(angle='俯拍',scale='皮革提手',layout='居中')


def test_cut_detection_and_constrained_timing():
    frames=np.repeat(np.array([40,130,235,75],dtype=np.uint8),[16,40,32,32])
    pics=np.broadcast_to(frames[:,None,None,None], (120,16,16,3))
    assert ref.detect(pics)==[16,56,88]
    assert ref.adapt(120,[16,56,88])[1]==[2,5,4,4]
    assert ref.detect(pics[:16])==[]
    for cuts in [[],[3],[4,9],[10,14,18,25,45,100]]:
        bounds,seconds=ref.adapt(120,cuts)
        assert len(set(bounds))==5 and bounds==sorted(bounds)
        assert sum(seconds)==15 and min(seconds)>=2 and max(seconds)<=9


def test_video_api_and_vision_fallback():
    client=TestClient(api.app)
    assert client.post('/reference',content=b'bad').status_code==403
    client.headers['X-Engine-Key']=api.SECRET
    assert client.post('/reference',content=b'not a video').status_code==422
    assert client.post('/reference',content=b'0000ftypdamaged').status_code==422
    with patch.object(agent,'ask',side_effect=httpx.ConnectError('offline')):
        result=client.post('/reference?vision=true',content=(movie.BASE/'assets/demo.mp4').read_bytes())
    assert result.status_code==200
    data=result.json()
    assert data['warning'] and len(data['groups'])==4 and len(data['cuts'])==3
    assert data['seconds']==[3,4,4,4]
    assert all(abs(x-y)<0.26 for x,y in zip(data['cuts'],[3,7,11]))
    other=ref.analyze((movie.BASE/'assets/agent-demo.mp4').read_bytes(),False)
    assert len(other['cuts'])==3 and other['seconds']==[3,4,4,4]


def test_timing_survives_pause_refresh_rewrite_approval(tmp_path):
    cmd=start()
    for bad in ([9,3,2,1],[2,3,4,5],[5,5,5],['3',4,4,4]):
        with pytest.raises(ValidationError):
            agent.Request(**cmd,timing=bad)
    cmd['timing']=[2,5,6,2]
    for turn,action in enumerate(['start','refresh','rewrite','approve'],1):
        cmd.update(turn=turn,action=action)
        if turn>=3:
            cmd.update(plan=result['plan'],locked=[0] if turn==3 else [])
        result=agent.execute('timed',agent.Request(**cmd),tmp_path)
        assert [x['seconds'] for x in result['plan']['shots']]==cmd['timing']
    assert result['phase']=='approved'
