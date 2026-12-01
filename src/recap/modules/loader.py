"""Importing a module's code (its entry file, with the module folder as a Python package)."""

from __future__ import annotations

import importlib.util
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from packaging.specifiers import SpecifierSet
from packaging.version import Version

from recap.errors import RecapError
from recap.modules.api import Module
from recap.modules.spec import Manifest, read_manifest

BUILTIN_DIR = Path(__file__).parent / "builtin"
_loaded: dict[tuple[str, str], LoadedModule] = {}


def package_name(name: str, digest: str) -> str:
    return f"recap_module_{re.sub(r'[^a-z0-9]', '_', name)}_{digest.split(':')[-1][:10]}"


@dataclass
class LoadedModule:
    manifest: Manifest
    folder: Path
    module: Module
    hash: str

    @property
    def name(self) -> str:
        return self.manifest.name

    @property
    def package(self) -> str:
        """The Python package its module.py was imported as."""
        return package_name(self.manifest.name, self.hash)

    def skills_dir(self) -> Path | None:
        d = self.folder / self.manifest.skills if self.manifest.skills else None
        return d if d is not None and d.is_dir() else None


def builtin_folder(name: str) -> Path | None:
    folder = BUILTIN_DIR / name
    return folder if (folder / "recap-module.yaml").is_file() else None


def builtin_names() -> list[str]:
    return sorted(p.name for p in BUILTIN_DIR.iterdir() if (p / "recap-module.yaml").is_file())


def check_compatible(man: Manifest) -> None:
    from recap import __version__
    from recap.modules.api import API_VERSION, OLDEST_API

    if man.api > API_VERSION:
        raise RecapError(
            f"module {man.name} {man.version} is written for module API {man.api}; this recap "
            f"({__version__}) has module API {API_VERSION}: update recap to use it"
        )
    if man.api < OLDEST_API:
        raise RecapError(
            f"module {man.name} {man.version} is written for module API {man.api}, which this recap "
            f"({__version__}) no longer runs (oldest: {OLDEST_API}): update the module "
            "(docs/modules.md, Module API versions)"
        )
    if Version(__version__) not in SpecifierSet(man.recap, prereleases=True):
        raise RecapError(f"module {man.name} {man.version} needs recap {man.recap}; this is recap {__version__}")
    missing = [p for p in man.python if importlib.util.find_spec(p.replace("-", "_").split("[")[0]) is None]
    if missing:
        raise RecapError(
            f"module {man.name} needs Python package(s) that recap's environment does not have: "
            f"{', '.join(missing)}. Ask whoever maintains recap to add them (pixi.toml), or use another module."
        )


def load(folder: Path, digest: str) -> LoadedModule:
    """Import a module folder (once per process for each hash)."""
    folder = Path(folder)
    man = read_manifest(folder)
    key = (man.name, digest)
    if key in _loaded:
        return _loaded[key]
    check_compatible(man)
    entry = folder / man.entry
    if not entry.is_file():
        raise RecapError(f"module {man.name}: its entry file {man.entry} is missing")
    pkg = package_name(man.name, digest)
    spec = importlib.util.spec_from_file_location(pkg, entry, submodule_search_locations=[str(folder)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[pkg] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception as e:  # noqa: BLE001  (a module's own error, shown with its name)
        sys.modules.pop(pkg, None)
        raise RecapError(f"module {man.name} {man.version} failed to load: {type(e).__name__}: {e}") from e
    module = getattr(mod, "MODULE", None)
    if not isinstance(module, Module):
        raise RecapError(f"module {man.name}: {man.entry} must define MODULE = recap.modules.api.Module()")
    _loaded[key] = LoadedModule(man, folder, module, digest)
    return _loaded[key]
