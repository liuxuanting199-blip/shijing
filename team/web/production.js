import {reactive,computed,watch} from 'vue'
import './production.css'

export function useProduction(api,c,lab,say){
 const z=reactive({series:'',episode:'',flows:[],rows:[],selected:'',ledger:[],busy:false,error:'',note:'',channel:'',post:'',amount:'',receipt:'',broken:false})
 const active=computed(()=>z.rows.find(r=>r.id===z.selected))
 const titles={review:'待复核',rejected:'已退回',accepted:'可交付',recorded:'已登记'}
 const pending=computed(()=>z.rows.filter(r=>r.stage==='review').length)
 const income=computed(()=>z.rows.reduce((a,r)=>a+(r.paid||0),0))
 const money=n=>'¥'+(n/100).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2})
 async function guard(fn){
   if(z.busy)return
   z.busy=true;z.error=''
   try{await fn()}catch(e){z.error=e.message}finally{z.busy=false}
 }
 async function select(id){
   z.selected=id;z.note='';z.amount='';z.channel='';z.post='';z.receipt='';z.broken=false;z.ledger=[]
   if(id&&c.team.kind==='owner')z.ledger=await api('releases/'+id+'/ledger')
 }
 async function load(){
   const [rows,flows]=await Promise.all([api('releases'),api('flows')])
   z.rows=rows;z.flows=flows
   if(c.view==='releases')await select(active.value?.id||rows[0]?.id||'')
 }
 watch(()=>c.view,v=>{if(v==='releases'||v==='desk')guard(load)})
 function catalog(){
    c.go('catalog')
 }
 function show(id){c.lookup=id;c.go('flows')}
 watch(()=>c.r?.id,()=>{z.series='';z.episode='' })
 function submit(){
   guard(async()=>{
    const reply=await api('releases',{movie:c.r.movie.id,series:z.series,episode:Number(z.episode)})
    z.selected=reply.id
    c.go('releases')
   })
 }
 function change(action){
   const r=active.value
   guard(async()=>{
    const body={rev:r.rev,action,note:z.note,channel:z.channel,post:z.post,receipt:z.receipt}
    if(action==='collect'){
      if(!/^\d{1,8}(\.\d{1,2})?$/.test(z.amount.trim()))throw Error('请输入最多两位小数的正数金额。')
      body.cents=Math.round(Number(z.amount)*100)
    }
    await api('releases/'+r.id,body)
    await load()
    say('操作已记录')
   })
 }
 function redo(){
   guard(async()=>{
      const row=await api('flows/'+active.value.flow)
      const sku=c.skus.find(v=>v.id===row.sku)
      if(!sku)throw Error('请先刷新商品资料')
      c.pick(sku.product,sku.id)
      c.brief=(active.value.memo+'。'+row.command.brief).slice(0,200)
      if(!c.live)throw Error('商品或规格已停用')
      c.begin(row.command.timing)
   })
 }
 function fromSocial(){
   if(!lab.s.project||!c.live)return
   const p=lab.s.project
   c.brief=('创意参考，须以当前规格为准。'+p.pages.map(v=>v.title).join(' / ')).slice(0,200)
   const times=p.pages.map(v=>v.seconds)
   const use=times.length===4&&lab.total===15&&times.every(v=>v>=2&&v<=9)
   c.begin(use?times:null)
 }
 return reactive({z,active,titles,pending,income,money,refresh:()=>guard(load),pick:id=>guard(()=>select(id)),catalog,show,submit,change,redo,fromSocial})
}
