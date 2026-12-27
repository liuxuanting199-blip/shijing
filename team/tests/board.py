"""Run only on the disposable QA stack after tests/ui.py."""
import io,hashlib,zipfile,json
from acceptance import login, check, post, uid, httpx, base

owner,editor,reviewer,ops=map(login,('owner','editor','reviewer','ops'))
check(httpx.get(base+'board',trust_env=False),401)
check(ops.get('board'),403)
data=check(owner.get('board'))
rows=data['rows']
assert rows and len(rows)==len({j['id'] for j in rows})
assert all('paid' not in row for row in check(editor.get('board'))['rows'])
item=next(row for row in rows if row['delivery']=='recorded' and row['author']=='editor')
assert item['paid']>0 and item['cover']
flow=item['id']
url='handoff/'+item['eid']
post(reviewer,url,{},403)
def archive(user):
    reply=user.post(url,json={})
    assert reply.status_code==200,reply.text[:50] if reply.status_code!=200 else ''
    with zipfile.ZipFile(io.BytesIO(reply.content)) as z:
        assert not z.testzip()
        doc=json.loads(z.read('manifest.json'))
        assert doc['flow']==flow and doc['sku']==item['sku'] and doc['duration']==15
        assert doc['sha256']==hashlib.sha256(z.read('video.mp4')).hexdigest()
        assert z.read('captions.srt').count(b' --> ')==4
archive(editor)
archive(owner)
story=check(owner.get('board/'+flow))
assert story['events'][-1]['action']=='handoff' and len(story['shots'])==4
login2='v'+uid()[:10]
secret=uid()
post(ops,'shops',dict(name='Board QA',username=login2,password=secret))
other=login(login2,secret)
assert not check(other.get('board'))['rows']
check(other.get('board/'+flow),404)
post(other,url,{},404)
print('PASS shop scope, role filtering, merged timeline, MP4 SHA-256, manifest and subtitles')
