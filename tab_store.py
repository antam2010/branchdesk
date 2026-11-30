"""Remember open worktrees for the current user."""
import json
import os


class TabStore:
    def __init__(self):
        from environments import state_root
        self.file = state_root() / "tabs.json"

    def read(self):
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
        except (FileNotFoundError, UnicodeError, json.JSONDecodeError):
            return [], None, []
        if not isinstance(data, dict) or not isinstance(data.get("repos"), list):
            return [], None, []
        def paths(items):
            return list(dict.fromkeys(p for p in items if isinstance(p, str) and (os.path.isabs(p) or p.startswith("bd:")) and "\x00" not in p))

        repos = paths(data["repos"])
        active = data.get("active") if data.get("active") in repos else None
        previous = data.get("recent")
        # Older versions only recorded open tabs and the active one.
        recent = paths((previous if isinstance(previous, list) else [active]) + repos)
        return repos, active, recent

    def update(self, path, *, closing=False, forgetting=False, fallback=None):
        directory = self.file.parent
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Merge a single tab event with the latest state from other windows.
        with (directory / "tabs.lock").open("a") as lock:
            from environments import file_lock
            with file_lock(lock):
                return self._update_locked(path, closing, forgetting, fallback)

    def replace_path(self, old, new=None):
        """Follow a Git worktree move/removal without disturbing other windows' tabs."""
        from environments import atomic_json, file_lock
        directory = self.file.parent
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (directory/'tabs.lock').open('a') as lock, file_lock(lock):
            repos, active, recent = self.read()
            def replace(items):
                return list(dict.fromkeys(new if item == old else item for item in items if item != old or new))
            repos, recent = replace(repos), replace(recent)
            if active == old: active = new if new in repos else next(iter(repos), None)
            atomic_json(self.file, dict(repos=repos, active=active, recent=recent))
            return recent

    def _update_locked(self, path, closing, forgetting, fallback):
        repos, active, recent = self.read()
        if closing or forgetting:
            if path in repos:
                repos.remove(path)
            if active == path:
                active = fallback if fallback in repos else next(iter(repos), None)
        else:
            if path not in repos:
                repos.append(path)
            active = path
            recent = [path] + [p for p in recent if p != path]
        if forgetting:
            recent = [p for p in recent if p != path]
        from environments import atomic_json
        atomic_json(self.file, {"repos": repos, "active": active, "recent": recent})
        return recent
