"""Counting methods (5.6): several per image, each with its own results; their settings, preview,
tuning and training; parallel runs; corrected masks with VRC marks and tables that match them."""

import json
import re

import numpy as np
import pandas as pd
import pytest
import tifffile

from helpers import img, make_ws, run_cli
from recap.counts import ManualCount
from recap.errors import RecapError
from recap.modules.manager import ModuleManager
from recap.workspace import Workspace

# A method with everything a module can offer: options, preview, tuning, training, two pipelines.
METHOD_MODULE = """
import json
import re

import numpy as np
from pydantic import BaseModel, Field
from skimage.filters import threshold_otsu
from skimage.measure import label
from recap.modules.api import Module, make_result, measure_objects


class Options(BaseModel):
    min_area: int = Field(20, ge=0, description="Leave out objects smaller than this (px)")
    scale: float = Field(1.0, gt=0, description="Otsu threshold times this")


MODULE = Module(options=Options, tuning={"min_area": [5, 20, 60], "scale": [0.8, 1.0]})


def _threshold(a, scale):
    a = a.astype(float)
    return label(a > threshold_otsu(a) * scale).astype(np.int32)


def _objects(ctx, scale):
    labels = _threshold(ctx.channel("dapi"), scale)
    for lab in range(1, labels.max() + 1):
        if (labels == lab).sum() < ctx.options.min_area:
            labels[labels == lab] = 0
    return labels


def _scale(ctx):
    if ctx.model_path is not None:  # a trained version: its own scale
        return json.loads((ctx.model_path / "model.json").read_text())["scale"]
    return ctx.options.scale


@MODULE.pipeline(description="Otsu, objects of at least min_area")
def otsu(ctx):
    labels = _objects(ctx, _scale(ctx))
    return make_result(labels, measure_objects(labels, ctx.channels), ctx.channels)


@MODULE.pipeline(description="Everything bright, no size limit")
def bright(ctx):
    labels = _threshold(ctx.channel("dapi"), 0.5)
    return make_result(labels, measure_objects(labels, ctx.channels), ctx.channels)


PREVIEWS = []


@MODULE.preview
def quick(ctx):
    PREVIEWS.append(ctx.options.min_area)
    return otsu(ctx)


@MODULE.train
def learn(examples, out, options, progress):
    progress(1, 1)
    (out / "model.json").write_text(json.dumps({"scale": 1.0, "n": len(examples),
                                                "vrc": sum(sum(e.vrc.values()) for e in examples)}))
    return {"examples": len(examples)}
"""


def _ws_with_method(synth_dir) -> tuple[Workspace, ModuleManager]:
    make_ws(synth_dir)
    ModuleManager(synth_dir).ensure_files()
    ws = Workspace(synth_dir)
    folder = synth_dir / "modules" / "otsu-plus"
    (folder / "tests").mkdir(parents=True)
    (folder / "recap-module.yaml").write_text("name: otsu-plus\nversion: 1.0.0\n", encoding="utf-8")
    (folder / "module.py").write_text(METHOD_MODULE, encoding="utf-8")
    mm = ModuleManager(ws.root)
    mm.add(str(folder))
    return ws, mm


def test_every_pipeline_is_a_method_and_each_keeps_its_own_results(synth_dir):
    ws, mm = _ws_with_method(synth_dir)
    assert [m.id for m in mm.methods()] == ["hsv1-nuclei", "otsu-plus:otsu", "otsu-plus:bright"]
    with pytest.raises(RecapError, match="several pipelines; name one"):
        mm.method("otsu-plus")
    assert run_cli("run", synth_dir, "--method", "all").exit_code == 0  # one run per method
    own, otsu = ws.status(), ws.status("otsu-plus:otsu")
    assert {r["state"] for r in own} == {"up to date"} and {r["state"] for r in otsu} == {"up to date"}
    assert {r["counting_method"] for r in otsu} == {"otsu-plus:otsu"}
    sha = own[0]["sha256"]
    folder = ws.image_folder(sha)
    assert (folder / "methods" / "otsu-plus+otsu").is_dir() and (folder / "methods" / "otsu-plus+bright").is_dir()
    # a module setting changes only that method's state
    ws.update_level("workspace", "", {"modules.otsu-plus.min_area": 30})
    assert {r["state"] for r in ws.status()} == {"up to date"}
    assert {r["state"] for r in ws.status("otsu-plus:otsu")} == {"out of date"}
    assert {r["state"] for r in ws.status("otsu-plus:bright")} == {"out of date"}  # (same module, same settings)
    with pytest.raises(RecapError, match="no setting nope"):
        ws.update_level("workspace", "", {"modules.otsu-plus.nope": 1})
    with pytest.raises(RecapError, match="invalid setting"):
        ws.update_level("workspace", "", {"modules.otsu-plus.min_area": -1})
    # the active method is what the app shows; switching keeps every method's results
    mm.use_pipeline("otsu-plus:otsu")
    assert ws.active_method() == "otsu-plus:otsu" and ws.status()[0]["counting_method"] == "otsu-plus:otsu"
    res = run_cli("status", synth_dir)
    assert "counting method: otsu-plus:otsu" in res.output
    assert run_cli("status", synth_dir, "--method", "nope").exit_code == 1
    res = run_cli("modules", "list", "-w", synth_dir)
    assert "* otsu-plus:otsu" in res.output and "(settings, tuning, training)" in res.output
    # a new batch moves every method's outputs with the image, and the results still open
    ws.assign_batch([sha], "stain B")
    moved = ws.method_folder(sha, "otsu-plus:bright")
    assert "stain B" in str(moved) and (moved / "img1_nuclei.csv").is_file()
    assert ws.latest_masks(sha, "otsu-plus:bright")[1].is_file() and ws.latest_masks(sha, "hsv1-nuclei")[1].is_file()


def test_parallel_runs_give_the_same_results(synth_dir, tmp_path_factory):
    import shutil

    other = tmp_path_factory.mktemp("copy")
    shutil.copytree(synth_dir / "data", other / "data")
    ws_a, _ = _ws_with_method(synth_dir)
    ws_b, _ = _ws_with_method(other)
    assert run_cli("run", synth_dir, "--method", "otsu-plus:otsu").exit_code == 0
    res = run_cli("run", other, "--method", "otsu-plus:otsu", "--jobs", "2")
    assert res.exit_code == 0, res.output
    a = {r["name"]: (r["n_nuclei"], r["n_infected"]) for r in ws_a.status("otsu-plus:otsu")}
    b = {r["name"]: (r["n_nuclei"], r["n_infected"]) for r in ws_b.status("otsu-plus:otsu")}
    assert a == b and len(a) == 6
    run = sorted((other / "processed" / "runs").iterdir())[-1]
    log = (run / next(p.name for p in run.iterdir() if p.name.startswith("run_log"))).read_text(encoding="utf-8")
    assert "method_module: otsu-plus:otsu" in log and "jobs: 2" in log
    # recap's own method in two worker processes too
    assert run_cli("run", other, "--jobs", "2").exit_code == 0
    assert {r["state"] for r in ws_b.status()} == {"up to date"}


def test_tuning_and_training_a_modules_method(synth_dir):
    from recap.train import compare_method_models, method_model_in_use, train_method, use_method_model
    from recap.tune import apply_tuned, tune

    ws, mm = _ws_with_method(synth_dir)
    for name in ("img1.tif", "img2.tif"):
        p = img(synth_dir, name)
        ws.add_count(ManualCount(image=str(p), image_name=name, sha256=ws.sha_of(p), nuclei=4, infected=1,
                                 counted_at="2026-11-30T10:00:00", counted_by="ana"))  # fmt: skip
    res = tune(ws, trials=4, seed=1, method="otsu-plus:otsu")
    assert set(res.best_params) == {"modules.otsu-plus.min_area", "modules.otsu-plus.scale"}
    assert len(ws.tuning(method="otsu-plus:otsu")) == 4 and ws.tuning(method="hsv1-nuclei") == []
    apply_tuned(ws, res.best_params, "workspace")
    assert ws.settings().modules["otsu-plus"]["min_area"] == res.best_params["modules.otsu-plus.min_area"]
    # training: corrected masks with their VRC calls, a version, scored, chosen
    run_cli("run", synth_dir)
    r = ws.status()[0]
    lab = tifffile.imread(ws.latest_masks(r["sha256"])[1])
    ws.save_mask(r["sha256"], lab, edited_by="ana", vrc={1: True, 2: False})
    t = train_method(ws, "otsu-plus:otsu")
    model = json.loads((t.path / "model.json").read_text())
    assert t.family == "module-otsu-plus" and model["n"] == 1 and "f1" in t.metrics["new"]
    assert use_method_model(ws, "otsu-plus:otsu", t.version).endswith("v1")
    assert method_model_in_use(ws, "otsu-plus:otsu") == 1
    assert {s["state"] for s in ws.status("otsu-plus:otsu")} == {"not run"}  # (never run with it yet)
    rows = compare_method_models(ws, "otsu-plus:otsu")
    assert [x["model"] for x in rows] == ["without a trained version", "v1"]
    with pytest.raises(RecapError, match="trains StarDist or Cellpose"):
        train_method(ws, "hsv1-nuclei")
    res = run_cli("models", "list", synth_dir)
    assert "module-otsu-plus v1  [in use]" in res.output


def test_a_methods_preview_uses_its_settings(synth_dir):
    from recap.modules.manager import preview

    ws, mm = _ws_with_method(synth_dir)
    sha = ws.status()[0]["sha256"]
    res = preview(ws, sha, "otsu-plus:otsu", {"modules.otsu-plus.min_area": 7})
    mod = mm.method("otsu-plus:otsu").module.module
    assert res.labels.max() >= 1 and len(mod.functions) == 2
    import importlib

    pkg = importlib.import_module(mm.method("otsu-plus:otsu").module.package)
    assert pkg.PREVIEWS[-1] == 7  # the preview function, with the unsaved value
    with pytest.raises(RecapError, match="recap's own method"):
        preview(ws, sha, "hsv1-nuclei", {})


def test_a_corrected_mask_has_vrc_marks_and_a_table_that_matches_it(synth_dir):
    from recap.corrected import counts, measure_mask
    from recap.modules.manager import image_context

    make_ws(synth_dir)
    ModuleManager(synth_dir).ensure_files()
    ws = Workspace(synth_dir)
    run_cli("run", synth_dir)
    r = ws.status()[0]
    labels = tifffile.imread(ws.latest_masks(r["sha256"])[1])
    before = image_context(ws, r["sha256"])
    assert before.source.startswith("hsv1-nuclei run") and set(before.table.label) == set(np.unique(labels)) - {0}
    calls = dict(zip(before.table.label, before.table.infected, strict=True))
    flip = next(int(k) for k, v in calls.items() if not v)  # a VRC- nucleus the person says is VRC+
    labels2 = labels.copy()
    labels2[labels2 == max(calls)] = 0  # and one nucleus deleted
    path = ws.save_mask(r["sha256"], labels2, edited_by="ana", vrc={flip: True, 999: False})
    info = ws.corrected_mask(r["sha256"])
    assert info["vrc"] == {flip: True} and info["path"] == path  # (a mark for a label not in the mask: dropped)
    ctx = image_context(ws, r["sha256"])
    assert ctx.source == "corrected mask 1 (ana)" and ctx.vrc_marks == {flip: True}
    assert set(ctx.table.label) == set(np.unique(ctx.labels)) - {0}  # one row per nucleus of this mask
    row = ctx.table.set_index("label").loc[flip]
    assert row.infected and not row.vrc_call and row.vrc_marked
    c = counts(ctx.table)
    assert c["nuclei"] == len(calls) - 1 and c["marked"] == 1
    assert image_context(ws, r["sha256"], source="run").source.startswith("hsv1-nuclei run")
    # the same table as measured directly
    t = measure_mask(ctx.labels, ctx.channels, ctx.cfg, {flip: True})
    pd.testing.assert_frame_equal(t, ctx.table)


def test_manual_count_numbers_in_the_tables(synth_dir):
    make_ws(synth_dir)
    ModuleManager(synth_dir).ensure_files()
    ws = Workspace(synth_dir)
    p = img(synth_dir, "img1.tif")
    for by in ("ana", "ben"):
        ws.add_count(ManualCount(image=str(p), image_name="img1.tif", sha256=ws.sha_of(p), nuclei=4, infected=1,
                                 counted_at="2026-11-30T10:00:00", counted_by=by))  # fmt: skip
    run_cli("run", synth_dir)
    rows = {r["name"]: r for r in ws.status()}
    assert rows["img1.tif"]["manual_counts"] == 2 and rows["img2.tif"]["manual_counts"] == 0
    run = sorted((synth_dir / "processed" / "runs").iterdir())[-1]
    summary = pd.read_csv(next(run.glob("image_summary_*.csv")))
    got = dict(zip(summary.image.map(lambda s: re.split(r"[\\/]", s)[-1]), summary.manual_counts, strict=True))
    assert got["img1.tif"] == 2 and got["img2.tif"] == 0 and set(summary.counting_method) == {"hsv1-nuclei"}
    out = run_cli("modules", "run", "hsv1-nuclei", "infection_summary", p).output
    assert "[hsv1-nuclei run" in out
    saved = json.loads((ws.image_folder(rows["img1.tif"]["sha256"]) / "modules" / "hsv1-nuclei" / "hsv1-nuclei"
                        / "infection_summary.json").read_text())  # fmt: skip
    assert saved["manual_counts"] == 2 and saved["source"].startswith("hsv1-nuclei run")
    assert " 2 " in run_cli("status", synth_dir).output.splitlines()[4]


def test_the_report_keeps_methods_apart(synth_dir):
    ws, mm = _ws_with_method(synth_dir)
    p = img(synth_dir, "img1.tif")
    ws.add_count(ManualCount(image=str(p), image_name="img1.tif", sha256=ws.sha_of(p), nuclei=4, infected=1,
                             counted_at="2026-11-30T10:00:00", counted_by="ana"))  # fmt: skip
    assert run_cli("run", synth_dir).exit_code == 0
    assert run_cli("run", synth_dir, "--method", "otsu-plus:otsu").exit_code == 0
    res = run_cli("report", synth_dir)
    assert res.exit_code == 0, res.output
    text = "\n".join(f.read_text(encoding="utf-8") for f in synth_dir.rglob("report*.md"))
    assert "hsv1-nuclei" in text and "otsu-plus:otsu" in text  # (one column each, never mixed)
