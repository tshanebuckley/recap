"""The Raw image and Masks tabs: every channel of the image file, each with its own colour and
brightness range, whatever the settings call them.

    Raw image   threshold a channel, or a merge of channels, by Otsu's method (or Li, triangle) and
                split touching objects by watershed: recap's classical method on any channel
                (explore.py; `recap threshold` in a terminal). Nothing is saved.
    Masks       the image's mask (the corrected one if any, else the active method's latest run)
                over the channels, with the VRC call that belongs to it: VRC+ and VRC- nuclei on
                or off, as outlines over the whole image or with only the nuclei (and what is
                inside them) visible.

A page works on a napari viewer: the window's (its layers are named "raw: ..." / "masks: ..." and
shown only in its tab) or its own, in a separate window (ChannelWindow, "Open in new window").
"""

from __future__ import annotations

import numpy as np
from qtpy.QtCore import QPointF, QRectF, Qt
from qtpy.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from qtpy.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from recap.errors import RecapError
from recap.gui import common as C

COLOURMAPS = ("gray", "blue", "green", "red", "magenta", "cyan", "yellow")
VRC_POS, VRC_NEG, NEW, EXCLUDED, OBJECTS = "magenta", "cyan", "yellow", "gray", "yellow"
PAGES = {"raw": "raw: ", "masks": "masks: "}  # tab -> its layers' name prefix in the window's viewer


# ---- shared bits: lock icon, outline colours, legends ------------------------------------------------
def lock_icon(locked: bool, size: int = 20) -> QIcon:
    """A padlock, closed or open (drawn, so it looks the same on every system)."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    colour = QColor("#e8a33d") if locked else QColor("#bbbbbb")
    p.setPen(QPen(colour, size / 10))
    w = size * 0.5
    x0 = (size - w) / 2 + (0 if locked else size * 0.12)
    p.drawArc(QRectF(x0, size * 0.08, w, size * 0.6), 0, 180 * 16)  # the shackle
    p.drawLine(QPointF(x0, size * 0.38), QPointF(x0, size * 0.48))
    if locked:
        p.drawLine(QPointF(x0 + w, size * 0.38), QPointF(x0 + w, size * 0.48))
    p.setBrush(colour)
    p.drawRoundedRect(QRectF(size * 0.18, size * 0.45, size * 0.64, size * 0.47), 2, 2)  # the body
    p.end()
    return QIcon(pix)


def lock_button(on_toggle) -> QToolButton:
    b = QToolButton()
    b.setCheckable(True)
    b.setAutoRaise(True)
    b.setIcon(lock_icon(False))
    b.setToolTip("Lock the view: no panning or zooming (clicks still count and draw)")

    def toggled(on: bool) -> None:
        b.setIcon(lock_icon(on))
        b.setToolTip("View locked: click to pan and zoom again" if on else
                     "Lock the view: no panning or zooming (clicks still count and draw)")  # fmt: skip
        on_toggle(on)

    b.toggled.connect(toggled)
    return b


def width_box(on_change, value: int = 1) -> QSpinBox:
    box = QSpinBox()
    box.setRange(1, 8)
    box.setValue(value)
    box.setPrefix("outline ")
    box.setSuffix(" px")
    box.setToolTip("Width of every nucleus outline")
    box.valueChanged.connect(on_change)
    box.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    box.setMinimumWidth(box.sizeHint().width())  # (a crowded Show bar must not cut "px")
    return box


def colour_by_class(layer, pos_ids, neg_ids) -> None:
    """Outlines coloured by the infection call: VRC+ magenta, VRC- cyan, anything else (a nucleus
    drawn or split since) yellow."""
    from napari.utils.colormaps import DirectLabelColormap

    colours = {None: NEW, 0: "transparent"}
    colours.update({int(i): VRC_NEG for i in neg_ids})
    colours.update({int(i): VRC_POS for i in pos_ids})
    layer.colormap = DirectLabelColormap(color_dict=colours)
    if isinstance(getattr(layer, "metadata", None), dict):
        layer.metadata["classified"] = True


def one_colour(layer, colour: str) -> None:
    from napari.utils.colormaps import DirectLabelColormap

    layer.colormap = DirectLabelColormap(color_dict={None: colour, 0: "transparent"})


def swatch(colour: str, text: str, kind: str = "line") -> str:
    mark = "●" if kind == "point" else "▬"
    return f"<span style='color:{colour}'>{mark}</span> {text}"


# ---- the page -------------------------------------------------------------------------------------
class ChannelPage(QWidget):
    """Raw image (kind "raw") or Masks (kind "masks") for the image open in the window."""

    def __init__(self, viewer, kind: str, prefix: str | None = None, on_new_window=None):
        super().__init__()
        self.viewer, self.kind = viewer, kind
        self.prefix = PAGES[kind] if prefix is None else prefix
        self.sha: str | None = None
        self.img: np.ndarray | None = None
        self.active = prefix == ""  # in its own window: always shown
        self.loaded_for: str | None = None
        self.cfg = None
        self.width = 1
        lay = QVBoxLayout(self)
        intro = QLabel(
            "Every channel of the image file. Threshold one channel, or a merge of channels, to see "
            "what a simple method finds. Nothing is saved."
            if kind == "raw" else
            "The image's mask over its channels: the corrected mask if there is one, else the latest "
            "run of the method chosen in the top bar. VRC+ and VRC- are that run's call; on a corrected "
            "mask, the nuclei marked by hand, and recap's call for the rest."
        )  # fmt: skip
        intro.setWordWrap(True)
        lay.addWidget(intro)
        if on_new_window is not None:
            b = QPushButton("Open in new window")
            b.setToolTip("This view in a window of its own (e.g. on a second screen); it follows the open image")
            b.clicked.connect(on_new_window)
            lay.addWidget(b)
        self.grid_box = QGroupBox("Channels")
        self.grid = QGridLayout(self.grid_box)
        lay.addWidget(self.grid_box)
        self.rows: list[dict] = []
        self.note = QLabel("")
        self.note.setWordWrap(True)
        if kind == "raw":
            lay.addWidget(self._analysis_box())
        else:
            lay.addWidget(self._masks_box())
        lay.addWidget(self.note)
        lay.addStretch()

    # ---- layers --------------------------------------------------------------------------------
    def name(self, s: str) -> str:
        return self.prefix + s

    def my_layers(self):
        return (
            [ly for ly in self.viewer.layers if ly.name.startswith(self.prefix)]
            if self.prefix
            else list(self.viewer.layers)
        )

    def _layer(self, name: str):
        n = self.name(name)
        return self.viewer.layers[n] if n in self.viewer.layers else None

    def show(self, on: bool) -> None:
        """The tab became current (True) or not: load the image if needed; show or hide its layers."""
        self.active = on
        if on and self.sha != self.loaded_for:
            self.load()
        self._visibility()

    def image_opened(self, sha: str | None) -> None:
        self.sha = sha
        if self.active:
            self.load()
        else:  # (loaded when the tab is shown: no time or memory spent on tabs not used)
            for ly in self.my_layers():
                self.viewer.layers.remove(ly)
            self.loaded_for = None

    def load(self) -> None:
        from recap.io import load_channels

        for ly in self.my_layers():
            self.viewer.layers.remove(ly)
        self.loaded_for, self.img, self.cfg = self.sha, None, None
        self._clear_rows()
        ws = C.STATE.workspace
        if self.sha is None or ws is None:
            self.note.setText("Open an image first.")
            return
        try:
            self.img = load_channels(ws.image_path(self.sha))
        except (RecapError, ValueError, OSError) as e:
            self.note.setText(str(e))
            return
        try:
            self.cfg = ws.resolve(self.sha).cfg
        except (RecapError, ValueError):
            self.cfg = None
        self._fill_rows()
        if self.kind == "raw":
            self._fill_analysis()
        else:
            self._load_mask()
        self._visibility()

    def _roles(self) -> dict[int, str]:
        if self.cfg is None:
            return {}
        inp = self.cfg.input
        roles = {inp.dapi_channel: "DAPI", inp.vrc_channel: "ICP8"}
        if inp.neuron_channel is not None:
            roles[inp.neuron_channel] = "marker"
        return {k: v for k, v in roles.items() if 0 <= k < len(self.img)}

    def _clear_rows(self) -> None:
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self.rows = []

    def _fill_rows(self) -> None:
        from superqt import QDoubleRangeSlider

        roles = self._roles()
        default = {"DAPI": "blue", "ICP8": "green", "marker": "red"}
        spare = iter(c for c in ("gray", "magenta", "cyan", "yellow", "red") if c not in default.values())
        for i, ch in enumerate(self.img):
            role = roles.get(i)
            colour = default.get(role) or next(spare, "gray")
            lo, hi = (float(v) for v in np.percentile(ch, (0.5, 99.8)))
            dmin, dmax = float(ch.min()), float(ch.max())
            hi = hi if hi > lo else (dmax if dmax > lo else lo + 1)
            layer = self.viewer.add_image(ch, name=self.name(f"ch {i}" + (f" ({role})" if role else "")),
                                          colormap=colour, blending="additive", contrast_limits=(lo, hi))  # fmt: skip
            layer.contrast_limits_range = (min(dmin, lo), max(dmax, hi))
            on = QCheckBox(f"ch {i}" + (f" {role}" if role else ""))
            on.setChecked(True)
            on.toggled.connect(lambda *_: self._visibility())
            cmap = QComboBox()
            cmap.addItems(COLOURMAPS)
            cmap.setCurrentText(colour)
            cmap.currentTextChanged.connect(lambda c, ly=layer: setattr(ly, "colormap", c))
            bright = QDoubleRangeSlider(Qt.Orientation.Horizontal)
            bright.setRange(*layer.contrast_limits_range)
            bright.setValue((lo, hi))
            bright.setToolTip("Brightness: drag the ends (pixels below the left end are black, above the right "
                              "end full colour)")  # fmt: skip
            bright.valueChanged.connect(lambda v, ly=layer: setattr(ly, "contrast_limits", tuple(v)) if v[1] > v[0]
                                        else None)  # fmt: skip
            auto = QPushButton("auto")
            auto.setToolTip("Back to the 0.5th-99.8th percentile of the channel")
            auto.clicked.connect(lambda _=False, b=bright, v=(lo, hi): b.setValue(v))
            self.grid.addWidget(on, i, 0)
            self.grid.addWidget(cmap, i, 1)
            self.grid.addWidget(bright, i, 2)
            self.grid.addWidget(auto, i, 3)
            self.grid.setColumnStretch(2, 1)
            self.rows.append({"on": on, "colour": cmap, "bright": bright, "layer": layer})

    def _visibility(self) -> None:
        for r in self.rows:
            r["layer"].visible = self.active and r["on"].isChecked()
        if self.kind == "raw":
            for name, box in (("merged", self.show_merged), ("objects", self.show_objects)):
                ly = self._layer(name)
                if ly is not None:
                    ly.visible = self.active and box.isChecked()
        else:
            self._mask_visibility()

    def set_outline_width(self, w: int) -> None:
        self.width = w
        for ly in self.my_layers():
            if ly.__class__.__name__ == "Labels" and ly.contour > 0:
                ly.contour = w

    # ---- Raw image: thresholding ----------------------------------------------------------------
    def _analysis_box(self) -> QGroupBox:
        box = QGroupBox("Threshold and watershed")
        form = QFormLayout(box)
        self.source = QComboBox()
        self.source.setToolTip("A channel, or the brightest of several channels at each pixel")
        self.source.currentIndexChanged.connect(self._source_changed)
        form.addRow("Find objects in", self.source)
        self.merge_box = QWidget()
        m = QFormLayout(self.merge_box)
        m.setContentsMargins(0, 0, 0, 0)
        self.merge_row = QHBoxLayout()
        m.addRow("Merge", self.merge_row)
        self.merge_checks: list[QCheckBox] = []
        self.weighted = QComboBox()
        self.weighted.setToolTip("This channel is multiplied by the weight before merging "
                                 "(recap's recovery step: ICP8, the setting normalization.vrc_weight)")  # fmt: skip
        m.addRow("Weight on", self.weighted)
        self.weight = QDoubleSpinBox()
        self.weight.setRange(0.1, 10)
        self.weight.setSingleStep(0.1)
        self.weight.setValue(1.0)
        m.addRow("Weight", self.weight)
        self.show_merged = QCheckBox("show the merged channel")
        self.show_merged.toggled.connect(self._show_merged)
        m.addRow(self.show_merged)
        form.addRow(self.merge_box)
        self.method = QComboBox()
        self.method.addItems(["otsu", "li", "triangle"])
        self.method.setToolTip("How the threshold is chosen from the pixel values (Otsu: the split that best "
                               "separates two groups of pixels)")  # fmt: skip
        form.addRow("Threshold", self.method)
        self.diameter = QDoubleSpinBox()
        self.diameter.setRange(2, 500)
        self.diameter.setValue(40)
        self.diameter.setSuffix(" px")
        self.diameter.setToolTip("Typical object size: sets the smallest object (a disk of half this diameter) "
                                 "and how readily the watershed splits")  # fmt: skip
        form.addRow("Diameter", self.diameter)
        self.sigma = QDoubleSpinBox()
        self.sigma.setRange(0, 20)
        self.sigma.setValue(2.0)
        self.sigma.setSuffix(" px")
        self.sigma.setToolTip("Smoothing before thresholding")
        form.addRow("Smoothing", self.sigma)
        self.split = QCheckBox("split touching objects (watershed)")
        self.split.setChecked(True)
        form.addRow(self.split)
        run = QPushButton("Find objects")
        run.clicked.connect(self.run_threshold)
        form.addRow(run)
        self.result = QLabel("")
        self.result.setWordWrap(True)
        form.addRow(self.result)
        self.show_objects = QCheckBox("show the objects (yellow outlines)")
        self.show_objects.setChecked(True)
        self.show_objects.toggled.connect(lambda *_: self._visibility())
        form.addRow(self.show_objects)
        return box

    def _fill_analysis(self) -> None:
        roles = self._roles()
        self.source.blockSignals(True)
        self.source.clear()
        for i in range(len(self.img)):
            self.source.addItem(f"channel {i}" + (f" ({roles[i]})" if i in roles else ""), i)
        self.source.addItem("a merge of channels", "merge")
        self.source.blockSignals(False)
        for c in self.merge_checks:
            c.deleteLater()
        self.merge_checks = []
        self.weighted.clear()
        self.weighted.addItem("none", None)
        rec = {k for k, v in roles.items() if v in ("DAPI", "ICP8")}
        for i in range(len(self.img)):
            c = QCheckBox(str(i))
            c.setChecked(i in rec if rec else True)
            self.merge_row.addWidget(c)
            self.merge_checks.append(c)
            self.weighted.addItem(f"channel {i}" + (f" ({roles[i]})" if i in roles else ""), i)
        if self.cfg is not None:  # start from the recovery step: DAPI and ICP8, the weight on ICP8
            self.weighted.setCurrentIndex(max(self.weighted.findData(self.cfg.input.vrc_channel), 0))
            self.weight.setValue(self.cfg.normalization.vrc_weight)
            self.diameter.setValue(self.cfg.segmentation.diameter)
            self.sigma.setValue(self.cfg.segmentation.sigma)
            self.method.setCurrentText(self.cfg.segmentation.threshold_method)
            self.source.setCurrentIndex(max(self.source.findData(self.cfg.input.dapi_channel), 0))
        self.result.setText("")
        self._source_changed()

    def _source_changed(self, *_) -> None:
        self.merge_box.setVisible(self.source.currentData() == "merge")

    def merged(self) -> np.ndarray:
        from recap.explore import merge

        chans = [i for i, c in enumerate(self.merge_checks) if c.isChecked()]
        return merge(self.img, chans, self.weighted.currentData(), self.weight.value())

    def _show_merged(self, on: bool) -> None:
        if on and self.img is not None:
            try:
                data = self.merged()
            except RecapError as e:
                self.result.setText(str(e))
                return
            ly = self._layer("merged")
            if ly is None:
                self.viewer.add_image(data, name=self.name("merged"), colormap="gray", blending="additive",
                                      contrast_limits=(0, max(float(data.max()), 1e-6)))  # fmt: skip
            else:
                ly.data = data
        self._visibility()

    def run_threshold(self) -> None:
        from recap.config import SegmentationConfig
        from recap.explore import threshold

        if self.img is None:
            return
        src = self.source.currentData()
        try:
            if src == "merge":
                a, stretched = self.merged(), True
                if self.show_merged.isChecked():
                    self._show_merged(True)
            else:
                a, stretched = self.img[src], False
            seg = SegmentationConfig(diameter=self.diameter.value(), sigma=self.sigma.value(),
                                     threshold_method=self.method.currentText())  # fmt: skip
            res = threshold(a, seg, split=self.split.isChecked(), stretched=stretched)
        except (RecapError, ValueError) as e:
            self.result.setText(str(e))
            return
        ly = self._layer("objects")
        if ly is None:
            ly = self.viewer.add_labels(res.labels, name=self.name("objects"), opacity=0.9)
            one_colour(ly, OBJECTS)
            ly.contour = self.width
        else:
            ly.data = res.labels
        what = self.source.currentText()
        self.result.setText(
            f"<b>{res.n} objects</b> in {what}; {self.method.currentText()} threshold {res.threshold:.3f} "
            f"(0 = darkest, 1 = brightest stretched value); smallest kept {res.seg.min_area} px"
            + (f"; watershed seed height {res.seg.h:g}" if self.split.isChecked() else "")
        )
        self.show_objects.setChecked(True)
        self._visibility()

    # ---- Masks ---------------------------------------------------------------------------------
    def _masks_box(self) -> QGroupBox:
        box = QGroupBox("Mask")
        lay = QVBoxLayout(box)
        self.mask_src = QLabel("")
        self.mask_src.setWordWrap(True)
        lay.addWidget(self.mask_src)
        self.pos_box = QCheckBox("VRC+ nuclei (magenta)")
        self.neg_box = QCheckBox("VRC- nuclei (cyan)")
        for b in (self.pos_box, self.neg_box):
            b.setChecked(True)
            b.toggled.connect(lambda *_: self._mask_visibility())
            lay.addWidget(b)
        self.style_group = QButtonGroup(self)
        self.outlines_btn = QRadioButton("Outlines over the whole image")
        self.content_btn = QRadioButton("Only the nuclei and what is inside them")
        self.outlines_btn.setChecked(True)
        for k, b in enumerate((self.outlines_btn, self.content_btn)):
            self.style_group.addButton(b, k)
            lay.addWidget(b)
        self.style_group.idClicked.connect(lambda *_: self._mask_visibility())
        self.counts = QLabel("")
        lay.addWidget(self.counts)
        return box

    def _load_mask(self) -> None:
        from recap.corrected import classes, mask_and_table
        from recap.explore import classify

        ws = C.STATE.workspace
        self.pos = self.neg = None
        try:
            labels, table, source, marks = mask_and_table(ws, self.sha, self.img, self.cfg)
        except (RecapError, ValueError) as e:
            labels, table, source, marks = None, None, "", {}
            self.counts.setText(str(e))
        if labels is None:
            self.mask_src.setText("No mask yet: run the image first (Images tab > Run selected).")
            self.counts.setText("")
            return
        if source.startswith("corrected"):
            who = source.rsplit("(", 1)[-1].rstrip(")")
            extra = f"; {len(marks)} nuclei marked VRC+/VRC- by hand" if marks else ""
            self.mask_src.setText(f"Corrected mask by <b>{who}</b> ({source.split(' (')[0]}{extra})")
        elif source.startswith("hsv1-nuclei "):
            self.mask_src.setText(f"recap's mask ({source.removeprefix('hsv1-nuclei ')})")
        else:
            method, _, run = source.partition(" ")
            self.mask_src.setText(f"The mask of <b>{method}</b> ({run})")
        if table is not None and "infected" in table:
            self.pos, self.neg = classes(labels, table)  # (the VRC call that belongs to this mask)
        elif self.cfg is None:
            self.counts.setText("VRC+ / VRC- unknown: this image's settings are not valid.")
            self.pos, self.neg = np.zeros_like(labels), labels
        else:
            try:
                self.pos, self.neg = classify(labels, self.img, self.cfg)
            except (RecapError, ValueError) as e:
                self.counts.setText(str(e))
                self.pos, self.neg = np.zeros_like(labels), labels
        n_pos, n_neg = (len(np.unique(a[a > 0])) for a in (self.pos, self.neg))
        if self.cfg is not None:
            self.counts.setText(f"{n_pos + n_neg} nuclei: {n_pos} VRC+, {n_neg} VRC-")
        for name, data, colour in (("VRC+", self.pos, VRC_POS), ("VRC-", self.neg, VRC_NEG)):
            ly = self.viewer.add_labels(data, name=self.name(name), opacity=1.0)
            one_colour(ly, colour)
            ly.contour = self.width
        self.viewer.add_image(np.zeros((*labels.shape, 4), np.uint8), name=self.name("outside the nuclei"),
                              rgb=True, blending="translucent", visible=False)  # fmt: skip
        self._order()

    def _order(self) -> None:
        """Black-out layer above the channels, the outlines above it."""
        layers = self.viewer.layers
        for name in ("outside the nuclei", "VRC+", "VRC-"):
            ly = self._layer(name)
            if ly is not None:
                layers.move(layers.index(ly), len(layers))

    def _mask_visibility(self) -> None:
        pos, neg, out = self._layer("VRC+"), self._layer("VRC-"), self._layer("outside the nuclei")
        if pos is None:
            return
        pos.visible = self.active and self.pos_box.isChecked()
        neg.visible = self.active and self.neg_box.isChecked()
        content = self.content_btn.isChecked()
        if out is not None:
            keep = np.zeros(self.pos.shape, bool)
            if self.pos_box.isChecked():
                keep |= self.pos > 0
            if self.neg_box.isChecked():
                keep |= self.neg > 0
            rgba = np.zeros((*keep.shape, 4), np.uint8)
            rgba[..., 3] = np.where(keep, 0, 255)
            out.data = rgba
            out.visible = self.active and content


# ---- in a window of its own -------------------------------------------------------------------------
class ChannelWindow(QWidget):
    """A Raw image or Masks page with its own canvas, following the image open in the main window."""

    TITLES = {"raw": "raw image", "masks": "masks"}

    def __init__(self, kind: str, canvas_factory=None, parent=None):
        from napari.components import ViewerModel

        super().__init__(parent, Qt.WindowType.Window)
        self.kind = kind
        self.viewer = ViewerModel(title=f"recap: {self.TITLES[kind]}")
        self.page = ChannelPage(self.viewer, kind, prefix="")
        self.page.active = True
        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        bar = QHBoxLayout()
        self.lock = lock_button(self.set_locked)
        bar.addWidget(self.lock)
        self.width_spin = width_box(self.page.set_outline_width)
        bar.addWidget(self.width_spin)
        bar.addStretch()
        left.addLayout(bar)
        self.canvas = canvas_factory(self.viewer) if canvas_factory is not None else None
        if self.canvas is not None:
            left.addWidget(self.canvas, 1)
        lay.addLayout(left, 3)
        from recap.gui.window import scrolling

        side = scrolling(self.page)
        side.setMinimumWidth(360)
        lay.addWidget(side, 1)
        C.STATE.on_open.append(self.image_opened)
        self.image_opened(C.STATE.sha)
        self.resize(1200, 800)

    def image_opened(self, sha: str | None) -> None:
        name = ""
        if sha and C.STATE.workspace is not None:
            try:
                name = " · " + C.STATE.workspace.image(sha)["image"]["name"]
            except RecapError:
                pass
        self.setWindowTitle(f"recap: {self.TITLES[self.kind]}{name}")
        self.page.sha = sha
        self.page.load()

    def set_locked(self, on: bool) -> None:
        from recap.gui.window import camera

        cam = camera(self.viewer)
        cam.mouse_pan = cam.mouse_zoom = not on

    def closeEvent(self, event):  # noqa: N802 (Qt name)
        if self.image_opened in C.STATE.on_open:
            C.STATE.on_open.remove(self.image_opened)
        self.viewer.layers.clear()
        super().closeEvent(event)


def canvas_for(viewer):
    """napari's canvas for a viewer (needs OpenGL; None in tests)."""
    from napari.qt import QtViewer

    qt = QtViewer(viewer, show_welcome_screen=False)
    w = qt.canvas.native
    w._recap_qt_viewer = qt  # keep it alive with the widget
    return w
