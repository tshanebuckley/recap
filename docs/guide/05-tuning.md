# 5. Tuning

[← 4. Guided settings](04-guided-settings.md) · [Guide](README.md) · Next: [6. Train and run all →](06-train-and-run-all.md)

## US-17 Let recap find better settings

*As a lab member, after counting a few images by hand, I let recap find settings whose counts come
closest to mine, and use them.*

Tuning adjusts the steps that make recap's first masks without any training: the recovery
(ICP8 weight), the segmentation's thresholds (StarDist's, or the classical method's smoothing,
threshold and watershed), fragment merging, the focus / roundness / border filters and, when
your counts recorded VRC+, the infection call (VRC+ pixel threshold and area fraction). Each
combination is scored by how far recap's counts are from your **manual counts**:

- **nuclei off by**: the difference in the number of nuclei, as a % of your count, averaged over
  the images;
- **% VRC+ off by**: the difference in % VRC+, in percentage points (only for counts that
  recorded VRC+).

The two are added (the nuclei % plus the VRC+ points / 100) and the lowest wins. An image counted
by several people is compared with their average. Corrected masks are not needed for tuning:
they are for training (stage 6), the later step that teaches the model itself.

| In the app | In a terminal |
|---|---|
| Count at least 3 images by hand, from different batches (US-09, US-10 or US-21) | |
| **Tuning and training** > **Tuning**: **Trials** 30, **Run tuning** | `recap tune --trials 30` |
| *Use the best settings for:* the workspace or a batch, **Apply** | `recap tune --apply-to workspace` (or `batch:NAME`) |
| **Run out-of-date** in the Images tab | `recap run --out-of-date` |

![The Tuning tab of the Tuning and training window](../images/tuning_window.png)

1. **Tuning** and **Training**: the two tabs of the window. The grey line says how many images
   are counted by hand.
2. **Trials**: how many combinations to try.
3. **Run tuning**: the progress, then how far your current settings and the best ones are from
   your counts, and the trials (the best 15, best first: nuclei off by, whether recap counts
   more or fewer, % VRC+ off by, the settings tried) in the table.
4. **Use the best settings for:** the workspace or a batch; **Apply** writes them into recap.yaml.

The first trial is always your current settings, so "best" is never worse than what you have.
Every trial is kept (`recap-data/tuning/<date>/trials.csv`); `--seed` makes a search repeatable.

**Done when:** the best is at least as close as your current settings, and after Apply and the
run, recap's counts are closer to the manual counts (check with the report, US-20).

**Watch out for:**
- Tuning is only as good as the counts: count whole images the way the protocol says, from
  different batches. Counts without VRC+ (for example `--no-infection` totals) tune the nuclei
  count only, and the infection call is left alone.
- Matching totals is not matching nuclei: settings can reach the right number with some nuclei
  split and others missed. Look at a few images in the Masks tab (US-36) after applying; a
  model trained on corrected masks (stage 6) fixes outlines, not just numbers.
- Each image's batch and image settings are applied on top of the values being tried, so tuning
  respects the per-batch choices you made in the Settings tab.
- Applying to a batch stores only values that differ from recap.yaml.
