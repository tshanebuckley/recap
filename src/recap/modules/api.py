"""What a recap module is made of, for module authors (people or the assistant).

A module is a folder:

    recap-module.yaml      name, version, the module API it is written for, what it needs (spec.py)
    module.py              defines MODULE = Module(...) with its pipelines and/or analyses
    skills/<skill>/SKILL.md   instructions for the assistant (optional)
    tests/test_*.py        tests, run before the module can be enabled (pytest; recap.modules.testing)
    other files            helpers (`from . import helpers` works in module.py), references, ...

What a module can offer:

    pipeline   a counting METHOD: turns an image into nuclei, a label image and a table with one
               row per nucleus (columns label, area, infected; anything else is kept). Every
               pipeline of every module in the workspace is a method; an image can be counted by
               several, each keeping its own results. The app shows one method at a time (the
               workspace's active method, `pipeline:` in recap-modules.yaml). A method is named
               after its module, or module:pipeline when a module has several pipelines.
    options    Module(options=SomeModel): the method's settings (a pydantic model with defaults),
               set in recap.yaml for the workspace, a batch or an image like recap's own
               (`modules: {<module>: {...}}`), edited in the app's Settings tab, given to the
               pipeline as ctx.options.
    preview    @MODULE.preview: a fast version of the pipeline for the Settings tab's live preview
               (default: the pipeline itself).
    tuning     Module(tuning={"option": [values, ...]}): the options recap may try when tuning
               against the manual counts.
    training   @MODULE.train: learns a model from the workspace's corrected masks (and their
               VRC marks); versions are kept and compared like recap's own; the pipeline finds
               the version in use at ctx.model_path.
    analysis   computes something from an image and a mask with its table (the image's
               corrected mask if it has one, else the active method's latest results): numbers
               (a dict) and/or a table (a DataFrame). Run from the Modules window, `recap modules
               run`, or by the assistant; saved in the image's folder under
               modules/<module>/<corrected or method>/<analysis>.json (and .csv).

Module API versions: API_VERSION below is the module API this recap offers, that is, what
recap.modules.api and recap.modules.testing provide and what it means. A module says which one it
was written for (`api:` in recap-module.yaml); recap runs modules written for OLDEST_API to
API_VERSION and refuses others with a message saying what to update.

Example module.py:

    from recap.modules.api import ImageContext, Module

    MODULE = Module()

    @MODULE.analysis(description="Mean nucleus area, in pixels")
    def mean_area(ctx: ImageContext) -> dict:
        table = ctx.require_table()
        return {"mean_area_px": float(table.area.mean()), "n": len(table)}
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel

from recap.errors import RecapError

API_VERSION = 1
# Raised (2, 3, ...) only by a change that could break a module written for the one before: a
# name in this module or recap.modules.testing removed or renamed, an argument or field removed,
# or what one means changed. Adding something does not raise it. tests/test_modules.py lists
# what API 1 offers and fails if any of it disappears while API_VERSION is still 1.
OLDEST_API = 1
# The oldest module API this recap still runs. Raise it only when the code that keeps older
# modules working is removed (say so in the CHANGELOG: those modules need updating).

ROLES = ("dapi", "icp8", "marker")


@dataclass
class ImageContext:
    """One image, as a module sees it."""

    name: str
    channels: np.ndarray  # (channel, y, x), as read from the file
    cfg: Any = None  # recap.config.PipelineConfig: the image's settings (batch and image levels applied)
    labels: np.ndarray | None = None  # the image's mask (corrected if any, else the method's latest run), 0 = none
    table: pd.DataFrame | None = None  # the per-nucleus table that belongs to labels (same source)
    path: Path | None = None
    sha256: str | None = None
    params: BaseModel | None = None  # the analysis's parameters (validated), if it declares a model
    options: BaseModel | None = None  # the module's own settings for this image (Module(options=...))
    model_path: Path | None = None  # the trained model version in use (modules with @MODULE.train), if any
    source: str = ""  # where labels and table come from, for people: "corrected mask 2 (ana)", "run ..."
    vrc_marks: dict[int, bool] = field(default_factory=dict)  # a person's VRC marks on a corrected mask

    def channel(self, role: str) -> np.ndarray:
        """A stain by role: "dapi", "icp8" or "marker" (from the image's channel settings), or a number."""
        if isinstance(role, int) or str(role).isdigit():
            return self.channels[int(role)]
        if self.cfg is None:
            raise RecapError(f"{self.name}: no settings, so no channel is known as {role}; use a channel number.")
        idx = {
            "dapi": self.cfg.input.dapi_channel,
            "icp8": self.cfg.input.vrc_channel,
            "vrc": self.cfg.input.vrc_channel,
            "marker": self.cfg.input.neuron_channel,
        }.get(role)
        if idx is None:
            raise RecapError(f"{self.name}: no {role} channel in its settings.")
        return self.channels[idx]

    def require_labels(self) -> np.ndarray:
        if self.labels is None:
            raise RecapError(f"{self.name} has no mask yet: run it first.")
        return self.labels

    def require_table(self) -> pd.DataFrame:
        if self.table is None:
            raise RecapError(f"{self.name} has no results yet: run it first.")
        return self.table


@dataclass
class Function:
    """A pipeline or an analysis that a module offers."""

    name: str
    kind: str  # "pipeline" or "analysis"
    fn: Callable
    description: str = ""
    params: type[BaseModel] | None = None

    def options(self, values: dict | BaseModel | None = None) -> BaseModel | None:
        """The validated options (defaults for anything not given); None if it takes none."""
        if self.params is None:
            return None
        if isinstance(values, self.params):
            return values
        return self.params.model_validate(values or {})

    def run(self, ctx: ImageContext, **options):
        """Call it as recap does: ctx.params set to the validated options (for tests, too)."""
        ctx.params = self.options(options)
        return self.fn(ctx)


@dataclass
class AnalysisOutput:
    """What an analysis returns, normalised: summary numbers and an optional table."""

    numbers: dict[str, Any] = field(default_factory=dict)
    table: pd.DataFrame | None = None


@dataclass
class TrainingExample:
    """One corrected image for @MODULE.train: the image, its corrected mask, and VRC+ (True) or VRC-
    (False) for each nucleus (a person's mark where there is one, else recap's call)."""

    name: str
    channels: np.ndarray
    labels: np.ndarray
    vrc: dict[int, bool]
    cfg: Any = None
    options: BaseModel | None = None


class Module:
    """A module's functions. In module.py: MODULE = Module(), then decorate functions.

    options: a pydantic model of the module's settings (every field needs a default);
    tuning: {"option": [values to try]} for recap's tuning against manual counts."""

    def __init__(self, options: type[BaseModel] | None = None, tuning: dict[str, list] | None = None) -> None:
        self.functions: dict[str, Function] = {}
        self.options_model = options
        self.tuning = dict(tuning or {})
        self.preview_fn: Callable | None = None
        self.train_fn: Callable | None = None
        if self.tuning and options is None:
            raise RecapError("Module(tuning=...) needs Module(options=...): tuning tries option values")
        for k in self.tuning:
            if options is not None and k not in options.model_fields:
                raise RecapError(f"tuning names {k!r}, which is not one of the module's options")

    def options(self, values: dict | BaseModel | None = None) -> BaseModel | None:
        """The module's validated settings (defaults for anything not given); None if it has none."""
        if self.options_model is None:
            return None
        if isinstance(values, self.options_model):
            return values
        return self.options_model.model_validate(values or {})

    def preview(self, fn: Callable) -> Callable:
        """fn(ctx) -> Result, like a pipeline but fast enough for a live preview."""
        self.preview_fn = fn
        return fn

    def train(self, fn: Callable) -> Callable:
        """fn(examples: list[TrainingExample], out: Path, options, progress) -> dict of numbers. Write
        the model's files into out (a new version folder); progress(done, total) is optional to call."""
        self.train_fn = fn
        return fn

    def _add(self, kind: str, fn: Callable | None, name: str | None, description: str | None, params):
        def register(f: Callable) -> Callable:
            n = name or f.__name__
            if n in self.functions:
                raise RecapError(f"two functions named {n!r} in one module")
            doc = (description or (f.__doc__ or "").strip().split("\n\n")[0]).strip()
            self.functions[n] = Function(n, kind, f, " ".join(doc.split()), params)
            return f

        return register(fn) if fn is not None else register

    def pipeline(self, fn: Callable | None = None, *, name: str | None = None, description: str | None = None):
        """fn(ctx: ImageContext) -> recap.pipeline.Result (use make_result)."""
        return self._add("pipeline", fn, name, description, None)

    def analysis(
        self,
        fn: Callable | None = None,
        *,
        name: str | None = None,
        description: str | None = None,
        params: type[BaseModel] | None = None,
    ):
        """fn(ctx: ImageContext) -> dict of numbers, a DataFrame, or (dict, DataFrame). With params
        (a pydantic model), ctx.params holds the validated parameters."""
        return self._add("analysis", fn, name, description, params)

    @property
    def pipelines(self) -> dict[str, Function]:
        return {k: f for k, f in self.functions.items() if f.kind == "pipeline"}

    @property
    def analyses(self) -> dict[str, Function]:
        return {k: f for k, f in self.functions.items() if f.kind == "analysis"}


def normalise_output(value: Any) -> AnalysisOutput:
    if isinstance(value, AnalysisOutput):
        return value
    if isinstance(value, pd.DataFrame):
        return AnalysisOutput({"rows": len(value)}, value)
    if isinstance(value, tuple) and len(value) == 2:
        return AnalysisOutput(dict(value[0]), value[1])
    if isinstance(value, dict):
        return AnalysisOutput(dict(value))
    raise RecapError(f"an analysis must return a dict, a DataFrame or both, not {type(value).__name__}")


def measure_objects(labels: np.ndarray, channels: np.ndarray, infected: np.ndarray | None = None) -> pd.DataFrame:
    """A table for a label image: label, area, centroid, mean intensity of each channel, and
    infected (False unless given: a bool per label, in label order)."""
    from skimage.measure import regionprops_table

    props = regionprops_table(
        labels, intensity_image=np.moveaxis(channels, 0, -1), properties=("label", "area", "centroid", "intensity_mean")
    )
    df = pd.DataFrame(props).rename(columns={"centroid-0": "y", "centroid-1": "x"})
    df = df.rename(columns={f"intensity_mean-{i}": f"mean_ch{i}" for i in range(len(channels))})
    df["infected"] = np.asarray(infected, bool) if infected is not None else False
    return df


def make_result(labels: np.ndarray, table: pd.DataFrame, channels: np.ndarray):
    """A recap.pipeline.Result from a pipeline module's mask and table, so recap saves, counts and
    shows it like its own (the table needs columns label, area, infected)."""
    from recap.pipeline import Result

    missing = {"label", "area", "infected"} - set(table.columns)
    if missing:
        raise RecapError(f"a pipeline's table needs the columns {sorted(missing)}")
    blank = np.zeros(labels.shape, np.float32)
    return Result(
        labels.astype(np.int32),
        table.reset_index(drop=True),
        blank if len(channels) < 1 else _norm(channels[0]),
        blank if len(channels) < 2 else _norm(channels[1]),
    )


def _norm(a: np.ndarray) -> np.ndarray:
    lo, hi = np.percentile(a, (1, 99.8))
    return np.clip((a.astype(np.float32) - lo) / max(float(hi - lo), 1e-6), 0, 1)
