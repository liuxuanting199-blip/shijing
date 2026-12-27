import {reactive, computed} from 'vue'

export function useReference(api, center, angles, images, sku, begin) {
  const r=reactive({matches:{},name:'', report:null, busy:false, vision:false, error:'', timing:[]})
  const total=computed(()=>r.timing.reduce((a,b)=>a+b,0))
  const instructions=[
    '在真实使用环境中展示商品，开场交代需求。',
    '拍清局部纹理或结构，避免滤镜改变颜色。',
    '用连续动作演示已核实的用途，保留关键过程。',
    '完整展示本规格外观，留出字幕和收尾空间。'
  ]
  const checklist=computed(()=>angles.map((angle,i)=>{
    const candidates=images.value.filter(m=>m.usable&&m.angle===angle)
    return {angle,seconds:r.timing[i],count:candidates.length,asset:r.matches[i]?.asset||candidates[0]?.asset,
      shoot:instructions[i],framing:r.report?.direction?.tips[i]||''}
  }))
  async function analyze(file){
    if(r.busy)return
    Object.assign(r,{matches:{},error:'',report:null,timing:[],busy:true,name:file?.name||'通勤包 · 内置参考片'})
    try {
      if(!file){
        const response=await fetch('/api/video/demo')
        if(!response.ok)throw new Error('内置样片读取失败')
        file=await response.blob()
      }
      if(file.size>10485760)throw new Error('请先将参考片压缩至 10 MB 以内。')
      const form=new FormData()
      form.append('file',file,'reference.mp4')
      const report=await api('reference?vision='+r.vision,form)
      r.report=report
      r.timing=[...report.seconds]
    }catch(e){r.error=e.message}
    finally{r.busy=false}
  }
  function choose(id){
    const item=center.skus.find(s=>s.id===id)
    if(item){r.matches={};center.pid=item.product;center.sid=id;center.filter=center.rights='全部'}
  }
  async function match(i){
    const id=sku.value.id
    r.busy=true;r.error=''
    try{
      const best=await api('match',{sku:id,angle:angles[i],query:checklist.value[i].framing+' '+instructions[i]})
      if(sku.value.id===id)r.matches[i]=best
    }catch(e){r.error=e.message}finally{r.busy=false}
  }
  function create(){
    if(!r.report||total.value!==15)return
    begin([...r.timing])
  }
  function download(){
    const plan={sku:sku.value.code,confirmedFacts:sku.value.facts,referenceSeconds:r.report.duration,
      estimatedCuts:r.report.cuts,shots:checklist.value.map(({asset,...item})=>item)}
    const url=URL.createObjectURL(new Blob([JSON.stringify(plan,null,2)],{type:'application/json'}))
    const a=document.createElement('a')
    a.download='拾镜拍摄单-'+sku.value.code+'.json'
    a.href=url
    a.click()
    setTimeout(()=>URL.revokeObjectURL(url),3000)
  }
  return reactive({match,r,analyze,choose,total,create,download,checklist})
}
