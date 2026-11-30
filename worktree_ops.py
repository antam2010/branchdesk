"""Manage registered worktrees in their native OS, without force deletion."""
import hashlib
import json
import os
from pathlib import Path

from gitdesk import GitError, changes, fields, git, line, verify_commit
from workspace_ops import branch_name, existing, in_progress


def records(root):
    # NUL-delimited output prevents paths/newlines from becoming fake records.
    raw = git(root, 'worktree', 'list', '--porcelain', '-z', allowed=(0, 129))
    if not raw.startswith(b'worktree ') or b'\0' not in raw: raise GitError('워크트리 관리는 Git 2.36 이상이 필요합니다. Git을 업데이트하세요.')
    rows, item = [], {}
    for field in fields(raw) + ['']:
        if not field:
            if item: rows.append(item); item = {}
        else:
            key, _, value = field.partition(' ')
            item[key] = value if value else True
    return rows


def path_key(path):
    return os.path.normcase(str(Path(path).resolve()))


def listing(root):
    result = []
    for index, record in enumerate(records(root)):
        path = str(Path(str(record['worktree'])))
        exists = Path(path).is_dir()
        row = dict(path=path, head=record.get('HEAD', ''), branch=str(record.get('branch', '')).removeprefix('refs/heads/'),
                   main=index == 0, current=path_key(path) == path_key(root), bare='bare' in record,
                   locked='locked' in record, lockReason=record.get('locked', ''), missing=not exists,
                   prunable='prunable' in record, dirty=None, progress='', problem='')
        if exists and not row['bare']:
            try:
                row.update(dirty=len(changes(Path(path))), progress=in_progress(Path(path)),
                           ignored=fields(git(path, 'ls-files', '--others', '--ignored', '--exclude-standard', '-z')))
            except (ValueError, OSError) as error: row['problem'] = str(error)
        # Pin destructive confirmation to the registered path, branch, tip, and status.
        row['stamp'] = hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
        result.append(row)
    return result


def destination(root, raw):
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 4096 or any(ord(c)<32 for c in raw):
        raise GitError('워크트리 경로를 확인하세요.')
    path = Path(raw).expanduser()
    if not path.is_absolute(): path = root / path
    path = path.resolve()
    for record in records(root):
        other = Path(str(record['worktree'])).resolve()
        if path == other or path in other.parents or other in path.parents:
            raise GitError('기존 워크트리와 겹치지 않는 별도 폴더를 선택하세요.')
    if path.exists(): raise GitError('새 폴더 경로를 입력하세요. 기존 폴더는 사용하지 않습니다.')
    return path


def operate(root, data):
    from environments import file_lock
    common = Path(line(git(root, 'rev-parse', '--git-common-dir')))
    if not common.is_absolute(): common = root / common
    with (common.resolve()/'branchdesk-worktrees.lock').open('a+') as lock, file_lock(lock):
        action = data.get('action')
        if action == 'add':
            target = destination(root, data.get('path'))
            mode = data.get('mode', 'new')
            if not isinstance(data.get('branch'), str): raise GitError('브랜치 이름을 확인하세요.')
            name = branch_name(root, data.get('branch', ''))
            if mode == 'new':
                base = data.get('base')
                verify_commit(root, base)
                git(root, 'worktree', 'add', '-b', name, '--', str(target), base, timeout=120)
            elif mode == 'existing':
                existing(root, 'heads', name)
                git(root, 'worktree', 'add', '--', str(target), name, timeout=120)
            else: raise GitError('워크트리 생성 방식을 확인하세요.')
            return dict(action=action, path=str(target))
        if action not in ('move', 'remove', 'lock', 'unlock', 'repair'):
            raise GitError('워크트리 작업을 확인하세요.')
        target = next((row for row in listing(root) if row['path'] == data.get('path')), None)
        if not target: raise GitError('등록된 워크트리를 선택하세요.')
        if target['stamp'] != data.get('stamp'): raise GitError('워크트리 상태가 바뀌었습니다. 목록을 새로고침하세요.')
        if target['main'] or target['current'] or target['bare']:
            raise GitError('기본 또는 현재 워크트리는 이 작업의 대상이 될 수 없습니다.')
        path = target['path']
        if action == 'repair':
            if not target['missing']:
                raise GitError('폴더가 사라진 워크트리를 선택하세요.')
            raw = data.get('destination')
            if not isinstance(raw, str) or not raw.strip():
                raise GitError('워크트리 경로를 확인하세요.')
            new_path = Path(raw).expanduser().resolve(strict=True)
            pointer = (new_path / '.git').read_text(encoding='utf-8').strip()
            prefix = 'gitdir: '
            if not pointer.startswith(prefix):
                raise GitError('워크트리 연결 정보를 확인하세요.')
            admin = (new_path / pointer[len(prefix):]).resolve()
            if admin.parent != (common / 'worktrees').resolve():
                raise GitError('같은 저장소의 워크트리 폴더를 선택하세요.')
            old_link = Path((admin / 'gitdir').read_text(encoding='utf-8').strip())
            if (admin / old_link).resolve() != (Path(path) / '.git').resolve():
                raise GitError('기존 워크트리와 일치하는 폴더를 선택하세요.')
            git(root, 'worktree', 'repair', '--', str(new_path))
            return dict(action=action, path=str(new_path), previous=path)
        if action == 'lock':
            git(root, 'worktree', 'lock', '--', path)
        elif action == 'unlock':
            git(root, 'worktree', 'unlock', '--', path)
        else:
            if target['locked']: raise GitError('잠긴 워크트리입니다. 잠금을 해제한 뒤 다시 시도하세요.')
            if target['problem'] or target['progress']: raise GitError('진행 중인 Git 작업과 워크트리 상태를 먼저 확인하세요.')
            if action == 'remove':
                if target.get('ignored'):
                    raise GitError('Git 무시 파일을 먼저 옮기세요. ' + ', '.join(target['ignored'][:5]))
                if target['dirty']: raise GitError('변경 파일이 있습니다. 커밋하거나 보관한 뒤 삭제하세요.')
                if data.get('confirm') is not True: raise GitError('워크트리 폴더 삭제를 확인하세요.')
                git(root, 'worktree', 'remove', '--', path, timeout=120)
            else:
                if target['missing']: raise GitError('이동할 워크트리 폴더를 찾을 수 없습니다.')
                new_path = destination(root, data.get('destination'))
                git(root, 'worktree', 'move', '--', path, str(new_path), timeout=120)
                return dict(action=action, path=str(new_path), previous=path)
        return dict(action=action, path=path)
