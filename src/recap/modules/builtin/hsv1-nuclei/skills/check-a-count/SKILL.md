---
name: check-a-count
description: "Check whether recap's count of an image is trustworthy: compare with manual counts, look at QC flags and nucleus statistics, and suggest what to look at. Use when someone doubts a count or before relying on results."
---

# Checking a count

1. Get the image's summary: recap's count, VRC+, QC flags, manual counts (who, when).
2. If there are manual counts: the difference in nuclei (%) and in % VRC+ (points). Within
   about 5% and 3 points is usually as good as two people counting.
3. QC flags name the usual problems: out of focus, high ICP8 background, many excluded nuclei.
4. Run `nucleus_sizes`: a long tail of small objects suggests debris; very large ones merged
   nuclei.
5. Say what to look at in the app (Masks tab: VRC+ and VRC- outlines; Fix outlines to correct)
   and which setting would change it, with the level (image, batch, workspace).
Report numbers you got from the tools, and say plainly when there is not enough to judge.
