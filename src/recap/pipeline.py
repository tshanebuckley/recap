"""Processing one image (process_image) and a batch of images (run_batch), with output files."""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import tifffile
from skimage import filters, io, segmentation
from skimage.segmentation import expand_labels

from recap.config import FilterConfig, PipelineConfig
from recap.filters import EXCLUSION_REASONS, apply_filters
from recap.io import exclusion_mask, load_channels
from recap.levels import settings_hash
from recap.logs import span
from recap.measure import infected_label_image, measure_nuclei, object_features, pct
from recap.qc import batch_qc, image_qc
from recap.segment import (
    combine,
    finish_labels,
    make_mask,
    model_labels,
    watershed_split,
)

log = logging.getLogger(__name__)


def save_qc(path: Path, dapi_n, vrc_n, labels, df, excluded_labels=None) -> None:
    """White = kept VRC-, red = kept VRC+, blue = excluded by filters."""
    rgb = np.zeros(dapi_n.shape + (3,), np.float32)
    rgb[..., 2], rgb[..., 1] = dapi_n, vrc_n
    if excluded_labels is not None and excluded_labels.any():
        rgb[segmentation.find_boundaries(excluded_labels, mode="inner")] = [0.25, 0.55, 1.0]
    b = segmentation.find_boundaries(labels, mode="outer")
    inf = expand_labels(infected_label_image(labels, df), 1) > 0
    rgb[b] = [1, 1, 1]
    rgb[b & inf] = [1, 0.2, 0.2]
    io.imsave(path, (rgb * 255).astype(np.uint8), check_contrast=False)


@dataclass
class Result:
    labels: np.ndarray
    table: pd.DataFrame
    dapi_n: np.ndarray
    vrc_n: np.ndarray
    n_small_bodies: int = 0
    excluded_labels: np.ndarray | None = None
    excluded: pd.DataFrame | None = None
    n_excluded: dict[str, int] = field(default_factory=dict)
    merges: list = field(default_factory=list)  # keep last: Result is built positionally


# Settings that change the first (expensive) stage; tuning reruns it only when one of these changes.
MODEL_STAGE_SETTINGS = ("normalization",) + tuple(
    f"segmentation.{k}"
    for k in ("method", "diameter", "sigma", "threshold_method", "close_radius", "min_area", "h",
              "stardist_model", "stardist_scale", "prob_thresh", "nms_thresh", "cellpose_model")
)  # fmt: skip


@dataclass
class Stage1:
    """Output of the first stage: normalised channels, combined channel and the raw segmentation."""

    dapi_n: np.ndarray
    vrc_n: np.ndarray
    comb: np.ndarray
    smoothed: np.ndarray
    raw: np.ndarray


def segment_stage(cfg: PipelineConfig, dapi, vrc) -> Stage1:
    """Normalise, combine and segment (StarDist / Cellpose / classical): the slow part."""
    seg = cfg.segmentation.resolved()
    dapi_n, vrc_n, comb = combine(dapi, vrc, cfg.normalization)
    if seg.method == "classical":
        sm, mask = make_mask(comb, seg)
        raw = watershed_split(mask, seg)
    else:
        sm = filters.gaussian(comb, seg.sigma) if seg.sigma > 0 else comb
        raw = model_labels(comb, seg)
    return Stage1(dapi_n, vrc_n, comb, sm, raw)


def finish_stage(cfg: PipelineConfig, s1: Stage1, dapi, vrc, neuron=None) -> Result:
    """Fragment merging, measurement, filters and the VRC+ call on a first-stage result: the fast part."""
    seg = cfg.segmentation.resolved()
    labels, n_small, merges = finish_labels(
        s1.raw, s1.smoothed, seg, s1.vrc_n, cfg.fragments, cfg.measurement.vrc_threshold
    )
    res = measure_and_filter(cfg, labels, s1.comb, dapi, vrc, s1.dapi_n, s1.vrc_n, neuron, n_small)
    res.merges = merges
    return res


def process_image(cfg: PipelineConfig, dapi, vrc, neuron=None) -> Result:
    """Segment, measure and filter one image (2D channel arrays). Pure: writes nothing, prints nothing.

    The settings are used as given; call cfg.segmentation.resolved() first only if you need the
    derived values in your own code (process_image resolves them itself)."""
    return finish_stage(cfg, segment_stage(cfg, dapi, vrc), dapi, vrc, neuron)


def measure_and_filter(
    cfg: PipelineConfig,
    labels,
    comb,
    dapi,
    vrc,
    dapi_n,
    vrc_n,
    neuron=None,
    n_small: int = 0,
    filters_cfg: FilterConfig | None = None,
) -> Result:
    f = filters_cfg or cfg.filters
    table = measure_nuclei(labels, dapi, vrc, vrc_n, cfg.measurement, neuron)
    feats = object_features(labels, comb, exclusion_mask(labels.shape, cfg.input.exclude_regions), f.border_px)
    if not table.empty:
        table = table.merge(feats, on="label", how="left")
    kept_lab, kept, excl_lab, excl, counts = apply_filters(labels, table, f)
    return Result(kept_lab, kept, dapi_n, vrc_n, n_small, excl_lab, excl, counts)


ProgressFn = Callable[[int, int, Path, dict[str, Any]], None]

SUMMARY_COLUMNS = (
    (
        "image",
        "counting_method",
        "manual_counts",
        "n_nuclei",
        "n_infected",
        "n_uninfected",
        "pct_infected",
        "n_nuclei_low",
        "n_nuclei_high",
        "n_infected_low",
        "n_infected_high",
        "qc_flags",
        "n_small_bodies",
        "n_fragment_merges",
        "n_filtered",
    )
    + tuple(f"n_excluded_{k}" for k in EXCLUSION_REASONS)
    + ("saturated_dapi_fraction", "saturated_vrc_fraction", "vrc_background", "median_edge_sharpness")
    + ("settings", "overridden", "settings_reason")
)


def check_channels(cfg: PipelineConfig, n_channels: int, name: str = "This image") -> None:
    """A clear message when the settings name a channel the image does not have."""
    from recap.errors import ConfigError

    inp = cfg.input
    used = {"DAPI": inp.dapi_channel, "ICP8": inp.vrc_channel, "marker": inp.neuron_channel}
    bad = {k: c for k, c in used.items() if c is not None and c >= n_channels}
    if bad:
        raise ConfigError(
            f"{name} has {n_channels} channel(s) (0 to {n_channels - 1}), but its settings use "
            + ", ".join(f"channel {c} for {k}" for k, c in bad.items())
            + ". Set its channels: Images tab, right-click the image > Set channels..., or Settings tab, "
            "step 0 (terminal: recap settings set input.dapi_channel=N --image IMAGE)."
        )


def process_channels(cfg: PipelineConfig, img: np.ndarray) -> Result:
    """Process a loaded (channel, y, x) array using the channel indices from cfg.input."""
    check_channels(cfg, len(img))
    n_idx = cfg.input.neuron_channel
    return process_image(
        cfg, img[cfg.input.dapi_channel], img[cfg.input.vrc_channel], img[n_idx] if n_idx is not None else None
    )


def process_file(cfg: PipelineConfig, path: Path) -> Result:
    """Load one image file (with exclude_regions blanked) and count it (the workspace's pipeline)."""
    img = load_channels(path, cfg.input.exclude_regions)
    check_channels(cfg, len(img), Path(path).name)
    return count_image(cfg, img, Path(path).name)


# The pipeline module that counts images, when it is not recap's own (recap.modules): set by the
# runner for a workspace's run (use_pipeline), else None.
_PIPELINE: dict = {"fn": None, "fingerprint": "", "method": "hsv1-nuclei"}


@contextlib.contextmanager
def use_pipeline(fn, fingerprint: str, method: str | None = None):
    """Count with a module's method while inside: fn(cfg, channels, name) -> Result
    (modules.manager.ModuleCounter); fn None: recap's own pipeline."""
    before = dict(_PIPELINE)
    _PIPELINE.update(fn=fn, fingerprint=fingerprint, method=method or _PIPELINE["method"])
    try:
        yield
    finally:
        _PIPELINE.update(before)


def count_image(cfg: PipelineConfig, img: np.ndarray, name: str = "image") -> Result:
    """Count one loaded image: recap's own pipeline, or the workspace's pipeline module."""
    fn = _PIPELINE["fn"]
    if fn is None:
        return process_channels(cfg, img)
    return fn(cfg, img, name)


def _count_one(p: Path, cfg: PipelineConfig, fn, model_root: str | None = None):
    """Load and count one image: (Result, image shape, image QC). Also run in worker processes."""
    if model_root:
        from recap.modelpath import use_model_root

        use_model_root(Path(model_root))
    img = load_channels(p, cfg.input.exclude_regions)
    check_channels(cfg, len(img), Path(p).name)
    with use_pipeline(fn, _PIPELINE["fingerprint"]):
        res = count_image(cfg, img, Path(p).name)
    return res, list(img.shape), image_qc(cfg, res, img)


def _counted(paths, settings, cache, jobs, model_root, cancel):
    """(i, path, (Result, shape, qc) or the exception) for each image, in order; images counted in
    `jobs` worker processes when jobs > 1 (stops submitting new ones when cancel() is True)."""
    fn = _PIPELINE["fn"]
    if jobs <= 1 or len(paths) - len(cache) <= 1:
        for i, p in enumerate(paths, 1):
            if cancel is not None and cancel():
                yield i, p, None
                return
            cfg = settings(p)
            try:
                with span("image {name}", name=Path(p).name, method=cfg.segmentation.method):
                    if p in cache:  # (from the spot check)
                        img = load_channels(p, cfg.input.exclude_regions)
                        yield i, p, (cache[p], list(img.shape), image_qc(cfg, cache[p], img))
                        continue
                    out = _count_one(p, cfg, fn)
            except Exception as e:  # noqa: BLE001  (keep the batch going)
                log.exception("Failed on %s", p)
                out = e
            yield i, p, out
        return
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor
    from concurrent.futures.process import BrokenProcessPool

    broken = False

    log.info("Counting %d image(s) in %d worker processes", len(paths), jobs)
    with ProcessPoolExecutor(max_workers=jobs, mp_context=mp.get_context("spawn")) as ex:
        futures = {}
        for p in paths:
            if p not in cache:
                futures[p] = ex.submit(_count_one, p, settings(p), fn, model_root)
        for i, p in enumerate(paths, 1):
            if cancel is not None and cancel():
                for f in futures.values():
                    f.cancel()
                yield i, p, None
                return
            cfg = settings(p)
            try:
                if p in cache:
                    img = load_channels(p, cfg.input.exclude_regions)
                    out = (cache[p], list(img.shape), image_qc(cfg, cache[p], img))
                elif broken:
                    out = _count_one(p, cfg, fn)
                else:
                    try:
                        out = futures[p].result()
                    except BrokenProcessPool:  # (a worker died: out of memory, killed...): go on here
                        log.warning("The worker processes stopped; counting the remaining images one at a time")
                        broken = True
                        out = _count_one(p, cfg, fn)
            except Exception as e:  # noqa: BLE001
                log.error("Failed on %s: %r", p, e)
                out = e
            yield i, p, out


def run_batch(
    cfg: PipelineConfig,
    paths: list[Path],
    out_dir: Path,
    stamp: str,
    cache: dict[Path, Result] | None = None,
    progress: ProgressFn | None = None,
    cancel: Callable[[], bool] | None = None,
    settings_for: Callable[[Path], Any] | None = None,
    image_dir: Callable[[Path], Path] | None = None,
    jobs: int = 1,
    manual_counts: Callable[[Path], int] | None = None,
    model_root: Path | None = None,
) -> list[dict[str, Any]]:
    """Process every image and write the per-image and batch outputs into out_dir (per-image
    outputs into image_dir(path) instead, if given: a workspace's processed/.../<image>/).

    progress(i, n, path, info) is called after each image (info is that image's summary, or
    {"error": ...}); if cancel() returns True the batch stops before the next image and the
    outputs of the images already done are still written. settings_for(path) gives an image's
    own settings (a levels.Resolved: workspace / batch / image levels); None = cfg for all.
    jobs > 1: images are counted in that many worker processes at once (each loads its own copy
    of the model, so memory use grows with jobs); outputs are still written here, in order.
    manual_counts(path): how many manual counts the image has (the summary's manual_counts)."""
    cache = cache or {}
    base_cfg = cfg
    images_log, tables = [], []
    resolved_of: dict[Path, Any] = {}

    def settings(p: Path) -> PipelineConfig:
        if p not in resolved_of:
            resolved_of[p] = settings_for(p) if settings_for is not None else None
        return resolved_of[p].cfg if resolved_of[p] is not None else base_cfg

    for i, p, counted in _counted(paths, settings, cache, jobs, str(model_root) if model_root else None, cancel):
        if counted is None:
            log.warning("Batch cancelled after %d of %d image(s)", i - 1, len(paths))
            images_log.append({"cancelled": [str(q) for q in paths[i - 1 :]]})
            break
        resolved = resolved_of.get(p)
        cfg = settings(p)
        if isinstance(counted, Exception):
            images_log.append({"image": str(p), "error": repr(counted)})
            if progress:
                progress(i, len(paths), p, images_log[-1])
            continue
        res, shape, qc = counted
        outputs = {}
        folder = image_dir(p) if image_dir is not None else out_dir
        folder.mkdir(parents=True, exist_ok=True)
        stem = folder / p.stem
        table = res.table.copy()
        table.insert(0, "image", p.name)
        table.to_csv(f"{stem}_nuclei.csv", index=False)
        outputs["table"] = f"{stem}_nuclei.csv"
        if res.merges:
            pd.DataFrame(res.merges).assign(image=p.name).to_csv(f"{stem}_merges.csv", index=False)
            outputs["merges"] = f"{stem}_merges.csv"
        if res.excluded is not None and len(res.excluded):
            ex = res.excluded.copy()
            ex.insert(0, "image", p.name)
            ex.to_csv(f"{stem}_excluded.csv", index=False)
            outputs["excluded"] = f"{stem}_excluded.csv"
        if cfg.output.save_labels:
            tifffile.imwrite(f"{stem}_labels.tif", res.labels.astype(np.uint16))
            outputs["labels"] = f"{stem}_labels.tif"
            if res.excluded_labels is not None and res.excluded_labels.any():
                tifffile.imwrite(f"{stem}_excluded_labels.tif", res.excluded_labels.astype(np.uint16))
                outputs["excluded_labels"] = f"{stem}_excluded_labels.tif"
        if cfg.output.save_qc:
            save_qc(Path(f"{stem}_qc.png"), res.dapi_n, res.vrc_n, res.labels, res.table, res.excluded_labels)
            outputs["qc"] = f"{stem}_qc.png"
        n_inf = int(table.infected.sum()) if len(table) else 0
        n_uninf = len(table) - n_inf
        n_excl = len(res.excluded) if res.excluded is not None else 0
        log.info(
            "%s: %d nuclei, %d infected, %d uninfected; %d fragments merged; %d small bodies and "
            "%d filtered nuclei excluded %s",
            p.name,
            len(table),
            n_inf,
            n_uninf,
            len(res.merges),
            res.n_small_bodies,
            n_excl,
            {k: v for k, v in res.n_excluded.items() if v},
        )
        images_log.append(
            {
                "image": str(p),
                "counting_method": _PIPELINE["method"],
                "manual_counts": manual_counts(p) if manual_counts is not None else None,
                "shape": shape,
                "n_nuclei": len(table),
                "n_infected": n_inf,
                "n_uninfected": n_uninf,
                "pct_infected": pct(n_inf, len(table)),
                "n_small_bodies": res.n_small_bodies,
                "n_fragment_merges": len(res.merges),
                "n_filtered": n_excl,
                **{f"n_excluded_{k}": res.n_excluded.get(k, 0) for k in EXCLUSION_REASONS},
                **qc,
                "settings": resolved.label if resolved is not None else "settings file",
                "settings_hash": settings_hash(cfg, _PIPELINE["fingerprint"]),
                "overridden": resolved.overridden if resolved is not None else [],
                "settings_reason": resolved.reason if resolved is not None else None,
                "outputs": outputs,
            }
        )
        if resolved is not None and resolved.overridden:
            log.info("%s: own settings (%s): %s", p.name, resolved.label, ", ".join(resolved.overridden))
        if images_log[-1]["qc_flags"]:
            log.warning("%s: QC flags: %s", p.name, ", ".join(images_log[-1]["qc_flags"]))
        tables.append(table)
        if progress:
            progress(i, len(paths), p, images_log[-1])
    cfg = base_cfg
    batch_qc(images_log, cfg)
    for d in images_log:
        if "blurry_vs_batch" in d.get("qc_flags", []):
            log.warning(
                "%s: QC flag: blurry_vs_batch (sharpness %.4f)", Path(d["image"]).name, d["median_edge_sharpness"]
            )
    if tables:
        pd.concat(tables, ignore_index=True).to_csv(out_dir / f"all_nuclei_{stamp}.csv", index=False)
    ok = [d for d in images_log if "n_nuclei" in d]
    if ok:
        rows = [{k: (";".join(d[k]) if k in ("qc_flags", "overridden") else d[k]) for k in SUMMARY_COLUMNS} for d in ok]
        pd.DataFrame(rows, columns=list(SUMMARY_COLUMNS)).to_csv(out_dir / f"image_summary_{stamp}.csv", index=False)
    return images_log


process = process_image  # backwards-compatible name
