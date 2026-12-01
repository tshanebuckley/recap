"""Dialogs of the recap panel: an image's summary, batches, Fiji's location, making a folder a
workspace, an image's channels, and deleting images."""

from __future__ import annotations

from pathlib import Path

from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from recap.errors import RecapError
from recap.gui import common as C
from recap.workspace import Workspace


class SummaryDialog(QDialog):
    """One image: file details, program results per run, manual counts, edited masks, and plots."""

    def __init__(self, ws: Workspace, sha: str, parent=None):
        super().__init__(parent)
        info = ws.image(sha)
        im = info["image"]
        self.setWindowTitle(f"recap: {im['name']}")
        lay = QVBoxLayout(self)
        lines = [
            f"<b>{im['name']}</b>  {im['width']} x {im['height']} px, {im['channels']} channel(s), {im['dtype']}"
            + (f", {im['pixel_size']:.3f} um/px" if im["pixel_size"] else ""),
            f"<small>{im['path']}<br>SHA-256 {sha[:16]}...</small>",
        ]
        lay.addWidget(QLabel("<br>".join(lines)))
        lay.addWidget(QLabel("Program results (one row per run; every counting method)"))
        t = C.table(["run", "counting method", "segmentation", "nuclei", "range", "VRC+", "QC"])
        C.fill(t, [[r["stamp"], r.get("counting_method") or "", r["method"] or "", r["n_nuclei"],
                    f"{r['n_nuclei_low']}-{r['n_nuclei_high']}" if r["n_nuclei_low"] is not None else "-",
                    r["n_infected"], r["qc_flags"]] for r in info["results"]])  # fmt: skip
        lay.addWidget(C.fit_height(t))
        lay.addWidget(QLabel("Manual counts"))
        t = C.table(["counted by", "tool", "when", "nuclei", "VRC+"])
        C.fill(t, [[c.counted_by, c.tool, c.counted_at, c.nuclei, c.infected] for c in info["counts"]])
        lay.addWidget(C.fit_height(t))
        lay.addWidget(QLabel(f"Edited masks: {len(info['masks'])}"
                             + (f" (latest: {info['masks'][-1]['n_nuclei']} nuclei by {info['masks'][-1]['edited_by']})"
                                if info["masks"] else "")))  # fmt: skip
        method = ws.active_method()
        mine = [r for r in info["results"] if r.get("counting_method") == method]
        table = ws.abs(mine[-1]["table_path"]) if mine else None
        if table is not None and table.is_file():
            lay.addWidget(QLabel(f"Latest results of {method} (the active method)"))
            lay.addWidget(self._plots(table, info))
        self.resize(720, 600)

    @staticmethod
    def _plots(table: Path, info: dict) -> QWidget:
        import pandas as pd
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure

        df = pd.read_csv(table)
        fig = Figure(figsize=(7, 2.6), layout="constrained")
        ax1, ax2, ax3 = fig.subplots(1, 3)
        ax1.hist(df["area"], bins=30, color="#2a78d6")
        ax1.set_title("nucleus area (px)", fontsize=9)
        if "vrc_area_fraction" in df:
            ax2.hist(df["vrc_area_fraction"], bins=30, color="#1baf7a")
            ax2.set_title("VRC+ area fraction per nucleus", fontsize=9)
        else:  # (a module's method that does not measure it)
            pos = int(df["infected"].astype(bool).sum())
            ax2.bar(["VRC-", "VRC+"], [len(df) - pos, pos], color=["#2a78d6", "#eb6834"])
            ax2.set_title("nuclei by VRC call", fontsize=9)
        labels, values = ["program"], [len(df)]
        for c in info["counts"][-3:]:
            labels.append(c.counted_by or c.tool or "manual")
            values.append(c.nuclei)
        ax3.bar(labels, values, color=["#2a78d6"] + ["#eb6834"] * (len(values) - 1))
        ax3.set_title("nuclei: program vs manual", fontsize=9)
        for ax in (ax1, ax2, ax3):
            ax.tick_params(labelsize=7)
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
        return FigureCanvasQTAgg(fig)


class BatchesDialog(QDialog):
    """Staining batches: their images and settings; rename and delete."""

    def __init__(self, ws: Workspace, parent=None):
        super().__init__(parent)
        self.ws = ws
        self.setWindowTitle("recap: staining batches")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Images stained together share settings. Put images in a batch with "
                             "Set batch (select several rows first)."))  # fmt: skip
        self.t = C.table(["batch", "images", "settings", "note"])
        lay.addWidget(self.t)
        row = QHBoxLayout()
        for label, fn in (("Rename...", self.rename), ("Delete", self.delete), ("Close", self.accept)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.refresh()
        self.resize(640, 320)

    def refresh(self) -> None:
        rows = self.ws.batches()

        def settings(name: str) -> str:
            return ", ".join(f"{k.split('.', 1)[1]}={v}" for k, v in self.ws.level_settings("batch", name).items())

        C.fill(self.t, [[b["name"], b["n_images"], settings(b["name"]), b["note"]] for b in rows],
               [b["name"] for b in rows])  # fmt: skip

    def selected(self) -> str | None:
        items = self.t.selectedItems()
        return self.t.item(items[0].row(), 0).text() if items else None

    def rename(self) -> None:
        old = self.selected()
        if old is None:
            return
        new, ok = QInputDialog.getText(self, "Rename batch", "New name:", text=old)
        if ok and new.strip() and new.strip() != old:
            try:
                self.ws.rename_batch(old, new.strip())
            except RecapError as e:
                QMessageBox.warning(self, "recap", str(e))
            self.refresh()
            C.STATE.changed()

    def delete(self) -> None:
        name = self.selected()
        if (
            name
            and QMessageBox.question(
                self, "recap", f"Delete batch {name!r} and its settings? Its images stay, in no batch."
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.ws.delete_batch(name)
            self.refresh()
            C.STATE.changed()


class FijiDialog(QDialog):
    """Which Fiji counting opens, and choosing another (the same check as `recap fiji set`)."""

    def __init__(self, ws: Workspace | None, parent=None):
        super().__init__(parent)
        self.ws = ws
        self.setWindowTitle("recap: Fiji location")
        lay = QVBoxLayout(self)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        lay.addWidget(self.log)
        row = QHBoxLayout()
        choose = QPushButton("Choose Fiji folder...")
        choose.clicked.connect(self.choose)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(choose)
        row.addWidget(close)
        lay.addLayout(row)
        self.show_current()
        self.resize(560, 320)

    def show_current(self) -> None:
        from recap.fiji import NOT_FOUND_HINT, resolve_fiji

        try:
            loc = self.ws.fiji() if self.ws is not None else resolve_fiji(None)
        except RecapError as e:
            self.info.setText(f"<b>Problem:</b> {e}")
            return
        if loc.folder is None:
            self.info.setText("<b>Fiji not found.</b> " + NOT_FOUND_HINT)
        else:
            self.info.setText(f"<b>Fiji:</b> {loc.folder}<br><small>found by: {loc.source}</small>")

    def choose(self) -> None:
        from recap.fiji import set_default

        folder = QFileDialog.getExistingDirectory(self, "Fiji folder (Fiji.app)")
        if not folder:
            return
        try:
            d, results, saved = set_default(folder)
        except ValueError as e:
            return self.log.setText(str(e))
        self.log.setText("\n".join(f"[{st.upper()}] {msg}" for st, msg in results))
        if not saved and QMessageBox.question(self, "recap", "Some checks failed. Save this Fiji anyway?") \
                == QMessageBox.StandardButton.Yes:  # fmt: skip
            set_default(folder, force=True)
        self.show_current()


def make_workspace(parent, folder: Path) -> Workspace | None:
    """Open a folder as a workspace; if it has no recap.yaml yet, ask how to make one."""
    from recap.workspace import SETTINGS_NAME, Workspace, init_workspace

    folder = Path(folder)
    if (folder / SETTINGS_NAME).is_file():
        return Workspace(folder)
    m = QMessageBox(parent)
    m.setWindowTitle("recap: new workspace")
    m.setText(f"{folder.name} has no recap settings (recap.yaml) yet. Make it a workspace:")
    m.setInformativeText(
        "Copy a settings file you already use (recommended), or start from recap's defaults and check "
        "the channel numbers in Guided mode or recap.yaml."
    )
    copy = m.addButton("Copy a settings file...", QMessageBox.ButtonRole.AcceptRole)
    defaults = m.addButton("Start from defaults", QMessageBox.ButtonRole.ActionRole)
    m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
    m.exec()
    try:
        if m.clickedButton() is copy:
            path, _ = QFileDialog.getOpenFileName(
                parent, "Settings file to copy", str(folder), "Settings (*.yaml *.yml)"
            )
            return init_workspace(folder, Path(path)) if path else None
        if m.clickedButton() is defaults:
            return init_workspace(folder)
    except (RecapError, ValueError) as e:
        QMessageBox.warning(parent, "recap", f"Could not make the workspace:\n{e}")
    return None


def text_dialog(parent, title: str, text: str) -> None:
    d = QDialog(parent)
    d.setWindowTitle(title)
    lay = QVBoxLayout(d)
    t = QTextEdit()
    t.setReadOnly(True)
    t.setPlainText(text)
    lay.addWidget(t)
    d.resize(560, 360)
    d.exec()


NEW_BATCH, NO_BATCH = "\0new", "\0none"


class AddImagesDialog(QDialog):
    """Which staining batch new images belong to: an existing one, a new one, or none."""

    def __init__(self, ws: Workspace, files: list[Path], parent=None):
        super().__init__(parent)
        self.setWindowTitle("recap: add images")
        lay = QVBoxLayout(self)
        names = ", ".join(p.name for p in files[:3]) + (f" and {len(files) - 3} more" if len(files) > 3 else "")
        head = QLabel(f"<b>{len(files)} image(s)</b>: {names}<br>Which staining batch are they from?")
        head.setWordWrap(True)
        lay.addWidget(head)
        form = QFormLayout()
        self.choice = QComboBox()
        for b in ws.batches():
            self.choice.addItem(f"{b['name']}  ({b['n_images']} images)", b["name"])
        self.choice.addItem("New batch...", NEW_BATCH)
        self.choice.addItem("No batch", NO_BATCH)
        self.choice.setCurrentIndex(self.choice.findData(NEW_BATCH))
        form.addRow("Batch", self.choice)
        self.name = QLineEdit()
        self.name.setPlaceholderText("e.g. stain 2026-11-24")
        form.addRow("New batch name", self.name)
        self.note = QLineEdit()
        self.note.setPlaceholderText("optional")
        form.addRow("Note", self.note)
        lay.addLayout(form)
        self.where = QLabel()
        self.where.setWordWrap(True)
        self.where.setStyleSheet("color: gray")
        lay.addWidget(self.where)
        self.inside = all(Path(p).resolve().is_relative_to(ws.root) for p in files)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Add")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.choice.currentIndexChanged.connect(self._update)
        self.name.textChanged.connect(self._update)
        self._update()

    def batch(self) -> str | None:
        data = self.choice.currentData()
        if data == NO_BATCH:
            return None
        if data == NEW_BATCH:
            return self.name.text().strip() or None
        return data

    def _update(self, *_) -> None:
        new = self.choice.currentData() == NEW_BATCH
        self.name.setEnabled(new)
        self.note.setEnabled(new)
        from recap.layout import RAW, group

        folder = f"{RAW}/{group(self.batch()).as_posix()}"
        self.where.setText(
            f"They are in the workspace folder already: they move to {folder}/." if self.inside
            else f"Copies go to the workspace's {folder}/; your originals are not changed."
        )  # fmt: skip

    def _accept(self) -> None:
        if self.choice.currentData() == NEW_BATCH and not self.name.text().strip():
            self.name.setFocus()
            self.name.setPlaceholderText("type a name for the new batch")
            return
        self.accept()


def add_images(parent, ws: Workspace, folder: bool = False):
    """Ask for files (or a folder), then for their batch, and add them. Returns the AddResult or None."""
    from recap.workspace import image_files_in

    if folder:
        d = QFileDialog.getExistingDirectory(parent, "Folder with images (subfolders included)")
        sources = [Path(d)] if d else []
    else:
        paths, _ = QFileDialog.getOpenFileNames(parent, "Images to add", "", "TIFF images (*.tif *.tiff)")
        sources = [Path(p) for p in paths]
    if not sources:
        return None
    files = image_files_in(sources)
    if not files:
        QMessageBox.information(parent, "recap", "No .tif / .tiff images there.")
        return None
    d = AddImagesDialog(ws, files, parent)
    if d.exec() != QDialog.DialogCode.Accepted:
        return None
    try:
        return ws.add_images(files, d.batch(), note=d.note.text().strip() or None)
    except RecapError as e:
        QMessageBox.warning(parent, "recap", str(e))
        return None


def thumbnail(a, size: int = 150):
    """A channel as a small grey picture (1st-99.8th percentile stretched), for choosing channels."""
    import numpy as np
    from qtpy.QtGui import QImage, QPixmap

    step = max(1, max(a.shape) // size)
    a = np.asarray(a[::step, ::step], dtype=np.float32)
    lo, hi = np.percentile(a, (1, 99.8))
    g = np.ascontiguousarray((np.clip((a - lo) / max(hi - lo, 1e-6), 0, 1) * 255).astype(np.uint8))
    q = QImage(g.data, g.shape[1], g.shape[0], g.shape[1], QImage.Format.Format_Grayscale8)
    return QPixmap.fromImage(q.copy())


class ChannelsDialog(QDialog):
    """Which channel holds DAPI, ICP8 and the marker: for the selected images, their batches or the
    workspace. Shows every channel of the first image, so the stains can be told apart by eye.
    Same as: recap settings set input.dapi_channel=N input.vrc_channel=M --image IMAGE --reason ..."""

    LEVELS = (("image", "These images only"), ("batch", "Their staining batch(es)"), ("workspace", "Every image"))

    def __init__(self, ws: Workspace, shas: list[str], parent=None):
        from qtpy.QtWidgets import QGridLayout, QRadioButton

        from recap.io import load_channels

        super().__init__(parent)
        self.ws, self.shas = ws, shas
        names = [ws.image(s)["image"]["name"] for s in shas]
        self.setWindowTitle("recap: channels")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b>{names[0]}</b>" + (f" and {len(names) - 1} more" if len(names) > 1 else "")
                             + ": which channel is which stain?"))  # fmt: skip
        img = load_channels(ws.image_path(shas[0]))
        self.thumbs = QWidget()
        grid = QGridLayout(self.thumbs)
        for i, ch in enumerate(img):
            pic = QLabel()
            pic.setPixmap(thumbnail(ch))
            grid.addWidget(pic, 0, i)
            grid.addWidget(QLabel(f"channel {i}"), 1, i, alignment=Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.thumbs)
        cfg = ws.resolve(shas[0]).cfg.input
        form = QFormLayout()
        self.boxes = {}
        for key, label, now, none in (("dapi", "DAPI (all nuclei)", cfg.dapi_channel, False),
                                      ("vrc", "ICP8 (infection)", cfg.vrc_channel, False),
                                      ("marker", "Marker (optional)", cfg.neuron_channel, True)):  # fmt: skip
            box = QComboBox()
            if none:
                box.addItem("none", None)
            for i in range(len(img)):
                box.addItem(f"channel {i}", i)
            box.setCurrentIndex(max(box.findData(now), 0) if now is not None else 0)
            box.currentIndexChanged.connect(self._check)
            form.addRow(label, box)
            self.boxes[key] = box
        lay.addLayout(form)
        self.level_buttons = {}
        batches = ws.image_batches()
        for level, label in self.LEVELS:
            b = QRadioButton(label)
            if level == "batch" and not all(batches.get(s) for s in shas):
                b.setEnabled(False)
                b.setToolTip("Not every selected image is in a batch (Set batch...)")
            self.level_buttons[level] = b
            lay.addWidget(b)
        self.level_buttons["image"].setChecked(True)
        self.reason = QLineEdit()
        self.reason.setPlaceholderText("why (needed for these images only), e.g. exported with channels swapped")
        lay.addWidget(self.reason)
        self.note = QLabel("")
        self.note.setStyleSheet("color: #e8a33d")
        lay.addWidget(self.note)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self.said: list[str] = []
        self._check()

    def values(self) -> tuple[int, int, int | None]:
        return tuple(self.boxes[k].currentData() for k in ("dapi", "vrc", "marker"))

    def level(self) -> str:
        return next(k for k, b in self.level_buttons.items() if b.isChecked())

    def _check(self, *_) -> bool:
        d, v, m = self.values()
        ok = d != v and m not in (d, v)
        self.note.setText("" if ok else "Each stain needs its own channel.")
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(ok)
        return ok

    def _accept(self) -> None:
        level = self.level()
        if level == "image" and not self.reason.text().strip():
            self.note.setText("Say why these images differ (kept in recap.yaml for whoever reads it next).")
            return
        try:
            self.said = self.ws.set_channels(
                self.shas, level, *self.values(), reason=self.reason.text().strip() or None
            )
        except (RecapError, ValueError) as e:
            self.note.setText(str(e))
            return
        self.accept()


class DeleteDialog(QDialog):
    """Confirm deleting images: lists what goes with them (manual counts, corrected masks)."""

    def __init__(self, ws: Workspace, shas: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("recap: delete images")
        lay = QVBoxLayout(self)
        lines = []
        for s in shas:
            info = ws.image(s)
            extra = [f"{len(info['counts'])} manual count(s)"] if info["counts"] else []
            extra += [f"{len(info['masks'])} corrected mask(s)"] if info["masks"] else []
            lines.append(f"<li>{info['image']['name']}" + (f" <b>with {' and '.join(extra)}</b>" if extra else "")
                         + "</li>")  # fmt: skip
        lay.addWidget(QLabel(
            f"Delete {len(shas)} image(s) from the workspace?<ul>{''.join(lines)}</ul>"
            "The files, outputs, counts and masks are moved to <i>recap-data/deleted/</i> (with a list in "
            "deleted.json), so they can be recovered by hand. Delete that folder to free the space."
        ))  # fmt: skip
        buttons = QDialogButtonBox()
        buttons.addButton("Delete", QDialogButtonBox.ButtonRole.DestructiveRole).clicked.connect(self.accept)
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel).clicked.connect(self.reject)
        lay.addWidget(buttons)


class UninstallDialog(QDialog):
    """Uninstall recap (same as `recap uninstall`): what goes, what stays, then close the app."""

    def __init__(self, parent=None):
        from qtpy.QtWidgets import QCheckBox

        from recap import uninstall as u

        super().__init__(parent)
        self.setWindowTitle("recap: uninstall")
        lay = QVBoxLayout(self)
        self.base = u.plan()
        self.what = QLabel()
        self.what.setWordWrap(True)
        self.what.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.what)
        self.all_versions = QCheckBox("Also delete older installed versions")
        olds = u.other_versions(self.base.install) if self.base.install else []
        self.all_versions.setEnabled(bool(olds))
        self.all_versions.setToolTip("\n".join(map(str, olds)) or "No other versions are installed")
        self.settings = QCheckBox(
            "Also delete my recap settings (Fiji location, my name, recent workspaces, logs, "
            "saved sign-ins, downloaded modules)"
        )
        self.model = QCheckBox(
            "Also delete the pretrained StarDist model and the assistant's AI model (shared with other recap installs)"
        )
        for b in (self.all_versions, self.settings, self.model):
            b.toggled.connect(self._show)
            lay.addWidget(b)
        keep = QLabel("<b>Your workspaces are not touched</b>: images, counts, corrected masks, settings and "
                      "trained models stay in their folders.")  # fmt: skip
        keep.setWordWrap(True)
        lay.addWidget(keep)
        self.buttons = QDialogButtonBox()
        self.go = self.buttons.addButton("Uninstall and close recap", QDialogButtonBox.ButtonRole.DestructiveRole)
        self.go.clicked.connect(self.accept)
        self.buttons.addButton(QDialogButtonBox.StandardButton.Cancel).clicked.connect(self.reject)
        lay.addWidget(self.buttons)
        self._show()

    def plan(self):
        from recap import uninstall as u

        return u.plan(self.all_versions.isChecked(), self.settings.isChecked(), self.model.isChecked())

    def _show(self, *_) -> None:
        p = self.plan()
        lines = "".join(f"<li>{line}</li>" for line in p.lines()) or "<li>nothing</li>"
        note = ("" if p.install else "<p>recap runs from a source folder here (pixi): only its icons are removed; "
                "delete the folder yourself to remove recap.</p>")  # fmt: skip
        self.what.setText(f"This removes:<ul>{lines}</ul>{note}"
                          + ("<p>The program's folder is deleted a moment after recap closes.</p>" if p.install
                             else ""))  # fmt: skip
        self.go.setEnabled(bool(p.lines()))
        self.go.setText("Uninstall and close recap" if p.install else "Remove")
