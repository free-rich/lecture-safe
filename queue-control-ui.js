(()=>{
const token=document.currentScript?new URL(document.currentScript.src).searchParams.get('token'):'';
const $=(id)=>document.getElementById(id);
const esc=(s)=>String(s??'').replace(/[&<>"]/g,(c)=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function post(path,data){const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Token':token},body:JSON.stringify(data||{})});const x=await r.json();if(!r.ok)throw new Error(x.error||'요청 실패');return x}
const box=document.createElement('section');box.id='queueControl';box.setAttribute('aria-label','전체 압축 제어');
box.style.cssText='border:1px solid #4a5568;border-radius:10px;padding:12px;margin:10px 0;';
box.innerHTML=`<h2 style="margin:0 0 8px;font-size:17px">전체 압축 제어</h2>
<div id="qcState" role="status" style="margin-bottom:8px"></div><div id="qcErr" role="alert" style="color:#e5484d;margin-bottom:8px"></div>
<div style="display:flex;gap:8px;flex-wrap:wrap">
<button id="qcFreeze">지금 일시정지</button><button id="qcAfter">현재 파일까지만 하고 멈춤</button><button id="qcResume">재개</button>
<a href="/live?token=${token}" target="_blank" rel="noopener" style="align-self:center">진행 현황 대시보드 열기</a></div>
<details style="margin-top:8px"><summary>녹화 프로그램이 켜지면 자동 일시정지</summary>
<p style="margin:6px 0">실행 파일 이름을 쉼표로 적으세요. 예: obs64.exe, OBS (Mac은 OBS). 프로그램이 꺼지면 자동으로 재개됩니다.</p>
<input id="qcWatch" style="width:60%" placeholder="obs64.exe"> <button id="qcWatchSave">저장</button></details>
<details style="margin-top:8px"><summary>PC·Mac 진행률 공유</summary>
<p style="margin:6px 0">두 컴퓨터가 함께 보는 공유 폴더에 이 컴퓨터의 진행률을 5초마다 기록합니다. 영상은 올라가지 않습니다.</p>
<input id="qcDevice" size="8" placeholder="PC 또는 Mac"> <input id="qcDir" style="width:55%" placeholder="공유 폴더 경로 (예: F:\\강의보관\\_진행현황)"> <button id="qcPickDir" type="button">폴더 선택</button> <button id="qcShare">저장</button> <span id="qcShareMsg"></span></details>
<details id="qcPlan" style="margin-top:8px"><summary>변환 계획 CSV에서 병합 자동 계획</summary>
<p style="margin:6px 0">애매한 경우만 아래에 사람 확인 대상으로 나옵니다. 나머지 이어지는 녹화(자정 넘김 포함)는 자동 승인 병합으로 저장됩니다.</p>
<input id="qcCsv" style="width:70%" placeholder="2_변환대상_영상.csv 경로"> 
<select id="qcPlanDevice"><option value="pc">PC (NVENC)</option><option value="mac">Mac (VideoToolbox)</option></select>
<input id="qcBatches" size="8" placeholder="배치 1,2"> <button id="qcPreview">미리보기</button> <label><input type="checkbox" id="qcRun"> 저장 후 바로 시작</label> <button id="qcImport" disabled>스케줄로 저장</button>
<div style="margin-top:6px"><label for="qcMap">경로 매핑 — 이 컴퓨터에서 보이는 경로로 바꿉니다. 한 줄에 하나씩 <code>CSV 경로 =&gt; 이 컴퓨터 경로</code></label><br>
<textarea id="qcMap" rows="3" style="width:70%" placeholder="H:\\ => /Volumes/H/&#10;F:\\ => /Volumes/F/"></textarea>
<div><small>원본경로와 출력폴더 모두에 적용됩니다. 비워 두면 CSV의 경로를 그대로 씁니다. 입력한 내용은 이 브라우저/창에 기억됩니다.</small></div></div>
<div id="qcPlanOut" style="margin-top:8px"></div></details>`;
const anchor=$('runtimeMode');(anchor&&anchor.parentNode?anchor.parentNode.insertBefore(box,anchor.nextSibling):document.body.prepend(box));
const say=(e)=>{$('qcErr').textContent=e?(e.message||String(e)):''};
async function run(fn){try{say(null);await fn();refresh()}catch(e){say(e)}}
$('qcFreeze').onclick=()=>run(()=>post('/queue/pause',{mode:'suspend',reason:'사용자 일시정지'}));
$('qcAfter').onclick=()=>run(()=>post('/queue/pause',{mode:'after_file',reason:'현재 파일 후 정지'}));
$('qcResume').onclick=()=>run(()=>post('/queue/resume'));
$('qcWatchSave').onclick=()=>run(()=>post('/queue/watch',{apps:$('qcWatch').value.split(',').map((s)=>s.trim()).filter(Boolean)}));
$('qcPickDir').onclick=()=>run(async()=>{const folder=await chooseLocalFolder($('qcDir').value||'');if(folder)$('qcDir').value=folder});
$('qcShare').onclick=()=>run(async()=>{const r=await post('/progress/config',{device:$('qcDevice').value.trim(),dir:$('qcDir').value.trim()});$('qcShareMsg').textContent='저장됨: '+r.device});
try{$('qcMap').value=localStorage.getItem('lsPathMap')||''}catch(e){}
function parseMap(){const out=[];$('qcMap').value.split('\n').forEach((line,i)=>{const t=line.trim();if(!t)return;const m=t.split(/\s*(?:=>|->|→)\s*/);
 if(m.length!==2||!m[0]||!m[1])throw new Error('경로 매핑 '+(i+1)+'번째 줄 형식이 틀립니다. 예: H:\\ => /Volumes/H/');out.push([m[0],m[1]])});
 try{localStorage.setItem('lsPathMap',$('qcMap').value)}catch(e){}return out}
let planRows=[];
function planBody(extra){const b=$('qcBatches').value.split(',').map((x)=>parseInt(x,10)).filter(Number.isFinite);return Object.assign({csv:$('qcCsv').value.trim(),device:$('qcPlanDevice').value,batches:b.length?b:null,path_map:parseMap()},extra||{})}
function decisions(){const d={};document.querySelectorAll('#qcPlanOut input[data-key]').forEach((c)=>{const r=planRows.find((x)=>x.key===c.dataset.key);if(!r)return;if(r.status==='auto'&&!c.checked)d[r.key]='split';if(r.status==='review'&&c.checked)d[r.key]='merge'});return d}
function drawPlan(){const q=($('qcFilter')?$('qcFilter').value:'').trim().toLowerCase();
 const rows=planRows.filter((r)=>!q||(r.lecture+' '+r.category+' '+r.names.join(' ')).toLowerCase().includes(q));
 const d=decisions();const merged=planRows.filter((r)=>(r.status==='auto'&&d[r.key]!=='split')||(r.status==='review'&&d[r.key]==='merge')).length;
 $('qcCount').textContent=`병합 ${merged}건 / 전체 병합 후보 ${planRows.length}건`;
 $('qcRows').innerHTML=rows.map((r)=>`<tr><td><input type="checkbox" data-key="${esc(r.key)}" ${r.checked?'checked':''} aria-label="병합"></td><td>${esc(r.category)}<br>${esc(r.lecture)}<br><small>${esc(r.start||'')}${r.midnight?' · 자정 넘김':''}</small></td><td>${esc(r.names.join(', '))}${r.files>r.names.length?' 외 '+(r.files-r.names.length)+'개':''}</td><td>${r.status==='review'?'<b>확인 필요</b> · ':''}${esc(r.text)}</td></tr>`).join('')}
$('qcPreview').onclick=()=>run(async()=>{const r=await post('/plan/preview',planBody());const s=r.summary;
 planRows=[...r.review.map((x)=>Object.assign(x,{checked:false})),...r.auto.map((x)=>Object.assign(x,{checked:true}))];
 $('qcImport').disabled=false;
 $('qcPlanOut').innerHTML=`<div>파일 ${s.files}개 → 결과 ${s.outputs}개 · 자동 병합 ${s.auto_merges}건(자정 넘김 ${s.midnight}) · <b>확인 필요 ${s.review_merges}건</b> · 개별 ${s.singles}건 · 변환 없이 복사 ${s.low_copy||0}건</div>
 <div style="margin:6px 0">날짜가 같아도 합치면 안 되는 것은 체크를 해제하세요. 확인 필요 항목은 체크해야 병합합니다. <span id="qcCount"></span></div>
 <input id="qcFilter" placeholder="강의·파일 이름으로 찾기" style="width:50%"> <button id="qcAllOff">보이는 항목 모두 해제</button> <button id="qcAllOn">보이는 항목 모두 체크</button>
 <div style="max-height:420px;overflow:auto;margin-top:6px"><table style="width:100%"><tr><th>병합</th><th>강의</th><th>파일</th><th>이유</th></tr><tbody id="qcRows"></tbody></table></div>`;
 $('qcFilter').oninput=drawPlan;
 const setAll=(v)=>{const q=$('qcFilter').value.trim().toLowerCase();document.querySelectorAll('#qcRows input[data-key]').forEach((c)=>{c.checked=v});drawKeep()};
 function drawKeep(){document.querySelectorAll('#qcRows input[data-key]').forEach((c)=>{const r=planRows.find((x)=>x.key===c.dataset.key);if(r)r.checked=c.checked});drawPlan()}
 $('qcAllOff').onclick=()=>setAll(false);$('qcAllOn').onclick=()=>setAll(true);
 $('qcRows').onchange=(e)=>{const r=planRows.find((x)=>x.key===e.target.dataset.key);if(r){r.checked=e.target.checked;drawPlan()}};
 drawPlan()});
$('qcImport').onclick=()=>run(async()=>{const d={};planRows.forEach((r)=>{if(r.status==='auto'&&!r.checked)d[r.key]='split';if(r.status==='review'&&r.checked)d[r.key]='merge'});
 const r=await post('/plan/import',planBody({decisions:d,run_now:!!$('qcRun').checked}));$('qcPlanOut').innerHTML=`저장 완료: 스케줄 ${r.schedules.length}개 · 그룹 ${r.groups}개 (승인한 병합 ${r.approved_merges}, 확인 대기 ${r.review_merges}, 개별 파일 ${r.single_files}). 아래 스케줄 목록에서 시작하세요.`;$('qcImport').disabled=true});
async function refresh(){try{const s=await (await fetch('/state',{headers:{'X-Token':token}})).json();const q=s.queue_control||{};
 $('qcState').textContent=q.hold?(q.frozen?'일시정지됨 — 인코더가 멈춰 있습니다. ':'현재 파일까지만 처리하고 새 작업을 시작하지 않습니다. ')+(q.hold_reason||''):'정상 진행 중 (활성 작업 '+(q.active||[]).length+'개)';
 $('qcFreeze').disabled=q.hold&&q.frozen;$('qcResume').disabled=!q.hold;
 if(document.activeElement!==$('qcWatch'))$('qcWatch').value=(q.watch_apps||[]).join(', ')}catch(e){}}
refresh();setInterval(refresh,3000);
})();
