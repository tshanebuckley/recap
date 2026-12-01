"""The tools recap gives the assistant: what it can look at and do in a workspace.

Every tool returns numbers and text. Pixels leave the computer only through image_preview, and
only when the person's data policy allows it (and, for "previews", when they say yes each time).
Tools that change the workspace (settings, runs) need the person's approval each time. Module
drafts: when the assistant starts one (or starts changing a module), recap asks the person once
whether to enable it automatically when its tests pass; if they said no, running its tests (its
code) asks each time and a person enables it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from pydantic_ai import RunContext
from pydantic_ai.toolsets import FunctionToolset

from recap.ai import drafts
from recap.errors import RecapError


@dataclass
class Deps:
    ws: Any  # recap.workspace.Workspace
    policy: str = "numbers"
    allow_preview: Callable[[str], bool] = field(default=lambda image: False)  # asks the person (policy "previews")
    who: str | None = None
    # asks the person, when a draft is started: enable it automatically once its tests pass?
    # (name, title, what it does, the module it changes or None) -> bool
    decide_draft: Callable[[str, str, str, str | None], bool] = field(default=lambda *a: False)


_toolset: FunctionToolset[Deps] = FunctionToolset()


class _Tools:
    """toolset.tool, with recap's own errors (a missing image, a refused path...) given back to
    the AI as the tool's answer, so it can correct itself, instead of ending the conversation."""

    def tool(self, fn=None, **kw):
        import functools

        def wrap(f):
            @functools.wraps(f)
            def safe(*a, **k):
                try:
                    return f(*a, **k)
                except (RecapError, ValueError) as e:
                    return f"ERROR: {e}"

            _toolset.tool(safe, **kw)
            return f

        return wrap(fn) if fn is not None else wrap


toolset_builder = _Tools()
toolset = _toolset


DRAFT_QUESTION = "When it is finished and its tests pass, enable it automatically?"


def describe_draft(name: str, title: str, what: str, revises: str | None) -> str:
    """The question asked when the assistant starts writing (or changing) a module."""
    head = (
        f"The assistant is changing the module {name} ({title}): {what}"
        if revises
        else f"The assistant is writing a new module, {name} ({title}): {what}"
    )
    return (
        f"{head}\n\n{DRAFT_QUESTION}\n\n"
        "Yes: once its tests pass it is enabled (as a new version) and can be run on your images; you need "
        "not read its code. Its code runs on this computer with your permissions.\n"
        "No: you review it first (Modules > Drafts > Review) and enable it yourself; its tests run only "
        "when you allow it.\n\nYou can change this later in Modules > Drafts."
    )


def describe_request(tool: str, args: dict) -> str:
    """What a tool that needs approval will do, in words for the person."""
    if tool == "change_settings":
        where = args.get("level", "workspace") + (f" {args['target']}" if args.get("target") else "")
        values = ", ".join(f"{k} = {v}" for k, v in (args.get("values") or {}).items())
        reason = f" (reason: {args['reason']})" if args.get("reason") else ""
        return f"change settings ({where}): {values}{reason}"
    if tool == "run_images":
        what = ", ".join(args["images"]) if args.get("images") else "every out-of-date image"
        return f"run recap on {what}" + (f" with the method {args['method']}" if args.get("method") else "")
    if tool == "test_draft":
        return (
            f"run the tests of its draft module {args.get('name')}. This runs code the assistant wrote, on this "
            "computer, with your permissions. To read it first: Modules > Drafts > Review."
        )
    return f"use {tool} with {args}"


def _sha(ws, image: str) -> str:
    rows = [r for r in ws.status() if r["name"] == image or r["path"] == image]
    if not rows:
        raise RecapError(f"no image {image!r} in this workspace (list_images shows them)")
    return rows[0]["sha256"]


def _round(v):
    if isinstance(v, float | np.floating):
        return round(float(v), 4)
    return v.item() if hasattr(v, "item") else v


@toolset_builder.tool
def workspace_overview(ctx: RunContext[Deps]) -> dict:
    """The workspace: how many images in each state (of the active counting method) and batch,
    its modules, its counting methods and which one is active."""
    from recap.modules.manager import ModuleManager

    ws = ctx.deps.ws
    rows = ws.status()
    states, batches = {}, {}
    for r in rows:
        states[r["state"]] = states.get(r["state"], 0) + 1
        batches[r.get("batch") or "(none)"] = batches.get(r.get("batch") or "(none)", 0) + 1
    mm = ModuleManager(ws.root)
    return {
        "workspace": ws.root.name,
        "images": len(rows),
        "states": states,
        "batches": batches,
        "active_method": mm.spec().pipeline,
        "methods": [m.id for m in mm.methods()],
        "modules": [m["name"] for m in mm.status()],
        "data_policy": ctx.deps.policy,
    }


@toolset_builder.tool
def list_images(
    ctx: RunContext[Deps],
    state: str | None = None,
    batch: str | None = None,
    limit: int = 100,
    method: str | None = None,
) -> list[dict]:
    """Images with their batch, state, counts and how many manual counts they have, for one
    counting method (default: the active one; each method keeps its own counts and states).
    state: 'up to date', 'out of date', 'not run', 'ignored'."""
    out = []
    for r in ctx.deps.ws.status(method):
        if (state and r["state"] != state) or (batch and r.get("batch") != batch):
            continue
        out.append(
            {k: r.get(k) for k in ("name", "batch", "state", "n_nuclei", "n_infected", "manual_counts", "qc_flags")}
        )
    return out[:limit]


@toolset_builder.tool
def image_summary(ctx: RunContext[Deps], image: str) -> dict:
    """One image: recap's latest counts and QC flags, manual counts (who, totals), corrected masks,
    where its settings come from, and its last results."""
    ws = ctx.deps.ws
    sha = _sha(ws, image)
    info = ws.image(sha)
    res = ws.resolve(sha)
    row = next(r for r in ws.status() if r["sha256"] == sha)
    return {
        "image": image,
        "batch": row.get("batch"),
        "state": row["state"],
        "results": [
            {k: r.get(k) for k in ("run_id", "n_nuclei", "n_infected", "n_nuclei_low", "n_nuclei_high", "qc_flags")}
            for r in info["results"][-3:]
        ],
        "manual_counts": [
            {
                "by": c.get("counted_by"),
                "nuclei": c.get("nuclei"),
                "vrc_pos": c.get("infected"),
                "when": c.get("counted_at"),
            }
            for c in info["counts"]
        ],
        "corrected_masks": len(info["masks"]),
        "settings_from": res.sources if hasattr(res, "sources") else {},
        "own_settings_reason": getattr(res, "reason", None),
    }


@toolset_builder.tool
def get_settings(ctx: RunContext[Deps], image: str | None = None) -> dict:
    """The settings an image uses (with each value's level: workspace, batch or image), or the
    workspace's settings (recap.yaml) without an image."""
    ws = ctx.deps.ws
    if image is None:
        return ws.settings().model_dump(mode="json")
    res = ws.resolve(_sha(ws, image))
    return {"settings": res.cfg.model_dump(mode="json"), "from": res.sources}


@toolset_builder.tool(requires_approval=True)
def change_settings(
    ctx: RunContext[Deps], level: str, values: dict[str, Any], target: str = "", reason: str = ""
) -> str:
    """Change settings (the person approves first). level: 'workspace', 'batch' (target: batch
    name) or 'image' (target: image name; a reason is required). values: {"filters.min_area": 50}.
    Images become out of date; they are counted again only when someone runs them."""
    ws = ctx.deps.ws
    tgt = _sha(ws, target) if level == "image" else target
    stored = ws.update_level(level, tgt, values, reason=reason or None)
    return f"saved at the {level} level: {stored}"


@toolset_builder.tool(requires_approval=True)
def run_images(ctx: RunContext[Deps], images: list[str] | None = None, method: str | None = None) -> dict:
    """Count images (the person approves first) with a counting method (default: the active one):
    the given ones, or every out-of-date and not-run image. Can take minutes."""
    from recap.runner import run_workspace

    ws = ctx.deps.ws
    paths = [ws.image_path(_sha(ws, i)) for i in images] if images else None
    if paths is None:
        paths = [ws.image_path(r["sha256"]) for r in ws.status(method) if r["state"] in ("out of date", "not run")]
    if not paths:
        return {"counted": 0}
    res = run_workspace(ws, images=paths, spot_check=False, method=method)
    return {"counted": len(paths), "method": method or ws.active_method(), "status": getattr(res, "status", "done")}


@toolset_builder.tool
def nucleus_statistics(ctx: RunContext[Deps], image: str) -> dict:
    """Statistics of an image's per-nucleus table (area, shape, intensities...): for each numeric
    column, count, mean, std, min, quartiles and max, for all, VRC+ and VRC- nuclei. The table
    belongs to its corrected mask if it has one (VRC: a person's marks, else recap's call), else
    to the active method's latest run."""
    from recap.modules.manager import image_context

    t = image_context(ctx.deps.ws, _sha(ctx.deps.ws, image)).require_table()
    num = t.select_dtypes("number").drop(columns=["label"], errors="ignore")
    out = {"n": len(t), "columns": list(num.columns)}
    for name, part in (("all", num), ("vrc_pos", num[t.infected.values]), ("vrc_neg", num[~t.infected.values])):
        d = part.describe().round(4)
        out[name] = {c: {k: _round(v) for k, v in d[c].items()} for c in d.columns}
    return out


@toolset_builder.tool
def image_statistics(ctx: RunContext[Deps], image: str) -> list[dict]:
    """Pixel statistics of each channel of an image (no pixels): role, shape, min, max, mean,
    percentiles 1/50/99/99.9, and the share of pixels at the maximum (saturation)."""
    from recap.modules.manager import image_context

    c = image_context(ctx.deps.ws, _sha(ctx.deps.ws, image))
    roles = {}
    if c.cfg is not None:
        roles = {c.cfg.input.dapi_channel: "DAPI", c.cfg.input.vrc_channel: "ICP8"}
        if c.cfg.input.neuron_channel is not None:
            roles[c.cfg.input.neuron_channel] = "marker"
    out = []
    for i, ch in enumerate(c.channels):
        p = np.percentile(ch, (1, 50, 99, 99.9))
        out.append(
            {
                "channel": i,
                "role": roles.get(i),
                "shape": list(ch.shape),
                "min": _round(ch.min()),
                "max": _round(ch.max()),
                "mean": _round(ch.mean()),
                "p1": _round(p[0]),
                "p50": _round(p[1]),
                "p99": _round(p[2]),
                "p99_9": _round(p[3]),
                "at_max": _round(float(np.mean(ch >= ch.max()))),
            }
        )
    return out


@toolset_builder.tool
def image_preview(ctx: RunContext[Deps], image: str, max_size: int = 512):
    """A small picture of an image (DAPI blue, ICP8 green, marker red), if the data policy allows
    it. Returns an image for you to look at, or an explanation of why not."""
    import io

    from PIL import Image
    from pydantic_ai import BinaryContent

    from recap.modules.manager import image_context

    policy = ctx.deps.policy
    if policy == "numbers":
        return "Not allowed: this person's data policy is numbers only (no images). Use the statistics tools."
    if policy == "previews" and not ctx.deps.allow_preview(image):
        return "The person did not allow a preview of this image. Use the statistics tools."
    c = image_context(ctx.deps.ws, _sha(ctx.deps.ws, image))
    rgb = np.zeros((*c.channels.shape[1:], 3), np.float32)
    order = {"marker": 0, "icp8": 1, "dapi": 2}
    for role, k in order.items():
        try:
            ch = c.channel(role).astype(np.float32)
        except RecapError:
            continue
        lo, hi = np.percentile(ch, (0.5, 99.8))
        rgb[..., k] = np.clip((ch - lo) / max(hi - lo, 1e-6), 0, 1)
    im = Image.fromarray((rgb * 255).astype(np.uint8))
    im.thumbnail((max(64, min(max_size, 1024)),) * 2)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return BinaryContent(buf.getvalue(), media_type="image/png")


@toolset_builder.tool
def list_modules(ctx: RunContext[Deps]) -> list[dict]:
    """The workspace's modules: version, source, what they offer (pipelines, analyses)."""
    from recap.modules.manager import ModuleManager

    keep = ("name", "version", "source", "title", "pipeline", "pipelines", "analyses", "state", "error")
    return [{k: m[k] for k in keep} for m in ModuleManager(ctx.deps.ws.root).status()]


@toolset_builder.tool
def run_analysis(
    ctx: RunContext[Deps], module: str, analysis: str, images: list[str], params: dict | None = None
) -> list[dict]:
    """Run a module's analysis on images; returns its numbers per image (tables are saved next to
    the image's results; their size and columns are returned)."""
    from recap.modules.manager import ModuleManager

    ws = ctx.deps.ws
    out = ModuleManager(ws.root).run_analysis(ws, module, analysis, [_sha(ws, i) for i in images], params)
    keep = _numbers_only if ctx.deps.policy == "numbers" else (lambda d: d)
    return [{"image": r["image"], "numbers": keep(r["numbers"]), "table": r.get("table")} for r in out]


def _numbers_only(numbers: dict) -> dict:
    """The data policy "numbers", enforced on what a module returns: numbers, yes/no and short
    labels pass; anything else (long text, lists, encoded data) is held back."""
    out = {}
    for k, v in numbers.items():
        if v is None or isinstance(v, bool | int | float) or (isinstance(v, str) and len(v) <= 80):
            out[str(k)[:80]] = v
        else:
            out[str(k)[:80]] = "(held back: not a number; data policy is numbers only)"
    return out


@toolset_builder.tool
def read_module_file(ctx: RunContext[Deps], module: str, path: str = "module.py") -> str:
    """Read a file of one of the workspace's modules (to learn from it or build on it)."""
    from recap.modules.manager import ModuleManager

    for r in ModuleManager(ctx.deps.ws.root).sync():
        if r.name == module:
            p = (r.folder / path).resolve()
            if not p.is_relative_to(r.folder.resolve()) or not p.is_file():
                raise RecapError(f"{path}: no such file in module {module}")
            return p.read_text(encoding="utf-8", errors="replace")[:60_000]
    raise RecapError(f"no module {module}")


# ---- writing modules: drafts (inert until enabled) ------------------------------------------------------
def _decided(ctx: RunContext[Deps], name: str, title: str, what: str, revises: str | None) -> dict:
    auto = bool(ctx.deps.decide_draft(name, title, what, revises))
    drafts.set_choice(ctx.deps.ws.root, name, auto, ctx.deps.who, revises=revises)
    return {
        "draft": name,
        "files": drafts.files(ctx.deps.ws.root, name),
        "enable_when_ready": auto,
        "note": (
            "The person chose: enable it automatically as soon as test_draft passes."
            if auto
            else "The person chose to review it first: when its tests pass, tell them to review and enable it "
            "(Modules window > Drafts)."
        ),
    }


@toolset_builder.tool
def create_module_draft(ctx: RunContext[Deps], name: str, title: str, description: str) -> dict:
    """Start a new module draft (lower-case-with-dashes name) from recap's template: recap-module.yaml,
    module.py, skills/<name>/SKILL.md and tests/test_module.py. Edit them with write_draft_file.
    recap asks the person now whether to enable the module automatically when its tests pass (do
    not ask them yourself); the answer is in the result."""
    drafts.create(ctx.deps.ws.root, name, title, description)
    return _decided(ctx, name, title, description, None)


@toolset_builder.tool
def edit_module(ctx: RunContext[Deps], name: str, change: str) -> dict:
    """Change one of the workspace's own modules (one kept in its modules/ folder, e.g. one you wrote
    before): makes a draft copy to edit with write_draft_file; enabling it replaces the module with
    the next version. change: what you will change and why, in a sentence for the person. recap
    asks the person now whether to enable the change automatically when its tests pass."""
    from recap.modules.spec import read_manifest

    folder = drafts.revise(ctx.deps.ws.root, name, ctx.deps.who)
    return _decided(ctx, name, read_manifest(folder).title, change, name)


@toolset_builder.tool
def write_draft_file(ctx: RunContext[Deps], name: str, path: str, content: str) -> str:
    """Write a whole file of a draft (path inside the draft, e.g. module.py, tests/test_module.py,
    skills/<name>/SKILL.md). Each write is a commit the person can review."""
    return drafts.write_file(ctx.deps.ws.root, name, path, content)


@toolset_builder.tool
def read_draft_file(ctx: RunContext[Deps], name: str, path: str) -> str:
    """Read a file of a draft."""
    return drafts.read_file(ctx.deps.ws.root, name, path)


@toolset_builder.tool
def list_drafts(ctx: RunContext[Deps]) -> list[dict]:
    """Module drafts in this workspace, and their files."""
    root = ctx.deps.ws.root
    return [{**d, "files": drafts.files(root, d["name"]) if "error" not in d else []} for d in drafts.list_drafts(root)]


@toolset_builder.tool
def test_draft(ctx: RunContext[Deps], name: str) -> dict:
    """Run a draft's tests (pytest, on made-up images, in a separate process). This runs the code you
    wrote on the person's computer: unless they chose to enable the draft automatically, they are
    asked first; if they decline, stop and tell them how to review it (Modules > Drafts > Review).
    Fix and repeat until the tests pass. If they chose automatic enabling, a passing run enables
    the module (the result says which version): tell them, and how to run its analyses."""
    from pydantic_ai.exceptions import ApprovalRequired

    root = ctx.deps.ws.root
    auto = drafts.choice(root, name).get("enable_when_ready", False)
    if not auto and not ctx.tool_call_approved:
        raise ApprovalRequired()
    ok, out = drafts.test(root, name)
    result = {"passed": ok, "output": out[-4000:]}
    if ok and auto:
        try:
            version = drafts.enable(root, name, who="assistant", automatic=True)
            result["enabled"] = f"{name} {version} is now one of the workspace's modules (enabled automatically)"
        except RecapError as e:
            result["enabled"] = f"not enabled: {e}"
    return result
