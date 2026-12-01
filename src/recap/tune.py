"""Tuning: try settings for the unsupervised steps, score each against the manual counts, keep the best.

Tuning adjusts the settings that turn an image into recap's first masks without training: the
recovery weight, the segmentation's thresholds (StarDist's or the classical method's), fragment
merging, the filters and the infection call. It needs only manual counts (in Fiji, in the app or
imported), not corrected masks. Training (train.py) is the later step: once enough images have
corrected masks, it teaches the model itself.

The score compares recap's counts with the manual ones, image by image:
    count_error   mean of |recap's nuclei - manual nuclei| / manual nuclei
    vrc_error     mean of |recap's % VRC+ - manual % VRC+| in percentage points, over the counts
                  that recorded VRC+ (absent if none did)
    error         count_error + vrc_error / 100: lower is better; this is what is minimised
An image counted by several people is compared with their average (the latest count of each).

Tuning searches the shared settings (recap.yaml) as a workspace-wide starting point; each image's
batch and image settings are applied on top. Random search; the slow segmentation step is rerun
only when a setting it depends on changes (pipeline.MODEL_STAGE_SETTINGS), so the other trials
take a fraction of a second. Every trial is stored in the workspace; the best settings are
written as a complete settings file to start from.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import random
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from recap.config import PipelineConfig
from recap.errors import Cancelled, RecapError
from recap.logs import span
from recap.modelpath import use_model_root
from recap.pipeline import (
    _PIPELINE,
    MODEL_STAGE_SETTINGS,
    Stage1,
    check_channels,
    count_image,
    finish_stage,
    segment_stage,
)
from recap.workspace import Workspace

log = logging.getLogger(__name__)

# Settings searched, with the values tried, for every method; then per segmentation method.
COMMON_SPACE: dict[str, list[Any]] = {
    "normalization.vrc_weight": [0.5, 0.75, 1.0, 1.25, 1.5],
    "segmentation.fragment_merge": ["off", "shape", "shape_vrc"],
    "filters.min_focus": [None, 0.5, 0.6, 0.65, 0.7],
    "filters.min_circularity": [None, 0.55, 0.6, 0.65, 0.7],
    "filters.border_max_missing": [None, 0.1, 0.15, 0.25],
}
INFECTION_SPACE: dict[str, list[Any]] = {  # only when some manual counts recorded VRC+
    "measurement.vrc_threshold": [0.2, 0.25, 0.3, 0.35, 0.4],
    "measurement.infected_fraction": [0.02, 0.05, 0.1, 0.15],
}
METHOD_SPACE: dict[str, dict[str, list[Any]]] = {
    "stardist": {"segmentation.prob_thresh": [None, 0.4, 0.5, 0.6], "segmentation.nms_thresh": [None, 0.2, 0.3, 0.4]},
    "classical": {
        "segmentation.sigma": [1.0, 1.5, 2.0, 3.0],
        "segmentation.threshold_method": ["otsu", "li", "triangle"],
        "segmentation.h": [None, 2.0, 4.0, 6.0],
    },
    "cellpose": {},
}
SCORES = ("error", "count_error", "vrc_error", "count_bias", "n_images")


def default_space(method: str, with_infection: bool = True) -> dict[str, list[Any]]:
    return {**COMMON_SPACE, **METHOD_SPACE.get(method, {}), **(INFECTION_SPACE if with_infection else {})}


@dataclass
class CountReference:
    """One image with its manual counts (the average of each counter's latest)."""

    path: Path
    sha256: str
    nuclei: float
    pct_vrc_pos: float | None  # None: no count recorded VRC+
    n_counts: int


@dataclass
class TuneResult:
    session: str
    trials: pd.DataFrame  # one row per trial: the settings tried and their scores, best first
    baseline: dict[str, float]  # scores of the settings as given
    best_params: dict[str, Any]
    best_scores: dict[str, float]
    best_config: Path  # complete settings file with the best values
    references: list[CountReference]


def set_path(d: dict, dotted: str, value: Any) -> None:
    from recap import levels

    levels.set_path(d, dotted, value)  # (modules.<module>.<option> too)


def get_path(d: dict, dotted: str) -> Any:
    from recap import levels

    return levels.get_path(d, dotted)


def references(ws: Workspace) -> list[CountReference]:
    """The workspace's images (not ignored) that have a manual count."""
    refs = []
    for r in ws.status():
        if r["state"] == "ignored" or not r["manual_counts"]:
            continue
        latest = {}
        for c in ws.counts(r["sha256"]):  # oldest first: each counter's latest wins
            latest[c.counted_by or ""] = c
        counts = [c for c in latest.values() if c.nuclei > 0]
        if not counts:
            continue
        pcts = [100 * c.infected / c.nuclei for c in counts if c.infected is not None]
        refs.append(CountReference(ws.abs(r["path"]), r["sha256"], sum(c.nuclei for c in counts) / len(counts),
                                   sum(pcts) / len(pcts) if pcts else None, len(counts)))  # fmt: skip
    if not refs:
        raise RecapError(
            "No image in this workspace has a manual count yet. Count a few images by hand first (Count tab, "
            "Count in Fiji, or Import counts); tuning compares recap's counts with yours. Corrected masks are "
            "for training."
        )
    return refs


def score_counts(cfg: PipelineConfig, refs: list[CountReference], ws: Workspace | None = None,
                 cache: dict | None = None, stage_key: str = "") -> dict[str, float]:  # fmt: skip
    """Run the pipeline with these settings (each image's batch and own settings on top) and compare
    its counts with the manual ones. With a cache, the slow first stage is reused for identical
    model-stage settings (stage_key)."""
    from recap.io import load_channels

    count_err, bias, vrc_err = [], [], []
    for ref in refs:
        c = ws.resolve(ref.sha256, cfg).cfg if ws is not None else cfg
        img = load_channels(ref.path, c.input.exclude_regions)
        check_channels(c, len(img), ref.path.name)
        if _PIPELINE["fn"] is not None:  # a module's method: its pipeline as it is
            res = count_image(c, img, ref.path.name)
        else:
            dapi, vrc = img[c.input.dapi_channel], img[c.input.vrc_channel]
            neuron = img[c.input.neuron_channel] if c.input.neuron_channel is not None else None
            key = (ref.sha256, stage_key)
            s1: Stage1 | None = cache.get(key) if cache is not None else None
            if s1 is None:
                s1 = segment_stage(c, dapi, vrc)
                if cache is not None:
                    cache[key] = s1
            res = finish_stage(c, s1, dapi, vrc, neuron)
        n = len(res.table)
        n_inf = int(res.table.infected.sum()) if n else 0
        count_err.append(abs(n - ref.nuclei) / ref.nuclei)
        bias.append((n - ref.nuclei) / ref.nuclei)
        if ref.pct_vrc_pos is not None:
            vrc_err.append(abs((100 * n_inf / n if n else 0.0) - ref.pct_vrc_pos))
    out = {
        "count_error": sum(count_err) / len(count_err),
        "count_bias": sum(bias) / len(bias),
        "vrc_error": sum(vrc_err) / len(vrc_err) if vrc_err else None,
        "n_images": len(refs),
    }
    out["error"] = out["count_error"] + (out["vrc_error"] or 0.0) / 100
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in out.items()}


def tune(
    ws: Workspace,
    trials: int = 30,
    seed: int | None = None,
    space: dict[str, list[Any]] | None = None,
    progress: Callable[[int, int, dict], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    method: str | None = None,
) -> TuneResult:
    """Try settings and keep those whose counts come closest to the manual counts. method: the
    counting method to tune (default: the active one). recap's own (hsv1-nuclei) tries its
    recovery, segmentation, fragment, filter and infection settings; a module's method tries the
    option values the module lists (Module(tuning=...))."""
    from recap.config import load_config
    from recap.modules.manager import ModuleManager
    from recap.pipeline import use_pipeline

    use_model_root(ws.root)  # (its recap-data/models/..., whatever else is open)
    config_path = ws.settings_path
    raw, cfg, _ = load_config(config_path)
    mm = ModuleManager(ws.root)
    m = mm.method(method)
    refs = references(ws)
    with_infection = any(r.pct_vrc_pos is not None for r in refs)
    base = cfg.model_dump(mode="json")
    if m.builtin:
        space = space or default_space(cfg.segmentation.method, with_infection)
    else:
        if not m.can_tune:
            raise RecapError(f"the method {m.id} offers no tuning (its module lists no options to try)")
        mod = m.module.name
        space = space or {f"modules.{mod}.{k}": list(v) for k, v in m.module.module.tuning.items()}
        defaults = m.module.module.options({}).model_dump(mode="json")
        for k in space:  # (trial 0: the module's settings as they are, its defaults where unset)
            if get_path(base, k) is None and k.split(".", 2)[2] in defaults:
                set_path(base, k, defaults[k.split(".", 2)[2]])
    with use_pipeline(m.counter(ws.root), mm.fingerprint(m.id), m.id):
        return _tune(ws, trials, seed, space, progress, cancel, raw, cfg, config_path, refs, base, m.id)


def _tune(ws, trials, seed, space, progress, cancel, raw, cfg, config_path, refs, base, method) -> TuneResult:
    rng = random.Random(seed)
    combos = [{k: get_path(base, k) for k in space}]  # trial 0 = the settings as given
    seen = {json.dumps(combos[0], sort_keys=True)}
    for _ in range(trials * 20):
        if len(combos) >= trials:
            break
        c = {k: rng.choice(v) for k, v in space.items()}
        if json.dumps(c, sort_keys=True) not in seen:
            seen.add(json.dumps(c, sort_keys=True))
            combos.append(c)

    def stage_key(params: dict[str, Any]) -> str:
        return json.dumps({k: v for k, v in params.items() if k.startswith(MODEL_STAGE_SETTINGS)}, sort_keys=True)

    combos = combos[:1] + sorted(combos[1:], key=stage_key)  # baseline first; then trials sharing a segmentation
    session = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    log.info("Tuning %s on %d counted image(s), %d trial(s): %s", ws.root.name, len(refs), len(combos),
             ", ".join(space))  # fmt: skip
    cache: dict = {}
    rows = []
    for i, params in enumerate(combos):
        if cancel and cancel():
            raise Cancelled("tuning cancelled")
        d = json.loads(json.dumps(base))
        for k, v in params.items():
            set_path(d, k, v)
        try:
            trial_cfg = PipelineConfig.model_validate(d)
        except ValueError as e:
            log.info("trial %d skipped (invalid combination): %s", i, e)
            continue
        key = stage_key(params)
        if not any(k[1] == key for k in cache):
            cache.clear()  # one segmentation setting at a time in memory
        with span("tuning trial {i}", i=i, session=session):
            scores = score_counts(trial_cfg, refs, ws, cache, key)
        ws.add_tuning(session, config_path.resolve(), params, {**scores, "method": method})
        rows.append({**params, **scores, "trial": i})
        if progress:
            progress(i + 1, len(combos), {**params, **scores})
        log.info("trial %d/%d: error %.3f (count %.1f%%, VRC+ %s) %s", i + 1, len(combos), scores["error"],
                 100 * scores["count_error"], _pp(scores["vrc_error"]), params)  # fmt: skip
    df = pd.DataFrame(rows).sort_values(["error", "count_error"]).reset_index(drop=True)
    best = df.iloc[0]
    best_params = {k: _plain(best[k]) for k in space}
    best_scores = {k: _plain(best[k]) for k in SCORES}
    baseline = df[df.trial == 0].iloc[0]
    out = ws.folder(f"tuning/{session}")
    df.to_csv(out / "trials.csv", index=False)
    tuned = json.loads(json.dumps(raw))
    tuned.pop("interactive", None)
    for k, v in best_params.items():
        tuned.setdefault(k.split(".", 1)[0], {})
        set_path(tuned, k, v)
    if "output" in tuned and not Path(str(tuned["output"].get("directory", "results"))).is_absolute():
        tuned["output"]["directory"] = str((config_path.parent / tuned["output"]["directory"]).resolve())
    best_config = out / "best_config.yaml"
    best_config.write_text(
        f"# Tuned by recap on {len(refs)} image(s) with manual counts; session {session}\n"
        f"# error {best_scores['error']} (settings as given: {_plain(baseline['error'])})\n"
        + yaml.safe_dump(tuned, sort_keys=False),
        encoding="utf-8",
    )
    return TuneResult(session, df, {k: _plain(baseline[k]) for k in SCORES}, best_params, best_scores, best_config,
                      refs)  # fmt: skip


def apply_tuned(ws: Workspace, params: dict[str, Any], level: str = "workspace", batch: str | None = None) -> dict:
    """Use tuned values: write them into recap.yaml (workspace) or a batch's settings. Only values
    that differ from recap.yaml are stored for a batch. Returns what was stored."""
    base = ws.settings().model_dump(mode="json")
    changed = {k: v for k, v in params.items() if get_path(base, k) != v}
    if level == "workspace":
        return ws.update_level("workspace", "", changed)
    if level == "batch" and batch:
        same = [k for k in params if k not in changed]
        return ws.update_level("batch", batch, changed, remove=same)
    raise ValueError("level must be 'workspace' or 'batch' (with a batch name)")


def describe(scores: dict[str, Any]) -> str:
    """One line for people: 'nuclei off by 4.2% (recap counts 3.1% more), % VRC+ off by 2.5 points'."""
    bias = scores.get("count_bias") or 0.0
    s = f"nuclei off by {100 * scores['count_error']:.1f}% (recap counts {abs(100 * bias):.1f}% "
    s += ("more" if bias > 0 else "fewer") + " on average)"
    if scores.get("vrc_error") is not None:
        s += f", % VRC+ off by {scores['vrc_error']:.1f} points"
    return s


def _pp(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.1f} pts"


def _plain(v: Any) -> Any:
    """numpy / pandas scalars (and NaN for None) to plain Python for YAML and JSON."""
    if v is None or (isinstance(v, float) and v != v):
        return None
    return v.item() if hasattr(v, "item") else v
