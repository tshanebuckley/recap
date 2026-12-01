"""Corrected masks and their VRC+ / VRC- marks (no Qt).

A corrected mask is a person's outlines of an image's nuclei (Fix outlines tab). It belongs to
the image, whichever counting method drew the outlines that were corrected. Each nucleus is VRC+
or VRC-: by recap's call from ICP8 (measure.measure_nuclei with the image's settings), unless a
person marked it, and the mark wins. Marks are saved with the mask (masks.vrc in recap.db,
{label: true for VRC+, false for VRC-}).

measure_mask() gives the table that belongs to a corrected mask, so a mask and its table always
match: one row per nucleus of that mask, with recap's measurements and the VRC call it uses.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from recap.config import PipelineConfig


def clean_marks(marks: dict | None, labels: np.ndarray | None = None) -> dict[int, bool]:
    """Marks as {label: bool}, without labels that are no longer in the mask."""
    out = {int(k): bool(v) for k, v in (marks or {}).items() if v is not None}
    if labels is not None and out:
        present = set(np.unique(labels).tolist())
        out = {k: v for k, v in out.items() if k in present}
    return out


def measure_mask(labels: np.ndarray, img: np.ndarray, cfg: PipelineConfig, marks: dict | None = None) -> pd.DataFrame:
    """The table of a corrected mask: recap's measurements of each nucleus (measure_nuclei, with the
    image's settings), `vrc_call` (recap's call), `vrc_marked` (a person's mark, or empty) and
    `infected`: the mark where there is one, else recap's call."""
    from recap.measure import measure_nuclei
    from recap.pipeline import check_channels
    from recap.segment import combine

    check_channels(cfg, len(img))
    dapi, vrc = img[cfg.input.dapi_channel], img[cfg.input.vrc_channel]
    neuron = img[cfg.input.neuron_channel] if cfg.input.neuron_channel is not None else None
    _, vrc_n, _ = combine(dapi, vrc, cfg.normalization)
    df = measure_nuclei(np.asarray(labels).astype(np.int32), dapi, vrc, vrc_n, cfg.measurement, neuron)
    marks = clean_marks(marks)
    if not len(df):
        return df.assign(vrc_call=pd.Series(dtype=bool), vrc_marked=pd.Series(dtype=object))
    df["vrc_call"] = df["infected"].astype(bool)
    df["vrc_marked"] = [marks.get(int(lab)) for lab in df["label"]]
    df["infected"] = [m if m is not None else c for m, c in zip(df["vrc_marked"], df["vrc_call"], strict=True)]
    return df


def classes(labels: np.ndarray, table: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """(VRC+ nuclei, VRC- nuclei) as label images, from a table's `infected` column."""
    pos_ids = table.loc[table["infected"].astype(bool), "label"].to_numpy() if len(table) else np.array([], int)
    pos = np.isin(labels, pos_ids)
    return np.where(pos, labels, 0), np.where((labels > 0) & ~pos, labels, 0)


def counts(table: pd.DataFrame) -> dict[str, Any]:
    n = len(table)
    pos = int(table["infected"].astype(bool).sum()) if n else 0
    marked = int(table["vrc_marked"].notna().sum()) if n and "vrc_marked" in table else 0
    return {"nuclei": n, "vrc_pos": pos, "vrc_neg": n - pos, "marked": marked}


MaskAndTable = tuple[np.ndarray | None, pd.DataFrame | None, str, dict[int, bool]]


def mask_and_table(
    ws, sha: str, channels: np.ndarray, cfg: PipelineConfig | None, method: str | None = None, source: str = "auto"
) -> MaskAndTable:
    """An image's mask with the table that belongs to it: (labels, table, where from, VRC marks).

    source "auto": its corrected mask if it has one (the table measured here, VRC: the person's
    marks, else recap's call), else the latest run of the counting method (default: the active
    one), whose mask and table were made together; "corrected" or "run" to choose. (None, None,
    "", {}) when there is neither. The Masks tab, analyses and training all use this."""
    from pathlib import Path

    import tifffile

    from recap.errors import RecapError

    if source not in ("auto", "corrected", "run"):
        raise RecapError(f"source must be auto, corrected or run, not {source!r}")
    corrected = ws.corrected_mask(sha) if source in ("auto", "corrected") else None
    if corrected is not None and Path(corrected["path"]).is_file():
        labels = tifffile.imread(corrected["path"])
        table = measure_mask(labels, channels, cfg, corrected["vrc"]) if cfg is not None else None
        return (
            labels,
            table,
            f"corrected mask {corrected['number']} ({corrected.get('edited_by') or '?'})",
            corrected["vrc"],
        )
    if source == "corrected":
        raise RecapError(f"{ws.image_path(sha).name} has no corrected mask")
    method = method or ws.active_method()
    runs = [r for r in ws.image(sha)["results"] if r.get("counting_method") == method]
    if runs:
        r = runs[-1]
        lp, tp = ws.abs(r.get("labels_path")), ws.abs(r.get("table_path"))
        if lp is not None and tp is not None and Path(lp).is_file() and Path(tp).is_file():
            return tifffile.imread(lp), pd.read_csv(tp), f"{method} run {r.get('stamp')}", {}
    return None, None, "", {}
