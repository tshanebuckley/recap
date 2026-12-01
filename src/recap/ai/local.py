"""The built-in AI: an open model that runs on this computer, so the assistant works without
internet or any account, and nothing leaves the computer.

The model is Qwen3.5-4B (Apache 2.0, by Qwen), as a 4-bit GGUF file of about 3 GB, run by
llama.cpp's `llama-server` (installed with recap from conda-forge). recap starts the server the
first time the assistant is used, on 127.0.0.1 with a random port and a key known only to this
recap, and stops it when recap closes. Pydantic AI talks to it like to any OpenAI-compatible
server.

The model file is not in the git repository, and is too large for one GitHub release file, so
each release carries it in parts (<file>.part1of2, .part2of2: split_model) that install joins
again. It comes from, in this order:
    $RECAP_AI_MODEL                          a .gguf file you name (any model llama.cpp can run)
    <user models folder>/<file>              installed by the offline installer (from the release's
                                             parts next to the bundle, or a bundle built with
                                             --with-ai-model), by `recap ai model install FILE`
                                             (the file or its first part, e.g. from a USB stick), or
                                             downloaded once by `recap ai model install` (every way
                                             checked against its SHA-256)
User models folder: %LOCALAPPDATA%\\recap\\ai-models, ~/Library/Application Support/recap/ai-models,
$XDG_DATA_HOME/recap/ai-models (~/.local/share/...); $RECAP_AI_MODELS to move it.
"""

from __future__ import annotations

import atexit
import hashlib
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from recap.errors import RecapError


@dataclass(frozen=True)
class LocalModel:
    name: str  # what recap calls it (the server's alias)
    title: str
    file: str
    url: str
    sha256: str
    size: int  # bytes, about
    license: str
    source: str


MODEL = LocalModel(
    name="qwen3.5-4b",
    title="Qwen3.5-4B (4-bit), by Qwen",
    file="Qwen_Qwen3.5-4B-Q4_K_M.gguf",
    url="https://huggingface.co/bartowski/Qwen_Qwen3.5-4B-GGUF/resolve/main/Qwen_Qwen3.5-4B-Q4_K_M.gguf",
    sha256="13c16f426047e2de38cd075bdade4a7bcbc8c774384876f677740cda65f8a983",
    size=3_010_000_000,
    license="Apache-2.0",
    source="https://huggingface.co/Qwen/Qwen3.5-4B (GGUF: bartowski/Qwen_Qwen3.5-4B-GGUF)",
)
CONTEXT = 16384  # tokens the server keeps per conversation (recap's tools and skills need ~6000)


def models_dir() -> Path:
    if os.environ.get("RECAP_AI_MODELS"):
        return Path(os.environ["RECAP_AI_MODELS"])
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "recap"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "recap"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "recap"
    return base / "ai-models"


def find_model() -> Path | None:
    """The model file to run, or None if it is not installed."""
    if os.environ.get("RECAP_AI_MODEL"):
        p = Path(os.environ["RECAP_AI_MODEL"])
        if not p.is_file():
            raise RecapError(f"RECAP_AI_MODEL names {p}, which does not exist")
        return p
    p = models_dir() / MODEL.file
    return p if p.is_file() else None


def sha256(path: Path, progress: Callable[[int, int], None] | None = None) -> str:
    h, done, total = hashlib.sha256(), 0, path.stat().st_size
    with open(path, "rb") as f:
        while chunk := f.read(16 * 2**20):
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    return h.hexdigest()


PART_BYTES = 1_500_000_000  # each part of a release: under GitHub's 2 GiB limit per file
_PART = re.compile(r"^(?P<file>.+)\.part(?P<i>\d+)of(?P<n>\d+)$")


def split_model(source: Path, out_dir: Path, part_bytes: int = PART_BYTES) -> list[Path]:
    """The model file as parts <file>.part1ofN ... for a release (install joins them again)."""
    if sha256(source) != MODEL.sha256:
        raise RecapError(f"{source} is not recap's built-in model ({MODEL.file}): its SHA-256 differs")
    n = -(-source.stat().st_size // part_bytes)
    out_dir.mkdir(parents=True, exist_ok=True)
    parts = []
    with open(source, "rb") as src:
        for i in range(1, n + 1):
            p = out_dir / f"{MODEL.file}.part{i}of{n}"
            with open(p, "wb") as out:
                left = part_bytes
                while left and (chunk := src.read(min(16 * 2**20, left))):
                    out.write(chunk)
                    left -= len(chunk)
            parts.append(p)
    return parts


def model_pieces(source: Path) -> list[Path]:
    """The file(s) that make up the model: the file itself, or, given any one part, every part in
    its folder, in order (all of them must be there)."""
    m = _PART.match(source.name)
    if not m:
        return [source]
    n = int(m["n"])
    pieces = [source.with_name(f"{m['file']}.part{i}of{n}") for i in range(1, n + 1)]
    missing = [p.name for p in pieces if not p.is_file()]
    if missing:
        raise RecapError(f"the model comes in {n} parts and {', '.join(missing)} is not next to {source.name}")
    return pieces


def _read(pieces: list[Path]):
    for p in pieces:
        with open(p, "rb") as f:
            while chunk := f.read(16 * 2**20):
                yield chunk


def install(
    source: Path | None = None, progress: Callable[[str, int, int], None] | None = None, transport=None
) -> Path:
    """Install the built-in model: copy it from a file or from a release's parts (any one of them;
    e.g. on a USB stick), or download it once. Either way it must have the expected SHA-256.
    progress(step, done, total)."""
    dest_dir = models_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / MODEL.file
    part = dest.with_suffix(".part")
    say = progress or (lambda step, done, total: None)
    pieces: list[Path] = []
    if source is not None:
        source = Path(source)
        if not source.is_file():
            raise RecapError(f"{source} is not a file")
        pieces = model_pieces(source)
        total, done, h = sum(p.stat().st_size for p in pieces), 0, hashlib.sha256()
        for chunk in _read(pieces):
            h.update(chunk)
            done += len(chunk)
            say("checking", done, total)
        if h.hexdigest() != MODEL.sha256:
            what = f"{len(pieces)} parts of {source.name.split('.part')[0]}" if len(pieces) > 1 else source.name
            raise RecapError(f"{what}: not recap's built-in model ({MODEL.file}): the SHA-256 differs")
    free = shutil.disk_usage(dest_dir).free
    if free < MODEL.size * 1.1:
        raise RecapError(f"not enough disk space in {dest_dir}: {MODEL.size / 1e9:.1f} GB needed")
    try:
        if source is not None:
            with open(part, "wb") as out:
                total, done = sum(p.stat().st_size for p in pieces), 0
                for chunk in _read(pieces):
                    out.write(chunk)
                    done += len(chunk)
                    say("copying", done, total)
        else:
            if os.environ.get("RECAP_OFFLINE") == "1":
                raise RecapError("offline (RECAP_OFFLINE=1): install the model from a file instead")
            _download(part, lambda d, t: say("downloading", d, t), transport)
            if sha256(part, lambda d, t: say("checking", d, t)) != MODEL.sha256:
                raise RecapError("the downloaded model is not the expected file (SHA-256 differs); try again")
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)
    return dest


def _download(dest: Path, progress, transport=None) -> None:
    import httpx

    try:
        with httpx.Client(follow_redirects=True, timeout=60, transport=transport) as client:
            with client.stream("GET", MODEL.url) as r:
                r.raise_for_status()
                total, done = int(r.headers.get("content-length") or MODEL.size), 0
                with open(dest, "wb") as f:
                    for chunk in r.iter_bytes(16 * 2**20):
                        f.write(chunk)
                        done += len(chunk)
                        progress(done, total)
    except httpx.HTTPError as e:
        raise RecapError(
            f"could not download the model ({e}). Without internet, copy {MODEL.file} from another computer "
            "or the offline bundle and use: recap ai model install FILE"
        ) from e


def remove() -> list[Path]:
    gone = [p for p in (models_dir() / MODEL.file,) if p.is_file()]
    for p in gone:
        p.unlink()
    return gone


def server_command() -> list[str]:
    """llama-server, from recap's environment (or $RECAP_LLAMA_SERVER; a .py file runs with Python)."""
    exe = os.environ.get("RECAP_LLAMA_SERVER")
    if exe:
        return [sys.executable, exe] if exe.endswith(".py") else [exe]
    here = Path(sys.prefix)
    for p in (here / "bin" / "llama-server", here / "Library" / "bin" / "llama-server.exe", here / "llama-server.exe"):
        if p.is_file():
            return [str(p)]
    found = shutil.which("llama-server")
    if found:
        return [found]
    raise RecapError(
        "llama-server (llama.cpp) is not installed with this recap. The offline bundle and the pixi setup "
        "include it; otherwise install llama.cpp (conda-forge, winget or brew) or set RECAP_LLAMA_SERVER."
    )


class LocalServer:
    """llama-server running the model, for this recap process. Its port and key are chosen when it
    is made, so a model can point at it before it starts (start() runs on the first message)."""

    def __init__(self, model: Path, context: int = CONTEXT):
        self.model, self.context = model, context
        self.key = secrets.token_hex(16)
        self.proc: subprocess.Popen | None = None
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.log = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def start(self, timeout: float = 300) -> None:
        import httpx

        from recap.fiji import settings_path

        log_dir = settings_path().parent / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        self.log = open(log_dir / "llama-server.log", "w", encoding="utf-8", errors="replace")  # noqa: SIM115
        cmd = [
            *server_command(),
            "-m", str(self.model), "--host", "127.0.0.1", "--port", str(self.port),
            "-a", MODEL.name, "-c", str(self.context), "-np", "1",
            "--jinja", "--reasoning", "off",  # tools through the model's chat template; no slow "thinking"
            "--no-webui", "--offline", "--api-key", self.key,
        ]  # fmt: skip
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(cmd, stdout=self.log, stderr=subprocess.STDOUT, creationflags=flags)
        atexit.register(self.stop)
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                raise RecapError(f"the built-in model stopped while starting (see {self.log.name})")
            try:
                if httpx.get(f"http://127.0.0.1:{self.port}/health", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        self.stop()
        raise RecapError(f"the built-in model did not start within {timeout:.0f} s (see {self.log.name})")

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.log is not None:
            self.log.close()
            self.log = None


_SERVER: LocalServer | None = None
_LOCK = threading.Lock()


def server(context: int = CONTEXT) -> LocalServer:
    """This recap's server for the model (made, not started: see ensure_started)."""
    global _SERVER
    with _LOCK:
        if _SERVER is None:
            model = find_model()
            if model is None:
                raise RecapError(
                    "The built-in AI model is not installed. Assistant > Set up the model... (or `recap ai model "
                    f"install [FILE]`): from the offline bundle or a USB stick, or a one-time download "
                    f"({MODEL.size / 1e9:.1f} GB)."
                )
            _SERVER = LocalServer(model, context)
        return _SERVER


def ensure_started(srv: LocalServer) -> None:
    """Start the server if it is not running (the first time: up to a minute, loading the model)."""
    with _LOCK:
        if not srv.running():
            srv.start()


def stop_server() -> None:
    global _SERVER
    with _LOCK:
        if _SERVER is not None:
            _SERVER.stop()
            _SERVER = None


def status() -> dict:
    try:
        cmd = server_command()[-1]
    except RecapError:
        cmd = None
    model = None
    try:
        model = find_model()
    except RecapError:
        pass
    return {
        "model": MODEL.title,
        "file": str(model) if model else None,
        "folder": str(models_dir()),
        "llama_server": cmd,
        "running": _SERVER is not None and _SERVER.running(),
        "size_gb": round(MODEL.size / 1e9, 1),
        "license": MODEL.license,
        "source": MODEL.source,
    }


def server_version(timeout: float = 60) -> str:
    """llama-server's version line. Running it proves the program and its libraries work here."""
    cmd = server_command()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        res = subprocess.run([*cmd, "--version"], capture_output=True, text=True, timeout=timeout, creationflags=flags)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RecapError(f"llama-server ({cmd[-1]}) does not run on this computer: {e}") from e
    out = (res.stdout + res.stderr).strip()
    if res.returncode != 0:
        raise RecapError(
            f"llama-server ({cmd[-1]}) does not run on this computer (exit {res.returncode}): {out[-500:]}"
        )
    lines = out.splitlines()
    return next((x.strip() for x in lines if x.startswith("version")), lines[-1].strip() if lines else "?")


CHECK_TOOL = {
    "type": "function",
    "function": {
        "name": "workspace_overview",
        "description": "The open workspace: its images, batches, counts and settings.",
        "parameters": {"type": "object", "properties": {}},
    },
}


def check(say: Callable[[str], None] = lambda msg: None, timeout: float = 600) -> dict:
    """Whether the built-in AI works on this computer: llama-server runs and, if the model is
    installed, it starts and answers a question by calling one of recap's tools, as the assistant
    needs. Raises RecapError saying what failed; else what it found, with the times taken."""
    import httpx

    cmd = server_command()[-1]
    out: dict = {"llama_server": cmd, "version": server_version(), "model": None}
    say(f"llama-server runs: {cmd} ({out['version']})")
    model = find_model()
    if model is None:
        say("The model is not installed: nothing more to check (recap ai model install [FILE]).")
        return out
    out["model"] = str(model)
    say(f"Starting the model ({model.name}; up to a minute or two)...")
    srv, t0 = LocalServer(model), time.monotonic()
    try:
        srv.start(timeout)
        out["start_s"] = round(time.monotonic() - t0, 1)
        say(f"Started in {out['start_s']} s. Asking it a question that needs one of recap's tools...")
        t1 = time.monotonic()
        try:
            r = httpx.post(
                f"{srv.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {srv.key}"},
                json={
                    "model": MODEL.name,
                    "messages": [
                        {"role": "system", "content": "You are recap's assistant. Use the tools to answer."},
                        {"role": "user", "content": "How many images does my workspace have?"},
                    ],
                    "tools": [CHECK_TOOL],
                    "max_tokens": 256,  # (a tool call is short: a model that rambles fails here, not later)
                },
                timeout=timeout,
            )
            r.raise_for_status()
            msg = r.json()["choices"][0]["message"]
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise RecapError(f"the model did not answer ({e}); see llama-server.log in recap's logs folder") from e
        out["answer_s"] = round(time.monotonic() - t1, 1)
        calls = [c["function"]["name"] for c in msg.get("tool_calls") or []]
        out["tool_call"] = calls[0] if calls else None
        if "workspace_overview" not in calls:
            raise RecapError(
                f"the model answered in {out['answer_s']} s but without calling recap's tool, which the "
                f"assistant needs. It said: {str(msg.get('content')).encode('ascii', 'replace').decode()[:150]!r}"
            )
        say(f"It called recap's tool, in {out['answer_s']} s: the built-in AI works on this computer.")
    finally:
        srv.stop()
    return out


def build_model(context: int = CONTEXT):
    """A Pydantic AI model for the built-in model; the server starts on the first request (in the
    thread that sends it, so the app's window never waits for it)."""
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.models.wrapper import WrapperModel
    from pydantic_ai.providers.openai import OpenAIProvider

    srv = server(context)

    class _Local(WrapperModel):
        async def request(self, *a, **k):
            await _start(srv)
            return await super().request(*a, **k)

        def request_stream(self, *a, **k):
            ensure_started(srv)
            return super().request_stream(*a, **k)

    return _Local(OpenAIChatModel(MODEL.name, provider=OpenAIProvider(base_url=srv.base_url, api_key=srv.key)))


async def _start(srv: LocalServer) -> None:
    import anyio

    if not srv.running():
        await anyio.to_thread.run_sync(ensure_started, srv)
