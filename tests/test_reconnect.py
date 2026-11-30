import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from environments import Environments
from reconnect import Connections, OutcomeUnconfirmed, RuntimeUnavailable
from branchdesk import Desk
from tab_store import TabStore


def until(condition):
    deadline=time.monotonic()+3
    while not condition():
        if time.monotonic()>deadline:raise AssertionError('Reconnect did not finish')
        time.sleep(.005)


class ReconnectTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        p=patch.dict(os.environ,XDG_STATE_HOME=str(self.root));p.start();self.addCleanup(p.stop)

    def manager(self,probe):
        manager=Connections(probe,self.root/'reconnect.json');self.addCleanup(manager.close)
        manager.settings['interval']=.01
        return manager

    def test_retries_are_bounded_and_manual_reconnect_starts_a_new_cycle(self):
        attempts=[]
        def fail(profile):attempts.append(profile);raise OSError('WSL offline')
        m=self.manager(fail);m.failed('one','offline')
        until(lambda:m.entry('one')['state']=='offline')
        self.assertEqual(attempts,['one']*3)
        m.failed('one','still offline');time.sleep(.04);self.assertEqual(len(attempts),3)
        m.probe=lambda profile:True;m.start('one',immediate=True)
        until(lambda:m.entry('one')['state']=='connected')
        self.assertEqual(m.entry('one')['cycle'],2)

    def test_multiple_tabs_share_one_inflight_probe(self):
        started,release=threading.Event(),threading.Event();calls=[]
        def probe(profile):calls.append(profile);started.set();release.wait(1)
        m=self.manager(probe);m.start('same',immediate=True);self.assertTrue(started.wait(1))
        for i in range(10):m.start('same',immediate=True);m.failed('same','offline')
        release.set();until(lambda:m.entry('same')['state']=='connected')
        self.assertEqual(calls,['same']);self.assertEqual(m.entry('same')['cycle'],1)

    def test_interval_persists_and_disabled_auto_retry_is_manual_only(self):
        calls=[];m=self.manager(lambda profile:calls.append(profile))
        m.configure(dict(enabled=False,interval=7));m.failed('one','offline');time.sleep(.03)
        self.assertEqual(calls,[])
        other=Connections(lambda _:True,m.file);self.addCleanup(other.close)
        self.assertEqual(other.settings,dict(enabled=False,interval=7,attempts=3))
        for value in (0,61,True,'3'):
            with self.assertRaises(ValueError):m.configure(dict(enabled=True,interval=value))
        m.start('one',immediate=True);until(lambda:m.entry('one')['state']=='connected')
        self.assertEqual(calls,['one'])

    def test_disabling_auto_reconnect_cancels_pending_attempts(self):
        calls=[];m=self.manager(lambda profile:calls.append(profile));m.settings['interval']=10
        m.failed('one','offline');m.configure(dict(enabled=False,interval=3))
        time.sleep(.03)
        self.assertEqual(m.entry('one')['state'],'offline');self.assertEqual(calls,[])

    def test_unknown_write_is_not_replayed_and_requires_acknowledgement(self):
        manager=Environments();self.addCleanup(manager.connections.close);manager.connections.settings['interval']=.01
        identifier='f'*32
        manager.profiles[identifier]=dict(id=identifier,kind='wsl',name='Test WSL',python='python3',git='git')
        calls=[]
        def transport(command,**kwargs):
            payload=kwargs['data'];size=int.from_bytes(payload[:4],'little');request=json.loads(payload[4+size:]);op=request['op'];calls.append(op)
            if calls==['action']:raise OSError('pipe closed after sending request')
            return 0,json.dumps({'value':True}).encode(),b''
        with patch('process_utils.run',side_effect=transport):
            with self.assertRaises(RuntimeUnavailable) as failure:manager.call(identifier,'action',dict(op='commit'))
            self.assertTrue(failure.exception.uncertain)
            until(lambda:manager.connections.entry(identifier)['state']=='connected')
            self.assertEqual(calls,['action','ping'])
            with self.assertRaises(OutcomeUnconfirmed):manager.call(identifier,'action',dict(op='commit'))
            manager.call(identifier,'state',{})
            self.assertEqual(calls,['action','ping','state'])
            manager.connections.acknowledge(identifier)
            manager.call(identifier,'action',dict(op='commit'))
            self.assertEqual(calls.count('action'),2)

    def test_git_errors_are_not_classified_as_connection_loss(self):
        manager=Environments();self.addCleanup(manager.connections.close)
        p=dict(id='e'*32,kind='wsl',name='WSL',python='python3')
        with patch('process_utils.run',return_value=(0,b'{"error":"permission denied"}',b'')):
            with self.assertRaisesRegex(ValueError,'permission denied') as failure:manager.execute(p,'state',{})
        self.assertNotIsInstance(failure.exception,RuntimeUnavailable)
        self.assertEqual(manager.connections.snapshot()['profiles'],[])

    def test_offline_saved_tabs_survive_app_startup(self):
        path='bd:'+'e'*32+':/home/user/repo';TabStore().update(path)
        with patch('environments.Environments.call',side_effect=RuntimeUnavailable('e'*32,'offline')):
            with Desk(0) as desk:
                self.assertIn(path,desk.repos);self.assertEqual(desk.active,path)
                self.assertEqual(TabStore().read()[0],[path])
