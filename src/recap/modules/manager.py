"""A workspace's modules: adding, locking, syncing, loading, running, versioning and sharing them.

    lock    read recap-modules.yaml, find a version of every module that fits (and of what they
            require), and write recap-modules.lock: version, source, commit and content hash.
            Locked versions are kept unless asked to update (update=[names] or update=True).
    sync    make every locked module available on this computer, exactly as locked: from the
            cache, the workspace, an archive or (online) its git repository. Offline, a module
            that is not in the cache must be imported from a .recapmod file.
    load    import the locked modules (after sync); the pipeline module counts the images.

Modules are code that runs on the lab's computers: only modules a person added or enabled are
used, and every run records the lock it used (processed/runs/<date>/recap-modules.lock).
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from packaging.version import Version

from recap.errors import RecapError
from recap.modules import github, store, vcs
from recap.modules.api import API_VERSION, Function
from recap.modules.loader import LoadedModule, builtin_folder, load
from recap.modules.spec import (
    DEFAULT_PIPELINE,
    LOCK,
    SPEC,
    Lock,
    Locked,
    Source,
    WorkspaceModules,
    check_name,
    method_module,
    read_lock,
    read_manifest,
    read_spec,
    satisfies,
    write_lock,
    write_spec,
)

log = logging.getLogger(__name__)


@dataclass
class Method:
    """A counting method: a module's pipeline (module None: recap's own, the built-in hsv1-nuclei)."""

    id: str
    module: LoadedModule | None
    function: Function | None

    @property
    def builtin(self) -> bool:
        return self.module is None

    @property
    def title(self) -> str:
        if self.module is None:
            return "HSV-1 nuclei counting (DAPI + ICP8), recap's own"
        return self.module.manifest.title or self.id

    @property
    def options_model(self):
        return None if self.module is None else self.module.module.options_model

    @property
    def can_tune(self) -> bool:
        return self.module is None or bool(self.module.module.tuning)

    @property
    def can_train(self) -> bool:
        return self.module is None or self.module.module.train_fn is not None

    @property
    def family(self) -> str:
        """Where its trained model versions are kept (recap-data/models/<family>/vN)."""
        return f"module-{self.module.name}" if self.module is not None else ""

    def options(self, cfg) -> Any:
        """The module's validated settings for an image's settings (its recap.yaml `modules:` entry)."""
        if self.module is None:
            return None
        values = dict(module_settings(cfg, self.module.name))
        values.pop("model", None)
        return self.module.module.options(values)

    def counter(self, root: Path, preview: bool = False) -> ModuleCounter | None:
        """fn(cfg, channels, name) -> Result counting with this method (None: recap's own pipeline).
        Picklable, so worker processes can count with it too."""
        if self.module is None:
            return None
        return ModuleCounter(str(self.module.folder), self.module.hash, self.module.name, self.function.name,
                             str(root), preview)  # fmt: skip


def module_settings(cfg, module: str) -> dict:
    """A module's entry in an image's settings (recap.yaml `modules: {<module>: {...}}`, all levels)."""
    return dict((getattr(cfg, "modules", None) or {}).get(module) or {})


@dataclass
class ModuleCounter:
    """Counts one image with a module's pipeline (or its preview): builds the ImageContext (the
    module's options for this image, the model version in use) and checks the result."""

    folder: str
    digest: str
    module: str
    function: str
    root: str
    preview: bool = False

    def __call__(self, cfg, channels, name: str = "image"):
        from recap.modules.api import ImageContext
        from recap.pipeline import Result

        mod = load(Path(self.folder), self.digest).module
        settings = module_settings(cfg, self.module)
        model = settings.pop("model", None)
        model_path = None
        if model:
            model_path = Path(model) if Path(model).is_absolute() else Path(self.root) / model
        try:
            options = mod.options(settings)
        except ValueError as e:
            raise RecapError(f"{name}: the settings of module {self.module} are invalid: {e}") from e
        ctx = ImageContext(name=name, channels=channels, cfg=cfg, options=options, model_path=model_path)
        fn = mod.functions[self.function].fn
        if self.preview and mod.preview_fn is not None:
            fn = mod.preview_fn
        res = fn(ctx)
        if not isinstance(res, Result):
            raise RecapError(f"{name}: module {self.module} returned {type(res).__name__}, not a Result (make_result)")
        return res


MODULES_DIR = "modules"  # in a workspace: its own modules (modules/<name>/), archives (modules/archives/)


@dataclass
class Resolved:
    name: str
    folder: Path
    locked: Locked


class ModuleManager:
    def __init__(self, root: Path, online: bool | None = None):
        self.root = Path(root).resolve()
        self.online = (os.environ.get("RECAP_OFFLINE") != "1") if online is None else online

    # ---- the two files ---------------------------------------------------------------------------
    def spec(self) -> WorkspaceModules:
        return read_spec(self.root)

    def lock_file(self) -> Lock | None:
        return read_lock(self.root)

    def save_spec(self, spec: WorkspaceModules) -> None:
        write_spec(self.root, spec)

    def ensure_files(self) -> None:
        """A workspace without the files gets the default ones (recap's own module only)."""
        if not (self.root / SPEC).exists():
            self.save_spec(WorkspaceModules())
        if not (self.root / LOCK).exists():
            self.lock()

    # ---- resolving ---------------------------------------------------------------------------------
    def _source_folder(self, name: str, src: Source, want: Locked | None = None) -> tuple[Path, str | None]:
        """A folder holding a version of the module that fits src (the locked one, if want).
        Returns (folder, commit)."""
        kind = src.kind
        if kind == "builtin":
            folder = builtin_folder(name)
            if folder is None:
                raise RecapError(f"recap has no built-in module called {name}")
            return folder, None
        if kind == "path":
            folder = (self.root / src.path).resolve()
            if not (folder / "recap-module.yaml").is_file():
                raise RecapError(f"module {name}: no module at {src.path} (recap-module.yaml missing)")
            commit = vcs.head(folder) if vcs.is_repo(folder) and not vcs.dirty(folder) else None
            return folder, commit
        if kind == "archive":
            path = (self.root / src.archive).resolve()
            if want and (hit := store.cached(name, want.version, want.hash)):
                return hit, None
            if not path.is_file():
                raise RecapError(f"module {name}: archive {src.archive} not found")
            folder, _, _ = store.import_archive(path)
            return folder, None
        # github / git
        url = github.url(src.github) if kind == "github" else src.git
        if want is not None:
            hit = store.cached(name, want.version, want.hash)
            if hit:
                return hit, want.commit
        if not self.online:
            raise RecapError(
                f"module {name} ({src.label()}) is not on this computer and recap is offline. On a computer with "
                f"internet: `recap modules export {name}`, then here `recap modules import FILE`."
            )
        tok = github.token() if kind == "github" else None
        if want is not None and want.commit:
            ref = f"v{want.version}"
        else:
            tags = vcs.remote_tags(url, tok)
            versions = {}
            for t in tags:
                try:
                    versions[Version(t.lstrip("v"))] = t
                except ValueError:
                    continue
            fits = sorted(v for v in versions if satisfies(str(v), src.version))
            if not fits:
                raise RecapError(
                    f"module {name}: no release of {url} fits {src.version or 'any version'} "
                    f"(tags found: {', '.join(sorted(tags)) or 'none'})"
                )
            ref = versions[fits[-1]]
        with tempfile.TemporaryDirectory() as tmp:
            commit = vcs.fetch_tree(url, ref, Path(tmp), tok)
            if want is not None and want.commit and commit != want.commit:
                raise RecapError(
                    f"module {name}: tag {ref} of {url} now points to another commit "
                    f"({commit[:12]}, locked {want.commit[:12]}): someone moved the tag"
                )
            folder, _, _ = store.add_to_cache(Path(tmp), want.hash if want else None)
        return folder, commit

    def lock(self, update: bool | list[str] = False) -> Lock:
        """Write recap-modules.lock for recap-modules.yaml. Locked versions stay unless updated."""
        from recap import __version__

        spec, old = self.spec(), self.lock_file()
        out = Lock(recap=__version__, pipeline=spec.pipeline)
        for name, src in spec.modules.items():
            prev = old.modules.get(name) if old else None
            keep = (
                prev is not None
                and prev.source == src.label()
                and satisfies(prev.version, src.version)
                and not (update is True or (isinstance(update, list) and name in update))
            )
            if keep and src.kind in ("github", "git", "archive"):
                out.modules[name] = prev
                continue
            folder, commit = self._source_folder(name, src)
            man = read_manifest(folder)
            if man.name != name:
                raise RecapError(f"{src.label()} holds module {man.name}, not {name}")
            if not satisfies(man.version, src.version):
                raise RecapError(f"module {name} is version {man.version}, outside {src.version}")
            out.modules[name] = Locked(
                version=man.version,
                source=src.label(),
                hash=store.tree_hash(folder),
                commit=commit,
                requires=man.requires,
            )
        for name, lk in out.modules.items():  # what they require must be there, in range
            for req, rng in lk.requires.items():
                if req not in out.modules:
                    raise RecapError(f"module {name} needs module {req} ({rng or 'any version'}): add it")
                if not satisfies(out.modules[req].version, rng):
                    raise RecapError(f"module {name} needs {req} {rng}; the workspace has {out.modules[req].version}")
        write_lock(self.root, out)
        return out

    def check_current(self) -> Lock:
        """The lock, if it matches recap-modules.yaml (else an error saying to lock again)."""
        spec, lk = self.spec(), self.lock_file()
        if lk is None:
            if spec.modules.keys() == {DEFAULT_PIPELINE} and spec.modules[DEFAULT_PIPELINE].builtin:
                return self.lock()  # the default: locked without asking
            raise RecapError(f"{SPEC} lists modules but there is no {LOCK}: run `recap modules lock`.")
        changed = (
            set(spec.modules) ^ set(lk.modules)
            or spec.pipeline != lk.pipeline
            or any(lk.modules[n].source != s.label() for n, s in spec.modules.items())
        )
        if changed:
            raise RecapError(
                f"{SPEC} changed since {LOCK} was written: run `recap modules lock` (Modules window: Lock)."
            )
        return lk

    def sync(self) -> list[Resolved]:
        """Every locked module, available and checked against its hash."""
        lk = self.check_current()
        spec = self.spec()
        out = []
        for name, locked in lk.modules.items():
            src = spec.modules[name]
            folder, _ = self._source_folder(name, src, want=locked)
            man = read_manifest(folder)
            if src.kind == "builtin":
                if man.version != locked.version:
                    raise RecapError(
                        f"this recap's built-in {name} is version {man.version}; the workspace locked {locked.version}."
                        f" To use the new one: `recap modules lock --update {name}`."
                    )
            elif store.tree_hash(folder) != locked.hash:
                raise RecapError(
                    f"module {name} changed since it was locked ({src.label()}): lock again to use the change "
                    f"(`recap modules lock`), or undo it."
                )
            out.append(Resolved(name, folder, locked))
        return out

    # ---- loading and running -----------------------------------------------------------------------
    def load_all(self) -> dict[str, LoadedModule]:
        return {r.name: load(r.folder, r.locked.hash) for r in self.sync()}

    def methods(self) -> list[Method]:
        """Every counting method of the workspace: each pipeline of each module (recap's own first)."""
        spec = self.spec()
        out = []
        if DEFAULT_PIPELINE in spec.modules and spec.modules[DEFAULT_PIPELINE].builtin:
            out.append(Method(DEFAULT_PIPELINE, None, None))
        for name, mod in self.load_all().items():
            if name == DEFAULT_PIPELINE and spec.modules[name].builtin:
                continue
            pipes = list(mod.module.pipelines.values())
            for f in pipes:
                out.append(Method(name if len(pipes) == 1 else f"{name}:{f.name}", mod, f))
        return out

    def method(self, method: str | None = None) -> Method:
        """A counting method by name (default: the active one, `pipeline:` in recap-modules.yaml)."""
        want = method or self.spec().pipeline
        src = self.spec().modules.get(DEFAULT_PIPELINE)
        if want == DEFAULT_PIPELINE and src is not None and src.builtin:
            return Method(DEFAULT_PIPELINE, None, None)  # (without loading anything)
        found = {m.id: m for m in self.methods()}
        if want in found:
            return found[want]
        if want in found.keys() | {m.module.name for m in found.values() if m.module}:
            several = ", ".join(k for k in found if k.startswith(want + ":"))
            raise RecapError(f"module {want} has several pipelines; name one: {several}")
        raise RecapError(
            f"no counting method {want} in this workspace (methods: {', '.join(found) or 'none'}); "
            "add its module first (Modules window, or `recap modules add`)"
        )

    def pipeline_module(self) -> LoadedModule | None:
        """The active method's module if it is not recap's own (None: recap's built-in pipeline)."""
        return self.method().module

    def fingerprint(self, method: str | None = None) -> str:
        """'' for recap's own pipeline; else the method's name, version and hash (so its changes make
        the images it counted out of date)."""
        try:
            m = self.method(method)
        except RecapError:
            return f"{method or ''}=unavailable"
        if m.builtin:
            return ""
        lk = self.lock_file()
        locked = lk.modules.get(m.module.name) if lk else None
        return f"{m.id}={locked.version}:{locked.hash}" if locked else f"{m.id}=unlocked"

    def copy_lock_to(self, folder: Path) -> None:
        if (self.root / LOCK).is_file():
            shutil.copy2(self.root / LOCK, Path(folder) / LOCK)

    # ---- changing the workspace's list -------------------------------------------------------------------
    def add(self, source: str, name: str | None = None, version: str = "") -> tuple[str, Locked]:
        """source: github:OWNER/REPO, a git URL, a folder, or a .recapmod file. Adds it and locks."""
        if source.startswith("github:"):
            src = Source(github=source.split(":", 1)[1], version=version)
        elif source.startswith(("https://", "http://", "git@", "ssh://", "file://")) or source.endswith(".git"):
            src = Source(git=source, version=version)
        else:
            path = Path(source).expanduser()
            if not path.is_absolute():  # relative: in the workspace if it is there, else from here
                path = self.root / path if (self.root / path).exists() else Path.cwd() / path
            if path.suffix == store.ARCHIVE_SUFFIX:
                dest = self.root / MODULES_DIR / "archives" / path.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                if path.resolve() != dest.resolve():
                    shutil.copy2(path, dest)
                src = Source(archive=dest.relative_to(self.root).as_posix(), version=version)
                name = name or store.archive_info(dest)["name"]
            elif (path / "recap-module.yaml").is_file():
                man = read_manifest(path)
                name = name or man.name
                if not path.resolve().is_relative_to(self.root):  # a module from elsewhere: copied in
                    dest = self.root / MODULES_DIR / name
                    if dest.exists():
                        raise RecapError(f"{dest} exists already")
                    shutil.copytree(path, dest, ignore=shutil.ignore_patterns(*store.SKIP_DIRS, "*.pyc"))
                    path = dest
                src = Source(path=path.resolve().relative_to(self.root).as_posix(), version=version)
            else:
                raise RecapError(f"{source}: not github:OWNER/REPO, a git URL, a module folder or a .recapmod file")
        if name is None:
            folder, _ = self._source_folder("?", src)
            name = read_manifest(folder).name
        check_name(name)
        spec = self.spec()
        spec.modules[name] = src
        self.save_spec(spec)
        try:
            lk = self.lock(update=[name])
        except RecapError:
            spec.modules.pop(name)
            self.save_spec(spec)
            raise
        return name, lk.modules[name]

    def remove(self, name: str) -> None:
        spec = self.spec()
        if name not in spec.modules:
            raise RecapError(f"this workspace has no module {name}")
        if method_module(spec.pipeline) == name:
            raise RecapError(f"{name} is the active counting method: choose another one first")
        del spec.modules[name]
        self.save_spec(spec)
        self.lock()

    def use_pipeline(self, name: str) -> None:
        """Make a counting method the active one (what the app shows and `recap run` uses)."""
        spec = self.spec()
        if method_module(name) not in spec.modules:
            raise RecapError(f"add module {method_module(name)} first")
        before = spec.pipeline
        spec.pipeline = name
        self.save_spec(spec)
        try:
            self.lock()
            self.method(name)
        except RecapError:
            spec.pipeline = before
            self.save_spec(spec)
            self.lock()
            raise

    def status(self) -> list[dict[str, Any]]:
        """For people: each module, where it is from, its locked version and what it offers."""
        spec, lk = self.spec(), self.lock_file()
        rows = []
        for name, src in spec.modules.items():
            locked = lk.modules.get(name) if lk else None
            row = {
                "name": name,
                "source": src.label(),
                "wanted": src.version or "any",
                "pipeline": name == method_module(spec.pipeline),  # (the active method's module)
                "version": locked.version if locked else None,
                "commit": (locked.commit or "")[:12] if locked else "",
                "state": "locked" if locked and locked.source == src.label() else "not locked",
                "title": "",
                "pipelines": [],
                "analyses": [],
                "api": None,
                "error": None,
            }
            try:
                folder, _ = self._source_folder(name, src, want=locked)
                man = read_manifest(folder)
                row["title"] = man.title or man.description
                row["api"] = man.api
                if locked and src.kind not in ("builtin",) and store.tree_hash(folder) != locked.hash:
                    row["state"] = "changed since locked"
                mod = load(folder, store.tree_hash(folder))
                row["pipelines"], row["analyses"] = list(mod.module.pipelines), list(mod.module.analyses)
            except RecapError as e:
                row["error"] = str(e)
            rows.append(row)
        return rows

    # ---- analyses ------------------------------------------------------------------------------
    def run_analysis(
        self,
        ws,
        module: str,
        analysis: str,
        shas: list[str],
        params: dict | None = None,
        method: str | None = None,
        source: str = "auto",
    ) -> list[dict]:
        """Run a module's analysis on images; each result saved in the image's folder under
        modules/<module>/<source>/ (<analysis>.json, and .csv for a table), where source is
        "corrected" or the counting method whose results it used. Returns one summary per image.
        source: "auto" (the image's corrected mask if it has one, else the method's latest run),
        "corrected" or "run"; method: the counting method (default: the active one)."""
        from recap.modules.api import normalise_output

        mods = self.load_all()
        if module not in mods:
            raise RecapError(f"this workspace has no module {module} (add it in the Modules window)")
        fn = mods[module].module.analyses.get(analysis)
        if fn is None:
            raise RecapError(
                f"module {module} has no analysis {analysis} (it has: {', '.join(mods[module].module.analyses)})"
            )
        p = fn.options(params)
        out = []
        from recap.modules.spec import method_folder_name

        method = method or self.spec().pipeline
        n_counts: dict[str, int] = {}
        for c in ws.counts():
            n_counts[c.sha256] = n_counts.get(c.sha256, 0) + 1
        for sha in shas:
            ctx = image_context(ws, sha, p, method=method, source=source)
            res = normalise_output(fn.fn(ctx))
            used = "corrected" if ctx.source.startswith("corrected") else method_folder_name(method)
            folder = ws.image_folder(sha) / "modules" / module / used
            folder.mkdir(parents=True, exist_ok=True)
            numbers = {k: _plain(v) for k, v in res.numbers.items()}
            record = {
                "image": ctx.name,
                "module": module,
                "version": mods[module].manifest.version,
                "analysis": analysis,
                "params": p.model_dump(mode="json") if p else {},
                "source": ctx.source,  # the mask and table it used, which belong together
                "manual_counts": n_counts.get(sha, 0),
                "numbers": numbers,
            }
            (folder / f"{analysis}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
            if res.table is not None:
                res.table.to_csv(folder / f"{analysis}.csv", index=False)
                record["table"] = str(ws.rel(folder / f"{analysis}.csv"))
            out.append(record)
        return out

    # ---- making and versioning modules ---------------------------------------------------------------------
    def new(
        self, name: str, title: str = "", where: Path | None = None, who: str | None = None, add: bool = False
    ) -> Path:
        """A new module from the template, as a git repository with a first commit; with add, also
        one of the workspace's modules (so it can be tested, run and released straight away)."""
        check_name(name)
        folder = Path(where) if where else self.root / MODULES_DIR / name
        if folder.exists():
            raise RecapError(f"{folder} exists already")
        template = Path(__file__).parent / "template"
        shutil.copytree(template, folder, ignore=shutil.ignore_patterns("__pycache__"))
        for p in [
            folder / "recap-module.yaml",
            folder / "skills" / "TEMPLATE" / "SKILL.md",
            folder / "module.py",
            folder / "tests" / "test_module.py",
        ]:
            p.write_text(
                p.read_text(encoding="utf-8")
                .replace("TEMPLATE_TITLE", title or name)
                .replace("TEMPLATE_API", str(API_VERSION))
                .replace("TEMPLATE", name),
                encoding="utf-8",
            )
        (folder / "skills" / "TEMPLATE").rename(folder / "skills" / name)
        vcs.commit(folder, f"New module {name}", who)
        if add:
            try:
                self.add(str(folder))
            except Exception:
                shutil.rmtree(folder, ignore_errors=True)
                raise
        return folder


def module_folder(ws_root: Path, name: str) -> Path:
    """The folder of a workspace's own module (path source), for editing, testing and versioning."""
    mm = ModuleManager(ws_root)
    src = mm.spec().modules.get(name)
    if src is not None and src.kind == "path":
        return (mm.root / src.path).resolve()
    folder = mm.root / MODULES_DIR / name
    if (folder / "recap-module.yaml").is_file():
        return folder
    raise RecapError(f"{name} is not one of this workspace's own modules (modules/{name})")


def check_skills(folder: Path) -> list[str]:
    """Problems with a module's SKILL.md files (Agent Skills format), which assistants would
    otherwise skip without saying: frontmatter YAML, name (= its folder; lower case, single
    hyphens, at most 64 characters) and description (at most 1024 characters)."""
    import re

    import yaml

    man = read_manifest(folder)
    sd = folder / (man.skills or "skills")
    problems = []
    for d in sorted(p for p in sd.iterdir() if p.is_dir()) if sd.is_dir() else []:
        f = d / "SKILL.md"
        if not f.is_file():
            problems.append(f"{d.name}: no SKILL.md")
            continue
        m = re.match(r"---\n(.*?)\n---\n", f.read_text(encoding="utf-8"), re.S)
        try:
            meta = yaml.safe_load(m.group(1)) if m else None
        except yaml.YAMLError as e:
            problems.append(f"{d.name}/SKILL.md: invalid frontmatter ({str(e).splitlines()[0]}; quote the description)")
            continue
        if not isinstance(meta, dict):
            problems.append(f"{d.name}/SKILL.md: starts without a --- frontmatter --- block")
            continue
        if (
            meta.get("name") != d.name
            or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", str(meta.get("name")))
            or len(d.name) > 64
        ):
            problems.append(f"{d.name}/SKILL.md: name must be {d.name!r} (lower case, single hyphens, <= 64)")
        if not meta.get("description") or len(str(meta["description"])) > 1024:
            problems.append(f"{d.name}/SKILL.md: a description (at most 1024 characters) is needed")
    return problems


def run_module_tests(folder: Path, timeout: int = 600) -> tuple[bool, str]:
    """Check a module's skills and run its tests (pytest, in a separate process). Returns (passed, output)."""
    man = read_manifest(folder)
    problems = check_skills(folder)
    if problems:
        return False, "Skill files to fix:\n" + "\n".join(f"- {p}" for p in problems)
    tests = folder / (man.tests or "tests")
    if not tests.is_dir() or not any(tests.glob("test_*.py")):
        return False, f"module {man.name} has no tests ({man.tests}/test_*.py): every module needs at least one."
    env = {**os.environ, "RECAP_MODULE_UNDER_TEST": str(folder)}
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "-W",
        "ignore::DeprecationWarning",
        "--rootdir",
        str(folder),
        str(tests),
    ]
    try:
        r = subprocess.run(cmd, cwd=folder, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, f"the tests took longer than {timeout} s"
    return r.returncode == 0, (r.stdout + r.stderr)[-6000:]


def release(folder: Path, version: str, who: str | None = None) -> str:
    """Set the module's version, commit and tag it v<version> (after its tests pass)."""
    import re

    Version(version)
    ok, out = run_module_tests(folder)
    if not ok:
        raise RecapError(f"not released: the tests fail.\n{out}")
    man_path = folder / "recap-module.yaml"
    text = man_path.read_text(encoding="utf-8")
    man_path.write_text(re.sub(r"(?m)^version:.*$", f"version: {version}", text, count=1), encoding="utf-8")
    vcs.commit(folder, f"Version {version}", who)
    return vcs.tag(folder, version)


def publish(folder: Path, repo: str, private: bool = True) -> str:
    """Push a module (its commits and version tags) to GitHub owner/repo, creating the repository."""
    tok = github.token()
    if not tok:
        raise RecapError("no GitHub token: `recap modules github-login` (or set GITHUB_TOKEN, or `gh auth login`)")
    man = read_manifest(folder)
    if vcs.dirty(folder):
        raise RecapError(f"{man.name} has uncommitted changes: release a version first")
    tags = vcs.tags(folder)
    if not tags:
        raise RecapError(f"{man.name} has no released version yet: `recap modules release {man.name} 1.0.0`")
    github.ensure_repo(repo, tok, man.description or man.title, private)
    from dulwich.repo import Repo

    with Repo(str(folder)) as r:
        branch = r.refs.follow(b"HEAD")[0][-1].decode()
    vcs.push(folder, github.url(repo), tok, [branch] + [f"refs/tags/{t}" for t in tags])
    return f"https://github.com/{repo}"


def image_context(ws, sha: str, params=None, method: str | None = None, source: str = "auto"):
    """An ImageContext for one of a workspace's images: its channels, settings, and a mask with the
    table that belongs to it. source "auto": the image's corrected mask if it has one (its table
    measured by recap, VRC from the person's marks or else recap's call), else the latest run of
    the counting method (default: the active one), whose mask and table were made together;
    "corrected" or "run" to choose."""
    from recap.corrected import mask_and_table
    from recap.io import load_channels
    from recap.modules.api import ImageContext

    path = ws.image_path(sha)
    try:
        cfg = ws.resolve(sha).cfg
    except (RecapError, ValueError):
        cfg = None
    channels = load_channels(path)
    labels, table, used, marks = mask_and_table(ws, sha, channels, cfg, method, source)
    return ImageContext(
        name=path.name,
        channels=channels,
        cfg=cfg,
        labels=labels,
        table=table,
        path=path,
        sha256=sha,
        params=params,
        source=used,
        vrc_marks=marks,
    )


def _plain(v: Any) -> Any:
    return v.item() if hasattr(v, "item") else v


def preview(ws, sha: str, method: str, values: dict | None = None):
    """A module method's preview of one image (its @MODULE.preview, else its pipeline) with unsaved
    setting changes (values: {"modules.<module>.<option>": value}); for the Settings tab."""
    from recap import levels
    from recap.config import PipelineConfig
    from recap.io import load_channels

    m = ModuleManager(ws.root).method(method)
    if m.builtin:
        raise RecapError("recap's own method has its own preview (the Settings tab's guided steps)")
    cfg = ws.resolve(sha).cfg
    if values:
        d = cfg.model_dump(mode="json")
        for k, v in values.items():
            levels.set_path(d, k, v)
        cfg = PipelineConfig.model_validate(d)
    img = load_channels(ws.image_path(sha), cfg.input.exclude_regions)
    return m.counter(ws.root, preview=True)(cfg, img, ws.image_path(sha).name)
