"""recap 5.4: channels per image or batch, and deleting images (recoverably)."""

import json

import numpy as np
import pytest
import tifffile

from conftest import make_synthetic
from helpers import img, make_ws, run_cli
from recap.counts import ManualCount
from recap.errors import RecapError
from recap.workspace import open_workspace


def _ws_with_swapped(synth_dir):
    """The six synthetic images, plus img1's twin with DAPI and ICP8 in the other order."""
    a = make_synthetic(seed=0)
    tifffile.imwrite(synth_dir / "data" / "swapped.tif", np.stack([a[1], a[0]]))
    make_ws(synth_dir)
    run_cli("init", synth_dir)
    return open_workspace(synth_dir)


def _counts(ws):
    return {r["name"]: (r["n_nuclei"], r["n_infected"]) for r in ws.status()}


def test_an_image_can_have_its_own_channels(synth_dir):
    ws = _ws_with_swapped(synth_dir)
    swapped = ws.sha_of(img(synth_dir, "swapped.tif"))
    run_cli("run", synth_dir)
    before = _counts(ws)
    assert before["swapped.tif"] != before["img1.tif"]  # DAPI read from the ICP8 channel: wrong
    ws.update_level("image", swapped, {"input.dapi_channel": 1, "input.vrc_channel": 0}, reason="exported swapped")
    state = {r["name"]: r["state"] for r in ws.status()}
    assert state["swapped.tif"] == "out of date" and state["img1.tif"] == "up to date"
    assert ws.resolve(swapped).sources["input.dapi_channel"] == "image"
    run_cli("run", synth_dir, "--out-of-date")
    after = _counts(ws)
    assert after["swapped.tif"] == after["img1.tif"]  # now the same image as its twin


def test_channels_in_the_terminal_and_for_a_batch(synth_dir):
    ws = _ws_with_swapped(synth_dir)
    res = run_cli("settings", "set", "input.vrc_channel=0", "input.dapi_channel=1",
                  "--image", img(synth_dir, "swapped.tif"), "--reason", "exported swapped")  # fmt: skip
    assert res.exit_code == 0, res.output
    run_cli("batch", "assign", "odd export", img(synth_dir, "img2.tif"))
    sha2 = ws.sha_of(img(synth_dir, "img2.tif"))
    ws.update_level("batch", "odd export", {"input.dapi_channel": 1, "input.vrc_channel": 0})
    assert ws.resolve(sha2).cfg.input.dapi_channel == 1
    assert "dapi_channel: 1" in (synth_dir / "recap.yaml").read_text(encoding="utf-8")


def test_two_stains_on_one_channel_or_a_missing_channel_is_refused(synth_dir):
    from recap.pipeline import check_channels

    ws = _ws_with_swapped(synth_dir)
    sha = ws.sha_of(img(synth_dir, "swapped.tif"))
    with pytest.raises(RecapError, match="clash"):  # ICP8 on channel 0, where the workspace has DAPI
        ws.update_level("image", sha, {"input.vrc_channel": 0}, reason="x")
    ws.update_level("image", sha, {"input.neuron_channel": 5}, reason="x")  # valid settings...
    with pytest.raises(RecapError, match=r"has 2 channel\(s\).*channel 5 for marker"):
        check_channels(ws.resolve(sha).cfg, 2, "swapped.tif")  # ...but the image has no channel 5


def test_delete_moves_everything_aside_and_forgets_the_image(synth_dir):
    ws = _ws_with_swapped(synth_dir)
    run_cli("run", synth_dir)
    path = img(synth_dir, "img3.tif")
    sha = ws.sha_of(path)
    labels = tifffile.imread(next(ws.image_folder(sha).glob("*_labels.tif")))
    ws.save_mask(sha, labels, edited_by="ana")
    ws.add_count(ManualCount(image=str(path), image_name=path.name, sha256=sha, counted_by="ana", nuclei=4, infected=1,
                             counted_at="2026-11-30T10:00:00", points=[[10, 10, 0], [20, 20, 1]]))  # fmt: skip
    ws.update_level("image", sha, {"filters.min_area": 30}, reason="test")
    folder = ws.image_folder(sha)
    n_before = len(ws.status())

    dest = ws.delete_images([sha])

    assert not path.exists() and not folder.exists()
    assert (dest / ws.rel(path)).is_file()  # the raw file, at the same path below the folder
    assert any(p.name.endswith("_corrected_1.tif") for p in (dest / ws.rel(folder)).rglob("*"))
    record = json.loads((dest / "deleted.json").read_text(encoding="utf-8"))
    (entry,) = record["images"]
    assert entry["sha256"] == sha and entry["counts"][0]["points"] == [[10, 10, 0], [20, 20, 1]]
    assert entry["settings"] == {"filters.min_area": 30} and entry["masks"] and entry["results"]
    assert len(ws.status()) == n_before - 1 and sha not in {r["sha256"] for r in ws.status()}
    assert "img3.tif" not in (synth_dir / "recap.yaml").read_text(encoding="utf-8")
    assert ws.counts(sha) == []
    ws.scan()  # a rescan (run logs, recap-data/) does not bring it back
    assert sha not in {r["sha256"] for r in ws.status()}
    assert "deleted" in (ws.data / "moves.csv").read_text(encoding="utf-8")


def test_delete_from_the_terminal(synth_dir):
    _ws_with_swapped(synth_dir)
    path = img(synth_dir, "img4.tif")
    res = run_cli("delete", path, input="n\n")
    assert res.exit_code == 1 and path.exists()  # said no
    res = run_cli("delete", path, "--yes")
    assert res.exit_code == 0, res.output
    assert not path.exists() and "recap-data" in res.output


def test_set_channels_for_a_batch_or_every_image_names_the_exceptions(synth_dir):
    ws = _ws_with_swapped(synth_dir)
    swapped = ws.sha_of(img(synth_dir, "swapped.tif"))
    said = ws.set_channels([swapped], "image", 1, 0, reason="exported swapped")
    assert said == ["swapped.tif: DAPI 1, ICP8 0, marker none"]
    run_cli("batch", "assign", "b1", img(synth_dir, "img1.tif"), img(synth_dir, "img2.tif"))
    sha1 = ws.sha_of(img(synth_dir, "img1.tif"))
    said = ws.set_channels([sha1], "batch", 0, 1, marker=None)  # = the workspace's: nothing stored
    assert ws.level_settings("batch", "b1") == {} and len(said) == 1
    said = ws.set_channels([sha1], "workspace", 0, 1, marker=None)
    assert said[-1].endswith(": swapped.tif")  # its own settings still swap them
    with pytest.raises(RecapError, match="different channels"):
        ws.set_channels([sha1], "image", 0, 0, reason="x")
    sha3 = ws.sha_of(img(synth_dir, "img3.tif"))
    with pytest.raises(RecapError, match="In no batch"):
        ws.set_channels([sha3], "batch", 1, 0)


def test_threshold_command_on_a_channel_and_a_merge(synth_dir, tmp_path):
    image = synth_dir / "data" / "img1.tif"
    res = run_cli("threshold", image, "-c", 0)
    assert res.exit_code == 0 and "channel 0: 3 object(s); otsu threshold" in res.output
    out = tmp_path / "objects.tif"
    res = run_cli("threshold", image, "-c", 0, "-c", 1, "--weight-channel", 1, "--weight", 1.5, "-o", out)
    assert res.exit_code == 0 and "merge of channels 0, 1: 4 object(s)" in res.output
    assert tifffile.imread(out).max() == 4
    res = run_cli("threshold", image, "-c", 5)
    assert res.exit_code == 1 and "no channel 5" in res.output
    res = run_cli("threshold", image, "-c", 0, "--weight-channel", 1)
    assert res.exit_code == 1 and "must be one of the merged channels" in res.output
