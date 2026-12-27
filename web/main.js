import {useProduction} from './production.js'
import {useSocial} from './social.js'
import {useCenter} from './center.js'
import {Package,Search,Workflow,Boxes} from 'lucide-vue-next'
import {createApp, ref, watch, computed, onMounted} from 'vue'
import {Clapperboard,History,FolderOpen,ChevronRight,Pencil,RotateCcw,Film,PanelsTopLeft,
 SlidersHorizontal,Sparkles,ImagePlus,Minus,Plus,RefreshCw,Clock3,Music2,ArrowLeft,MonitorPlay,
 Play,Pause,Volume2,VolumeX,Maximize,Download,CheckCircle2,X,Loader} from 'lucide-vue-next'
import './studio.css'
import './center.css'
import './reference.css'

async function api(path,body,key){
 const config={headers:{'X-Shijing':'studio'}}
 if(body){
   config.method='POST'
   if(body instanceof FormData) config.body=body
   else {config.headers['Content-Type']='application/json';config.body=JSON.stringify(body)}
 }
 if(key) config.headers['Idempotency-Key']=key
 const r=await fetch('/api/'+path,config)
 if(!r.ok&&path.startsWith('reference?'))throw new Error(({
   413:'参考片不能超过 10 MB',409:'已有参考片正在分析，请稍后重试',
   422:'请检查视频是否为可解码的 MP4，时长 3 至 60 秒，建议压缩为 1080p 后重试。'
 })[r.status]||'参考片分析失败，请检查本地服务。')
 if(!r.ok) throw new Error((await r.json().catch(()=>({}))).message||({413:'单张图片不能超过 10 MB',409:'任务冲突，请稍后再试',429:'队列已满，请稍后重试',
  422:path==='images'?'图片不可用，请使用 96 像素以上、2400 万像素内的静态图片':'请检查分镜时长、文字和素材',
  503:path==='copy'?'本地模型不可用或输出不合要求。可手填文案或重试。':'引擎未连接，请检查本地启动窗口'})[r.status]||'请求失败，请重试')
 return r.json()
}

const clone=v=>JSON.parse(JSON.stringify(v))
const sample='燕麦白帆布，焦糖色提手，车线细密，可收纳手账、钥匙、耳机。用于早上通勤。'
function setup(){
 const plan=ref(null),saved=ref(null),current=ref('demo'),job=ref(null),index=ref(0),tab=ref('script')
 const notice=ref(''),modal=ref(''),health=ref({}),movies=ref([]),error=ref('')
 const facts=ref(sample),draft=ref(),asking=ref(false),player=ref(),picker=ref(),playing=ref(false),muted=ref(false),time=ref(0)
 const busy=computed(()=>['queued','running'].includes(job.value?.state))
 const still=ref(''),showDraft=ref(false),previewError=ref(''),cached=ref(true)
 const total=computed(()=>plan.value.shots.reduce((n,s)=>n+s.seconds,0))
 const valid=computed(()=>plan.value.name.trim()&&plan.value.brand.trim()&&plan.value.shots.every(s=>s.caption.trim()))
 const dirty=computed(()=>JSON.stringify(plan.value)!==JSON.stringify(saved.value))
 const states={ready:'已生成',failed:'生成失败',queued:'排队中',running:'生成中'}
 let poster=false,demo,timer,poll,uploadIndex=0,requestKey='',last='',revision=0
 watch([plan,index,busy],(_,__,onCancel)=>{
  still.value=''
  previewError.value=''
  showDraft.value=dirty.value&&!busy.value&&!!valid.value&&total.value===15
  if(!showDraft.value)return
  player.value?.pause()
  let ended=false
  const timer=setTimeout(async()=>{
    try{
      const picture=await api('preview/'+index.value,plan.value)
      if(!ended)still.value='data:image/jpeg;base64,'+picture.jpeg
    }catch{if(!ended)previewError.value='暂时无法预览，请核对素材或引擎状态'}
  },300)
  onCancel(()=>{ended=true;clearTimeout(timer)})
 },{deep:true})
 function switchView(){
   player.value.pause()
   showDraft.value=!showDraft.value
 }
 function say(msg){clearTimeout(timer);notice.value=msg;timer=setTimeout(()=>notice.value='',4000)}
 function cache(){
  if(!plan.value)return
  try{localStorage.setItem('sj:edit',JSON.stringify({plan:plan.value,current:current.value,facts:facts.value,
       id:busy.value?job.value.id:null}));cached.value=true}catch{cached.value=false;say('浏览器未允许保存草稿')}
 }
 watch([plan,current,job,facts],cache,{deep:true})
 async function status(){try{health.value=await api('health')}catch{health.value={ready:false}}}
 async function load(){
  error.value=''
  try{
   demo=await api('demo')
   let data
   try{data=JSON.parse(localStorage.getItem('sj:edit'))}catch{}
   let old
   if(data?.current&&data.current!=='demo')try{old=await api('movies/'+data.current)}catch{data=null}
   current.value=old?.state==='ready'?old.id:'demo'
   saved.value=clone(current.value==='demo'?demo:old.plan)
   plan.value=clone(data?.plan||saved.value)
   facts.value=data?.facts??sample
   if(data?.id){job.value={id:data.id,progress:0,state:'queued'};pollJob(data.id)}
  }catch(e){error.value='无法加载项目，请确认本地服务已启动。'}
 }
 function reset(){
  revision++; draft.value=null;job.value=null;index.value=0
  plan.value=clone(demo);saved.value=clone(demo);current.value='demo'
  tab.value='script';facts.value=sample;modal.value='';if(player.value){player.value.pause();initMovie()}
 }
 function replace(i){if(!busy.value){uploadIndex=i;picker.value.click()}}
 async function upload(e){
  const file=e.target.files[0],i=uploadIndex; e.target.value=''
  if(!file)return
  const orig=plan.value
  try{
   if(file.size>10*1024*1024)throw new Error('图片超过 10 MB')
   const data=new FormData();data.append('file',file)
   const result=await api('images',data)
   if(orig!==plan.value||busy.value)return
   plan.value.shots[i].asset=result.asset;index.value=i
   draft.value=null;revision++;if(facts.value===sample)facts.value=''
   say('图片已更新，生成视频后可预览')
  }catch(e){say(e.message)}
 }
 function openAI(){modal.value='ai';status()}
 async function write(){
  const id=revision;asking.value=true;draft.value=null
  try{const result=await api('copy',{name:plan.value.name,facts:facts.value})
   if(id===revision)draft.value=result
  }catch(e){say(e.message)}finally{asking.value=false}
 }
 function adopt(){
  if(busy.value)return
  draft.value.shots.forEach((s,i)=>Object.assign(plan.value.shots[i],s))
  tab.value='script';modal.value='';draft.value=null;say('文案已应用，可逐镜调整')
 }
 watch([facts,()=>plan.value?.name],()=>{revision++;draft.value=null})
 async function pollJob(id){
  clearTimeout(poll)
  try{
   const m=await api('movies/'+id)
   if(job.value?.id!==id)return
   job.value=m
   if(m.state==='ready'){current.value=id;saved.value=clone(m.plan);plan.value=clone(m.plan);index.value=0;say('视频已生成，可以播放或下载');return}
   if(m.state==='failed'){say('生成失败，已保留分镜。请检查引擎后重新生成');return}
  }catch{say('连接中断，正在恢复进度')}
  poll=setTimeout(()=>pollJob(id),1100)
 }
 async function submit(){
  if(busy.value||!valid.value||total.value!==15)return
  player.value.pause();job.value={state:'queued',progress:0}
  const fingerprint=JSON.stringify(plan.value)
  if(!requestKey||last!==fingerprint){requestKey=crypto.randomUUID();last=fingerprint}
  try{
   const m=await api('movies',plan.value,requestKey)
   requestKey='';job.value=m;pollJob(m.id)
  }catch(e){job.value=null;say(e.message)}
 }
 async function history(){try{movies.value=await api('movies');modal.value='history'}catch(e){say(e.message)}}
 function restore(m){
  if(m.flow){modal.value='';c.lookup=m.flow;c.go('flows');return}
  if(c.view!=='studio')c.home()

  revision++;draft.value=null;modal.value='';plan.value=clone(m.plan);job.value=m;tab.value='script';facts.value='';index.value=0
  if(m.state==='ready'){current.value=m.id;saved.value=clone(m.plan);if(player.value){player.value.pause();initMovie()}}
  if(busy.value)pollJob(m.id)
 }
 function toggle(){
  if(!player.value.paused)player.value.pause()
  else {
   if(poster)player.value.currentTime=0
   poster=false
   player.value.play().catch(()=>say('播放器加载失败，请重新打开作品'))
  }
 }
 function initMovie(){if(!player.value)return;poster=true;time.value=0;playing.value=false;player.value.muted=muted.value;player.value.currentTime=.88}
 function choose(i){index.value=i;if(dirty.value&&still.value){player.value.pause();showDraft.value=true}if(!busy.value&&!dirty.value){poster=false;player.value.pause();player.value.currentTime=.92+saved.value.shots.slice(0,i).reduce((n,s)=>n+s.seconds,0)}}
 function tick(){
  time.value=poster?0:player.value.currentTime
  if(!dirty.value&&playing.value){
   let t=time.value;index.value=3
   for(const [i,s] of saved.value.shots.entries()){t-=s.seconds;if(t<0){index.value=i;break}}
  }
 }
 function seek(e){poster=false;player.value.currentTime=Number(e.target.value)}
 function mute(){player.value.muted=muted.value=!muted.value}
 function fullscreen(){player.value.requestFullscreen?.()||player.value.webkitEnterFullscreen?.()}
 onMounted(()=>{load();status();setInterval(status,30000);window.addEventListener('keydown',e=>{if(e.key==='Escape')modal.value=''})})
 const c=useCenter(api,say,modal,busy)
 const lab=useSocial(say,c)
 const prod=useProduction(api,c,lab,say)
 const phaseNo=computed(()=>({running:2,missing:1,review:3,approved:c.r?.movie?.state==='ready'?5:4}[c.r?.state]??0))
 const cover=pid=>{
   const sku=new Set(c.skus.filter(s=>s.product===pid).map(s=>s.id))
   const pics=c.media.filter(m=>sku.has(m.sku)&&m.usable)
   return (pics.find(m=>m.angle==='主图')||pics[0])?.asset
 }
 const choice=i=>c.r.result.choices[i]
 const hit=i=>choice(i).options.find(o=>o.asset===c.editing.shots[i].asset)
 const eventName=a=>({submit:'提交成片',reject:'复核退回',accept:'复核通过',resubmit:'重提',register:'登记发布',collect:'登记实收',start:'创建任务',refresh:'更新资料',approve:'确认分镜',approved:'通过',missing:'等待补图',review:'等待确认',cancel:'取消',cancelled:'已取消',retry:'重试',rewrite:'退回重写'}[a]|| (a.endsWith('created')?'新建记录':'修改记录'))
 return {prod,lab,s:lab.s,c,refLab:c.reference,analysis:c.reference.r,phaseNo,cover,choice,hit,eventName,still,previewError,showDraft,switchView,cached,plan,saved,current,job,index,tab,notice,modal,health,movies,error,facts,draft,asking,player,picker,playing,muted,time,busy,total,valid,dirty,states,
 load,reset,replace,upload,openAI,write,adopt,submit,history,restore,toggle,initMovie,choose,tick,seek,mute,fullscreen}
}
export function boot(render){
 createApp({render,setup,components:{Package,Search,Workflow,Boxes,Clapperboard,History,FolderOpen,ChevronRight,Pencil,RotateCcw,Film,PanelsTopLeft,
 SlidersHorizontal,Sparkles,ImagePlus,Minus,Plus,RefreshCw,Clock3,Music2,ArrowLeft,MonitorPlay,
 Play,Pause,Volume2,VolumeX,Maximize,Download,CheckCircle2,X,Loader}}).mount('#app')
}
