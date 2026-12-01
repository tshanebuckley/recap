"""The offline bundle's parts that can be tried without building one: the AI model's release parts
and the Linux/Mac installer (with a stand-in for the packed environment)."""

import dataclasses
import hashlib
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _bundle_script():
    spec = importlib.util.spec_from_file_location("build_bundle", ROOT / "packaging" / "build_bundle.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_bundle_script_makes_the_models_release_parts(tmp_path, monkeypatch):
    from recap.ai import local

    data = b"GGUF" + os.urandom(5000)
    model = tmp_path / "model.gguf"
    model.write_bytes(data)
    monkeypatch.setattr(local, "MODEL", dataclasses.replace(local.MODEL, sha256=hashlib.sha256(data).hexdigest()))
    monkeypatch.setattr(local, "PART_BYTES", 2000)
    monkeypatch.setattr(local.split_model, "__defaults__", (2000,))
    bb = _bundle_script()
    monkeypatch.setattr(bb, "ROOT", tmp_path)
    bb.ai_model_parts(model)
    parts = sorted((tmp_path / "dist").glob("*.gguf.part*"))
    assert [p.name for p in parts] == [f"{local.MODEL.file}.part{i}of3" for i in (1, 2, 3)]
    assert b"".join(p.read_bytes() for p in parts) == data and model.is_file()  # (split, not moved)


@pytest.mark.skipif(sys.platform == "win32", reason="install.sh is the Linux and Mac installer")
def test_the_installer_finds_the_model_parts_next_to_the_bundle_and_checks_llama_server(tmp_path):
    bundle = tmp_path / "Downloads" / "recap-9.9.9-linux-64"
    (bundle / "stardist-models" / "StarDist2D" / "2D_versatile_fluo").mkdir(parents=True)
    script = (ROOT / "packaging" / "install.sh").read_text(encoding="utf-8").replace("@VERSION@", "9.9.9")
    (bundle / "install.sh").write_text(script, encoding="utf-8")
    fake = ROOT / "tests" / "fake_llama_server.py"
    (bundle / "recap-env.sh").write_text(  # (the packed environment: here, the one running the tests)
        '#!/bin/sh\nmkdir -p "$2"\n'
        f"printf 'export PATH=\"{Path(sys.executable).parent}:$PATH\"\\nexport RECAP_LLAMA_SERVER={fake}\\n' "
        '> "$2/activate.sh"\n',
        encoding="utf-8",
    )
    for f in ("install.sh", "recap-env.sh"):
        (bundle / f).chmod(0o755)
    for i in (1, 2):  # downloaded next to the bundle's zip, as a release's parts are
        (bundle.parent / f"Qwen_Qwen3.5-4B-Q4_K_M.gguf.part{i}of2").write_bytes(b"not the model")
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "HOME": str(home), "RECAP_NO_ICON": "1", "XDG_DATA_HOME": str(home / "data")}
    env.pop("RECAP_AI_MODELS", None)
    res = subprocess.run(
        [str(bundle / "install.sh"), str(tmp_path / "recap")], env=env, capture_output=True, text=True, timeout=300
    )
    out = res.stdout + res.stderr
    assert res.returncode == 0, out
    assert f"Installing the AI model from {bundle.parent}" in out
    assert "SHA-256 differs" in out and "recap works without it" in out  # (refused, and the install goes on)
    assert "llama-server runs" in out and "fake llama-server" in out and "Done." in out
    assert not (home / "data" / "recap" / "ai-models" / "Qwen_Qwen3.5-4B-Q4_K_M.gguf").exists()
