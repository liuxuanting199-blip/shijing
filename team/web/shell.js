import {ref,reactive,computed,onMounted,onUnmounted,nextTick,watch} from 'vue'
import {House, LayoutGrid, Clapperboard, ScanLine, Layers, CirclePlay, CircleHelp, ArrowUpRight, ArrowRight, CircleDollarSign, Gem, Eye, EyeOff, Menu, PanelLeft, Command, BookOpen, Video, Image, ChevronDown, WandSparkles, FolderOpen, UserRound, LockKeyhole, ShieldCheck, PlusCircle, FileVideo, Compass, MonitorPlay, Settings2, Aperture, ListChecks, AlignLeft, Library, MoveUpRight} from 'lucide-vue-next'
export const shellIcons={House,LayoutGrid,Clapperboard,ScanLine,Layers,CirclePlay,CircleHelp,ArrowUpRight,ArrowRight,CircleDollarSign,Gem,Eye,EyeOff,Menu,PanelLeft,Command,BookOpen,Video,ImageIcon:Image,ChevronDown,WandSparkles,FolderOpen,UserRound,LockKeyhole,ShieldCheck,PlusCircle,FileVideo,Compass,MonitorPlay,Settings2,Aperture,ListChecks,AlignLeft,Library,MoveUpRight}
export function useShell({c,prod,lab,owner,admin,actor,jump,page,reload}){
 const nav=[
   ['desk','工作台','House',!admin,'工作空间'],['board','制片看板','LayoutGrid',!admin],['catalog','商品资产','Boxes',!admin],
   ['social','视频图文','PanelsTopLeft',c.editable&&!admin],['reference','参考拆解','ScanLine',c.editable&&!admin],
   ['flows','创作与审核','Clapperboard',!admin],['releases','成片复核','CirclePlay',!admin],
   ['wallet',admin?'运营后台':'套餐与积分','Wallet',true,admin?'运营管理':'管理'],
   ['cash',admin?'提现审核':'收益结算','CircleDollarSign',owner||admin],['members','团队','Users',owner],
 ].filter(x=>x[3])
 const here=computed(()=>nav.find(x=>x[0]===page.value)?.[1]||'账号设置')
 const mobile=ref(false),layer=ref(''),query=ref(''),filter=ref('all'),compact=ref(false)
 const items=computed(()=>{
   const jobs=prod.z.flows.map(v=>({key:v.id,title:v.brief,icon:'Clapperboard',meta:c.skuLabel(v.sku)+'  ·  '+v.author,status:c.labels[v.state],state:v.state,date:c.format(v.changed),open:()=>prod.show(v.id)}))
   const files=lab.s.items.map(x=>({key:x.id,title:x.name,icon:x.kind==='video'?'FileVideo':'Layers',meta:(x.kind==='video'?'视频':'图文')+'  ·  '+x.ratio+'  ·  '+x.count+(x.kind==='video'?' 镜':' 页'),status:'可编辑',state:'draft',date:'V'+x.rev,open:()=>social('library',x.id)}))
   return {all:[...jobs.slice(0,3),...files.slice(0,2),...jobs.slice(3),...files.slice(2)],jobs,files}
 })
 const filtered=computed(()=>items.value[filter.value].slice(0,5))
 let trigger
 function show(type){
   if(!layer.value)trigger=document.activeElement
   mobile.value=false
   query.value=''
   layer.value=type
   nextTick(()=>document.querySelector(type==='search'?'.studioOverlay input':'.studioOverlay .dismiss')?.focus())
 }
 function go(v){layer.value=''; mobile.value=false;jump(v)}
 function social(tab,id){
   if(lab.s.busy)return
   if(lab.dirty&&!confirm('放弃尚未保存的修改并继续？'))return
   lab.s.project=null
   lab.tab(tab)
   go('social')
   if(id)lab.open(id)
 }
 const results=computed(()=>{
   let pages=nav.map(([k,title,icon])=>({title,icon,meta:'导航',open:()=>go(k)}))
   const goods=c.products.map(p=>{
     const variants=c.skus.filter(x=>x.product===p.id)
     const term=query.value.trim().toLowerCase()
     const match=variants.find(x=>x.code.toLowerCase()===term) ||
       variants.find(x=>term&&[x.code,x.color,x.spec].join(' ').toLowerCase().includes(term))
     return {title:p.brand+' · '+p.name,icon:'Package',
       meta:match?[match.code,match.color,match.spec].join(' · '):variants.map(x=>x.code).join(' · '),
       open:()=>{c.query='';c.pick(p.id,match?.id);go('catalog')}}
   })
   return [...pages,...goods,...items.value.all].filter(x=>(x.title+' '+x.meta).toLowerCase().includes(query.value.toLowerCase().trim())).slice(0,30)
 })
 function openItem(item){if(item){layer.value='';item.open()}}
 function onKey(e){
   if(e.key==='Tab'&&layer.value){
     const focusable=document.querySelectorAll('.studioOverlay :is(button,input,video):not(:disabled)')
     const first=focusable[0],last=focusable[focusable.length-1]
     if(first&&document.activeElement===(e.shiftKey?first:last)){
       e.preventDefault();(e.shiftKey?last:first).focus()
     }
   }
   if(e.key==='Escape'){mobile.value=false;layer.value=''}
   if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!document.querySelector('.backdrop,.boardDrawer')&&page.value!=='social'){
     e.preventDefault();show('search')
   }
 }
 watch(layer,v=>{if(!v)trigger?.focus({preventScroll:true})})
 watch(page,()=>{mobile.value=false;layer.value='';window.scrollTo(0,0)})
 onMounted(()=>{
   window.addEventListener('keydown',onKey)
   if(!admin&&['board','account','cash','members','wallet'].includes(page.value))c.loadCatalog()
   if(!admin&&page.value!=='desk'&&page.value!=='releases')prod.refresh()
 })
 onUnmounted(()=>window.removeEventListener('keydown',onKey))
 return reactive({nav,mobile,layer,here,compact,filter,filtered,items,query,results,show,go,social,openItem,
  toggle:()=>{if(window.matchMedia('(max-width: 900px)').matches)mobile.value=!mobile.value;else compact.value=!compact.value},
  refresh:()=>{reload();prod.refresh();c.loadCatalog()},initial:actor.username.slice(0,1).toUpperCase()})
}
