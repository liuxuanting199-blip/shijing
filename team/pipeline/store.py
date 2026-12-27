import hashlib, json, os, re, time, uuid
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import pymysql, redis
from fastapi import HTTPException
from minio import Minio
from engine.movie import STORE, ASSET

env=os.environ
bucket='shijing-private'
s3=Minio('minio:9000',access_key=env['MINIO_ROOT_USER'],secret_key=env['MINIO_ROOT_PASSWORD'],secure=False)
queue=redis.Redis(host='redis',password=env['REDIS_PASS'],socket_connect_timeout=2,socket_timeout=5,decode_responses=True)
angles=['场景','细节','功能','主图']

def now(): return int(time.time()*1000)
def uid(): return uuid.uuid4().hex
def dump(x): return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def require(flag,msg='无权操作',code=403):
    if not flag: raise HTTPException(code,msg)

@contextmanager
def db():
    conn=pymysql.connect(host='mysql',user='studio',password=env['MYSQL_PASSWORD'],database='shijing',
        charset='utf8mb4',cursorclass=pymysql.cursors.DictCursor,connect_timeout=4,read_timeout=15)
    try:
        with conn.cursor() as c: yield c
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally: conn.close()

def one(c,sql,*args):
    c.execute(sql,args)
    return c.fetchone()

def audit(c,shop,actor,subject,action,detail):
    c.execute('insert into activity(shop,actor,subject,action,detail,created) values(%s,%s,%s,%s,%s,%s)',
              (shop,actor,subject,action,dump(detail),now()))

def field(b,k,n):
    v=b.get(k)
    require(isinstance(v,str) and 0<len(v.strip())<=n and v.strip().isprintable(),'请核对 '+k+' 字段及长度',422)
    return v.strip()

def lock(c,shop):
    return one(c,'select * from shops where id=%s for update',shop)

def path(shop,asset):
    require(re.fullmatch(ASSET,asset),'图片编号无效',422)
    return ('demo' if asset.startswith('demo') else shop)+'/images/'+asset+'.jpg'

def verify_image(c,shop,asset):
    path(shop,asset)
    require(asset.startswith('demo') or one(c,'select asset from uploads where shop=%s and asset=%s',shop,asset),'图片不存在',404)

def fetch(shop,asset):
    target=STORE/'images'/(asset+'.jpg')
    if not target.exists():s3.fget_object(bucket,path(shop,asset),str(target))
    return target

def object_row(c,shop,kind,ident):
    rec=one(c,'select body from catalog where shop=%s and id=%s and kind=%s',shop,ident,kind)
    require(rec,'记录不存在',404)
    return json.loads(rec['body'])

def save(c,shop,actor,kind,b,seed=False):
    require(kind in ('products','skus','media'),'类型错误',422)
    i=b['id'] if seed else b.get('id') or uid()
    prev={} if seed or not b.get('id') else object_row(c,shop,kind,i)
    require(not prev or b.get('rev')==prev['rev'],'记录已更新，请刷新',409)
    if kind=='media' and b.get('action') in ('archive','restore'):
        require(prev,'请选择已有素材',422)
        remove=b['action']=='archive'
        require(bool(prev.get('archived'))!=remove,'素材状态已更改，请刷新',409)
        o=dict(prev,rev=prev['rev']+1,contentRev=prev.get('contentRev',prev['rev']))
        if remove:o['archived']=True
        else:o.pop('archived',None)
        c.execute('update catalog set body=%s where id=%s and shop=%s',(dump(o),i,shop))
        audit(c,shop,actor,i,'media.'+b['action'],o)
        return o
    require(not prev.get('archived'),'请先从回收站恢复素材',409)
    o=dict(id=i,rev=prev.get('rev',0)+1)
    code=variant=None
    if kind!='media':
        require(isinstance(b.get('active'),bool),'状态错误',422)
        o['active']=b['active']
    if kind=='products':
        o.update(name=field(b,'name',36),brand=field(b,'brand',16))
    if kind=='skus':
        code=field(b,'code',40).upper()
        require(re.fullmatch('[A-Z0-9][A-Z0-9._-]{0,39}',code),'编码格式错误',422)
        facts=[t.strip() for t in re.split('[|｜；;。]',field(b,'facts',400)) if t.strip()]
        require(1<=len(facts)<=10 and max(map(len,facts))<=28,'每条卖点最多 28 字，共 1 到 10 条',422)
        o.update(code=code,product=field(b,'product',32),facts='｜'.join(facts),color=field(b,'color',20),spec=field(b,'spec',28))
        object_row(c,shop,'products',o['product'])
        require(not prev or prev['product']==o['product'],'不能转移 SKU',409)
        variant=hashlib.sha256(dump([o[k].casefold() for k in ('product','color','spec')]).encode()).hexdigest()
    if kind=='media':
        code=field(b,'asset',64)
        verify_image(c,shop,code)
        if not prev and not seed:
            found=one(c,"select body from catalog where shop=%s and kind='media' and code=%s",shop,code)
            if found:
                item=json.loads(found['body'])
                sku=object_row(c,shop,'skus',item['sku'])
                location='回收站' if item.get('archived') else item['angle']
                raise HTTPException(409,f"图片已在 {sku['code']} 的「{location}」中，请刷新后编辑或恢复已有素材。")
        o.update(asset=code,sku=field(b,'sku',32),tags=field(b,'tags',160),source=field(b,'source',100),
                 angle=field(b,'angle',8),rights=field(b,'rights',10),expires=b.get('expires') or '')
        object_row(c,shop,'skus',o['sku'])
        require(not prev or (prev['sku'],prev['asset'])==(o['sku'],code),'不能替换已登记素材',409)
        require(o['angle'] in angles and o['rights'] in ('pending','ok','revoked'),'类型或授权状态无效',422)
        if o['expires']:
            try: o['expires']=datetime.strptime(o['expires'],'%Y-%m-%d').date().isoformat()
            except (TypeError,ValueError):raise HTTPException(422,'日期错误')
    if prev and all(prev.get(k)==v for k,v in o.items() if k!='rev'):return prev
    if prev:c.execute('update catalog set body=%s,code=%s,variant=%s where id=%s and shop=%s',(dump(o),code,variant,i,shop))
    else:c.execute('insert into catalog(shop,id,kind,body,code,variant,created) values(%s,%s,%s,%s,%s,%s,%s)',(shop,i,kind,dump(o),code,variant,now()))
    audit(c,shop,actor,i,kind+('.updated' if prev else '.created'),o)
    return o

def seed(c,shop):
    if one(c,'select id from catalog where shop=%s limit 1',shop):return
    lock(c,shop)
    # Use a current read after waiting for the shop lock.
    if one(c,'select id from catalog where shop=%s limit 1 for update',shop):return
    def add(kind,**kw):save(c,shop,'system',kind,kw,True)
    add('products',id='tote',brand='LENTO',name='通勤托特包',active=True)
    add('skus',id='oat',product='tote',code='LENTO-OAT-S',color='燕麦白',spec='小号',facts='燕麦白帆布｜焦糖色提手｜可收纳手账、耳机和钥匙｜通勤上肩搭配',active=True)
    add('skus',id='black',product='tote',code='LENTO-BLK-L',color='曜石黑',spec='大号',facts='曜石黑通勤托特包｜大号',active=True)
    for i,t in enumerate(['通勤 街拍 上肩 日光','车线 焦糖色提手 帆布纹理','包内 收纳 手账 耳机 钥匙','正面 定妆 燕麦白']):
        add('media',id='initial'+str(i),sku='oat',asset='demo'+str(i+1),angle=angles[i],tags=t,source='拾镜内置演示，限试用',rights='ok')

def catalog(c,shop):
    data={'products':[],'skus':[],'media':[],'archived':[]}
    c.execute('select kind,body from catalog where shop=%s order by created desc,id',(shop,))
    today=datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    for row in c.fetchall():
        item=json.loads(row['body'])
        if row['kind']=='media':
            reason={'pending':'待确认','revoked':'已撤销'}.get(item['rights'],'')
            if not reason and item['expires'] and item['expires']<today:reason='已过期'
            item.update(usable=not reason,reason=reason)
        data['archived' if item.get('archived') else row['kind']].append(item)
    return data

def snapshot(c,shop,sku,delivery=False):
    s=object_row(c,shop,'skus',sku)
    p=object_row(c,shop,'products',s['product'])
    require(s['active'] and p['active'],'商品或规格已停用',409)
    data=catalog(c,shop)
    materials=[m for m in data['media']+(data['archived'] if delivery else []) if m['sku']==sku]
    # Removing a library entry only affects new projects. Expiry and rights still gate existing deliveries.
    for m in materials:
        m.pop('archived',None)
        m['rev']=m.pop('contentRev',m['rev'])
    return dict(product=p,sku=s,materials=materials)

def current(c,row,delivery=False):
    old=json.loads(row['cmd'])['snapshot']
    snap=snapshot(c,row['shop'],row['sku'],delivery)
    if delivery:
        used={s['asset'] for s in json.loads(row['result'])['plan']['shots']}
        for x in (old,snap):
            x['materials']=sorted((m for m in x['materials'] if m['asset'] in used),key=lambda m:m['asset'])
            require(used and {m['asset'] for m in x['materials']}==used and all(m['usable'] for m in x['materials']),'素材授权已变化',409)
    require(old==snap,'资料已改变，请重新匹配或新建任务',409)

def job(c,shop,i,write=False):
    row=one(c,'select * from jobs where shop=%s and id=%s'+(' for update' if write else ''),shop,i)
    require(row,'任务不存在',404)
    return row

def ledger(c,row,kind,delta,who):
    c.execute('insert into ledger(shop,kind,ref,delta,balance,actor,created) select id,%s,%s,%s,points,%s,%s from shops where id=%s',
              (kind,row['id'],delta,who,now(),row['shop']))
    if kind in ('hold','settle','refund'):
        h=one(c,'select username from member_holds where job_id=%s',row['id'])
        if h:member_event(c,row['shop'],h['username'],row['id'],kind,delta)

def member_event(c,shop,username,ref,kind,delta):
    c.execute("""insert into member_events(shop,username,ref,kind,delta,balance,created)
        select shop,username,%s,%s,%s,points,%s from allowances where shop=%s and username=%s""",
        (ref,kind,delta,now(),shop,username))

