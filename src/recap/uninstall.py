"""Uninstall recap: the installed program, its desktop icons and its entry in Windows' Settings >
Apps. Workspaces (images, counts, masks, settings, models) are never touched: they are the lab's
data and live wherever their folders are.

An installed copy is one made by the offline installer (packaging/): a folder holding the
environment and the `recap` launcher, which sets RECAP_LAUNCHER when it runs recap. From a
source checkout (pixi) there is nothing to uninstall but the icons; delete the folder yourself.

The program cannot delete the folder it is running from (Windows keeps running files locked), so
a small script is started that waits for recap to exit and then deletes the folder.

Optionally also removed: recap's user settings folder (Fiji location, your name, recent
workspaces, logs, icon files) and the copy of the pretrained StarDist model in ~/.keras
(shared by every recap installation on this computer, and by anything else using StarDist).
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from recap.errors import RecapError

log = logging.getLogger(__name__)

APPS_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\recap"  # (HKEY_CURRENT_USER)
STARDIST_MODEL = Path.home() / ".keras" / "models" / "StarDist2D" / "2D_versatile_fluo"


@dataclass
class Plan:
    install: Path | None  # the installed program's folder (None: running from source)
    other_versions: list[Path] = field(default_factory=list)  # older installs next to it
    icons: list[Path] = field(default_factory=list)
    apps_entry: bool = False  # Windows' Settings > Apps entry
    settings: Path | None = None  # recap's user settings folder, if it is to go
    model: Path | None = None  # the StarDist model copy, if it is to go
    ai_model: Path | None = None  # the assistant's built-in model file (with model)
    module_cache: Path | None = None  # downloaded modules (with settings)
    secrets: bool = False  # saved AI keys, Microsoft sign-in, GitHub token (with settings)

    def lines(self) -> list[str]:
        out = []
        if self.install:
            out.append(f"the program: {self.install}")
        out += [f"an older version: {p}" for p in self.other_versions]
        out += [f"desktop icon: {p}" for p in self.icons]
        if self.apps_entry:
            out.append("its entry in Settings > Apps")
        if self.settings:
            out.append(f"your recap settings (Fiji location, name, recent workspaces, logs): {self.settings}")
        if self.module_cache:
            out.append(f"downloaded modules (a cache; workspaces keep theirs): {self.module_cache}")
        if self.secrets:
            out.append("saved sign-ins: AI keys, Microsoft sign-in, GitHub token")
        if self.model:
            out.append(f"the pretrained StarDist model: {self.model}")
        if self.ai_model:
            out.append(f"the assistant's built-in AI model (about 3 GB): {self.ai_model}")
        return out


def install_folder(environ=None) -> Path | None:
    """The folder of the installed recap this process runs from, or None (a source checkout)."""
    env = os.environ if environ is None else environ
    launcher = env.get("RECAP_LAUNCHER")
    if not launcher:
        return None
    folder = Path(launcher).resolve().parent
    return folder if is_install(folder) else None


def is_install(folder: Path) -> bool:
    """A folder the offline installer made: the launcher and the unpacked environment."""
    has_launcher = (folder / "recap.bat").is_file() or (folder / "recap").is_file()
    has_env = (folder / "env").is_dir() or (folder / "activate.sh").is_file() or (folder / "activate.bat").is_file()
    return has_launcher and has_env and not (folder / "pixi.toml").exists() and not (folder / ".git").exists()


def other_versions(folder: Path) -> list[Path]:
    """Other installs next to this one: %LOCALAPPDATA%\\recap\\<version>, ~/.local/share/recap/<version>,
    ~/Applications/recap-<version>."""
    parent = folder.parent
    try:
        siblings = sorted(p for p in parent.iterdir() if p != folder and p.is_dir())
    except OSError:
        return []
    named = [p for p in siblings if parent.name == "recap" or p.name.startswith("recap-")]
    return [p for p in named if is_install(p)]


def plan(all_versions: bool = False, settings: bool = False, model: bool = False, environ=None) -> Plan:
    from recap.desktop import recorded_icons, usual_places
    from recap.fiji import settings_path

    folder = install_folder(environ)
    p = Plan(folder)
    if folder and all_versions:
        p.other_versions = other_versions(folder)
    p.icons = recorded_icons(usual_places(sys.platform))
    p.apps_entry = sys.platform == "win32" and _apps_entry_exists()
    if settings and settings_path().parent.is_dir():
        p.settings = settings_path().parent
    if settings:
        from recap.modules.store import cache_root
        from recap.secrets import get_secret, known_names

        p.module_cache = cache_root() if cache_root().is_dir() else None
        p.secrets = any(get_secret(n) for n in known_names())
    if model and STARDIST_MODEL.is_dir():
        p.model = STARDIST_MODEL
    if model:
        from recap.ai.local import MODEL, models_dir

        f = models_dir() / MODEL.file
        p.ai_model = f if f.is_file() else None
    return p


def uninstall(p: Plan, wait_for_pid: int | None = None) -> list[str]:
    """Remove what the plan lists. The program's folders are deleted by a helper script once
    process wait_for_pid (default: this one) has exited. Returns what was done, for people."""
    from recap.desktop import remove_icons

    done = []
    removed = remove_icons(p.icons)
    done += [f"removed {r}" for r in removed]
    if p.apps_entry:
        _remove_apps_entry()
        done.append("removed the entry in Settings > Apps")
    if p.model:
        shutil.rmtree(p.model, ignore_errors=True)
        done.append(f"removed {p.model}")
    if p.ai_model:
        from recap.ai.local import stop_server

        stop_server()
        p.ai_model.unlink(missing_ok=True)
        done.append(f"removed {p.ai_model}")
    if p.secrets:  # (before the settings folder: the file fallback lives there)
        from recap.secrets import forget_all

        done.append(f"forgot saved sign-ins: {', '.join(forget_all()) or 'none'}")
    if p.module_cache:
        shutil.rmtree(p.module_cache, ignore_errors=True)
        done.append(f"removed {p.module_cache}")
    if p.settings:
        _close_log_files(p.settings)
        shutil.rmtree(p.settings, ignore_errors=True)
        done.append(f"removed {p.settings}")
    folders = ([p.install] if p.install else []) + p.other_versions
    if folders:
        script = delete_later(folders, wait_for_pid or os.getpid())
        how = f"by {script.name}" + (f"; what it did: {script.with_suffix('.log')}" if sys.platform == "win32" else "")
        done.append(f"{', '.join(map(str, folders))}: deleted as soon as recap has closed ({how})")
    log.info("uninstalled: %s", "; ".join(done) or "nothing to remove")
    return done


def delete_later(folders: list[Path], pid: int, launch: bool = True) -> Path:
    """Write and start a script that waits for process pid to end, then deletes the folders (and
    their parent folder if that is left empty), then itself. Returns the script. On Windows it
    keeps a log next to it (recap-uninstall-<pid>.log): when recap closed, and each folder deleted
    or left, with the reason."""
    tmp = Path(tempfile.gettempdir())
    ready = tmp / f"recap-uninstall-{pid}.ready"
    if sys.platform == "win32":
        script = tmp / f"recap-uninstall-{pid}.cmd"
        log = tmp / f"recap-uninstall-{pid}.log"
        # Wait on recap's process itself, not on its number: Windows soon gives a closed process's
        # number to another one (5.6.0's CI: the script waited on that one). PowerShell opens the
        # process while recap still runs (recap waits for the .ready file), then waits for it to end.
        # (-Command, not a .ps1 file: execution policy does not apply to it.)
        ps_ready = str(ready).replace("'", "''")  # (a quote in a user name: O'Brien)
        wait = (
            f"$p = Get-Process -Id {pid} -ErrorAction SilentlyContinue; if ($p) {{ $null = $p.Handle }}; "
            f"Set-Content -LiteralPath '{ps_ready}' -Value ok; if ($p) {{ $p.WaitForExit() }}"
        )
        pause = "ping -n 3 127.0.0.1 >NUL"  # (about 2 s; `timeout` fails without a console)
        lines = ["@echo off", f'set "LOG={log}"',
                 f'>"%LOG%" echo %DATE% %TIME% waiting for recap (process {pid}) to close',
                 f'powershell.exe -NoProfile -NonInteractive -Command "{wait}" 2>>"%LOG%"',
                 f'del "{ready}" 2>NUL',
                 '>>"%LOG%" echo %DATE% %TIME% recap closed', "cd /d %TEMP%"]  # fmt: skip
        for i, f in enumerate(folders):  # (a file still in use: try again for about a minute)
            retry = f'if exist "{f}" (set /a n+=1 & {pause} & if %n% LSS 30 goto del_{i})'
            report = (f'if exist "{f}" (>>"%LOG%" echo %DATE% %TIME% NOT deleted, still in use: "{f}") '
                      f'else (>>"%LOG%" echo %DATE% %TIME% deleted: "{f}")')  # fmt: skip
            lines += ["set n=0", f":del_{i}", f'rmdir /s /q "{f}" 2>>"%LOG%"', retry, report]
            lines.append(f'rmdir "{f.parent}" 2>NUL')
        lines.append('del "%~f0"')
        # newline="": the lines already end in \r\n (Windows would otherwise make that \r\r\n)
        script.write_text("\r\n".join(lines) + "\r\n", encoding="ascii", errors="replace", newline="")
        cmd = ["cmd.exe", "/c", str(script)]
        flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | NEW_PROCESS_GROUP | NO_WINDOW
        kw = {"creationflags": flags, "close_fds": True}
    else:
        script = tmp / f"recap-uninstall-{pid}.sh"
        quoted = " ".join(_sh(str(f)) for f in folders)
        script.write_text(
            "#!/bin/sh\n"
            f"while kill -0 {pid} 2>/dev/null; do sleep 1; done\n"
            "cd /\n"
            f"for f in {quoted}; do\n"
            '  n=0; while [ -e "$f" ] && [ $n -lt 30 ]; do rm -rf "$f"; [ -e "$f" ] && sleep 2; n=$((n+1)); done\n'
            '  rmdir "$(dirname "$f")" 2>/dev/null\n'
            "done\n"
            'rm -f "$0"\n',
            encoding="utf-8",
        )
        script.chmod(0o755)
        cmd = ["/bin/sh", str(script)]
        kw = {"start_new_session": True}
    if launch:
        ready.unlink(missing_ok=True)
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
        if sys.platform == "win32" and pid == os.getpid():  # (stay until the script holds this process)
            deadline = time.monotonic() + 15
            while not ready.exists() and time.monotonic() < deadline:
                time.sleep(0.1)
    return script


def _sh(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def _close_log_files(folder: Path) -> None:
    """Close recap's own log file if it is in the folder being removed (Windows: open files stay)."""
    root = logging.getLogger("recap")
    for h in list(root.handlers):
        name = getattr(h, "baseFilename", "")
        if name and Path(name).resolve().is_relative_to(folder.resolve()):
            root.removeHandler(h)
            h.close()


# ---- Windows: Settings > Apps ------------------------------------------------------------------------
def _apps_entry_exists() -> bool:
    try:
        import winreg

        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPS_KEY))
        return True
    except OSError:
        return False


def _remove_apps_entry() -> None:
    import winreg

    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, APPS_KEY)
    except OSError as e:
        raise RecapError(f"Could not remove recap from Settings > Apps: {e}") from e


def apps_entry_values(launcher: Path, icon: Path, version: str) -> dict[str, str | int]:
    """What Windows shows for recap in Settings > Apps (and runs to uninstall it)."""
    from recap.desktop import PUBLISHER

    return {
        "DisplayName": "recap",
        "DisplayVersion": version,
        "Publisher": PUBLISHER,
        "InstallLocation": str(launcher.parent),
        "DisplayIcon": str(icon),
        "UninstallString": f'"{launcher}" uninstall',
        "NoModify": 1,
        "NoRepair": 1,
    }


def register_apps_entry(launcher: Path, icon: Path, version: str) -> None:
    """Add recap to Settings > Apps for this user (no administrator rights needed)."""
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, APPS_KEY) as key:
        for name, value in apps_entry_values(launcher, icon, version).items():
            kind = winreg.REG_DWORD if isinstance(value, int) else winreg.REG_SZ
            winreg.SetValueEx(key, name, 0, kind, value)


def check_not_source(p: Plan) -> None:
    if p.install is None and not (p.icons or p.apps_entry or p.settings or p.model):
        raise RecapError(
            "recap is running from a source folder (pixi), not from an installed copy, and has no desktop icon: "
            "there is nothing to uninstall. To remove a source checkout, delete its folder yourself."
        )
