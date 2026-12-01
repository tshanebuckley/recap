# 3. First pass and manual counts

[← 2. Workspace](02-workspace.md) · [Guide](README.md) · Next: [4. Guided settings →](04-guided-settings.md)

The first pass gives recap's outlines and counts for every image, and the lab's own counts and
corrections for a few. Those few are what everything later is checked against.

## US-07 Get recap's first outlines and counts

*As a lab member, I get recap's first outlines and counts for all my images.*

| In the app | In a terminal |
|---|---|
| **Run all** (or select images and **Run selected**); **Cancel** stops after the current image | `recap run` (all), `recap run -i IMG`, `recap run --out-of-date` |

Each image is run with its own settings (recap.yaml → its batch → itself). Each image's tables,
label images and QC overlay go to its own folder, `processed/batches/<batch>/<image>/` (or
`processed/unbatched/<image>/`), next to its corrected masks; the run's `image_summary_*.csv`,
`all_nuclei_*.csv` and run log go to `processed/runs/<date>/` (see US-31). Running an image again
keeps the run before in its folder's `previous/` and zips earlier ones into `previous_runs/`.
Columns are explained in [`docs/output_columns.md`](../output_columns.md).

**Done when:** counts appear and the state is *up to date*. The example image gives
**472 nuclei, 248 VRC+**; on Windows or Mac, write down any difference.

**Spot check:** with `validation.enabled: true` in recap.yaml, **Run all** (and `recap run`
without `-i`) first asks you to count a random sample by hand in Fiji, reusing counts already
in the workspace, then shows how recap compares before running everything. Runs of selected
images skip it.

**Watch out for:** the first StarDist run downloads the model (about 5 MB) unless it came with
the installer. QC flags in the last column (for example `saturated_vrc`, `blurry_vs_batch`)
are worth a look before trusting an image's count.

## US-08 Look at an image

*As a lab member, I open an image and clearly see the stains and recap's outlines.*

Double-click an image in the **Images** tab (or **Open image**, or ◀ ▶ in the top bar). DAPI
is blue, ICP8 green, the third channel (the marker) red, each scaled to its own range. The
**Show** bar under the image turns each stain on or off and sets the brightness; the channel
number is in each name, so a wrong channel in the settings shows at once (fix it with
right-click > **Set channels...**, US-33). The Images tab shows recap's outlines, coloured by
recap's call: **magenta = VRC+**, **cyan = VRC−** (with the image's settings, for the corrected
mask too); tick *excluded nuclei* to see what the filters removed (grey, filled). The **legend**
under the Show bar says what each colour means in the current tab.

At the left of the Show bar:

| Control | What it does |
|---|---|
| **the lock** | stops panning and zooming, in every tab, so the image stays exactly where it is (for drawing outlines); clicks still count and draw. Click it again to unlock. |
| **outline N px** | the width of every outline (recap's, the preview's, the Raw image and Masks tabs'), 1 to 8 px: thin to see the stains, thick to see the outlines on a zoomed-out image |

**Done when:** the stains are readable and there is one set of outlines on the nuclei, in the
colours the legend gives.

**Basics:** scroll to zoom, drag to pan. Ctrl+1 to Ctrl+6 switch between the Images, Raw image,
Masks, Count, Fix outlines and Settings tabs.

## US-35 Look at every channel and try a simple threshold

*As a lab member, I look at every channel of the image file, each as bright as I need, and see
what a simple threshold (Otsu's method, then watershed) finds in one channel or in a merge of
channels.*

| In the app | In a terminal |
|---|---|
| The **Raw image** tab | |
| *Find objects in* a channel, or *a merge of channels*; **Find objects** | `recap threshold IMG -c 2` (or `-c 2 -c 1 --weight-channel 1 --weight 1.5` for a merge; `-o objects.tif` saves them) |

![The Raw image tab: the recovery merge thresholded](../images/raw_tab.png)

1. **Open in new window**: this view in a window of its own (for example on a second screen),
   with its own lock and outline width; it follows the image open in the main window.
2. **Channels**: every channel of the file, whatever the settings call them (the settings' name
   is shown beside the number). Each has an on/off box, a colour, and a brightness range: drag
   the left end up to hide the background, the right end down to brighten. **auto** goes back to
   the 0.5th to 99.8th percentile.
3. **Find objects in**: one channel, or a merge of channels.
4. **The merge** (shown for *a merge of channels*): tick the channels to merge, choose the one the
   weight applies to and the weight. Each channel is scaled 0 to 1, the weighted one multiplied,
   and the brightest kept at each pixel. It starts as recap's recovery step: DAPI and ICP8, the
   weight on ICP8 (`normalization.vrc_weight`). *show the merged channel* adds it as a grey layer.
5. **The method**: the threshold (*otsu*: the value that best separates dark and bright pixels;
   *li*, *triangle*), the typical diameter (sets the smallest object kept and how readily
   touching objects are split), the smoothing, and whether to split touching objects by
   watershed.
6. **Find objects** and the result: how many objects, the threshold (0 = darkest, 1 = brightest),
   the smallest object kept and the watershed's seed height. The objects are yellow outlines.

This is recap's classical method on any channel. Nothing is saved and nothing in the workspace
changes; use it to see whether a stain is clear enough, which channel holds the nuclei, or how the
merge changes what is found ([the recovery step](../pipeline.md#1-recovery)).

**Done when:** each channel can be turned on and off and made brighter, and **Find objects**
outlines objects and gives their number.

**Watch out for:** a threshold count is a rough check, not recap's count: recap's model
(StarDist) separates touching nuclei far better than a watershed. The Show bar's stain boxes and
brightness are hidden in this tab and the Masks tab, since each channel has its own controls here.

## US-36 See the mask over the stains, VRC+ and VRC− apart

*As a lab member, I look at the image's mask over the stains, with VRC+ and VRC− nuclei shown
separately, either as outlines or with only the nuclei visible.*

Open an image and choose the **Masks** tab.

![The Masks tab: only the nuclei and what is inside them](../images/masks_tab.png)

1. **Which mask**: the latest corrected mask and who made it (and how many nuclei were marked
   VRC+ or VRC− by hand, US-48), or else the latest run of the method chosen in the top bar.
2. **VRC+ nuclei (magenta)** and **VRC- nuclei (cyan)**: each on or off; the count is below. The
   call is the one that belongs to the mask: the run's own, or on a corrected mask your marks and
   recap's call (with the image's settings) for the nuclei you did not mark.
3. **Outlines over the whole image**, or **Only the nuclei and what is inside them** (everything
   else black, so only what was counted is visible; back on the whole image, debris or a missed
   nucleus stands out as stain without an outline).
4. **The legend**.

The channels have the same controls as in the Raw image tab, and **Open in new window** puts this
view in its own window.

**Done when:** each class can be shown alone, and the nuclei-only view shows exactly the
outlined nuclei.

**Watch out for:** the Masks tab shows the saved mask: outline corrections not yet saved (Fix
outlines) are not in it.

## US-09 Count nuclei by hand in Fiji

*As a lab member, I count nuclei by hand in Fiji and the count is stored in recap under my name.*

| In the app | In a terminal |
|---|---|
| Open the image; **Count** tab: **Count this image in Fiji instead** | `recap count IMG... --by ana --remember` |

The first time, recap asks your name (tick *Remember on this computer*; change it later in
Images > More > **Your name for counts...**). Fiji opens the image in recap's adjusted view (DAPI
blue, ICP8 green, the same contrast recap uses) with the Multi-point tool:

- click every nucleus; **counter 0 = VRC−**, **counter 1 = VRC+**;
- to switch counters, double-click the Multi-point tool and change *Counter*;
- press **Done counting** in the small recap window: Fiji shows the totals and asks whether to
  import them.

Points are saved every second. If Fiji closes before you import, recap asks whether to keep
the points. `recap count --original` shows the image file as it is instead of recap's view.

**Done when:** the table shows your count and name, and the app stayed usable while Fiji was
open.

**Watch out for:** count the same field you would report, including border nuclei the way the
protocol says. Two people counting the same image is useful: the report compares counters
(US-20).

## US-10 Count by clicking in the app

*As a lab member, I count by clicking in the app instead of Fiji.*

Open an image and choose the **Count** tab. recap's outlines are hidden so they do not guide
your eye.

| To | Do |
|---|---|
| mark a VRC− nucleus | click it (blue point) |
| mark a VRC+ nucleus | Shift+click it (orange point) |
| remove a point | right-click it |
| undo the last change | **Undo** or Ctrl+Z |
| start again | **Clear** (asks first; **Undo** brings the points back) |
| move around | scroll to zoom, drag to pan (a drag never adds a point) |

![The Count tab while counting](../images/count_tab.png)

1. **Totals**, updated as you click: VRC− (blue points), VRC+ (orange points), total.
2. **Undo**, **Clear**, **Save count** (under the name shown just above, *Counting as ...*).
3. **Count this image in Fiji instead** (US-09).

The totals update as you click. **Save count** stores it under your name; **Continue my last
count** brings back your saved points on that image to carry on.

**Done when:** the saved totals match what you clicked, and the table shows the count.

**Watch out for:** unsaved points belong to this tab and this image. Leaving a tab, opening another image or workspace, or closing the window with unsaved work
asks: **Save** (then go on), **Discard** (back to what was saved: nothing of the unsaved work is
left behind, also when you come back) or **Cancel** (stay). A count is
saved only with **Save count** (or Save in that question).

## US-11 Correct recap's outlines

*As a lab member, I correct recap's outlines on an image and save the corrected mask.*

Open an image and choose the **Fix outlines** tab. Pick a tool, then:

| Problem | Tool | What to do |
|---|---|---|
| recap missed a nucleus | **Draw new** | drag around it; when you let go the outline is filled (only where there is no nucleus yet) |
| an extra object (debris, a fragment that is not a nucleus) | **Delete** | click it |
| two nuclei joined into one | **Split** | drag a line across the join, from outside to outside |
| one nucleus in two pieces | **Merge** | click one piece, then the other |
| recap's VRC+ / VRC- call is wrong for a nucleus | **VRC+ / VRC-** | click: VRC+, Shift+click: VRC-, right-click: back to recap's call (US-48) |

![The Fix outlines tab](../images/outlines_tab.png)

1. **The tools**: Draw new, Delete, Split, Merge, VRC+ / VRC-; the chosen one is highlighted.
2. **What the chosen tool does**, and below it the number of nuclei in the mask (and how many you
   marked VRC+ and VRC-).
3. **Undo**, **Save corrected mask**.

**Undo** (or Ctrl+Z) goes back one edit at a time. While Draw new or Split is chosen, dragging
draws instead of panning; choose Delete or Merge to pan again. To keep the image from moving at
all while you draw (a scroll of the mouse wheel zooms), click the **lock** in the Show bar
(US-08). New outlines and split pieces are yellow until the image is run again; magenta and cyan
are recap's VRC+ and VRC− call. **Save corrected mask** keeps it
(as `<image>_corrected_<N>.tif` in the image's folder under `processed/`; earlier versions are
kept too). Corrected masks are what training learns from (stage 6; tuning uses manual counts),
so a few careful ones are worth more than many rough ones. Leaving a tab, opening another image or workspace, or closing the window with unsaved corrections
asks: **Save** (then go on), **Discard** (back to what was saved: nothing of the unsaved corrections is
left behind, also when you come back) or **Cancel** (stay).

**Done when:** the table's *corrected* column counts it and the image reopens with your
corrections.

**Watch out for:** correct the whole image, not just the obvious mistakes: anything left wrong
teaches training the wrong thing. Aim for at least 5 corrected images before training, from
different batches. A nucleus whose outline is the wrong shape:
Delete it, then Draw new.

## US-48 Mark nuclei VRC+ or VRC- in a corrected mask

*As a lab member, I say which nuclei of a corrected mask are VRC+ and which are VRC-, where
recap's call is wrong, and everything that uses the mask follows my marks.*

In **Fix outlines**, choose **VRC+ / VRC-**. Click a nucleus to mark it VRC+, Shift+click to
mark it VRC-, right-click to clear your mark. Marked nuclei get a dot (orange VRC+, blue VRC-);
nuclei you did not mark keep recap's call from the ICP8 stain. **Undo** takes back a mark like
any edit; **Save corrected mask** saves the marks with the outlines.

**Done when:** the **Masks** tab says the mask has nuclei *marked VRC+/VRC- by hand* and its
VRC+ / VRC- counts include your marks; analyses (US-39) and training (US-18) use them too.

**Watch out for:** marks belong to a nucleus of that mask: deleting or splitting the nucleus
drops its mark. Corrected masks and their marks are shared by every counting method (US-47).

## US-12 One image's history

*As a lab member, I see one image's history: recap's counts, manual counts, masks.*

Select an image in the Images tab, **Summary**: file details, recap's result for every run, every manual count,
corrected masks, and plots (nucleus areas, VRC+ fractions, recap vs manual counts).

**Done when:** the summary matches what you did to that image.
