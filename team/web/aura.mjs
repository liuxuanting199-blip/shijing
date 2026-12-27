// Static vector ornament, projected elliptical sections of a twisted loop.
const pt=x=>x.toFixed(2)
export function aura(){
 const tau=Math.PI*2,steps=192
 let sections=[]
 for(let i=0;i<steps;i++){
  const t=tau*i/steps
  const x=322+192*Math.cos(t)+32*Math.sin(2*t+.6)
  const y=182+93*Math.sin(t)-63*Math.cos(t)-31*Math.sin(t*2+.1)
  const rx=92+28*Math.sin(2*t+.4)
  const ry=31+18*Math.sin(3*t-.5)
  const angle=64+105*Math.sin(t-.7)+t*180/Math.PI
  const z=90*Math.sin(t+.4)+32*Math.sin(3*t)
  sections.push([z,`<g transform="translate(${pt(x)} ${pt(y)}) rotate(${pt(angle)})"><rect x="-${pt(rx)}" y="-${pt(ry)}" rx="${pt(ry*.79)}" width="${pt(rx*2)}" height="${pt(ry*2)}" fill="url(#glass)" stroke="url(#shine)" stroke-width="1.4"/></g>`])
 }
 return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360"><defs>
 <linearGradient id="glass" x2="1" y2=".22"><stop stop-color="#fff" stop-opacity=".78"/><stop offset=".08" stop-color="#b2caff" stop-opacity=".56"/><stop offset=".3" stop-color="#877bfe" stop-opacity=".28"/><stop offset=".62" stop-color="#6150ed" stop-opacity=".34"/><stop offset=".89" stop-color="#c69efe" stop-opacity=".65"/><stop offset="1" stop-color="#ffe4dd" stop-opacity=".8"/></linearGradient>
 <linearGradient id="shine" x2=".8" y2="1"><stop stop-color="#ffffff"/><stop offset=".22" stop-color="#eefaff" stop-opacity=".9"/><stop offset=".6" stop-color="#a1a1ff" stop-opacity=".5"/><stop offset="1" stop-color="white"/></linearGradient>
 </defs>${sections.sort(([a],[b])=>a-b).map(([,v])=>v).join('')}</svg>`
}
