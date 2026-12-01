# Changelog

## 5.6.0 — 2026-11-30
recap becomes modular, with version-pinned modules that can be shared on GitHub or offline, and
gets an AI assistant, offline by default, that can write new modules.

- **Modules.** recap's DAPI + ICP8 counting is now the built-in module `hsv1-nuclei`, which every
  workspace uses by default, so counts do not change. A module adds **analyses** (numbers or a
  table from an image's results) or **counting methods** (pipelines). Built-in analyses:
  `infection_summary`, `nucleus_sizes` (option `min_area`), `vrc_fractions`. Writing one:
  `docs/modules.md`. Guide: US-39, US-42.
- **Macs need macOS 13.3 or later.** pixi.toml now says so (`[system-requirements]`): current
  conda-forge builds recap needs (via Qt and llama.cpp) require it, and without it the Mac
  environment did not solve ("__osx >=13.3, for which no candidates were found").
- **Module API version.** What module code may use has a version of its own (module API 1;
  `API_VERSION` in `recap.modules.api`). A module says which it is written for (`api:` in
  recap-module.yaml; new modules and the assistant's write it; missing means 1). recap refuses a
  module written for a newer API (update recap) or for one it no longer runs (update the
  module), with a plain message, instead of failing inside the module's code. `recap modules
  list` and the Modules window show it.
- **Several counting methods per image.** Every pipeline of every module is a method (`module`,
  or `module:pipeline` when a module has several); each keeps its own counts, states, outlines
  (the image's `methods/<method>/` folder; recap's own stay where they were) and run folders
  (`method_module` in the run log; a run counts with one method). The app shows one at a time:
  top bar > **Method** switches the Images table, states, outlines, Masks tab, Summary, Settings,
  tuning and training, and switching back finds the earlier results. `recap run --method NAME`
  (repeatable, or `all`), `recap status --method`, and `recap report` gives each method its own
  column against the manual counts. Guide: US-47.
- **Methods have settings, a preview, tuning and training.** `Module(options=...)`: settings in
  `recap.yaml` (`modules: {module: {...}}`, for the workspace, a batch or an image; `recap
  settings set modules.M.OPTION=V`), checked when saved, shown in the Settings tab as a form
  with a live preview (`@MODULE.preview`); changing them makes only that module's methods out
  of date. `Module(tuning=...)`: `recap tune --method` and Tuning in the app. `@MODULE.train`:
  `recap train --method`, versions in `recap-data/models/module-<module>/`, `recap models
  compare/use --method`, Training in the app.
- **Parallel runs.** `recap run --jobs N` counts N images at once in worker processes (each with
  its own copy of the model); outputs are written in order. If the workers stop, the remaining
  images are counted in the main process.
- **Corrected masks carry VRC marks.** Fix outlines > **VRC+ / VRC-**: click (VRC+), Shift+click
  (VRC-), right-click (back to recap's call); saved with the mask (database 0005). Guide: US-48.
- **A mask and its table always match.** Analyses, the Masks tab and training use the image's
  corrected mask with a table measured from it (recap's measurements; `vrc_call`, `vrc_marked`,
  `infected`), else the method's latest run, whose mask and table were written together; never
  one from each. Analysis results are kept per source (`modules/<module>/<corrected|method>/`)
  and record it. The Masks tab now shows a module method's own VRC call instead of recalculating
  recap's.
- **Number of manual counts**: a *counts* column in the Images table and `recap status`, and
  `manual_counts` (with `counting_method`) in each run's `image_summary` and in analysis results.
- **Dependency management**: each workspace has `recap-modules.yaml` (modules, sources, version
  ranges, which one counts) and `recap-modules.lock` (exact version, commit and a sha256 over
  every file), checked on every run and copied into each run folder. Sources: built in, a
  folder, GitHub (`github:owner/repo`, versions are tags `vX.Y.Z`), any git URL, or a
  `.recapmod` file. `recap modules add / remove / lock [--update] / sync`; downloads are cached
  per computer by hash, so locked workspaces open offline. Guide: US-40.
- **Version control and sharing**: each module you write is its own git repository (dulwich: no
  git install needed). `recap modules new / test / release / history / publish /
  github-login`; `export` / `import` for computers without internet (hash-checked). Guide: US-41,
  US-42.
- **The assistant** (`recap ai`, and **Assistant** in the app), built on Pydantic AI and Pydantic
  AI Harness with skill files (recap's own and each module's). It works only through recap's
  functions; changing settings and running images need your approval each time. AIs: Claude
  (Anthropic API key, or through Azure/Microsoft Foundry), Microsoft 365 Copilot (work account
  with a Copilot licence and a one-time app registration by IT; the Copilot Chat API is a
  Microsoft preview, text only, so recap runs the functions it asks for), Azure OpenAI / Foundry
  (Microsoft sign-in or key), OpenAI, Gemini (`recap[gemini]`), any Pydantic AI model, Ollama,
  and the built-in model (below). Keys and sign-ins are kept in the system's password store. Guide: US-43,
  US-44.
- **Data policy**: asked the first time the assistant is used; the default is **numbers only**
  (counts, settings, measurements, image names). With *previews*, each small picture is asked
  for; *anything* sends previews without asking. `recap ai policy`.
- **Modules written by the assistant** are drafts in `modules/drafts/` (git, with history). When
  the assistant starts one, recap asks once: **enable it automatically when its tests pass** (no
  code review needed) or **let me review it first** (then each test run of its code is asked for,
  and a person enables it). The choice can be changed in Modules > Drafts or with `recap ai drafts
  auto`. The assistant can also **change** a module it wrote (`edit_module`): the same question,
  and the change becomes the next minor version; if its tests fail, the module stays as it was.
  Enabled modules start at 0.1.0; `recap-data/ai/enabled.jsonl` records how each was enabled.
  Guide: US-45.
- **A built-in AI model, the default**: Qwen3.5-4B (Apache 2.0) runs on the computer with
  llama.cpp's `llama-server` (conda-forge, installed with recap), started on the first message on
  127.0.0.1 with its own key and stopped when recap closes. The assistant works without internet
  or any account, and nothing leaves the computer. Its 3 GB file is over GitHub's 2 GiB limit per
  release file, so each release carries it as two parts (`<file>.part1of2`, `.part2of2`; `pixi
  run bundle ai-model`) that the installers install when they are next to the bundle. It also
  comes with a bundle built with `--with-ai-model` (for flash drives), from a file or its first
  part (`recap ai model install FILE`, Assistant > Set up the model...), or one download; the
  whole file's SHA-256 is checked. `recap ai model check` (and **Check it works**) says whether
  it works on this computer: llama-server runs, and the model starts and calls one of recap's
  tools. The installers run it at the end, and the release workflow runs it on every system and
  once with the real model.
  Guide: US-46.
- **App**: **Modules** and **Assistant** windows in the top bar (`docs/gui.md` lists their
  commands). The *Tuning and training* tooltip now says tuning uses manual counts and training
  corrected masks.
- New dependencies: `llama.cpp` (CPU build, conda-forge; pip users install it themselves),
  `pydantic-ai-slim`, `anthropic`, `openai`, `pydantic-ai-harness` (Pydantic AI's extras written
  out as packages: conda-forge's packages have none, so pixi warned about them), `msal`,
  `keyring`, `dulwich`, `httpx`, `packaging`. Pydantic AI's start-up banner is off and its calls
  are traced by Logfire like the rest of recap (local unless `OTEL_EXPORTER_OTLP_ENDPOINT` is
  set).
- `recap uninstall --remove-settings` (and the app's checkbox) also forgets saved sign-ins (AI
  keys, the Microsoft sign-in, the GitHub token) and removes downloaded modules.
  `--remove-model` also removes the built-in AI model.
- Docs: new `docs/modules.md` and guide page 9 (US-39 to US-47), US-48 on page 3; README, architecture, gui,
  pipeline, CONTRIBUTING and the glossary updated; new screenshots of both windows.

## 5.5.0 — 2026-11-30
For the development workflow: uninstalling, logging, unsaved work that really goes when you
discard it, clearer settings, a publisher name on Windows, and tuning against manual counts.

- **Tuning is scored against the manual counts**, not the corrected masks. It adjusts the
  settings of the unsupervised steps that make recap's first masks (ICP8 weight; StarDist's
  thresholds or the classical method's smoothing, threshold and watershed; fragment merging; the
  focus, roundness and border filters; and, when the counts recorded VRC+, the infection call)
  and keeps those whose counts come closest: nuclei as a % of the manual count plus % VRC+ in
  percentage points (an image counted by several people: their average). Corrected masks are now
  only for training and comparing model versions. `recap tune` and the Tuning tab report "nuclei
  off by", whether recap counts more or fewer, and "% VRC+ off by". Tuning trials from before
  5.5 (F1) are listed after the new ones. Guide: US-17.
- **Uninstall** from the app (Images > More > Uninstall recap...), from Windows' Settings > Apps,
  or with `recap uninstall` (`--all-versions`, `--remove-settings`, `--remove-model`): the
  installed program (deleted a moment after recap closes), its desktop and Start-menu icons and
  its Apps entry. Workspaces are never touched; from a source checkout only the icons go.
  Guide: US-37.
- **Logging with structlog and Pydantic Logfire.** Every command and the app print their
  start-up details in the terminal (version, where recap is installed, Python, system, log file,
  where telemetry goes); `gui`, `run`, `tune` and `train` also what they do. New `--log-level`
  (and `RECAP_LOG_LEVEL`). Everything is kept in `logs/recap.log` in the user settings folder.
  Nothing leaves the computer unless `OTEL_EXPORTER_OTLP_ENDPOINT` names an OpenTelemetry server:
  then messages and the timing of runs, images and tuning trials go there (Logfire's SDK, with
  Logfire's own service off). New dependencies: `structlog`, `logfire`. Guide: US-38.
- **Unsaved work**: leaving the Count, Fix outlines or Settings tab, another image or workspace,
  reloading the same image (after its channels change) or closing the window asks **Save /
  Discard / Cancel**. Discard now really goes back to what was saved: discarded settings no
  longer reappear when you return to the Settings tab, discarded points and outline edits are
  removed. Before, Discard only let you leave, and reloading an image could drop unsaved points
  without asking.
- **Settings tab**: changed but unsaved settings are marked (orange name, tag *changed*), a line
  lists them and says that runs, counts and image states use only saved settings; **Save N
  change(s)** and **Undo changes** are enabled only when there is something to save or undo.
  Saving says how many images it made out of date; nothing changes state before that.
- **Windows installer**: `Install recap.exe` (built from `packaging/installer.cs`) replaces
  `Install recap.bat`. It carries the publisher, Shane Buckley, and recap's icon; recap is listed
  in Settings > Apps with that publisher. It is not code-signed yet, so Windows still reports an
  unverified publisher (CONTRIBUTING: how to sign it later). CI checks the publisher and that
  uninstalling removes the installed folder on all three systems.
- Fixes: the Tuning tab's *Use the best settings for* list was empty until a workspace was opened
  again; the outline-width box could be cut off in a crowded Show bar; the screenshot script runs
  StarDist in its helper process, as the app does (it crashed in OpenGL otherwise).

## 5.4.0 — 2026-11-30
Usability: channels per image, two new tabs for looking at an image, a right-click menu with
Delete, a lock for the view, and outlines you can size and read.

- **Channels per image or batch.** Which channel holds DAPI, ICP8 and the marker is now a setting
  a batch or a single image can change, like any other (`input.dapi_channel`, `vrc_channel`,
  `neuron_channel` under `batches:` / `images:` in recap.yaml). In the app: right-click >
  **Set channels...** shows every channel of the image side by side and saves for these images,
  their batch(es) or every image, naming any image that still uses other channels; or the
  Settings tab's new step *0. Channels*, with the live preview. Terminal: `recap settings set
  input.dapi_channel=N --image IMG --reason ...`. Changing channels makes the images out of date.
  Two stains on one channel are refused, and an image with fewer channels than the settings name
  stops with a message naming the fix. Guide: US-33.
- **Raw image tab.** Every channel of the file, each with its own colour, on/off and brightness
  range. Find objects in a channel, or in a merge of chosen channels with one of them weighted
  (it starts as the recovery step), by Otsu's method (or Li, triangle) and watershed, with the
  object count. Nothing is saved. Terminal: the new `recap threshold IMG -c N [-c M
  --weight-channel M --weight W] [-o FILE]`. Guide: US-35.
- **Masks tab.** The saved mask (corrected if any) over the channels, VRC+ (magenta) and VRC−
  (cyan) on or off separately, as outlines over the whole image or with only the nuclei visible.
  Guide: US-36. Both new tabs load the image when first shown, and **Open in new window** gives
  either one a window of its own that follows the open image.
- **Right-click menu on the images table**: open, run, set batch, set channels, ignore / stop
  ignoring, summary, count in Fiji, show the image file or the output folder, copy paths, and
  **Delete...**. Deleting moves the images' raw files and output folders to
  `recap-data/deleted/<date_time>/` with `deleted.json` (batch, own settings, manual counts with
  their points, masks, results), then removes them from the database and recap.yaml: recoverable
  by hand. Terminal: the new `recap delete IMG... [--yes]`. Guide: US-34.
- **Lock** (padlock at the left of the Show bar): no panning or zooming in any tab, for example
  while drawing outlines; clicks still count and draw.
- **Outline width** (1 to 8 px) for every outline in the window, and a **legend** under the Show
  bar saying what each colour means in the current tab. recap's outlines in the Images and Fix
  outlines tabs are now coloured by its call, VRC+ magenta and VRC− cyan (corrected masks too),
  with nuclei drawn or split since in yellow; excluded nuclei are grey.
- The window has six tabs (Images, Raw image, Masks, Count, Fix outlines, Settings); Ctrl+1 to
  Ctrl+6 switch between them.
- Library: `explore` (merge, threshold, classify), `Workspace.set_channels`,
  `Workspace.delete_images`, `pipeline.check_channels`.
- Docs: guide stories US-33 to US-36, US-08 and US-11 updated, new pictures (the table's menu,
  Set channels, the Raw image and Masks tabs) and the window picture with the lock, outline width
  and legend; `docs/gui.md`, the pipeline page, the glossary, the architecture page and the README.
- Tests: channels per image and batch, refused channel settings, deleting (files, records,
  rescans) from the library, the terminal and the app, the right-click menu, the new tabs, the
  separate window, the lock and the outline width.

## 5.3.5 — 2026-11-27
Fix: the window was still too wide for small laptop screens on Windows (the CI test
`test_window_stays_on_the_screen` failed there: 1020 px minimum, against 863 on Linux).

- Rows of buttons no longer set the window's width. Text and buttons are wider on Windows, so the
  rows that fit on Linux (the top bar; the tab pages' button rows) made the window wider than a
  1366 x 768 laptop at 150% display scaling (912 px across). The top bar now scrolls sideways
  like the Show bar, and each tab page scrolls when the side panel is smaller than it. The
  window's minimum width is now about 460 px whatever the text size; at its normal size nothing
  scrolls (the side panel opens as wide as its widest page).
- Test: the window's minimum width with text 1.5 times larger than normal, so this is caught on
  Linux too.

## 5.3.4 — 2026-11-27
Documentation brought up to date with the code, with pictures of the app.

- **Pictures of every tab** in the user guide, with the buttons numbered and explained under each
  picture: the window (guide index, README), the Images tab (US-05), Count (US-10), Fix outlines
  (US-11), Settings (US-13), and the Tuning and Training tabs (US-17, US-18). They show the lab's
  day-79 example image; the image itself is not in the repository.
- **The recovery figure** in `docs/pipeline.md`: DAPI, ICP8 and the combined image on a region of
  the example, with the nuclei that are dim in DAPI circled.
- `docs/images/make_screenshots.py` makes all of them again from the example image (a demo
  workspace in a temporary folder, deleted afterwards); see CONTRIBUTING.
- Fixed in the docs: image paths from before the 5.1 layout (`data/...`) in commands and in the
  `recap.yaml` example (an image's entry is its path under `raw/`); `input.images` (removed in
  5.0) in the settings overview; `cd recap-4.1.0`; "the recap tab" (now the Images tab); the
  story range on the testing page (US-01 to US-32); the glossary's description of `recap-data/`
  (corrected masks and reports are in `processed/` since 5.1) and of VRC− (no detectable
  compartments, not necessarily uninfected); the `gui` module's description; the test count in
  CONTRIBUTING. New: a Linux / NixOS note in the README's install section.

## 5.3.3 — 2026-11-27
Fix: the app on NixOS (`EGL not available`, then a traceback from napari on the first image).

- **NixOS's graphics driver is found.** recap's environment loads OpenGL through libglvnd, which
  looks for drivers where most Linux systems keep them; NixOS keeps them in `/run/opengl-driver`.
  When that folder exists (and `__EGL_VENDOR_LIBRARY_DIRS` is not already set), `recap gui`
  restarts itself once with `__EGL_VENDOR_LIBRARY_DIRS` and `LD_LIBRARY_PATH` pointing there, which
  gives the real GPU driver (tested on NixOS: AMD Radeon 680M, radeonsi). Nothing changes on other
  systems; `RECAP_SYSTEM_GL=0` turns it off.
- **No OpenGL: a message instead of a traceback.** recap checks that OpenGL works before opening
  the window, and otherwise says what to do (message box and terminal) and exits.
- Documented in `docs/gui.md` (OpenGL). Tests: the NixOS variables and the single restart, and
  the message when OpenGL is missing.

## 5.3.2 — 2026-11-27
Fix: pixi could not read `pixi.toml` (`expected a string, found table` at `conda-pypi-map`).

- Removed the `conda-pypi-map` line added in 4.4.0. It pointed pixi at a `map.json` that was
  never part of recap (a leftover from the build machine) and uses a form older pixi versions do
  not accept. pixi again uses its normal conda-to-PyPI name mapping, as in 4.3.0.

## 5.3.1 — 2026-11-25
Documentation: how recap counts.

- **New `docs/pipeline.md`**: each step from the image file to the counts (load, recovery,
  segmentation, clean-up and fragments, measurement, filters, infection call, quality checks,
  output files), which settings belong to each step, which steps are slow (rerun the model) and
  which are fast, and where the code is.
- **The recovery step in detail**: why weak-DAPI infected nuclei are missed by DAPI alone, the
  combined image `max(DAPI, w x ICP8)` with a worked example, how to choose the ICP8 range and
  weight and what goes wrong when either is off, why a fixed range matters for the infection
  call too, and how to check it with the *recovered (DAPI + ICP8)* layer.
- Linked from the user guide's index, the Guided settings page, the glossary, the README and
  `docs/architecture.md`.

## 5.3.0 — 2026-11-25
The app no longer loads TensorFlow: fast drawing on Linux without a GPU, no freeze, prompt exit;
and a window that fits laptop screens.

- **StarDist runs in a helper process for the app** (new `recap.stardist_worker`): the app sends
  the combined image to `python -m recap.stardist_worker` (started on first use, restarted if it
  stops, ended when the app closes; log: `recap_stardist_worker.log` in the temp folder) and gets
  the outlines back, identical to running StarDist in the app (472 / 248 on the example). Training
  from the Training tab runs there too, with its progress shown. The command line is unchanged.
- **Fixed DEF-006 (Linux without a GPU: seconds per redraw).** With TensorFlow out of the window's
  process, Mesa's llvmpipe no longer crashes, so `recap gui` no longer forces softpipe: a redraw
  took 49 ms instead of 2,813 ms in a test on the example image.
- **Windows "Not Responding" after typing the ICP8 range.** The freeze came with the session's
  first segmentation, run in a background thread of the app's process (TensorFlow's libraries
  loading next to the window's thread; 0% CPU). TensorFlow no longer loads in that process. Not
  yet confirmed on Windows: see DEF-007 in the test plan.
- **The app exits promptly.** After the window closes, recap stops the helper process, flushes its
  logs and ends at once, instead of Python's own shutdown, which could stall after TensorFlow or
  an error.
- **The window fits the screen.** It opens at 1500 x 950 or smaller on a smaller screen (centred,
  maximized when below 1100 x 650), and brings itself back inside the screen when a tab or image
  makes it grow (Windows' `setGeometry` warnings came from a window larger than a laptop screen at
  125-150% scaling). It needs about 870 px across: the Show bar and the Settings rows scroll
  sideways when narrower, the side panel widens to the Settings rows when there is room, the
  image list cuts long names (the full path is its tooltip), and the help line wraps.
- Tests: `tests/test_worker.py` (the helper's requests, errors and restart; StarDist routed to it;
  training from the app through it; the window on a small screen; with RECAP_SLOW_TESTS, a real
  StarDist prediction through the helper equal to the one in-process).

## 5.2.0 — 2026-11-25
Earlier runs kept, and settings files and StarDist models shared between workspaces.

- **Earlier runs are kept.** Before a run writes an image's new outputs, its current outputs move
  to `previous/` in the image's folder, and what was in `previous/` is zipped into
  `previous_runs/<date_time>.zip` (named after the run that made it; checked before the files are
  removed). Corrected masks are never moved. The database and run logs point at the new places
  (an archived output points at its zip; `recap report` and `recap compare` treat it as not
  available). A batch change moves `previous/` and `previous_runs/` with the image.
- **Settings files**: `recap settings export FILE [--with-images]` writes the whole recap.yaml
  (comments kept, a line saying where it came from; batch settings included; single-image settings
  only on request). `recap settings import FILE [--with-batches] [--with-images]` makes a file the
  workspace's settings, after saving the old recap.yaml in `recap-data/settings_backups/`; the
  workspace keeps its own batch and image settings unless asked. Both say when the settings name
  a trained model the other workspace does not have. App: Images > More > Export / Import
  settings file...
- **Settings with their model**: `recap settings export FILE.zip --with-model` (the app offers it)
  puts the settings and the trained StarDist version they use in one file; importing it adds the
  model as the next version of the other workspace (whatever number that is) and points the
  settings at it. A plain settings file naming a trained model the workspace does not have leaves
  the workspace's model as it is (with a note), and any change of the model in use is reported.
- **Fixed: trained models are found from any folder.** recap.yaml names a trained version relative
  to the workspace (`recap-data/models/stardist/v2`), but it was looked up relative to the folder
  recap was started in, so a run or the app started elsewhere stopped with "unknown StarDist
  model". Model paths now resolve against the workspace (new `recap.modelpath`), and models are
  cached by their full path, so two workspaces' `v1` are not mixed up.
- **StarDist models**: `recap models export VERSION FILE.zip` writes a version's weights,
  thresholds and config with `recap_model.yaml` (origin, scores, parent; TensorBoard logs left
  out). `recap models import FILE [--use] [--note]` adds a recap export, or any StarDist model
  folder or zip, as the next version (unsafe zip paths are refused). App: Training tab > Export
  selected version..., Import a model...
- Commands that take an image (`run -i`, `count`, `batch assign|remove`, `settings set|unset|clear
  --image`, `settings show`, `import-counts`) accept a path recap has since moved the image from,
  and say clearly when a path is neither.
- Moving never overwrites a file (a clash gets `_2`), and an image's folder is moved file by file,
  subfolders included, so everything that names those files is updated. A run records the moves of
  its images' earlier outputs once, at its end (also after a cancel), and leaves its own run log
  as written. Batch folder names avoid names Windows refuses (CON, NUL, COM1, ...).
- New module `recap.transfer`; tests: `tests/test_transfer.py`, previous runs and zips, the app's
  export and import. Guide: US-32.

## 5.1.0 — 2026-11-25
Raw images and everything recap makes from them in two mirrored folders, by staining batch.

- **Workspace layout.** `raw/batches/<batch>/` holds the images as acquired (`raw/unbatched/`:
  no batch); `processed/batches/<batch>/<image>/` holds everything recap makes from each image:
  its label images, tables and QC overlay from its latest run, and its corrected masks (now
  `<image>_corrected_<N>.tif`, previously in `recap-data/masks/`). Each run's summaries, run log,
  final config and spot check go to `processed/runs/<date_time>/`; comparison runs (`recap run
  --settings`) to `processed/comparisons/<name>/`; reports to `processed/reports/<date_time>/`.
  `output.directory` in a workspace's recap.yaml is no longer used for its own runs.
- **Files follow batches.** Assigning, changing or removing an image's batch, and renaming or
  deleting a batch, move its raw file and its `processed/` folder (new module `recap.layout`,
  `Workspace.organize`). Added images are copied straight into `raw/` (`recap add --to` is gone);
  images dropped anywhere else in the folder move into `raw/unbatched/` at the next scan; ignored
  images stay where they are. Folders left empty are removed. Each move updates the database,
  the image's entry under `images:` in recap.yaml and the run logs that name the file, and is
  listed in `recap-data/moves.csv`; commands and runs accept an image's old path
  (`Workspace.current_path`, `sha_of`). A file that cannot be moved (open elsewhere on Windows)
  stays and is moved next time.
- **Older workspaces are reorganized automatically** the first time 5.1 opens them: images from
  anywhere in the folder, run outputs from the flat output folder, run-level files into one
  folder per run, corrected masks from `recap-data/masks/`. recap never moves a file from
  outside the workspace: a copied workspace whose run logs still name the original folder's files
  uses (and points its run logs at) its own copies.
- **Reports**: a workspace report compares "recap" (each image's latest result across the
  workspace's runs) and each comparison run with the manual counts. `recap report` and `recap
  compare` find each image's files through the run log (older flat run folders still work).
  Each image's folder keeps only its latest outputs: to compare two settings image by image, make
  one of them a comparison run.
- `.gitignore` excludes `raw/`, `processed/` and `.recapignore`.
- Tests: batch folders following assign / rename / delete and hand moves; adding images into
  `raw/`; a 5.0-style workspace reorganized on opening; a copied 5.0 workspace takes nothing from
  the original. Guide: US-31 (where files live).

## 5.0.0 — 2026-11-25
Every setting in recap.yaml, images left out with .recapignore, and every run in a workspace.
Major version: `recap run` / `run_pipeline` no longer run a settings file on its own, and the
database layout changes (an older recap cannot open a workspace once 5.0 has used it).

- **All settings in recap.yaml.** Batch and single-image settings move from the database into
  the workspace's recap.yaml, under `batches:` (each batch's note and values) and `images:` (each
  image's reason, who saved it and when, and its values), after the workspace's own sections.
  The app's Settings tab (Save to workspace / batch / this image), `recap settings set|unset|clear`,
  renaming and deleting batches, and tuning all write there, keeping the file's comments. An
  image's entry follows the file when it is moved or renamed inside the workspace. The database
  keeps which image is in which batch.
- **Upgrading a 4.3 / 4.4 workspace:** opening it copies its batch and image settings (and batch
  notes) from the database into recap.yaml, then backs up and upgrades the database (migration
  0004 removes the `level_settings` table and `batches.note`). 4.2's workspace-wide settings in
  the database still move into recap.yaml as before.
- **`input.images` is gone.** A workspace is every image in its folder and subfolders, except
  those listed in **`.recapignore`** (gitignore-like: paths, `folder/`, `*_bad.tif`, `!path`).
  New: `recap ignore PATH...` (no path: list what is ignored), `recap unignore PATH...`, and in
  the app More > **Ignore selected images** / **Stop ignoring selected images** with the table
  filter **ignored images (N)**. Ignored images keep their counts and masks but are not run,
  counted in the spot check, tuned, trained on or reported; `recap run -i` refuses them. An old
  recap.yaml's `input.images` is removed when the workspace is opened, and if it listed only
  some images, the others are written to `.recapignore`. `recap init --from FILE` does not copy
  `input.images` or another workspace's `images:` section.
- **`input.use_workspace_settings` is gone** (ignored with a note): remove a batch's or image's
  entry from recap.yaml instead.
- **Every run happens in a workspace.** `recap run FILE.yaml` and `run_pipeline(FILE)` refuse a
  settings file that is not a workspace's recap.yaml and say how to make one (`recap init FOLDER
  --from FILE`). `recap validate FILE` still checks a settings file on its own. `recap template`
  writes a file to start workspaces from. Comparing methods: `recap run FOLDER --settings
  other.yaml` (a comparison run: that file's settings in place of recap.yaml's own sections,
  outputs in its output folder, no spot check, not recorded as the images' results).
  `examples/other_settings/cellpose.yaml` is used this way.
- Run logs list the run's images (`image_files`); `final_config_*.yaml` no longer does (it is the
  settings applied). `recap report` and `recap compare` read the image list from the run log,
  and still read older run folders.
- `config_template.yaml` is regenerated from `recap template` (it had drifted), and a test keeps
  them the same.
- Tests: the old 4.4 database upgraded into recap.yaml; batches renamed, deleted and moved images
  in recap.yaml; `.recapignore` from the library, the command line and the app; comparison runs.

## 4.4.0 — 2026-11-25
recap's own window instead of the full napari window, and adding images into batches.

- **One window** (`recap gui`): the image on the left, drawn by napari's canvas only (no layer
  list, layer controls or napari menus), and four tabs on the right: **Images** (the workspace,
  the image table, runs and More, as before), **Count**, **Fix outlines** and **Settings**
  (Guided mode). A **Show** bar under the image turns each stain on or off and sets brightness;
  each tab shows only its own layers (no recap outlines while counting; only the preview in
  Settings). Ctrl+1 to Ctrl+4 switch tabs, Ctrl+Z undoes the last point or outline edit, ◀ ▶ move
  between images. **Tuning and training** open in their own window. Leaving a tab, an image or
  the window with an unsaved count, outline corrections or settings asks first. `recap gui
  --napari` keeps the 4.3 layout (napari with docked panels).
- **Count tab**: click = VRC−, Shift+click = VRC+, right-click removes the nearest point; a drag
  pans instead of adding a point. Undo, Clear, Save count, Continue my last count, and Count
  this image in Fiji instead.
- **Fix outlines tab**: Draw new (drag around a missed nucleus; only background is filled),
  Delete (click), Split (drag a line across joined nuclei), Merge (click two pieces; a small gap
  between them is closed); Undo (30 steps), Save corrected mask. Dragging pans except while
  drawing or splitting. The editing logic is in `gui/editing.py`, without Qt.
- **Adding images**: **Add images** in the app (image files or a folder, searched with its
  subfolders) and `recap add FILES_OR_FOLDERS [--batch NAME | --no-batch] [--to SUBFOLDER]
  [--note TEXT]`. Both ask which batch the images go into, or make a new one (the command
  asks when neither option is given, and refuses when it cannot ask). Images from outside the
  workspace are copied into a subfolder named after the batch; images already in the workspace
  folder are indexed where they are; an image whose content is already in the workspace is not
  copied again but still goes into the chosen batch. recap's own outputs (label images,
  `recap-data/`) are skipped. Library: `Workspace.add_images`, `workspace.image_files_in`.
- **Channel names** in the app include their channel number (`DAPI (ch 2)`, `ICP8 (ch 1)`,
  `marker (ch 0)`), so a wrong channel in the settings shows at a glance.
- Tests: `tests/test_window.py` (the editing logic; the window with Qt off-screen: tabs, layer
  visibility, clicking, drawing, saving, asking before leaving, adding images to a batch).

## 4.3.0 — 2026-11-24
One settings file and one database per workspace; the command line and the app do the same
things through the same code.

- **Workspaces** have exactly one settings file, `recap.yaml` (`input.images: []` = every image
  in the folder), and one database, `recap-data/recap.db`. `recap init FOLDER [--from FILE]` or
  the app's **New...** makes one; a 4.2 workspace's workspace-wide settings move from the
  database into recap.yaml (comments are kept when recap writes to it: ruamel.yaml). The
  example folder is now a workspace (`examples/recap.yaml`); the Cellpose settings moved to
  `examples/other_settings/cellpose.yaml`.
- **Changed commands** (they take a workspace, default the current folder's, instead of a
  settings file): `run`, `validate`, `status`, `tune`, `train`, `models compare|list`,
  `settings show` (no `-c`), `report` (a workspace: all its runs vs all its counts),
  `fiji show|check` (`-w` instead of `-c`), `count` (recap's adjusted view by default,
  `--original`; `--remember` keeps your name). A settings file that is not a workspace's
  recap.yaml still runs on its own with `recap run FILE` (no batch or image settings).
- **New commands**: `init`, `run -i IMG / --out-of-date / --no-spot-check`, `settings unset|clear`,
  `batch rename|delete`, `tune --apply-to workspace|batch:NAME`, `train --use`, `models use`.
  `settings set` now adds to a level instead of replacing it.
- **Up to date or not**: each result records a fingerprint of the settings it used (migration
  0003); `recap status` and the app say whether each image is up to date, out of date (its
  recap.yaml, batch, own settings or model changed since) or not run.
- **App**: one recap panel with the workspace (Open... / New..., recent workspaces), the image
  table (with state and a filter), **Run selected / out-of-date / all** (with progress, cancel
  and the spot check), a banner with **Run this image**, and a **Manual | Guided** switch that
  shows one set of outlines at a time and asks before dropping unsaved Guided changes. Manual
  mode: Count in Fiji, Count here with VRC− / VRC+ buttons, outline tools (New nucleus, Paint,
  Pick, Erase, Fill, brush size) with instructions, Save corrected mask. Guided mode: plain-word
  tooltips, an explanation of each Save-to level, a warning when a more specific level still
  wins, Clear this image's own settings. More: batches (rename, delete), import counts, report,
  Fiji location, your name (asked once, can be remembered), edit recap.yaml, rescan.
  Tuning: Apply the best settings to the workspace or a batch. Training: Use selected version /
  standard model, with the version in use marked.
- **Shared code** for both: `counting` (Fiji and click counts), `Workspace.save_effective`,
  `update_level`, `use_model`, `report`, `import_count`, `fiji`, `fiji.set_default`,
  `runner.run_workspace`. `docs/gui.md` lists the command and function behind every button.
- Fixes: two runs in the same second no longer overwrite each other's run log; a workspace's
  relative Fiji path works in the app too; the spot check shows each image with its own
  settings; tests no longer write to the real user settings file; report plots no longer switch
  matplotlib's global backend (safe from the app); commands work from any folder inside a
  workspace; `recap run` looks for Fiji only when the spot check needs it, and runs the spot
  check only on a whole workspace (as the app's Run all); spot-check counts are recorded even
  when the outputs are outside the folder.
- Offline bundles: the installers keep a StarDist model already in the user's cache instead of
  failing to copy over it; the Windows bundle ships the environment as `recap-env.tar` with
  `pixi-unpack.exe` (a self-extracting PowerShell script of 1.4 GiB ran out of memory);
  pixi-pack and pixi-unpack are pinned to 0.7.12.
- Windows: a second launch of the app now reliably brings the open window forward (the
  running app reads the request asynchronously; the second launch waits until it is read).
- Results from before 4.3 have no settings fingerprint, so they show as out of date until run
  again; with an invalid recap.yaml the state is "unknown".
- New: `docs/guide/`, a user guide organised by the test plan's user stories; GitHub issue
  template for defects and a pull-request checklist; `CITATION.cff`; a development-status
  notice; `.gitignore` keeps lab images, counts, results and `recap-data/` out of git everywhere.

## 4.2.0 — 2026-11-24
- **Settings levels** (`levels.py`): settings file → workspace → staining batch → image, most
  specific wins. Levels may change recovery, segmentation thresholds, fragments, measurement,
  filters and `exclude_regions`, never the model; an image's own settings need a reason.
  `recap batch assign|remove|list`, `recap settings set|show`. Run, spot check, tuning and
  training use each image's effective settings (`input.use_workspace_settings`, default on).
  New summary columns `settings`, `overridden`, `settings_reason`.
- **Database migration 0002**: `batches`, `image_batches`, `level_settings`. Workspaces from
  4.1.0 are backed up and upgraded when opened.
- **Guided mode panel**: the open image's settings in five steps (recovery, segmentation,
  fragments, filters, infection call) with live outlines and counts. Segmentation reruns only
  when a setting it depends on changes; filter and infection changes show in well under a
  second. Each value shows its level; Save stores only what differs from the level above.
- **Workspace panel**: batch and own-settings columns, multi-select, "Set batch".
- `recap gui` sets `GALLIUM_DRIVER=softpipe` on Linux (Mesa llvmpipe crashes next to TensorFlow
  on machines without a GPU).
- Verified on the day-79 image: 472 / 248 unchanged with no levels; a batch `min_area` and an
  image `vrc_weight` apply and are recorded.

## 4.1.0 — 2026-11-24
- **Database on SQLModel + Alembic** (`db.py`, `migrations/`): the workspace tables are SQLModel
  classes, upgraded by Alembic migrations shipped in the package. Opening a workspace compares
  the recap version that last wrote it with this one; if older, the database is first copied to
  `recap-data/backups/recap_v<version>_<date>_<time>.db`, then upgraded; if newer, recap refuses.
  Databases from 4.0.0 are recognised and upgraded. The CLI and the app say when this happened.
  `pixi run db-revision "..."` writes a migration; a test checks tables and migrations agree.
- **Offline bundles** (`packaging/`, `pixi run bundle <platform>`): one zip per system with the
  whole environment (pixi-pack, recap injected as a wheel), the StarDist model and installers
  (`Install recap.bat`, `Install recap.command`, `install.sh`) that unpack into the user folder,
  make a `recap` launcher and the desktop icon. Everything except Fiji. The Linux bundle was
  built, installed without pixi or a cached model, and reproduced 472 / 248.
- **CI** (`.github/workflows/bundle.yml`): on a `v*` tag, each system builds and test-installs its
  bundle and attaches it to the GitHub Release.
- Desktop icons from a bundle install run its `recap` launcher (`RECAP_LAUNCHER`).
- New dependencies: sqlmodel 0.0.50 (pinned: pre-1.0), alembic.

## 4.0.0 — 2026-11-23
Breaking: the in-process Fiji bridge is gone. Old settings files still load.

- **Removed**: tuning in Fiji windows (`interactive` section), pyimagej and Java. Fiji is now
  started as its own program and brings its own Java, so this works on macOS too. An old
  `interactive` section is ignored with a note; `interactive.fiji` is used as the new
  `validation.fiji`. `recap fiji check --start` and the automatic Fiji download are gone.
- **Counting in Fiji** (`fijicount.py`, `assets/fiji_count.groovy`): `recap count IMAGE...`, the
  spot check and the app open images in Fiji with the Multi-point tool; "Done counting" shows the
  totals and asks whether to import them. Points are saved every second; if Fiji is closed first,
  recap asks whether to keep them. One Fiji serves a whole spot check.
- **Workspaces** (`workspace.py`): `recap-data/recap.db` (SQLite) indexes images (by content),
  runs, manual counts, edited masks, model versions and tuning; paths relative to the folder.
  `recap status FOLDER`; `recap import-counts -w`; `recap report -m recap-data/recap.db`; the
  spot check's `previous_counts` also accepts recap.db.
- **Tuning** (`tune.py`, `recap tune`): random search over the VRC weight, StarDist threshold,
  fragment merging and focus / circularity / border filters, scored against edited masks
  (`evaluate.py`). Segmentation is rerun only when its settings change. Best settings written as
  a complete settings file; all trials stored.
- **Training** (`train.py`, `recap train`, `recap models list|compare`): fine-tune StarDist on
  edited masks into new versions (`recap-data/models/stardist/vN`, never overwritten), each with
  its training images and validation scores against the starting model. Cellpose training is
  implemented but untested. New setting `segmentation.cellpose_model`.
- **napari plugin** (`napari.yaml`, `gui/panels.py`): Workspace (status table, filters,
  per-image summary with plots, open with edited or program mask and last count, count in Fiji or
  by clicking, save counts and edited masks), Tuning and Training panels. `recap gui` accepts a
  workspace folder or a settings file and docks them.
- Manual counts gain a `tool` column (fiji, napari, cell-counter, multipoint-csv, typed).
- `pipeline.segment_stage` / `finish_stage` split the slow and fast parts of `process_image`.
- Docs: `docs/gui.md` shortened.

## 3.2.0 — 2026-11-23
Desktop app (early version).

- **`recap gui [CONFIG]`**: opens an image in napari with its channels (additive colours,
  percentile contrast), the counted-nuclei mask from the last run as editable outlines, and the
  excluded nuclei (hidden). Default: the day-79 example. One app per user: a second launch brings
  the open window forward; a crashed app does not block the next start.
- **`recap desktop-icon [--remove]`**: desktop icon that runs `recap gui` (Linux `.desktop` in the
  applications menu and on the desktop; Windows `.lnk` on the desktop and in the Start menu;
  macOS `recap.app` on the desktop). Old recap icons are removed first; files recap did not make
  are never touched. From a pixi environment the icon runs `pixi run --frozen ... recap gui`.
- **pixi**: new `gui` feature (napari 0.10, PyQt6) in both environments; solves on Linux,
  Windows and Apple-silicon macOS. pip: `pip install -e ".[gui]"`.
- **Docs**: `docs/gui.md` (layout, next steps, useful napari plugins) for whoever builds the app.
- 9 new tests (66 in total); the napari window itself is not opened in CI (no OpenGL there).

## 3.1.0 — 2026-11-23
Windows and Mac support.

- **Platforms**: `pixi.toml` now targets `linux-64`, `win-64` and `osx-arm64` (Apple silicon).
  On Windows, TensorFlow 2.21 and StarDist 0.9.2 come from PyPI (conda-forge's Windows builds are
  years old); everything else comes from conda-forge on every system. Both environments solve on
  all three platforms. Intel Macs and Windows on ARM remain unsupported (no TensorFlow 2.21).
- **pip**: `requirements.txt` installs `tensorflow` on Mac and `tensorflow-cpu` elsewhere.
- **Fiji search**: Windows and Mac launcher names (`fiji-windows-x64`, `ImageJ-win64`,
  `fiji-macos-arm64`, `ImageJ-macosx`, ...) and per-OS install folders (`C:\Fiji.app`,
  `%LOCALAPPDATA%`, Desktop, Downloads, `/Applications/Fiji.app`, and `Fiji` as well as
  `Fiji.app`). Launchers inside `Fiji.app/Contents/MacOS/` and `.bat` wrappers are followed.
  Settings live in `%APPDATA%\recap\settings.yaml` on Windows. Java is found as
  `java.exe` under `JAVA_HOME`.
- **Fix**: a missing Windows path in `interactive.fiji` (e.g. `C:\Fiji.app`) was taken as a
  Maven download coordinate; it is now reported as not found.
- **macOS**: `recap run` stops at once with an explanation when tuning is on, or when the spot
  check would need new counts (pyimagej cannot open Fiji windows from a command-line program on
  macOS). A spot check whose sample is covered by `previous_counts` (e.g. from
  `recap import-counts`) runs normally.
- **Fix (Windows)**: all text files are read and written as UTF-8; `report.md` with "VRC−" and
  configs with non-ASCII comments no longer fail. Console output never fails on symbols.
- **Settings files**: invalid YAML gives a readable error, with a hint when Windows backslashes
  inside double quotes are the cause.
- **CI**: tests on Ubuntu, Windows and macOS; lint on Ubuntu. Tests use a stand-in for Fiji
  everywhere, so the spot-check tests also run on the macOS runner.
- **Fix**: the run log file is closed when a run ends (Windows cannot move or delete an open
  file; matters for a GUI that runs several times in one session).
- `.gitattributes`: LF line endings in the repo on every OS; TIFF/PNG/ZIP marked binary.
- 8 new tests (57 in total).
- License holder: Shane Buckley (MIT); author in package metadata; README acknowledgements.

## 3.0.2 — 2026-11-23
- `.envrc` for direnv: activates the default pixi environment on `cd` and reloads when
  `pixi.lock` changes (`direnv allow` once). `.direnv/` ignored by git.

## 3.0.1 — 2026-11-23
- Documentation: the name recap stands for **Reconstruction of Cellular Architecture and Phenotypes**; stated in the README,
  docs, contributor guide, `recap --help`, the settings template, report headers and package metadata.

## 3.0.0 — 2026-11-23
Breaking: code layout and library interface (settings files and existing outputs still work).

- **Library + thin CLI.** `cli.py` split into modules (`config`, `io`, `segment`, `geometry`,
  `measure`, `filters`, `qc`, `pipeline`, `counts`, `importers`, `report`, `compare`, `fiji`,
  `tuning`, `spotcheck`, `runner`, `runlog`, `errors`). Public interface in `recap`:
  `load_config`, `process_image`, `process_file`, `run_batch`, `run_pipeline` (with `progress`,
  `cancel`, `decide` callbacks), `Result`, `RunResult`, `RecapError`, `ConfigError`, `Cancelled`.
  Library code never prints or exits. See `docs/architecture.md`.
- **`recap import-counts`**: counts made in plain Fiji (Cell Counter XML, Multi-point CSV with
  optional `--pixel-size`, typed totals) into a manual_counts CSV; `--by` records the counter;
  re-importing replaces. Manual counts gain `counted_by` and `origin` columns (old files still load).
- **`recap report`**: several runs and manual counts across all images: program vs manual (bias,
  limits of agreement, % VRC+, missed / merged / extra, per-nucleus VRC+ agreement), methods vs
  each other, counters vs each other, plots and `report.md`.
- **QC**: new `qc` settings; `image_summary` gains `qc_flags`, count ranges
  (`n_nuclei_low/high`, `n_infected_low/high`), saturation, VRC background and sharpness.
- **Help text** rewritten: short overview, one-line command summaries, details and examples per
  command.
- **Repo**: ruff lint/format settings, GitHub Actions CI (pixi), `pixi run test|lint|format`,
  `CONTRIBUTING.md`, `LICENSE` (MIT, holder to fill in), `docs/output_columns.md` kept in sync by a
  test, tests split by area (49).
- Run log: logging from every module goes to `run_*.log`; `recap compare` no longer exits on a
  missing file (raises `RecapError`).

## 2.9.0 — 2026-11-23
- `recap fiji` is now a command group:
  - `recap fiji set PATH [--force]` — checks a Fiji installation (folder or launcher) and saves it
    as the user default in `~/.config/recap/settings.yaml`; refuses invalid or failing installs.
  - `recap fiji check [-c config] [--start]` — validates the Fiji that would be used (layout,
    ImageJ version, launcher, plugins, Java version, pyimagej); `--start` launches it headless.
    Exit status 1 on failure.
  - `recap fiji show [-c config]` (also plain `recap fiji`) and `recap fiji unset`.
- The saved default is part of the search order (after config and environment variables, before
  PATH and common folders); a saved folder that no longer exists is skipped with a note.
- Tests: set / unset / check / precedence / Java parsing — 30 tests.

## 2.8.0 — 2026-11-23
- recap finds an installed Fiji automatically: `interactive.fiji` (now optional), then
  `$RECAP_FIJI` / `$FIJI_HOME`, launchers on PATH (symlinks and wrapper scripts followed),
  common install folders, else download. A bad `interactive.fiji` path fails before processing.
- New `recap fiji [config]`: shows which Fiji would be used, how it was found, and the Java version.
- Run log records the Fiji used (`fiji:` with endpoint and how it was found).
- `pixi.toml`: commented `[activation.env] RECAP_FIJI` for a lab-wide Fiji location.
- Tests: Fiji resolution (config, env var, PATH symlink, wrapper script, fallback, command) — 24 tests.

## 2.7.0 — 2026-11-23
- Renamed to **recap** and packaged: `pyproject.toml` installs a `recap` command
  (`recap template | validate | run | compare`, `recap --version`; also `python -m recap`).
- Code moved to `src/recap/` (`cli.py`, `compare.py`). The comparison tool is now `recap compare`.
- pixi installs recap in editable mode in every environment; tasks `segment` / `compare` replaced
  by the `recap` command (`pixi run recap ...` or `pixi shell`).
- Run log records `tool: recap` and `version` (was `script_version`); logger name `recap`.
- Tests: `recap --version`, installed command, `recap compare` (18 tests).

## Packaging update to 2.6.0 — 2026-11-23 (program unchanged)
- `pixi.toml` with `default` (StarDist, TensorFlow CPU) and `cellpose` (Cellpose 4, PyTorch CPU)
  environments, both with Fiji support (Java 21); tasks `segment`, `compare`, `test`.
- `examples/hippoc_d79_cellpose.yaml` and a run-comparison script for StarDist vs Cellpose.
- `environment.yml` now uses Java 21.

## 2.6.0 — 2026-11-20
- Optional fragment merging (`segmentation.fragment_merge: "off" | shape | shape_vrc`, `fragments`
  section): rejoins small or irregular pieces to a neighbour when the merged object is convex,
  ellipse-shaped and normal-sized; `shape_vrc` also requires ICP8 across the junction.
  Merges logged to `<image>_merges.csv`. Default off.
- Fiji tuning step 3 offers the fragment-merge mode.
- A bare `off` in YAML is accepted (YAML reads it as false).

## 2.5.0 — 2026-11-19
- Border nuclei with minimal clipping can be kept (`filters.border_max_missing`). Missing fraction
  is estimated from an ellipse fit to the uncut outline and the cut-edge length; shape
  (`border_max_fit_error`) and size (`border_area_percentiles`) checks guard against slivers.
- Clipping estimates added to the per-nucleus tables; Fiji tuning step 4 has the cutoff.

## 2.4.0 — 2026-11-19
- Final filters: focus (relative to the image's median nucleus, computed on the combined
  channel), circularity, min / max area, image border. Excluded nuclei written with reasons.
- Fiji tuning gains a filters step (now five steps).

## 2.3.0 — 2026-11-19
- StarDist segmentation method; `merge` switch; small DAPI bodies reported separately;
  `input.exclude_regions` to blank burned-in annotations.

## 2.2.0
- Infected / uninfected split in spot-check overview, comparison and per-image summary.

## 2.1.0
- Manual spot check in Fiji: random subset, overview, Cancel / Save counts / Run all,
  reuse of earlier counts by file hash.

## 2.0.0
- Typer CLI, YAML configuration validated with pydantic, Fiji tuning via pyimagej, run logs.
