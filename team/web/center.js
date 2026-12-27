import {reactive,watch,computed,toRefs,onMounted,onUnmounted} from 'vue'

import {useReference} from './reference.js'
export function useCenter(api,say,modal,busy,team=null) {
 const angles=['场景','细节','功能','主图']
 const labels={running:'执行中',review:'等待确认',missing:'待补图',pending:'待复核',planning:'规划中',rendering:'合成中',approved:'已确认',failed:'执行中断',cancelled:'已取消',ready:'已出片',queued:'排队中'}
 const formTitles={products:'商品',skus:'SKU',media:'素材'}
 const state=reactive({
  team,engine:'local',consent:false,view:'',products:[],skus:[],media:[],archived:[],recycle:false,duplicate:null,suggestion:null,pid:'',sid:'',query:'',kind:'',form:null,error:'',saving:false,vision:false,
  uploaded:false,usage:'',filter:'全部',rights:'全部',newFlow:false,mode:'ai',brief:'',music:true,
  order:[],preview:null,matchNote:{},sceneText:"",director:0,timing:null,selected:null,locked:[],runs:[],editing:null,note:'',confirm:false,events:null,pending:false,loaded:false,lookup:''
 })
 const product=computed(()=>state.products.find(x=>x.id===state.pid))
 const variants=computed(()=>state.skus.filter(x=>x.product===state.pid))
 const sku=computed(()=>variants.value.find(x=>x.id===state.sid))
 const drafts=new Map()
 watch(()=>state.sid,(id,prev)=>{
   if(prev)drafts.set(prev,state.brief)
   state.brief=drafts.get(id)??(id&&product.value?
     '为'+product.value.name+'制作 15 秒竖屏短片。用真实使用场景吸引注意，展示外观细节和核心功能，结尾定格商品。字幕简短，不夸大卖点。':'')
 },{flush:'sync'})
 const images=computed(()=>state.media.filter(x=>x.sku===state.sid))
 const bin=computed(()=>state.archived.filter(m=>m.sku===state.sid))
 const missing=computed(()=>angles.filter(a=>!available.value.includes(a)))
 const briefLength=computed(()=>Array.from(state.brief.trim().replace(/\s+/gu,' ')).length)
 const available=computed(()=>angles.filter(a=>images.value.some(m=>m.angle===a&&m.usable)))
 const live=computed(()=>!!(sku.value?.active&&product.value?.active))
 const shown=computed(()=>state.recycle?bin.value:images.value.filter(x=>(state.filter==='全部'||state.filter===x.angle)&&(state.rights==='全部'||(state.rights==='可用')===x.usable)).sort((a,b)=>angles.indexOf(a.angle)-angles.indexOf(b.angle)))
 const results=computed(()=>state.products.filter(p=>[p.name,p.brand,...state.skus.filter(s=>s.product===p.id).map(s=>s.code+' '+s.color+' '+s.spec)].join(' ').toLowerCase().includes(state.query.trim().toLowerCase())))
 const r=computed(()=>state.selected)
 const own=computed(()=>!team||r.value?.author===team.username)
 const editable=computed(()=>!team||team.kind!=='reviewer')
 const canJudge=computed(()=>team&&['reviewer','owner'].includes(team.kind)&&!own.value)
 const gated=computed(()=>r.value?.blocked||r.value?.stale)
 watch(()=>state.editing,()=>{state.confirm=false},{deep:true})
 let timer,generation=0,listGen=0,requestKey='',fingerprint=''
 const clone=v=>JSON.parse(JSON.stringify(v))
 function format(t){return new Date(t).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false})}
 function pick(id,sid){
  state.recycle=false
  state.pid=id
  const find=variants.value.find(s=>s.id===sid)||variants.value.find(s=>state.query&&[s.code,s.color,s.spec].join(' ').toLowerCase().includes(state.query.toLowerCase()))
  state.sid=find?.id||variants.value.find(s=>s.active&&state.media.some(m=>m.sku===s.id&&m.usable))?.id||variants.value[0]?.id||''
  state.filter=state.rights='全部'
 }
 async function refresh(){
  const data=await api('catalog')
  Object.assign(state,data)
  const {filter,rights,recycle}=state
  const sid=state.sid
  pick(product.value?.id||data.products[0]?.id,sid)
  if(sid===state.sid&&!state.saving)Object.assign(state,{filter,rights,recycle})
  state.loaded=true
 }
 function close(){
   if(state.saving||state.pending)return
   state.error='';state.form=null;state.events=null;state.newFlow=false
 }
 function go(view){
   if(busy.value||state.saving)return say('请等待当前任务完成')
   if(location.hash==='#'+view) route()
   else location.hash=view
 }
 function home(){location.hash='studio'}
 async function route(){
  const raw=location.hash.slice(1)
  modal.value='';close();clearTimeout(timer);generation++
  if(team.kind==='ops')return
  state.view=['catalog','flows','releases','desk',...(editable.value?['social','reference']:[])].includes(raw)?raw:'studio'
  if(state.view==='studio')return
  try{
    await refresh()
    if(state.view==='flows')await list(state.lookup)
  }catch(e){say(e.message)}
 }
 function open(kind,row=null){
  state.error='';state.kind=kind;state.usage='';state.suggestion=null;state.duplicate=null
  state.form=row?clone(row):({
   products:{name:'',brand:'',active:true},
   skus:{product:state.pid,code:'',color:'',spec:'',facts:'',active:true},
   media:{sku:state.sid,asset:'',angle:state.filter==='全部'?(angles.find(a=>!available.value.includes(a))||'场景'):state.filter,
    tags:'',source:'',expires:'',rights:'pending'}
  })[kind]
 }
 async function audit(id){
  try{state.events=await api('catalog/audit/'+id)}catch(e){say(e.message)}
 }
 async function upload(e){
  const file=e.target.files[0];e.target.value=''
  if(!file||state.saving||state.vision)return
  state.error='';state.saving=true
  try{
   if(file.size>10485760)throw new Error('单张图片不超过 10 MB')
   const data=new FormData();data.append('file',file)
   const asset=(await api('images',data)).asset
   state.usage='';state.suggestion=null;state.duplicate=null
   await refresh()
   const existing=[...state.media,...state.archived].find(m=>m.asset===asset)
   if(existing){
     const same=existing.sku===state.sid
     state.duplicate={existing,same,target:state.form.angle}
     state.form=clone(existing)
     return
   }
   state.form.asset=asset
  }catch(e){state.error=e.message}finally{state.saving=false}
 }
 async function see(){
  const form=state.form
  state.vision=true;state.error=''
  try{
   const data=await api('vision',{asset:form.asset})
   if(form!==state.form)return
   state.suggestion={angle:data.angle,tags:data.tags}
   state.usage=data.model+' · '+((data.input||0)+(data.output||0))+' Token · 请核对建议'
  }catch(e){if(form===state.form)state.error='本地识图暂不可用，仍可手动选择类型与标签'}
  finally{state.vision=false}
 }
 function locate(m){
   if(state.saving||state.vision)return
   const s=state.skus.find(x=>x.id===m.sku)
   if(!s)return
   close();state.query='';pick(s.product,s.id)
   state.recycle=!!m.archived
   if(!state.recycle)state.filter=m.angle
 }
 function filterAngle(a){
   state.recycle=false;state.filter=a;state.rights='全部'
 }
 async function archive(m){
   const restore=!!m.archived
   if(state.saving||state.vision)return
   if(!restore&&!confirm('将「'+m.angle+' · '+m.tags+'」移到回收站？可随时恢复。已有成片保留，进行中的分镜可能需要刷新素材。'))return
   state.saving=true
   try{
     await api('catalog/media',{id:m.id,rev:m.rev,action:restore?'restore':'archive'})
     await refresh()
     state.form=null;state.error=''
     filterAngle(restore?m.angle:'全部')
     say(restore?'已恢复到「'+m.angle+'」':'已移到回收站，可恢复')
   }catch(e){say(e.message)}finally{state.saving=false}
 }
 async function save(){
  if(state.saving||state.vision||state.duplicate&&(!state.duplicate.same||state.form.archived))return
  state.error='';state.saving=true
  try{
   const kind=state.kind
   if(kind==='skus')state.form.facts=state.form.facts.replace(/[\r\n]+/g,'｜').trim()
   const result=await api('catalog/'+kind,state.form)
   if(kind==='products')state.pid=result.id
   if(kind==='skus')state.sid=result.id
   state.query=''
   await refresh()
   state.form=null
   if(kind==='media'){
      filterAngle('全部')
      const saved=state.media.find(m=>m.id===result.id)
      say('已保存至「'+result.angle+'」'+(saved&&!saved.usable?' · '+saved.reason:''))
   }else say(formTitles[kind]+'已保存')
  }catch(e){state.error=e.message}finally{state.saving=false}
 }
 const reference=useReference(api,state,angles,images,sku,begin)
 function begin(timing){
  state.timing=Array.isArray(timing)?timing:null
  state.error='';state.engine='local';state.consent=false;state.newFlow=true;requestKey='';state.music=true
 }
 async function start(){
  if(state.pending||!live.value)return
  state.pending=true;state.error=''
  try{
   if(!briefLength.value||briefLength.value>200)throw Error('创作要求请填写 1 至 200 字，可分行输入')
   const input={sku:state.sid,brief:state.brief.trim().replace(/\s+/gu,' '),mode:state.mode,music:state.music}
   if(state.timing){
    input.timing=state.timing
    input.preferred=angles.map((a,i)=>reference.r.matches[i]?.asset||null)
   }
   if(team&&!state.timing&&state.mode==='ai'&&state.director>=0)input.director=state.director
   if(team)Object.assign(input,{route:state.engine,consent:state.consent})
   if(!requestKey||fingerprint!==JSON.stringify(input))requestKey=crypto.randomUUID()
   fingerprint=JSON.stringify(input)
   const created=await api('flows',input,requestKey)
   state.lookup=created.id;state.newFlow=false;go('flows')
  }catch(e){state.error=e.message}finally{state.pending=false}
 }
 async function list(id){
  const ticket=++listGen
  const rows=await api('flows')
  if(ticket!==listGen||state.view!=='flows')return
  state.runs=rows
  if(id||rows.length)await select(id||rows[0].id)
  else state.selected=null
 }
 function present(row){
  state.selected=row;state.lookup=row.id;state.confirm=false;state.note=''
  const record=state.runs.find(i=>i.id===row.id)
  if(record)Object.assign(record,{state:row.state,rev:row.rev})
  if(row.state==='review'&&row.result.plan){
    state.order=row.result.plan.shots.map((_,i)=>i);state.preview=null;state.matchNote={}
    state.locked=[...(row.command.locked||[])];state.editing=clone(row.result.plan);state.note='';state.confirm=false
  }else state.editing=null
 }
 async function select(id,waits=0){
  const stamp=++generation
  clearTimeout(timer)
  state.error=''
  try{
   const row=await api('flows/'+id)
   if(stamp!==generation)return
   present(row)
   const movie=row.movie?.state
   if(movie==='ready'||row.state==='failed')window.dispatchEvent(new Event('wallet-refresh'))
   if(row.state==='approved'&&!movie&&waits<3){timer=setTimeout(()=>select(id,waits+1),800);return}
   if(row.state==='running'||(row.state==='approved'&&['running','queued'].includes(movie)))
     timer=setTimeout(()=>select(id),1200)
  }catch(e){state.error=e.message}
 }
 function skuLabel(id){return state.skus.find(s=>s.id===id)?.code||id}
 function backToSku(angle){
  const id=r.value.sku
  const s=state.skus.find(v=>v.id===id)
  if(s){state.query='';pick(s.product,id);go('catalog');if(angles.includes(angle))state.filter=angle}
 }
 async function resume(action,estimate=0){
  if(state.pending||action==='approve'&&!state.confirm)return
  state.pending=true;state.error=''
  const run=r.value
  try{
   const body={action,rev:run.rev}
   if(action==='rewrite'){body.note=state.note;body.plan=state.editing;body.locked=state.locked}
   if(action==='submit')body.order=[...state.order]
   if(action==='submit'||action==='approve'&&!team){body.plan=state.editing;body.confirmed=true}
   if(action==='approve'&&team){body.confirmed=state.confirm;body.estimate=estimate}
   if(action==='reject')body.note=state.note
   await api('flows/'+run.id,body)
   await select(run.id)
  }catch(e){state.error=e.message}
  finally{state.pending=false}
 }
 function historyText(ev){
  const d=ev.detail
  if(d.name)return d.name+' · '+d.brand
  if(d.code)return d.code+' · '+d.color+' / '+d.spec
  if(d.tags)return d.angle+' · '+d.tags+' · '+({pending:'待确认',ok:'已授权',revoked:'已撤销'}[d.rights])+' · '+d.source
  return d.note||d.brief||d.plan?.shots.map(s=>s.caption).join(' / ')||d.missing?.join('、')||'已记录'
 }
 function key(e){if(e.key==='Escape')close()}
 onMounted(()=>{route();window.addEventListener('hashchange',route);window.addEventListener('keydown',key)})
 onUnmounted(()=>{clearTimeout(timer);window.removeEventListener('hashchange',route);window.removeEventListener('keydown',key)})
 function move(j,d){
  const [i]=state.order.splice(j,1)
  state.order.splice(j+d,0,i)
  state.confirm=false
 }
 async function still(i){
  state.pending=true
  try{
   const row=r.value
   const out=await api('still',{id:row.id,rev:row.rev,index:i,plan:state.editing})
   if(r.value===row)state.preview=out.image
  }catch(e){say(e.message)}finally{state.pending=false}
 }
 async function matchShot(i){
  const row=r.value,shot=state.editing.shots[i]
  state.pending=true
  try{
   const out=await api('match',{sku:row.sku,angle:row.result.choices[i].angle,query:[shot.direction,shot.caption,state.note].join(' ')})
   if(row!==r.value)return
   if(!row.result.choices[i].options.some(m=>m.asset===out.asset))throw Error('请先刷新素材')
   if(state.editing.shots.some(t=>t!==shot&&t.asset===out.asset))throw Error('最佳画面已被其他镜头使用')
   shot.asset=out.asset;state.matchNote[i]=out.reason;state.confirm=false
  }catch(e){say(e.message)}finally{state.pending=false}
 }
 async function scene(){
  const form=state.form
  if(!confirm('将本店授权主图和要求交给通义千问编辑一张图片。真实服务按账户费率收费，独立于视频积分。确认申请？'))return
  state.vision=true
  try{
   const out=await api('scene',{sku:state.sid,angle:form.angle,prompt:state.sceneText,confirm:true})
   if(state.form!==form)return
   Object.assign(form,{asset:out.asset,source:'AI 补图 · 通义千问',tags:state.sceneText.slice(0,40),rights:'pending'})
   state.suggestion=null;state.duplicate=null
  }catch(e){state.error=e.message}finally{state.vision=false}
 }
 return reactive({move,still,scene,matchShot,...toRefs(state),loadCatalog:()=>refresh().catch(e=>say(e.message)),reference,own,editable,canJudge,angles,labels,formTitles,product,variants,sku,images,bin,missing,briefLength,locate,filterAngle,archive,available,live,shown,results,r,gated,format,pick,close,go,home,route,open,audit,upload,see,save,begin,start,list,select,skuLabel,backToSku,resume,historyText})
}
