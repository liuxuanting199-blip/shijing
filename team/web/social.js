import {reactive,computed,watch,onMounted} from 'vue'
import './social.css'

export const themes=[
 ['ridge','山间来信','周末徒步，第一次出发','雾松','野外手记'],
 ['orbit','宇宙放映厅','关于月球的三个问题','星云','科学短片'],
 ['print','创意切片','把灵感变成日常练习','朱砂','设计观点'],
 ['grid','工具箱','把碎片时间用起来','蓝图','效率指南'],
 ['dusk','晚霞日记','在城市里找一个日落','晚霞','旅行记录'],
 ['lemon','柑橘季','做一杯夏日特饮','柑橘','生活方式'],
 ['ocean','深海信号','潜入海面以下','深海','知识科普'],
 ['paper','阅读简报','怎样做一页读书笔记','纸本','阅读分享']
]
const clone=v=>JSON.parse(JSON.stringify(v))
const panel=(theme,title='',body='')=>({theme,title,body,label:'拾镜  /  NOTES',position:18,size:68,align:'left',seconds:3,motion:'rise',shade:44,asset:null,ink:null,offset:0,locked:false})
async function call(op,data={}){
 const isForm=data instanceof FormData
 const res=await fetch('/api/social/'+op,{method:'POST',headers:{'X-Shijing':'studio',...isForm?{}:{'Content-Type':'application/json'}},body:isForm?data:JSON.stringify(data)})
 if(!res.ok)throw Error(({409:op==='write'?'模型返回的段数不匹配，请重试或减少段数。':'工程已在其他窗口更新，请另存副本。',413:'单份素材最大 10 MB。',429:'还有任务正在处理，请稍后重试。',503:'本机模型未就绪或输出格式有误，可关闭 AI 先排版。',422:op==='link'?'未取得公开内容。请确认链接为 HTTPS，或上传本地原片。':op==='media'?'无法解码，请使用 JPG、PNG、WebP 或 3–60 秒 MP4。':'请核对段落时长、素材起点、文件及文字长度。'})[res.status]||'请求失败，请检查拾镜服务。')
 return res.json()
}
export function useSocial(say,center){
 const s=reactive({tab:'start',kind:'video',ratio:'9:16',prompt:'',ai:true,theme:'ridge',count:4,refs:[],media:[],url:'',link:null,
   project:null,idx:0,preview:'',busy:'',error:'',note:'',structure:'',meter:null,ready:null,progress:0,items:[],templates:[],recipe:null,
   search:'',source:'',picked:'',rev:0,saved:'',previewIssue:'',loading:false,drawings:{},platform:'',refresh:0})
 const current=computed(()=>s.project?.pages[s.idx])
 const total=computed(()=>s.project?.pages.reduce((n,p)=>n+p.seconds,0)||0)
 const dirty=computed(()=>!!s.project&&JSON.stringify(s.project)!==s.saved)
 const valid=computed(()=>s.project?.name.trim()&&total.value<=60&&s.project.pages.every(p=>p.seconds>=1&&p.seconds<=12&&Number.isInteger(p.seconds)))
 const matches=computed(()=>s.templates.filter(t=>(!s.platform||s.platform===t.platform)&&[t.id,t.name,t.summary,t.useWhen].join(' ').toLowerCase().includes(s.search.trim().toLowerCase())))
 const platforms=computed(()=>[...new Set(s.templates.map(t=>t.platform))])
 async function run(title,fn){
   if(s.busy)return
   s.busy=title;s.error=''
   try{await fn()}catch(e){s.error=e.message||'未完成，请重试'}finally{s.busy=''}
 }
 function leave(){return !dirty.value||confirm('当前工程有未保存的修改。要放弃修改吗？')}
 function tab(t){
   if(s.busy||!leave())return
   s.tab=t;s.error='';s.project=null;s.ready=null;s.meter=null;s.structure='';s.note=''
   if(t==='library')list()
 }
 function mode(k){s.kind=k;s.ratio=k==='video'?'9:16':'3:4'}
 function fresh(project,id='',rev=0){
   s.picked=id;s.rev=rev;s.idx=0;s.saved=id?JSON.stringify(project):''
   s.project=project;s.tab='edit';s.ready=null;s.note='';s.refresh++
 }
 async function list(){
   try{s.items=(await call('list')).items}catch(e){s.error=e.message}
 }
 function open(id){run('读取工程',async()=>{const data=await call('read',{id});fresh(data.project,id,data.rev)})}
 async function commit(copy=false){
   const data=await call('save',{id:copy?'':s.picked,rev:copy?0:s.rev,project:s.project})
   s.picked=data.id;s.rev=data.rev;s.saved=JSON.stringify(s.project)
   await list()
 }
 function save(copy=false){run('保存工程',async()=>{await commit(copy);say('已保存在本机')})}
 function removeRef(i){if(s.refs[i]?.remote)s.link=null;s.refs.splice(i,1)}
 function invalidateLink(){s.link=null;s.refs=s.refs.filter(r=>!r.remote)}
 async function resolve(){
   invalidateLink()
   const data=await call('link',{url:s.url.trim()})
   if(data.media&&s.refs.length>=8)throw Error('最多 8 个参考素材')
   s.link=data
   if(data.media)s.refs.push({...data.media,remote:true})
 }
 function link(){run('读取公开链接',resolve)}
 async function send(file){
   if(file.size>10485760)throw Error('单个文件上限 10 MB')
   const body=new FormData()
   body.append('file',file)
   return call('media',body)
 }
 function upload(e,where){
   const files=[...e.target.files];e.target.value=''
   if(!files.length)return
   run('解码素材',async()=>{
     for(const file of files){
       if(where!=='page'&&s[where].length>=(where==='refs'?8:12))throw Error('最多 8 个参考或 12 个创作素材')
       const item=await send(file)
       if(where==='page'){current.value.asset=item.asset;current.value.offset=0}
       else s[where].push(item)
     }
     if(where==='refs'&&s.refs.length===1&&s.refs[0].cuts!==null)s.count=Math.min(12,s.refs[0].cuts.length+1)
     else if(where==='refs'&&s.refs.length>1)s.count=Math.min(12,s.refs.length)
   })
 }
 function use(t){
   s.theme=t[0]
   if(!s.prompt)s.prompt=t[2]
 }
 function choose(t){s.recipe=t;s.tab='start';mode('post')}
 function create(){
   run(s.ai?'本机模型正在分析与编排':'正在生成时间轴',async()=>{
     if(s.url.trim()&&!s.link)await resolve()
     const topic=s.prompt.trim()||s.link?.context||''
     if(!topic)throw Error('请写下你想换成的新主题。')
     const texts=topic.split(/[。！；\n]+/).filter(Boolean)
     const pages=Array.from({length:s.count},(_,i)=>{
       const p=panel(s.theme,(texts[i]||['开场','展开','细节','结尾'][i]||'段落 '+(i+1)).slice(0,40))
       if(texts[i])p.body=texts[i].slice(40,148)
       const m=s.media[i%s.media.length]
       if(m)p.asset=m.asset
       return p
     })
     const project={name:topic.slice(0,30),prompt:topic.slice(0,900),recipe:s.recipe?.id||'',source:s.url,kind:s.kind,ratio:s.ratio,music:true,pages}
     const data=await call('write',{project,ai:s.ai,refs:s.refs.map(x=>x.asset),context:s.link?.context,retime:true})
     fresh(data.project)
     s.structure=data.structure;s.meter=data.usage
     await commit()
   })
 }
 function revise(){
   run('根据修改意见重写',async()=>{
     const data=await call('write',{project:s.project,instruction:s.note})
     s.project=data.project;s.structure=data.structure;s.meter=data.usage;s.note=''
   })
 }
 function modify(op){
   const list=s.project.pages,i=s.idx
   if(op==='delete'){if(list.length===1)return;list.splice(i,1);s.idx=Math.max(0,i-1)}
   else if(op==='copy'){if(list.length>=12)return;list.splice(i+1,0,{...list[i],locked:false});s.idx++}
   else if(i+op>=0&&i+op<list.length){const [row]=list.splice(i,1);list.splice(i+op,0,row);s.idx=i+op}
 }
 let timer,version=0
 watch(()=>[s.project,s.idx,s.refresh],()=>{
    clearTimeout(timer)
    const seq=++version
    s.previewIssue=''
    if(!s.project||!valid.value){s.preview='';return}
    s.loading=true
    timer=setTimeout(async()=>{
      try{
        const r=await call('preview',{project:s.project,index:s.idx})
        if(version===seq)s.preview='data:image/jpeg;base64,'+r.image
      }catch(e){if(version===seq){s.preview='';s.previewIssue=e.message}}
      finally{if(version===seq)s.loading=false}
    },220)
 },{deep:true})
 watch(()=>s.project,()=>{s.ready=null},{deep:true})
 function output(archive){
   run(archive?'正在打包图文和工程':'正在渲染视频',async()=>{
     s.progress=0;s.ready=null
     await commit()
     const job=await call('export',{project:s.project,archive})
     for(let i=0;i<600;i++){
       await new Promise(r=>setTimeout(r,600))
       s.progress=(await call('status',{id:job.id})).progress
       if(s.progress<0)throw Error('未能导出，请检查素材起点与可用磁盘空间。')
       if(s.progress===100){s.ready={url:'/api/social/files/'+job.file,archive};return}
     }
     throw Error('等待超时，请检查本机引擎。')
   })
 }
 function restore(e){
   const file=e.target.files[0];e.target.value=''
   if(!file||!leave())return
   run('导入工程',async()=>{
     if(file.size>64000)throw Error('请选择工程包中的 project.json')
     const project=JSON.parse(await file.text())
     const {id}=await call('save',{project})
     const row=await call('read',{id})
     fresh(row.project,id,row.rev)
     await list()
   })
 }
 function legacy(){if(!s.busy&&leave()){s.project=null;s.tab='start';center.go('desk')}}
 onMounted(async()=>{
   if(!center.editable||center.team.kind==='ops')return
   await list()
   try{s.templates=(await call('recipes')).items}catch(e){s.error=e.message}
   window.addEventListener('beforeunload',e=>{if(dirty.value||s.busy){e.preventDefault();e.returnValue=''}})
 })
 return reactive({s,current,total,dirty,valid,themes,matches,platforms,tab,mode,link,upload,choose,use,create,open,save,output,modify,restore,revise,legacy,removeRef,invalidateLink})
}
