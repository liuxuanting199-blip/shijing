"""Read model for studio production and a permission-checked, versioned handoff."""
import hashlib
import json
import tempfile
import zipfile

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

from .store import db, one, job, current, audit, require, bucket, s3, now

router = APIRouter()


@router.get('/board')
def board(r: Request):
    s = r.state
    require(s.role in ('editor', 'owner', 'reviewer'))
    # One row per job even if a release has several receipts. Only return fields needed by the board.
    with db() as c:
        c.execute("""
            select j.id,j.author,j.stage,j.charge,j.created,j.provider,j.route,j.progress,
                   greatest(j.changed,coalesce(e.changed,0)) updated,
                   j.cmd->>'$.snapshot.sku.code' sku,j.cmd->>'$.snapshot.product.name' product,
                   (j.stage='review' and coalesce(j.note,'')<>'') returned,
                   j.original->>'$.productionMode' environment,
                   j.cmd->>'$.brief' brief,j.cmd->>'$.mode' mode,
                   j.result->>'$.plan.shots[0].asset' cover,
                   e.id eid,e.edition,e.stage delivery,e.channel,e.memo
            from jobs j left join editions e on e.flow=j.id and e.shop=j.shop
            where j.shop=%s order by updated desc,j.id desc limit 201
        """, (s.shop,))
        rows = c.fetchall()
        if s.role == 'owner' and rows:
            c.execute('select eid,sum(cents) total from receipts where shop=%s group by eid', (s.shop,))
            paid = {a['eid']: int(a['total']) for a in c.fetchall()}
            for x in rows:
                x['paid'] = paid.get(x['eid'], 0)
    return {'rows': rows[:200], 'truncated': len(rows)>200, 'asOf': now()}


@router.get('/board/{i}')
def trace(i: str, r: Request):
    s = r.state
    require(s.role in ('editor','owner','reviewer'))
    with db() as c:
        row = job(c, s.shop, i)
        release = one(c,'select id from editions where shop=%s and flow=%s',s.shop,i)
        eid = release['id'] if release else i
        c.execute("""select subject,actor,action,created,detail->>'$.note' note
            from activity where shop=%s and subject in (%s,%s) order by seq""",(s.shop,i,eid))
        events = [event for event in c.fetchall() if event['action']!='collect' or s.role=='owner']
        result = json.loads(row['result'])
        usage = result.get('usage', [])
        return dict(events=events, reviewer=row['reviewer'], note=row['note'], reason=row['reason'],
                    turn=json.loads(row['cmd'])['turn'],
                    shots=[dict(caption=x['caption'],seconds=x['seconds']) for x in (result.get('plan') or {}).get('shots',[])],
                    tokens=sum((v.get('input') or 0)+(v.get('output') or 0) for v in usage))


def subtitle_file(shots):
    cursor = 0
    output = []
    for n, shot in enumerate(shots, 1):
        end = cursor + shot['seconds']
        output.append(f"{n}\n00:00:{cursor:02d},000 --> 00:00:{end:02d},000\n{shot['caption']}\n\n")
        cursor = end
    return ''.join(output).encode('utf-8-sig')


@router.post('/handoff/{eid}')
def handoff(eid: str, r: Request):
    s = r.state
    with db() as c:
        release = one(c, 'select * from editions where shop=%s and id=%s', s.shop, eid)
        require(release, '成片版本不存在', 404)
        row = job(c, s.shop, release['flow'])
        require(s.role=='owner' or (s.role=='editor' and s.actor==row['author']), '仅店主和原作者可以交付')
        require(release['stage'] in ('accepted','recorded') and row['stage']=='ready','请先通过成片复核',409)
        current(c,row,True)
        review = one(c,"select actor,created from activity where shop=%s and subject=%s and action='accept' order by seq desc limit 1",s.shop,eid)
        require(review,'缺少复核记录',409)
    plan = json.loads(row['result'])['plan']
    snapshot = json.loads(row['cmd'])['snapshot']
    shots = [{k:shot[k] for k in ('seconds','caption','detail')} for shot in plan['shots']]
    report = dict(version=release['edition'],release=eid,flow=row['id'],sku=snapshot['sku']['code'],
                  product=snapshot['product']['name'],brand=snapshot['product']['brand'],
                  duration=sum(x['seconds'] for x in shots),shots=shots,subtitleType='镜头标题时间轴，画面已有字幕')
    archive = tempfile.SpooledTemporaryFile(max_size=4*1024*1024)
    try:
        digest = hashlib.sha256()
        with zipfile.ZipFile(archive, 'w') as z:
            obj = s3.get_object(bucket, s.shop+'/videos/'+row['id']+'.mp4')
            try:
                with z.open('video.mp4','w') as dest:
                    for chunk in obj.stream(131072):
                        digest.update(chunk)
                        dest.write(chunk)
            finally:
                obj.close()
                obj.release_conn()
            report['sha256'] = digest.hexdigest()
            z.writestr('captions.srt', subtitle_file(shots))
            z.writestr('manifest.json', json.dumps(report, ensure_ascii=False, indent=2))
        length = archive.tell()
        archive.seek(0)
        with db() as c:
            current(c, row, True)
            audit(c, s.shop, s.actor, eid, 'handoff', {'sha256':report['sha256'],'flow':row['id']})
        def chunks():
            try:
                while data := archive.read(131072):
                    yield data
            finally:
                archive.close()
        return StreamingResponse(chunks(),media_type='application/zip',headers={'Content-Length':str(length)},
                                 background=BackgroundTask(archive.close))
    except BaseException:
        archive.close()
        raise
