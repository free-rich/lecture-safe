const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const html=fs.readFileSync(path.join(__dirname,'../dashboard.html'),'utf8');
const code=html.slice(html.indexOf('function insertNamePart('),html.indexOf('function requestNames('));
const input={value:'',selectionStart:0,selectionEnd:0,events:0,focus(){this.focused=true},setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b},setRangeText(s,a,b){this.value=this.value.slice(0,a)+s+this.value.slice(b);this.setSelectionRange(a+s.length,a+s.length)},dispatchEvent(e){assert.equal(e.type,'input');this.events++}};
const ctx=vm.createContext({$:()=>input,Event:class {constructor(type){this.type=type}}});vm.runInContext(code,ctx);
function set(value,a=value.length,b=a){input.value=value;input.setSelectionRange(a,b);input.focused=false;input.events=0}
set('강의_');ctx.insertNamePart('{name}');assert.equal(input.value,'강의_{name}');assert.equal(input.selectionStart,9);
set('강의',0,2);ctx.insertNamePart('(',')');assert.equal(input.value,'(강의)');assert.equal(input.selectionStart,1);assert.equal(input.selectionEnd,3);
set('{name}',0,6);ctx.insertNamePart('{n}');assert.equal(input.value,'{n}');
set('앞뒤',1);ctx.insertNamePart('(',')');assert.equal(input.value,'앞()뒤');assert.equal(input.selectionStart,2);assert.equal(input.selectionEnd,2);
set('제목',0,2);ctx.insertNamePart('{{','}}');assert.equal(input.value,'{{제목}}');assert.equal(input.selectionStart,2);assert.equal(input.selectionEnd,4);
set('');ctx.insertNamePart('[',']');assert.equal(input.value,'[]');assert.equal(input.selectionStart,1);
ctx.resetNameTemplate();assert.equal(input.value,'{name}');assert.equal(input.selectionStart,6);assert(input.focused);assert.equal(input.events,2);
assert(!/pattern=/.test(html.match(/<input id="nameTemplate"[^>]*>/)[0]));
console.log('8 PASS: tokens, replacing selection, paired wrapping, caret, literal braces, focus, input event and unrestricted text field');
