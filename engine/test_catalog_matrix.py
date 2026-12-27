"""Synthetic retrieval regressions, not a model-quality benchmark."""
import pytest
from .agent import lookup

# A similar-looking, wrong-size SKU always has a higher lexical match.
PROFILES=[
    ('通勤包', '燕麦白','象牙白'),('水杯','石墨黑','曜石黑'),('鞋','烟灰','深灰'),
    ('短袖','白','米白'),('围巾','浅蓝','天蓝'),('桌垫','杏色','米色'),
    ('帆布包','红','酒红'),('收纳盒','透明','半透'),('背包','松绿','深绿'),('帽子','粉','藕粉')
]


@pytest.mark.parametrize('product,left,right',PROFILES)
@pytest.mark.parametrize('side',[0,1])
@pytest.mark.parametrize('mode',['exact','synonym','missing'])
def test_catalog_matrix(product,left,right,side,mode):
    skus=[product+left+'S',product+right+'M']
    sku=skus[side]
    def item(n,tags,**changes):
        return dict(dict(id=n,sku=sku,tags=tags,usable=True,angle='场景',asset=n),**changes)
    candidates=[
        item('A','上班 通勤 搭配',sku=skus[1-side]),
        item('B','上班 通勤 搭配',usable=False),
        item('C','上班 通勤 搭配',angle='细节'),
    ]
    if mode!='missing':
        candidates.extend([item('D','室内 暗光'),item('E','上班' if mode=='exact' else '通勤')])
    hits=lookup(dict(snapshot=dict(sku=dict(id=sku),materials=candidates)),'场景','上班 搭配')
    assert [h['id'] for h in hits]==([] if mode=='missing' else ['E','D'])
