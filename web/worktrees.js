// Worktree operations run in the repository's selected Windows/WSL environment.
let worktreeRepo = '', worktreeRows = [];
async function openWorktreeManager() {
  worktreeRepo = repo;
  await loadWorktrees();
  $('#worktrees-dialog').showModal();
}
async function loadWorktrees() {
  worktreeRows = await api('worktrees', {repo: worktreeRepo});
  $('#worktrees-location').textContent = environmentRepoPath(worktreeRepo);
  $('#worktrees-list').innerHTML = worktreeRows.map((row, index) => {
    const restricted = row.main || row.current || row.bare;
    const labels = [row.main ? T('기본 워크트리') : '', row.current ? T('현재 탭') : '', row.locked ? T('잠김') : '', row.missing ? T('폴더 없음') : '', row.dirty ? T('변경 파일 {count}개', {count:row.dirty}) : row.dirty === 0 ? T('변경 없음') : '', row.progress, row.problem, row.ignored?.length ? T('Git 무시 파일') + ': ' + row.ignored.slice(0,5).join(', ') : ''].filter(Boolean);
    const button = (action, label, disabled=false) => '<button type="button" data-wt="'+action+'" data-wt-index="'+index+'" '+(disabled?'disabled':'')+'>'+esc(label)+'</button>';
    return '<article class="worktree-row"><strong>'+esc(row.branch || T('분리된 HEAD'))+'</strong><code>'+esc(row.path)+'</code><small>'+esc(labels.join(' · '))+'</small><div>'+button('open',T('열기'),row.missing || row.bare)+button('move',T('이동'),restricted || row.locked || row.missing || !!row.problem || !!row.progress)+button(row.locked?'unlock':'lock',row.locked?T('잠금 해제'):T('잠금'),restricted)+button('repair',T('경로 복구'),!row.missing || restricted)+button('remove',row.missing?T('연결 정리'):T('삭제'),restricted || row.locked || !!row.ignored?.length || !!row.dirty || !!row.problem || !!row.progress)+'</div></article>';
  }).join('');
}
async function worktreeCreate(reference=null) {
  const expected = repo, rows = await api('worktrees');
  const occupied = new Set(rows.map(row=>row.branch).filter(Boolean));
  const available = localHeads().filter(name=>!occupied.has(name));
  const path = () => textField('wt-path',T('새 워크트리 폴더')) + info(T('현재 저장소와 같은 실행 환경의 새 폴더 경로를 입력하세요.'));
  const start = reference?.id || rev || s.head;
  const run = async mode => {
    if (repo !== expected) throw Error(T('저장소가 바뀌었습니다. 다시 확인하세요.'));
    const result = await api('worktree-action', {action:'add', mode, path:valueOf('wt-path'), branch:valueOf('wt-branch'), base:mode==='new'?valueOf('wt-base'):undefined});
    const profile = s.environment;
    const opened = await api('open', {path:result.result.path, profile});
    repos = await api('repos'); await loadRecent(); await refresh(opened);
    notice(T('워크트리를 만들고 새 탭으로 열었습니다.'));
  };
  $('#worktrees-dialog').close();
  operations(T('워크트리 만들기'), [
    {id:'new',label:T('새 브랜치로 만들기'), form:()=>path()+textField('wt-branch',T('새 브랜치 이름'))+selectField('wt-base',T('시작점'), [[start,reference?.name || start.slice(0,9)],...(s.head!==start?[[s.head,T('현재 HEAD')]]:[])]),run:()=>run('new')},
    {id:'existing',label:T('기존 브랜치로 만들기'),show:!!available.length,form:()=>path()+selectField('wt-branch',T('브랜치'),available,reference?.name),run:()=>run('existing')}
  ]);
}
async function runWorktreeAction(row, action, extra={}) {
  const response = await api('worktree-action', {repo:worktreeRepo,action,path:row.path,stamp:row.stamp,...extra});
  repos=response.repos; recentRepos=response.recent;
  if (response.old && response.new && drafts.has(response.old)) {
    drafts.set(response.new,drafts.get(response.old)); drafts.delete(response.old);
  }
  await refresh(worktreeRepo);
  await loadWorktrees();
  if (!$('#worktrees-dialog').open) $('#worktrees-dialog').showModal();
}
$('#worktrees-close').onclick = () => $('#worktrees-dialog').close();
$('#worktrees-refresh').onclick = () => exclusive(loadWorktrees);
$('#worktrees-add').onclick = () => exclusive(()=>worktreeCreate());
$('#worktrees-list').onclick = event => {
  const button=event.target.closest('[data-wt]'); if (!button || busy) return;
  const row=worktreeRows[Number(button.dataset.wtIndex)], action=button.dataset.wt;
  if (action==='open') return exclusive(async()=>{
    const profile=environmentRepoId(worktreeRepo);
    const opened=await api('open',{profile,path:row.path});
    repos=await api('repos'); await loadRecent(); $('#worktrees-dialog').close(); await refresh(opened);
  });
  if (action==='lock' || action==='unlock') return exclusive(()=>runWorktreeAction(row,action));
  $('#worktrees-dialog').close();
  if (action==='repair') {
    dialog(T('경로 복구'),info(row.path)+textField('wt-destination',T('옮긴 워크트리 폴더')),T('경로 복구'),()=>runWorktreeAction(row,action,{destination:valueOf('wt-destination')}));
  } else if (action==='move') {
    dialog(T('워크트리 이동'),info(row.path)+textField('wt-destination',T('새 워크트리 폴더'))+info(T('열린 탭과 경로 기록도 새 위치로 바뀝니다.')),T('이동'),()=>runWorktreeAction(row,action,{destination:valueOf('wt-destination')}));
  } else {
    dialog(T('워크트리 삭제'),info(row.path)+info(T('워크트리 폴더와 안의 파일을 삭제합니다. 브랜치는 유지합니다.'))+checkField('wt-confirm',T('이 경로의 워크트리를 삭제합니다.')),T('삭제'),()=>runWorktreeAction(row,action,{confirm:checked('wt-confirm')}));
    $('#confirm').disabled=true;
    $('#wt-confirm').onchange=()=>$('#confirm').disabled=!checked('wt-confirm');
  }
};
