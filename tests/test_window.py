"""recap's own window: the editing logic (no Qt), then the window with Qt off-screen and no canvas."""

import os
from types import SimpleNamespace

import numpy as np
import pytest

from helpers import img, make_ws, run_cli
from recap.gui.editing import CountEdit, OutlineEdit


def camera(viewer):
    from recap.gui.window import camera as cam

    return cam(viewer)


def test_count_edit():
    c = CountEdit()
    c.add(10, 20, 0)
    c.add(30, 40, 1)
    c.add(31, 41, 0)
    assert c.totals == (2, 1)
    assert not c.remove_near(100, 100, radius=5)
    assert c.remove_near(30.5, 40.5, radius=5) and c.points == [(10, 20, 0), (31, 41, 0)]  # the nearest one
    assert c.undo() and c.totals == (2, 1)
    assert c.for_saving()[0] == (20, 10, 0)  # recap stores (x, y, counter)


def _blobs():
    lab = np.zeros((60, 60), np.int32)
    lab[5:20, 5:20] = 1  # a square nucleus
    lab[30:40, 30:50] = 2  # a long one, to split
    lab[5:15, 40:46] = 3  # two pieces of one nucleus with a 1-pixel gap, to merge
    lab[5:15, 47:53] = 4
    return lab


def test_outline_edit_draw_delete_split_merge_undo():
    e = OutlineEdit(_blobs())
    assert e.n_nuclei == 4
    circle = [(50 + 6 * np.sin(t), 10 + 6 * np.cos(t)) for t in np.linspace(0, 2 * np.pi, 24)]
    new = e.draw(np.array(circle))
    assert new == 5 and (e.labels == 5).sum() > 80 and e.n_nuclei == 5
    assert e.draw(np.array([(6, 6), (6, 18), (18, 18), (18, 6)])) is None  # only inside nucleus 1: nothing free
    assert e.delete_at(10, 10) == 1 and e.n_nuclei == 4 and not (e.labels == 1).any()
    pieces = e.split(np.array([(25, 40), (45, 40)]))
    assert len(pieces) == 1 and e.n_nuclei == 5
    assert e.label_at(35, 33) != e.label_at(35, 47)  # left and right of the cut differ
    assert e.merge(3, 4) and e.n_nuclei == 4 and (e.labels[10, 46] == 3)  # the gap is closed
    assert e.split(np.array([(55, 55), (58, 58)])) == []  # crosses nothing
    for _ in range(4):
        assert e.undo()
    assert np.array_equal(e.labels, _blobs())


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("qtpy.QtWidgets")
from qtpy import QtCore, QtGui  # noqa: E402


@pytest.fixture
def win(synth_dir, monkeypatch):
    from qtpy.QtGui import QDesktopServices

    from recap.gui import common
    from recap.gui.window import RecapWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    make_ws(synth_dir)
    assert run_cli("run", synth_dir, "-i", img(synth_dir, "img1.tif")).exit_code == 0
    monkeypatch.setattr(common, "STATE", common.SharedState())
    monkeypatch.setattr(common, "run_in_background", lambda fn, done, err, bridge=None: done(fn()))
    monkeypatch.setattr(common, "counter_name", lambda parent, ask=False: "ana")
    yes = QtWidgets.QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *a, **k: yes)
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda *a: True)
    w = RecapWindow()  # a napari ViewerModel, no canvas (no OpenGL in tests)
    w.app = app  # (a QApplication freed with the fixture's frame would take the window with it)
    w.images.open_folder(synth_dir)
    return w


TABS = ("images", "raw", "masks", "count", "outlines", "settings")


def _open(w, name):
    from recap.gui import common

    sha = next(r["sha256"] for r in common.STATE.workspace.status() if r["name"] == name)
    w.images.open_image(sha)
    return sha


def _visible(w):
    return {ly.name for ly in w.viewer.layers if ly.visible}


def _mouse(w, events):
    """Drive the window's mouse handler: [(type, (y, x), button, modifiers), ...] press ... release."""
    first = events[0]
    ev = SimpleNamespace(type=first[0], position=first[1], button=first[2], modifiers=first[3])
    gen = w._mouse(w.viewer, ev)
    if gen is None:
        return
    next(gen)
    for typ, pos, button, mods in events[1:]:
        ev.type, ev.position, ev.button, ev.modifiers = typ, pos, button, mods
        try:
            next(gen)
        except StopIteration:
            break


def test_window_tabs_count_outlines_settings(win):
    from recap.gui import common
    from recap.workspace import Workspace

    w = win
    assert w.image_box.count() == 6 and "[up to date]" in w.image_box.itemText(0)
    sha = _open(w, "img1.tif")
    assert _visible(w) >= {"DAPI (ch 0)", "ICP8 (ch 1)", "nuclei (program)"}  # Images tab
    assert [b.text() for b in w.view.boxes][:2] == ["ICP8 (ch 1)", "DAPI (ch 0)"]
    offered = lambda: {n for n, b in w.view.extra_boxes.items() if not b.isHidden()}  # noqa: E731
    assert offered() == {"excluded nuclei"}
    # Count: click, shift-click, right-click near a point removes it; recap's outlines hidden
    w.tabs.setCurrentIndex(TABS.index("count"))
    assert "nuclei (program)" not in _visible(w) and camera(w.viewer).mouse_pan and not offered()
    _mouse(w, [("mouse_press", (10.0, 10.0), 1, ()), ("mouse_release", (10.0, 10.0), 1, ())])
    _mouse(w, [("mouse_press", (20.0, 20.0), 1, ("Shift",)), ("mouse_release", (20.0, 20.0), 1, ("Shift",))])
    _mouse(w, [("mouse_press", (30.0, 30.0), 1, ()), ("mouse_release", (30.0, 30.0), 1, ())])
    _mouse(w, [("mouse_press", (30.5, 30.5), 2, ()), ("mouse_release", (30.5, 30.5), 2, ())])
    drag = [("mouse_press", (40.0, 40.0), 1, ()), *[("mouse_move", (40.0, 40.0 + k), 1, ()) for k in range(1, 30, 5)]]
    _mouse(w, [*drag, ("mouse_release", (40.0, 70.0), 1, ())])  # a drag pans: no point
    assert w.count.edit.totals == (1, 1) and w.count.unsaved()
    w.count.save()
    (mc,) = Workspace(w.images.viewer and common.STATE.workspace.root).counts(sha)
    assert (mc.nuclei, mc.infected, mc.counted_by, mc.tool) == (2, 1, "ana", "recap") and (10.0, 10.0, 0) in mc.points
    assert not w.count.unsaved()
    # Fix outlines: drawing turns panning off; a drawn outline becomes a new nucleus; delete; undo
    w.tabs.setCurrentIndex(TABS.index("outlines"))
    assert "nuclei (program)" in _visible(w) and not camera(w.viewer).mouse_pan
    n0 = w.outlines.edit.n_nuclei
    ring = [(5 + 4 * np.sin(t), 5 + 4 * np.cos(t)) for t in np.linspace(0, 2 * np.pi, 16)]
    lab = w.outlines.edit.labels
    if lab[5, 5]:  # (keep the test independent of where the synthetic nuclei are)
        ring = [(y + 2, x + 2) for y, x in ring]
    _mouse(w, [("mouse_press", ring[0], 1, ()), *[("mouse_move", p, 1, ()) for p in ring[1:]],
               ("mouse_release", ring[-1], 1, ())])  # fmt: skip
    assert w.outlines.edit.n_nuclei == n0 + 1 and w.outlines.unsaved()
    w.outlines.set_tool("delete")
    assert camera(w.viewer).mouse_pan  # clicking tools: dragging pans again
    y, x = np.argwhere(w.outlines.edit.labels == 1)[0]
    _mouse(w, [("mouse_press", (float(y), float(x)), 1, ()), ("mouse_release", (float(y), float(x)), 1, ())])
    assert w.outlines.edit.n_nuclei == n0
    w.undo()  # Ctrl+Z goes to the current tab
    assert w.outlines.edit.n_nuclei == n0 + 1
    w.outlines.save()
    assert len(common.STATE.workspace.reference_masks()) == 1 and not w.outlines.unsaved()
    # Settings: only the preview; leaving with unsaved changes asks
    w.tabs.setCurrentIndex(TABS.index("settings"))
    w.guided.refresh()
    assert "preview: VRC+" in _visible(w) and "nuclei (edited)" not in _visible(w) and "count" not in _visible(w)
    assert "4 nuclei" in w.guided.readout.text()
    assert offered() == {"recovered (DAPI + ICP8)", "preview: excluded"}
    w.tabs.setCurrentIndex(TABS.index("images"))
    assert "preview: VRC+" not in _visible(w)
    # moving to another image with unsaved work asks first (answered No: stays)
    w.tabs.setCurrentIndex(TABS.index("count"))
    w.count.click(50, 50)
    no = QtWidgets.QMessageBox.StandardButton.No
    QtWidgets.QMessageBox.question = lambda *a, **k: no
    w.step_image(1)
    assert common.STATE.sha == sha
    ev = QtGui.QCloseEvent()  # closing with an unsaved count, answered No: the window stays open
    w.closeEvent(ev)
    assert not ev.isAccepted()
    # Tuning and Training open in their own window
    jobs = w.show_jobs().findChild(QtWidgets.QTabWidget)
    assert [jobs.tabText(i) for i in range(jobs.count())] == ["Tuning", "Training"]


def test_add_images_dialog(win, tmp_path_factory, monkeypatch):
    import shutil

    from recap.gui import common, dialogs

    src = tmp_path_factory.mktemp("outside")  # (the workspace is tmp_path itself)
    shutil.copy(img(common.STATE.workspace.root, "img1.tif"), src / "again.tif")  # same content
    (src / "sub").mkdir()
    import tifffile

    from conftest import make_synthetic

    tifffile.imwrite(src / "sub" / "fresh.tif", make_synthetic(seed=42))
    d = dialogs.AddImagesDialog(common.STATE.workspace, [src / "again.tif", src / "sub" / "fresh.tif"])
    assert d.choice.currentData() == dialogs.NEW_BATCH and d.batch() is None
    d.name.setText("stain 2026-11-25")
    assert d.batch() == "stain 2026-11-25" and "stain 2026-11-25/" in d.where.text()
    d.choice.setCurrentIndex(d.choice.findData(dialogs.NO_BATCH))
    assert d.batch() is None and not d.name.isEnabled()
    # the whole flow: a folder, then the batch question
    monkeypatch.setattr(QtWidgets.QFileDialog, "getExistingDirectory", lambda *a, **k: str(src))

    def answer(dialog):
        dialog.choice.setCurrentIndex(dialog.choice.findData(dialogs.NEW_BATCH))
        dialog.name.setText("stain B")
        return QtWidgets.QDialog.DialogCode.Accepted

    monkeypatch.setattr(dialogs.AddImagesDialog, "exec", answer)
    win.images.add_images(True)
    rows = {r["name"]: r for r in common.STATE.workspace.status()}
    assert rows["fresh.tif"]["batch"] == "stain B" and rows["img1.tif"]["batch"] == "stain B"
    assert "1 image(s) added" in win.images.msg.text() and "1 already in the workspace" in win.images.msg.text()
    assert win.image_box.count() == 7


def test_ignore_and_bring_back_in_the_images_tab(win):
    from recap.gui import common

    w, panel = win, win.images
    assert panel.table.rowCount() == 6
    panel.table.selectRow(0)
    name = panel.table.item(0, 0).text()
    panel.set_ignored(True)
    assert "1 image(s) ignored" in panel.msg.text()
    assert panel.table.rowCount() == 5 and w.image_box.count() == 5  # gone from "all images" and the image list
    panel.filter.setCurrentIndex(panel.filter.count() - 1)
    assert panel.filter.currentText() == "ignored images (1)" and panel.table.item(0, 0).text() == name
    assert name in (common.STATE.workspace.root / ".recapignore").read_text(encoding="utf-8")
    panel.table.selectRow(0)
    panel.set_ignored(False)
    assert panel.table.rowCount() == 0 and "back in the workspace" in panel.msg.text()
    panel.filter.setCurrentIndex(0)
    assert panel.table.rowCount() == 6 and w.image_box.count() == 6


def test_settings_and_model_export_import_in_the_app(win, tmp_path_factory, monkeypatch):
    import yaml

    from recap.gui import common
    from test_transfer import _fake_stardist

    ws, panel = common.STATE.workspace, win.images
    shared = tmp_path_factory.mktemp("shared")
    monkeypatch.setattr(QtWidgets.QFileDialog, "getSaveFileName", lambda *a, **k: (str(shared / "s.yaml"), ""))
    panel.export_settings()
    assert "Settings written" in panel.msg.text() and (shared / "s.yaml").is_file()
    doc = yaml.safe_load((shared / "s.yaml").read_text(encoding="utf-8"))
    doc["filters"] = {**(doc.get("filters") or {}), "min_focus": 0.42}
    (shared / "s.yaml").write_text(yaml.safe_dump(doc), encoding="utf-8")
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileName", lambda *a, **k: (str(shared / "s.yaml"), ""))

    def keep_ours(box):
        box.clickedButton = lambda: box.buttons()[0]  # "Keep this workspace's batch settings"
        return 0

    monkeypatch.setattr(QtWidgets.QMessageBox, "exec", keep_ours)
    panel.import_settings()
    assert "is now this workspace's settings" in panel.msg.text() and ws.settings().filters.min_focus == 0.42
    assert list((ws.data / "settings_backups").iterdir())
    # Training tab: export the selected version, import one
    v1 = _fake_stardist(ws.model_dir("stardist", 1))
    ws.register_model("stardist", 1, v1, parent="2D_versatile_fluo")
    training = win.show_jobs().findChild(QtWidgets.QTabWidget).widget(1)
    training.show_versions()
    training.versions.selectRow(0)
    monkeypatch.setattr(QtWidgets.QFileDialog, "getSaveFileName", lambda *a, **k: (str(shared / "v1.zip"), ""))
    training.export_selected()
    assert (shared / "v1.zip").is_file() and "written to" in training.log.toPlainText()
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileName", lambda *a, **k: (str(shared / "v1.zip"), ""))
    no = QtWidgets.QMessageBox.StandardButton.No
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *a, **k: no)
    training.import_model()
    assert "Imported as StarDist v2" in training.log.toPlainText() and training.versions.rowCount() == 2


def _select(panel, names):
    panel.table.clearSelection()
    for i in range(panel.table.rowCount()):
        if panel.table.item(i, 0).text() in names:
            panel.table.selectRow(i) if len(names) == 1 else panel.table.selectionModel().select(
                panel.table.model().index(i, 0),
                QtCore.QItemSelectionModel.SelectionFlag.Select | QtCore.QItemSelectionModel.SelectionFlag.Rows,
            )


def test_right_click_menu_channels_and_delete(win, monkeypatch):
    from recap.gui import common, dialogs

    w, panel = win, win.images
    ws = common.STATE.workspace
    sha = _open(w, "img1.tif")
    _select(panel, ["img1.tif"])
    labels = [a.text() for a in panel.table_menu().actions() if a.text()]
    assert labels[:2] == ["Open", "Run"] and "Set channels..." in labels and labels[-1] == "Delete..."
    _select(panel, ["img2.tif", "img3.tif"])
    menu = {a.text(): a for a in panel.table_menu().actions()}
    assert not menu["Open"].isEnabled() and "Delete... (2 images)" in menu
    # Set channels: thumbnails of each channel; the same stain twice is refused; a reason is needed
    _select(panel, ["img1.tif"])
    d = dialogs.ChannelsDialog(ws, [sha], panel)
    assert (
        d.boxes["dapi"].currentData() == 0
        and d.boxes["vrc"].currentData() == 1
        and d.boxes["marker"].currentData() is None
    )
    d.boxes["dapi"].setCurrentIndex(1)
    assert not d.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).isEnabled()
    d.boxes["vrc"].setCurrentIndex(0)
    d._accept()
    assert "Say why" in d.note.text() and not d.said
    d.reason.setText("exported swapped")
    d._accept()
    assert d.said == ["img1.tif: DAPI 1, ICP8 0, marker none"]
    assert ws.resolve(sha).cfg.input.dapi_channel == 1
    monkeypatch.setattr(dialogs.ChannelsDialog, "exec", lambda self: True)  # (the panel's path: reopens the image)
    monkeypatch.setattr(dialogs.ChannelsDialog, "said", ["x"], raising=False)
    panel.set_channels()
    assert "DAPI (ch 1)" in {ly.name for ly in w.viewer.layers}
    assert next(r for r in ws.status() if r["name"] == "img1.tif")["state"] == "out of date"
    # Delete the open image: asked, then moved aside; the window carries on with no image
    monkeypatch.setattr(dialogs.DeleteDialog, "exec", lambda self: True)
    panel.delete_selected()
    assert "deleted: moved to recap-data/deleted/" in panel.msg.text()
    assert common.STATE.sha is None and panel.table.rowCount() == 5 and w.image_box.count() == 5
    assert not any(ly.name.startswith("DAPI") for ly in w.viewer.layers)


def test_raw_image_and_masks_tabs_lock_outline_width_legend(win):
    from recap.gui import common

    w = win
    _open(w, "img1.tif")
    # Images tab: recap's outlines coloured by the infection call, with a legend
    mask = w.viewer.layers["nuclei (program)"]
    assert mask.metadata.get("classified") and "VRC+ nucleus" in w.legend.text()
    colours = {tuple(np.round(mask.colormap.map(i), 2)) for i in np.unique(mask.data[mask.data > 0])}
    assert len(colours) == 2  # magenta and cyan: 1 VRC+, 3 VRC-
    # outline width: every outline, now and later
    w.view.width.setValue(3)
    assert mask.contour == 3
    # Raw image: every channel as its own layer, loaded when the tab is first shown
    assert not any(ly.name.startswith("raw: ") for ly in w.viewer.layers)
    w.tabs.setCurrentIndex(TABS.index("raw"))
    raw = w.raw
    assert [r["on"].text() for r in raw.rows] == ["ch 0 DAPI", "ch 1 ICP8"]
    assert _visible(w) == {"raw: ch 0 (DAPI)", "raw: ch 1 (ICP8)"}  # (not the Images tab's layers)
    assert not w.view.slider.isVisibleTo(w.view)  # its own brightness per channel
    raw.rows[1]["bright"].setValue((200.0, 1000.0))
    assert tuple(w.viewer.layers["raw: ch 1 (ICP8)"].contrast_limits) == (200.0, 1000.0)
    raw.rows[1]["on"].setChecked(False)
    assert "raw: ch 1 (ICP8)" not in _visible(w)
    raw.source.setCurrentIndex(raw.source.findData(0))
    raw.run_threshold()
    assert "3 objects" in raw.result.text() and "raw: objects" in _visible(w)
    assert w.viewer.layers["raw: objects"].contour == 3
    raw.source.setCurrentIndex(raw.source.findData("merge"))  # recovery: DAPI and ICP8, weight on ICP8
    assert raw.merge_box.isVisibleTo(raw) and raw.weighted.currentData() == 1
    raw.show_merged.setChecked(True)
    raw.run_threshold()
    assert "4 objects" in raw.result.text() and "raw: merged" in _visible(w)
    for c in raw.merge_checks:
        c.setChecked(False)
    raw.run_threshold()
    assert "at least one channel" in raw.result.text()
    # Masks: VRC+ and VRC- separately; outlines or only the nuclei
    w.tabs.setCurrentIndex(TABS.index("masks"))
    m = w.masks
    assert "1 VRC+, 3 VRC-" in m.counts.text() and "recap's mask" in m.mask_src.text()
    assert {"masks: VRC+", "masks: VRC-"} <= _visible(w) and "raw: objects" not in _visible(w)
    m.neg_box.setChecked(False)
    assert "masks: VRC-" not in _visible(w)
    m.content_btn.setChecked(True)
    m._mask_visibility()
    out = w.viewer.layers["masks: outside the nuclei"]
    assert out.visible and (out.data[..., 3] == 0).sum() == (m.pos > 0).sum()  # only the VRC+ nuclei show
    # Lock: no panning or zooming, in any tab; clicks still count
    w.view.lock.setChecked(True)
    w.tabs.setCurrentIndex(TABS.index("count"))
    cam = camera(w.viewer)
    assert not cam.mouse_pan and not cam.mouse_zoom
    _mouse(w, [("mouse_press", (10.0, 10.0), 1, ()), ("mouse_release", (10.0, 10.0), 1, ())])
    assert w.count.edit.totals == (1, 0)
    w.view.lock.setChecked(False)
    assert cam.mouse_pan and cam.mouse_zoom
    # Open in new window: its own viewer, following the open image
    pw = w.page_window("masks")
    assert pw.page.counts.text() == m.counts.text() and "img1.tif" in pw.windowTitle()
    pw.lock.setChecked(True)
    assert not camera(pw.viewer).mouse_zoom
    w.count.clear()
    _open(w, "img2.tif")
    assert "img2.tif" in pw.windowTitle()
    pw.close()
    assert pw.image_opened not in common.STATE.on_open


def test_leaving_unsaved_work_saves_or_discards_it_and_states_change_only_on_save(win, monkeypatch):
    from recap.gui import common

    w = win
    ws = common.STATE.workspace
    answers = []
    monkeypatch.setattr(common, "ask_unsaved", lambda parent, what: answers.pop(0))
    sha = _open(w, "img1.tif")
    yaml_before = ws.settings_path.read_text(encoding="utf-8")
    states = lambda: {r["name"]: r["state"] for r in ws.status()}  # noqa: E731
    states_before = states()
    # Settings: a change is marked, used by the preview only, and changes no state or file
    w.tabs.setCurrentIndex(TABS.index("settings"))
    g = w.guided
    saved = g.rows["normalization.vrc_weight"].get()
    g.rows["normalization.vrc_weight"].edit.setValue(1.7)
    assert g.unsaved() == ["normalization.vrc_weight"] and g.save_btn.text() == "Save 1 change(s)"
    assert "1 unsaved change(s)" in g.changes.text() and g.rows["normalization.vrc_weight"].source.text() == "changed"
    assert states() == states_before and ws.settings_path.read_text(encoding="utf-8") == yaml_before
    answers.append("cancel")  # leave the tab: Cancel stays, with the change
    w.tabs.setCurrentIndex(TABS.index("images"))
    assert w.current_tab() == "settings" and g.unsaved()
    answers.append("discard")  # Discard: back to the saved value, also when coming back
    w.tabs.setCurrentIndex(TABS.index("images"))
    assert w.current_tab() == "images" and not g.unsaved() and g.rows["normalization.vrc_weight"].get() == saved
    w.tabs.setCurrentIndex(TABS.index("settings"))
    assert g.rows["normalization.vrc_weight"].get() == saved and not g.save_btn.isEnabled()
    assert "No unsaved changes" in g.changes.text()
    g.rows["normalization.vrc_weight"].edit.setValue(1.7)
    answers.append("save")  # Save: written, and only now the image is out of date
    w.tabs.setCurrentIndex(TABS.index("images"))
    assert w.current_tab() == "images" and ws.settings().normalization.vrc_weight == 1.7
    assert states()["img1.tif"] == "out of date" and "1 image(s) are now out of date" in w.images.msg.text()
    # Count: Discard removes the unsaved points; coming back shows the saved count only
    w.tabs.setCurrentIndex(TABS.index("count"))
    w.count.click(10, 10)
    answers.append("discard")
    w.tabs.setCurrentIndex(TABS.index("images"))
    assert w.count.edit.points == [] and not w.count.unsaved() and len(w.viewer.layers["count"].data) == 0
    w.tabs.setCurrentIndex(TABS.index("count"))
    w.count.click(10, 10)
    answers.append("save")
    w.tabs.setCurrentIndex(TABS.index("images"))
    assert len(ws.counts(sha)) == 1 and not w.count.unsaved()
    # Fix outlines: Discard puts the mask back as it was saved
    w.tabs.setCurrentIndex(TABS.index("outlines"))
    before = w.outlines.edit.labels.copy()
    w.outlines.set_tool("delete")
    y, x = np.argwhere(before == 1)[0]
    w.outlines.finish((float(y), float(x)), [], False)
    assert w.outlines.unsaved()
    answers.append("discard")
    w.tabs.setCurrentIndex(TABS.index("images"))
    assert np.array_equal(w.outlines.edit.labels, before) and np.array_equal(w.outlines.mask_layer().data, before)
    # reloading the same image (e.g. after its channels changed) asks too, instead of dropping the work
    w.tabs.setCurrentIndex(TABS.index("count"))
    w.count.click(20, 20)
    answers.append("cancel")
    w.images.open_image(sha, keep_view=True)
    assert w.count.unsaved()
    answers.append("discard")
    w.images.open_image(sha, keep_view=True)
    assert not w.count.unsaved()


def test_uninstall_from_the_app(win, tmp_path, monkeypatch):
    from recap import uninstall as u
    from recap.gui import dialogs

    w = win
    monkeypatch.delenv("RECAP_LAUNCHER", raising=False)
    d = dialogs.UninstallDialog(w)
    assert "source folder" in d.what.text() and not d.go.isEnabled()  # pixi checkout, no icon: nothing to do
    inst = tmp_path / "recap" / "5.5.0"
    (inst / "env").mkdir(parents=True)
    (inst / "recap").write_text("", encoding="utf-8")
    (inst / "activate.sh").write_text("", encoding="utf-8")
    monkeypatch.setenv("RECAP_LAUNCHER", str(inst / "recap"))
    d = dialogs.UninstallDialog(w)
    assert str(inst.resolve()) in d.what.text() and d.go.text() == "Uninstall and close recap"
    assert "workspaces are not touched" in "".join(lb.text() for lb in d.findChildren(QtWidgets.QLabel))
    calls, quits = [], []
    monkeypatch.setattr(dialogs.UninstallDialog, "exec", lambda self: True)
    monkeypatch.setattr(u, "uninstall", lambda p, wait_for_pid=None: calls.append(p) or ["removed x"])
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QtWidgets.QApplication.instance(), "quit", lambda: quits.append(1))
    w.images.uninstall_app()
    assert calls[0].install == inst.resolve() and quits == [1]


def test_modules_window_analysis_and_drafts(win, monkeypatch):
    from recap.ai import drafts
    from recap.gui import common, modules_window

    w = win
    ws = common.STATE.workspace
    _open(w, "img1.tif")
    m = w.show_modules()
    assert m.table.item(0, 0).text() == "★ hsv1-nuclei" and "infection_summary" in m.table.item(0, 4).text()
    m.module_box.setCurrentIndex(m.module_box.findText("hsv1-nuclei"))
    m.analysis_box.setCurrentText("infection_summary")
    m.on_box.setCurrentIndex(0)  # the open image
    m.run_analysis()
    assert m.results.rowCount() == 1 and "nuclei=4" in m.results.item(0, 1).text()
    # a draft (as the assistant makes them): reviewed, then enabled by a person
    drafts.create(ws.root, "area-stats", "Area stats", "Mean area")
    m.refresh()
    assert m.drafts.currentData() == "area-stats"
    review = m.review()
    assert "===== module.py =====" in review.text.toPlainText() and "New module area-stats" in review.text.toPlainText()
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(modules_window.QInputDialog, "getText", lambda *a, **k: ("1.0.0", True))
    m.enable()
    assert "area-stats 1.0.0 enabled" in m.msg.text()
    assert any(m.table.item(i, 0).text() == "area-stats" for i in range(m.table.rowCount()))
    assert m.drafts.count() == 0


def _scripted(steps):
    from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
    from pydantic_ai.models.function import FunctionModel

    it = iter(steps)

    def fn(messages, info):
        step = next(it)
        return ModelResponse(parts=[TextPart(step)] if isinstance(step, str) else [ToolCallPart(*step)])

    return FunctionModel(fn)


def test_assistant_window_policy_first_then_chat_with_approval(win, monkeypatch):
    from recap.ai import config, providers
    from recap.gui import assistant

    w = win
    ws = common_ws()
    config.save(config.AISettings(provider="claude"))  # (an online AI: no model file to set up)
    monkeypatch.setattr(
        providers,
        "build_model",
        lambda s: _scripted(
            [("change_settings", {"level": "workspace", "values": {"filters.min_area": 60}}), "Done: min area 60."]
        ),
    )
    a = w.show_assistant()
    a.threaded = False
    asked = []
    monkeypatch.setattr(assistant.PolicyDialog, "exec", lambda self: asked.append("policy") or True)
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Yes)
    a.input.setPlainText("Set min area to 60")
    a.send()
    assert asked == ["policy"] and config.load().policy == "numbers"  # asked once, numbers by default
    assert "Done: min area 60." in a.transcript.toPlainText() and ws.settings().filters.min_area == 60
    assert a.activity.count() >= 2 and "approved by the person" in a.activity.item(a.activity.count() - 1).text()


def test_assistant_window_runs_the_ai_in_a_thread_and_asks_from_it(win, monkeypatch):
    import time

    from recap.ai import config, providers

    w = win
    s = config.load()
    s.policy, s.provider = "numbers", "claude"
    config.save(s)
    monkeypatch.setattr(
        providers,
        "build_model",
        lambda s: _scripted(
            [("change_settings", {"level": "workspace", "values": {"filters.min_area": 61}}), "Declined, fine."]
        ),
    )
    a = w.show_assistant()
    a.threaded = True
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *a, **k: QtWidgets.QMessageBox.StandardButton.No)
    a.input.setPlainText("Set min area to 61")
    a.send()
    end = time.time() + 20
    while a.send_btn.text() != "Send" and time.time() < end:
        QtWidgets.QApplication.processEvents()
        time.sleep(0.02)
    assert "Declined, fine." in a.transcript.toPlainText() and common_ws().settings().filters.min_area != 61


def common_ws():
    from recap.gui import common

    return common.STATE.workspace


def test_assistant_window_built_in_model_and_the_draft_question(win, monkeypatch, tmp_path):
    """The default AI is the built-in model: without its file, sending opens Set up the model (here
    it is installed from a file); the assistant's new module asks, in the window, whether to enable
    it automatically; Modules > Drafts shows that choice and can change it."""
    import dataclasses
    import hashlib

    from recap.ai import config, drafts, local, providers
    from recap.gui import assistant

    data = b"GGUF-test"
    f = tmp_path / "model.gguf"
    f.write_bytes(data)
    monkeypatch.setattr(
        local, "MODEL", dataclasses.replace(local.MODEL, sha256=hashlib.sha256(data).hexdigest(), size=9)
    )
    config.save(config.AISettings(policy="numbers"))
    a = win.show_assistant()
    a.threaded = False
    assert a.sign_btn.text() == "Set up the model..." and "not installed" in a.status.text()
    opened = []

    def setup(dialog):
        opened.append(dialog)
        local.install(f)  # (what "From a file..." does, in its thread)
        return True

    monkeypatch.setattr(assistant.ModelDialog, "exec", setup)
    steps = iter([
        ("create_module_draft", {"name": "area-stats", "title": "Area stats", "description": "Mean area per image"}),
        "Started area-stats.",
    ])  # fmt: skip
    from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
    from pydantic_ai.models.function import FunctionModel

    def fn(messages, info):
        step = next(steps)
        return ModelResponse(parts=[TextPart(step)] if isinstance(step, str) else [ToolCallPart(*step)])

    monkeypatch.setattr(providers, "build_model", lambda s: FunctionModel(fn))
    questions = []
    monkeypatch.setattr(assistant.AssistantWindow, "_ask_draft", lambda self, text: questions.append(text) or True)
    a.input.setPlainText("I need the mean area")
    a.send()
    assert len(opened) == 1 and local.find_model() is not None
    assert "Started area-stats." in a.transcript.toPlainText()
    assert len(questions) == 1 and "writing a new module, area-stats" in questions[0]
    ws = common_ws()
    assert drafts.choice(ws.root, "area-stats")["enable_when_ready"] is True
    m = win.show_modules()
    assert m.drafts.currentData() == "area-stats" and m.auto.isChecked()
    m.auto.setChecked(False)
    assert drafts.choice(ws.root, "area-stats")["enable_when_ready"] is False
    d = assistant.ModelDialog(a)  # the real dialog: says it is installed, Check works, Remove works
    assert "Installed:" in d.text.text() and d.buttons["Remove"].isEnabled()
    from pathlib import Path

    monkeypatch.setenv("RECAP_LLAMA_SERVER", str(Path(__file__).parent / "fake_llama_server.py"))
    d.check()
    d.worker.wait(60000)
    QtWidgets.QApplication.processEvents()
    QtWidgets.QApplication.processEvents()
    assert "It works on this computer" in d.progress.text() and d.buttons["Check it works"].isEnabled()
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Yes)
    d.remove()
    assert local.find_model() is None and "Not installed" in d.text.text()


def test_methods_in_the_window_settings_preview_tuning_training(win, monkeypatch):
    """The top bar's Method: switching shows that method's counts, states and outlines; its
    Settings tab is the module's own settings with a live preview; Tuning and Training work
    for it; switching back finds recap's own results as they were."""
    from recap.gui import common
    from recap.modules.manager import ModuleManager
    from test_methods import METHOD_MODULE

    w = win
    ws = common.STATE.workspace
    folder = ws.root / "modules" / "otsu-plus"
    (folder / "tests").mkdir(parents=True)
    (folder / "recap-module.yaml").write_text("name: otsu-plus\nversion: 1.0.0\n", encoding="utf-8")
    (folder / "module.py").write_text(METHOD_MODULE, encoding="utf-8")
    ModuleManager(ws.root).add(str(folder))
    common.STATE.changed()
    items = [w.method_box.itemText(i) for i in range(w.method_box.count())]
    assert items == ["hsv1-nuclei", "otsu-plus:otsu", "otsu-plus:bright"]
    t = w.images.table
    assert t.horizontalHeaderItem(2).text() == "recap (VRC+)" and t.horizontalHeaderItem(5).text() == "counts"
    own = {t.item(i, 0).text(): t.item(i, 3).text() for i in range(t.rowCount())}
    w.method_box.setCurrentIndex(1)
    w._method_chosen(1)
    assert ws.active_method() == "otsu-plus:otsu" and t.horizontalHeaderItem(2).text() == "otsu-plus:otsu (VRC+)"
    assert {t.item(i, 3).text() for i in range(t.rowCount())} == {"not run"}
    _open(w, "img1.tif")
    w.tabs.setCurrentIndex(TABS.index("settings"))
    page = w.settings.method_page
    assert w.settings.current is page and set(page.editors) == {"modules.otsu-plus.min_area", "modules.otsu-plus.scale"}
    page.editors["modules.otsu-plus.min_area"].setValue(9)
    page.refresh()  # (the timer's job)
    assert "preview: VRC-" in w.viewer.layers and "unsaved changes" in page.readout.text()
    assert w.settings.unsaved() == ["modules.otsu-plus.min_area"]
    assert page.save() and ws.settings().modules["otsu-plus"]["min_area"] == 9 and not w.settings.unsaved()
    # tuning and training for this method
    jobs = w.show_jobs().findChild(QtWidgets.QTabWidget)
    training = jobs.widget(1)
    training.show_versions()
    assert training.method.currentText() == "otsu-plus:otsu's model" and not training.epochs.isEnabled()
    # back: recap's own results, outlines and guided settings
    w.tabs.setCurrentIndex(TABS.index("images"))
    w._method_chosen(0)
    assert {t.item(i, 0).text(): t.item(i, 3).text() for i in range(t.rowCount())} == own
    w.tabs.setCurrentIndex(TABS.index("settings"))
    assert w.settings.current is w.guided
    training.show_versions()
    assert [training.method.itemText(i) for i in range(training.method.count())] == ["stardist", "cellpose"]


def test_marking_vrc_on_a_corrected_mask(win):
    """Fix outlines > VRC+ / VRC-: click VRC+, Shift+click VRC-, right-click clears; saved with the
    mask; the Masks tab and analyses then use the marks."""
    from scipy import ndimage as ndi

    from recap.gui import common
    from recap.modules.manager import image_context

    w = win
    ws = common.STATE.workspace
    sha = _open(w, "img1.tif")
    w.tabs.setCurrentIndex(TABS.index("outlines"))
    o = w.outlines
    o.set_tool("vrc")
    labels = o.edit.labels
    calls = dict(zip(*[image_context(ws, sha).table[c] for c in ("label", "infected")], strict=True))
    neg = [int(k) for k, v in calls.items() if not v]
    a, b = neg[0], neg[1]
    ya, xa = ndi.center_of_mass(labels == a)
    yb, xb = ndi.center_of_mass(labels == b)
    o.finish((ya, xa), [], False)  # click: VRC+
    o.finish((yb, xb), [], False, ("Shift",))  # Shift+click: VRC-
    assert o.edit.current_marks() == {a: True, b: False} and o.unsaved()
    assert "marked VRC+ 1, VRC- 1" in o.state.text() and "VRC marks" in w.viewer.layers
    o.finish((yb, xb), [], False, (), 2)  # right-click: cleared
    assert o.edit.current_marks() == {a: True}
    o.undo()
    assert o.edit.current_marks() == {a: True, b: False}
    assert o.save() and ws.corrected_mask(sha)["vrc"] == {a: True, b: False} and not o.unsaved()
    ctx = image_context(ws, sha)
    assert ctx.table.set_index("label").loc[a, "infected"]  # VRC+ by the mark, though recap called it VRC-
    w.tabs.setCurrentIndex(TABS.index("masks"))
    assert "Corrected mask by <b>ana</b>" in w.masks.mask_src.text() and "2 nuclei marked" in w.masks.mask_src.text()
    n_pos = sum(calls.values()) + 1
    assert f"{n_pos} VRC+" in w.masks.counts.text()
