# Writing recap modules

A module is a folder of Python code that recap loads into a workspace: an **analysis** (numbers
or a table computed from an image's results), a **pipeline** (a way of counting an image: a
*counting method*, next to recap's own), or both, with **skill files** that tell the assistant
how to use it and **tests**. A pipeline can come with its own **settings**, a fast **preview**,
a **tuning** space and **training**, so the app's Settings tab, Tuning and Training work for it
as they do for recap's own method. recap's own counting is the built-in module `hsv1-nuclei`
(`src/recap/modules/builtin/hsv1-nuclei/`), every new workspace uses it, and it is a working
example of everything on this page.

For using modules (adding, pinning, sharing, the Modules window) see the user guide,
[page 9](guide/09-modules-and-assistant.md). This page is for writing them.

## A module's folder

```
vrc-area/
├── recap-module.yaml      what it is (the manifest)
├── module.py              the code (entry)
├── skills/vrc-area/SKILL.md   how the assistant should use it (Agent Skills format)
└── tests/test_module.py   pytest tests, run before every release and before enabling
```

`recap modules new NAME` (or **Modules > New module...**) makes this from
`src/recap/modules/template/`, starts a git repository in it and adds it to the workspace.

### recap-module.yaml

```yaml
name: vrc-area                 # lower case, digits and single dashes; the folder's name
version: 1.0.0                 # MAJOR.MINOR.PATCH (set by `recap modules release`)
title: Area of VRC+ nuclei
description: Mean and total area of the VRC+ nuclei of each image.
api: 1                         # the module API it is written for (see Module API versions)
recap: ">=5.6"                 # recap versions it works with
entry: module.py
requires: {}                   # other modules it needs, e.g. {hsv1-nuclei: ">=1.0"}
python: []                     # Python packages it imports that recap does not install, e.g. [cellpose]
skills: skills
tests: tests
authors: [Shane Buckley]
license: MIT
```

recap refuses a module whose `api`, `recap` range, `requires` or `python` packages are not met
here, and says which. Modules cannot install packages: add one to recap's dependencies (or install it
in recap's environment) first.

## The code

`module.py` makes one `Module` called `MODULE` and registers functions on it. Each function
gets an `ImageContext`:

| Attribute / method | What it is |
|---|---|
| `ctx.name` | the image's file name |
| `ctx.channels` | the image, `(channels, y, x)` |
| `ctx.channel("dapi")` | a stain by role, from the image's channel settings: `"dapi"`, `"icp8"` (or `"vrc"`), `"marker"`, or a channel number |
| `ctx.cfg` | the image's settings (`recap.config.PipelineConfig`, after workspace → batch → image) |
| `ctx.labels`, `ctx.require_labels()` | recap's mask from the image's latest run (one number per nucleus) |
| `ctx.table`, `ctx.require_table()` | the image's nucleus table (columns: [output_columns.md](output_columns.md)) |
| `ctx.params` | the analysis's options, validated (see below) |
| `ctx.options` | a pipeline's own settings for this image, validated (`Module(options=...)`, below) |
| `ctx.model_path` | the trained version in use of a pipeline that trains (`@MODULE.train`), or None |
| `ctx.source` | where an analysis's labels and table come from: `corrected mask 2 (ana)` or `<method> run <stamp>` |
| `ctx.vrc_marks` | a person's VRC marks on the corrected mask, `{label: True for VRC+, False for VRC-}` |

`require_*` raise a clear error ("run it first") when the image has no results.

**A mask and its table always belong together.** An analysis gets the image's corrected mask
if it has one, with a table recap measures from that mask (recap's measurements, plus
`vrc_call`: recap's call, `vrc_marked`: the person's mark or empty, and `infected`: the mark
where there is one, else the call); otherwise the latest run of the counting method (the active
one, or `--method`), whose mask and table were written together. Never a mask from one place
with a table from another. `--source corrected|run` (or `source=` in Python) chooses.

### An analysis

```python
import pandas as pd
from pydantic import BaseModel, Field

from recap.modules.api import ImageContext, Module

MODULE = Module()


class Options(BaseModel):
    min_area: float = Field(0, ge=0, description="Leave out nuclei smaller than this (px)")


@MODULE.analysis(description="Mean and total area of the VRC+ nuclei", params=Options)
def vrc_area(ctx: ImageContext):
    t = ctx.require_table()
    pos = t[t.infected & (t.area >= ctx.params.min_area)]
    numbers = {"vrc_pos": len(pos), "mean_area_px": float(pos.area.mean()) if len(pos) else None}
    return numbers, pd.DataFrame({"label": pos.label, "area_px": pos.area})
```

An analysis returns a dict of numbers, a DataFrame, or both (`numbers, table`). recap saves
them in the image's folder (`processed/batches/<batch>/<image>/`) as `modules/<module>/<source>/<analysis>.json` and `.csv`
(`<source>`: `corrected`, or the counting method whose run it used; the JSON also records the
source and the image's number of manual counts), shows them in the Modules window, and gives
them to the assistant (with the *numbers only* policy, only numbers and short labels). Analyses must not change recap's results.
Options come from the window's JSON box, `--param KEY=VALUE` or the assistant, and are checked
against the `params` model before the function runs.

### A pipeline: a counting method

```python
from pydantic import BaseModel, Field

from recap.explore import threshold
from recap.modules.api import Module, make_result, measure_objects


class Options(BaseModel):  # the method's settings; every field needs a default
    min_area: int = Field(30, ge=0, description="Leave out objects smaller than this (px)")


MODULE = Module(options=Options, tuning={"min_area": [10, 30, 60, 100]})


@MODULE.pipeline(description="Otsu threshold of DAPI")
def count(ctx):
    labels = threshold(ctx.channel("dapi")).labels.copy()
    for lab in range(1, labels.max() + 1):
        if (labels == lab).sum() < ctx.options.min_area:
            labels[labels == lab] = 0
    table = measure_objects(labels, ctx.channels)  # label, area, y, x, mean_ch0..., infected
    return make_result(labels, table, ctx.channels)
```

A pipeline returns a `recap.pipeline.Result` (`make_result` builds one; the table needs
`label`, `area` and `infected`), and recap saves, counts, checks and shows it like its own
results. **Every pipeline is a counting method**, named after its module (`otsu-count`), or
`module:pipeline` when a module has several (each is its own method). An image can be counted
by any number of methods and each keeps its own results: its outputs in the image's
`methods/<method>/` folder (recap's own stay in the image's folder), its counts and up-to-date
state, its run folders (each run counts with one method; `method_module` in its run log, the
lock in its folder). The **active method** (`pipeline:` in `recap-modules.yaml`; the top bar's
*Method* in the app; `recap modules use-pipeline NAME`) is what the app shows and what `recap run`
uses unless `--method NAME` (repeatable, or `all`) says otherwise. Switching changes nothing on
disk: switching back shows the earlier results again. `recap run --jobs N` counts N images at
once in worker processes, so a pipeline must not rely on anything but its arguments (module
code is imported again in each worker). Some QC checks need columns only recap's pipeline makes
(`vrc_area_fraction`, `focus_score`, `circularity`); without them those checks are skipped.

**Settings** (`Module(options=...)`): kept in `recap.yaml` under `modules: {<module>: {...}}`
for the workspace, a batch or an image, like recap's own settings (`recap settings set
modules.otsu-count.min_area=60 --batch B`), checked against the model when saved, and given to
the pipeline as `ctx.options`. Changing them makes only this module's methods out of date. The
app's Settings tab shows them as a form when the method is active, with a live preview.

**Preview** (`@MODULE.preview`, a function like the pipeline): what the Settings tab runs on
every change; give one when the pipeline is too slow for that (default: the pipeline itself).

**Tuning** (`Module(tuning={"option": [values, ...]})`): `recap tune --method NAME` (or Tuning in
the app with the method active) tries combinations of these values on the images with manual
counts and scores them as for recap's own (nuclei off by %, % VRC+ off by points).

**Training** (`@MODULE.train`):

```python
@MODULE.train
def learn(examples, out, options, progress):
    # examples: TrainingExample(name, channels, labels, vrc, cfg) per corrected image;
    # vrc: {label: True for VRC+} from the person's marks, else recap's call
    ...  # fit something, write it into the folder `out`
    return {"loss": 0.12}  # numbers to keep with the version
```

`recap train --method NAME` (or Training in the app) saves each version in
`recap-data/models/module-<module>/vN` and scores it (F1 against the corrected masks it did not
learn from, next to the method without it); `recap models use vN --method NAME` writes
`modules.<module>.model` into `recap.yaml`, and the pipeline finds that folder at
`ctx.model_path`. `recap models compare --method NAME` scores every version.

## Skill files

The assistant learns what a module is for from `skills/<name>/SKILL.md`, in the Agent Skills
format: YAML frontmatter, then instructions in Markdown.

```markdown
---
name: vrc-area
description: "Area of VRC+ nuclei: use when someone asks how big infected nuclei are."
---
# Area of VRC+ nuclei
Run `vrc_area` with run_analysis; `min_area` leaves out debris. Report the mean in px...
```

The `name` must equal the folder's name (lower case, single dashes, at most 64 characters) and
the `description` must be at most 1024 characters. Quote the description: an unquoted one
containing `: ` is invalid YAML, and assistants skip invalid skills without saying so.
`recap modules test` checks all of this. In the assistant's catalogue a module's skills are
named `<module>-<skill>`.

## Tests

`recap modules test NAME` checks the skill files, then runs the module's tests with pytest in a
separate process. Tests use made-up images, never lab data:

```python
from recap.modules.testing import load_module_under_test, synthetic_context


def test_vrc_area():
    module = load_module_under_test()  # this module, loaded the way recap loads it
    ctx = synthetic_context()  # 4 nuclei, 1 VRC+, with recap's results
    numbers, table = module.analyses["vrc_area"].run(ctx)  # options: .run(ctx, min_area=50)
    assert numbers["vrc_pos"] == 1 and len(table) == 1
```

`.run(ctx, **options)` calls the function the way recap does (options validated, defaults
filled in); `synthetic_context(with_results=False)` gives the image without results, for
testing a pipeline (`module.pipelines["count"].run(ctx)`).
Every module needs at least one test; release and enabling refuse a module whose tests fail.

## Versions, locking and sharing

| Step | Command | What happens |
|---|---|---|
| See what changed | `recap modules history NAME --diff` | its commits, versions and uncommitted changes |
| Release | `recap modules release NAME 1.1.0` | tests; version in the manifest; a commit and the tag `v1.1.0`; the workspace's lock updated |
| Publish | `recap modules publish NAME OWNER/REPO [--public]` | creates the GitHub repository if needed (private by default) and pushes commits and tags |
| Use elsewhere | `recap modules add github:OWNER/REPO --version ">=1.1,<2"` | the newest tag in the range, its commit and hash locked |
| Offline | `recap modules export NAME` / `recap modules import FILE` | a `.recapmod` file (zip with the files and their hash) |

**The two files.** `recap-modules.yaml` is what you ask for (sources and version ranges; edit
it by hand if you like); `recap-modules.lock` is what you get (exact version, source, commit
and a sha256 over every file), written by `recap modules lock` and checked on every run. A
module whose files changed since it was locked is *changed* until you lock it again (your own
modules) or `recap modules sync` restores it (everyone else's). `lock --update NAME` (or
`--update-all`) moves to the newest allowed version; plain `lock` keeps the locked versions.

**The cache.** Downloaded and imported modules are kept per computer, by hash
(`%LOCALAPPDATA%\recap\modules`, `~/Library/Caches/recap/modules`, `~/.cache/recap/modules`;
`RECAP_MODULE_CACHE` to move it), so a locked workspace opens without the network once each
module has been fetched. `RECAP_OFFLINE=1` stops recap trying the network.

**GitHub sign-in.** `recap modules github-login` saves a fine-grained token (Contents: read and
write; Administration: read and write to create repositories) in the system's password store.
`GITHUB_TOKEN`, `GH_TOKEN` or a signed-in `gh` work too. Public repositories need no token to
add.

Each module is its own git repository, handled by dulwich (no git install needed). Modules
written (or changed) by the assistant are drafts in `modules/drafts/` until they are enabled:
automatically when their tests pass, if the person chose that when the assistant started the
draft, or by a person (`recap ai drafts enable`). Enabling runs the tests, releases 0.1.0 (or,
for a change to an existing module, its next minor version, replacing it) and locks it; if the
tests fail, nothing changes. `modules/drafts/drafts.json` keeps each draft's choice and
`recap-data/ai/enabled.jsonl` how each version was enabled.

## Module API versions

What module code may use (`recap.modules.api` and `recap.modules.testing`: `Module`, its
decorators, `ImageContext` and its fields, `make_result`, `measure_objects`, ...) is the
**module API**. It has a version of its own, a whole number: `API_VERSION` in
`recap/modules/api.py`, and `recap modules list` shows which ones this recap runs. A module says
which it was written for with `api:` in recap-module.yaml (`recap modules new` and the
assistant write the current one; a manifest without it means 1, the API of recap 5.6).

| The module says | recap does |
|---|---|
| `api: N`, from `OLDEST_API` to `API_VERSION` | runs it |
| a newer API than this recap's | refuses it: *update recap* |
| an older API than `OLDEST_API` | refuses it: *update the module* |

This differs from the `recap:` range, which says which recap versions the module was tried
with. A module that says `recap: ">=5.6"` would otherwise load on a later recap whose API no
longer fits it, and fail somewhere in its code instead of with a plain message.

**For recap's developers.** Adding to the API (a new field of `ImageContext`, a new helper, a
new optional argument) keeps the version. Removing or renaming anything, or changing what it
means, raises `API_VERSION` (say so in the CHANGELOG). Where you can, keep the old behaviour
working for modules that still say the previous number, and raise `OLDEST_API` only when that
code goes. `tests/test_modules.py` lists what API 1 offers and fails if any of it disappears
while `API_VERSION` is still 1.

## Rules

- **No lab data in a module**: no images, counts or paths to them, in code, tests or history.
  A module and its repository may end up public.
- A module runs with your permissions on your computer: read modules from others before adding
  them, as you would any code.
- Results that depend on a module are reproducible only with its locked version: raise MAJOR
  when results change, MINOR for new analyses or options, PATCH for fixes that change no number.

## Where the code is

| File | Role |
|---|---|
| `src/recap/modules/api.py` | `Module`, `ImageContext`, `make_result`, `measure_objects`: what module code uses; `API_VERSION`, `OLDEST_API` |
| `src/recap/modules/spec.py` | The manifest, `recap-modules.yaml`, `recap-modules.lock` |
| `src/recap/modules/manager.py` | `ModuleManager` (add, lock, sync, run analyses, new), tests, release, publish |
| `src/recap/modules/loader.py` | Loading a module's code, compatibility checks |
| `src/recap/modules/store.py` | The cache, content hashes, `.recapmod` files |
| `src/recap/modules/vcs.py`, `github.py` | git (dulwich) and GitHub |
| `src/recap/modules/testing.py` | Made-up images and contexts for tests |
| `src/recap/cli_modules.py`, `src/recap/gui/modules_window.py` | `recap modules ...` and the Modules window |
