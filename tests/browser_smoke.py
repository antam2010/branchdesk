"""Optional UI integration test. Needs Playwright for Python and Chromium."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from desktop_pipe import desktop
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def run(base):
    repo=base/"한글 repo"
    repo.mkdir()
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.STDOUT).decode().strip()
    git("init","-b","main")
    git("config","user.name","Branchdesk Test");git("config","user.email","qa@example.invalid")
    git("config","commit.gpgsign","false")
    (repo/"sample.txt").write_text("line 1\n")
    git("add",".");git("commit","-m","first");first=git("rev-parse","HEAD")
    (repo/"src").mkdir();(repo/"src"/"another.txt").write_text("added\n");git("add",".");git("commit","-m","second")
    (repo/"sample.txt").write_text("line 1\nline 2\n");git("add",".");git("commit","-m","third")
    last=git("rev-parse","HEAD")
    bare=base/"remote.git"
    git("init","--bare","-b","main",str(bare))
    git("remote","add","origin",str(bare));git("push","-u","origin","main")
    packed=os.environ.get("BRANCHDESK_EXE")
    if packed:
        session=desktop(packed,base)
        url=session.__enter__()
    else:
        server=subprocess.Popen([sys.executable,str(ROOT/"branchdesk.py"),"--no-browser"],cwd=base,
                                env=dict(os.environ, XDG_STATE_HOME=str(base / ".test-state")), stdout=subprocess.PIPE)
    try:
        if not packed:
            server.stdout.readline()
            url=server.stdout.readline().decode().strip()
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM") or shutil.which("chromium"))
            page=browser.new_page(viewport={"width":1440,"height":900})
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.set_default_timeout(7000)
            page.goto(url)
            page.evaluate("document.addEventListener('contextmenu', event => window.contextSuppressed = event.defaultPrevented)")
            loc=page.locator
            def click(selector):
                loc(selector).click()
            def fill(selector,value):
                loc(selector).fill(str(value))
            def tool(name):
                click('[data-tool="'+name+'"]')
            def submit():
                click("#confirm")
                expect(loc("body")).not_to_have_class("busy")
            def operation(name):
                loc("#operation").select_option(name)
            try:
                # An update can download while repository work continues; apply sends a draft snapshot.
                click('#app-update-open')
                expect(loc('#app-update-status')).to_contain_text('Windows EXE')
                click('#app-update-close')
                update_state = {'state': 'available', 'supported': True, 'ticket': 'test-update', 'summary': 'Test update'}
                update_calls = []
                def update_api(route):
                    request = route.request.post_data_json
                    action = request.get('action')
                    update_calls.append(request)
                    if action == 'download': update_state['state'] = 'downloading'
                    if action in ('apply', 'restart'): update_state['state'] = 'restarting'
                    route.fulfill(json={'value': update_state})
                page.route('**/api/app-update', update_api)
                click('#app-update-open'); click('#app-update-check')
                expect(loc('#app-update-download')).to_be_visible()
                click('#app-update-download')
                expect(loc('#app-update-status')).to_contain_text('내려받고')
                click('#app-update-close')
                click("#open-empty")
                path_input = loc("#repo-path")
                page.context.grant_permissions(['clipboard-read', 'clipboard-write'])
                path_input.fill('menu-test'); path_input.press('Control+a'); path_input.click(button='right')
                modal_edit = page.get_by_role('menu', name='텍스트 편집')
                expect(modal_edit).to_be_visible()
                modal_edit.get_by_role('menuitem', name='복사', exact=False).click()
                assert page.evaluate('navigator.clipboard.readText()') == 'menu-test'
                path_input.click(button='right'); page.keyboard.press('Escape')
                expect(modal_edit).to_have_count(0)
                expect(loc('#dialog')).to_be_visible()
                path_input.fill("/h")
                page.get_by_role("option", name="home/", exact=True).click()
                expect(path_input).to_have_value("/home/")
                path_input.fill(str(base.parent) + "/" + base.name[:-1])
                page.get_by_role("option", name=base.name + "/", exact=True).click()
                expect(page.get_by_role("option", name=repo.name + "/", exact=True)).to_be_visible()
                expect(path_input).to_have_value(str(base) + "/")
                expect(loc("#repo-path-options li")).to_have_text(sorted([repo.name + "/", bare.name + "/"]))
                path_input.fill(str(base / "한"))
                expect(page.get_by_role("option", name=repo.name + "/", exact=True)).to_be_visible()
                path_input.press("ArrowDown")
                path_input.press("Enter")
                expect(path_input).to_have_value(str(repo) + "/")
                expect(loc("#dialog")).to_be_visible()
                submit()
                expect(loc(".logrow")).to_have_count(3)
                def check_sync(pull, push):
                    expect(loc('[data-tool="pull"] .sync-count')).to_have_text(str(pull))
                    expect(loc('[data-tool="push"] .sync-count')).to_have_text(str(push))
                check_sync(0, 0)
                assert "origin/main" in loc('[data-tool="pull"]').get_attribute("title")
                click('#go-work'); fill('#message', 'draft survives app update')
                expect(loc('body')).not_to_have_class('busy')
                update_state['state'] = 'ready'
                expect(loc('#app-update-open')).to_have_text('업데이트 적용')
                click('#app-update-open'); click('#app-update-apply')
                expect(loc('#app-update-status')).to_contain_text('다시 여는 중')
                page.wait_for_function("!document.body.classList.contains('busy')")
                applied = next(call for call in update_calls if call['action'] == 'apply')
                assert applied['ui']['drafts'] == [[str(repo), 'draft survives app update']]
                assert applied['ui']['mode'] == 'work'
                assert any(call['action'] == 'restart' for call in update_calls)
                click('#app-update-close')
                # The real Windows process restart is deliberately stubbed in this Linux browser test.
                page.unroute('**/api/app-update', update_api)
                page.evaluate("appUpdate={state:'current'};paintAppUpdate()")
                fill('#message', ''); click('#go-log')
                origin = page.evaluate('performance.timeOrigin')
                page.keyboard.press('F5')
                expect(loc('body')).not_to_have_class('busy')
                assert page.evaluate('performance.timeOrigin') == origin
                # Every page surface gets app commands rather than browser navigation commands.
                loc('header .caption').click(button='right')
                workspace_menu = page.get_by_role('menu', name='워크스페이스')
                expect(workspace_menu).to_be_visible()
                assert page.evaluate('window.contextSuppressed')
                expect(workspace_menu.get_by_role('menuitem', name='새로고침', exact=False)).to_be_visible()
                assert page.evaluate("getComputedStyle(document.querySelector('.commit-context')).borderRadius") == '0px'
                page.keyboard.press('Escape')
                loc('.repo-tab').first.click(button='right')
                tab_menu = page.get_by_role('menu', name='저장소 탭')
                expect(tab_menu).to_be_visible()
                expect(tab_menu.get_by_role('menuitem', name='이 저장소로 전환', exact=True)).to_be_disabled()
                page.keyboard.press('Escape')
                loc('.nav-ref.current-ref').click(button='right')
                branch_menu = page.get_by_role('menu', name='브랜치 작업')
                expect(branch_menu).to_be_visible()
                expect(branch_menu.get_by_role('menuitem', name='로컬 브랜치 삭제…', exact=True)).to_be_disabled()
                page.keyboard.press('Escape')
                page.context.grant_permissions(['clipboard-read', 'clipboard-write'])
                search = loc('#search')
                search.fill('first'); search.press('Control+a'); search.click(button='right')
                edit_menu = page.get_by_role('menu', name='텍스트 편집')
                expect(edit_menu).to_be_visible()
                edit_menu.get_by_role('menuitem', name='복사', exact=False).click()
                assert page.evaluate('navigator.clipboard.readText()') == 'first'
                search.press('Control+a'); search.click(button='right')
                edit_menu.get_by_role('menuitem', name='잘라내기', exact=False).click()
                expect(search).to_have_value('')
                search.click(button='right')
                edit_menu.get_by_role('menuitem', name='붙여넣기', exact=False).click()
                expect(search).to_have_value('first')
                search.press('Control+z'); expect(search).to_have_value('')
                search.fill('')
                expect(loc('.logrow')).to_have_count(3)
                # Commands bind to the right-clicked commit, not the prior selection.
                menu = page.get_by_role('menu', name='커밋 작업')
                first_row = loc('[data-rev="' + first + '"]')
                first_row.focus(); first_row.press('Shift+F10')
                expect(menu).to_be_visible()
                expect(menu.get_by_role('menuitem', name='병합…', exact=True)).to_be_disabled()
                page.keyboard.press('ArrowDown'); page.keyboard.press('Escape')
                expect(menu).to_have_count(0)
                expect(first_row).to_be_focused()
                first_row.click(button='right')
                menu.get_by_role('menuitem', name='브랜치…', exact=True).click()
                fill('#new-name', 'context-at-first'); submit()
                assert git('rev-parse', 'context-at-first') == first
                assert git('branch', '--show-current') == 'main'
                first_row.click(button='right')
                with page.expect_download() as download_info:
                    menu.get_by_role('menuitem', name='아카이브…', exact=True).click()
                import zipfile
                with zipfile.ZipFile(download_info.value.path()) as exported:
                    assert exported.read('source/sample.txt') == b'line 1\n'
                first_row.click(button='right')
                with page.expect_download() as download_info:
                    menu.get_by_role('menuitem', name='패치 생성…', exact=True).click()
                assert b'new file mode' in Path(download_info.value.path()).read_bytes()
                first_row.click(button='right')
                menu.get_by_role('menuitem', name='이 커밋까지 현재 브랜치를 초기화…', exact=True).click()
                loc('#reset-mode').select_option('hard')
                expect(loc('#confirm')).to_be_disabled()
                fill('#hard-confirm', 'HARD'); expect(loc('#confirm')).to_be_enabled()
                click('#cancel'); assert git('rev-parse', 'HEAD') == last
                first_row.click(button='right')
                menu.get_by_role('menuitem', name=first[:7] + '의 자식 커밋을 쌍방향 재배치…', exact=True).click()
                expect(loc('.rebase-row')).to_have_count(2)
                loc('.rebase-row select').first.select_option('squash')
                expect(loc('#confirm')).to_be_disabled()
                click('#cancel')
                last_row = loc('[data-rev="' + last + '"]')
                last_row.click(button='right')
                expect(menu.get_by_role('menuitem', name='체크아웃…', exact=True)).to_be_disabled()
                expect(menu.get_by_role('menuitem', name='외부 비교 도구', exact=False)).to_be_disabled()
                page.context.grant_permissions(['clipboard-read', 'clipboard-write'])
                menu.get_by_role('menuitem', name='SHA 값을 클립보드에 복사', exact=True).click()
                assert page.evaluate('navigator.clipboard.readText()') == last
                last_row.click(button='right')
                menu.get_by_role('menuitem', name='추가 작업', exact=False).hover()
                submenu = page.get_by_role('menu', name='추가 작업', exact=True)
                expect(submenu).to_be_visible()
                box, sub = menu.bounding_box(), submenu.bounding_box()
                assert abs(sub['x'] - (box['x'] + box['width'])) < 5
                menu.get_by_role('menuitem', name='추가 작업', exact=False).focus()
                page.keyboard.press('ArrowRight')
                expect(submenu.get_by_role('menuitem', name='HEAD와 비교', exact=True)).to_be_focused()
                page.keyboard.press('ArrowLeft')
                expect(submenu).to_have_count(0)
                expect(menu.get_by_role('menuitem', name='태그…', exact=True)).to_be_visible()
                menu.get_by_role('menuitem', name='태그…', exact=True).click()
                fill('#tag-name', 'context-tip'); submit()
                assert git('rev-parse', 'context-tip') == last
                git('tag', '-d', 'context-tip')
                git('branch', '-d', 'context-at-first')
                tool('refresh')
                click('[data-rev="'+first+'"]')
                loc('[data-rev="'+last+'"]').click(modifiers=["Control"])
                expect(loc(".badge")).to_have_text("두 커밋 비교")
                expect(loc(".file")).to_have_count(2)
                loc("button[data-file]").filter(has_text="sample.txt").click()
                expect(loc(".patch")).to_contain_text("+line 2")
                click('[data-file-view="tree"]')
                expect(loc(".file-folder summary")).to_have_text("src")
                loc('.file-folder button[data-file]').dblclick()
                expect(loc("#diff-popup")).to_be_visible()
                expect(loc("#popup-file")).to_have_text("src/another.txt")
                expect(loc("#popup-patch .full-file-preview")).to_contain_text("added")
                page.keyboard.press("Escape")
                expect(loc("#diff-popup")).not_to_be_visible()
                click('[data-file-view="list"]')
                expect(loc("[data-file]").filter(has_text="src/another.txt")).to_be_visible()
                for name, pane, key, axis in [
                    ("nav", "aside", "ArrowRight", "width"),
                    ("files", ".files", "ArrowRight", "width"),
                    ("history", ".history", "ArrowDown", "height"),
                ]:
                    before = loc(pane).bounding_box()[axis]
                    loc('[data-pane="'+name+'"]').press(key)
                    assert loc(pane).bounding_box()[axis] > before
                bar = loc('[data-pane="files"]').bounding_box()
                x, y = bar["x"] + bar["width"]/2, bar["y"] + 10
                before = loc(".files").bounding_box()["width"]
                page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+55,y);page.mouse.up()
                assert loc(".files").bounding_box()["width"] > before
                click("#compare-clear")
                tool("fetch");loc("#fetch-remote").select_option("origin")
                loc("#fetch-prune").check();loc("#fetch-tags").check();submit()
                expect(loc("#toast")).to_contain_text("페치를 완료")
                tool("settings");expect(loc("#url-values input").first).to_have_value(str(bare));submit()
                desktop_calls = []
                def desktop_api(route):
                    request = route.request.post_data_json
                    if request.get('op') not in ('open_remote','terminal','explorer'): return route.continue_()
                    desktop_calls.append(request)
                    route.fulfill(json={'value': {'opened': True, 'foreground': request['op']=='terminal', 'message': '앞쪽에 터미널을 열었습니다.' if request['op']=='terminal' else '작업 표시줄에서 확인하세요.'}})
                page.route('**/api/action', desktop_api)
                git('remote','add','web','git@github.com:example/demo.git')
                tool('refresh'); expect(loc('body')).not_to_have_class('busy'); tool('remote')
                expect(loc('#toast')).to_contain_text('작업 표시줄')
                assert desktop_calls[-1]['website']=='https://github.com/example/demo'
                git('remote','add','mirror','ssh://git@gitlab.example.com:2222/group/demo.git')
                tool('refresh'); expect(loc('body')).not_to_have_class('busy'); tool('remote')
                expect(loc('#dialog-title')).to_have_text('원격 저장소 웹페이지 열기')
                loc('#remote-website').select_option(label='mirror · https://gitlab.example.com/group/demo'); submit()
                assert desktop_calls[-1]['website']=='https://gitlab.example.com/group/demo'
                git('remote','remove','web'); git('remote','remove','mirror'); tool('refresh')
                tool('terminal'); expect(loc('#toast')).to_contain_text('앞쪽에 터미널')
                tool('folder'); expect(loc('#toast')).to_contain_text('작업 표시줄')
                page.unroute('**/api/action',desktop_api)
                tool("branch");fill("#new-name","try-ui");submit()
                expect(loc(".head-branch")).to_have_text("try-ui")
                check_sync("–", "–")
                # Single click reveals the graph; double click alone asks to switch.
                main_ref = loc('[data-ref]').filter(has_text='main').filter(has_not_text='origin')
                main_ref.click()
                expect(loc('.logrow.selected')).to_have_attribute('data-rev', last)
                expect(loc('#dialog')).not_to_be_visible()
                assert git('branch','--show-current')=='try-ui'
                main_ref.dblclick()
                expect(loc('#dialog-title')).to_have_text('브랜치 변경 확인')
                expect(loc('#branch-clean')).not_to_be_checked()
                click('#cancel')
                assert git('branch','--show-current')=='try-ui'
                main_ref.dblclick(); submit()
                assert git('branch','--show-current')=='main'
                check_sync(0, 0)
                loc('[data-ref]').filter(has_text='try-ui').filter(has_not_text='origin').dblclick(); submit()
                assert git('branch','--show-current')=='try-ui'
                tool("push");submit()
                check_sync(0, 0)
                (repo/'new-preview.txt').write_text('new file first line\nnew file last line\n')
                (repo/'empty-preview.txt').write_text('')
                tool('refresh'); click('#go-work')
                loc('button[data-file]').filter(has_text='new-preview.txt').click()
                expect(loc('.full-file-preview')).to_contain_text('new file last line')
                click('#expand-diff'); expect(loc('#popup-patch')).to_contain_text('new file first line')
                loc('#diff-popup button').click()
                loc('button[data-file]').filter(has_text='empty-preview.txt').click()
                expect(loc('.diff')).to_contain_text('빈 파일입니다')
                (repo/'new-preview.txt').unlink(); (repo/'empty-preview.txt').unlink()
                (repo/"sample.txt").write_text("line 1\nline 2\npart one\npart two\n")
                tool("refresh");click("#go-work")
                work_file = loc('button[data-file]').filter(has_text='sample.txt')
                work_file.click(button='right')
                file_menu = page.get_by_role('menu', name='파일 작업')
                expect(file_menu).to_be_visible()
                file_menu.get_by_role('menuitem', name='파일 경로 복사', exact=True).click()
                assert page.evaluate('navigator.clipboard.readText()') == 'sample.txt'
                work_file.click(button='right')
                file_menu.get_by_role('menuitem', name='스테이징', exact=True).click()
                expect(page.locator('body')).not_to_have_class('busy')
                indexed_file = loc('.file button[data-file]').filter(has_text='sample.txt')
                indexed_file.click(button='right')
                file_menu.get_by_role('menuitem', name='스테이징 해제', exact=True).click()
                expect(page.locator('body')).not_to_have_class('busy')
                loc("button[data-file]").filter(has_text="sample.txt").dblclick()
                expect(loc("#popup-patch")).to_contain_text("+part one")
                loc("#diff-popup button").click()
                click("#partial")
                loc(".pick-line").filter(has_text="part one").locator("input").check();submit()
                assert git("show",":sample.txt").endswith("part one")
                fill("#message","UI partial commit");click("#do-commit")
                expect(loc(".commit-title")).to_have_text("UI partial commit")
                check_sync(0, 1)
                assert git("show","HEAD:sample.txt").endswith("part one")
                tool("stash");fill("#answer","UI stash");submit()
                click("[data-stash]");operation("pop");submit()
                assert (repo/"sample.txt").read_text().endswith("part two\n")
                click("#go-work");click('[data-all="work"]');fill("#message","UI commit");click("#do-commit")
                expect(loc(".commit-title")).to_have_text("UI commit")
                check_sync(0, 2)
                loc("#toolbar").screenshot(path=str(ROOT.parent / "branchdesk-sync.png"))
                tool("tag");fill("#tag-name","v-ui");submit();assert git("tag","-l")=="v-ui"
                tool("push");submit();assert git("rev-parse","origin/try-ui")==git("rev-parse","HEAD")
                check_sync(0, 0)
                peer = str(base / "peer")
                git("clone", "-b", "try-ui", str(bare), peer)
                git("-C", peer, "-c", "user.name=Peer", "-c", "user.email=peer@example.invalid",
                    "commit", "--no-gpg-sign", "--allow-empty", "-m", "peer change")
                git("-C", peer, "push", "origin", "try-ui")
                tool("refresh");expect(loc("body")).not_to_have_class("busy")
                check_sync(0, 0)
                tool("fetch");submit()
                check_sync(1, 0)
                tool("pull");submit()
                check_sync(0, 0)
                tool("flow");loc("#production").select_option("main");fill("#development","dev");submit()
                tool("flow");fill("#flow-name","ui-flow");submit()
                expect(loc(".head-branch")).to_have_text("feature/ui-flow")
                tool("flow");submit();expect(loc(".head-branch")).to_have_text("dev")
                click("#add");operation("clone");fill("#repo-url",bare);fill("#repo-path",base/"clone");submit()
                expect(loc(".repo-tab")).to_have_count(2)
                click('[data-close="1"]');expect(loc(".repo-tab")).to_have_count(1)
                click("#add")
                page.locator("#dialog [data-recent]").filter(has_text=str(base / "clone")).click()
                expect(loc(".repo-tab.active")).to_have_text("clone")
                click('[data-close="1"]')
                click('[data-close="0"]')
                page.locator("#main [data-recent]").filter(has_text=str(repo)).click()
                expect(loc(".repo-tab.active")).to_have_text(repo.name)
                expect(loc('body')).not_to_have_class('busy')
                click('#environment-open')
                expect(loc('#environment-dialog')).to_be_visible()
                expect(loc('#environment-title')).to_have_text('실행 환경')
                expect(loc('#env-profile')).not_to_contain_text('현재 OS')
                expect(loc('#env-tool-settings')).not_to_have_attribute('open', '')
                click('#env-check')
                expect(loc('#env-message')).to_contain_text('연결 정상')
                click('#env-add')
                expect(loc('#env-add-heading')).to_be_visible()
                expect(loc('[data-env-kind="windows"]')).to_be_visible()
                expect(loc('[data-env-kind="wsl"]')).to_be_visible()
                page.screenshot(path=str(ROOT.parent/'environment-add.png'))
                click('[data-env-kind="local"]')
                fill('#env-name', 'UI test environment')
                # Automatic discovery should connect without asking for executable paths.
                expect(loc('#env-tool-settings')).not_to_have_attribute('open', '')
                click('#env-save')
                expect(loc('#env-message')).to_contain_text('연결 완료')
                profile_id = loc('#env-profile').input_value()
                assert len(profile_id) == 32
                click('#environment-close')
                click('#add'); operation('clone'); fill('#repo-url', bare)
                click('#repo-add-environment')
                expect(loc('#env-add-heading')).to_be_visible()
                click('#env-add-back'); loc('#env-profile').select_option(profile_id)
                click('#environment-close')
                expect(loc('#dialog')).to_be_visible()
                expect(loc('#repo-url')).to_have_value(str(bare))
                expect(loc('#repo-environment')).to_have_value(profile_id)
                operation('open'); loc('#repo-environment').select_option(profile_id)
                fill('#repo-path', repo); submit()
                expect(loc('#foot-repo')).to_contain_text('UI test environment')
                expect(loc('.repo-tab')).to_have_count(2)
                click('#environment-open')
                expect(loc('#env-profile')).to_have_value(profile_id)
                page.screenshot(path=str(ROOT.parent/'environment-settings.png'))
                click('#environment-close')
                # Forgetting missing paths works from an open tab and a failed recent entry.
                for index, from_recent in enumerate((False, True)):
                    missing = base/('gone-'+str(index))
                    git('clone',str(bare),str(missing))
                    click('#add'); fill('#repo-path',missing); submit()
                    expect(loc('.repo-tab')).to_have_count(3)
                    if from_recent: click('[data-close="2"]')
                    shutil.rmtree(missing)
                    if from_recent:
                        click('#add')
                        loc('#dialog [data-recent]').filter(has_text=str(missing)).click()
                    else: tool('refresh')
                    expect(loc('#dialog-title')).to_have_text('저장소를 열 수 없습니다')
                    expect(loc('#confirm')).to_have_text('목록에서 제거')
                    submit()
                    expect(loc('.repo-tab')).to_have_count(2)
                    assert all(not path.endswith(str(missing)) for path in page.evaluate('recentRepos'))
                # Removing a valid recent entry preserves its files and the form being edited.
                profile_repo = page.evaluate("repos.find(path => path.startsWith('bd:'))")
                click('[data-close="1"]'); click('#add')
                fill('#repo-path','keep typed path')
                loc('[data-forget="'+profile_repo+'"]').click()
                expect(loc('#repo-path')).to_have_value('keep typed path')
                expect(loc('[data-forget="'+profile_repo+'"]')).to_have_count(0)
                assert (repo/'.git').is_dir()
                click('#cancel')
                page.reload()
                expect(loc('.repo-tab')).to_have_count(1)
                assert profile_repo not in page.evaluate("api('recent')")
                # Worktree management creates attached branches, moves tabs, and protects changes.
                linked = base/'UI linked 한글'; moved = base/'UI moved 한글'
                tool('worktrees')
                expect(loc('#worktrees-dialog')).to_be_visible()
                expect(loc('.worktree-row')).to_have_count(1)
                expect(loc('.worktree-row [data-wt="remove"]')).to_be_disabled()
                click('#worktrees-add')
                fill('#wt-path',linked);fill('#wt-branch','feature/ui-worktree');submit()
                expect(loc('.head-branch')).to_have_text('feature/ui-worktree')
                expect(loc('.repo-tab')).to_have_count(2)
                assert git('worktree','list','--porcelain').find(str(linked))>=0
                (linked/'keep.txt').write_text('keep on move\n')
                click('[data-tab="0"]');tool('worktrees')
                row=loc('.worktree-row').filter(has_text=str(linked))
                expect(row.locator('[data-wt="remove"]')).to_be_disabled()
                row.locator('[data-wt="lock"]').click()
                expect(row.locator('[data-wt="move"]')).to_be_disabled()
                row.locator('[data-wt="unlock"]').click()
                row.locator('[data-wt="move"]').click()
                fill('#wt-destination',moved);submit()
                expect(loc('#worktrees-dialog')).to_be_visible()
                assert (moved/'keep.txt').read_text()=='keep on move\n'
                page.screenshot(path=str(ROOT.parent/'branchdesk-worktrees.png'))
                assert str(moved) in page.evaluate('repos') and str(linked) not in page.evaluate('repos')
                (moved/'keep.txt').unlink();click('#worktrees-refresh')
                row=loc('.worktree-row').filter(has_text=str(moved))
                row.locator('[data-wt="remove"]').click()
                expect(loc('#confirm')).to_be_disabled();loc('#wt-confirm').check();submit()
                expect(loc('.worktree-row')).to_have_count(1)
                expect(loc('.repo-tab')).to_have_count(1)
                assert not moved.exists() and 'feature/ui-worktree' in git('branch','--format=%(refname:short)')
                click('#worktrees-close')
                loc('[data-ref]').filter(has_text='main').first.click(button='right')
                page.get_by_role('menuitem',name='새 워크트리로 열기…',exact=True).click()
                expect(loc('#dialog-title')).to_have_text('워크트리 만들기');click('#cancel')
                click('#environment-open');click('#reconnect-settings > summary')
                fill('#reconnect-interval',1);click('#reconnect-save')
                expect(loc('#toast')).to_contain_text('재연결 설정을 저장했습니다')
                assert page.evaluate("api('connections').then(value=>value.settings.interval)")==1
                click('#environment-close')
                # Simulate a lost worker response. Actual reconnect scheduling is covered in Python.
                connection_mock={'settings':{'enabled':True,'interval':1,'attempts':3},'profiles':[]}
                state_requests=[];write_requests=[]
                def connection_api(route):
                    data=route.request.post_data_json
                    if data.get('action')=='reconnect':connection_mock['profiles'][0]['state']='connected'
                    if data.get('action')=='acknowledge':connection_mock['profiles'][0]['uncertain']=False
                    route.fulfill(json={'value':connection_mock})
                def unavailable(unknown=False):
                    connection_mock['profiles']=[{'profile':'default','name':'Test WSL','state':'reconnecting','attempt':1,'uncertain':unknown,'detail':'simulated WSL pipe closed'}]
                    return dict(error='실행 환경 연결이 끊겼습니다.',code='environment_unavailable',profile='default',detail='simulated WSL pipe closed',outcomeUnknown=unknown)
                def lost_state(route):
                    state_requests.append(route.request.post_data_json)
                    if len(state_requests)==1:route.fulfill(status=503,json=unavailable())
                    else:route.continue_()
                page.route('**/api/connections',connection_api)
                page.route('**/api/state',lost_state)
                click('#go-work');fill('#message','keep my reconnect draft')
                original_tabs=page.evaluate('repos.slice()');tool('refresh')
                expect(loc('#connection-status')).to_contain_text('재연결 중')
                expect(loc('#message')).to_have_value('keep my reconnect draft')
                page.screenshot(path=str(ROOT.parent/'branchdesk-reconnect.png'))
                expect(loc('#dialog')).not_to_be_visible()
                assert page.evaluate('repos')==original_tabs
                connection_mock['profiles'][0]['state']='offline'
                expect(loc('[data-reconnect="default"]')).to_be_enabled()
                click('[data-reconnect="default"]')
                expect(loc('#connection-status')).not_to_be_visible()
                expect(loc('#message')).to_have_value('keep my reconnect draft')
                expect(loc('[data-tool="commit"]')).to_be_enabled()
                assert len(state_requests)==2
                page.unroute('**/api/state',lost_state)
                (repo/'retry-write.txt').write_text('staged\n');git('add','retry-write.txt')
                tool('refresh');fill('#message','do not repeat this commit')
                def lost_write(route):
                    write_requests.append(route.request.post_data_json)
                    route.fulfill(status=503,json=unavailable(True))
                page.route('**/api/action',lost_write)
                before_retry=git('rev-parse','HEAD');click('#do-commit')
                expect(loc('#connection-status')).to_contain_text('자동으로 다시 실행하지 않습니다')
                connection_mock['profiles'][0]['state']='offline'
                expect(loc('[data-reconnect="default"]')).to_be_enabled();click('[data-reconnect="default"]')
                expect(loc('[data-connection-ack="default"]')).to_be_visible()
                expect(loc('#do-commit')).to_be_disabled()
                expect(loc('#message')).to_have_value('do not repeat this commit')
                assert len(write_requests)==1 and git('rev-parse','HEAD')==before_retry
                click('[data-connection-ack="default"]')
                expect(loc('#connection-status')).not_to_be_visible()
                expect(loc('#do-commit')).to_be_enabled()
                page.unroute('**/api/action',lost_write);page.unroute('**/api/connections',connection_api)
                git('restore','--staged','retry-write.txt');(repo/'retry-write.txt').unlink()
                fill('#message','');tool('refresh')
                # Language changes translate UI only, preserve drafts/data, and survive reloads.
                (repo/'커밋.txt').write_text('원격 사용자 내용\n')
                git('add','커밋.txt'); git('commit','-m','브랜치')
                git('branch','원격')
                tool('refresh'); expect(loc('body')).not_to_have_class('busy')
                click('#go-work'); fill('#message','작성 중인 원격 메시지')
                loc('#language-select').select_option('en')
                expect(loc('html')).to_have_attribute('lang','en')
                expect(page).to_have_title('Branchdesk · Git workspace')
                expect(loc('[data-tool="remote"]')).to_have_text('Remote')
                expect(loc('#message')).to_have_value('작성 중인 원격 메시지')
                expect(loc('[data-ref]').filter(has_text='원격')).to_be_visible()
                expect(loc('#foot-status')).to_have_text('Local Git')
                click('#environment-open')
                expect(loc('#environment-title')).to_have_text('Environments')
                click('#env-add')
                expect(loc('#env-save')).to_have_text('Connect this environment')
                assert not __import__('re').search('[가-힣]',loc('#environment-dialog').inner_text())
                click('#environment-close')
                click('#app-update-open')
                expect(loc('#app-update-title')).to_have_text('App update')
                assert not __import__('re').search('[가-힣]',loc('#app-update-dialog').inner_text())
                click('#app-update-close')
                tool('worktrees')
                expect(loc('#worktrees-title')).to_have_text('Manage worktrees')
                click('#worktrees-close')
                click('#go-log')
                loc('[data-ref]').filter(has_text='원격').dblclick()
                expect(loc('#dialog-title')).to_have_text('Confirm branch change')
                expect(loc('#dialog-body')).to_contain_text("branch '원격'?")
                expect(loc('#branch-clean')).not_to_be_checked()
                click('#cancel')
                loc('[data-ref]').filter(has_text='원격').click(button='right')
                expect(page.get_by_role('menu',name='Branch actions')).to_be_visible()
                expect(page.get_by_role('menuitem',name='Checkout…',exact=True)).to_be_visible()
                page.keyboard.press('Escape')
                click('#go-work')
                expect(loc('#message')).to_have_value('작성 중인 원격 메시지')
                page.screenshot(path=str(ROOT.parent/'branchdesk-english.png'))
                opened_before_home = page.evaluate('repos.slice()')
                click('#home-open')
                expect(loc('#home-open')).to_have_class('home-tab active')
                expect(loc('#main .recent-repos')).to_be_visible()
                expect(loc('[data-tool="commit"]')).to_be_disabled()
                expect(loc('.sync-count')).to_have_count(0)
                assert page.evaluate('repos') == opened_before_home
                page.screenshot(path=str(ROOT.parent/'branchdesk-home.png'))
                loc('#main [data-recent]').filter(has_text=str(repo)).click()
                expect(loc('#message')).to_have_value('작성 중인 원격 메시지')
                loc('#language-select').select_option('ja')
                expect(loc('html')).to_have_attribute('lang','ja')
                expect(loc('[data-tool="branch"]')).to_have_text('ブランチ')
                expect(loc('#message')).to_have_value('작성 중인 원격 메시지')
                fill('#message','')
                page.reload()
                expect(loc('html')).to_have_attribute('lang','ja')
                expect(loc('[data-tool="remote"]')).to_have_text('リモート')
                expect(loc('[data-ref]').filter(has_text='원격')).to_be_visible()
                expect(loc('.logrow').filter(has_text='브랜치')).to_be_visible()
                tool('worktrees')
                expect(loc('#worktrees-title')).to_have_text('ワークツリーの管理')
                click('#worktrees-close')
                click('#add')
                expect(loc('#dialog-title')).to_have_text('リポジトリ')
                assert not __import__('re').search('[가-힣]',loc('#dialog').evaluate("element => {const copy=element.cloneNode(true);copy.querySelectorAll('[data-recent]').forEach(node=>node.remove());return copy.textContent;}"))
                click('#cancel')
                page.screenshot(path=str(ROOT.parent/'branchdesk-japanese.png'))
                loc('#language-select').select_option('ko')
                expect(loc('html')).to_have_attribute('lang','ko')
                expect(loc('[data-tool="remote"]')).to_have_text('원격')
                assert not errors,errors
                print("PASS Chromium: branch single-click reveal and double-click checkout confirmation, new/empty file previews, remote webpage selection, desktop-open feedback, environment setup, menus/clipboard, Git workflows, app updates, three interface languages, preserved user data/drafts, Home navigation, worktree management, and reconnect/write-result safeguards (native Windows launches mocked).",flush=True)
            except Exception:
                print(page.locator("body").inner_text()[-3500:],flush=True)
                print("Page errors:",errors,flush=True)
                raise
            finally:
                browser.close()
    finally:
        if packed:
            session.__exit__(None,None,None)
        else:
            server.terminate()
            server.wait(timeout=10)


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="branchdesk-ui-") as directory:
        run(Path(directory))
