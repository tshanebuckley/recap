"""Helpers for module tests (tests/test_*.py in a module): images with a known answer.

    from recap.modules.testing import load_module_under_test, synthetic_context

    def test_counts():
        module = load_module_under_test()          # the module these tests belong to
        ctx = synthetic_context()                  # 4 nuclei, 1 of them VRC+ (DAPI channel 0, ICP8 1)
        assert module.analyses["my_analysis"].run(ctx)["n"] == 4

recap runs a module's tests (pytest, in a separate process) before it can be enabled, released
or used by the assistant, with RECAP_MODULE_UNDER_TEST set to the module's folder.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from recap.modules.api import ImageContext, Module


def synthetic_image(seed: int = 0) -> np.ndarray:
    """(2, 200, 300) float32: DAPI (channel 0) with 4 nuclei (3 round, 1 fragmented ring), ICP8
    (channel 1) bright inside the ring: 4 nuclei, 1 VRC+. The same image recap's own tests use."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[:200, :300]
    dapi, vrc = np.zeros((200, 300)), np.zeros((200, 300))

    def disk(cy, cx, r):
        return (yy - cy) ** 2 + (xx - cx) ** 2 < r**2

    for cy, cx in ((50, 50), (150, 60), (150, 102)):
        dapi[disk(cy, cx, 20)] = 1000
    ang, rr = np.arctan2(yy - 100, xx - 200), np.hypot(yy - 100, xx - 200)
    ring = (rr > 17) & (rr < 24)
    for a0 in (-3.0, -0.9, 1.2):
        dapi[ring & (np.abs(np.angle(np.exp(1j * (ang - a0)))) < 0.8)] = 1200
    vrc[rr < 17] = 2500
    dapi += rng.normal(100, 20, (200, 300))
    vrc += rng.normal(150, 20, (200, 300))
    return np.stack([dapi, vrc]).astype(np.float32)


def synthetic_context(seed: int = 0, with_results: bool = True) -> ImageContext:
    """The synthetic image as a module sees it, with recap's settings (channels 0 and 1, the
    classical method) and, if with_results, recap's mask and table for it."""
    from recap.config import PipelineConfig

    cfg = PipelineConfig.model_validate(
        {
            "input": {"images": [], "dapi_channel": 0, "vrc_channel": 1},
            "segmentation": {"method": "classical", "diameter": 40},
            "normalization": {"vrc_range": [150, 3000]},
        }
    )
    img = synthetic_image(seed)
    ctx = ImageContext(name=f"synthetic_{seed}.tif", channels=img, cfg=cfg)
    if with_results:
        from recap.pipeline import process_channels

        res = process_channels(cfg, img)
        ctx.labels, ctx.table = res.labels, res.table
    return ctx


def load_module_under_test(folder: str | Path | None = None) -> Module:
    """The Module of the module whose tests are running (or of folder)."""
    from recap.modules.loader import load
    from recap.modules.store import tree_hash

    folder = Path(folder or os.environ.get("RECAP_MODULE_UNDER_TEST") or Path.cwd())
    return load(folder, tree_hash(folder)).module
