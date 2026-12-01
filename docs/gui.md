# The recap desktop app

```bash
pixi run recap gui [FOLDER]                # recap's window (default: the last workspace)
pixi run recap gui --napari [FOLDER]       # the 4.3 layout: full napari with recap's docked panels
pixi run recap desktop-icon                # icon that runs the first line
xvfb-run -a pixi run recap gui             # Linux without a screen (testing)
```

One window: the image on the left, drawn by napari's canvas alone (no layer list, layer
controls or napari menus), a **Show** bar under it (the lock, the outline width, each stain on or
off, the extras of the current tab, brightness), a legend of the current tab's colours, and six
tabs on the right: **Images**, **Raw image**, **Masks**, **Count**, **Fix outlines**,
**Settings**. The top bar has **Add images**, **Tuning and training**, **Modules** and
**Assistant** (each in its own window) and ◀ the image list ▶. How to use them, step by step: the [user guide](guide/README.md). Every
button calls the same library function as the command beside it, on the same `recap.yaml` and
`recap-data/recap.db`:

| In the app | Command | Library |
|---|---|---|
| Images: Open... / New... (folder without recap.yaml) | `recap init FOLDER [--from FILE]` | `workspace.init_workspace` |
| Add images (files or a folder), then the batch (copied into raw/batches/<batch>/) | `recap add FILES/FOLDERS [--batch NAME / --no-batch]` | `Workspace.add_images` |
| Images: table, filter, Rescan | `recap status` | `Workspace.scan`, `Workspace.status` |
| Images: More > Ignore / Stop ignoring selected images; filter *ignored images* | `recap ignore PATH...`, `recap unignore PATH...`, `recap ignore` | `Workspace.ignore`, `unignore` (`.recapignore`) |
| Images: right-click > Set channels... (these images / their batch / every image) | `recap settings set input.dapi_channel=N input.vrc_channel=M [--batch / --image --reason]` | `Workspace.set_channels` (then `save_effective`) |
| Images: right-click > Delete... (moved to recap-data/deleted/) | `recap delete IMG... [--yes]` | `Workspace.delete_images` |
| Images: right-click > Show image file in its folder, Open output folder, Copy path | (the paths: `recap status`) | `Workspace.image_path`, `image_folder` |
| Raw image: a channel or a merge, Find objects | `recap threshold IMG -c N [-c M --weight-channel M --weight W] [-o FILE]` | `explore.merge`, `explore.threshold` |
| Masks: VRC+ / VRC- (and the Images tab's outline colours) | (the run's `*_nuclei.csv`, column `infected`) | `explore.classify` |
| Images: Run selected / out-of-date / all, Run this image | `recap run [-i IMG] [--out-of-date]` | `runner.run_workspace` |
| Images: Set batch..., More > Batches... (files move to the batch's folders) | `recap batch assign / remove / rename / delete / list` | `Workspace.assign_batch`, `rename_batch`, `delete_batch` (then `Workspace.organize`) |
| Settings: Save to workspace / batch / this image (all into recap.yaml) | `recap settings set [--batch / --image --reason]` | `Workspace.save_effective`, `update_level` |
| Settings: Clear this image's own settings | `recap settings clear --image IMG` | `Workspace.set_level_settings` |
| Settings: values and where they come from | `recap settings show IMG` | `Workspace.resolve` |
| Count: Count this image in Fiji instead | `recap count IMG` | `counting.count_in_fiji` |
| Count: click, Save count | (none: clicking needs the app) | `counting.save_count` |
| Fix outlines: Save corrected mask | (none: drawing needs the app) | `Workspace.save_mask` |
| Images: More > Import counts... | `recap import-counts IMG FILE` | `Workspace.import_count` |
| Images: More > Report (processed/reports/) | `recap report` | `Workspace.report` |
| Images: More > Fiji location... | `recap fiji show / set` | `Workspace.fiji`, `fiji.set_default` |
| Images: More > Your name for counts... | `recap count --by NAME --remember` | `counts.remember_counter_name` |
| Images: More > Edit settings file | edit `recap.yaml` | |
| Images: More > Export / Import settings file... (with the model: a .zip) | `recap settings export FILE [--with-model] / import FILE` | `transfer.export_settings`, `import_settings` |
| Images: Summary | `recap status` (one image) | `Workspace.image` |
| Tuning: Run tuning, Apply (scored against the manual counts) | `recap tune [--apply-to workspace / batch:NAME]` | `tune.tune`, `tune.apply_tuned` |
| Images: More > Uninstall recap... | `recap uninstall [--all-versions] [--remove-settings] [--remove-model]` | `uninstall.plan`, `uninstall.uninstall` |
| (start-up details and messages in the terminal; log file) | `recap --log-level DEBUG COMMAND`, `RECAP_LOG_LEVEL` | `logs.configure`, `logs.log_startup` |
| Training: Train, Compare, Use selected / standard | `recap train`, `recap models compare`, `recap models use` | `train.train`, `train.compare_models`, `Workspace.use_model` |
| Training: Export selected version..., Import a model... | `recap models export VERSION FILE.zip`, `recap models import FILE [--use]` | `transfer.export_model`, `import_model` |
| Top bar: Method (the active counting method) | `recap modules use-pipeline NAME`; `recap run/status/tune/train --method NAME` | `ModuleManager.use_pipeline`, `methods` |
| Settings tab, a module's method: its settings, live preview, Save to | `recap settings set modules.MODULE.OPTION=V [--batch/--image]` | `method_settings.MethodSettingsPage`, `manager.preview`, `Workspace.save_effective` |
| Fix outlines: VRC+ / VRC- | (corrected masks only in the app) | `OutlineEdit.mark`, `Workspace.save_mask(vrc=...)` |
| Modules: the table | `recap modules list` | `ModuleManager.status` |
| Modules: Add (GitHub, git address, folder, .recapmod file) | `recap modules add SOURCE [--version RANGE]`, `recap modules import FILE` | `ModuleManager.add` |
| Modules: Remove, Use for counting | `recap modules remove NAME`, `recap modules use-pipeline NAME` | `ModuleManager.remove`, `use_pipeline` |
| Modules: Update, Lock | `recap modules lock [--update NAME / --update-all]`, `recap modules sync` | `ModuleManager.lock`, `sync` |
| Modules: Export... | `recap modules export NAME [-o FILE]` | `store.export_archive` |
| Modules: New module..., Test, Release..., Publish to GitHub... | `recap modules new / test / release / publish`, `recap modules github-login` | `ModuleManager.new`, `manager.run_module_tests`, `release`, `publish` |
| Modules: Run an analysis | `recap modules run MODULE ANALYSIS [IMG...] [--param K=V]` | `ModuleManager.run_analysis` |
| Modules: Drafts (Review, Enable..., Discard; *Enable it automatically when its tests pass*) | `recap ai drafts list / review / enable / auto / discard` | `ai.drafts` |
| Assistant: the AI, Settings..., Sign in... | `recap ai providers / setup / login / logout / status` | `ai.config`, `ai.auth`, `ai.providers` |
| Assistant: Set up the model... (the built-in model: from a file or its first part, download, remove, Check it works) | `recap ai model status / install [FILE] / remove / check` | `ai.local` |
| Assistant: the question when it starts a module (enable automatically, or review first) | `recap ai chat` asks the same | `Session(decide_draft=...)`, `ai.drafts.set_choice` |
| Assistant: What it may see... (asked on first use) | `recap ai policy [numbers / previews / anything]` | `ai.config.AISettings.policy` |
| Assistant: Send, approvals, New chat | `recap ai chat [WS] [-m TEXT]` | `ai.agent.Session` |

**What each tab shows.** Images and Fix outlines: the stains and recap's outlines (the
corrected ones if any; VRC+ magenta, VRC− cyan, drawn or split since yellow), *excluded nuclei*
(grey) on request. Raw image: every channel of the file with its own colour and brightness, and
the objects found (yellow). Masks: every channel and the saved mask's VRC+ and VRC− nuclei, as
outlines or with only the nuclei visible. Count: the stains and your points only. Settings: the
stains and the live preview (VRC+ magenta, VRC− cyan), *recovered (DAPI + ICP8)* and *preview
excluded* on request. So there is only ever one set of outlines. The Raw image and Masks tabs
load the image the first time they are shown, and **Open in new window** gives either one a
window and canvas of its own that follows the open image.

**Mouse.** Scroll zooms, dragging pans; the **lock** in the Show bar turns both off (clicks
still count and draw). Count: click = VRC−, Shift+click = VRC+, right-click
removes the nearest point (within about 12 screen pixels); a drag still pans. Fix outlines:
Draw new and Split use the drag (panning is off while they are chosen; switch to Delete or
Merge to pan), Delete and Merge use clicks.

**Keys.** Ctrl+1 to Ctrl+6 switch tabs; Ctrl+Z undoes the last point (Count) or edit (Fix
outlines).

**Asking first.** Another image (or the same one reloaded, after its channels change), another
workspace, leaving the Count, Fix outlines or Settings tab, or closing the window with an unsaved
count, unsaved outline corrections or unsaved settings asks: Save, Discard (back to what was
saved, so nothing unsaved lingers) or Cancel. A run
uses saved settings only.

## Code

| File | Role |
|---|---|
| `src/recap/gui/window.py` | recap's window: canvas, Show bar (lock, outline width), legend, top bar, the Count and Fix outlines tabs, which layers each tab shows, the mouse |
| `src/recap/gui/channelview.py` | The Raw image and Masks tabs (one page class, in the window or in a window of its own), the lock icon, outline colours |
| `src/recap/explore.py` | Merging channels, thresholding and watershed on any channel, the VRC+ call for any mask (no Qt; `recap threshold`) |
| `src/recap/gui/editing.py` | Counting points and outline edits (draw, delete, split, merge, undo), no Qt |
| `src/recap/napari.yaml` | Plugin manifest: recap, Tuning, Training (for `--napari` and napari's Plugins menu) |
| `src/recap/gui/main_panel.py` | The recap panel (the Images tab): workspace, table and its right-click menu, runs, More; with `--napari` also the Manual / Guided switch and Manual mode |
| `src/recap/gui/guided.py` | The Settings tab (Guided mode): the settings steps, preview layers, saving to a level |
| `src/recap/gui/jobs.py` | Tuning (manual counts) and Training (corrected masks) tabs |
| `src/recap/gui/modules_window.py` | The Modules window: the workspace's modules, adding, versions and sharing, running analyses, the assistant's drafts |
| `src/recap/gui/method_settings.py` | The Settings tab: recap's guided steps for its own method, a module method's settings form with a live preview for the others |
| `src/recap/gui/assistant.py` | The Assistant window: the AI, sign-in, the data policy, the chat (in a background thread; approvals asked in the window) |
| `src/recap/gui/dialogs.py` | Image summary, batches, Fiji location, making a folder a workspace, adding images into a batch, channels, deleting images, uninstalling |
| `src/recap/gui/common.py` | Shared state (`STATE`), background work, questions from a background thread, tables, remembered names and workspaces |
| `src/recap/gui/panels.py` | Index of the panels (what the manifest points at) |
| `src/recap/gui/app.py` | `recap gui`: recap's window, or with `--napari` the napari viewer with docked panels |
| `src/recap/gui/data.py`, `preview.py` | What an image view contains; Guided mode's preview (no Qt; segmentation reruns only for settings in `MODEL_STAGE_SETTINGS`) |
| `src/recap/gui/single_instance.py` | One app per user |
| `src/recap/stardist_worker.py` | StarDist (and StarDist training) in a helper process for the app |
| `tests/test_window.py` | The editing logic; the window with Qt off-screen and no canvas |
| `tests/test_panels.py`, `tests/test_guided.py` | Panels with Qt off-screen and a stand-in viewer |

**Logging.** `recap gui` (like `run`, `tune` and `train`) prints its start-up details in the
terminal (version, where it is installed, Python, system, the log file, where telemetry goes) and
then what it does, rendered by structlog; everything also goes to `logs/recap.log` in the user
settings folder. Set `OTEL_EXPORTER_OTLP_ENDPOINT` to send the same messages and the timing of
runs, images and tuning trials to an OpenTelemetry server (through Pydantic's Logfire SDK, which
is never pointed at Logfire's own service). Code: `src/recap/logs.py`; on exit the app flushes it.

**The assistant's thread.** The Assistant window runs `Session.send` in a `QThread`. When the AI
wants a change (or, with the *previews* policy, a picture), the session calls the window's
`approve` from that thread; a queued signal asks in the window and the thread waits on a
`threading.Event` for the answer. The tests run it both ways (`threaded=False` asks directly).

Rules: panels call the library and hold no logic (a new feature gets its library function and
command first, then its button); Qt-free code stays testable without a screen (CI has no OpenGL,
so tests use napari's ViewerModel without a canvas); napari is pinned to 0.10.x, so upgrade on purpose.

**TensorFlow stays out of the app's process.** StarDist runs in a helper process
(`src/recap/stardist_worker.py`, started on first use, restarted if it stops, ended when the app
closes; its log is `recap_stardist_worker.log` in the temp folder). The app sends it the combined
image and gets the outlines back; training from the Training tab runs there too. So the window's
process never loads TensorFlow: Mesa's fast llvmpipe renderer works on Linux without a GPU
(about 50 ms per redraw; it crashed next to TensorFlow, so recap used to force softpipe at several
seconds per redraw), the app exits promptly, and TensorFlow's libraries never load next to the
window's thread (the Windows "Not Responding" freeze on the first segmentation). The command line
runs StarDist in its own process, as before.

**OpenGL.** napari draws with OpenGL, and recap checks for it before opening the window: without
it, recap says what to do (a message box and the same text in the terminal) instead of failing
with a traceback on the first image. On **NixOS** the graphics driver is in `/run/opengl-driver`,
where the OpenGL loader in recap's environment (libglvnd from conda-forge) does not look (Qt
prints `EGL not available`). `recap gui` then restarts itself once with

```
__EGL_VENDOR_LIBRARY_DIRS=/run/opengl-driver/share/glvnd/egl_vendor.d
LD_LIBRARY_PATH=/run/opengl-driver/lib:$LD_LIBRARY_PATH
```

which gives the real GPU driver (tested: AMD Radeon 680M, radeonsi). It does nothing on other
systems, or when `__EGL_VENDOR_LIBRARY_DIRS` is already set; `RECAP_SYSTEM_GL=0` turns it off.
Other programs in the environment (napari on its own, a script) need the two variables set by
hand, for example in `.envrc`. If `/run/opengl-driver` is missing, enable graphics in the NixOS
configuration (`hardware.graphics.enable = true;`). Linux without a GPU (a VM, a remote desktop)
needs Mesa installed on the system; recap then uses its software renderer.

**Window size.** The window opens at 1500 x 950, or smaller on a smaller screen, and keeps itself
on the screen. It needs about 460 x 300 whatever the text size: the top bar, the Show bar and
every tab page scroll sideways when the window is narrower than they are, so no row of buttons
sets the window's width (text is wider on Windows: the minimum there was 1020 px before 5.3.5).
The side panel opens wide enough for its widest page when the screen allows.

## Next steps

1. Guided mode for the settings it does not show yet (`fragments`, `qc`).
2. Per-nucleus scores in `recap report` with corrected masks as the reference.
3. The assistant panel (deferred).

## napari plugins worth trying

These work in full napari (`recap gui --napari`, or napari itself), not in recap's window.
Install into a separate pixi environment (several bring PyTorch).

| Plugin | Use |
|---|---|
| micro-sam | Click-prompted segmentation; fastest way to draw or fix nuclei |
| napari-nninteractive | Promptable 3D segmentation; heavy for 2D, best with a GPU |
| cellpose-napari, stardist-napari | Run either model on the open image |
| napari-skimage-regionprops | Measurement tables for a mask |
| napari-clusters-plotter | Plot nucleus features, select groups |
| ndevio | Read CZI / LIF / ND2 directly |
