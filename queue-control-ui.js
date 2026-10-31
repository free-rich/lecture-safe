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
<input id="qcDevice" size="8" placeholder="PC 또는 Mac"> <input id="qcDir" style="width:55%" placeholder="공유 폴더 경로 (예: F:\\강의보관\\_진행현황)"> <button id="qcShare">저장</button> <span id="qcShareMsg"></span></details>
<details id="qcPlan" style="margin-top:8px"><summary>변환 계획 CSV에서 병합 자동 계획</summary>
<p style="margin:6px 0">애매한 경우만 아래에 사람 확인 대상으로 나옵니다. 나머지 이어지는 녹화(자정 넘김 포함)는 자동 승인 병합으로 저장됩니다.</p>
<input id="qcCsv" style="width:70%" placeholder="2_변환대상_영상.csv 경로"> 
<select id="qcPlanDevice"><option value="pc">PC (NVENC)</option><option value="mac">Mac (VideoToolbox)</option></select>
<input id="qcBatches" size="8" placeholder="배치 1,2"> <button id="qcPreview">미리보기</button> <button id="qcImport" disabled>스케줄로 저장</button>
<div id="qcPlanOut" style="margin-top:8px"></div></details>`;
const anchor=$('runtimeMode');(anchor&&anchor.parentNode?anchor.parentNode.insertBefore(box,anchor.nextSibling):document.body.prepend(box));
const say=(e)=>{$('qcErr').textContent=e?(e.message||String(e)):''};
async function run(fn){try{say(null);await fn();refresh()}catch(e){say(e)}}
$('qcFreeze').onclick=()=>run(()=>post('/queue/pause',{mode:'suspend',reason:'사용자 일시정지'}));
$('qcAfter').onclick=()=>run(()=>post('/queue/pause',{mode:'after_file',reason:'현재 파일 후 정지'}));
$('qcResume').onclick=()=>run(()=>post('/queue/resume'));
$('qcWatchSave').onclick=()=>run(()=>post('/queue/watch',{apps:$('qcWatch').value.split(',').map((s)=>s.trim()).filter(Boolean)}));
$('qcShare').onclick=()=>run(async()=>{const r=await post('/progress/config',{device:$('qcDevice').value.trim(),dir:$('qcDir').value.trim()});$('qcShareMsg').textContent='저장됨: '+r.device});
function planBody(){const b=$('qcBatches').value.split(',').map((s)=>parseInt(s,10)).filter(Number.isFinite);return {csv:$('qcCsv').value.trim(),device:$('qcPlanDevice').value,batches:b.length?b:null}}
$('qcPreview').onclick=()=>run(async()=>{const r=await post('/plan/preview',planBody());const s=r.summary;
 $('qcImport').disabled=false;
 $('qcPlanOut').innerHTML=`<div>파일 ${s.files}개 → 결과 ${s.outputs}개 · 자동 병합 ${s.auto_merges}건(자정 넘김 ${s.midnight}) · <b>확인 필요 ${s.review_merges}건</b> · 개별 ${s.singles}건</div>`+
 (r.review.length?`<table style="width:100%;margin-top:6px"><tr><th>강의</th><th>파일</th><th>이유</th></tr>${r.review.map((c)=>`<tr><td>${esc(c.lecture)}<br>${esc(c.start||'')}</td><td>${esc(c.names.join(', '))}${c.files>c.names.length?' 외 '+(c.files-c.names.length)+'개':''}</td><td>${esc(c.text)}</td></tr>`).join('')}</table>`:'<div>확인할 항목이 없습니다.</div>')+(r.truncated?'<div>목록이 길어 일부만 표시했습니다.</div>':'')});
$('qcImport').onclick=()=>run(async()=>{const r=await post('/plan/import',planBody());$('qcPlanOut').innerHTML=`저장 완료: 스케줄 ${r.schedules.length}개 · 그룹 ${r.groups}개 (자동 승인 병합 ${r.approved_merges}, 확인 대기 ${r.review_merges}, 개별 파일 ${r.single_files}). 아래 스케줄 목록에서 시작하세요.`;$('qcImport').disabled=true});
async function refresh(){try{const s=await (await fetch('/state',{headers:{'X-Token':token}})).json();const q=s.queue_control||{};
 $('qcState').textContent=q.hold?(q.frozen?'일시정지됨 — 인코더가 멈춰 있습니다. ':'현재 파일까지만 처리하고 새 작업을 시작하지 않습니다. ')+(q.hold_reason||''):'정상 진행 중 (활성 작업 '+(q.active||[]).length+'개)';
 $('qcFreeze').disabled=q.hold&&q.frozen;$('qcResume').disabled=!q.hold;
 if(document.activeElement!==$('qcWatch'))$('qcWatch').value=(q.watch_apps||[]).join(', ')}catch(e){}}
refresh();setInterval(refresh,3000);
})();
