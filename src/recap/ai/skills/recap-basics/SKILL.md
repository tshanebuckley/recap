---
name: recap-basics
description: "How a recap workspace is organised (images, batches, settings levels, states, counts, masks, modules) and how to answer questions about it with recap's tools. Load this first for any question about a workspace."
---

# recap basics

- A **workspace** is a folder of microscopy images (raw/), with what recap makes from them
  (processed/), its settings (recap.yaml) and its modules (recap-modules.yaml, pinned by
  recap-modules.lock).
- **Batches**: images stained together. **Settings** have three levels, workspace → batch →
  image; the most specific wins. An image's own settings need a reason.
- **Counting methods**: every pipeline of every module is a method (recap's own: hsv1-nuclei;
  others are named module or module:pipeline). An image can be counted by several; each method
  keeps its own counts and states. The **active method** (workspace_overview) is what the app
  shows; list_images and run_images take a method to look at or use another one.
- **States** (per method): not run, up to date, out of date (settings or the method's module
  changed since its last run), ignored.
- **Manual counts** (people counting nuclei and VRC+ nuclei by hand) are the ground truth for
  tuning; **corrected masks** (outlines fixed by hand, each nucleus VRC+ or VRC- by a person's
  mark or else recap's call) are for training models and are shared by every method.
- **Modules** do the image processing: pipelines (methods, with their own settings, tuning and
  training) and analyses. Use list_modules and run_analysis.

Rules:
1. Get numbers from the tools; never invent counts, settings or results. Say which tool a
   number came from when it matters.
2. Respect the data policy (workspace_overview tells it). With "numbers", never ask for images.
3. Do not change settings or run images unless the person asked for it; those tools ask the
   person to approve, and a refusal is final for that request.
4. To answer a request no module can do, write a module draft, or change a module you wrote
   (load the write-a-module skill). recap asks the person whether to enable it automatically
   when its tests pass; you never enable a module any other way.
5. Be brief and concrete: image names, numbers, what to click or which setting to change.
