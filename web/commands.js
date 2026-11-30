// Dialogs for repository operations. Form values are passed as JSON to the local server.
function optionList(items, initial) {
  return items.map(item => {
    const [value, label] = Array.isArray(item) ? item : [item, item];
    return '<option value="' + esc(value) + '" ' + (value === initial ? 'selected' : '') + '>' + esc(label) + '</option>';
  }).join('');
}
function selectField(id, label, items, initial) {
  return '<label>' + esc(label) + '<select id="' + id + '" required>' + optionList(items, initial) + '</select></label>';
}
function textField(id, label, value = '', required = true) {
  return '<label>' + esc(label) + '<input class="form-input" id="' + id + '" value="' + esc(value) + '" ' + (required ? 'required' : '') + '></label>';
}
function checkField(id, label, on = false) {
  return '<label class="check"><input type="checkbox" id="' + id + '" ' + (on ? 'checked' : '') + '>' + esc(label) + '</label>';
}
const info = message => '<p>' + esc(message) + '</p>';
const valueOf = id => document.getElementById(id).value;
const checked = id => document.getElementById(id).checked;
const localHeads = () => s.refs.filter(r => r.group === 'heads').map(r => r.name);
function operations(title, entries, initial) {
  const available = entries.filter(item => item.show !== false);
  if (!available.length) {
    notice(L('사용할 수 있는 항목이 없습니다.'));
    return;
  }
  let chosen;
  dialog(title, selectField('operation', L('작업'), available.map(e => [e.id, e.label]), initial) + '<div id="op-fields"></div>', L('실행'), () => chosen.run());
  const paint = () => {
    chosen = available.find(item => item.id === valueOf('operation'));
    $('#op-fields').innerHTML = chosen.form();
    $('#confirm').textContent = chosen.button || chosen.label;
    if (chosen.bind) chosen.bind();
  };
  $('#operation').onchange = paint;
  paint();
}
function bindDirectoryPicker() {
  const input = $('#repo-path');
  const list = $('#repo-path-options');
  let timer, generation = 0, active = -1;
  function close() {
    clearTimeout(timer);
    generation++;
    active = -1;
    list.hidden = true;
    list.replaceChildren();
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
  }
  function suggest() {
    close();
    const request = generation, path = input.value;
    timer = setTimeout(async () => {
      let paths;
      try {
        paths = await api('directories', {path, profile: $('#repo-environment')?.value || 'default'});
      } catch {
        return; // A typed path can still be submitted.
      }
      if (request !== generation || document.activeElement !== input || !paths.length) return;
      paths.forEach((value, index) => {
        const option = document.createElement('li');
        option.id = 'directory-option-' + index;
        option.setAttribute('role', 'option');
        option.setAttribute('aria-selected', 'false');
        option.dataset.path = value;
        option.textContent = value.slice(path.lastIndexOf('/') + 1);
        list.append(option);
      });
      list.hidden = false;
      input.setAttribute('aria-expanded', 'true');
    }, 120);
  }
  function choose(option) {
    input.value = option.dataset.path;
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
    suggest();
  }
  input.oninput = input.onfocus = suggest;
  function environmentHint() {
    const profile = environmentData.profiles.find(p => p.id === valueOf('repo-environment'));
    const platform = environmentPlatform(profile);
    $('#repo-environment-hint').textContent = T('{platform}의 Git으로 처리합니다. {example}', {platform, example: platform === 'Windows' ? L('예: C:/projects/my-app') : L('예: /home/사용자/projects/my-app')});
    input.placeholder = platform === 'Windows' ? 'C:/projects/my-app' : '~/projects/my-app';
  }
  if ($('#repo-environment')) { $('#repo-environment').onchange = () => { input.value = ''; close(); environmentHint(); input.focus(); }; environmentHint(); }
  if ($('#repo-add-environment')) $('#repo-add-environment').onclick = addEnvironmentFromRepository;
  input.onblur = close;
  list.onmousedown = event => event.preventDefault(); // Keep the text caret in the field.
  list.onclick = event => {
    const option = event.target.closest('[role="option"]');
    if (option) choose(option);
  };
  input.onkeydown = event => {
    if (event.isComposing) return;
    if (event.key === 'Escape' && !list.hidden) {
      event.preventDefault();
      event.stopPropagation();
      close();
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (list.hidden) { suggest(); return; }
      const options = list.children;
      if (active >= 0) options[active].setAttribute('aria-selected', 'false');
      if (event.key === 'ArrowDown') active = (active + 1) % options.length;
      else active = active <= 0 ? options.length - 1 : active - 1;
      const option = options[active];
      option.setAttribute('aria-selected', 'true');
      input.setAttribute('aria-activedescendant', option.id);
      option.scrollIntoView({block: 'nearest'});
    } else if (event.key === 'Enter' && active >= 0) {
      event.preventDefault();
      choose(list.children[active]);
    }
  };
}
async function repositoryDialog(resume = null) {
  try { await loadEnvironments(); } catch (error) { notice(error.message); return; }
  const path = () => '<div class="repository-environment">' + selectField('repo-environment', L('이 저장소에서 사용할 환경'), environmentOptions(), resume?.profile || s?.environment || 'default') + L('<button id="repo-add-environment" type="button">＋ 실행 환경 추가</button></div><p id="repo-environment-hint" class="environment-help"></p><div><label for="repo-path">저장소 경로 (선택한 환경 기준)</label>') +
    '<input class="form-input" id="repo-path" role="combobox" aria-expanded="false" ' +
    'aria-autocomplete="list" aria-controls="repo-path-options" autocomplete="off" spellcheck="false" required>' +
    L('<ul id="repo-path-options" role="listbox" aria-label="추천 폴더" hidden></ul></div>');
  const enter = async mode => {
    const input = {
      mode,
      profile: valueOf('repo-environment'),
      path: valueOf('repo-path')
    };
    if (mode === 'clone') input.url = valueOf('repo-url');
    if (mode === 'init') input.name = valueOf('initial');
    const next = await api(mode === 'open' ? 'open' : 'new', input);
    repos = await api('repos');
    await refresh(next);
  };
  operations(L('저장소'), [{
    id: 'open',
    label: L('기존 저장소 열기'),
    form: () => recentList() + path(),
    bind: bindDirectoryPicker,
    run: () => enter('open')
  }, {
    id: 'clone',
    label: L('원격 저장소 클론'),
    form: () => textField('repo-url', L('원격 주소')) + path(),
    bind: bindDirectoryPicker,
    run: () => enter('clone')
  }, {
    id: 'init',
    label: L('빈 저장소 만들기'),
    form: () => path() + textField('initial', L('첫 브랜치'), 'main'),
    bind: bindDirectoryPicker,
    run: () => enter('init')
  }], resume?.mode);
  if (resume) {
    $('#repo-path').value = resume.path || '';
    if ($('#repo-url')) $('#repo-url').value = resume.url || '';
    if ($('#initial')) $('#initial').value = resume.name || 'main';
  }
  $('#repo-path').focus();
}
function fetchDialog() {
  dialog(L('페치'), L('<label>원격 저장소<select id="fetch-remote">') + optionList([['', L('모든 원격')], ...s.remotes]) + '</select></label>' + checkField('fetch-prune', L('리모트에서 제거된 브랜치 정리하기')) + checkField('fetch-tags', L('모든 태그 가져오기')), L('페치'), () => mutation('fetch', {
    remote: valueOf('fetch-remote'),
    prune: checked('fetch-prune'),
    tags: checked('fetch-tags')
  }));
}
async function branchSwitchDialog(name) {
  if (name === s.branch) return notice(L('이미 현재 브랜치입니다.'));
  const expectedRepo = repo;
  const plan = await api('switch-plan', {name});
  if (repo !== expectedRepo) return;
  const files = plan.files.map(file => '<li><code>' + esc(file.path) + '</code></li>').join('');
  dialog(L('브랜치 변경 확인'), info(T("작업 복사본을 브랜치 '{name}'로 이동하시겠습니까?", {name})) +
    info(L('일반 전환은 Git이 유지할 수 있는 변경 내용을 가져갑니다. 충돌하면 전환을 중단합니다.')) +
    checkField('branch-clean', L('청소 (수정·스테이징·새 파일 변경 버리기)')) +
    L('<div id="branch-clean-warning" class="clean-warning" hidden><strong>이 변경은 되돌릴 수 없습니다.</strong><p>아래 변경 파일을 버립니다. 무시된 파일과 별도 Git 저장소는 보존합니다.</p>') + (files ? '<ul>' + files + '</ul>' : L('<p>현재 변경된 파일은 없습니다.</p>')) + '</div>', L('확인'), () => {
      if (repo !== expectedRepo) throw new Error(L('저장소가 바뀌었습니다. 다시 확인하세요.'));
      return mutation('switch', {name, clean: checked('branch-clean'), expectedHead: plan.head, expectedBranch: plan.branch, planStamp: plan.stamp});
    });
  $('#branch-clean').onchange = () => $('#branch-clean-warning').hidden = !checked('branch-clean');
}
function branchDialog() {
  const heads = localHeads(),
    others = heads.filter(n => n !== s.branch);
  const upstream = s.refs.filter(r => r.group === 'remotes').map(r => r.name);
  const pick = (names = others) => selectField('manage-name', L('브랜치'), names);
  const newName = () => textField('new-name', L('새 브랜치 이름'));
  const selectedCommit = rev && rev !== s.head ? [[rev, L('선택한 커밋 · ') + rev.slice(0, 9)]] : [];
  operations(L('브랜치'), [{
    id: 'create',
    label: L('브랜치 만들기'),
    form: () => newName() + selectField('start-rev', L('시작점'), [[s.head, L('현재 HEAD')], ...selectedCommit]) + checkField('checkout', L('생성 후 체크아웃'), true),
    run: () => mutation('branch', {
      name: valueOf('new-name'),
      rev: valueOf('start-rev'),
      checkout: checked('checkout')
    })
  }, {
    id: 'switch',
    label: L('체크아웃'),
    show: !!others.length,
    form: () => pick(),
    run: () => mutation('switch', {
      name: valueOf('manage-name')
    })
  }, {
    id: 'rename',
    label: L('이름 변경'),
    form: () => pick(heads) + newName(),
    run: () => mutation('branch_rename', {
      name: valueOf('manage-name'),
      new: valueOf('new-name')
    })
  }, {
    id: 'delete',
    label: L('로컬 브랜치 삭제'),
    show: !!others.length,
    form: () => pick() + info(L('Git이 병합 여부를 확인한 후 로컬 브랜치를 삭제합니다.')),
    run: () => mutation('branch_delete', {
      name: valueOf('manage-name')
    })
  }, {
    id: 'track',
    label: L('원격 브랜치 추적'),
    show: !!upstream.length,
    form: () => selectField('upstream', L('원격 브랜치'), upstream) + newName(),
    run: () => mutation('track', {
      upstream: valueOf('upstream'),
      name: valueOf('new-name')
    })
  }, {
    id: 'rebase',
    label: L('현재 브랜치 리베이스'),
    show: !!others.length && !!s.branch,
    form: () => pick() + info(T('{branch}의 커밋을 선택한 브랜치 위에 다시 적용합니다.', {branch: s.branch})),
    run: () => mutation('rebase', {
      name: valueOf('manage-name')
    })
  }]);
}
function tagDialog() {
  const tags = s.refs.filter(r => r.group === 'tags').map(r => r.name);
  const pick = () => selectField('tag-name', L('태그'), tags);
  operations(L('태그'), [{
    id: 'create',
    label: L('태그 만들기'),
    form: () => textField('tag-name', L('태그 이름')) + info(L('대상 커밋 · ') + (rev || s.head).slice(0, 10)),
    run: () => mutation('tag_create', {
      name: valueOf('tag-name'),
      rev: rev || s.head
    })
  }, {
    id: 'delete',
    label: L('로컬 태그 삭제'),
    show: !!tags.length,
    form: pick,
    run: () => mutation('tag_delete', {
      name: valueOf('tag-name')
    })
  }, {
    id: 'push',
    label: L('태그 푸시'),
    show: !!tags.length && !!s.remotes.length,
    form: () => pick() + selectField('remote-name', L('원격'), s.remotes),
    run: () => mutation('tag_push', {
      name: valueOf('tag-name'),
      remote: valueOf('remote-name')
    })
  }]);
}
async function openRemoteWebsite() {
  const list = await api('remote-websites');
  if (!list.length) {
    dialog(L('원격 저장소 웹페이지'), info(L('이 원격은 로컬 경로이거나 웹 주소로 변환할 수 없습니다. 원격 설정에서 연결 주소를 확인하세요.')), L('원격 설정 열기'), remotesDialog);
    return;
  }
  const open = async row => {
    notice(L('기본 브라우저로 원격 저장소를 여는 중…'), true);
    const result = await api('action', {op: 'open_remote', remote: row.name, website: row.url});
    notice(translatedMessage(result?.message) || L('기본 브라우저로 원격 저장소를 열었습니다.'));
  };
  if (list.length === 1) return open(list[0]);
  const initial = list.findIndex(row => row.name === 'origin');
  dialog(L('원격 저장소 웹페이지 열기'), selectField('remote-website', L('열 원격 저장소'), list.map((row, i) => [String(i), row.name + ' · ' + row.url]), String(initial < 0 ? 0 : initial)), L('브라우저로 열기'), () => open(list[Number(valueOf('remote-website'))]));
}
async function remotesDialog() {
  const list = await api('urls');
  const pick = () => selectField('remote-name', L('원격'), s.remotes);
  const urls = () => list.find(r => r.name === valueOf('remote-name'));
  function paintURLs() {
    const r = urls();
    $('#url-values').innerHTML = [[L('페치 주소'), r.fetch], [L('푸시 주소'), r.push]].map(([label, values]) => values.map(v => '<label>' + label + '<input class="form-input" readonly value="' + esc(v) + '"></label>').join('')).join('');
  }
  operations(L('원격 설정'), [{
    id: 'view',
    label: L('주소 보기'),
    show: !!list.length,
    form: () => pick() + '<div id="url-values"></div>',
    button: L('닫기'),
    bind: () => {
      paintURLs();
      $('#remote-name').onchange = paintURLs;
    },
    run: () => {}
  }, {
    id: 'add',
    label: L('원격 추가'),
    form: () => textField('remote-name', L('이름'), list.length ? '' : 'origin') + textField('url', L('주소')),
    run: () => mutation('remote_add', {
      name: valueOf('remote-name'),
      url: valueOf('url')
    })
  }, {
    id: 'edit',
    label: L('주소 수정'),
    show: !!list.length,
    form: () => pick() + selectField('url-type', L('수정할 주소'), [['fetch', L('페치')], ['push', L('푸시')]]) + textField('url', L('새 주소')),
    bind: () => {
      const fill = () => $('#url').value = urls()[valueOf('url-type')][0];
      fill();
      $('#remote-name').onchange = fill;
      $('#url-type').onchange = fill;
    },
    run: () => mutation('remote_edit', {
      name: valueOf('remote-name'),
      url: valueOf('url'),
      pushUrl: valueOf('url-type') === 'push'
    })
  }, {
    id: 'remove',
    label: L('원격 연결 제거'),
    show: !!list.length,
    form: () => pick() + info(L('이 저장소의 원격 설정과 해당 원격 추적 브랜치를 정리합니다.')),
    run: () => mutation('remote_remove', {
      name: valueOf('remote-name')
    })
  }]);
}
function stashDialog(index) {
  const item = s.stashes[index];
  const choose = op => mutation(op, {
    id: item.id,
    index
  });
  operations(L('스태시 · ') + item.title, [{
    id: 'preview',
    label: T('스태시 미리보기'),
    form: () => info(T('변경 파일과 diff를 확인합니다.')),
    run: async () => {
      const result = await api('stash-preview', {id:item.id});
      dialog(T('스태시 미리보기'), '<pre>'+esc(result.files.join('\n'))+'</pre>'+patchHtml(result.patch),T('닫기'),()=>{});
    }
  }, {
    id: 'apply',
    label: L('적용'),
    form: () => info(L('인덱스와 작업 트리에 적용하고 보관본을 유지합니다.')),
    run: () => choose('apply_stash')
  }, {
    id: 'pop',
    label: L('적용 후 제거 (pop)'),
    form: () => info(L('적용에 성공하면 목록에서 제거합니다.')),
    run: () => choose('stash_pop')
  }, {
    id: 'drop',
    label: L('보관본 삭제'),
    form: () => info(L('선택한 스태시를 적용하지 않고 삭제합니다.')),
    run: () => choose('stash_drop')
  }]);
}
function flowDialog() {
  const heads = localHeads();
  const match = /^(feature|release|hotfix)\/(.+)$/.exec(s.branch);
  const finish = match && s.flow;
  const settings = {
    id: 'init',
    label: L('운영·개발 브랜치 설정'),
    form: () => selectField('production', L('운영 브랜치'), heads, s.flow?.[0] || ['main', 'master'].find(x => heads.includes(x)) || s.branch) + textField('development', L('개발 브랜치 (없으면 생성)'), s.flow?.[1] || (heads.includes('dev') ? 'dev' : 'develop')),
    run: () => mutation('flow_init', {
      production: valueOf('production'),
      development: valueOf('development')
    })
  };
  operations('Git Flow', [{
    id: 'start',
    label: L('작업 시작'),
    show: !!s.flow,
    form: () => selectField('flow-kind', L('유형'), ['feature', 'release', 'hotfix']) + textField('flow-name', L('이름 (접두사 제외)')) + info(L('feature·release는 개발 브랜치에서, hotfix는 운영 브랜치에서 시작합니다.')),
    run: () => mutation('flow_start', {
      kind: valueOf('flow-kind'),
      name: valueOf('flow-name')
    })
  }, {
    id: 'finish',
    label: L('현재 작업 종료'),
    show: !!finish,
    form: () => info(T('{name}를 {targets}에 병합하고 작업 브랜치를 삭제합니다.', {name: s.branch, targets: match[1] === 'feature' ? s.flow[1] : s.flow.join(' / ')})) + (match[1] === 'feature' ? '' : textField('version-tag', L('버전 태그'), match[2])),
    run: () => mutation('flow_finish', {
      kind: match[1],
      name: match[2],
      tag: $('#version-tag')?.value
    })
  }, settings], finish ? 'finish' : s.flow ? 'start' : 'init');
}
async function linesDialog() {
  const f = selected;
  if (!f) return;
  const data = await api('lines', {
    path: f.path,
    kind: f.kind
  });
  if (!data.lines.length) {
    notice(L('선택할 텍스트 변경이 없습니다. 파일 단위로 처리하세요.'));
    return;
  }
  const reverse = f.kind === 'index';
  const rows = data.lines.map(l => '<label class="pick-line ' + (l.side === '+' ? 'added' : 'removed') + '"><input type="checkbox" value="' + l.id + '"><code>' + esc(l.side + ' ' + l.number + '  ' + l.text) + '</code></label>').join('');
  dialog(reverse ? L('선택 줄 스테이징 해제') : L('선택 줄 스테이징'), info(f.path + (reverse ? L(' · 인덱스 → HEAD') : L(' · 인덱스 → 작업 트리'))) + '<div class="line-list">' + rows + '</div>', L('선택 줄 적용'), async () => {
    const lines = Array.from(document.querySelectorAll('.pick-line input:checked'), x => Number(x.value));
    await api('lines-apply', {
      path: f.path,
      kind: f.kind,
      stamp: data.stamp,
      lines
    });
    await refresh();
    notice(L('선택한 줄을 적용했습니다.'));
  });
  $('#confirm').disabled = true;
  $('.line-list').onchange = () => $('#confirm').disabled = !document.querySelector('.pick-line input:checked');
}
async function conflictDialog() {
  const path = selected.path,
    c = await api('conflict', {
      path
    });
  const choices = [['ours', L('현재 쪽 채택') + (c.ours ? '' : L(' (삭제)'))], ['theirs', L('상대 쪽 채택') + (c.theirs ? '' : L(' (삭제)'))]];
  if (c.editable) choices.unshift(['edit', L('직접 편집')]);
  dialog(L('충돌 해결'), info(path) + selectField('resolution', L('해결 방법'), choices) + (c.editable ? L('<label id="resolution-label">저장할 내용<textarea id="resolution-text" rows="10"></textarea></label>') : ''), L('해결하고 스테이징'), async () => {
    await api('resolve', {
      path,
      stamp: c.stamp,
      choice: valueOf('resolution'),
      text: $('#resolution-text')?.value
    });
    await refresh();
    notice(L('해결 내용을 스테이징했습니다.'));
  });
  if (c.editable) {
    $('#resolution-text').value = c.text;
    $('#resolution').onchange = () => $('#resolution-label').hidden = valueOf('resolution') !== 'edit';
  }
}
