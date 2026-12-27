import fs from 'node:fs'
import { compile } from '@vue/compiler-dom'
import { build } from 'esbuild'
const markup = ['studio','production','social'].map(name=>fs.readFileSync(name+'.html','utf8')).join('\n')
const { code } = compile(markup.replace('<!-- center -->',fs.readFileSync('center.html','utf8')+fs.readFileSync('reference.html','utf8')), { mode: 'module',hoistStatic:true })
fs.mkdirSync('dist',{recursive:true})
fs.copyFileSync('index.html','dist/index.html')
await build({
 stdin: {contents:code+'\nimport { boot } from "./main.js"; boot(render)',resolveDir:process.cwd()},
 bundle:true, minify:true, outfile:'dist/studio.js',target:'es2020',
 define:{ __VUE_OPTIONS_API__:'true',__VUE_PROD_DEVTOOLS__:'false',__VUE_PROD_HYDRATION_MISMATCH_DETAILS__:'false','process.env.NODE_ENV':'"production"'}
})
