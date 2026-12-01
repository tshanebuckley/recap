# recap user guide

How to use recap from start to finish, for the lab and for the undergrads who test and develop
it. Each page follows one stage of the workflow and is organised by the **user stories** of the
test plan (US-01 to US-48): what you want to do, how to do it in the app and in a terminal, how
to tell it worked, and what tends to go wrong.

```mermaid
flowchart LR
    A["1. Get started<br/>install, Fiji"] --> B["2. Workspace<br/>folder, batches"]
    B --> C["3. First pass<br/>run, count by hand,<br/>correct outlines"]
    C --> D["4. Guided settings<br/>per batch, per image"]
    D --> E["5. Tuning<br/>against manual counts"]
    E --> F["6. Train and run all<br/>model versions, report"]
    F --> G["7. Keep and share<br/>move, update, import"]
    C -.-> H["9. Modules and assistant<br/>analyses, AI, sharing"]
    D -.-> C
    E -.-> C
```

> [!WARNING]
> recap is **under development**. Check its counts against manual counts before relying on them,
> and keep copies of your images; you use it at your own risk (see the README and the MIT license).

The lab's workflow is: **recover, segment and count by hand first; then tune the settings against
those counts; then, once a few images have corrected masks, train and run everything.** The dotted arrows are normal: you
go back to counting and correcting whenever the settings change.

| Stage | Page | Stories |
|---|---|---|
| 1. Get started | [Install, open the app, set up Fiji, uninstall](01-get-started.md) | US-01 to US-04, US-37 |
| 2. Set up the workspace | [Your folder of images, adding, leaving out or deleting images, where files live, staining batches, channels](02-workspace.md) | US-05, US-29, US-30, US-34, US-31, US-06, US-33 |
| 3. First pass and manual counts | [Run, look at the channels and the mask, count, correct](03-first-pass.md) | US-07, US-08, US-35, US-36, US-09 to US-12, US-48 |
| 4. Guided settings | [Settings for a batch or one image, with a live preview](04-guided-settings.md) | US-13 to US-16 |
| 5. Tuning | [Let recap find better settings](05-tuning.md) | US-17 |
| 6. Train and run all | [Model versions, the full run, the report](06-train-and-run-all.md) | US-18 to US-20 |
| 7. Keep and share work | [Import, move, share settings and models, update, terminal and app together](07-keep-and-share.md) | US-21, US-22, US-32, US-23 to US-25, US-28 |
| 9. Modules and the assistant | [Analyses, adding and sharing modules, writing your own, the AI assistant and its drafts, the built-in model](09-modules-and-assistant.md) | US-39 to US-47 |
| Handoff and testing | [Using the test plan, recap's logs, reporting problems](08-testing-and-handoff.md) | US-38, US-26, US-27 |
| How recap counts | [The pipeline step by step, and the recovery step in detail](../pipeline.md) | |
| Words used | [Glossary](glossary.md) | |

## Three things to know first

1. **A workspace is a folder of images.** The images are in `raw/`, everything recap makes from
   them in `processed/`, both with a folder per staining batch (`batches/<batch>/`). recap adds
   one settings file, `recap.yaml` (every setting: the workspace's, each batch's, each single
   image's), and one folder, `recap-data/` (with the database `recap.db`: runs, counts, which
   image is in which batch, model versions). An optional `.recapignore` lists images to leave
   out. Copy the folder and you copy all of it.
2. **The app and the terminal are the same program.** Every button calls the same code as a
   command (the table in [`docs/gui.md`](../gui.md) lists them), and both read and write the
   same workspace. Use whichever you like; mix them freely.
3. **Settings come in levels:** the workspace (`recap.yaml`, every image) → a staining batch →
   one image. The most specific wins. Images stained together share a batch's settings; a valid
   image with weak staining can get its own, with a written reason.

## The recap window at a glance

![The recap window: the image on the left, six tabs on the right](../images/window.png)

1. **Add images**: image files or a folder, into a staining batch (US-29).
2. **Tuning and training**, **Modules**, **Assistant**: each in its own window (US-17, US-18;
   US-39 to US-46); **Method**: the counting method the window shows (US-47).
3. **◀ the image list ▶**: the open image and its state; the arrows open the previous or next one.
4. **The tabs**: **Images** (the workspace, its images, running recap), **Raw image** (every
   channel of the file, thresholding), **Masks** (the mask over the stains, VRC+ and VRC− apart),
   **Count** (count by clicking), **Fix outlines** (correct recap's outlines), **Settings**
   (settings with a live preview). Each tab's page in this guide shows it with its buttons
   numbered the same way.
5. **Show**: each stain on or off (the channel number is in its name), extras of the current tab
   such as *excluded nuclei*, and the brightness.
6. **The lock** and **the outline width**: the lock stops panning and zooming (clicks still count
   and draw), so the image stays put while you draw outlines; the width (1 to 8 px) applies to
   every outline (US-08).
7. **The legend**: what the colours on the image mean in the current tab.

The image is the lab's day-79 organoid example: DAPI blue, ICP8 green, the marker red, recap's
outlines in thin lines, magenta for VRC+ nuclei and cyan for VRC−. Scroll to zoom, drag to pan.

Each tab shows only what it needs: no recap outlines while you count, only the preview in
Settings. Ctrl+1 to Ctrl+6 switch tabs. `recap gui --napari` opens the older layout (full
napari with recap's panels) if you need napari's own tools.

**State** tells you whether recap's count for an image is still valid: *up to date*, *out of
date* (its settings or the model changed since it was run), *not run*, or *unknown* (recap.yaml
is invalid). **Run out-of-date** fixes all of them at once.

## For the undergrads

- The test plan (a shared sheet with *User stories* and *Technical checks* tabs) uses the same
  story numbers as these pages. Testing = following a page and marking the story Pass / Fail.
- Developers: [`CONTRIBUTING.md`](../../CONTRIBUTING.md), [`docs/architecture.md`](../architecture.md)
  and [`docs/gui.md`](../gui.md). New features follow the same rule as the rest of recap: a library
  function first, then its command, then its button, then a line in these pages.
