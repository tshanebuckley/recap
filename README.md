# recap 5.6.0

**recap: Reconstruction of Cellular Architecture and Phenotypes**

> [!WARNING]
> **Under development.** recap is research software that is still being built and validated:
> its counts have been checked against manual counts on a small number of images, on Linux, and
> features, commands and file formats may still change. Check its results against manual counts
> before relying on them, and keep copies of your images. You use recap at your own risk: as the
> [MIT license](LICENSE) states, it is provided "as is", without warranty of any kind, and the
> authors are not liable for any claim or damages arising from its use.

Nuclear segmentation, counting and HSV-1 infection scoring for fluorescence images of
neural tissue (DAPI + a viral replication compartment marker such as ICP8).

Nuclei are found in a combined image, max(DAPI, VRC), so infected nuclei whose chromatin is
pushed to the rim by replication compartments are still found whole. Each nucleus is called
VRC+ or VRC−, filtered (focus, shape, size, image border) and written to tables with a full
run log, per-image QC warnings and a count range. Manual counts (in Fiji, which recap opens, or
by clicking in recap's app) are compared with one or more segmentation methods. Hand-corrected
counts are used to tune the settings of the unsupervised steps; hand-corrected masks, later, to
train new model versions.

recap is **modular**: that counting is the built-in module `hsv1-nuclei`, which every install
has. Further modules add analyses or other ways of counting; each workspace pins the exact
versions it uses in a lock file, and modules can be shared on GitHub or as files for computers
without internet. An optional **assistant** answers questions about a workspace, makes changes
only after you agree, and can write new modules (enabled automatically when their tests pass,
or after you review them: you choose when it starts). By default it uses a built-in open model
that runs on your computer, offline; Claude, Microsoft 365 Copilot, Azure OpenAI, OpenAI,
Gemini or Ollama can be chosen instead.

A **workspace** is a folder of images with one settings file, `recap.yaml`, and one database,
`recap-data/recap.db`. The command line and the app work on the same workspace and call the same
library functions, so anything done in one shows in the other. Commands use the workspace of the
current folder when none is given.

```
recap init FOLDER [--from FILE]  # make a folder of images a workspace (or the app: New...)
recap validate [FOLDER]          # check its settings, list its images
recap run [FOLDER]               # run every image with its own settings (-i IMG, --out-of-date, --settings FILE)
recap status [FOLDER]            # every image: batch, recap's count, up to date?, manual counts, ...
recap batch assign|remove|list|rename|delete   # staining batches
recap settings set|unset|clear|show            # settings for the workspace, a batch or an image
recap settings export|import FILE              # the whole settings file, to share or reuse
recap count IMG...               # count by hand in Fiji; counts go into the workspace
recap import-counts IMG [FILE]   # add counts made in plain Fiji (Cell Counter XML, Multi-point CSV, totals)
recap report [FOLDER]            # recap vs manual counts across all images (or RUN_DIR... -m FILE)
recap compare RUN_A RUN_B        # two runs, image by image, with overlays
recap tune [FOLDER]              # better settings, scored against your manual counts (--apply-to)
recap train [FOLDER]             # a new model version from corrected masks
recap models list|compare|use    # versions, their scores, and which one the workspace uses
recap models export|import       # StarDist weights as a .zip, to share or reuse
recap fiji set|check|show|unset  # the Fiji recap opens for counting
recap add FILES/FOLDERS [--batch NAME]  # copy images into the workspace, into a batch
recap ignore [PATH...] / unignore PATH...  # leave images or folders out (.recapignore); no PATH: list
recap delete IMG...              # take images out for good (moved to recap-data/deleted/, recoverable)
recap threshold IMG -c N         # Otsu threshold + watershed on a channel or a merge (-c N -c M --weight-channel M)
recap modules list|add|run|lock|sync|new|test|release|export|import|publish   # modules (docs/modules.md)
recap ai setup|login|policy|chat|drafts   # the assistant: which AI, sign-in, what it may see, chat, its module drafts
recap run --method NAME|all --jobs N   # count with another (or every) method; N images at a time
recap gui [FOLDER]               # desktop app: everything above, plus counting, outlines and settings
recap uninstall                  # remove the installed program, icons, Apps entry (never workspaces)
recap --log-level DEBUG COMMAND  # more messages in the terminal (also RECAP_LOG_LEVEL); logs: see below
recap desktop-icon               # desktop icon that opens the app
recap template FILE              # a commented settings file to start workspaces from (init --from)
recap --version
```

`recap --help` and `recap COMMAND --help` explain each command; [`docs/gui.md`](docs/gui.md) has
the command for every button in the app. **New to recap? Start with the
[user guide](docs/guide/README.md).**

## Contents

| Path | What it is |
|---|---|
| `src/recap/` | The package: library modules plus a thin command line (`cli.py`) |
| `docs/guide/` | **User guide**: the workflow step by step, organised by the test plan's user stories |
| `docs/pipeline.md` | **How recap counts**: each step of the pipeline, and the recovery step in detail |
| `docs/modules.md` | **Writing modules**: the module format, the API, skill files, tests, versions and sharing |
| `docs/architecture.md` | Module map and the library interface (for a GUI or scripts) |
| `docs/output_columns.md` | Every column of every output CSV |
| `docs/gui.md` | The desktop app: running it, code layout, next steps, useful napari plugins |
| `pyproject.toml` | Package definition; installs the `recap` command; lint settings |
| `pixi.toml` | pixi project: `default` environment (StarDist) and `cellpose` environment |
| `config_template.yaml` | Every setting, with comments and defaults (same as `recap template`) |
| `examples/` | The example workspace for the day-79 organoid image (`recap.yaml`: StarDist, 472 nuclei, 248 VRC+) and a Cellpose settings file to compare with |
| `requirements.txt`, `environment.yml` | pip / conda alternatives to pixi |
| `packaging/` | Offline install bundles: build script, installers (`pixi run bundle <platform>`) |
| `tests/` | Tests (no Fiji or StarDist model needed) |
| `.github/workflows/ci.yml` | GitHub Actions: lint, then tests on Linux, Windows and macOS, on every push |
| `.envrc` | direnv: activates the pixi environment on `cd` (run `direnv allow` once) |
| `CONTRIBUTING.md`, `CHANGELOG.md`, `LICENSE`, `CITATION.cff` | Development guide, version history, license, how to cite |
| `.github/ISSUE_TEMPLATE/`, `pull_request_template.md` | Defect reports (same fields as the test plan) and the pull-request checklist |

## Install

| System | Status |
|---|---|
| Linux x86-64 | Supported; developed and validated here |
| Windows 10/11 (x64), native | Supported (pixi or pip). StarDist/TensorFlow come from PyPI on Windows |
| Windows via WSL2 | Supported: it is Linux. Keep images in the Linux filesystem (`~/data`), not `/mnt/c` |
| Mac with Apple silicon (M1 or later), macOS 13.3 or later | Supported, including counting in Fiji (Fiji runs as its own program; see [Fiji](#fiji)) |
| Intel Mac, Windows on ARM | Not supported (no TensorFlow 2.21 builds); Cellpose alone may work |

Windows and macOS are tested by CI only; the real-image validation was done on Linux.

### pixi (recommended, all systems)

pixi installs Python, TensorFlow, PyTorch and napari, keeps StarDist and Cellpose in separate
environments, and installs recap in **editable** mode, so the `recap` command is available in
every environment. Tested with pixi 0.84.2 (Python 3.12). Install pixi first:

- Linux, Mac, WSL2: `curl -fsSL https://pixi.sh/install.sh | sh`
- Windows (PowerShell): `powershell -ExecutionPolicy ByPass -c "irm -useb https://pixi.sh/install.ps1 | iex"`

Then, in a terminal (on Windows: PowerShell or Windows Terminal) in the unpacked folder:

```bash
cd recap                     # the unpacked folder (recap-<version> from a release zip)
pixi install                 # default environment: StarDist + Fiji support + desktop app + recap
pixi run test                # tests, under a minute
pixi install -e cellpose     # optional: Cellpose environment (CPU PyTorch)
```

Use `pixi run recap ...` (or `pixi run -e cellpose recap ...`), or `pixi shell` and then plain
`recap ...`. Commit the `pixi.lock` that the first install writes: it covers all three systems,
so every machine gets the same packages.

**Windows notes.** Keep the project in a short path such as `C:\Users\you\recap`: TensorFlow
has deeply nested files, and if an install stops with a path-length error, enable Windows long-path
support (a one-time administrator setting; ask IT if you cannot change it). In settings files,
write Windows paths with forward slashes (`C:/Users/you/data/*.tif`), which avoids YAML's
backslash escapes. GPU TensorFlow is not available on native Windows; StarDist runs on the CPU
(fine for this pipeline), or use WSL2 for GPU.

**Linux notes.** The app draws with OpenGL. On NixOS, `recap gui` finds the system's graphics
driver in `/run/opengl-driver` by itself (it needs `hardware.graphics.enable = true;`); a VM or
remote desktop without a GPU needs Mesa. Details: [`docs/gui.md`](docs/gui.md#code) (OpenGL).

**Automatic activation with direnv** (optional; Linux, Mac, WSL2): the repo includes an
`.envrc` that activates the default pixi environment whenever you `cd` into the folder, so
`recap`, `pytest` and `ruff` work without `pixi run`. It reloads when `pixi.lock` changes.
Allow it once per clone:

```bash
direnv allow
```

(Install direnv and its shell hook first: https://direnv.net. For the Cellpose environment,
use `pixi shell -e cellpose` or `pixi run -e cellpose ...` as above. On Windows, use
`pixi shell` instead.)

### Offline bundle (flash drive)

For computers without pixi or internet: each GitHub Release has one zip per system
(`recap-<version>-win-64.zip`, `-osx-arm64.zip`, `-linux-64.zip`, about 1.4 GiB each) with
everything except Fiji, including the StarDist model, and the assistant's built-in AI model as two
more files (`Qwen_Qwen3.5-4B-Q4_K_M.gguf.part1of2`, `.part2of2`, 1.4 GiB each: one file would be
over GitHub's 2 GiB limit). Copy the zip and the two parts to the drive, put them in one folder on
the target computer, unzip the zip there and double-click **Install recap.exe** (Windows; publisher Shane Buckley, not yet
signed, so Windows asks: More info > Run anyway) or **Install recap.command** (Mac), or run
`./install.sh` (Linux). It installs into the user's folder without administrator
rights, puts a recap icon on the desktop, installs the AI model from the parts next to the
bundle (if they are there), checks that llama-server runs (and, with the model, that it answers),
and takes a few minutes. It needs about 12 GB free while installing (7 GB once installed, plus
3 GB for the AI model). Build a bundle yourself with `pixi run bundle win-64` (or `osx-arm64`,
`linux-64`; any system can build any of them) and the model's parts with `pixi run bundle
ai-model`, into `dist/`.

### pip + venv (tested with Python 3.13 on Linux)

```bash
python3 -m venv .venv && source .venv/bin/activate     # Windows: py -m venv .venv; .venv\Scripts\activate
pip install -r requirements.txt      # pinned, tested versions (StarDist, TensorFlow CPU)
pip install -e .                     # installs the recap command (editable)
pytest -q
```

`requirements.txt` picks `tensorflow-cpu` on Linux/Windows and `tensorflow` on Mac (no
`tensorflow-cpu` for Mac). Add `pip install -e ".[cellpose]"` for Cellpose (pulls PyTorch from
PyPI; large), and `pip install -e ".[gui]"` for the desktop app (napari, Qt).

### conda

```bash
conda env create -f environment.yml && conda activate recap && pip install -e ".[gui]"
```

## Quick start

Copy `Experiment_Hippoc_org_day_79_Acute_VimentinR_ICP8_G.tif` into `examples/` and run:

```bash
recap run examples       # moves the image to examples/raw/unbatched/; results in examples/processed/
recap init path/to/images --from examples/recap.yaml     # your own images: a new workspace
recap run path/to/images
```

Or open the app (`recap gui`), press **New...**, choose the folder, and copy a settings file or
start from the defaults. Images from elsewhere: **Add images** in the app, or
`recap add FILES_OR_FOLDERS --batch NAME` (copies them in; asks for the batch if you leave it out).
A workspace is every image in its folder; images to leave out go in `.recapignore` (`recap ignore
IMAGE`, or **Ignore selected images** in the app). Every run happens in a workspace: a settings
file of its own is a starting point for one (`recap init FOLDER --from FILE`). Channel indices are 0-based after loading as
(channel, y, x); for RGB exports red = 0, green = 1, blue = 2. Z-stacks are max-projected.

**First StarDist run:** the model (about 5 MB) downloads from GitHub and is cached in
`~/.keras/models/StarDist2D/`. Cellpose 4 caches its weights in `~/.cellpose/models/` and needs
minutes per image on a CPU.

## Validating against manual counts

A typical comparison of StarDist, Cellpose and manual counting:

```bash
# 1. run both methods on the same images
pixi run recap run examples                 # -> examples/processed/runs/<date>/ and processed/.../<image>/
pixi run -e cellpose recap run examples --settings examples/other_settings/cellpose.yaml
                                            # -> examples/processed/comparisons/results_cellpose/

# 2. count by hand: recap opens Fiji; counts go into examples/recap-data/recap.db
recap count examples/raw/unbatched/*.tif --by ana --remember
#    or import counts made in plain Fiji (the app: More > Import counts)
recap import-counts IMAGE markers.xml --by ben          # Cell Counter
recap import-counts IMAGE --nuclei 472 --vrc-pos 240    # totals only

# 3. report: every run folder of the workspace against every manual count in it
recap report examples                 # -> examples/processed/reports/<date>/ (the app: More > Report)
```

`report.md` summarises it; `summary.csv` has, per method, the total difference, the
per-image bias with 95% limits of agreement, % VRC+ (program vs manual) and, when counts have
clicked points, missed / merged / extra nuclei and per-nucleus VRC+ agreement.
`method_agreement.csv` compares the methods nucleus by nucleus, and `inter_rater.csv` compares
counters who counted the same image. Images are matched by file content, so renamed copies
still match.

**Counting in Fiji.** `recap count`, the spot check (`validation.enabled`) and the app's "Count in
Fiji" open the image in Fiji with the Multi-point tool, in recap's adjusted view (normalised DAPI
blue and ICP8 green, with the image's own settings; `recap count --original` shows the file as
it is). Counter 0 = VRC−, counter 1 = VRC+: double-click the Multi-point tool to switch.
Click "Done counting": Fiji shows the totals and asks whether to import them. Counts are saved
under your name: the app asks once (and can remember it), `recap count --by NAME --remember`. Points are saved
every second, so if Fiji is closed first, recap asks whether to keep them. Or count in plain Fiji
and import:

- *Cell Counter* plugin: type 1 for VRC− nuclei, type 2 for VRC+,
  then "Save Markers" (XML, pixel coordinates). Other types are ignored with a note.
- *Multi-point tool*: counter 0 for VRC−, counter 1 for VRC+, then Analyze > Measure and save the
  Results table as CSV. If the image has a scale (Image > Properties), the coordinates are in
  calibrated units: pass `--pixel-size` (units per pixel). Points outside the image are
  rejected with that hint.
- Other type numbers: `--uninfected-types` / `--infected-types`. Infection not marked:
  `--no-infection`.

Counts with clicked points are much more informative than totals: they show *which* nuclei
the program missed, merged or added.

## QC warnings and count ranges

Every image in `image_summary_*.csv` gets:

- `qc_flags`: `saturated_dapi`, `saturated_vrc`, `few_nuclei`, `high_exclusion`,
  `many_out_of_focus`, `high_vrc_background`, `vrc_range_not_fixed`, `blurry_vs_batch`
  (sharpness well below the rest of the batch, needs >= 3 images). Thresholds in the `qc`
  settings; flagged images are also logged.
- `n_nuclei_low` / `n_nuclei_high` (and the same for VRC+): the count when each filter cutoff
  (focus, circularity, border clipping, infection fraction) is moved a little down and up, one
  at a time. A wide range means the count depends on a cutoff more than you may want.

## Settings overview

See `config_template.yaml` (or `recap template`) for every key with comments.

| Section | Main settings |
|---|---|
| `input` | channel indices, `exclude_regions` (blank burned-in timestamps / scale bars); which images: every image in the workspace except `.recapignore` |
| `normalization` | `vrc_range`: fix it per imaging session from an infected control |
| `segmentation` | `method` (`stardist` recommended; `classical`; `cellpose`), `diameter`, `merge` (false for StarDist), `fragment_merge` |
| `fragments` | thresholds for `fragment_merge` |
| `measurement` | infection call: `vrc_threshold`, `infected_fraction` |
| `filters` | `min_focus`, `min_circularity`, `min_area` / `max_area`, `exclude_border` + `border_max_missing` |
| `qc` | warning thresholds and count-range steps |
| `validation` | random manual spot check counted in Fiji, reuse of earlier counts, `fiji` location |
| `output` | label images, QC images; the folder of a comparison run (`recap run --settings`) |

## Outputs

In the workspace's `processed/` folder (see [Workspaces](#workspaces)):

- per image, in `processed/batches/<batch>/<image>/` (or `processed/unbatched/<image>/`):
  `<image>_nuclei.csv`, `<image>_excluded.csv`, label images, `<image>_qc.png` (white = VRC−,
  red = VRC+, blue = excluded), and corrected masks (`<image>_corrected_<N>.tif`). These are the
  image's latest results. When a run replaces them, the old ones move to `previous/` in the same
  folder, and what was in `previous/` is zipped into `previous_runs/<date_time>.zip` (named after
  the run that made it). Corrected masks are never moved or replaced.
- per run, in `processed/runs/<date_time>/`: `image_summary_*.csv`, `all_nuclei_*.csv`,
  `run_log_*.yaml` (settings as written / validated / applied, versions, hashes, every image and
  output file), `final_config_*.yaml` (the settings applied: start a workspace from it with
  `recap init FOLDER --from`, or rerun them with `recap run FOLDER --settings`), the spot check's
  files and the log.
- a comparison run (`recap run --settings FILE`): everything in one folder,
  `processed/comparisons/<FILE's output.directory>/`, kept apart from the images' results.

Every column is described in [`docs/output_columns.md`](docs/output_columns.md).

## Workspaces

A workspace is a folder with this layout. Raw images and everything recap makes from them are in
two mirrored trees, each with a folder per staining batch:

```
my-experiment/
  recap.yaml
  .recapignore                       (optional)
  raw/                               the images as acquired; recap never changes them
    batches/
      stain 2026-10-03/
        day79_01.tif
        day79_02.tif
    unbatched/                       images in no batch yet
  processed/                         everything recap makes from them
    batches/
      stain 2026-10-03/
        day79_01/                    day79_01_labels.tif, _nuclei.csv, _qc.png, _corrected_1.tif, ...
          previous/                  the run before
          previous_runs/<date>.zip   earlier runs
    unbatched/
    runs/<date_time>/                run log, summaries, spot check
    comparisons/<name>/              comparison runs (recap run --settings)
    reports/<date_time>/             recap report
  recap-data/                        database, model versions, tuning, Fiji sessions, backups
```

recap keeps it that way: putting an image in a batch (or another batch, or none), renaming or
deleting a batch moves its raw files and its folders in `processed/` to match; images added with
**Add images** / `recap add` are copied straight into `raw/`; an image dropped anywhere else in the
folder is moved into `raw/unbatched/` at the next scan. Ignored images stay where they are. Every
move is listed in `recap-data/moves.csv`, and commands accept an image's old path.

- `recap.yaml`: every setting of the workspace. Its sections are the settings for every image;
  at the end, `batches:` and `images:` hold what a staining batch or a single image changes
  (next section). The app and `recap settings` write them there; you can edit it by hand.
- `.recapignore` (optional): images or folders to leave out, one per line, like a `.gitignore`
  (`recap ignore` / `unignore`, or Ignore in the app). Ignored images keep their counts and masks
  but are not run, counted, tuned or trained on.
- `recap-data/recap.db`: an SQLite index of images, runs, manual counts, corrected masks, which
  image is in which batch, model versions and tuning results; plus `models/`, `tuning/`,
  `fiji/`, `backups/` and `moves.csv`.

Images are identified by content, and paths are stored relative to the folder, so the folder can
be moved or shared. Make one with `recap init FOLDER [--from settings.yaml]` or the app's
**New...**; a folder used with recap 4.2 (a `recap-data/` but no `recap.yaml`) is made a workspace
the same way. Settings that older versions kept in the database (4.2: workspace-wide; 4.3 and
4.4: batches and single images) move into `recap.yaml` when recap 5.0 opens the workspace, and an
old `input.images` list becomes `.recapignore` lines for the images it left out. recap 5.1
reorganizes an older workspace into `raw/` and `processed/` the first time it opens it (images
from anywhere in the folder, run outputs from the old flat `results/` folder, corrected masks from
`recap-data/masks/`; run logs and the database are updated to match). When a
newer recap opens a workspace, it first copies `recap.db` to
`recap-data/backups/recap_v<old version>_<date>_<time>.db`, then upgrades it; an older recap
refuses to open a workspace used by a newer one.

`recap status` (or the app's table) lists every image: batch, recap's count, whether that result
is **up to date** with the image's current settings (changing recap.yaml, a batch, an image's own
settings or the model makes it **out of date**), manual counts and by whom, corrected masks, own
settings and QC flags. `recap run --out-of-date` (the app: **Run out-of-date**) runs only those.

## Settings for a workspace, a staining batch or one image

Images stained together should be analysed with the same settings; an image whose staining is
weak but usable can get its own. Each level changes only what it needs, and the most specific
wins: **workspace (recap.yaml) → batch → image**.

```bash
recap batch assign "stain 2026-10-03" raw/unbatched/day79_0[1-4].tif   # images stained together
recap settings set filters.min_focus=0.6                     # the workspace: written into recap.yaml
recap settings set normalization.vrc_range="[3, 30]" --batch "stain 2026-10-03"
recap settings set normalization.vrc_weight=1.5 --image day79_04.tif --reason "weak ICP8"
recap settings show day79_04.tif             # effective settings, and where each comes from
recap settings clear --image day79_04.tif                    # back to the batch's settings
```

An image can be named by its path now (`raw/batches/stain 2026-10-03/day79_04.tif`, as `recap
status` shows it) or by any path it had before recap moved it (here `day79_04.tif`, where it was
when the workspace was made).

All of it is written into `recap.yaml`, after the workspace's own sections:

```yaml
filters:
  min_focus: 0.6
# ...
batches:
  stain 2026-10-03:
    note: infected control slide 4
    normalization:
      vrc_range: [3, 30]
images:
  raw/batches/stain 2026-10-03/day79_04.tif:
    reason: weak ICP8
    by: ana
    date: '2026-11-25'
    normalization:
      vrc_weight: 1.5
```

Which images are in which batch is kept in the database (`recap batch list`). An image's entry
follows it when the file is moved or renamed inside the workspace.

The app's **Settings** tab (Guided mode) saves the same way: change values with the preview, choose *Save to:*
workspace, the batch or this image. Levels can change recovery, segmentation thresholds,
fragment merging, filters, the infection call and `exclude_regions`. They cannot change the
model, so every image in a workspace is segmented by the same one. An image's own settings need
a reason. `recap run`, the spot check, tuning and training all use each image's effective
settings; the image summary lists the levels used (`settings`), what they changed (`overridden`) and the
reason. Training on images with their corrected settings is what makes a trained model hold up
on images of varying quality.

## Tuning and training

Tuning comes first and needs only manual counts (in Fiji, by clicking in the app, or imported):

```bash
recap tune --trials 30 --apply-to workspace   # best settings into recap.yaml (or batch:NAME); the app: Tuning > Apply
```

Then correct recap's outlines in the app (**Fix outlines** tab: Draw new, Delete, Split, Merge;
then **Save corrected mask**). Corrected masks are what training learns from:

```bash
recap train --epochs 20                       # new StarDist version -> recap-data/models/stardist/vN
recap train --start v1                        # continue from an earlier version
recap models compare                          # every version on the same images
recap models use v2                           # segment the workspace with v2 (the app: Use selected version)
```

Tuning tries combinations of the settings of the unsupervised steps (VRC weight, StarDist's or
the classical method's thresholds, fragment merging, the focus / circularity / border filters and,
when the counts recorded VRC+, the infection call) and scores each by how far recap's counts are
from the manual ones: nuclei as a % of the manual count, plus % VRC+ in percentage points.
Training fine-tunes on the corrected masks and saves a new version; versions are never overwritten,
and each records what it was trained on and its validation score. `recap models use` writes the
chosen version into recap.yaml, which makes every result out of date until the images are run
again. Cellpose training (`--method cellpose`) is written
against the Cellpose 4 API but has not been run yet.

### Sharing settings and models

```bash
recap settings export lab.zip --with-model     # the whole recap.yaml + the trained model it uses
recap settings import lab.zip                  # here: the model becomes the next version, in use
recap settings export lab_settings.yaml        # the settings alone (with batch settings; --with-images)
recap settings import lab_settings.yaml        # becomes this workspace's settings (backup in recap-data/)
recap models export v2 stardist_v2.zip         # a model alone: weights, thresholds, config + its origin
recap models import stardist_v2.zip --use      # the next version here; --use segments with it
```

In the app: Images > More > **Export / Import settings file...** (it offers to put the model in
the same file when the settings use one trained here), and the Training tab's **Export selected
version...** / **Import a model...**. Importing a settings file replaces the workspace's own
settings (every image's) and keeps the workspace's batch and single-image settings unless you ask
for the file's (`--with-batches`, `--with-images`). A settings file alone that names a trained
model the workspace does not have leaves the workspace's model as it is (and says so); a change of
the model in use is always reported. `recap models import` also takes any StarDist model (a folder
or .zip with `config.json` and `weights_best.h5`); `recap models compare` then scores it on your
corrected masks.

## Fiji

recap opens Fiji as its own program (Fiji brings its own Java). Tell it where Fiji is once:

```bash
recap fiji set /opt/Fiji.app          # a Fiji folder, or a launcher inside it (e.g. your alias target)
recap fiji set C:/Users/you/Fiji.app  # Windows (forward slashes are fine)
recap fiji set /Applications/Fiji.app # Mac
recap fiji check                      # folder layout, ImageJ version, launcher, bundled Java
```

In the app: More > *Fiji location*. Search order: `validation.fiji` in the workspace's recap.yaml
(relative to the workspace), `$RECAP_FIJI` / `$FIJI_HOME`, the saved default
(`~/.config/recap/settings.yaml`; Windows: `%APPDATA%\recap\settings.yaml`), a launcher on `PATH`,
common install folders. The counting script (`src/recap/assets/fiji_count.groovy`) has been
tested against a stand-in, not yet in a real Fiji: try it once on each lab machine.

## Desktop app

```bash
pixi run recap gui                       # the last workspace (first time: the example workspace)
pixi run recap gui path/to/workspace     # a workspace folder
pixi run recap desktop-icon              # desktop icon that opens the app
```

![The recap window](docs/images/window.png)

One window: the image on the left (drawn by [napari](https://napari.org), with only what
counting and correcting need), and six tabs on the right. Ctrl+1 to Ctrl+6 switch tabs; Ctrl+Z
undoes the last point or outline edit. Under the image: the **Show** bar (a lock that stops
panning and zooming, the outline width, each stain, brightness) and a legend of the colours. The [user guide](docs/guide/README.md) shows each tab
with its buttons numbered.

- **Top bar**: **Add images** (files or a folder; asks which batch, or makes a new one),
  **Tuning and training** (their own window), **Modules**, **Assistant**, and ◀ the image
  list ▶.
- **Images**: the workspace (Open... / New..., recent workspaces), the image table (filter: out
  of date, not counted, no corrected mask), **Run selected / Run out-of-date / Run all**, Set
  batch, Summary, and More: batches, import counts, report, Fiji location, your name, edit
  recap.yaml. Right-click a row: open, run, set batch, set channels (which channel is DAPI / ICP8,
  per image, batch or workspace), ignore, summary, count in Fiji, show its files, copy the path,
  delete. A banner says when the open image's results are out of date, with **Run this image**.
  Outlines are magenta for VRC+ nuclei and cyan for VRC−.
- **Raw image**: every channel of the file, each with its own colour and brightness range; Otsu
  threshold and watershed on one channel or on a merge of chosen channels (one weighted, like the
  recovery step). **Open in new window** for a second screen.
- **Masks**: the saved mask over the channels; VRC+ and VRC− nuclei on or off separately; outlines
  over the whole image, or only the nuclei and what is inside them. Also in its own window.
- **Count**: click = VRC−, Shift+click = VRC+, right-click removes a point; Undo, Save count;
  or count this image in Fiji instead.
- **Fix outlines**: Draw new (drag around a missed nucleus), Delete, Split (drag a line across),
  Merge (click two pieces); Undo, Save corrected mask.
- **Settings** (Guided): the image's settings in six steps (the first: its channels) with a live preview (VRC+ magenta,
  VRC− cyan), saved to the workspace, the batch or this image.

Each tab shows only its own layers; leaving a tab, an image or the app with unsaved work asks
first. One copy of the app runs at a time. `recap gui --napari` opens the 4.3 layout (full
napari with recap's docked panels) for anything the window does not cover. See
[`docs/gui.md`](docs/gui.md).

## Modules

Every workspace has `recap-modules.yaml` (the modules it uses, and its active counting method)
and `recap-modules.lock` (their exact versions, commits and content hashes, written by recap).
New workspaces get the built-in `hsv1-nuclei`, so nothing changes until you add a module.

**Counting methods.** Every pipeline of a module is a counting method next to recap's own; an
image can be counted by several, and each keeps its own counts, states, outlines (in the image's
`methods/<method>/` folder) and run folders. The app shows one at a time (top bar > **Method**),
including its own settings in the Settings tab with a live preview, and its tuning and training;
`recap run --method NAME` (or `all`) counts with others, `recap status --method NAME` shows
them, and `recap report` compares every method with the manual counts. `recap run --jobs N`
counts N images at once (worker processes; about N times the memory).

**Corrected masks** carry your VRC+ / VRC- marks (Fix outlines > VRC+ / VRC-); unmarked nuclei
keep recap's call. Analyses, the Masks tab and training use a mask together with the table that
belongs to it: the corrected mask (measured by recap, with your marks), else the method's run.

```bash
recap modules list                                  # modules, versions, what each offers
recap modules run hsv1-nuclei infection_summary     # an analysis; results in processed/.../modules/
recap run --method otsu-count --jobs 2              # count with a module's method, 2 images at a time
recap settings set modules.otsu-count.min_area=60   # a method's own settings (also --batch / --image)
recap modules add github:OWNER/REPO --version ">=1.0,<2"   # or a git URL, a folder, a .recapmod file
recap modules sync                                  # get exactly the locked versions (on another computer)
recap modules export NAME / import FILE.recapmod    # without internet
recap modules use-pipeline NAME                     # the active counting method (the app: top bar > Method)
recap modules new NAME; recap modules test NAME; recap modules release NAME 1.0.0; recap modules publish NAME OWNER/REPO
```

The app has the same in **Modules** (top bar). Modules are Python code that runs on your
computer: add them only from people you trust. Writing one: [`docs/modules.md`](docs/modules.md);
using them: [guide page 9](docs/guide/09-modules-and-assistant.md).

## Assistant

**Assistant** (top bar), or `recap ai chat`, is a chat with an AI that reads the workspace
through recap's own functions (settings, counts, measurements, modules). It asks before it
changes settings or runs images. It can write a new module, or change one it wrote, as a draft
(`modules/drafts/`): when it starts, recap asks whether to **enable it automatically once its
tests pass** (no code review needed) or to **let you review it first** (then it also asks before
running the draft's tests, since they run its code).

```bash
recap ai providers                           # the AIs and how each signs in
recap ai model install [FILE]                # the built-in model (the default AI): the file or its first part, or download it
recap ai model check                         # does the built-in AI work on this computer?
recap ai setup --provider claude; recap ai login           # Claude: an Anthropic API key
recap ai setup --provider copilot --tenant TENANT --client-id APP_ID; recap ai login --microsoft
recap ai policy numbers                      # what the AI may see: numbers (default) | previews | anything
recap ai chat [WORKSPACE]                    # or -m "one question"
recap ai drafts list|review|enable|auto|discard   # modules it is writing
```

- **The built-in model** (the default): Qwen3.5-4B, an open model (Apache 2.0) run on your
  computer by llama.cpp's `llama-server` (installed with recap). No account, no internet,
  nothing leaves the computer; slower than the online AIs and less capable. Its 3 GB file comes
  with each release as two parts that the installer installs, from a file or its first part
  (`recap ai model install FILE`, e.g. from a USB stick), or by one download; its SHA-256 is
  checked. `recap ai model check` (or Check it works in the app) starts it once and asks it a
  question that needs one of recap's tools. Guide: US-46.
- **Claude**: an Anthropic API key, or Claude through Azure (Microsoft Foundry). Claude.ai
  subscriptions (such as Pitt's) cannot be used by other apps.
- **Microsoft 365 Copilot**: a work account with a Copilot licence, and a one-time app
  registration with admin consent by IT (guide, US-43). Copilot's API is a Microsoft preview and
  reads text only, so recap runs the functions it asks for.
- **Azure OpenAI / Foundry**, **OpenAI**, **Gemini** (`pip install "recap[gemini]"`), any
  [Pydantic AI](https://ai.pydantic.dev) model, and **Ollama** (another way to run a model on
  your computer).

The first time, recap asks what the AI may see; the default is **numbers only** (counts,
settings, measurements, image names), never images. Keys and sign-ins go to the system's
password store. Chats are kept in the workspace's `recap-data/ai/sessions/`, and
`recap-data/ai/enabled.jsonl` records how each module the assistant wrote was enabled. The
assistant is built on [Pydantic AI](https://ai.pydantic.dev) and Pydantic AI Harness (skill
files: recap's in `src/recap/ai/skills/`, plus each module's).

## Logs

Every command and the app print their start-up details in the terminal (version, where recap is
installed, Python, system, the log file, where telemetry goes), and `gui`, `run`, `tune` and
`train` also what they do. `--log-level DEBUG|INFO|WARNING` (or `RECAP_LOG_LEVEL`) changes how
much. Everything is also kept in `logs/recap.log` in the user settings folder (Windows
`%APPDATA%\recap`, Mac and Linux `~/.config/recap`), and each run has its own log in
`processed/runs/<date>/`.

Nothing is sent anywhere unless you name an OpenTelemetry server:

```bash
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318 recap gui   # messages and timings (runs, images, tuning trials)
```

recap uses Pydantic's Logfire SDK and structlog for this (`src/recap/logs.py`), with Logfire's own
service switched off: any OpenTelemetry collector, Jaeger, Grafana or similar receives it.

## Using recap from Python

```python
from pathlib import Path
from recap import process_file
from recap.runner import run_workspace
from recap.workspace import open_workspace

ws = open_workspace(Path("examples"))
img = ws.status()[0]                                  # images: name, batch, counts, state, ...
cfg = ws.resolve(img["sha256"]).cfg                   # its settings: recap.yaml → batch → image
res = process_file(cfg, ws.image_path(img["sha256"]))  # labels, per-nucleus table, exclusions
run = run_workspace(ws, progress=lambda i, n, path, info: print(i, n))
```

The library never prints; see [`docs/architecture.md`](docs/architecture.md) for the module
map, the stable interface, progress/cancel hooks and settings schemas for GUI forms.

## Development

```bash
pixi run test      # tests
pixi run lint      # ruff (what CI runs)
pixi run format    # apply formatting
pixi run bundle win-64             # offline install bundle (packaging/) into dist/
pixi run db-revision "what changed"   # database migration after changing a table in src/recap/db.py
```

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for where things go and how to add settings, columns
and commands.

## Known limitations

- Validated on one image only (total count vs manual). Per-nucleus checking on more images is
  needed before relying on the cutoffs (focus 0.65, circularity 0.65, border clipping 15%,
  infection 5%), which were set by eye on that image.
- "VRC+" means detectable replication compartments, not all infected cells.
- The Cellpose method and Cellpose training have not been run on real data.
- Counting in a real Fiji is untested (the protocol is tested with a stand-in).
- Windows and macOS are covered by the test suite in CI, not by a real-image run; the app and
  desktop icons were checked on Linux.
- 8-bit RGB exports limit intensity measurements; raw 16-bit channels are preferable.
- The assistant was tested with scripted stand-ins for each AI, not with real accounts: the
  Claude, OpenAI and Azure connections use Pydantic AI's own clients; the Microsoft 365 Copilot
  connection follows Microsoft's preview Chat API and needs UPMC IT's app registration before it
  can be tried. The built-in model's path was tested with the real `llama-server` (conda-forge
  llama.cpp) on a tiny stand-in model, not with Qwen3.5-4B itself: how well it uses recap's tools,
  and how fast it is on the lab PCs, still need a real run. AIs make mistakes: check their
  numbers, and review modules whose results matter.
- Publishing modules to GitHub was tested against a local repository; creating a GitHub
  repository (`recap modules publish` the first time) has not been run against github.com.

## Acknowledgements

Thanks to Leonardo D'Aiuto for the test images, manual counts and biological guidance used to
develop and validate recap.

## License

recap (Reconstruction of Cellular Architecture and Phenotypes) is © 2026 Shane Buckley and
released under the MIT license (see `LICENSE`): provided "as is", without warranty; see the
development status at the top of this file. To cite recap, use `CITATION.cff` (GitHub: "Cite
this repository").
