import {computed,reactive,watch,onMounted,onUnmounted,nextTick} from 'vue'
import './board.css'

const phases = {
  missing:['待补素材','商品资料',0], planning:['正在规划','生成分镜',0], review:['待确认分镜','确认分镜',1],
  pending:['待审分镜','审核分镜',1],rendering:['合成中','视频合成',2], ready:['待提交成片','提交成片',2],
  verify:['待复核成片','成片复核',3], rejected:['成片退回','修改成片',3],
  accepted:['待交付','交付作品',4],recorded:['已登记发布','发布登记',4],failed:['执行失败','查看任务',0],cancelled:['已取消','查看任务',0]
}
export function useBoard(api,page,actor,prod,say) {
 const b=reactive({rows:[],busy:false,query:'',tab:'all',who:'',error:'',asOf:0,truncated:false,
   selected:'',trace:null,problem:'',offset:0,packing:false})
 const owner=actor.kind==='owner',reviewer=actor.kind==='reviewer'
 function normalize(row){
   const id=row.delivery==='review'?'verify':row.delivery||row.stage
   const [label,action,step]=phases[id]||[id,'打开任务',0]
   const author=row.author===actor.username, canReview=(owner||reviewer)&&!author
   const mine=(['missing','review','ready','rejected'].includes(id)&&author&&!reviewer)
     || (['pending','verify'].includes(id)&&canReview) || (id==='accepted'&&(owner||author&&!reviewer))
   return {...row,idState:id,label,step,action:mine?action:row.eid?'查看版本':'查看任务',mine}
 }
 const tabs={all:'全部任务',mine:'待我处理',verify:'待审核',out:'已过审',risk:'需关注'}
 const filters={all:()=>true,mine:t=>t.mine,verify:t=>['pending','verify'].includes(t.idState),
   out:t=>['accepted','recorded'].includes(t.idState),risk:t=>['missing','rejected','failed'].includes(t.idState)||t.returned}
 const items=computed(()=>b.rows.filter(t=>filters[b.tab](t)&&(!b.who||t.author===b.who)
    &&[t.sku,t.product,t.brief,t.author,t.id,t.channel].join(' ').toLowerCase().includes(b.query.trim().toLowerCase())))
 const metrics=computed(()=>({
   mine:b.rows.filter(filters.mine).length, verify:b.rows.filter(filters.verify).length,
   ready:b.rows.filter(t=>t.stage==='ready').length,out:b.rows.filter(filters.out).length,
   points:b.rows.reduce((n,t)=>n+t.charge,0), risk:b.rows.filter(filters.risk).length
 }))
 const active=computed(()=>b.rows.find(t=>t.id===b.selected))
 const authors=computed(()=>[...new Set(b.rows.map(t=>t.author))])
 const edition=computed(()=>active.value?.eid?{id:active.value.eid,author:active.value.author,sku:active.value.sku,edition:active.value.edition,stage:active.value.delivery}:null)
 const canExport=r=>r&&['accepted','recorded'].includes(r.stage)&&(owner||!reviewer&&r.author===actor.username)
 function reset(){b.tab='all';b.query='';b.who='';b.offset=0}
 watch(()=>[b.who,b.query,b.tab],()=>b.offset=0)
 let tick,version=0,trigger
 async function refresh(){
   if(b.busy)return
   b.busy=true
   try{
     const result=await api('board')
     b.rows=result.rows.map(normalize);b.asOf=result.asOf;b.truncated=result.truncated;b.error=''
     if(b.offset>=items.value.length)b.offset=0
     if(b.selected&&!active.value)close()
   }catch(e){b.error=e.message}finally{b.busy=false}
 }
 async function detail(id) {
    const seq=++version
    if(!b.selected)trigger=document.activeElement
    b.selected=id;b.problem='';b.trace=null
    nextTick(()=>document.querySelector('.boardDrawer .dismiss')?.focus())
    try{
      const dto=await api('board/'+id)
      if(seq===version)b.trace=dto
    }catch(e){if(seq===version)b.problem=e.message}
 }
 function close(){version++;b.selected='';b.trace=null;trigger?.focus({preventScroll:true})}
 function goto(t){
   close()
   if(t.eid){prod.z.selected=t.eid;location.hash='releases'}
   else prod.show(t.id)
 }
 async function pack(r){
    if(!canExport(r)||b.packing)return
    b.packing=true
    try{
      const resp=await fetch('/api/handoff/'+r.id,{method:'POST',headers:{'X-Shijing':'studio'}})
      if(!resp.ok)throw Error((await resp.json().catch(()=>null))?.message||'交付包生成失败，请刷新后重试')
      const url=URL.createObjectURL(await resp.blob())
      const a=document.createElement('a')
      a.href=url;a.download='Shijing-'+r.sku+'-V'+r.edition+'.zip';a.click()
      setTimeout(()=>URL.revokeObjectURL(url),30000)
      say('已生成交付包，包含视频、镜头字幕和版本清单')
      if(active.value?.eid===r.id)detail(b.selected)
    }catch(e){say(e.message)}finally{b.packing=false}
 }
 function seek(video,index){
   if(video&&b.trace)video.currentTime=b.trace.shots.slice(0,index).reduce((time,shot)=>time+shot.seconds,0)+0.05
 }
 function key(e){
   if(!b.selected)return
   if(e.key==='Escape')close()
   if(e.key==='Tab'){
     const nodes=document.querySelectorAll('.boardDrawer :is(video,button:not(:disabled))')
     if(nodes.length&&document.activeElement===(e.shiftKey?nodes[0]:nodes[nodes.length-1])){
        e.preventDefault();(e.shiftKey?nodes[nodes.length-1]:nodes[0]).focus()
     }
   }
 }
 watch(page,v=>{
   close();clearInterval(tick)
   if(v!=='board'||actor.kind==='ops')return
   refresh()
   tick=setInterval(()=>{if(!document.hidden&&!b.selected)refresh()},15000)
 },{immediate:true})
 onMounted(()=>window.addEventListener('keydown',key))
 onUnmounted(()=>{clearInterval(tick);window.removeEventListener('keydown',key)})
 return reactive({b,items,authors,active,edition,seek,metrics,tabs,refresh,reset,detail,goto,close,pack,canExport,
   providers:{local:'本地合成',auto:'自动路由',hailuo:'海螺',wan:'通义万相',vidu:'Vidu',seedance:'Seedance',kling:'可灵'},
   events:{review:'分镜已生成',submit:'提交分镜审核',reject:'退回修改',accept:'成片通过复核',resubmit:'重新送审',register:'登记发布',collect:'登记实收',handoff:'生成交付包',ready:'成片生成',approve:'分镜通过',start:'创建任务',missing:'素材待补充',failed:'执行中断',rewrite:'申请重写',refresh:'更新资料',cancel:'取消任务',provider:'模型已受理'}})
}
