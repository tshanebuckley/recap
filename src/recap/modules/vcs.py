"""Version control for modules, with dulwich (git in pure Python: no git program needed).

Local modules (yours, or the assistant's) are git repositories: every change is a commit,
every released version a tag v<version>. recap uses this to show history and differences,
to pin a module to an exact commit in a workspace's lock file, to publish it to GitHub, and to
fetch modules from any git server.
"""

from __future__ import annotations

import io
import shutil
import tempfile
from pathlib import Path

from recap.errors import RecapError

AUTHOR = b"recap <recap@localhost>"


def _porcelain():
    from dulwich import porcelain

    return porcelain


def is_repo(folder: Path) -> bool:
    return (Path(folder) / ".git").is_dir()


def init(folder: Path) -> None:
    if not is_repo(folder):
        _porcelain().init(str(folder))
        gi = Path(folder) / ".gitignore"
        if not gi.exists():
            gi.write_text("__pycache__/\n*.pyc\n.pytest_cache/\n", encoding="utf-8")


def _author(who: str | None) -> bytes:
    return f"{who} <{who.replace(' ', '.').lower()}@recap>".encode() if who else AUTHOR


def commit(folder: Path, message: str, who: str | None = None) -> str | None:
    """Commit every change in the module (new, changed and deleted files). None if nothing changed."""
    p = _porcelain()
    init(folder)
    st = p.status(str(folder))
    staged = st.staged["add"] + st.staged["modify"] + st.staged["delete"]
    if not (st.unstaged or st.untracked or staged):
        return None
    p.add(str(folder), paths=None)  # all files (respects .gitignore)
    for f in st.unstaged:  # deleted files are not picked up by add
        name = f.decode() if isinstance(f, bytes) else f
        if not (Path(folder) / name).exists():
            try:
                p.remove(str(folder), paths=[str(Path(folder) / name)], cached=True)
            except p.Error:
                pass  # (add already recorded the deletion)
    sha = p.commit(str(folder), message=message.encode(), author=_author(who), committer=_author(who), sign=False)
    return sha.decode()


def head(folder: Path) -> str | None:
    try:
        from dulwich.repo import Repo

        with Repo(str(folder)) as r:
            return r.head().decode()
    except Exception:  # noqa: BLE001  (no repository, or no commit yet)
        return None


def dirty(folder: Path) -> bool:
    if not is_repo(folder):
        return True
    st = _porcelain().status(str(folder))
    return bool(st.unstaged or st.untracked or any(st.staged.values()))


def tag(folder: Path, version: str, message: str | None = None) -> str:
    name = f"v{version}"
    if name in tags(folder):
        raise RecapError(f"version {version} is already tagged in {folder.name}: raise the version first")
    _porcelain().tag_create(
        str(folder),
        name.encode(),
        message=(message or f"version {version}").encode(),
        annotated=True,
        author=AUTHOR,
        sign=False,
    )
    return name


def tags(folder: Path) -> list[str]:
    if not is_repo(folder):
        return []
    return sorted(t.decode() if isinstance(t, bytes) else t for t in _porcelain().tag_list(str(folder)))


def log(folder: Path, limit: int = 20) -> list[dict]:
    """[{commit, author, date, message}] newest first."""
    from dulwich.repo import Repo

    if not is_repo(folder) or head(folder) is None:
        return []
    out = []
    with Repo(str(folder)) as r:
        for entry in r.get_walker(max_entries=limit):
            c = entry.commit
            out.append(
                {
                    "commit": c.id.decode()[:12],
                    "author": c.author.decode(errors="replace"),
                    "date": c.commit_time,
                    "message": c.message.decode(errors="replace").strip(),
                }
            )
    return out


def diff(folder: Path) -> str:
    """Uncommitted changes as a unified diff (new files in full)."""
    import difflib

    from dulwich.repo import Repo

    out = []
    if not is_repo(folder) or head(folder) is None:
        for f in sorted(p for p in Path(folder).rglob("*") if p.is_file() and ".git" not in p.parts):
            out += _file_diff(difflib, "", f.read_text(encoding="utf-8", errors="replace"), f.relative_to(folder))
        return "".join(out)
    st = _porcelain().status(str(folder))
    names = {(x.decode() if isinstance(x, bytes) else x) for x in st.unstaged + st.untracked}
    with Repo(str(folder)) as r:
        tree = r[r[r.head()].tree]
        for name in sorted(names):
            try:
                _, sha = tree.lookup_path(r.object_store.__getitem__, name.encode())
                old = r[sha].data.decode(errors="replace")
            except KeyError:
                old = ""
            p = Path(folder) / name
            new = p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""
            out += _file_diff(difflib, old, new, Path(name))
    return "".join(out)


def _file_diff(difflib, old: str, new: str, rel: Path) -> list[str]:
    return list(
        difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/{rel.as_posix()}", f"b/{rel.as_posix()}")
    )


def remote_tags(url: str, token: str | None = None) -> dict[str, str]:
    """{tag: commit} of a remote repository."""
    p = _porcelain()
    kw = _auth(url, token)
    try:
        refs = p.ls_remote(url, include_tags=True, **kw)
    except Exception as e:  # noqa: BLE001
        raise RecapError(f"could not reach {url}: {e}") from e
    refs = getattr(refs, "refs", refs)
    out = {}
    for ref, sha in refs.items():
        ref = ref.decode() if isinstance(ref, bytes) else ref
        if ref.startswith("refs/tags/"):
            name = ref[len("refs/tags/") :]
            peeled = name.endswith("^{}")
            name = name.removesuffix("^{}")
            if peeled or name not in out:
                out[name] = sha.decode() if isinstance(sha, bytes) else sha
    return out


def fetch_tree(url: str, ref: str, dest: Path, token: str | None = None) -> str:
    """Clone url at tag/branch ref into dest (files only, no .git). Returns the commit."""
    p = _porcelain()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            repo = p.clone(url, tmp, branch=ref.encode(), depth=1, errstream=io.BytesIO(), **_auth(url, token))
        except Exception as e:  # noqa: BLE001
            raise RecapError(f"could not fetch {url} at {ref}: {e}") from e
        obj = repo[repo.head()]
        while obj.type_name == b"tag":  # an annotated tag: the commit it points to
            obj = repo[obj.object[1]]
        commit = obj.id.decode()
        repo.close()
        shutil.rmtree(Path(tmp) / ".git", ignore_errors=True)
        shutil.copytree(tmp, dest, dirs_exist_ok=True)
    return commit


def push(folder: Path, url: str, token: str, refs: list[str]) -> None:
    try:
        _porcelain().push(str(folder), url, [r.encode() for r in refs], errstream=io.BytesIO(), **_auth(url, token))
    except Exception as e:  # noqa: BLE001
        raise RecapError(f"could not push to {url}: {e}") from e


def _auth(url: str, token: str | None) -> dict:
    if token and url.startswith("https://"):
        return {"username": "x-access-token", "password": token}
    return {}
