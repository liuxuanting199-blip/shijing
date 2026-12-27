"""Shop-local review, manual income confirmation and payout register."""
from fastapi import APIRouter, Request
from .store import *

router=APIRouter()

def amount(b):
    n=b.get('cents')
    require(type(n)==int and 0<n<=9999999999,'金额无效',422)
    return n

def nonce(b):
    v=field(b,'nonce',36)
    require(re.fullmatch('[a-zA-Z0-9_-]{12,36}',v),'缺少操作编号',422)
    return v

@router.get('/releases')
def releases(r:Request):
    s=r.state
    with db() as c:
        c.execute("""select e.*,ep.series,ep.episode,j.author,j.cmd,j.result,
        (select coalesce(sum(cents),0) from receipts where eid=e.id) paid
        from editions e join jobs j on e.flow=j.id left join episodes ep on ep.eid=e.id where e.shop=%s order by e.changed desc""",(s.shop,))
        rows=c.fetchall()
        for x in rows:
            snap=json.loads(x.pop('cmd'))['snapshot']
            usage=json.loads(x.pop('result')).get('usage',[])
            x.update(movie=x['flow'],sku=snap['sku']['code'],name=snap['product']['name'],
                     tokens=sum((v.get('input') or 0)+(v.get('output') or 0) for v in usage))
            if s.role!='owner':x.pop('paid')
        return rows

@router.post('/releases')
def submit(b:dict,r:Request):
    s=r.state
    with db() as c:
        lock(c,s.shop)
        j=job(c,s.shop,field(b,'movie',32))
        require(s.role in ('owner','editor') and s.actor==j['author'],'须由原作者提交')
        require(j['stage']=='ready','作品尚未完成',409)
        current(c,j,True)
        old=one(c,'select id from editions where flow=%s',j['id'])
        if old:return old
        n=one(c,'select coalesce(max(edition),0)+1 n from editions where shop=%s and sku=%s',s.shop,j['sku'])['n']
        i=uid()
        c.execute("""insert into editions(id,shop,flow,sku,edition,stage,memo,rev,changed)
            values(%s,%s,%s,%s,%s,'review','',1,%s)""",(i,s.shop,j['id'],j['sku'],n,now()))
        suffix=''
        if b.get('series') or b.get('episode'):
            title=field(b,'series',64)
            number=b.get('episode')
            require(type(number)==int and 1<=number<=9999,'请填写正确的集数',422)
            c.execute('insert into episodes values(%s,%s,%s,%s)',(i,s.shop,title,number))
            suffix=f' · {title} 第 {number} 集'
        audit(c,s.shop,s.actor,i,'submit',{'note':f'成片 V{n}'+suffix,'flow':j['id']})
        return {'id':i}

@router.get('/releases/{i}/ledger')
def receipts(i:str,r:Request):
    require(r.state.role=='owner')
    with db() as c:
        c.execute('select cents,receipt,created as time from receipts where eid=%s and shop=%s order by created desc',(i,r.state.shop))
        return c.fetchall()

@router.post('/releases/{i}')
def transition(i:str,b:dict,r:Request):
    s=r.state
    action=field(b,'action',16)
    with db() as c:
        lock(c,s.shop)
        row=one(c,'select * from editions where shop=%s and id=%s for update',s.shop,i)
        require(row,'作品不存在',404)
        require(row['rev']==b.get('rev'),'版本已变化，请刷新',409)
        stage={'review/reject':'rejected','review/accept':'accepted','rejected/resubmit':'review',
               'accepted/register':'recorded','recorded/collect':'recorded'}.get(row['stage']+'/'+action)
        require(stage,'此阶段无法执行该操作',409)
        j=job(c,s.shop,row['flow'])
        if action in ('accept','reject'):
            require(s.actor!=j['author'] and s.role in ('reviewer','owner'),'须由其他审核员复核')
        elif action=='resubmit':require(s.actor==j['author'] and s.role in ('editor','owner'))
        elif action=='register':require(s.role=='owner' or (s.role=='editor' and s.actor==j['author']))
        else:require(s.role=='owner')
        if action not in ('reject','collect'):current(c,j,True)
        try:
            if action=='collect':
                n=amount(b)
                c.execute('insert into receipts values(%s,%s,%s,%s,%s,%s)',(uid(),s.shop,i,n,field(b,'receipt',96),now()))
                note='店主登记实收'
            elif action=='register':
                row.update(channel=field(b,'channel',40),post=field(b,'post',160))
                note=row['channel']+' · '+row['post']
            else:
                note=row['memo']=field(b,'note',320)
            c.execute('update editions set stage=%s,memo=%s,channel=%s,post=%s,changed=%s,rev=rev+1 where id=%s',
                      (stage,row['memo'],row['channel'],row['post'],now(),i))
        except pymysql.IntegrityError:raise HTTPException(409,'作品或收款凭证已登记')
        audit(c,s.shop,s.actor,i,action,{'note':note})
        return {'id':i,'stage':stage}

def balances(c,shop):
    earned=int(one(c,'select coalesce(sum(cents),0) n from receipts where shop=%s',shop)['n'])
    pending=paid=0
    c.execute('select stage,sum(cents) n from withdrawals where shop=%s group by stage',(shop,))
    for x in c.fetchall():
        if x['stage']=='paid':paid=int(x['n'])
        elif x['stage'] in ('pending','approved'):pending+=int(x['n'])
    return dict(earned=earned,available=earned-pending-paid,frozen=pending,paid=paid)

@router.get('/cash')
def cash(r:Request):
    s=r.state
    require(s.role in ('owner','ops'))
    with db() as c:
        summary={} if s.role=='ops' else balances(c,s.shop)
        c.execute("""select w.id,w.shop,w.author,w.cents,w.stage,w.refno,w.note,w.actor,w.created,w.changed,
                 s.name from withdrawals w join shops s on s.id=w.shop """+
                 ('' if s.role=='ops' else 'where w.shop=%s ')+
                 'order by w.changed desc limit 200',() if s.role=='ops' else (s.shop,))
        return dict(**summary,rows=c.fetchall())

@router.post('/cash')
def request_cash(b:dict,r:Request):
    s=r.state
    require(s.role=='owner')
    n,key=amount(b),nonce(b)
    with db() as c:
        lock(c,s.shop)
        old=one(c,'select id,cents from withdrawals where shop=%s and nonce=%s',s.shop,key)
        if old:
            require(old['cents']==n,'申请金额已改变',409)
            return {'id':old['id']}
        require(balances(c,s.shop)['available']>=n,'可提现余额不足',409)
        i=uid()
        c.execute("""insert into withdrawals(id,shop,author,cents,stage,nonce,created,changed)
                     values(%s,%s,%s,%s,'pending',%s,%s,%s)""",(i,s.shop,s.actor,n,key,now(),now()))
        audit(c,s.shop,s.actor,i,'freeze',{'cents':n})
        return {'id':i}

@router.post('/cash/{i}')
def process(i:str,b:dict,r:Request):
    s=r.state
    act=field(b,'action',12)
    require(s.role==('owner' if act=='cancel' else 'ops'))
    with db() as c:
        row=one(c,'select * from withdrawals where id=%s for update',i)
        require(row and (s.role=='ops' or row['shop']==s.shop))
        stage={'pending/cancel':'cancelled','pending/approve':'approved','approved/pay':'paid',
               'pending/reject':'rejected','approved/reject':'rejected'}.get(row['stage']+'/'+act)
        require(stage,'状态已更新，请刷新',409)
        ref=None
        note=field(b,'note',180) if act in ('reject','approve') else row['note']
        if act=='pay':
            ref=field(b,'refno',96)
            require(len(ref)>=6 and amount(b)==row['cents'],'打款金额或凭证不符',422)
        c.execute('update withdrawals set stage=%s,actor=%s,note=%s,refno=%s,changed=%s where id=%s',
                  (stage,s.actor,note,ref,now(),i))
        audit(c,row['shop'],s.actor,i,'payout.'+act,{'cents':row['cents'],'note':note,'refno':ref})
        return {'stage':stage}

@router.post('/allocate')
def allocate(b:dict,r:Request):
    s=r.state
    require(s.role=='owner')
    user,key=field(b,'username',40),nonce(b)
    delta=b.get('delta')
    require(type(delta)==int and 0<abs(delta)<=1000000,'划拨数量无效',422)
    with db() as c:
        wallet=lock(c,s.shop)
        old=one(c,'select username,delta from transfers where shop=%s and nonce=%s',s.shop,key)
        if old:
            require(old==dict(username=user,delta=delta),'重复编号',409)
            return old
        target=one(c,'select * from users where username=%s and shop=%s for update',user,s.shop)
        require(target and target['username']==user and (delta<0 or (target['active'] and target['kind']=='editor')),'成员不可用',409)
        require(wallet['points']>=delta,'店铺积分不足',409)
        c.execute('insert ignore into allowances values(%s,%s,0)',(s.shop,user))
        require(c.execute('update allowances set points=points+%s where shop=%s and username=%s and points>=%s',
            (delta,s.shop,user,-delta)),'成员余额不足',409)
        c.execute('update shops set points=points-%s where id=%s',(delta,s.shop))
        c.execute('insert into transfers values(%s,%s,%s,%s)',(s.shop,key,user,delta))
        i=uid()
        ledger(c,dict(id=i,shop=s.shop),'allocate' if delta>0 else 'reclaim',-delta,s.actor)
        member_event(c,s.shop,user,i,'received' if delta>0 else 'returned',delta)
        audit(c,s.shop,s.actor,i,'allocate',dict(username=user,delta=delta))
        return {'id':i}

