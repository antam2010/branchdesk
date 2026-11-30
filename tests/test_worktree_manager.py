import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import worktree_ops as wt
from branchdesk import Desk
from gitdesk import GitError
from tab_store import TabStore


class WorktreeManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.root=self.base/'main repo';self.root.mkdir()
        patcher=patch.dict(os.environ,XDG_STATE_HOME=str(self.base/'state'));patcher.start();self.addCleanup(patcher.stop)
        self.git('init','-b','main');self.git('config','user.name','Test');self.git('config','user.email','test@example.invalid');self.git('config','commit.gpgsign','false')
        (self.root/'file.txt').write_text('initial\n');self.git('add','.');self.git('commit','-m','initial')
        self.head=self.git('rev-parse','HEAD')

    def git(self,*args):
        return subprocess.check_output(['git','-C',str(self.root),*args],stderr=subprocess.STDOUT).decode().strip()

    def add(self,name='feature/test',path=None,mode='new'):
        path=path or self.base/'linked 한글 space'
        return wt.operate(self.root,dict(action='add',mode=mode,branch=name,path=str(path),base=self.head))['path']

    def row(self,path):return next(row for row in wt.listing(self.root) if row['path']==str(path))
    def act(self,path,action,**kwargs):
        row=self.row(path)
        return wt.operate(self.root,dict(action=action,path=str(path),stamp=row['stamp'],**kwargs))

    def test_new_and_existing_branches_and_selected_start_commit(self):
        path=self.add();row=self.row(path)
        self.assertEqual(row['branch'],'feature/test');self.assertEqual(row['head'],self.head)
        self.assertFalse(row['main']);self.assertEqual(row['dirty'],0)
        self.git('branch','existing')
        other=self.add('existing',self.base/'existing','existing')
        self.assertEqual(self.row(other)['branch'],'existing')
        self.assertEqual(self.git('symbolic-ref','--short','HEAD'),'main')
        with self.assertRaises(GitError):self.add('existing',self.base/'occupied','existing')
        self.assertFalse((self.base/'occupied').exists())

    def test_move_keeps_dirty_files_and_updates_open_and_recent_paths(self):
        path=Path(self.add());(path/'file.txt').write_text('keep this edit')
        with Desk(0) as desk:
            main=desk.register(str(self.root));old=desk.register(str(path));dest=self.base/'moved 한글'
            response=desk.worktree_action(main,dict(action='move',path=str(path),stamp=self.row(path)['stamp'],destination=str(dest)))
            self.assertEqual(response['new'],str(dest));self.assertNotIn(old,desk.repos)
            self.assertIn(str(dest),desk.repos);self.assertEqual(desk.active,str(dest))
            self.assertEqual(TabStore().read()[0],[main,str(dest)])
            self.assertNotIn(old,TabStore().read()[2]);self.assertEqual((dest/'file.txt').read_text(),'keep this edit')
            self.assertEqual(desk.repo_call(str(dest),'state',{})['branch'],'feature/test')

    def test_remove_preserves_branch_and_refuses_dirty_main_current_or_locked(self):
        path=Path(self.add());(path/'untracked.txt').write_text('keep')
        with self.assertRaises(GitError):self.act(path,'remove',confirm=True)
        (path/'untracked.txt').unlink()
        self.act(path,'lock')
        with self.assertRaises(GitError):self.act(path,'remove',confirm=True)
        self.act(path,'unlock')
        with self.assertRaises(GitError):self.act(self.root,'remove',confirm=True)
        linked_row=next(r for r in wt.listing(path) if r['current'])
        with self.assertRaises(GitError):wt.operate(path,dict(action='remove',path=str(path),stamp=linked_row['stamp'],confirm=True))
        self.act(path,'remove',confirm=True)
        self.assertFalse(path.exists());self.assertEqual(self.git('rev-parse','feature/test'),self.head)
        self.assertEqual(len(wt.listing(self.root)),1)

    def test_confirmation_snapshot_and_folder_boundaries(self):
        path=Path(self.add());before=self.row(path)
        (path/'file.txt').write_text('changed')
        with self.assertRaisesRegex(GitError,'바뀌었'):wt.operate(self.root,dict(action='remove',path=str(path),stamp=before['stamp'],confirm=True))
        for destination in (self.root/'nested',self.root.parent,self.root,path):
            with self.assertRaises(GitError):self.add('another',destination)
        self.assertTrue((path/'file.txt').exists())
        self.assertNotIn('another',self.git('branch','--format=%(refname:short)').splitlines())

    def test_missing_worktree_cleanup_is_targeted_and_explicit(self):
        path=Path(self.add());other=self.add('feature/keep',self.base/'keep')
        shutil.rmtree(path)
        self.assertTrue(self.row(path)['missing'])
        with self.assertRaises(GitError):self.act(path,'remove')
        self.act(path,'remove',confirm=True)
        self.assertTrue(Path(other).exists());self.assertEqual(len(wt.listing(self.root)),2)

    def test_older_git_fails_closed_instead_of_guessing_paths(self):
        with patch('worktree_ops.git',return_value=b'usage: git worktree list --porcelain\n'):
            with self.assertRaisesRegex(GitError,'2.36'):wt.listing(self.root)

    def test_porcelain_quoted_unicode_newline_paths_are_read_literally(self):
        path=self.base/'external 한글\npath'
        self.git('worktree','add','-b','external',str(path))
        self.assertEqual(self.row(path)['branch'],'external')

    def test_ignored_file_survives_and_moved_worktree_can_be_repaired(self):
        path = Path(self.add())
        (self.root / '.git/info/exclude').write_text('local.env\n')
        (path / 'local.env').write_text('local settings')
        with self.assertRaisesRegex(GitError, 'local.env'):
            self.act(path, 'remove', confirm=True)
        moved = path.rename(self.base / 'moved outside app')
        self.act(path, 'repair', destination=str(moved))
        self.assertEqual(self.row(moved)['branch'], 'feature/test')
        self.assertEqual((moved / 'local.env').read_text(), 'local settings')

    def test_stash_preview_and_reflog(self):
        from gitdesk import recovery_view
        (self.root / 'file.txt').write_text('changed\n')
        (self.root / 'untracked.txt').write_text('new\n')
        self.git('stash', 'push', '-u')
        preview = recovery_view(self.root, 'stash-preview', {'id':self.git('rev-parse','stash@{0}')})
        self.assertIn('untracked.txt', preview['files'])
        self.assertIn('+changed', preview['patch'])
        self.assertEqual(recovery_view(self.root, 'reflog', {})[0]['head'], self.head)
