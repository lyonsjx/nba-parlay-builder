/* Deterministic, build-host-only packaging. Original source remains authoritative. */
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const esbuild=require('esbuild');
const root=path.resolve(__dirname,'../..'),web=path.join(root,'web');
const hash=value=>crypto.createHash('sha256').update(value).digest('hex');
async function build(){
 const html=fs.readFileSync(path.join(web,'index.html'),'utf8');
 const scripts=[...html.matchAll(/<script\b[^>]*>[\s\S]*?<\/script>/g)].map(m=>m[0]);
 if(scripts.some(s=>!/^<script type="module"(?: src="\/[\w.-]+")?>/.test(s)))throw Error('Review new script attributes before bundling');
 const styles=[...html.matchAll(/<link rel="stylesheet" href="\/[\w.-]+\.css">/g)].map(m=>m[0]);
 const head=['performance-client.mjs','release-version.mjs','data-quality.js'];
 const inline={};let code=head.map(p=>`import './${p}';`).join('\n');
 scripts.forEach((tag,i)=>{
  const src=tag.match(/ src="\/([^"]+)"/);
  if(src)code+=`\nimport './${src[1]}';`;
  else {inline['inline:'+i]=tag.slice(tag.indexOf('>')+1,-9);code+=`\nimport 'inline:${i}';`;}
 });
 const result=await esbuild.build({
  absWorkingDir:web,stdin:{contents:code,resolveDir:web,sourcefile:'startup-entry.js'},
  bundle:true,splitting:true,format:'esm',platform:'browser',target:['chrome110','safari16','firefox115'],
  write:false,metafile:true,outdir:path.join(web,'virtual-output'),entryNames:'startup-entry',chunkNames:'startup-[name]-[hash]',
  treeShaking:false,keepNames:true,legalComments:'inline',
  plugins:[{name:'inline-page-scripts',setup(b){
   b.onResolve({filter:/^inline:/},a=>({path:a.path,namespace:'page-inline'}));
   b.onLoad({filter:/.*/,namespace:'page-inline'},a=>({contents:inline[a.path],loader:'js',resolveDir:web}));
  }}]
 });
 const inputs={'index.html':hash(html)},files={};
 for(const input of Object.keys(result.metafile.inputs)){
  if(input==='startup-entry.js'||input.startsWith('page-inline:'))continue;
  const absolute=path.resolve(web,input);
  if(!absolute.startsWith(web+path.sep))throw Error('Build input outside web root');
  inputs[input]=hash(fs.readFileSync(absolute));
 }
 for(const output of result.outputFiles)files[path.basename(output.path)]=output.text;
 files['startup-style.css']=styles.map(tag=>{
  const file=tag.match(/href="\/([^"]+)"/)[1],source=fs.readFileSync(path.join(web,file),'utf8');
  if(/@import\b|@charset\b/.test(source))throw Error('Review CSS import/charset before concatenating');
  inputs[file]=hash(source);return `/* ${file} */\n${source}\n`;
 }).join('\n');
 const record={schema:1,builder:'esbuild '+esbuild.version,page:'index.html',head,scripts,styles,
  inputs:Object.fromEntries(Object.entries(inputs).sort()),files:Object.fromEntries(Object.entries(files).sort())};
 const target=path.join(web,'startup-assets.json'),raw=JSON.stringify(record,null,2)+'\n';
 if(process.argv.includes('--check')){
  if(!fs.existsSync(target)||fs.readFileSync(target,'utf8')!==raw)throw Error('Startup assets are stale: run node tools/frontend/build.cjs');
 }else fs.writeFileSync(target,raw);
 console.log(JSON.stringify({mode:process.argv.includes('--check')?'verified':'built',inputs:Object.keys(inputs).length,files:Object.keys(files),bytes:Buffer.byteLength(raw)}));
}
build().catch(e=>{console.error(e.message);process.exitCode=1;});
