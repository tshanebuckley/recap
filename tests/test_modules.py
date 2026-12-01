"""Modules: the built-in one, your own, pipelines, analyses, locking, versions, archives and git."""

import json
import shutil

import pytest
import yaml

from helpers import img, make_ws, run_cli
from recap.errors import RecapError
from recap.modules import vcs
from recap.modules.manager import ModuleManager, release, run_module_tests
from recap.workspace import Workspace, init_workspace

PIPELINE_MODULE = """
from recap.explore import threshold
from recap.modules.api import Module, make_result, measure_objects

MODULE = Module()


@MODULE.pipeline(description="Otsu threshold of DAPI, nothing infected")
def count(ctx):
    labels = threshold(ctx.channel("dapi")).labels
    return make_result(labels, measure_objects(labels, ctx.channels), ctx.channels)
"""


def _new_ws(synth_dir):
    make_ws(synth_dir)
    from recap.modules.manager import ModuleManager

    ModuleManager(synth_dir).ensure_files()
    return Workspace(synth_dir)


def test_new_workspaces_use_the_builtin_module_and_its_tests_pass(tmp_path):
    (tmp_path / "w").mkdir()
    ws = init_workspace(tmp_path / "w")
    spec = yaml.safe_load((ws.root / "recap-modules.yaml").read_text(encoding="utf-8"))
    lock = yaml.safe_load((ws.root / "recap-modules.lock").read_text(encoding="utf-8"))
    assert spec == {"pipeline": "hsv1-nuclei", "modules": {"hsv1-nuclei": {"builtin": True}}}
    assert lock["modules"]["hsv1-nuclei"]["version"] == "1.0.0" and lock["modules"]["hsv1-nuclei"]["hash"].startswith(
        "sha256:"
    )
    mm = ModuleManager(ws.root)
    assert mm.pipeline_module() is None and mm.fingerprint() == ""  # recap's own pipeline: nothing changes
    row = mm.status()[0]
    assert row["pipelines"] == ["count"] and "infection_summary" in row["analyses"] and row["error"] is None
    from recap.modules.loader import builtin_folder

    ok, out = run_module_tests(builtin_folder("hsv1-nuclei"))
    assert ok, out


def test_own_module_analysis_versions_and_lock(synth_dir):
    ws = _new_ws(synth_dir)
    run_cli("run", synth_dir)
    mm = ModuleManager(ws.root)
    folder = mm.new("area-stats", "Area statistics", who="ana")
    assert vcs.is_repo(folder) and [e["message"] for e in vcs.log(folder)] == ["New module area-stats"]
    assert run_module_tests(folder)[0]
    name, locked = mm.add(str(folder))
    assert name == "area-stats" and locked.version == "0.1.0" and locked.commit == vcs.head(folder)
    sha = ws.sha_of(img(synth_dir, "img1.tif"))
    (res,) = mm.run_analysis(ws, "area-stats", "nuclei_area", [sha])
    assert res["numbers"]["nuclei"] == 4 and res["version"] == "0.1.0"
    saved = ws.image_folder(sha) / "modules" / "area-stats" / "hsv1-nuclei" / "nuclei_area.json"  # (its source)
    assert json.loads(saved.read_text(encoding="utf-8"))["numbers"]["nuclei"] == 4
    # a change after locking is refused until locked again (the lock pins the exact code)
    (folder / "module.py").write_text(
        (folder / "module.py").read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8"
    )
    with pytest.raises(RecapError, match="changed since it was locked"):
        mm.sync()
    assert release(folder, "0.2.0", who="ana") == "v0.2.0" and not vcs.dirty(folder)
    assert mm.lock().modules["area-stats"].version == "0.2.0"
    assert {r.name for r in mm.sync()} == {"hsv1-nuclei", "area-stats"}
    with pytest.raises(RecapError, match="already tagged"):
        vcs.tag(folder, "0.2.0")
    # a module whose tests fail is not released
    (folder / "tests" / "test_module.py").write_text("def test_no():\n    assert False\n", encoding="utf-8")
    with pytest.raises(RecapError, match="tests fail"):
        release(folder, "0.3.0")
    spec = yaml.safe_load((ws.root / "recap-modules.yaml").read_text(encoding="utf-8"))
    assert spec["modules"]["area-stats"] == {"path": "modules/area-stats"}


def test_a_pipeline_module_counts_and_makes_images_out_of_date(synth_dir):
    ws = _new_ws(synth_dir)
    run_cli("run", synth_dir)
    folder = synth_dir / "modules" / "otsu-count"
    (folder / "tests").mkdir(parents=True)
    (folder / "recap-module.yaml").write_text("name: otsu-count\nversion: 1.0.0\n", encoding="utf-8")
    (folder / "module.py").write_text(PIPELINE_MODULE, encoding="utf-8")
    mm = ModuleManager(ws.root)
    mm.add(str(folder))
    assert {r["state"] for r in ws.status()} == {"up to date"}
    before = {r["name"]: r["n_nuclei"] for r in ws.status()}
    mm.use_pipeline("otsu-count")
    assert {r["state"] for r in ws.status()} == {"not run"}  # another method: its own results, none yet
    assert run_cli("run", synth_dir, "--out-of-date").exit_code == 0
    rows = {r["name"]: r for r in ws.status()}
    assert (
        rows["img1.tif"]["state"] == "up to date" and rows["img1.tif"]["n_infected"] == 0
    )  # its call: nothing infected
    runs = sorted((synth_dir / "processed" / "runs").iterdir())
    assert "otsu-count" in (runs[-1] / "recap-modules.lock").read_text(encoding="utf-8")
    sha = rows["img1.tif"]["sha256"]
    assert (ws.image_folder(sha) / "methods" / "otsu-count" / "img1_nuclei.csv").is_file()
    assert (ws.image_folder(sha) / "img1_nuclei.csv").is_file()  # recap's own outputs stay where they were
    mm.use_pipeline("hsv1-nuclei")  # back: recap's own results were kept, still up to date
    assert {r["state"] for r in ws.status()} == {"up to date"}
    assert {r["name"]: r["n_nuclei"] for r in ws.status()} == before
    assert {r["state"] for r in ws.status("otsu-count")} == {"up to date"}  # (each method, on request)


def test_export_import_offline_and_tampering(synth_dir, tmp_path, monkeypatch):
    from recap.modules.store import export_archive

    ws = _new_ws(synth_dir)
    folder = ModuleManager(ws.root).new("area-stats")
    archive = export_archive(folder, tmp_path)
    assert archive.name == "area-stats-0.1.0.recapmod"
    other = tmp_path / "other"
    other.mkdir()
    init_workspace(other)
    monkeypatch.setenv("RECAP_OFFLINE", "1")
    shutil.rmtree(tmp_path / "module-cache", ignore_errors=True)
    res = run_cli("modules", "import", archive, "-w", other)
    assert res.exit_code == 0, res.output
    assert (other / "modules" / "archives" / archive.name).is_file()
    assert {r.name for r in ModuleManager(other).sync()} == {"hsv1-nuclei", "area-stats"}
    import zipfile

    bad = tmp_path / "bad.recapmod"
    with zipfile.ZipFile(archive) as z, zipfile.ZipFile(bad, "w") as out:
        for item in z.namelist():
            data = z.read(item)
            out.writestr(item, data + b"\n# altered" if item.endswith("module.py") else data)
    shutil.rmtree(tmp_path / "module-cache", ignore_errors=True)
    with pytest.raises(RecapError, match="do not match the hash"):
        ModuleManager(other).add(str(bad), name="altered")


def test_git_source_picks_the_newest_fitting_tag_and_works_offline_once_cached(synth_dir, tmp_path, monkeypatch):
    ws = _new_ws(synth_dir)
    upstream = ModuleManager(ws.root).new("area-stats", where=tmp_path / "upstream")
    release(upstream, "1.0.0")
    release(upstream, "1.1.0")
    release(upstream, "2.0.0")
    mm = ModuleManager(ws.root)
    name, locked = mm.add("file://" + upstream.as_posix(), version=">=1,<2")
    assert locked.version == "1.1.0" and locked.commit
    assert mm.lock(update=True).modules["area-stats"].version == "1.1.0"
    monkeypatch.setenv("RECAP_OFFLINE", "1")
    assert {r.name for r in ModuleManager(ws.root).sync()} == {"hsv1-nuclei", "area-stats"}  # from the cache
    shutil.rmtree(tmp_path / "module-cache")
    with pytest.raises(RecapError, match="recap is offline"):
        ModuleManager(ws.root).sync()


def test_spec_errors_are_plain(synth_dir):
    ws = _new_ws(synth_dir)
    (ws.root / "recap-modules.yaml").write_text(
        "pipeline: nope\nmodules:\n  hsv1-nuclei: {builtin: true}\n", encoding="utf-8"
    )
    with pytest.raises(RecapError, match="pipeline: nope is not a method of the modules"):
        ModuleManager(ws.root).spec()
    (ws.root / "recap-modules.yaml").write_text("modules:\n  Bad_Name: {builtin: true}\n", encoding="utf-8")
    with pytest.raises(RecapError, match="lower case"):
        ModuleManager(ws.root).spec()


def test_modules_commands(synth_dir):
    _new_ws(synth_dir)
    run_cli("run", synth_dir)
    res = run_cli("modules", "list", "-w", synth_dir)
    assert res.exit_code == 0 and "hsv1-nuclei 1.0.0  [built in; locked; API 1]" in res.output
    assert "* hsv1-nuclei" in res.output and "(settings, tuning, training)" in res.output  # the active method
    res = run_cli("modules", "run", "hsv1-nuclei", "infection_summary", img(synth_dir, "img1.tif"))
    assert res.exit_code == 0 and "nuclei=4, vrc_pos=1" in res.output
    res = run_cli("modules", "new", "my-mod", "-w", synth_dir)
    assert res.exit_code == 0 and "modules/my-mod" in res.output
    assert run_cli("modules", "test", "my-mod", "-w", synth_dir).exit_code == 0
    assert run_cli("modules", "add", "modules/my-mod", "-w", synth_dir).exit_code == 0
    res = run_cli("modules", "history", "my-mod", "-w", synth_dir)
    assert "New module my-mod" in res.output and "none released yet" in res.output
    assert run_cli("modules", "remove", "hsv1-nuclei", "-w", synth_dir).exit_code == 1  # it counts the images


def test_push_versions_to_another_repository_then_add_from_it(synth_dir, tmp_path):
    """What `recap modules publish` does on GitHub (push commits and tags), with a local repository."""
    from dulwich import porcelain

    ws = _new_ws(synth_dir)
    mm = ModuleManager(ws.root)
    folder = mm.new("area-stats")
    release(folder, "1.0.0")
    shared = tmp_path / "shared.git"
    porcelain.init(str(shared), bare=True)
    from dulwich.repo import Repo

    with Repo(str(folder)) as r:
        branch = r.refs.follow(b"HEAD")[0][-1].decode()
    vcs.push(folder, "file://" + shared.as_posix(), None, [branch, "refs/tags/v1.0.0"])
    assert vcs.remote_tags("file://" + shared.as_posix()).keys() == {"v1.0.0"}
    other = tmp_path / "colleague"
    other.mkdir()
    init_workspace(other)
    name, locked = ModuleManager(other).add("file://" + shared.as_posix())
    assert (name, locked.version) == ("area-stats", "1.0.0") and locked.commit == vcs.head(folder)


def test_skill_files_are_checked_with_the_tests(synth_dir):
    from recap.modules.manager import check_skills

    ws = _new_ws(synth_dir)
    folder = ModuleManager(ws.root).new("area-stats")
    assert check_skills(folder) == []
    (folder / "skills" / "area-stats" / "SKILL.md").write_text(
        "---\nname: other\ndescription: a: b\n---\nx\n", encoding="utf-8"
    )
    ok, out = run_module_tests(folder)
    assert not ok and "invalid frontmatter" in out and "quote the description" in out
    (folder / "skills" / "area-stats" / "SKILL.md").write_text(
        '---\nname: other\ndescription: "fine"\n---\nx\n', encoding="utf-8"
    )
    assert check_skills(folder) == [
        "area-stats/SKILL.md: name must be 'area-stats' (lower case, single hyphens, <= 64)"
    ]


# ---- the module API version ---------------------------------------------------------------------
# What module API 1 offers. A module written for API 1 may use any of it, so none of it may go while
# API_VERSION is 1: removing or renaming any of it means raising API_VERSION (recap.modules.api).
API_1 = {
    "recap.modules.api": {
        "ROLES": None,
        "ImageContext": [
            "name", "channels", "cfg", "labels", "table", "path", "sha256", "params", "options",
            "model_path", "source", "vrc_marks", "channel", "require_labels", "require_table",
        ],
        "Function": ["name", "kind", "fn", "description", "params", "options", "run"],
        "AnalysisOutput": ["numbers", "table"],
        "TrainingExample": ["name", "channels", "labels", "vrc", "cfg", "options"],
        "Module": [
            "functions", "options_model", "options", "preview", "train", "pipeline", "analysis",
            "pipelines", "analyses",
        ],
        "make_result": None,
        "measure_objects": None,
        "normalise_output": None,
    },
    "recap.modules.testing": {
        "synthetic_image": None,
        "synthetic_context": None,
        "load_module_under_test": None,
    },
}  # fmt: skip


def test_module_api_1_is_all_still_there():
    import dataclasses
    import importlib

    from recap.modules.api import API_VERSION

    if API_VERSION != 1:
        pytest.skip("API_VERSION was raised: write down what the new API offers here")
    missing = []
    for mod_name, names in API_1.items():
        mod = importlib.import_module(mod_name)
        for name, members in names.items():
            obj = getattr(mod, name, None)
            if obj is None:
                missing.append(f"{mod_name}.{name}")
                continue
            fields = {f.name for f in dataclasses.fields(obj)} if dataclasses.is_dataclass(obj) else set()
            target = obj() if name == "Module" else obj  # (Module: its instance attributes too)
            for m in members or []:
                if not (m in fields or hasattr(target, m)):
                    missing.append(f"{mod_name}.{name}.{m}")
    assert not missing, f"module API 1 lost {missing}: raise API_VERSION (recap.modules.api) or put them back"


def _module_with_api(folder, api):
    folder.mkdir(parents=True)
    line = "" if api is None else f"api: {api}\n"
    (folder / "recap-module.yaml").write_text(f"name: {folder.name}\nversion: 1.0.0\n{line}", encoding="utf-8")
    (folder / "module.py").write_text(PIPELINE_MODULE, encoding="utf-8")
    return folder


def test_module_api_version_is_checked(tmp_path, monkeypatch, synth_dir):
    from recap.modules import api, loader, store
    from recap.modules.spec import read_manifest

    # a module without `api:` was written for recap 5.6: API 1
    old = _module_with_api(tmp_path / "no-api", None)
    assert read_manifest(old).api == 1
    loader.load(old, store.tree_hash(old))

    # written for a newer recap
    new = _module_with_api(tmp_path / "from-the-future", api.API_VERSION + 1)
    with pytest.raises(RecapError, match=f"module API {api.API_VERSION + 1}; this recap .* update recap"):
        loader.load(new, store.tree_hash(new))

    # written for an API this recap no longer runs
    monkeypatch.setattr(api, "OLDEST_API", 2)
    monkeypatch.setattr(api, "API_VERSION", 2)
    with pytest.raises(RecapError, match="module API 1, which this recap .* no longer runs .* update the module"):
        loader.load(old, store.tree_hash(old) + "x")  # (another hash: not the copy loaded above)
    monkeypatch.undo()

    # not a number, or below 1
    bad = _module_with_api(tmp_path / "bad-api", 0)
    with pytest.raises(RecapError, match="api"):
        read_manifest(bad)

    # new modules (people's and the assistant's) declare the current API; `recap modules list` says it
    ws = _new_ws(synth_dir)
    folder = ModuleManager(ws.root).new("api-check", who="ana", add=True)
    assert read_manifest(folder).api == api.API_VERSION
    out = run_cli("modules", "list", "-w", synth_dir).output
    assert f"runs modules written for module API {api.API_VERSION}" in out
    assert f"api-check 0.1.0  [path: modules/api-check; locked; API {api.API_VERSION}]" in out
