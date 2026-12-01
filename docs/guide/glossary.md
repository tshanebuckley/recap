# Glossary

[← Guide](README.md)

| Word | Meaning |
|---|---|
| **workspace** | A folder of images with one settings file (`recap.yaml`, all levels of the settings), an optional `.recapignore` (images left out) and recap's folder `recap-data/` (database `recap.db`, model versions, tuning, Fiji sessions, backups, `moves.csv`). The images are in `raw/`, everything recap makes from them (including corrected masks and reports) in `processed/`. |
| **raw/, processed/** | The workspace's two mirrored trees: `raw/batches/<batch>/` holds the images as acquired, `processed/batches/<batch>/<image>/` everything recap made from each (outputs, corrected masks); `unbatched/` in both for images in no batch; `processed/runs/`, `comparisons/`, `reports/` for runs and reports. |
| **previous/, previous_runs/** | In an image's folder under `processed/`: the outputs of the run before the latest, and each earlier run's outputs zipped as `<date_time>.zip`. Corrected masks are never moved there. |
| **ignored image** | An image listed in `.recapignore`: kept in the folder and in the database, but not run, counted, tuned, trained on or reported. `recap ignore` / `unignore`, or Ignore in the app. |
| **recap.yaml** | The workspace's settings, for every image. The workspace level of the settings. |
| **batch** (staining batch) | Images stained together. A batch can change some settings for its images. |
| **own settings** | Settings saved for one image only, with a reason. |
| **level** | Where a setting comes from: workspace → batch → image; the most specific wins. |
| **state** | Whether recap's count for an image is *up to date* with its current settings and model, *out of date*, *not run*, or *unknown* (invalid recap.yaml). |
| **run** | recap processing images: each image's outputs in its folder under `processed/`, the run's summary and log in `processed/runs/<date>/`, recorded in the workspace. |
| **spot check** | Before a full run, counting a random sample by hand to see how recap compares (`validation.enabled`). |
| **recovery** | Combining DAPI and ICP8 into the image the model sees, so infected nuclei with weak DAPI are still found ([details](../pipeline.md#1-recovery)). |
| **segmentation** | Finding the nuclei's outlines (StarDist by default). |
| **channel** | One stain in the image file, numbered from 0 (for RGB exports red = 0, green = 1, blue = 2). The settings say which channel is DAPI, ICP8 and the marker; a batch or an image can say otherwise (Set channels...). |
| **Otsu's method** | Choosing a threshold automatically: the brightness that best separates the pixels into a dark and a bright group. recap's classical method and the Raw image tab use it. |
| **watershed** | Splitting touching objects along the valleys between them, from one seed per object (the peaks of the distance to the background). |
| **deleted images** | Images taken out of the workspace with Delete: their files, outputs and records are moved to `recap-data/deleted/<date_time>/`, so they can be recovered by hand. |
| **fragments** | Pieces of one nucleus that the model split; recap can rejoin them. |
| **filters** | Rules that drop outlines that are not whole, in-focus nuclei (focus, roundness, area, border). |
| **VRC+ / VRC−** | Nuclei with / without detectable viral replication compartments (ICP8). VRC+ nuclei are infected; a VRC− nucleus may still be infected at an earlier stage. |
| **manual count** | Nuclei counted by a person, in Fiji or in the app, stored with their name. |
| **corrected mask** | recap's outlines for an image after a person fixed them; what training learns from and model versions are compared on. |
| **tuning** | Trying settings for the steps that need no training (recovery, segmentation thresholds, filters, infection call) and keeping those whose counts come closest to the manual counts. |
| **F1** | The score of model versions (training, `recap models compare`), 0 to 1: high when recap finds the real nuclei of the corrected masks and adds few extra ones. |
| **telemetry** | recap's log messages and timings sent to an OpenTelemetry server the lab names (`OTEL_EXPORTER_OTLP_ENDPOINT`); off unless set. |
| **model version** | A StarDist (or Cellpose) model trained on the workspace's corrected masks: `v1`, `v2`, ... |
| **Raw image / Masks tabs** | Looking at an image in the app: every channel of the file (with thresholding), or the saved mask over the stains with VRC+ and VRC− apart. |
| **Count / Fix outlines / Settings tabs** | The ways to work on an image in the app: count by hand, correct recap's outlines, or adjust settings with a live preview (Guided mode for recap's own method; a module's method shows its own settings). With `recap gui --napari` the first two are *Manual mode* and the third is *Guided mode*. |
| **adjusted view** | The image as recap sees it (DAPI blue, ICP8 green, normalised), used for counting in Fiji. |
| **QC flags** | Warnings per image (saturation, blur, few nuclei...) in the last column of the table and the image summary. |
| **module** | A folder of code that adds analyses or a way of counting to recap, with its own version, skill files and tests. Every workspace has the built-in `hsv1-nuclei` (recap's DAPI + ICP8 counting). [Page 9](09-modules-and-assistant.md); writing one: [modules.md](../modules.md). |
| **analysis** | Something a module computes from an image's results (numbers, a table), saved in the image's `modules/` folder. Never changes recap's counts. |
| **counting method** | A way of counting an image: recap's own (`hsv1-nuclei`) or a module's pipeline (`module` or `module:pipeline`). An image can be counted by several; each keeps its own results ([US-47](09-modules-and-assistant.md#us-47-count-with-several-methods-and-compare-them)). |
| **active method** | The counting method the app shows and `recap run` uses unless told otherwise (top bar > Method; `pipeline:` in recap-modules.yaml). |
| **VRC mark** | A person's VRC+ or VRC- for one nucleus of a corrected mask; it wins over recap's call ([US-48](03-first-pass.md#us-48-mark-nuclei-vrc-or-vrc--in-a-corrected-mask)). |
| **recap-modules.yaml, recap-modules.lock** | The modules a workspace uses (and version ranges) / the exact versions, commits and content hashes recap locked, so a run can be repeated with the same code. A copy of the lock goes into each run folder. |
| **.recapmod file** | A module packed as one file (with its hash), to share without GitHub or internet. |
| **release** | A version of a module (`1.2.0`): tests pass, then a commit and a git tag `v1.2.0`. |
| **assistant** | An AI you chat with in recap: the built-in model by default, or Claude, Microsoft 365 Copilot, Azure OpenAI, OpenAI, Gemini, Ollama. It works through recap's functions and asks before changing anything. |
| **built-in model** | The open AI model (Qwen3.5-4B, Apache 2.0) that runs on your computer, so the assistant works offline and nothing leaves the computer. A 3 GB file, installed once ([US-46](09-modules-and-assistant.md#us-46-use-the-assistant-without-internet-the-built-in-model)). |
| **data policy** | What the assistant may send to the AI: numbers only (default), small previews (each one asked), or anything. Asked the first time. |
| **approval** | Your Yes or No when the assistant wants to change settings or run images; it waits for it. |
| **skill file** | `SKILL.md`: instructions an AI reads to know when and how to use something (recap's own, and each module's). |
| **draft** | A module the assistant is writing or changing, in `modules/drafts/`. It runs nowhere until it is enabled: automatically when its tests pass, if you chose that when it started, or by you after reviewing it. |
