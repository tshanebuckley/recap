"""Uninstalling an installed copy: what is removed, what is kept, the folder deleted after exit."""

import subprocess
import sys
import time
from pathlib import Path

import pytest

from helpers import run_cli
from recap import uninstall as u
from recap.errors import RecapError


def _fake_install(root, version):
    d = root / "recap" / version
    (d / "env").mkdir(parents=True)
    (d / "activate.sh").write_text("", encoding="utf-8")
    (d / "recap").write_text("#!/bin/sh\n", encoding="utf-8")
    return d


@pytest.fixture
def installed(tmp_path, monkeypatch):
    new, old = _fake_install(tmp_path, "5.5.0"), _fake_install(tmp_path, "5.4.0")
    monkeypatch.setenv("RECAP_LAUNCHER", str(new / "recap"))
    icon = tmp_path / "Desktop" / "recap.desktop"
    icon.parent.mkdir()
    icon.write_text("[Desktop Entry]\nX-Recap-Desktop-Icon=true\n", encoding="utf-8")
    from recap.desktop import _record

    _record([icon])
    return new, old, icon


def test_plan_finds_the_install_its_older_versions_and_icons(installed, tmp_path):
    new, old, icon = installed
    p = u.plan()
    assert p.install == new.resolve() and p.other_versions == [] and p.icons == [icon]
    assert u.plan(all_versions=True).other_versions == [old]
    text = "\n".join(u.plan(all_versions=True, settings=True).lines())
    assert str(new.resolve()) in text and "older version" in text and "your recap settings" in text
    workspace = tmp_path / "my-experiment"  # never part of a plan
    workspace.mkdir()
    assert str(workspace) not in text


def test_source_checkout_is_not_deleted(tmp_path, monkeypatch):
    monkeypatch.delenv("RECAP_LAUNCHER", raising=False)
    p = u.plan()
    assert p.install is None
    with pytest.raises(RecapError, match="source folder"):
        u.check_not_source(p)
    src = tmp_path / "checkout"
    (src / "env").mkdir(parents=True)
    (src / "recap").write_text("", encoding="utf-8")
    (src / "pixi.toml").write_text("", encoding="utf-8")
    assert u.install_folder({"RECAP_LAUNCHER": str(src / "recap")}) is None  # a repository, not an install


@pytest.mark.skipif(sys.platform == "win32", reason="the waiting script is a shell script here (cmd: below)")
def test_uninstall_removes_icons_now_and_the_folders_after_recap_exits(installed, tmp_path):
    new, old, icon = installed
    recap_process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"])
    done = u.uninstall(u.plan(all_versions=True), wait_for_pid=recap_process.pid)
    assert not icon.exists() and any("deleted as soon as recap has closed" in d for d in done)
    assert new.exists()  # still running: still there
    recap_process.wait()
    for _ in range(120):  # (the script removes the folders, then their empty parent)
        if not new.exists() and not old.exists() and not (tmp_path / "recap").exists():
            break
        time.sleep(0.25)
    assert not new.exists() and not old.exists() and not (tmp_path / "recap").exists()  # (the empty parent too)


def test_windows_script_and_settings_apps_entry(tmp_path, monkeypatch):
    monkeypatch.setattr(u.sys, "platform", "win32")
    script = u.delete_later([tmp_path / "recap" / "5.5.0"], 1234, launch=False)
    text = script.read_bytes().decode("ascii")
    assert f'rmdir /s /q "{tmp_path / "recap" / "5.5.0"}"' in text
    assert text.endswith('del "%~f0"\r\n') and "\r\r\n" not in text
    log = script.with_suffix(".log")
    assert f'set "LOG={log}"' in text and "rmdir /s /q" in text and "NOT deleted, still in use" in text
    # waits on the process itself (a closed process's number is soon reused), and never on `timeout`,
    # which fails in a script without a console (5.6.0's first Windows CI runs)
    assert "Get-Process -Id 1234" in text and "WaitForExit()" in text and "tasklist" not in text
    assert "timeout" not in text and "ping -n 3 127.0.0.1" in text
    v = u.apps_entry_values(tmp_path / "recap.bat", tmp_path / "recap.ico", "5.5.0")
    assert v["Publisher"] == "Shane Buckley" and v["UninstallString"].endswith('recap.bat" uninstall')


def test_on_windows_recap_stays_until_the_script_holds_its_process(tmp_path, monkeypatch):
    import os
    import threading

    monkeypatch.setattr(u.sys, "platform", "win32")
    monkeypatch.setattr(u.tempfile, "gettempdir", lambda: str(tmp_path))
    ready = tmp_path / f"recap-uninstall-{os.getpid()}.ready"

    def popen(cmd, **kw):  # (the script: PowerShell opens recap's process, then says so)
        threading.Timer(0.5, ready.write_text, args=("ok",)).start()

    monkeypatch.setattr(u.subprocess, "Popen", popen)
    t0 = time.monotonic()
    u.delete_later([tmp_path / "recap" / "5.6.0"], os.getpid())
    assert ready.exists() and 0.4 < time.monotonic() - t0 < 10


def test_uninstall_command(installed, monkeypatch):
    new, old, icon = installed
    started = []
    monkeypatch.setattr(u, "delete_later", lambda folders, pid, launch=True: started.append(folders) or new / "x.sh")
    res = run_cli("uninstall", input="n\n")
    assert res.exit_code == 1 and icon.exists() and "Your workspaces are not touched" in res.output
    assert "older version(s); --all-versions" in res.output
    res = run_cli("uninstall", "--yes", "--all-versions")
    assert res.exit_code == 0 and not icon.exists() and started == [[new.resolve(), old]]


def test_removing_settings_also_forgets_sign_ins_and_downloaded_modules(tmp_path, monkeypatch):
    import os

    from recap.ai.auth import save_api_key
    from recap.secrets import get_secret, set_secret

    monkeypatch.delenv("RECAP_LAUNCHER", raising=False)
    cache = Path(os.environ["RECAP_MODULE_CACHE"])
    (cache / "x").mkdir(parents=True)
    save_api_key("claude", "sk-test")
    set_secret("github-token", "ghp-test")  # (as `recap modules github-login` saves it)
    assert not u.plan().secrets and u.plan().module_cache is None  # only with settings
    p = u.plan(settings=True)
    assert p.secrets and p.module_cache == cache and "saved sign-ins" in "\n".join(p.lines())
    done = "\n".join(u.uninstall(p))
    assert "ai-claude-key" in done and "github-token" in done and not cache.exists()
    assert get_secret("ai-claude-key") is None and get_secret("github-token") is None
