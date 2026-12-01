"""The files that say which modules exist and which a workspace uses.

recap-module.yaml (in each module):

    name: cell-area                 lower case, digits and dashes
    version: 1.2.0                  semantic version; a release is tagged v1.2.0 in its git repository
    title: Cell area
    description: Area of each nucleus and of the cell around it.
    api: 1                          the module API it is written for (recap.modules.api.API_VERSION)
    recap: ">=5.6"                  the recap versions it works with
    entry: module.py                the file that defines MODULE
    requires: {other-module: ">=1.0"}   modules it needs
    python: [scikit-image]          Python packages it imports (checked, not installed: recap
                                    runs offline, so they must be in recap's environment)
    skills: skills                  folder of SKILL.md folders for the assistant
    tests: tests                    folder of pytest tests

recap-modules.yaml (in each workspace; you edit it, or recap does with `recap modules add`):

    pipeline: hsv1-nuclei           the active counting method: what the app shows and `recap run`
                                    uses unless told otherwise (a module, or module:pipeline when
                                    the module has several). Every method keeps its own results.
    modules:
      hsv1-nuclei: {builtin: true}                          comes with recap
      cell-area: {github: lab/recap-cell-area, version: ">=1.2,<2"}   GitHub releases (tags v1.2.0, ...)
      other: {git: https://git.example.org/x.git, version: "1.*"}     any git repository
      mine: {path: modules/mine}                            a folder in the workspace (yours, or the assistant's)
      shared: {archive: modules/archives/shared-1.0.0.recapmod}       a file someone gave you

recap-modules.lock (written by recap; keep it with the workspace's settings): the exact
version, commit and content hash of every module, so an experiment reruns with exactly the same
code on any computer, offline too (`recap modules sync`).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion, Version
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from recap.errors import RecapError

MANIFEST = "recap-module.yaml"
SPEC = "recap-modules.yaml"
LOCK = "recap-modules.lock"
LOCK_VERSION = 1
DEFAULT_PIPELINE = "hsv1-nuclei"


def method_module(method: str) -> str:
    """The module of a counting method ("module" or "module:pipeline")."""
    return method.split(":", 1)[0]


def method_folder_name(method: str) -> str:
    """A method as a folder name (no ':' on Windows)."""
    return method.replace(":", "+")


NAME_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")


def check_name(name: str) -> str:
    if not NAME_RE.match(name or ""):
        raise ValueError(f"module names are lower case letters, digits and dashes (like cell-area), not {name!r}")
    return name


def check_specifier(s: str) -> str:
    try:
        SpecifierSet(s)
    except InvalidSpecifier as e:
        raise ValueError(f"not a version range: {s!r} (examples: '>=1.2', '>=1,<2', '==1.0.3')") from e
    return s


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    version: str
    title: str = ""
    description: str = ""
    api: int = Field(1, ge=1)  # the module API it is written for (1 when missing: written for recap 5.6)
    recap: str = ">=5.6"
    entry: str = "module.py"
    requires: dict[str, str] = Field(default_factory=dict)
    python: list[str] = Field(default_factory=list)
    skills: str | None = "skills"
    tests: str | None = "tests"
    authors: list[str] = Field(default_factory=list)
    license: str | None = None

    _name = field_validator("name")(lambda cls, v: check_name(v))
    _recap = field_validator("recap")(lambda cls, v: check_specifier(v))

    @field_validator("version")
    @classmethod
    def _version(cls, v: str) -> str:
        try:
            Version(v)
        except InvalidVersion as e:
            raise ValueError(f"not a version: {v!r} (use 1.0.0)") from e
        return v

    @field_validator("requires")
    @classmethod
    def _requires(cls, v: dict[str, str]) -> dict[str, str]:
        for k, s in v.items():
            check_name(k)
            check_specifier(s or "")
        return v


def read_manifest(folder: Path) -> Manifest:
    path = Path(folder) / MANIFEST
    if not path.is_file():
        raise RecapError(f"{folder} is not a recap module: no {MANIFEST}")
    try:
        return Manifest.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    except (yaml.YAMLError, ValueError) as e:
        raise RecapError(f"{path}: {e}") from e


class Source(BaseModel):
    """Where a workspace gets a module from: exactly one of builtin, path, archive, github, git."""

    model_config = ConfigDict(extra="forbid")
    builtin: bool = False
    path: str | None = None
    archive: str | None = None
    github: str | None = None  # owner/repo
    git: str | None = None  # any git URL
    version: str = ""  # a version range, for github/git (and checked for the others)

    _version = field_validator("version")(lambda cls, v: check_specifier(v))

    @model_validator(mode="after")
    def _one(self) -> Source:
        given = [k for k in ("builtin", "path", "archive", "github", "git") if getattr(self, k)]
        if len(given) != 1:
            raise ValueError("give exactly one of builtin, path, archive, github or git")
        if self.github and not re.match(r"^[\w.-]+/[\w.-]+$", self.github):
            raise ValueError(f"github: OWNER/REPO, not {self.github!r}")
        return self

    @property
    def kind(self) -> str:
        return next(k for k in ("builtin", "path", "archive", "github", "git") if getattr(self, k))

    def label(self) -> str:
        k = self.kind
        return "built in" if k == "builtin" else f"{k}: {getattr(self, k)}"


class WorkspaceModules(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pipeline: str = DEFAULT_PIPELINE
    modules: dict[str, Source] = Field(default_factory=lambda: {DEFAULT_PIPELINE: Source(builtin=True)})

    @model_validator(mode="after")
    def _pipeline_listed(self) -> WorkspaceModules:
        for k in self.modules:
            check_name(k)
        if method_module(self.pipeline) not in self.modules:
            raise ValueError(f"pipeline: {self.pipeline} is not a method of the modules listed")
        return self


class Locked(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str
    source: str  # Source.label()
    hash: str  # sha256 of the module's files (store.tree_hash)
    commit: str | None = None  # git commit (github/git, and path modules in a git repository)
    requires: dict[str, str] = Field(default_factory=dict)


class Lock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lock_version: int = LOCK_VERSION
    recap: str = ""
    pipeline: str = DEFAULT_PIPELINE
    modules: dict[str, Locked] = Field(default_factory=dict)


SPEC_HEADER = """\
# Modules this workspace uses (recap 5.6+). recap-modules.lock pins their exact versions:
# change this file, then `recap modules lock` (or the Modules window). See docs/modules.md.
"""
LOCK_HEADER = "# Written by recap: the exact modules this workspace uses. Do not edit; keep it with the workspace.\n"


def read_spec(root: Path) -> WorkspaceModules:
    path = Path(root) / SPEC
    if not path.is_file():
        return WorkspaceModules()
    try:
        return WorkspaceModules.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    except (yaml.YAMLError, ValueError) as e:
        raise RecapError(f"{path}: {e}") from e


def _dump(d: dict[str, Any]) -> str:
    return yaml.safe_dump(d, sort_keys=False, default_flow_style=False, allow_unicode=True)


def write_spec(root: Path, spec: WorkspaceModules) -> Path:
    path = Path(root) / SPEC
    mods = {k: {f: v for f, v in s.model_dump().items() if v not in (None, False, "")} for k, s in spec.modules.items()}
    path.write_text(SPEC_HEADER + _dump({"pipeline": spec.pipeline, "modules": mods}), encoding="utf-8")
    return path


def read_lock(root: Path) -> Lock | None:
    path = Path(root) / LOCK
    if not path.is_file():
        return None
    try:
        lock = Lock.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    except (yaml.YAMLError, ValueError) as e:
        raise RecapError(f"{path} is damaged ({e}): run `recap modules lock` to write it again") from e
    if lock.lock_version > LOCK_VERSION:
        raise RecapError(f"{path} was written by a newer recap (lock version {lock.lock_version}): update recap")
    return lock


def write_lock(root: Path, lock: Lock) -> Path:
    path = Path(root) / LOCK
    path.write_text(LOCK_HEADER + _dump(lock.model_dump(exclude_none=True)), encoding="utf-8")
    return path


def satisfies(version: str, spec: str) -> bool:
    return not spec or Version(version) in SpecifierSet(spec, prereleases=True)
