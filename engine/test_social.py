import json
import zipfile
import pytest
from fastapi import HTTPException
from imageio_ffmpeg import read_frames
from . import social as app, social_render as render, social_link


@pytest.fixture
def draft(tmp_path,monkeypatch):
    for mod in (app,render):
        monkeypatch.setattr(mod,'ROOT',tmp_path)
    return dict(name='通勤包',kind='post',ratio='9:16',music=False,
                pages=[dict(title='首图',locked=True),dict(title='第二页')])


def test_revision_conflict(draft):
    key=app.dispatch('save',dict(project=draft))
    draft['name']='二稿'
    app.dispatch('save',dict(project=draft,**key))
    with pytest.raises(HTTPException) as caught:
        app.dispatch('save',dict(project=draft,**key))
    assert caught.value.status_code==409
    assert app.dispatch('read',key)['project']['name']=='二稿'
    assert app.dispatch('list',{})['items'][0]['rev']==2


def test_lock(draft,monkeypatch):
    def rewrite(*args):
        return app.Script(structure='一',pages=[dict(title='变化',body='内容')]*2),{'total':3}
    monkeypatch.setattr(app.agent,'ask',rewrite)
    result=app.write(dict(project=draft))
    assert [p.title for p in result['project'].pages]==['首图','变化']
    assert result['usage']=={'total':3}


def test_retime_bounds():
    for n in range(1,13):
        result=app.fit([.5,1,1.5,25,31],n)
        assert len(result)==n and sum(result)==min(59,12*n)
        assert min(result)>=1 and max(result)<=12


def test_no_orphan_punctuation():
    canvas=render.ImageDraw.Draw(render.Image.new('RGB',(810,1080)))
    rows=render.wrap(canvas,'通勤包怎么装才不乱？',render.font(76,'head'),688)
    assert len(rows)==2 and min(map(len,rows))>=4 and rows[-1].endswith('？')


@pytest.mark.parametrize('url',['http://example.com','https://127.0.0.1/','https://[::1]/'])
def test_reject_nonpublic(url):
    with pytest.raises(ValueError):
        social_link.retrieve(url)


def test_publish_with_clip(draft,tmp_path):
    media=app.ingest((app.BASE/'assets/demo.mp4').read_bytes())
    draft.update(kind='video',pages=[dict(title='通勤',asset=media['asset'],offset=1,seconds=1)])
    plan=app.validate(draft)
    render.publish(plan,tmp_path/'story.zip',lambda n:None)
    with zipfile.ZipFile(tmp_path/'story.zip') as z:
        assert json.loads(z.read('project.json'))['name']==draft['name']
        assert 'media/'+media['asset'] in z.namelist()
        assert z.read('01.png').startswith(b'\x89PNG')
    dest=tmp_path/'story.mp4'
    render.publish(plan,dest,lambda n:None)
    frames=read_frames(str(dest))
    assert next(frames)['size']==(720,1280)
    assert sum(1 for _ in frames)==24

