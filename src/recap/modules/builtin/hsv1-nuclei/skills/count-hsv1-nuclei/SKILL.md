---
name: count-hsv1-nuclei
description: "How recap counts HSV-1 infected nuclei (DAPI + ICP8) and which settings change what. Use when asked why a count is what it is, how to improve it, or what a setting does."
---

# Counting HSV-1 nuclei with recap (module hsv1-nuclei)

recap counts nuclei in images with a DAPI channel (all nuclei) and an ICP8 channel (viral
replication compartments, VRCs). Infected nuclei are often fragmented in DAPI, so recap first
**recovers** them: it scales both channels to 0-1 and takes `max(DAPI, weight x ICP8)` at each
pixel (`normalization.vrc_weight`, ICP8 scaled by `normalization.vrc_range`). Then:

1. **Segment** the recovered image: StarDist (default), Cellpose or the classical method
   (Otsu threshold + watershed). Settings: `segmentation.*` (diameter, thresholds).
2. **Merge fragments** of one nucleus (`segmentation.fragment_merge`).
3. **Filter** debris and unusable nuclei: `filters.min_focus`, `min_circularity`, `min_area`,
   `max_area`, clipped border nuclei (`border_max_missing`).
4. **Call infection**: a nucleus is VRC+ when at least `measurement.infected_fraction` of its
   area is above `measurement.vrc_threshold` in the scaled ICP8 channel.

Answering questions:
- Use the tools to get numbers (counts, settings, per-nucleus statistics, QC flags); do not guess.
- Too many nuclei: often debris or split nuclei (raise min area or min focus, check fragment
  merging). Too few: missed dim nuclei (lower thresholds) or merged neighbours.
- Wrong VRC+ share: ICP8 range or VRC+ pixel threshold; compare with a manual count.
- Settings live at three levels (workspace, batch, image); suggest the narrowest level that fits.
- Never change settings yourself without the person's approval (the settings tool asks).
- Analyses of this module: infection_summary, nucleus_sizes, vrc_fractions.
