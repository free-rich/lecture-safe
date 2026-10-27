// History actions never remove recording/output media.
const completedButton=document.createElement('button');
completedButton.id='clearCompleted';completedButton.textContent='완료 작업 모두 지우기';
completedButton.onclick=async()=>{
  const count=(state.jobs||[]).filter(j=>j.status==='done').length;
  if(!count||!confirm(`완료 작업 ${count}개를 대기열에서 지울까요?\n원본·결과 파일, 완료 제외 이력과 스케줄 등록 이력은 유지됩니다.`))return;
  try{const result=await api('/clear-completed',{});lastJobs='';await poll();$('maintenanceNotice').textContent=`완료 작업 ${result.removed}개를 대기열에서 지웠습니다. 영상 파일은 유지했습니다.`}catch(e){$('maintenanceNotice').textContent=e.message}
};
$('clearPending').before(completedButton);
const resetSection=document.createElement('section');
resetSection.innerHTML='<h2>새로 시작</h2><p>대기열·그룹·스케줄·재검사·완료 제외 이력·누적 시간·캐시·앱 로그를 비우고 설정 화면을 처음 상태로 돌립니다. 원본 영상과 결과 영상은 삭제하지 않습니다.</p><p>현재 작업·분석·재검사가 끝난 뒤 사용할 수 있습니다. 초기화하면 이전 완료 파일도 다시 등록할 수 있습니다.</p><button id="freshStart">이전 기록 비우고 새로 시작</button><p id="maintenanceNotice" role="status" aria-live="polite"></p>';
document.body.append(resetSection);
$('freshStart').onclick=async()=>{
  if(!confirm('앱의 모든 이전 기록을 비우고 새로 시작할까요?\n대기 작업, 그룹, 스케줄, 검사·완료 이력, 누적 시간과 캐시가 사라집니다.\n원본 영상과 결과 영상은 보존합니다. 이 작업은 되돌릴 수 없습니다.'))return;
  try{const result=await api('/reset',{confirmed:true});if(result.cleanup_warnings?.length)alert('초기화는 완료했습니다.\n'+result.cleanup_warnings.join('\n'));location.reload()}catch(e){$('maintenanceNotice').textContent=e.message}
};
const renderBeforeMaintenance=render;
render=function(){
  renderBeforeMaintenance();
  completedButton.disabled=!(state.jobs||[]).some(j=>j.status==='done');
  $('freshStart').disabled=!!(state.running||state.scheduling?.active||state.tail_batch?.status==='running'||state.nvidia_check?.status==='checking'||Object.values(state.encoder_checks||{}).some(c=>c.status==='checking')||!verifyLoaded||verifyChecks.some(c=>['pending','running'].includes(c.status)));
};
completedButton.disabled=true;$('freshStart').disabled=true;
