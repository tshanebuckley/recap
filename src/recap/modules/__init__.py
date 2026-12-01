"""recap's modules: pieces of image processing that a workspace chooses, versions and shares.

recap's own counting (DAPI + ICP8, HSV-1) is the built-in module hsv1-nuclei, used by every
workspace unless its recap-modules.yaml says otherwise. Other modules come from GitHub, any git
server, a folder in the workspace, or a .recapmod file, and are pinned by recap-modules.lock.

    api.py        what a module is made of (for module authors)
    spec.py       recap-module.yaml, recap-modules.yaml and recap-modules.lock
    manager.py    adding, locking, syncing, loading, running, releasing and publishing
    store.py      the cache on this computer, content hashes, .recapmod archives
    vcs.py        git (dulwich) for modules: commits, tags, history, fetch, push
    github.py     GitHub tokens and repositories
    loader.py     importing a module's code
    testing.py    helpers for module tests
    builtin/      modules that come with recap (hsv1-nuclei)
    template/     the starting point of `recap modules new`
"""

from recap.modules.api import ImageContext, Module, make_result, measure_objects

__all__ = ["ImageContext", "Module", "make_result", "measure_objects"]
