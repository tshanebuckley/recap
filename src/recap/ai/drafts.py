"""Module drafts: modules the assistant (or a person) is writing or changing, not yet used by
anything.

A draft lives in the workspace's modules/drafts/<name>/ as a git repository (every change the
assistant makes is a commit, so it can be reviewed and undone). A draft runs nowhere but in its
tests (made-up images, a separate process) until it is enabled: its tests must pass, then it
becomes modules/<name>/ (or replaces it, for a change to an existing module), is released as a
version (commit + tag) and locked in recap-modules.lock.

When the assistant starts a draft, recap asks the person once whether to enable it
automatically as soon as its tests pass, or to let them review it first (modules/drafts/
drafts.json keeps the answer; it can be changed in the Modules window or with `recap ai drafts
auto`). People who trust the assistant need not read code; people who want to, can.
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
from pathlib import Path

from recap.errors import RecapError
from recap.modules import vcs
from recap.modules.manager import MODULES_DIR, ModuleManager, release, run_module_tests
from recap.modules.spec import check_name, read_manifest

DRAFTS = "drafts"
CHOICES = "drafts.json"  # in modules/drafts/: per draft, enable automatically?, who chose, what it changes
MAX_FILE = 200_000  # bytes the assistant may write in one file


def drafts_dir(root: Path) -> Path:
    return Path(root) / MODULES_DIR / DRAFTS


def draft_folder(root: Path, name: str) -> Path:
    check_name(name)
    folder = drafts_dir(root) / name
    if not (folder / "recap-module.yaml").is_file():
        raise RecapError(f"no draft called {name} (create it first)")
    return folder


def list_drafts(root: Path) -> list[dict]:
    root = Path(root)
    out = []
    d = drafts_dir(root)
    for folder in sorted(p for p in d.iterdir() if p.is_dir()) if d.is_dir() else []:
        try:
            man = read_manifest(folder)
        except RecapError as e:
            out.append({"name": folder.name, "error": str(e)})
            continue
        out.append(
            {
                "name": man.name,
                "title": man.title,
                "version": man.version,
                "changes": vcs.dirty(folder),
                "commits": len(vcs.log(folder, 200)),
                "enable_when_ready": choice(root, man.name).get("enable_when_ready", False),
                "revises": choice(root, man.name).get("revises"),
            }
        )
    return out


def _choices(root: Path) -> dict:
    p = drafts_dir(root) / CHOICES
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def choice(root: Path, name: str) -> dict:
    """What the person chose for a draft: {"enable_when_ready": bool, "by", "at", "revises"}."""
    return _choices(root).get(name, {})


def set_choice(root: Path, name: str, enable_when_ready: bool, who: str | None = None, **extra) -> None:
    d = _choices(root)
    entry = {**d.get(name, {}), **extra, "enable_when_ready": bool(enable_when_ready), "by": who}
    entry["at"] = dt.datetime.now().isoformat(timespec="seconds")
    d[name] = entry
    p = drafts_dir(root) / CHOICES
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1), encoding="utf-8")


def _forget(root: Path, name: str) -> None:
    d = _choices(root)
    if d.pop(name, None) is not None:
        (drafts_dir(root) / CHOICES).write_text(json.dumps(d, indent=1), encoding="utf-8")


def create(root: Path, name: str, title: str = "", description: str = "", who: str | None = "assistant") -> Path:
    check_name(name)
    if (Path(root) / MODULES_DIR / name).exists():
        raise RecapError(f"the workspace already has a module {name}: choose another name")
    folder = drafts_dir(root) / name
    ModuleManager(root).new(name, title, where=folder, who=who)
    if description:
        p = folder / "recap-module.yaml"
        text = p.read_text(encoding="utf-8").replace(
            "description: What this module computes, in one or two sentences.", f"description: {description!r}"
        )
        p.write_text(text, encoding="utf-8")
        vcs.commit(folder, "Describe the module", who)
    return folder


def revise(root: Path, module: str, who: str | None = "assistant") -> Path:
    """A draft that changes one of the workspace's own modules (a folder in modules/, with its
    history): a copy to edit; enabling it replaces the module and releases the next version."""
    from recap.modules.manager import module_folder

    check_name(module)
    folder = drafts_dir(root) / module
    if (folder / "recap-module.yaml").is_file():
        return folder  # (a change already under way)
    src = module_folder(Path(root), module)
    if not Path(src).resolve().is_relative_to((Path(root) / MODULES_DIR).resolve()):
        raise RecapError(f"{module} is not kept in this workspace's modules/ folder: it cannot be changed here")
    if not vcs.is_repo(src) or vcs.dirty(src):
        raise RecapError(f"modules/{module} has changes that are not released: release them first")
    shutil.copytree(src, folder)
    return folder


def _inside(folder: Path, rel: str) -> Path:
    p = (folder / rel).resolve()
    if not p.is_relative_to(folder.resolve()) or ".git" in Path(rel).parts:
        raise RecapError(f"{rel}: only files inside the draft can be written")
    return p


def write_file(root: Path, name: str, rel: str, content: str, who: str | None = "assistant") -> str:
    folder = draft_folder(root, name)
    if len(content.encode()) > MAX_FILE:
        raise RecapError(f"{rel} is too large for a module file ({MAX_FILE // 1000} kB at most)")
    p = _inside(folder, rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    sha = vcs.commit(folder, f"Write {rel}", who)
    return sha or "unchanged"


def delete_file(root: Path, name: str, rel: str, who: str | None = "assistant") -> None:
    folder = draft_folder(root, name)
    p = _inside(folder, rel)
    if rel in ("recap-module.yaml",) or not p.is_file():
        raise RecapError(f"{rel} cannot be deleted")
    p.unlink()
    vcs.commit(folder, f"Delete {rel}", who)


def read_file(root: Path, name: str, rel: str) -> str:
    p = _inside(draft_folder(root, name), rel)
    if not p.is_file():
        raise RecapError(f"{rel} does not exist in draft {name}")
    return p.read_text(encoding="utf-8", errors="replace")


def files(root: Path, name: str) -> list[str]:
    from recap.modules.store import module_files

    folder = draft_folder(root, name)
    return [p.relative_to(folder).as_posix() for p in module_files(folder) if p.name != ".gitignore"]


def test(root: Path, name: str) -> tuple[bool, str]:
    return run_module_tests(draft_folder(root, name))


def next_version(root: Path, name: str) -> str:
    """The version enabling would give: 0.1.0 for a new module, the next minor one for a change."""
    from packaging.version import Version

    target = Path(root) / MODULES_DIR / name
    if not (target / "recap-module.yaml").is_file():
        return "0.1.0"
    v = Version(read_manifest(target).version)
    return f"{v.major}.{v.minor + 1}.0"


def enable(root: Path, name: str, version: str | None = None, who: str | None = None, automatic: bool = False) -> str:
    """The draft becomes the workspace's module (tests must pass): a new module, or the next
    version of the module it changes. automatic: because the person chose so when it was started."""
    folder = draft_folder(root, name)
    target = Path(root) / MODULES_DIR / name
    revises = choice(root, name).get("revises")
    if target.exists() and revises != name:
        raise RecapError(f"modules/{name} exists already")
    version = version or next_version(root, name)
    ok, out = run_module_tests(folder)
    if not ok:
        raise RecapError(f"not enabled: the draft's tests fail.\n{out}")
    old = target.with_name(f".{name}.replaced")
    if revises:
        shutil.rmtree(old, ignore_errors=True)
        shutil.move(str(target), str(old))
    shutil.move(str(folder), str(target))
    try:
        release(target, version, who)
        mm = ModuleManager(root)
        if name in mm.spec().modules:
            mm.lock(update=[name])
        else:
            mm.add(str(target))
    except RecapError:
        shutil.move(str(target), str(folder))
        if revises:
            shutil.move(str(old), str(target))
        raise
    shutil.rmtree(old, ignore_errors=True)
    entry = choice(root, name)
    _forget(root, name)
    _record(root, name, version, who, automatic, entry)
    return version


def _record(root: Path, name: str, version: str, who, automatic: bool, entry: dict) -> None:
    """recap-data/ai/enabled.jsonl: which modules the assistant wrote, how each was enabled."""
    log = Path(root) / "recap-data" / "ai" / "enabled.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    line = {
        "module": name,
        "version": version,
        "at": dt.datetime.now().isoformat(timespec="seconds"),
        "how": "automatically, when its tests passed" if automatic else "by a person",
        "chosen_by": entry.get("by") if automatic else who,
        "changed_module": bool(entry.get("revises")),
    }
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def discard(root: Path, name: str) -> None:
    shutil.rmtree(draft_folder(root, name))
    _forget(root, name)
