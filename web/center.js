import {useReference} from './reference.js'
import {reactive,watch,computed,toRefs,onMounted,onUnmounted} from 'vue'

export function useCenter(api,say,modal,busy) {
 const angles=['场景','细节','功能','主图']
 const labels={running:'执行中',review:'等待确认',missing:'待补图',approved:'已确认',failed:'执行中断',cancelled:'已取消',ready:'已出片',queued:'排队中'}
 const formTitles={products:'商品',skus:'SKU',media:'素材'}
 const state=reactive({
  view:'',products:[],skus:[],media:[],pid:'',sid:'',query:'',kind:'',form:null,error:'',saving:false,vision:false,
  uploaded:false,usage:'',filter:'全部',rights:'全部',newFlow:false,mode:'ai',brief:'清晨通勤，突出日常搭配和细节，表达自然简洁。',music:true,
  timing:null,selected:null,locked:[],runs:[],editing:null,note:'',confirm:false,events:null,pending:false,loaded:false,lookup:''
 })
 const product=computed(()=>state.products.find(x=>x.id===state.pid))
 const variants=computed(()=>state.skus.filter(x=>x.product===state.pid))
 const sku=computed(()=>variants.value.find(x=>x.id===state.sid))
 const images=computed(()=>state.media.filter(x=>x.sku===state.sid))
 const available=computed(()=>angles.filter(a=>images.value.some(m=>m.angle===a&&m.usable)))
 const live=computed(()=>!!(sku.value?.active&&product.value?.active))
 const shown=computed(()=>images.value.filter(x=>(state.filter==='全部'||state.filter===x.angle)&&(state.rights==='全部'||(state.rights==='可用')===x.usable)).sort((a,b)=>angles.indexOf(a.angle)-angles.indexOf(b.angle)))
 const results=computed(()=>state.products.filter(p=>[p.name,p.brand,...state.skus.filter(s=>s.product===p.id).map(s=>s.code+' '+s.color+' '+s.spec)].join(' ').toLowerCase().includes(state.query.trim().toLowerCase())))
 const r=computed(()=>state.selected)
 const gated=computed(()=>r.value?.blocked||r.value?.stale)
 watch(()=>state.editing,()=>{state.confirm=false},{deep:true})
 let timer,generation=0,listGen=0,requestKey='',fingerprint=''
 const clone=v=>JSON.parse(JSON.stringify(v))
 function format(t){return new Date(t).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false})}
 function pick(id,sid){
  state.pid=id
  const find=variants.value.find(s=>s.id===sid)||variants.value.find(s=>state.query&&[s.code,s.color,s.spec].join(' ').toLowerCase().includes(state.query.toLowerCase()))
  state.sid=find?.id||variants.value.find(s=>s.active&&state.media.some(m=>m.sku===s.id&&m.usable))?.id||variants.value[0]?.id||''
  state.filter=state.rights='全部'
 }
 async function refresh(){
  const data=await api('catalog')
  Object.assign(state,data)
  const filter=state.filter
  const sid=state.sid
  pick(product.value?.id||data.products[0]?.id,sid)
  if(sid===state.sid&&!state.saving)state.filter=filter
  state.loaded=true
 }
 function close(){
   if(state.saving)return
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
  state.view=['catalog','flows','reference','studio','social','releases'].includes(raw)?raw:'desk'
  if(state.view==='studio')return
  try{
    await refresh()
    if(state.view==='flows')await list(state.lookup)
  }catch(e){say(e.message)}
 }
 function open(kind,row=null){
  state.error='';state.kind=kind;state.usage=''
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
   state.form.asset=(await api('images',data)).asset
   state.usage='';state.form.tags=''
  }catch(e){state.error=e.message}finally{state.saving=false}
 }
 async function see(){
  const form=state.form
  state.vision=true;state.error=''
  try{
   const data=await api('vision',{asset:form.asset})
   if(form!==state.form)return
   form.angle=data.angle;form.tags=data.tags
   state.usage=data.model+' · '+((data.input||0)+(data.output||0))+' Token · 请核对建议'
  }catch(e){if(form===state.form)state.error='本地识图暂不可用，仍可手动选择类型与标签'}
  finally{state.vision=false}
 }
 async function save(){
  if(state.saving||state.vision)return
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
   say(formTitles[kind]+'已保存')
  }catch(e){state.error=e.message}finally{state.saving=false}
 }
 const reference=useReference(api,state,angles,images,sku,begin)
 function begin(timing=null){
  state.timing=Array.isArray(timing)?timing:null
  state.error='';state.newFlow=true;requestKey='';state.music=true
 }
 async function start(){
  if(state.pending||!live.value)return
  state.pending=true;state.error=''
  try{
   const input={sku:state.sid,brief:state.brief,mode:state.mode,music:state.music}
   if(state.timing)input.timing=state.timing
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
  state.selected=row;state.lookup=row.id
  const record=state.runs.find(i=>i.id===row.id)
  if(record)Object.assign(record,{state:row.state,rev:row.rev})
  if(row.state==='review'&&row.result.plan){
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
 async function resume(action){
  if(state.pending||action==='approve'&&!state.confirm)return
  state.pending=true;state.error=''
  const run=r.value
  try{
   const body={action,rev:run.rev}
   if(action==='rewrite'){body.note=state.note;body.plan=state.editing;body.locked=state.locked}
   if(action==='approve'){body.plan=state.editing;body.confirmed=true}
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
 return reactive({...toRefs(state),reference,angles,labels,formTitles,product,variants,sku,images,available,live,shown,results,r,gated,format,pick,close,go,home,route,open,audit,upload,see,save,begin,start,list,select,skuLabel,backToSku,resume,historyText})
}
