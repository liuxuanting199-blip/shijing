import {createApp,ref,reactive,computed,onMounted} from 'vue'
import * as Icons from 'lucide-vue-next'
import {useCenter} from './center.js'
import './studio.css'
import './center.css'
import './team.css'
import {useSocial} from './social.js'
import {useProduction} from './production.js'
import './reference.css'
import {useShell,shellIcons} from './shell.js'
import './design.css'
import {useBoard} from './board.js'
const credentials=reactive({username:'',password:''})
const session=ref(null),message=ref(''),working=ref(false)
let hide
function say(msg){message.value=msg;clearTimeout(hide);hide=setTimeout(()=>message.value='',5200)}
function signedOut(){history.replaceState(null,'','/');location.reload()}
async function api(path,data,nonce){
 const o={headers:{'X-Shijing':'studio'}}
 if(data){o.method='POST'
  if(data instanceof FormData)o.body=data
  else {o.body=JSON.stringify(data);o.headers['Content-Type']='application/json'}}
 if(nonce)o.headers['Idempotency-Key']=nonce
 const res=await fetch('/api/'+path,o)
 const body=await res.json().catch(()=>null)
 if(!res.ok){
   if(res.status===401&&session.value){signedOut();return}
   throw Error(body?.message||({413:'上传文件过大',409:'请刷新后重试',422:'输入数据不合法'})[res.status]||'服务异常，请稍后重试')
 }
 return body
}
export async function boot(render){
 session.value=await api('me').catch(()=>null)
 const icons={...shellIcons,Trash2:Icons.Trash2,Play:Icons.Play,RotateCcw:Icons.RotateCcw,PanelsTopLeft:Icons.PanelsTopLeft,Package:Icons.Package,Search:Icons.Search,Workflow:Icons.Workflow,Boxes:Icons.Boxes,
  ChevronRight:Icons.ChevronRight,ImagePlus:Icons.ImagePlus,History:Icons.History,Plus:Icons.Plus,Pencil:Icons.Pencil,
  Sparkles:Icons.Sparkles,RefreshCw:Icons.RefreshCw,Loader:Icons.Loader,Film:Icons.Film,Download:Icons.Download,
  CheckCircle2:Icons.CheckCircle2,X:Icons.X,Users:Icons.Users,Wallet:Icons.Wallet,LogOut:Icons.LogOut,Store:Icons.Store}
 createApp({render,components:icons,setup(){
  const actor=session.value?.user,kind=actor?.kind
  async function login(){
    working.value=true
    try{
     const me=await api('login',credentials)
     location.replace('/#'+(me.user.kind==='ops'?'wallet':me.demo?'board':me.user.kind==='reviewer'?'flows':'desk'))
     location.reload()
    }catch(e){say(e.message)}finally{working.value=false}
  }
  const basic={credentials,session,working,message,login,reveal:ref(false)}
  if(!actor)return basic
  const modal=ref(''),admin=kind==='ops',owner=kind==='owner',routes=ref({}),health=ref(false)
  if(admin&&!['#cash','#account'].includes(location.hash))location.hash='wallet'
  else if(!admin&&!['#flows','#wallet','#catalog','#board','#account','#desk','#releases',...(owner?['#members','#cash']:[]),...(kind==='reviewer'?[]:['#social','#reference'])].includes(location.hash))location.hash=kind==='reviewer'?'flows':'desk'
  const c=useCenter(api,say,modal,working,actor)
  const lab=useSocial(say,c), prod=useProduction(api,c,lab,say)
  const cash=ref({rows:[]}), online=ref(false)
  const mayAct=r=>({review:(owner||kind==='reviewer')&&actor.username!==r.author,rejected:c.editable&&actor.username===r.author,
   accepted:owner||(c.editable&&actor.username===r.author),recorded:owner}[r.stage])
  const page=ref(location.hash.slice(1)),money=v=>'¥'+(Number(v||0)/100).toFixed(2)
  const names={received:'收到划拨',returned:'退回店铺',freeze:'提现冻结',allocate:'积分划出',reclaim:'积分收回',accept:'验片通过',resubmit:'成片重提',register:'登记发布',collect:'实收登记',approved:'待打款',rejected:'已驳回',ops:'平台运营',reviewer:'审核员',owner:'店主',editor:'创作者',grant:'体验赠送',purchase:'套餐到账',hold:'生成预扣',settle:'生成结算',refund:'失败退回',pending:'待核销',paid:'已核销',cancelled:'已取消',
   approve:'复核通过',reject:'退回修改',review:'等待提交',submit:'提交审核',start:'创建任务',provider:'供应商请求',ready:'交付完成',rewrite:'退回重写',refresh:'更新资料',cancel:'取消任务',missing:'缺少素材',failed:'失败',login:'登录',ordered:'下单',passwordChanged:'修改密码',createShop:'新建店铺',package:'更新套餐'}
  const wallet=ref({}),members=ref([]),form=ref({}),dialog=ref(''),quote=ref({})
  const shop=computed(()=>wallet.value.shops?.[0]||session.value.shop)
  const mine=computed(()=>wallet.value.allowances?.find(x=>x.username===actor.username))
  const shopName=id=>wallet.value.shops?.find(s=>s.id===id)?.name||'平台'
  function open(type,item={}){form.value={nonce:crypto.randomUUID()};quote.value=item;dialog.value=type}
  async function reload(){
    try{
     page.value=location.hash.slice(1)
     if(admin&&!['account','cash'].includes(page.value))page.value='wallet'
     if(page.value==='cash'&&(admin||owner))cash.value=await api('cash')
     if(page.value==='members'&&owner)members.value=await api('members')
     wallet.value=await api('wallet')
     if(!admin){routes.value=await api('routes');const status=await api('health');health.value=status.ready;online.value=status.online}
    }catch(e){say(e.message)}
  }
  const jump=v=>{if(v===page.value)reload();else location.hash=v}
  async function logout(){await api('logout',{});signedOut()}
  async function save(path,data,nonce){
   if(working.value)return
   working.value=true
   try{
    await api(path,data,nonce)
    dialog.value=''
    if(path==='password'){signedOut();return}
    await reload();say('操作已完成')
   }catch(e){say(e.message)}finally{working.value=false}
  }
  function commit(){
    const k=dialog.value,v={...form.value}
    if(k==='pay'||k==='cancel')return save('orders/'+quote.value.id,{...v,action:k})
    if(k==='orders')return save(k,{pkg:quote.value.id},quote.value.nonce)
    if(k==='allocate')return save(k,{username:quote.value.username,nonce:v.nonce,delta:Number(v.delta)})
    if(k==='withdraw')return save('cash',{nonce:v.nonce,cents:Number(v.cents)})
    if(k.startsWith('cash-'))return save('cash/'+quote.value.id,{...v,cents:Number(v.cents),action:k.slice(5)})
    return save(k,v)
  }
  onMounted(()=>{window.addEventListener('wallet-refresh',reload);reload();window.addEventListener('hashchange',reload)})
  const choice=i=>c.r.result.choices[i]
  const phaseNo=computed(()=>({running:2,missing:1,review:3,pending:3,approved:c.r?.movie?.state==='ready'?5:4}[c.r?.state]??0))
  const cover=pid=>c.media.find(m=>m.usable&&m.angle==='主图'&&c.skus.some(s=>s.id===m.sku&&s.product===pid))?.asset
  const ui=useShell({c,prod,lab,owner,admin,actor,jump,page,reload})
  const board=useBoard(api,page,actor,prod,say)
  return {units:()=>c.r.command.director!=null&&c.r.route!=='local'?(c.r.result.plan?.shots.filter(t=>t.cloud).length||0):1,...basic,ui,board,mine,cash,lab,s:lab.s,online,prod,mayAct,refLab:c.reference,analysis:c.reference.r,actor,admin,owner,kind,c,shop,wallet,members,form,open,save,dialog,quote,commit,routes,health,logout,reload,page,jump,names,money,shopName,
    buy:p=>open('orders',{...p,nonce:crypto.randomUUID()}),phaseNo,choice,cover,hit:i=>choice(i).options.find(o=>o.asset===c.editing.shots[i].asset),
    eventName:k=>names[k]||board.events[k]||({'products.created':'新建商品','media.created':'添加素材','skus.created':'新增规格','media.updated':'更新素材','media.archive':'移入回收站','media.restore':'恢复素材','skus.updated':'修改规格','products.updated':'更新商品'})[k]||k}
 } }).mount('#app')
}
