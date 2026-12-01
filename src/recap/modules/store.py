"""Module files on this computer: the cache, content hashes, and .recapmod archives.

The cache holds every module version recap has fetched or imported, one folder each:
    <cache>/<name>/<version>-<first 12 characters of its hash>/
<cache> is %LOCALAPPDATA%\\recap\\modules (Windows), ~/Library/Caches/recap/modules (Mac),
~/.cache/recap/modules (Linux), or RECAP_MODULE_CACHE. A workspace's lock file names versions
and hashes; whatever is in the cache can be used offline.

A .recapmod file is a module packed for computers without internet: a zip of its files plus
recapmod.json (name, version, hash). Importing checks the hash, so a damaged or altered file is
refused.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from recap.errors import RecapError
from recap.modules.spec import Manifest, read_manifest

SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".venv"}
SKIP_SUFFIXES = (".pyc", ".pyo")
SKIP_NAMES = {".DS_Store", "Thumbs.db"}
ARCHIVE_SUFFIX = ".recapmod"
ARCHIVE_INFO = "recapmod.json"


def cache_root() -> Path:
    if os.environ.get("RECAP_MODULE_CACHE"):
        return Path(os.environ["RECAP_MODULE_CACHE"])
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "recap" / "modules"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "recap" / "modules"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "recap" / "modules"


def module_files(folder: Path) -> list[Path]:
    """The files that make a module (version-control and cache folders left out), sorted."""
    out = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            if f in SKIP_NAMES or f.endswith(SKIP_SUFFIXES):
                continue
            out.append(Path(root) / f)
    return sorted(out, key=lambda p: p.relative_to(folder).as_posix())


def tree_hash(folder: Path) -> str:
    """sha256 of a module's files: their paths and bytes (line endings as stored)."""
    h = hashlib.sha256()
    for p in module_files(folder):
        h.update(p.relative_to(folder).as_posix().encode() + b"\0")
        h.update(p.read_bytes())
        h.update(b"\0")
    return "sha256:" + h.hexdigest()


def cached(name: str, version: str, digest: str) -> Path | None:
    folder = cache_root() / name / f"{version}-{digest.split(':')[-1][:12]}"
    return folder if (folder / "recap-module.yaml").is_file() else None


def add_to_cache(src: Path, expected_hash: str | None = None) -> tuple[Path, Manifest, str]:
    """Copy a module folder into the cache (unless it is there). Returns (folder, manifest, hash)."""
    man = read_manifest(src)
    digest = tree_hash(src)
    if expected_hash and digest != expected_hash:
        raise RecapError(
            f"{man.name} {man.version}: its files do not match the hash recorded for it "
            f"({digest[:19]}... instead of {expected_hash[:19]}...): refusing to use it"
        )
    hit = cached(man.name, man.version, digest)
    if hit:
        return hit, man, digest
    dest = cache_root() / man.name / f"{man.version}-{digest.split(':')[-1][:12]}"
    tmp = dest.with_name(dest.name + ".partial")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for p in module_files(src):
        target = tmp / p.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
    shutil.rmtree(dest, ignore_errors=True)
    tmp.rename(dest)
    return dest, man, digest


def export_archive(folder: Path, out: Path | None = None) -> Path:
    """Pack a module as <name>-<version>.recapmod (for another computer, with no internet)."""
    from recap import __version__

    man = read_manifest(folder)
    out = Path(out) if out else Path.cwd() / f"{man.name}-{man.version}{ARCHIVE_SUFFIX}"
    if out.is_dir():
        out = out / f"{man.name}-{man.version}{ARCHIVE_SUFFIX}"
    info = {
        "name": man.name,
        "version": man.version,
        "hash": tree_hash(folder),
        "recap": __version__,
        "exported": dt.datetime.now().isoformat(timespec="seconds"),
    }
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(ARCHIVE_INFO, json.dumps(info, indent=2))
        for p in module_files(folder):
            z.write(p, f"{man.name}/{p.relative_to(folder).as_posix()}")
    return out


def archive_info(path: Path) -> dict:
    try:
        with zipfile.ZipFile(path) as z:
            return json.loads(z.read(ARCHIVE_INFO))
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError, OSError) as e:
        raise RecapError(f"{path} is not a recap module archive (.recapmod): {e}") from e


def import_archive(path: Path) -> tuple[Path, Manifest, str]:
    """Unpack a .recapmod into the cache after checking its hash. Returns (folder, manifest, hash)."""
    info = archive_info(path)
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(path) as z:
        for member in z.namelist():  # no absolute paths or ../ (a hostile archive)
            target = (Path(tmp) / member).resolve()
            if not target.is_relative_to(Path(tmp).resolve()):
                raise RecapError(f"{path}: refusing an archive with a path outside it ({member})")
        z.extractall(tmp)
        folder = Path(tmp) / info["name"]
        return add_to_cache(folder, expected_hash=info["hash"])
