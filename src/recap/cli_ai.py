"""`recap ai ...`: the assistant in a terminal, and its settings. Registered in cli.py."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from recap.errors import RecapError

ai_app = typer.Typer(rich_markup_mode=None, no_args_is_help=True)
drafts_app = typer.Typer(rich_markup_mode=None, no_args_is_help=True)
ai_app.add_typer(drafts_app, name="drafts", help="Modules the assistant wrote: review, enable, discard.")


def _fail(msg: str):
    typer.echo(f"ERROR: {msg}", err=True)
    raise typer.Exit(1)


@ai_app.command("providers")
def ai_providers() -> None:
    """The AIs recap can use, and how each signs in."""
    from recap.ai.providers import PROVIDERS

    for p in PROVIDERS.values():
        typer.echo(f"{p.id:8} {p.label}" + ("" if p.tools else "  (text only: recap runs the tools it asks for)"))
        if p.help:
            typer.echo(f"         {p.help}")


@ai_app.command("setup")
def ai_setup(
    provider: Annotated[
        str | None, typer.Option(help="local (built-in), claude, azure, copilot, openai, gemini, ollama, other.")
    ] = None,
    model: Annotated[str | None, typer.Option(help="Model (or Azure deployment) name; empty: the default.")] = None,
    endpoint: Annotated[str | None, typer.Option(help="Azure / Ollama endpoint URL.")] = None,
    api_version: Annotated[str | None, typer.Option(help="Azure OpenAI API version, if needed.")] = None,
    tenant: Annotated[str | None, typer.Option(help="Microsoft sign-in: your organisation's tenant.")] = None,
    client_id: Annotated[
        str | None, typer.Option(help="Microsoft sign-in: the app ID IT registered for recap.")
    ] = None,
) -> None:
    """Choose the AI and its connection details (saved in your recap settings)."""
    from recap.ai import config
    from recap.ai.providers import PROVIDERS

    s = config.load()
    if provider is not None and provider not in PROVIDERS:
        _fail(f"unknown provider {provider}: {', '.join(PROVIDERS)}")
    for k, v in dict(
        provider=provider, model=model, endpoint=endpoint, api_version=api_version, tenant=tenant, client_id=client_id
    ).items():
        if v is not None:
            setattr(s, k, v)
    config.save(s)
    ai_status()


@ai_app.command("status")
def ai_status() -> None:
    """Which AI is chosen, whether it is signed in, and the data policy."""
    from recap.ai import config
    from recap.ai.auth import signed_in
    from recap.ai.providers import PROVIDERS

    s = config.load()
    p = PROVIDERS[s.provider]
    try:
        who = signed_in(s)
    except RecapError as e:
        who = f"not signed in ({e})"
    typer.echo(f"AI: {p.label}, model {s.model or p.default_model or '(not set)'}")
    if s.endpoint:
        typer.echo(f"endpoint: {s.endpoint}")
    typer.echo(f"signed in: {who or 'no'}")
    typer.echo(f"data policy: {config.POLICY_TEXT[s.policy] if s.policy else 'not chosen yet (recap ai policy)'}")


@ai_app.command("login")
def ai_login(
    provider: Annotated[str | None, typer.Argument(help="Default: the chosen one.")] = None,
    key: Annotated[str | None, typer.Option(help="API key (asked for if needed and not given).")] = None,
    microsoft: Annotated[bool, typer.Option("--microsoft", help="Sign in with your work account.")] = False,
) -> None:
    """Sign in: an API key, or your Microsoft work account (in the browser, with a code)."""
    from recap.ai import auth, config
    from recap.ai.providers import PROVIDERS

    s = config.load()
    if provider:
        s.provider = provider
        config.save(s)
    p = PROVIDERS[s.provider]
    try:
        if p.login == "microsoft" or (p.login == "api_key_or_microsoft" and microsoft):
            who = auth.microsoft_login(s, lambda msg: typer.echo(msg))
            typer.echo(f"Signed in as {who}.")
        elif p.login in ("api_key", "api_key_or_microsoft"):
            where = auth.save_api_key(s.provider, key or typer.prompt(f"{p.label} key", hide_input=True))
            typer.echo(f"Key saved in {where}.")
        elif p.login == "model":
            from recap.ai import local

            found = local.find_model()
            typer.echo(f"{p.label}: no sign-in. Model: {found or 'not installed: recap ai model install [FILE]'}")
        else:
            typer.echo(f"{p.label}: no sign-in needed.")
    except RecapError as e:
        _fail(str(e))


@ai_app.command("logout")
def ai_logout(provider: Annotated[str | None, typer.Argument()] = None) -> None:
    """Forget the saved key or Microsoft sign-in."""
    from recap.ai import auth, config

    auth.logout(provider or config.load().provider)
    typer.echo("Signed out.")


@ai_app.command("policy")
def ai_policy(
    choice: Annotated[str | None, typer.Argument(help="numbers, previews or anything.")] = None,
) -> None:
    """What the AI may see: numbers only (default), small previews when you allow each, or anything."""
    from recap.ai import config

    s = config.load()
    if choice is None:
        for k, text in config.POLICY_TEXT.items():
            typer.echo(f"{'*' if s.policy == k else ' '} {k:9} {text}")
        return
    if choice not in config.POLICY_TEXT:
        _fail("choose numbers, previews or anything")
    s.policy = choice
    config.save(s)
    typer.echo(f"Data policy: {config.POLICY_TEXT[choice]}.")


def _who() -> str | None:
    from recap.counts import default_counter_name

    try:
        return default_counter_name()
    except Exception:  # noqa: BLE001
        return None


@ai_app.command("chat")
def ai_chat(
    workspace: Annotated[Path, typer.Argument(help="Workspace folder.")] = Path("."),
    message: Annotated[str | None, typer.Option("--message", "-m", help="Ask one thing and exit.")] = None,
) -> None:
    """Talk with the assistant about a workspace (type 'exit' to stop). Changes need your yes."""
    from recap.ai import config
    from recap.ai.agent import Session
    from recap.cli import _ws

    ws = _ws(workspace, settings=False)
    s = config.load()
    if s.policy is None:
        typer.echo("First, what may the AI see?")
        for k, text in config.POLICY_TEXT.items():
            typer.echo(f"  {k:9} {text}")
        s.policy = typer.prompt("Data policy", default="numbers", type=typer.Choice(list(config.POLICY_TEXT)))
        config.save(s)

    def approve(tool: str, args: dict) -> bool:
        from recap.ai.tools import describe_request

        typer.echo(f"\nThe assistant wants to {describe_request(tool, args)}\n  ({tool} {json.dumps(args)})")
        return typer.confirm("Allow?", default=False)

    def allow_preview(image: str) -> bool:
        return typer.confirm(f"Send a small preview picture of {image} to the AI?", default=False)

    def decide_draft(name: str, title: str, what: str, revises: str | None) -> bool:
        from recap.ai.tools import DRAFT_QUESTION, describe_draft

        typer.echo("\n" + describe_draft(name, title, what, revises).replace(DRAFT_QUESTION + "\n\n", ""))
        return typer.confirm(DRAFT_QUESTION, default=True)

    try:
        session = Session(ws, s, approve, allow_preview, who=_who(), decide_draft=decide_draft)
    except RecapError as e:
        _fail(str(e))
    prompts = [message] if message else None
    while True:
        text = prompts.pop(0) if prompts else (None if message else typer.prompt("you", prompt_suffix="> "))
        if text is None or text.strip().lower() in ("exit", "quit"):
            break
        try:
            typer.echo("\n" + session.send(text) + "\n")
        except RecapError as e:
            typer.echo(f"ERROR: {e}", err=True)
        except Exception as e:  # noqa: BLE001  (the provider's own errors: say them, keep the session)
            typer.echo(f"ERROR from the AI provider: {type(e).__name__}: {e}", err=True)
        if message:
            break


@drafts_app.command("list")
def drafts_list(workspace: Annotated[Path, typer.Option("--workspace", "-w")] = Path(".")) -> None:
    """The workspace's module drafts."""
    from recap.ai import drafts
    from recap.cli import _ws

    ws = _ws(workspace, settings=False)
    rows = drafts.list_drafts(ws.root)
    if not rows:
        typer.echo("No drafts.")
    for d in rows:
        what = f"changes module {d['revises']}" if d.get("revises") else "new module"
        when = "enabled automatically when its tests pass" if d.get("enable_when_ready") else "you review and enable it"
        typer.echo(f"{d['name']}: {d.get('title') or d.get('error')} ({what}; {d.get('commits', 0)} change(s); {when})")


@drafts_app.command("review")
def drafts_review(name: str, workspace: Annotated[Path, typer.Option("--workspace", "-w")] = Path(".")) -> None:
    """Show a draft: its history and every file, to read before enabling it."""
    from recap.ai import drafts
    from recap.cli import _ws
    from recap.modules import vcs

    ws = _ws(workspace, settings=False)
    try:
        folder = drafts.draft_folder(ws.root, name)
    except RecapError as e:
        _fail(str(e))
    for e in vcs.log(folder):
        typer.echo(f"{e['commit']}  {e['message']}  ({e['author'].split(' <')[0]})")
    for rel in drafts.files(ws.root, name):
        typer.echo(f"\n===== {rel} =====\n{drafts.read_file(ws.root, name, rel)}")


@drafts_app.command("enable")
def drafts_enable(
    name: str,
    version: Annotated[
        str | None, typer.Option(help="Default: 0.1.0 for a new module, the next minor version for a change.")
    ] = None,
    workspace: Annotated[Path, typer.Option("--workspace", "-w")] = Path("."),
) -> None:
    """Make a draft one of the workspace's modules (after you have read it): tests, release, lock."""
    from recap.ai import drafts
    from recap.cli import _ws

    ws = _ws(workspace, settings=False)
    try:
        version = drafts.enable(ws.root, name, version, who=_who())
    except RecapError as e:
        _fail(str(e))
    typer.echo(f"{name} {version} enabled: modules/{name}, locked in recap-modules.lock.")


@drafts_app.command("auto")
def drafts_auto(
    name: str,
    on: Annotated[bool, typer.Option("--on/--off", help="Enable it automatically when its tests pass.")] = True,
    workspace: Annotated[Path, typer.Option("--workspace", "-w")] = Path("."),
) -> None:
    """Change what happens when a draft's tests pass: enable it automatically (--on), or wait for you (--off)."""
    from recap.ai import drafts
    from recap.cli import _ws

    ws = _ws(workspace, settings=False)
    try:
        drafts.draft_folder(ws.root, name)
    except RecapError as e:
        _fail(str(e))
    drafts.set_choice(ws.root, name, on, _who())
    typer.echo(f"{name}: " + ("enabled automatically when its tests pass." if on else "you review and enable it."))


@drafts_app.command("discard")
def drafts_discard(name: str, workspace: Annotated[Path, typer.Option("--workspace", "-w")] = Path(".")) -> None:
    """Delete a draft."""
    from recap.ai import drafts
    from recap.cli import _ws

    ws = _ws(workspace, settings=False)
    try:
        drafts.discard(ws.root, name)
    except RecapError as e:
        _fail(str(e))
    typer.echo(f"Draft {name} deleted.")


model_app = typer.Typer(rich_markup_mode=None, no_args_is_help=True)
ai_app.add_typer(model_app, name="model", help="The built-in model (runs on this computer, offline).")


@model_app.command("status")
def model_status() -> None:
    """Whether the built-in model and llama-server are installed, and where."""
    from recap.ai import local

    st = local.status()
    typer.echo(f"model: {st['model']} ({st['license']}; {st['source']})")
    typer.echo(f"file: {st['file'] or 'not installed (recap ai model install [FILE])'}")
    typer.echo(f"folder: {st['folder']}")
    typer.echo(f"llama-server: {st['llama_server'] or 'not found'}")


@model_app.command("check")
def model_check() -> None:
    """Check that the built-in AI works on this computer: llama-server runs and, if the model is
    installed, it starts and answers a question with one of recap's tools (a minute or two)."""
    from recap.ai import local

    try:
        local.check(typer.echo)
    except RecapError as e:
        _fail(str(e))


@model_app.command("install")
def model_install(
    file: Annotated[
        Path | None,
        typer.Argument(
            help="The model file, or the first of its parts from a release (the others next to it), e.g. on "
            "a USB stick. Empty: download it."
        ),
    ] = None,
) -> None:
    """Install the built-in model from a file or a release's parts, or download it once (about 3 GB);
    its SHA-256 is checked."""
    from recap.ai import local

    last = {"step": None, "pct": -10}

    def progress(step: str, done: int, total: int) -> None:
        pct = int(100 * done / max(total, 1))
        if step != last["step"] or pct >= last["pct"] + 10:
            typer.echo(f"  {step}: {pct}%")
            last.update(step=step, pct=pct)

    try:
        dest = local.install(file, progress)
    except RecapError as e:
        _fail(str(e))
    typer.echo(f"Installed: {dest}")


@model_app.command("remove")
def model_remove() -> None:
    """Delete the built-in model file (about 3 GB) from this computer."""
    from recap.ai import local

    gone = local.remove()
    typer.echo("Removed: " + ", ".join(map(str, gone)) if gone else "The model was not installed.")
