import io, os, json, wave
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from . import movie
from .score import compose
os.environ.setdefault("SJ_TOKEN","test")
from . import api


@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(movie,'STORE',tmp_path)
    monkeypatch.setattr(api,'STORE',tmp_path)
    with TestClient(api.app) as c:
        c.headers['X-Engine-Key']=api.SECRET
        yield c


@pytest.fixture
def demo():
    return json.loads((movie.BASE/'assets/demo.json').read_text('utf-8'))


def test_plan(client,demo):
    assert client.post('/check',json=demo).status_code==200
    demo['shots'][0]['seconds']=4
    assert client.post('/check',json=demo).status_code==422


@pytest.mark.parametrize('key',['../../passwd','demo0','x'*64,'f'*64])
def test_unknown_asset(client,demo,key):
    demo['shots'][0]['asset']=key
    assert client.post('/check',json=demo).status_code==422


def test_upload(client):
    assert client.post('/images',content=b'not a photo').status_code==422
    buf=io.BytesIO()
    Image.new('RGB',(256,160)).save(buf,'PNG')
    a=client.post('/images',content=buf.getvalue()).json()['asset']
    assert len(a)==64 and client.post('/images',content=buf.getvalue()).json()['asset']==a
    assert client.get('/health',headers={'X-Engine-Key':'wrong'}).status_code==403


def test_busy_and_invalid_id(client,demo):
    assert client.post('/render/oops',json=demo).status_code==400
    with api.encoder:
        assert client.post('/render/'+'4'*32,json=demo).status_code==409


def test_music(tmp_path):
    f=tmp_path/'test.wav'
    compose(f)
    with wave.open(str(f)) as wav:
        assert wav.getnframes()==15*48000 and wav.getnchannels()==2


def test_frames(client,demo):
    frame=next(movie.frames(movie.Plan.model_validate(demo)))
    assert frame.size==(1080,1920)


def test_shot_preview(client,demo):
    from base64 import b64decode
    result=client.post('/preview/2',json=demo)
    assert result.status_code==200
    with Image.open(io.BytesIO(b64decode(result.json()['jpeg']))) as shot:
        assert shot.size==(540,960)
    demo['shots'][2]['caption']='新的文字'
    assert client.post('/preview/2',json=demo).json()['jpeg']!=result.json()['jpeg']
    assert client.post('/preview/4',json=demo).status_code==422


def test_claims():
    draft=api.Draft(shots=[api.Line(caption='晨间出发',detail='帆布面料耐磨耐晒'),
                           api.Line(caption='防 水托特包',detail='可放16英寸电脑'),
                           api.Line(caption='焦糖色提手',detail='细密车线'),
                           api.Line(caption='通勤收纳',detail='耳机和手账')])
    warnings=api.review(draft)
    assert warnings[0]=={'shot':1,'terms':['耐磨','耐晒']}
    assert [w['shot'] for w in warnings]==[1,2,2]
    assert not draft.shots[0].detail and not draft.shots[1].detail
    assert draft.shots[1].caption=='近看细节'
    assert draft.shots[2].detail=='细密车线'


def test_offline_ai_does_not_break_editing(client,demo):
    with patch.object(api.httpx,'post',side_effect=api.httpx.ConnectError('offline')):
        assert client.post('/copy',json={'name':'test','facts':'facts'}).status_code==503
    assert client.post('/check',json=demo).status_code==200
