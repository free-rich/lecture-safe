const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const els=new Map();
function el(){return {value:'',textContent:'',disabled:false,dataset:{},style:{},setAttribute(){},set innerHTML(v){this._h=v},get innerHTML(){return this._h||''},insertBefore(){},prepend(){}}}
const posts=[];
const context={
 document:{currentScript:{src:'http://x/queue-control-ui.js?token=t'},getElementById:id=>{if(!els.has(id))els.set(id,el());return els.get(id)},createElement:()=>el(),querySelectorAll:()=>[],body:el()},
 fetch:async(url,opt)=>{if(opt&&opt.method==='POST')posts.push([url,JSON.parse(opt.body)]);return {ok:true,json:async()=>({summary:{files:0,outputs:0,auto_merges:0,midnight:0,review_merges:0,singles:0},review:[],auto:[]})}},
 setInterval(){},localStorage:{_d:{},getItem(k){return this._d[k]??null},setItem(k,v){this._d[k]=v}},URL,Error,JSON,Number,String,Object,Promise,Map};
vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(__dirname,'../queue-control-ui.js'),'utf8'),context);
(async()=>{
 const g=id=>context.document.getElementById(id);
 g('qcCsv').value='/Volumes/F/plan.csv';
 g('qcMap').value='H:\\ => /Volumes/H/\n\n F:\\  ->  /Volumes/F/ \nD:\\강의→/Volumes/D/강의/';
 await g('qcPreview').onclick();
 const body=posts.find(p=>p[0]==='/plan/preview')[1];
 assert.deepEqual(body.path_map,[['H:\\','/Volumes/H/'],['F:\\','/Volumes/F/'],['D:\\강의','/Volumes/D/강의/']]);
 assert.equal(context.localStorage.getItem('lsPathMap'),g('qcMap').value);
 // empty mapping sends an empty list; bad line shows an error and sends nothing
 posts.length=0;g('qcMap').value='';await g('qcPreview').onclick();assert.deepEqual(posts[0][1].path_map,[]);
 posts.length=0;g('qcMap').value='H:\\ /Volumes/H/';await g('qcPreview').onclick();
 assert.equal(posts.length,0);assert.ok(g('qcErr').textContent.includes('1번째 줄'));
 console.log('PASS: path mapping lines parse (=>, ->, →), blank lines ignored, saved locally, bad lines block the request.');
})().catch(e=>{console.error(e);process.exitCode=1});
