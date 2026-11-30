"""One bounded reconnect loop per execution environment; never replay Git writes."""
import json
from pathlib import Path
import threading
import time


class RuntimeUnavailable(ValueError):
    def __init__(self, profile, detail='', uncertain=False):
        super().__init__('실행 환경 연결이 끊겼습니다.')
        self.profile, self.detail, self.uncertain = profile, detail, uncertain


class OutcomeUnconfirmed(ValueError):
    pass


class Connections:
    def __init__(self, probe, file):
        self.probe, self.file = probe, Path(file)
        self.lock = threading.RLock()
        self.entries, self.events = {}, {}
        self.settings = {'enabled': True, 'interval': 3, 'attempts': 3}
        try:
            saved = json.loads(self.file.read_text())
            self.settings.update(self.validate(saved))
        except (OSError, ValueError, TypeError): pass

    @staticmethod
    def validate(data):
        if not isinstance(data, dict) or type(data.get('enabled')) is not bool or type(data.get('interval')) is not int or not 1 <= data['interval'] <= 60:
            raise ValueError('재연결 간격은 1~60초로 입력하세요.')
        return {'enabled': data['enabled'], 'interval': data['interval']}

    def configure(self, data):
        from environments import atomic_json
        values = self.validate(data)
        with self.lock:
            atomic_json(self.file, values)
            self.settings.update(values)
            if not values['enabled']:
                for profile, entry in self.entries.items():
                    if entry['state'] == 'reconnecting':
                        self.events[profile].set()
                        entry.update(state='offline', nextRetryAt=0)
        return self.snapshot()

    def snapshot(self):
        with self.lock:
            return dict(settings=dict(self.settings), profiles=[dict(e) for e in self.entries.values()])

    def entry(self, profile):
        with self.lock: return dict(self.entries.get(profile, {}))

    def failed(self, profile, detail='', uncertain=False, context=None):
        with self.lock:
            entry = self.entries.setdefault(profile, dict(profile=profile, state='connected', cycle=0, uncertain=False))
            entry.update(detail=detail, uncertain=entry['uncertain'] or uncertain)
            if uncertain and context: entry.update(context)
            # Repeated failing tabs must not restart an exhausted retry loop.
            if entry['state'] != 'connected': return
            entry.update(state='offline', attempt=0, nextRetryAt=0)
            if self.settings['enabled']: self.start(profile)

    def success(self, profile, cycle=None):
        with self.lock:
            entry = self.entries.get(profile)
            if not entry or (cycle is not None and entry['cycle'] != cycle): return
            if profile in self.events: self.events[profile].set()
            entry.update(state='connected', nextRetryAt=0)

    def acknowledge(self, profile):
        with self.lock:
            entry = self.entries.get(profile)
            if entry and entry['state'] != 'connected': raise ValueError('연결 복구 후 작업 결과를 확인하세요.')
            if entry: entry['uncertain'] = False
        return self.snapshot()

    def start(self, profile, immediate=False):
        with self.lock:
            entry = self.entries.setdefault(profile, dict(profile=profile, state='offline', cycle=0, uncertain=False))
            if entry['state'] == 'reconnecting': return self.snapshot()
            event = threading.Event()
            self.events[profile] = event
            cycle = entry['cycle'] + 1
            interval, attempts = self.settings['interval'], self.settings['attempts']
            entry.update(state='reconnecting', cycle=cycle, attempt=0, nextRetryAt=int(time.time()*1000) + (0 if immediate else interval*1000))
        def worker():
            for attempt in range(1, attempts+1):
                delay = 0 if immediate and attempt == 1 else interval
                with self.lock:
                    if event.is_set(): return
                    entry.update(nextRetryAt=int(time.time()*1000) + delay*1000)
                if event.wait(delay): return
                with self.lock:
                    if event.is_set(): return
                    entry.update(attempt=attempt, nextRetryAt=0)
                try: self.probe(profile)
                except Exception as error:
                    with self.lock:
                        if event.is_set(): return
                        entry['detail'] = getattr(error, 'detail', '') or str(error)
                else:
                    self.success(profile, cycle)
                    return
            with self.lock:
                if not event.is_set(): entry.update(state='offline', nextRetryAt=0)
        threading.Thread(target=worker, daemon=True).start()
        return self.snapshot()

    def close(self):
        with self.lock:
            for event in self.events.values(): event.set()
