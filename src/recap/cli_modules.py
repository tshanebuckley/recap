"""`recap modules ...`: a workspace's modules (recap.modules). Registered in cli.py."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from recap.errors import RecapError

modules_app = typer.Typer(rich_markup_mode=None, no_args_is_help=True)
WsOpt = Annotated[Path, typer.Option("--workspace", "-w", help="Workspace folder (default: the current folder).")]


def _mm(workspace: Path):
    from recap.cli import _ws
    from recap.modules.manager import ModuleManager

    ws = _ws(workspace, settings=False)
    return ws, ModuleManager(ws.root)


def _fail(msg: str):
    typer.echo(f"ERROR: {msg}", err=True)
    raise typer.Exit(1)


def _folder(ws, name: str) -> Path:
    from recap.modules.manager import module_folder

    try:
        return module_folder(ws.root, name)
    except RecapError as e:
        _fail(str(e))


@modules_app.command("list")
def modules_list(workspace: WsOpt = Path(".")) -> None:
    """The workspace's modules (source, locked version, what each offers) and its counting methods."""
    from recap import __version__
    from recap.modules.api import API_VERSION, OLDEST_API

    ws, mm = _mm(workspace)
    apis = f"{OLDEST_API} to {API_VERSION}" if OLDEST_API < API_VERSION else str(API_VERSION)
    typer.echo(f"recap {__version__} runs modules written for module API {apis}.\n")
    for r in mm.status():
        api = f"; API {r['api']}" if r.get("api") else ""
        typer.echo(f"{r['name']} {r['version'] or '-'}  [{r['source']}; {r['state']}{api}]")
        if r["title"]:
            typer.echo(f"    {r['title']}")
        if r["pipelines"] or r["analyses"]:
            typer.echo(f"    pipeline: {', '.join(r['pipelines']) or '-'}; analyses: {', '.join(r['analyses']) or '-'}")
        if r["error"]:
            typer.echo(f"    PROBLEM: {r['error']}")
    try:
        methods, active = mm.methods(), mm.spec().pipeline
    except RecapError as e:
        typer.echo(f"\ncounting methods: PROBLEM: {e}")
        return
    typer.echo("\ncounting methods (* = active; recap run --method NAME):")
    for m in methods:
        can = [w for w, ok in (("settings", m.builtin or m.options_model is not None), ("tuning", m.can_tune),
                               ("training", m.can_train)) if ok]  # fmt: skip
        typer.echo(f"  {'*' if m.id == active else ' '} {m.id:28} {m.title}" + (f"  ({', '.join(can)})" if can else ""))


@modules_app.command("add")
def modules_add(
    source: Annotated[str, typer.Argument(help="github:OWNER/REPO, a git URL, a module folder or a .recapmod file.")],
    version: Annotated[str, typer.Option(help="Version range, e.g. '>=1.2,<2' (git and GitHub).")] = "",
    name: Annotated[str | None, typer.Option(help="Name in this workspace (default: the module's own).")] = None,
    workspace: WsOpt = Path("."),
) -> None:
    """Add a module to the workspace and lock its exact version.

    \b
    Examples:
      recap modules add github:lab/recap-cell-area --version ">=1.0,<2"
      recap modules add ~/Downloads/cell-area-1.0.0.recapmod
      recap modules add modules/my-module
    """
    ws, mm = _mm(workspace)
    try:
        name, locked = mm.add(source, name, version)
    except RecapError as e:
        _fail(str(e))
    typer.echo(f"Added {name} {locked.version} ({locked.source}); locked in recap-modules.lock.")


@modules_app.command("remove")
def modules_remove(name: str, workspace: WsOpt = Path(".")) -> None:
    """Remove a module from the workspace (its files stay where they are)."""
    ws, mm = _mm(workspace)
    try:
        mm.remove(name)
    except RecapError as e:
        _fail(str(e))
    typer.echo(f"Removed {name} from recap-modules.yaml and the lock.")


@modules_app.command("lock")
def modules_lock(
    update: Annotated[
        list[str] | None, typer.Option("--update", help="Move this module to its newest fitting version.")
    ] = None,
    update_all: Annotated[
        bool, typer.Option("--update-all", help="Move every module to its newest fitting version.")
    ] = False,
    workspace: WsOpt = Path("."),
) -> None:
    """Write recap-modules.lock from recap-modules.yaml (exact versions, commits and hashes)."""
    ws, mm = _mm(workspace)
    try:
        lk = mm.lock(update=True if update_all else (update or False))
    except RecapError as e:
        _fail(str(e))
    for n, m in lk.modules.items():
        typer.echo(f"{n} {m.version}  {m.source}  {m.hash[:19]}{('  ' + m.commit[:12]) if m.commit else ''}")


@modules_app.command("sync")
def modules_sync(workspace: WsOpt = Path(".")) -> None:
    """Make every locked module available here, exactly as locked (offline: from the cache)."""
    ws, mm = _mm(workspace)
    try:
        done = mm.sync()
    except RecapError as e:
        _fail(str(e))
    typer.echo(f"{len(done)} module(s) ready: " + ", ".join(f"{r.name} {r.locked.version}" for r in done))


@modules_app.command("use-pipeline")
def modules_use_pipeline(name: str, workspace: WsOpt = Path(".")) -> None:
    """Make a counting method the active one: what the app shows and `recap run` uses by default.

    Each method keeps its own results: switching back shows the earlier ones again. A method
    whose images were never counted with it shows them as not run (recap run --out-of-date)."""
    ws, mm = _mm(workspace)
    try:
        mm.use_pipeline(name)
    except RecapError as e:
        _fail(str(e))
    left = len(ws.out_of_date(name))
    todo = f" {left} image(s) to run: recap run --out-of-date" if left else " Every image is up to date with it."
    typer.echo(f"{name} is the active counting method.{todo}")


@modules_app.command("run")
def modules_run(
    module: str,
    analysis: str,
    images: Annotated[list[Path] | None, typer.Argument(help="Images (default: every image with results).")] = None,
    param: Annotated[list[str] | None, typer.Option("--param", help="KEY=VALUE for the analysis.")] = None,
    method: Annotated[
        str | None, typer.Option("--method", "-m", help="Counting method whose results to use (default: active).")
    ] = None,
    source: Annotated[
        str, typer.Option(help="auto (a corrected mask if there is one, else the method's run), corrected or run.")
    ] = "auto",
    workspace: WsOpt = Path("."),
) -> None:
    """Run a module's analysis on images; results go to processed/.../<image>/modules/<module>/<source>/.

    Each image's mask and table belong together: its corrected mask (measured by recap, VRC from
    your marks or recap's call), or else the counting method's latest run."""
    from recap.cli import _shas

    ws, mm = _mm(images[0] if images else workspace)
    shas = (
        _shas(ws, images)
        if images
        else [r["sha256"] for r in ws.status(method) if r["state"] in ("up to date", "out of date")]
    )
    params = {}
    for p in param or []:
        k, _, v = p.partition("=")
        try:
            params[k] = json.loads(v)
        except json.JSONDecodeError:
            params[k] = v
    try:
        out = mm.run_analysis(ws, module, analysis, shas, params, method=method, source=source)
    except (RecapError, ValueError) as e:
        _fail(str(e))
    for r in out:
        typer.echo(f"{r['image']} [{r['source']}]: " + ", ".join(f"{k}={v}" for k, v in r["numbers"].items()))


@modules_app.command("new")
def modules_new(
    name: str,
    title: Annotated[str, typer.Option(help="A short title.")] = "",
    workspace: WsOpt = Path("."),
) -> None:
    """Start a module of your own in modules/NAME (a template with an analysis, a skill and a test)."""
    ws, mm = _mm(workspace)
    try:
        folder = mm.new(name, title, add=True)
    except (RecapError, ValueError) as e:
        _fail(str(e))
    typer.echo(
        f"Created {ws.rel(folder)} (a git repository) and added it to the workspace. Edit module.py, then: "
        f"recap modules test {name}; recap modules release {name} 1.0.0"
    )


@modules_app.command("test")
def modules_test(name: str, workspace: WsOpt = Path(".")) -> None:
    """Run a module's tests (built-in modules too)."""
    from recap.modules.loader import builtin_folder
    from recap.modules.manager import run_module_tests

    folder = builtin_folder(name)  # (built-in modules need no workspace)
    if folder is None:
        ws, _ = _mm(workspace)
        folder = _folder(ws, name)
    ok, out = run_module_tests(folder)
    typer.echo(out.strip())
    if not ok:
        raise typer.Exit(1)


@modules_app.command("release")
def modules_release(name: str, version: str, workspace: WsOpt = Path(".")) -> None:
    """Release a version of your module: tests must pass; then it is committed and tagged vVERSION."""
    from recap.modules.manager import release

    ws, mm = _mm(workspace)
    try:
        tag = release(_folder(ws, name), version)
        if name in mm.spec().modules:
            mm.lock(update=[name])
    except (RecapError, ValueError) as e:
        _fail(str(e))
    typer.echo(f"{name} {version} released (tag {tag}).")


@modules_app.command("history")
def modules_history(
    name: str, diff: bool = typer.Option(False, help="Also show uncommitted changes."), workspace: WsOpt = Path(".")
) -> None:
    """Your module's commits and versions (and, with --diff, what changed since the last commit)."""
    from recap.modules import vcs

    ws, _ = _mm(workspace)
    folder = _folder(ws, name)
    tags = vcs.tags(folder)
    typer.echo(f"versions: {', '.join(tags) or 'none released yet'}")
    for e in vcs.log(folder):
        typer.echo(f"{e['commit']}  {e['message'].splitlines()[0]}  ({e['author'].split(' <')[0]})")
    if diff:
        typer.echo(vcs.diff(folder) or "(no uncommitted changes)")


@modules_app.command("export")
def modules_export(
    name: str,
    out: Annotated[Path | None, typer.Option("--out", "-o", help="File or folder (default: here).")] = None,
    workspace: WsOpt = Path("."),
) -> None:
    """Pack a module (as locked in this workspace) as NAME-VERSION.recapmod, for a computer without internet."""
    from recap.modules.store import export_archive

    ws, mm = _mm(workspace)
    try:
        folder = next(r.folder for r in mm.sync() if r.name == name)
    except StopIteration:
        _fail(f"this workspace has no module {name}")
    except RecapError as e:
        _fail(str(e))
    typer.echo(f"Wrote {export_archive(folder, out)}")


@modules_app.command("import")
def modules_import(
    file: Annotated[Path, typer.Argument(exists=True, dir_okay=False)], workspace: WsOpt = Path(".")
) -> None:
    """Add a module from a .recapmod file (made with `recap modules export`), checking its hash."""
    modules_add(str(file), "", None, workspace)


@modules_app.command("publish")
def modules_publish(
    name: str,
    repo: Annotated[str, typer.Argument(help="OWNER/REPO on GitHub (created if it does not exist).")],
    public: Annotated[bool, typer.Option("--public", help="A public repository (default: private).")] = False,
    workspace: WsOpt = Path("."),
) -> None:
    """Push your module's commits and released versions to GitHub, to share and pin it elsewhere."""
    from recap.modules.manager import publish

    ws, _ = _mm(workspace)
    try:
        link = publish(_folder(ws, name), repo, private=not public)
    except RecapError as e:
        _fail(str(e))
    typer.echo(f"Published to {link}. Others add it with: recap modules add github:{repo}")


@modules_app.command("github-login")
def modules_github_login(
    token: Annotated[str | None, typer.Option(help="A GitHub token (asked for if not given).")] = None,
) -> None:
    """Save a GitHub token (fine-grained, with Contents read/write on your module repositories)."""
    from recap.modules import github

    token = token or typer.prompt("GitHub token", hide_input=True)
    try:
        user = github.save_token(token)
    except RecapError as e:
        _fail(str(e))
    typer.echo(f"Signed in to GitHub as {user}.")
