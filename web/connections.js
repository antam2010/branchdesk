// Reconnect a runtime once for all its tabs. Only state reads are resumed automatically.
let connectionData={settings:{enabled:true,interval:3,attempts:3},profiles:[]}, connectionPollBusy=false, connectionPaintKey='';
const connectionPending = new Map();
const environmentRepoId = value => value?.startsWith('bd:') ? value.split(':',3)[1] : 'default';
function connectionState(profile=environmentRepoId(repo)) { return connectionData.profiles.find(item=>item.profile===profile); }
function runtimeFailure(error,name,data) {
  const profile=error.profile;
  let state=connectionState(profile);
  if (!state) {state={profile,name:profile};connectionData.profiles.push(state);}
  state.state=connectionData.settings.enabled?'reconnecting':'offline';
  state.uncertain=state.uncertain || error.outcomeUnknown;
  state.detail=error.detail; state.attempt=0;
  if (error.outcomeUnknown || ['state','detail','diff','worktrees','locate-commit'].includes(name)) connectionPending.set(profile,true);
  paintConnections();
  setTimeout(pollConnections,0);
}
function paintConnectionButtons() {
  const state=connectionState();
  if (!state || showingHome) return;
  const offline=state.state!=='connected';
  for (const button of document.querySelectorAll('#toolbar button')) {
    if (offline || state.uncertain && !['refresh','remote','terminal','folder','worktrees','reflog'].includes(button.dataset.tool)) button.disabled=true;
  }
  if (state.uncertain) for (const button of document.querySelectorAll('#do-commit,#partial,#proceed,#abort,[data-toggle],[data-all]')) button.disabled=true;
  if (offline) for (const button of document.querySelectorAll('#main button,#nav-refs button')) button.disabled=true;
}
function paintConnections() {
  paintConnectionButtons();
  const rows=connectionData.profiles.filter(item=>item.state!=='connected' || item.uncertain);
  const key=JSON.stringify([rows,uiLanguage]);
  if (key===connectionPaintKey) return;
  connectionPaintKey=key;
  const region=$('#connection-status'); region.hidden=!rows.length;
  region.innerHTML=rows.map(item=>{
    const text=item.state==='reconnecting'?T('실행 환경 재연결 중… {attempt}/3',{attempt:Math.max(1,item.attempt||0)}):item.state==='offline'?T('실행 환경 연결이 끊겼습니다.'):T('다시 연결되었습니다.');
    return '<div class="connection-row"><div><strong>'+esc(item.name||item.profile)+' · '+esc(text)+'</strong>'+(item.uncertain?'<p>'+esc(T('이전 작업의 완료 여부를 확인하세요. 명령은 자동으로 다시 실행하지 않습니다.'))+'</p><code>'+esc([item.operation,item.path].filter(Boolean).join(' · '))+'</code>':'')+'<details><summary>'+esc(T('오류 상세'))+'</summary><pre>'+esc(item.detail||'')+'</pre></details></div><button data-reconnect="'+esc(item.profile)+'" '+(item.state==='reconnecting'?'disabled':'')+'>'+esc(T('다시 연결'))+'</button><button data-connection-settings>'+esc(T('실행 환경'))+'</button>'+(item.uncertain && item.state==='connected'?'<button data-connection-ack="'+esc(item.profile)+'">'+esc(T('작업 결과를 확인했습니다'))+'</button>':'')+(item.uncertain && item.state==='connected' && item.before?'<button data-connection-inspect="'+esc(item.profile)+'">'+esc(T('작업 결과 비교'))+'</button>':'')+'</div>';
  }).join('');
}
async function pollConnections() {
  if (connectionPollBusy) return;
  connectionPollBusy=true;
  try {
    const previous=connectionData;
    connectionData=await api('connections');
    const current=connectionState(),old=previous.profiles.find(item=>item.profile===environmentRepoId(repo));
    if (current?.state==='connected' && old?.state!=='connected') chrome();
    paintConnections();
    const profile=environmentRepoId(repo), target=connectionPending.has(profile)?repo:null;
    if (target===repo && current?.state==='connected' && !busy && !showingHome && !document.querySelector('dialog[open]')) {
      connectionPending.delete(profile);
      await exclusive(async()=>{await refresh(target);notice(T('다시 연결되었습니다.'));});
    }
  } catch { /* Keep the visible state and drafts while the app host is unavailable. */ }
  finally { connectionPollBusy=false; }
}
async function initializeConnections() {
  await pollConnections();
  $('#reconnect-enabled').checked=connectionData.settings.enabled;
  $('#reconnect-interval').value=connectionData.settings.interval;
  setInterval(pollConnections,1000);
}
$('#connection-status').onclick = event => {
  const button=event.target.closest('button'); if (!button) return;
  if (button.hasAttribute('data-connection-settings')) return openEnvironmentSettings();
  if (button.dataset.reconnect!==undefined) {
    button.disabled=true;
    api('connections',{action:'reconnect',profile:button.dataset.reconnect}).then(value=>{connectionData=value;paintConnections();}).catch(error=>notice(error.message,true));
  }
  if (button.dataset.connectionInspect !== undefined) return exclusive(async () => {
    const {before, after} = await api('connections', {action:'inspect',profile:button.dataset.connectionInspect});
    const describe = state => [state.branch || 'HEAD', state.head, state.progress, T('변경 파일 {count}개',{count:state.changed})].filter(Boolean).join(' · ');
    const remote = after.remoteUnavailable ? T('원격 상태를 확인하지 못했습니다.') : after.remoteHead ?? '';
    dialog(T('작업 결과 비교'), info(T('작업 전')+' · '+describe(before))+info(T('재연결 후')+' · '+describe(after))+(remote?info(T('원격 브랜치')+' · '+remote):''),T('닫기'),()=>{});
  });
  if (button.dataset.connectionAck!==undefined) {
    api('connections',{action:'acknowledge',profile:button.dataset.connectionAck}).then(async value=>{connectionData=value;render();paintConnections();}).catch(error=>notice(error.message,true));
  }
};
$('#reconnect-save').onclick = async () => {
  try {
    connectionData=await api('connections',{action:'configure',settings:{enabled:$('#reconnect-enabled').checked,interval:Number($('#reconnect-interval').value)}});
    notice(T('재연결 설정을 저장했습니다.'));
  } catch(error) {notice(error.message,true);}
};
