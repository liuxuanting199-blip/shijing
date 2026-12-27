import fs from 'node:fs'
import {compile} from '@vue/compiler-dom'
import {build} from 'esbuild'
const read=name=>fs.readFileSync(name,'utf8')
const dir='../src/main/resources/static'
fs.mkdirSync(dir,{recursive:true})
import {aura} from './aura.mjs'
fs.writeFileSync(dir+'/aura.svg',aura())
const center=read('center.html').replace('<!-- team-review -->',read('judge.html')).replace('<!-- team-route -->',read('route.html'))
const {code}=compile(read('team.html').replace('<!-- board -->',read('board.html')).replace('<!-- center -->',center+read('production.html')+read('reference.html')+read('social.html')).replace('<!-- payouts -->',read('payouts.html')),{mode:'module',hoistStatic:true})
fs.writeFileSync(dir+'/index.html',read('index.html').replaceAll('/studio.','/team.').replace('电商短视频工作台','电商内容生产 Agent 工作台 · 团队版'))
await build({stdin:{contents:code+'\nimport {boot} from "./team.js";boot(render)',resolveDir:process.cwd()},external:['/cover.jpg','/aura.svg'],bundle:true,minify:true,outfile:dir+'/team.js',target:'es2020',
 define:{__VUE_OPTIONS_API__:'true',__VUE_PROD_DEVTOOLS__:'false',__VUE_PROD_HYDRATION_MISMATCH_DETAILS__:'false','process.env.NODE_ENV':'"production"'}})
