"""Looking at an image's raw channels (no Qt): a merged channel, classical thresholding and watershed,
and the infection call for any mask. Used by the app's Raw image and Masks tabs and `recap threshold`.

The thresholding is recap's classical segmentation (segment.make_mask, segment.watershed_split) on
one channel, or on a merge of several: each channel stretched to 0-1 between its 1st and 99.8th
percentiles, one of them multiplied by a weight, and the brightest of them taken at every pixel.
With DAPI and ICP8, and the weight on ICP8, that is the pipeline's recovery step
(max(DAPI, weight x ICP8), segment.combine), except that the pipeline stretches ICP8 by
normalization.vrc_range when it is set.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from recap.config import PipelineConfig, SegmentationConfig
from recap.errors import ConfigError
from recap.segment import make_mask, normalize, watershed_split

PERCENTILES = (1.0, 99.8)


def stretch(ch: np.ndarray, percentiles: tuple[float, float] = PERCENTILES) -> np.ndarray:
    """A channel scaled to 0-1 between two percentiles of its pixels."""
    return normalize(np.asarray(ch, np.float32), tuple(float(v) for v in np.percentile(ch, percentiles)))


def merge(img: np.ndarray, channels: Sequence[int], weighted: int | None = None, weight: float = 1.0) -> np.ndarray:
    """The brightest of the stretched channels at each pixel, `weighted` multiplied by `weight` first."""
    channels = list(dict.fromkeys(channels))
    if not channels:
        raise ConfigError("Choose at least one channel to merge.")
    if bad := [c for c in channels + ([weighted] if weighted is not None else []) if not 0 <= c < len(img)]:
        raise ConfigError(f"The image has {len(img)} channel(s) (0-{len(img) - 1}); no channel {bad[0]}.")
    if weighted is not None and weighted not in channels:
        raise ConfigError(f"The weighted channel ({weighted}) must be one of the merged channels.")
    if weight <= 0:
        raise ConfigError("The weight must be above 0.")
    out = np.zeros(img.shape[1:], np.float32)
    for c in channels:
        out = np.maximum(out, stretch(img[c]) * (weight if c == weighted else 1.0))
    return out


@dataclass
class Objects:
    labels: np.ndarray  # one number per object (0 = background)
    threshold: float  # on the smoothed, stretched channel (0-1)
    n: int
    seg: SegmentationConfig  # the numbers used (derived defaults filled in)


def threshold(
    a: np.ndarray, seg: SegmentationConfig | None = None, split: bool = True, stretched: bool = False
) -> Objects:
    """Threshold a channel (stretched to 0-1 first, unless `stretched`: a merge from merge()) by
    seg.threshold_method (otsu by default) after smoothing by seg.sigma; close, fill holes, drop
    objects under seg.min_area; then, if split, separate touching objects by watershed (seeds:
    h-maxima of the distance to the background, height seg.h)."""
    from skimage import measure

    from recap.segment import _THRESHOLDS

    seg = (seg or SegmentationConfig()).resolved()
    sm, mask = make_mask(a if stretched else stretch(a), seg)
    t = float(_THRESHOLDS[seg.threshold_method](sm))
    labels = watershed_split(mask, seg) if split else measure.label(mask)
    labels = labels.astype(np.int32)
    return Objects(labels, t, int(len(np.unique(labels[labels > 0]))), seg)


def classify(labels: np.ndarray, img: np.ndarray, cfg: PipelineConfig) -> tuple[np.ndarray, np.ndarray]:
    """(VRC+ nuclei, VRC- nuclei) of a mask, with the image's settings (the pipeline's infection call)."""
    from recap.measure import measure_nuclei
    from recap.pipeline import check_channels
    from recap.segment import combine

    check_channels(cfg, len(img))
    dapi, vrc = img[cfg.input.dapi_channel], img[cfg.input.vrc_channel]
    _, vrc_n, _ = combine(dapi, vrc, cfg.normalization)
    df = measure_nuclei(labels, dapi, vrc, vrc_n, cfg.measurement)
    pos_ids = df.loc[df.infected, "label"].to_numpy() if len(df) else np.array([], int)
    pos = np.isin(labels, pos_ids)
    return np.where(pos, labels, 0), np.where((labels > 0) & ~pos, labels, 0)
