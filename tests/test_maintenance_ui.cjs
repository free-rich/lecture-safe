const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const elements=new Map();
function element(){return {disabled:false,textContent:'',before(){},append(){},set innerHTML(value){elements.set('freshStart',element());elements.set('maintenanceNotice',element())}}}
elements.set('clearPending',element());elements.set('error',element());
let accepted=false,reloaded=0,polls=0,failure=false;const calls=[],prompts=[];
const context={document:{createElement:element,body:{append(){}}},$:id=>elements.get(id),state:{jobs:[{status:'done'},{status:'pending'}],running:false,scheduling:{active:null}},render(){},verifyLoaded:true,verifyChecks:[],lastJobs:'old',confirm:message=>(prompts.push(message),accepted),alert(){},location:{reload(){reloaded++}},async api(route,data){calls.push([route,data]);if(failure)throw Error('busy');return route==='/reset'?{reset:true}:{removed:1}},async poll(){polls++}};
vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(__dirname,'../maintenance-ui.js'),'utf8'),context);
(async()=>{
 context.render();const complete=vm.runInContext('completedButton',context),reset=elements.get('freshStart');
 assert.equal(complete.disabled,false);assert.equal(reset.disabled,false);
 context.state.running=true;context.render();assert.equal(complete.disabled,false);assert.equal(reset.disabled,true);
 context.state.running=false;context.verifyChecks=[{status:'running'}];context.render();assert.equal(reset.disabled,true);
 context.verifyChecks=[];context.verifyLoaded=false;context.render();assert.equal(reset.disabled,true);
 await complete.onclick();await reset.onclick();assert.equal(calls.length,0);assert.equal(reloaded,0);
 accepted=true;await complete.onclick();assert.equal(calls[0][0],'/clear-completed');assert.equal(polls,1);assert.equal(reloaded,0);
 await reset.onclick();assert.equal(calls[1][0],'/reset');assert.equal(calls[1][1].confirmed,true);assert.equal(reloaded,1);
 failure=true;await reset.onclick();assert.equal(reloaded,1);assert.equal(elements.get('maintenanceNotice').textContent,'busy');
 assert.ok(prompts.every(p=>p.includes('원본')&&p.includes('결과')));
 console.log('PASS: cancelled prompts never send requests; active work/rechecks block reset; completion cleanup remains available; reload only after reset success.');
})().catch(e=>{console.error(e);process.exitCode=1});
