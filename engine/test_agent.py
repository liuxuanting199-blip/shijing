import os
os.environ.setdefault('SJ_TOKEN','test')
from unittest.mock import patch
import pytest
from fastapi import HTTPException
from . import agent as g


def start():
    return dict(turn=1,mode='manual',action='start',brief='上班 街拍',music=True,
        snapshot={'product':{'brand':'TEST','name':'白色包'},
        'sku':{'id':'a','code':'A-S','rev':1,'color':'燕麦白','spec':'S','facts':'小包｜手账'},
        'materials':[dict(id=str(i),asset='demo'+str(i+1),sku='a',tags='测试',angle=a,usable=True)
                     for i,a in enumerate(g.ANGLES)]})


def test_rank_and_filter():
    cmd=start()
    materials=cmd['snapshot']['materials']
    for n in range(3):
        m=dict(materials[0],tags='通勤 街拍',id=f'new{n}')
        if n==0:m['sku']='b'
        if n==1:m['usable']=False
        materials.append(m)
    hits=g.lookup(cmd,'场景','上班')
    assert [r['id'] for r in hits]==['new2','0']
    assert hits[0]['score']>hits[1]['score']


def test_checkpoint_with_missing_resume_rewrite_approval(tmp_path):
    cmd=start()
    def run(**edits):
        cmd.update(edits)
        return g.execute('id',g.Request(**cmd),tmp_path)
    cmd['snapshot']['materials'][2]['usable']=False
    a=run()
    assert a['phase']=='missing' and a['missing']==['功能']
    assert run()==a
    cmd['snapshot']['materials'][2]['usable']=True
    b=run(turn=2,action='refresh')
    assert b['phase']=='review'
    c=run(turn=3,action='rewrite',note='着重通勤')
    assert c['phase']=='review'
    c['plan']['shots'][0]['caption']='一起来看看'
    d=run(turn=4,action='approve',plan=c['plan'])
    assert d['phase']=='approved' and d['plan']['shots'][0]['caption']=='一起来看看'
    assert run()==d
    with pytest.raises(HTTPException):run(turn=5,action='cancel')


def test_unsafe_model_proposal_and_cancel(tmp_path):
    cmd=start()
    cmd['mode']='ai'
    unsafe=g.Decisions(shots=[g.Decision(caption='防水',query='细节',fact=1)]*4)
    with patch.object(g,'ask',return_value=(unsafe,{'model':'test','input':3,'output':1})) as llm:
        result=g.execute('unsafe',g.Request(**cmd),tmp_path)
        assert llm.call_count==2 and result['warnings']
        assert '防水' not in str(result['plan'])
    cmd.update(action='cancel',turn=2)
    assert g.execute('unsafe',g.Request(**cmd),tmp_path)['phase']=='cancelled'


def test_declared_offline_fallback(tmp_path):
    import httpx
    cmd=start()
    cmd['mode']='ai'
    with patch.object(g,'ask',side_effect=httpx.ConnectError('offline')):
        result=g.execute('offline',g.Request(**cmd),tmp_path)
        assert result['phase']=='review' and result['mode']=='本地模板' and not result['usage']

def test_rewrite_preserves_context_and_usage(tmp_path):
    cmd=start()
    cmd.update(mode='ai')
    ok=g.Decisions(shots=[g.Decision(caption='清晨出发',query='上班',fact=1)]*4)
    with patch.object(g,'ask',return_value=(ok,{'model':'test','input':7,'output':4})) as llm:
        g.execute('turn',g.Request(**cmd),tmp_path)
        cmd.update(turn=2,action='rewrite',note='只写白色')
        r=g.execute('turn',g.Request(**cmd),tmp_path)
        assert [x['round'] for x in r['usage']]==[1,2]
        assert '清晨出发' in llm.call_args.args[0] and '只写白色' in llm.call_args.args[0]


def test_match_evidence_uses_only_visible_tags():
    m=dict(sku='a',angle='场景',tags='上肩 街拍 通勤',id='t',asset='demo1',usable=True)
    hits=g.search_materials.invoke(dict(sku='a',angle='场景',candidates=[m],query='上班 通勤 街拍'))
    assert hits[0]['hits']==['街拍','通勤']
