"""recap's own window: napari's image canvas without napari's menus, layer list or layer controls,
and one side panel with six tabs.

    Images        the workspace, its images, running recap, batches, adding images (main_panel.py)
    Raw image     every channel, its colour and brightness; thresholding and watershed (channelview.py)
    Masks         the mask over the channels: VRC+ / VRC- on or off, outlines or the nuclei only
    Count         click = VRC-, Shift+click = VRC+, right-click = remove; totals, undo, save
    Fix outlines  draw a missed nucleus, delete, split with a line, merge two; undo, save
    Settings      Guided mode: the image's settings with a live preview (guided.py)

Each tab shows only its own layers. Under the image: the Show bar (stains, brightness, the lock that
stops panning and zooming, the outline width) and a legend of the current tab's colours.
What the tabs do to the data is in editing.py and explore.py (no Qt).
`recap gui --napari` opens the full napari with recap's panels instead.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from qtpy.QtCore import Qt, QTimer
from qtpy.QtGui import QKeySequence, QShortcut
from qtpy.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from recap.errors import RecapError
from recap.gui import common as C
from recap.gui.channelview import (
    EXCLUDED,
    NEW,
    OBJECTS,
    PAGES,
    VRC_NEG,
    VRC_POS,
    ChannelPage,
    lock_button,
    swatch,
    width_box,
)
from recap.gui.editing import CountEdit, OutlineEdit
from recap.gui.guided import PREVIEW_LAYERS, GuidedPage
from recap.gui.main_panel import RecapPanel

TITLE = "recap"
EXTRAS = {  # layers without a layer list: a checkbox each, shown only in these tabs
    "excluded nuclei": ("images", "outlines"),
    "recovered (DAPI + ICP8)": ("settings",),
    "preview: excluded": ("settings",),
}
TABS = ("images", "raw", "masks", "count", "outlines", "settings")
TAB_LABELS = ("Images", "Raw image", "Masks", "Count", "Fix outlines", "Settings")
COUNT_LAYER = "count"
DRAW_LAYER = "drawing"
MARK_LAYER = "VRC marks"  # (Fix outlines: a person's VRC+ / VRC- marks)
COLOURS = {0: "deepskyblue", 1: "orange"}  # VRC-, VRC+
HELP = {
    "images": "Double-click an image to open it.   Zoom: scroll · Pan: drag",
    "raw": "Every channel of the file · Zoom: scroll · Pan: drag",
    "masks": "The saved mask over the channels · Zoom: scroll · Pan: drag",
    "count": "Click = VRC- · Shift+click = VRC+ · Right-click = remove · Ctrl+Z = undo · Zoom: scroll · Pan: drag",
    "outlines": "Choose a tool on the right · Ctrl+Z = undo · Zoom: scroll · Pan: drag (except while drawing)",
    "settings": "Change a setting and the outlines update · VRC+ magenta, VRC- cyan · Zoom: scroll · Pan: drag",
}


def _is_mask(name: str) -> bool:
    return name.startswith("nuclei")


def _is_edited(name: str) -> bool:
    """The mask layer shows a corrected mask (not the method's own)."""
    return "edited" in name or "corrected" in name


def _page_layer(name: str) -> bool:
    return name.startswith(tuple(PAGES.values()))


def _mods(event) -> set[str]:
    return {str(getattr(m, "name", m)).lower() for m in (event.modifiers or ())}


def sideways(widget: QWidget) -> QScrollArea:
    """A one-row strip (top bar, Show bar) that scrolls sideways when the window is narrower."""
    bar = QScrollArea()
    bar.setWidget(widget)
    bar.setWidgetResizable(True)
    bar.setFrameShape(QScrollArea.Shape.NoFrame)
    bar.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    bar.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    bar.setFixedHeight(widget.sizeHint().height() + bar.horizontalScrollBar().sizeHint().height() + 6)
    return bar


def scrolling(page: QWidget) -> QScrollArea:
    """A tab page that scrolls (sideways or down) when the side panel is smaller than the page."""
    area = QScrollArea()
    area.setWidget(page)
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    return area


# =============================================================================================
class CountTab(QWidget):
    """Counting by clicking on the image."""

    def __init__(self, win: RecapWindow):
        super().__init__()
        self.win = win
        self.edit = CountEdit()
        lay = QVBoxLayout(self)
        how = QLabel(
            "<b>Click</b> a nucleus: VRC- (<span style='color:deepskyblue'>blue</span>)<br>"
            "<b>Shift+click</b>: VRC+ (<span style='color:orange'>orange</span>)<br>"
            "<b>Right-click</b> a point: remove it<br>"
            "recap's outlines are hidden while you count."
        )
        how.setWordWrap(True)
        lay.addWidget(how)
        self.totals = QLabel()
        self.totals.setStyleSheet("font-size: 15px")
        lay.addWidget(self.totals)
        self.name = QLabel()
        lay.addWidget(self.name)
        row = QHBoxLayout()
        for label, fn in (("Undo", self.undo), ("Clear", self.clear), ("Save count", self.save)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.resume = QPushButton("Continue my last count")
        self.resume.clicked.connect(self.continue_last)
        self.resume.hide()
        lay.addWidget(self.resume)
        fiji = QPushButton("Count this image in Fiji instead")
        fiji.setToolTip("Opens the image in Fiji with the Multi-point tool (counter 0 = VRC-, 1 = VRC+); "
                        "the count is imported when you press Done counting there")  # fmt: skip
        fiji.clicked.connect(lambda: self.win.images.count_in_fiji(C.STATE.sha))
        lay.addWidget(fiji)
        lay.addStretch()
        self.saved_points: list = []
        self.show_totals()

    @property
    def viewer(self):
        return self.win.viewer

    def image_opened(self, sha: str) -> None:
        from recap.counts import default_counter_name

        self.edit = CountEdit()
        self.saved_points = []
        counts = C.STATE.workspace.counts(sha) if sha else []  # (None: the open image was deleted)
        mine = [c for c in counts if c.counted_by == default_counter_name() and c.points]
        self._last = mine[-1] if mine else None
        self.resume.setVisible(self._last is not None)
        if self._last is not None:
            self.resume.setText(f"Continue my last count ({self._last.nuclei} points, {self._last.counted_at[:10]})")
        self.name.setText(f"Counting as <b>{default_counter_name()}</b> (change: Images > More > Your name)")
        self.redraw()

    def unsaved(self) -> bool:
        return self.edit.points != self.saved_points

    def click(self, y: float, x: float, shift: bool = False, right: bool = False) -> None:
        if C.STATE.sha is None:
            return
        if right:
            radius = 12 / max(getattr(camera(self.viewer), "zoom", 1.0), 0.05)  # about 12 screen pixels
            if not self.edit.remove_near(y, x, max(radius, 3)):
                return self.win.say("No point there to remove.")
        else:
            self.edit.add(y, x, 1 if shift else 0)
        self.redraw()

    def undo(self) -> None:
        if self.edit.undo():
            self.redraw()

    def clear(self) -> None:
        if self.edit.points and QMessageBox.question(self, "recap", "Remove all points of this count?") \
                == QMessageBox.StandardButton.Yes:  # fmt: skip
            self.edit.add(0, 0, 0)  # (so Undo brings them back)
            self.edit.points = []
            self.redraw()

    def discard(self) -> None:
        """Back to the saved points (none if this image's count was not saved here)."""
        self.edit = CountEdit(list(self.saved_points))
        self.redraw()

    def continue_last(self) -> None:
        if self._last is not None:
            self.edit = CountEdit([(y, x, c) for x, y, c in self._last.points])
            self.saved_points = list(self.edit.points)
            self.resume.hide()
            self.redraw()

    def save(self) -> bool:
        """Save the count; False if nothing was saved."""
        from recap.counting import save_count

        if C.STATE.sha is None or not self.edit.points:
            self.win.say("Nothing to save: click the nuclei first.")
            return False
        name = C.counter_name(self)
        if name is None:
            return False
        mc = save_count(C.STATE.workspace, C.STATE.sha, self.edit.for_saving(), name, "recap")
        self.saved_points = list(self.edit.points)
        C.STATE.changed()
        self.win.say(f"Count saved: {mc.nuclei} nuclei, {mc.infected} VRC+, by {mc.counted_by}.")
        return True

    def show_totals(self) -> None:
        neg, pos = self.edit.totals
        self.totals.setText(f"<span style='color:deepskyblue'>VRC- {neg}</span> &nbsp; "
                            f"<span style='color:orange'>VRC+ {pos}</span> &nbsp; total {neg + pos}")  # fmt: skip

    def redraw(self) -> None:
        pts = self.edit.points
        data = np.array([(y, x) for y, x, _ in pts]) if pts else np.empty((0, 2))
        colours = [COLOURS[c] for *_, c in pts]
        if COUNT_LAYER in self.viewer.layers:
            layer = self.viewer.layers[COUNT_LAYER]
            layer.data = data
        else:
            layer = self.viewer.add_points(data, name=COUNT_LAYER, size=9, border_width=0)
            layer.mode = "pan_zoom"  # clicks are ours, not napari's
        if len(colours):
            layer.face_color = colours
        self.show_totals()


# =============================================================================================
class OutlinesTab(QWidget):
    """Correcting recap's outlines one nucleus at a time."""

    TOOLS = {
        "draw": ("Draw new", "Drag around a nucleus recap missed; it is filled when you let go."),
        "delete": ("Delete", "Click an object that is not a nucleus (debris, a fragment)."),
        "split": ("Split", "Drag a line across two nuclei that were joined."),
        "merge": ("Merge", "Click one piece, then the other piece of the same nucleus."),
        "vrc": (
            "VRC+ / VRC-",
            "Click a nucleus to mark it VRC+, Shift+click to mark it VRC-, right-click to clear your mark "
            "(then recap's call counts). Marked nuclei show a dot: orange VRC+, blue VRC-.",
        ),
    }

    def __init__(self, win: RecapWindow):
        super().__init__()
        self.win = win
        self.edit: OutlineEdit | None = None
        self.saved_labels: np.ndarray | None = None  # the mask as last saved (Discard goes back to it)
        self.tool = "draw"
        self._first: int | None = None
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.group = QButtonGroup(self)
        self.buttons = {}
        for k, (tool, (label, tip)) in enumerate(self.TOOLS.items()):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setToolTip(tip)
            self.group.addButton(b, k)
            self.buttons[tool] = b
            row.addWidget(b)
        self.buttons["draw"].setChecked(True)
        self.group.idClicked.connect(lambda k: self.set_tool(list(self.TOOLS)[k]))
        lay.addLayout(row)
        self.how = QLabel()
        self.how.setWordWrap(True)
        lay.addWidget(self.how)
        self.state = QLabel()
        lay.addWidget(self.state)
        row = QHBoxLayout()
        undo = QPushButton("Undo")
        undo.clicked.connect(self.undo)
        save = QPushButton("Save corrected mask")
        save.setToolTip("Corrected masks are the reference for tuning and training")
        save.clicked.connect(self.save)
        row.addWidget(undo)
        row.addWidget(save)
        lay.addLayout(row)
        tip = QLabel("Correct the whole image, not only the obvious mistakes: anything left wrong teaches "
                     "tuning and training the wrong thing.")  # fmt: skip
        tip.setWordWrap(True)
        tip.setStyleSheet("color: gray")
        lay.addWidget(tip)
        lay.addStretch()
        self.set_tool("draw")

    @property
    def viewer(self):
        return self.win.viewer

    def mask_layer(self):
        return next((ly for ly in self.viewer.layers if _is_mask(ly.name)), None)

    def image_opened(self, sha: str) -> None:
        layer = self.mask_layer()
        self.saved_labels = np.array(layer.data, copy=True) if layer is not None else None
        try:
            info = C.STATE.workspace.corrected_mask(sha) if C.STATE.workspace is not None and sha else None
        except RecapError:  # (an image that was just deleted)
            info = None
        self.saved_marks = dict(info["vrc"]) if info and layer is not None and _is_edited(layer.name) else {}
        self.edit = OutlineEdit(layer.data, self.saved_marks) if layer is not None else None
        self._first = None
        self.show_state()
        self.show_marks()

    def show_marks(self) -> None:
        """A dot on each nucleus the person marked: orange VRC+, blue VRC-."""
        from scipy import ndimage as ndi

        marks = self.edit.current_marks() if self.edit is not None else {}
        pts, colours = [], []
        if marks:
            labs = sorted(marks)
            centres = ndi.center_of_mass(np.ones_like(self.edit.labels), self.edit.labels, labs)
            for lab, (y, x) in zip(labs, centres, strict=True):
                pts.append((y, x))
                colours.append("orange" if marks[lab] else "deepskyblue")
        data = np.array(pts) if pts else np.empty((0, 2))
        if MARK_LAYER in self.viewer.layers:
            layer = self.viewer.layers[MARK_LAYER]
            layer.data = data
        elif pts:
            layer = self.viewer.add_points(data, name=MARK_LAYER, size=7, border_width=0)
            layer.mode = "pan_zoom"
        else:
            return
        if colours:
            layer.face_color = colours

    def unsaved(self) -> bool:
        if self.edit is None or not self.edit.changed:
            return False
        return (
            self.saved_labels is None
            or not np.array_equal(self.edit.labels, self.saved_labels)
            or self.edit.current_marks() != getattr(self, "saved_marks", {})
        )

    def set_tool(self, tool: str) -> None:
        self.tool, self._first = tool, None
        self.buttons[tool].setChecked(True)
        self.how.setText(self.TOOLS[tool][1])
        self.win.drawing_tool_changed()

    def drags(self) -> bool:
        """The tool uses dragging (so dragging must not pan the image)."""
        return self.tool in ("draw", "split")

    def show_state(self) -> None:
        if self.edit is None:
            self.state.setText("No outlines for this image yet: run it first (Images > Run selected).")
        else:
            m = self.edit.current_marks()
            marked = f"  ·  marked VRC+ {sum(m.values())}, VRC- {len(m) - sum(m.values())}" if m else ""
            self.state.setText(
                f"{self.edit.n_nuclei} nuclei{marked}" + ("  ·  <b>unsaved changes</b>" if self.edit.changed else "")
            )

    def _update(self) -> None:
        layer = self.mask_layer()
        if layer is not None and self.edit is not None:
            layer.data = self.edit.labels
        self.show_state()
        self.show_marks()

    def show_path(self, path) -> None:
        data = [np.asarray(path)] if len(path) > 1 else []
        if DRAW_LAYER in self.viewer.layers:
            self.viewer.layers[DRAW_LAYER].data = data
        elif data:
            layer = self.viewer.add_shapes(data, shape_type="path", name=DRAW_LAYER, edge_color="yellow", edge_width=2)
            layer.mode = "pan_zoom"

    def finish(self, start, path, moved: bool, modifiers: tuple = (), button: int = 1) -> None:
        """A click (moved=False) or a drag along path, with the current tool (VRC marks: Shift for
        VRC-, the right button to clear)."""
        self.show_path([])
        if self.edit is None:
            return self.win.say("No outlines to edit: run this image first.")
        y, x = start
        if self.tool == "draw" and moved:
            lab = self.edit.draw(np.asarray(path))
            self.win.say("New nucleus added." if lab else "Nothing filled: draw around empty space.")
        elif self.tool == "split" and moved:
            new = self.edit.split(np.asarray(path))
            self.win.say(f"Split into {len(new) + 1} pieces." if new else "Nothing split: drag right across a nucleus.")
        elif self.tool == "delete" and not moved:
            if not self.edit.delete_at(y, x):
                self.win.say("Click inside an outline to delete it.")
        elif self.tool == "vrc" and not moved:
            vrc = None if button == 2 else ("Shift" not in modifiers)
            lab = self.edit.mark(y, x, vrc)
            if lab is None:
                return self.win.say("Click inside an outline.")
            self.win.say({True: "Marked VRC+.", False: "Marked VRC-.", None: "Mark cleared: recap's call counts."}[vrc])
        elif self.tool == "merge" and not moved:
            lab = self.edit.label_at(y, x)
            if not lab:
                return self.win.say("Click inside an outline.")
            if self._first is None or self._first == lab:
                self._first = lab
                return self.win.say("Now click the other piece.")
            self.edit.merge(self._first, lab)
            self._first = None
            self.win.say("Merged.")
        self._update()

    def undo(self) -> None:
        if self.edit is not None and self.edit.undo():
            self._update()

    def discard(self) -> None:
        """Back to the mask as it was saved (or as recap made it)."""
        if self.saved_labels is None:
            return
        self.edit = OutlineEdit(self.saved_labels, getattr(self, "saved_marks", {}))
        self._first = None
        self._update()
        self.show_path([])

    def save(self) -> bool:
        """Save the corrected mask; False if nothing was saved."""
        if C.STATE.sha is None or self.edit is None:
            return False
        name = C.counter_name(self)
        if name is None:
            return False
        marks = self.edit.current_marks()
        path = C.STATE.workspace.save_mask(C.STATE.sha, self.edit.labels, edited_by=name, vrc=marks)
        self.saved_labels = self.edit.labels.copy()
        self.saved_marks = marks
        self.edit.changed = False
        layer = self.mask_layer()
        if layer is not None:
            layer.name = "nuclei (edited)"
        C.STATE.changed()
        self.show_state()
        extra = f", with {len(marks)} VRC mark(s)" if marks else ""
        self.win.say(f"Saved {path.name}{extra}: a reference for training the model.")
        return True


# =============================================================================================
class ViewBox(QGroupBox):
    """Which stains are shown, and how bright."""

    def __init__(self, win: RecapWindow):
        super().__init__("Show")
        self.win = win
        self.lay = QHBoxLayout(self)
        self.boxes: list[QCheckBox] = []
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(20, 400)
        self.slider.setValue(100)
        self.slider.setToolTip("Brightness of the stains")
        self.slider.valueChanged.connect(self.brightness)
        self.base: dict[str, tuple[float, float]] = {}
        self.extra_on: dict[str, bool] = {}  # remembered between images
        self.extra_boxes: dict[str, QCheckBox] = {}
        self.bright_label = QLabel("brightness")
        self.lock = lock_button(lambda on: self.win.drawing_tool_changed())
        self.width = width_box(self.win.set_outline_width)
        self.lay.addWidget(self.lock)
        self.lay.addWidget(self.width)

    @property
    def locked(self) -> bool:
        return self.lock.isChecked()

    def image_opened(self) -> None:
        for b in self.boxes:
            b.deleteLater()
        self.boxes = []
        self.extra_boxes = {}
        while self.lay.count():
            self.lay.takeAt(0)
        self.lay.addWidget(self.lock)
        self.lay.addWidget(self.width)
        self.base = {}
        for layer in self.win.channel_layers():
            box = QCheckBox(layer.name)
            box.setChecked(layer.visible)
            box.toggled.connect(lambda on, ly=layer: setattr(ly, "visible", on))
            self.lay.addWidget(box)
            self.boxes.append(box)
            self.base[layer.name] = tuple(layer.contrast_limits)
        for name in EXTRAS:
            box = QCheckBox(name.replace("preview: ", "preview "))
            box.setChecked(self.extra_on.get(name, False))
            box.setToolTip(f"Shown in the {' and '.join(EXTRAS[name])} tab(s)")
            box.toggled.connect(lambda on, n=name: (self.extra_on.__setitem__(n, on), self.win._apply_tab()))
            self.lay.addWidget(box)
            self.boxes.append(box)
            self.extra_boxes[name] = box
        self.lay.addWidget(self.bright_label)
        self.lay.addWidget(self.slider, 1)
        self.brightness(self.slider.value())
        self.show_for(self.win.current_tab())

    def show_for(self, tab: str) -> None:
        """Only the extras that belong to this tab are offered; the Raw image and Masks tabs have
        their own channel controls."""
        for name, box in self.extra_boxes.items():
            box.setVisible(tab in EXTRAS[name])
        for b in self.boxes:
            if b not in self.extra_boxes.values():
                b.setVisible(tab not in PAGES)
        self.bright_label.setVisible(tab not in PAGES)
        self.slider.setVisible(tab not in PAGES)

    def checked(self, name: str) -> bool:
        return next((b.isChecked() for b in self.boxes if b.text() == name), True)

    def brightness(self, value: int) -> None:
        f = value / 100
        for layer in self.win.channel_layers():
            lo, hi = self.base.get(layer.name, tuple(layer.contrast_limits))
            layer.contrast_limits = (lo, lo + (hi - lo) / f)


def camera(viewer):
    """The viewer's camera (napari 0.9+ moved it to viewer.scene.camera)."""
    scene = getattr(viewer, "scene", None)
    return scene.camera if scene is not None and hasattr(scene, "camera") else viewer.camera


# =============================================================================================
class RecapWindow(QMainWindow):
    def __init__(self, viewer=None, canvas: QWidget | None = None):
        """viewer: a napari ViewerModel; canvas: the widget that draws it (None in tests)."""
        super().__init__()
        from napari.components import ViewerModel

        self.setWindowTitle(TITLE)
        self.viewer = viewer if viewer is not None else ViewerModel(title=TITLE)
        self.asker = C.Asker(self)
        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        l_lay = QVBoxLayout(left)
        l_lay.setContentsMargins(0, 0, 0, 0)
        # Rows of buttons and pages scroll sideways on a narrow window instead of making the window
        # wider than the screen (laptops at 125-150% display scaling: Windows' setGeometry warnings, a
        # window partly off screen). Text is wider on Windows, so no row may set the window's width.
        top = QWidget()
        top.setLayout(self._top_bar())
        top.layout().setContentsMargins(0, 0, 0, 0)
        self.top_bar = sideways(top)
        l_lay.addWidget(self.top_bar)
        if canvas is not None:
            l_lay.addWidget(canvas, 1)
        self.view = ViewBox(self)
        self.view_bar = sideways(self.view)
        l_lay.addWidget(self.view_bar)
        self.legend = QLabel()
        self.legend.setWordWrap(True)
        l_lay.addWidget(self.legend)
        self.help = QLabel()
        self.help.setWordWrap(True)
        self.help.setStyleSheet("color: gray")
        l_lay.addWidget(self.help)
        split.addWidget(left)

        right = QWidget()
        r_lay = QVBoxLayout(right)
        self.guided = GuidedPage(self.viewer)
        self.images = RecapPanel(self.viewer, modes=False, guided=self.guided)
        self.images.confirm_leave = self.confirm_leave
        self.guided.channels_changed.connect(self._channels_changed)
        from recap.gui.method_settings import SettingsTab

        self.settings = SettingsTab(self.guided, self.viewer)  # (a module method's settings, or recap's own)
        self.settings.method_page.saved.connect(self.images._settings_saved)
        r_lay.addWidget(self.images.banner)  # out-of-date banner and messages: above every tab
        r_lay.addWidget(self.images.msg)
        self.tabs = QTabWidget()
        self.count = CountTab(self)
        self.outlines = OutlinesTab(self)
        self.raw = ChannelPage(self.viewer, "raw", on_new_window=lambda: self.page_window("raw"))
        self.masks = ChannelPage(self.viewer, "masks", on_new_window=lambda: self.page_window("masks"))
        self.page_windows: list = []
        pages = (self.images, self.raw, self.masks, self.count, self.outlines, self.settings)
        for w, label in zip(pages, TAB_LABELS, strict=True):
            self.tabs.addTab(scrolling(w), label)
        self._tab = 0
        self.tabs.currentChanged.connect(self._tab_changed)
        r_lay.addWidget(self.tabs, 1)
        # wide enough for the Settings page's rows (label, level, on, value) without clipping
        rows = (
            self.guided.scroll.widget().sizeHint().width() + self.guided.scroll.verticalScrollBar().sizeHint().width()
        )
        right.setMinimumWidth(380)  # (narrower than a page: the page scrolls sideways)
        widest = max(w.minimumSizeHint().width() for w in pages) + 30
        self._side_width = max(430, rows + 40, widest)  # its width when the screen allows (see fit_to_screen)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        self.split = split
        self.setCentralWidget(split)
        for k in range(len(TABS)):
            QShortcut(QKeySequence(f"Ctrl+{k + 1}"), self, activated=lambda k=k: self.tabs.setCurrentIndex(k))
        QShortcut(QKeySequence.StandardKey.Undo, self, activated=self.undo)

        C.STATE.on_open.append(self.image_opened)
        C.STATE.on_changed.append(self.fill_images)
        C.STATE.on_workspace.append(lambda ws: self.fill_images())
        C.STATE.on_workspace.append(lambda ws: self.fill_methods())
        C.STATE.on_changed.append(self.fill_methods)  # (modules added, removed, chosen)
        self.viewer.mouse_drag_callbacks.append(self._mouse)
        self.viewer.layers.events.inserted.connect(self._layer_added)
        self._tab_changed(0)

    # ---- top bar: add images, move between images ---------------------------------------------------
    def _top_bar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        add = QPushButton("Add images")  # (a push button sizes itself for the menu arrow)
        add.setToolTip("Copy image files or a folder of images into the workspace, into a batch")
        menu = QMenu(add)
        menu.addAction("Image files...", lambda: self.images.add_images(False))
        menu.addAction("A folder of images...", lambda: self.images.add_images(True))
        add.setMenu(menu)
        row.addWidget(add)
        jobs = QPushButton("Tuning and training")
        jobs.setToolTip("Workspace-wide jobs: tune settings (from the manual counts), train a model (from the "
                        "corrected masks)")  # fmt: skip
        jobs.clicked.connect(self.show_jobs)
        row.addWidget(jobs)
        mods = QPushButton("Modules")
        mods.setToolTip("The workspace's modules: add, version, share, run analyses; drafts the assistant wrote")
        mods.clicked.connect(self.show_modules)
        row.addWidget(mods)
        ai = QPushButton("Assistant")
        ai.setToolTip("Ask an AI (Claude, Copilot, ...) about this workspace; it can write modules for you")
        ai.clicked.connect(self.show_assistant)
        row.addWidget(ai)
        row.addSpacing(12)
        row.addWidget(QLabel("Method:"))
        self.method_box = QComboBox()
        self.method_box.setToolTip(
            "The counting method the window shows: its counts and states in the Images table, its outlines, "
            "its settings, tuning and training. Every method keeps its own results; Run counts with this one."
        )
        self.method_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.method_box.activated.connect(self._method_chosen)
        row.addWidget(self.method_box)
        row.addStretch()
        prev = QPushButton("◀")
        prev.setFixedWidth(32)
        prev.setToolTip("Previous image")
        prev.clicked.connect(lambda: self.step_image(-1))
        self.image_box = QComboBox()
        self.image_box.setMinimumWidth(160)
        self.image_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.image_box.setMinimumContentsLength(14)  # (long image names are cut, not widening the window)
        self.image_box.activated.connect(lambda i: self._goto(self.image_box.itemData(i)))
        nxt = QPushButton("▶")
        nxt.setFixedWidth(32)
        nxt.setToolTip("Next image")
        nxt.clicked.connect(lambda: self.step_image(1))
        for w in (prev, self.image_box, nxt):
            row.addWidget(w)
        return row

    def fill_methods(self) -> None:
        """The top bar's counting methods (every pipeline of the workspace's modules)."""
        from recap.modules.manager import ModuleManager

        ws = C.STATE.workspace
        self.method_box.blockSignals(True)
        self.method_box.clear()
        if ws is not None:
            try:
                mm = ModuleManager(ws.root)
                active = mm.spec().pipeline
                for m in mm.methods():
                    self.method_box.addItem(m.id, m.id)
                    self.method_box.setItemData(self.method_box.count() - 1, m.title, Qt.ItemDataRole.ToolTipRole)
                self.method_box.setCurrentIndex(max(self.method_box.findData(active), 0))
            except RecapError as e:
                self.method_box.addItem("(modules: see Modules)", None)
                self.method_box.setToolTip(str(e))
        self.method_box.blockSignals(False)

    def _method_chosen(self, index: int) -> None:
        from recap.modules.manager import ModuleManager

        ws, method = C.STATE.workspace, self.method_box.itemData(index)
        if ws is None or method is None or method == ws.active_method():
            return
        if not self.confirm_leave():  # (unsaved counts, outlines or settings of the other method)
            return self.fill_methods()
        try:
            ModuleManager(ws.root).use_pipeline(method)
        except RecapError as e:
            self.images.say(str(e))
            return self.fill_methods()
        self.images.say(f"Showing {method}: its counts, states, outlines and settings.")
        C.STATE.changed()
        if C.STATE.sha:
            self.images.open_image(C.STATE.sha, keep_view=True)  # (its outlines)
            if self.current_tab() == "settings":
                self.settings.load(C.STATE.sha, force=True)
                self.settings.schedule()

    def closeEvent(self, event):  # noqa: N802 (Qt name)
        """Closing asks about unsaved counts, outlines and settings, and closes Fiji if recap started it."""
        if not self.confirm_leave():
            event.ignore()
            return
        for w in self.page_windows:
            w.close()
        if self.images._fiji is not None:
            self.images._fiji.close()
        super().closeEvent(event)

    def show_jobs(self) -> QDialog:
        """Tuning and Training in their own window: they work on the whole workspace, not this image."""
        if getattr(self, "_jobs", None) is None:
            from .jobs import TrainingPanel, TuningPanel

            d = QDialog(self)
            d.setWindowTitle("recap: tuning and training")
            tabs = QTabWidget()
            tabs.addTab(TuningPanel(self.viewer), "Tuning")
            tabs.addTab(TrainingPanel(self.viewer), "Training")
            QVBoxLayout(d).addWidget(tabs)
            d.resize(640, 700)
            self._jobs = d
        self._jobs.show()
        self._jobs.raise_()
        return self._jobs

    def show_modules(self):
        """The Modules window (recap.gui.modules_window)."""
        from .modules_window import ModulesWindow

        if getattr(self, "_modules", None) is None:
            self._modules = ModulesWindow(self)
        self._modules.refresh()
        self._modules.show()
        self._modules.raise_()
        return self._modules

    def show_assistant(self):
        """The Assistant window (recap.gui.assistant)."""
        from .assistant import AssistantWindow

        if getattr(self, "_assistant", None) is None:
            self._assistant = AssistantWindow(self)
        self._assistant.show()
        self._assistant.raise_()
        return self._assistant

    def fill_images(self, *_) -> None:
        ws = C.STATE.workspace
        self.image_box.blockSignals(True)
        self.image_box.clear()
        for r in ws.status() if ws else []:
            if r["state"] == "ignored" and r["sha256"] != C.STATE.sha:
                continue  # (ignored images: Images tab, filter "ignored images")
            self.image_box.addItem(f"{r['name']}  [{r['state']}]", r["sha256"])
            self.image_box.setItemData(
                self.image_box.count() - 1, f"{r['path']}  [{r['state']}]", Qt.ItemDataRole.ToolTipRole
            )  # (the full name; the box may cut it)
        if C.STATE.sha:
            self.image_box.setCurrentIndex(self.image_box.findData(C.STATE.sha))
        self.image_box.setToolTip(self.image_box.currentData(Qt.ItemDataRole.ToolTipRole) or "")
        self.image_box.blockSignals(False)

    def step_image(self, d: int) -> None:
        n = self.image_box.count()
        if n:
            i = (max(self.image_box.currentIndex(), 0) + d) % n
            self._goto(self.image_box.itemData(i))

    def _goto(self, sha: str | None) -> None:
        if sha and sha != C.STATE.sha:
            self.images.open_image(sha)
        self.fill_images()

    # ---- an image opened (by any route) ------------------------------------------------------------
    def channel_layers(self):
        skip = {*PREVIEW_LAYERS, "recovered (DAPI + ICP8)"}
        return [ly for ly in self.viewer.layers
                if ly.__class__.__name__ == "Image" and ly.name not in skip and not _page_layer(ly.name)]  # fmt: skip

    def image_opened(self, sha: str) -> None:
        for layer in self.viewer.layers:
            if _is_mask(layer.name):
                layer.contour = self.view.width.value()  # outlines, so the stains stay visible
                layer.mode = "pan_zoom"
        self.view.image_opened()
        self.count.image_opened(sha)
        self.outlines.image_opened(sha)
        self.raw.image_opened(sha)
        self.masks.image_opened(sha)
        self.fill_images()
        self._apply_tab()
        QTimer.singleShot(0, self.keep_on_screen)  # (after the new layers and labels have their sizes)

    def _channels_changed(self, sha: str) -> None:
        """The image's channels were saved differently: show its stains again under their new names."""
        if sha == C.STATE.sha:
            self.images.open_image(sha, keep_view=True)
            if self.current_tab() == "settings":
                self.guided.load(sha, force=True)

    def page_window(self, kind: str):
        """The Raw image or Masks view in a window of its own (it follows the open image)."""
        from recap.gui.channelview import ChannelWindow, canvas_for

        factory = canvas_for if getattr(self, "_qt_viewer", None) is not None else None  # (no OpenGL in tests)
        w = ChannelWindow(kind, factory, self)
        w.width_spin.setValue(self.view.width.value())
        self.page_windows = [p for p in self.page_windows if p.isVisible()] + [w]
        w.show()
        return w

    def set_outline_width(self, w: int) -> None:
        """Every nucleus outline in the window (masks, preview, Raw image objects, Masks tab)."""
        for layer in self.viewer.layers:
            if layer.__class__.__name__ == "Labels" and layer.contour > 0:
                layer.contour = w
        self.raw.width = self.masks.width = w

    def _layer_added(self, event) -> None:
        layer = event.value
        if layer.__class__.__name__ == "Labels" and layer.contour > 0:
            layer.contour = self.view.width.value()

    def keep_on_screen(self) -> None:
        """A window that has grown past the screen (new content, a long name) is brought back inside it."""
        screen = self.screen() if hasattr(self, "screen") else None
        if screen is None or self.isMaximized() or self.isFullScreen():
            return
        avail = screen.availableGeometry()
        w, h = min(self.width(), avail.width()), min(self.height(), avail.height())
        if (w, h) != (self.width(), self.height()):
            self.resize(max(w, self.minimumSizeHint().width()), max(h, self.minimumSizeHint().height()))
            self.move(max(avail.x(), min(self.x(), avail.right() - self.width())),
                      max(avail.y(), min(self.y(), avail.bottom() - self.height())))  # fmt: skip

    def unsaved_work(self, tabs=("count", "outlines", "settings")) -> list[tuple[str, str]]:
        """(tab, what) for each tab in tabs with unsaved work."""
        work = [
            ("count", "a count", self.count.unsaved()),
            ("outlines", "outline corrections", self.outlines.unsaved()),
            ("settings", "settings", bool(self.settings.unsaved())),
        ]
        return [(tab, what) for tab, what, on in work if on and tab in tabs]

    def confirm_leave(self, parent=None, tabs=("count", "outlines", "settings")) -> bool:
        """Before another image, workspace or tab (tabs: whose work counts), or closing: unsaved
        counts, outline corrections or settings? Save them, discard them (back to what was saved:
        nothing of them stays behind) or stay. True: go on."""
        work = self.unsaved_work(tabs)
        if not work:
            return True
        what = " and ".join(w for _, w in work)
        detail = ""
        if any(t == "settings" for t, _ in work):
            detail = " (" + ", ".join(k.split(".", 1)[1] for k in self.settings.unsaved()) + ")"
        answer = C.ask_unsaved(parent or self, f"This image has unsaved {what}{detail}.")
        if answer == "cancel":
            return False
        part = {"count": self.count, "outlines": self.outlines, "settings": self.settings}
        for tab, _ in work:
            if answer == "save":
                if not part[tab].save():
                    return False  # (not saved, e.g. no reason given: stay)
            else:
                part[tab].discard()
        return True

    # ---- tabs --------------------------------------------------------------------------------------
    def current_tab(self) -> str:
        return TABS[self.tabs.currentIndex()]

    def _tab_changed(self, index: int) -> None:
        if index != self._tab and not self.confirm_leave(self, tabs=(TABS[self._tab],)):
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(self._tab)
            self.tabs.blockSignals(False)
            return
        self._tab = index
        if TABS[index] == "settings" and C.STATE.sha:
            self.settings.load(C.STATE.sha)
            self.settings.schedule()
            QTimer.singleShot(0, self.fit_side_panel)
        self._apply_tab()
        QTimer.singleShot(0, self.keep_on_screen)

    def fit_side_panel(self) -> None:
        """Widen the side panel to the Settings rows (no sideways scrolling) if the image keeps 500 px."""
        scroll = self.guided.scroll
        need = scroll.widget().sizeHint().width() + scroll.verticalScrollBar().sizeHint().width() + 40
        left, right = self.split.sizes()
        if right < need:
            grow = min(need - right, max(0, left - 500))
            if grow > 0:
                self.split.setSizes([left - grow, right + grow])

    def _apply_tab(self) -> None:
        """Only the current tab's layers are visible."""
        tab = self.current_tab()
        self.view.show_for(tab)
        self.raw.show(tab == "raw")
        self.masks.show(tab == "masks")
        for layer in self.viewer.layers:
            name = layer.name
            if _page_layer(name):
                continue  # (the page's own)
            if layer in self.channel_layers():
                layer.visible = tab not in PAGES and self.view.checked(name)
            elif _is_mask(name):
                layer.visible = tab in ("images", "outlines")
            elif name == COUNT_LAYER:
                layer.visible = tab == "count"
            elif name in (PREVIEW_LAYERS[0], PREVIEW_LAYERS[1]):
                layer.visible = tab == "settings"
            elif name in EXTRAS:
                layer.visible = tab in EXTRAS[name] and self.view.extra_on.get(name, False)
            elif name.startswith("last count") or name == DRAW_LAYER:
                layer.visible = name == DRAW_LAYER
        self.help.setText(HELP[tab])
        self.legend.setText(self.legend_for(tab))
        self.drawing_tool_changed()

    def legend_for(self, tab: str) -> str:
        """What the colours on the image mean, in this tab."""
        mask = next((ly for ly in self.viewer.layers if _is_mask(ly.name)), None)
        if tab in ("images", "outlines") and mask is not None:
            if not mask.metadata.get("classified"):
                items = ["outlines: one colour per nucleus (VRC+ / VRC- unknown: check this image's settings)"]
            else:
                items = [swatch(VRC_POS, "VRC+ nucleus"), swatch(VRC_NEG, "VRC- nucleus"),
                         swatch(NEW, "drawn or split since saved (called at the next run)")]  # fmt: skip
            if self.view.extra_on.get("excluded nuclei"):
                items.append(swatch(EXCLUDED, "excluded by the filters (filled)"))
        elif tab == "count":
            items = [swatch(COLOURS[0], "VRC- (click)", "point"), swatch(COLOURS[1], "VRC+ (Shift+click)", "point")]
        elif tab == "settings":
            items = [swatch(VRC_POS, "VRC+ (preview)"), swatch(VRC_NEG, "VRC- (preview)")]
            if self.view.extra_on.get("preview: excluded"):
                items.append(swatch(EXCLUDED, "excluded by the filters"))
        elif tab == "raw":
            items = [swatch(OBJECTS, "objects found by the threshold")]
        elif tab == "masks":
            items = [swatch(VRC_POS, "VRC+ nucleus"), swatch(VRC_NEG, "VRC- nucleus")]
        else:
            items = []
        return "Legend:  " + "   ".join(items) if items else ""

    def drawing_tool_changed(self) -> None:
        """Dragging pans the image, except while drawing or splitting outlines; the lock stops
        panning and zooming altogether (clicks still count and draw)."""
        if hasattr(self, "outlines"):
            cam = camera(self.viewer)
            locked = self.view.locked
            cam.mouse_pan = not locked and not (self.current_tab() == "outlines" and self.outlines.drags())
            cam.mouse_zoom = not locked

    def undo(self) -> None:
        {"count": self.count.undo, "outlines": self.outlines.undo}.get(self.current_tab(), lambda: None)()

    def say(self, text: str) -> None:
        self.images.say(text)

    # ---- mouse on the image --------------------------------------------------------------------------
    def _mouse(self, viewer, event):
        tab = self.current_tab()
        if tab not in ("count", "outlines") or C.STATE.sha is None:
            return
        start = np.asarray(event.position[-2:], float)
        path, moved = [start], False
        drawing = tab == "outlines" and self.outlines.drags()
        zoom = max(getattr(camera(viewer), "zoom", 1.0), 0.05)
        right = event.button == 2
        shift = "shift" in _mods(event)
        yield
        while event.type == "mouse_move":
            p = np.asarray(event.position[-2:], float)
            if np.hypot(*(p - start)) * zoom > 4:  # more than about 4 screen pixels: a drag
                moved = True
            if drawing:
                path.append(p)
                self.outlines.show_path(path)
            yield
        if tab == "count":
            if not moved:
                self.count.click(*start, shift=shift, right=right)
        elif not right or self.outlines.tool == "vrc":
            self.outlines.finish(start, path, moved, ("Shift",) if shift else (), 2 if right else 1)


# =============================================================================================
def open_window(folder: Path | None):
    """The recap window with napari's canvas (needs a screen and OpenGL)."""
    from napari.components import ViewerModel
    from napari.qt import QtViewer, get_qapp, get_stylesheet

    app = get_qapp()
    viewer = ViewerModel(title=TITLE)
    qt_viewer = QtViewer(viewer, show_welcome_screen=False)
    win = RecapWindow(viewer, qt_viewer.canvas.native)
    win._qt_viewer = qt_viewer  # keep it alive
    win.setStyleSheet(get_stylesheet("dark"))
    fit_to_screen(win)
    win.show()
    return app, win


def fit_to_screen(win, width: int = 1500, height: int = 950) -> None:
    """Open at 1500 x 950, or smaller on a smaller screen (a laptop at 125-150% display scaling has
    about 1280 x 720 to offer): asking for more than the screen gives Windows' setGeometry warnings
    and a window partly off screen. Maximized when even that is too tight."""
    screen = win.screen() if hasattr(win, "screen") else None
    avail = screen.availableGeometry() if screen is not None else None
    if avail is None:
        win.resize(width, height)
        return
    w, h = min(width, int(avail.width() * 0.95)), min(height, int(avail.height() * 0.92))
    win.resize(w, h)
    win.move(avail.x() + (avail.width() - w) // 2, avail.y() + (avail.height() - h) // 2)
    split, side = getattr(win, "split", None), getattr(win, "_side_width", None)
    if split is not None and side:  # the side panel at its full width if the image keeps at least 500
        side = min(side, max(380, w - 500))

        def widths():
            total = sum(split.sizes()) or w
            split.setSizes([total - side, side])

        widths()
        QTimer.singleShot(0, widths)  # (again once shown: the splitter shares out its space when it appears)
    if w < 1100 or h < 650:
        win.showMaximized()


def start(win: RecapWindow, folder: Path | None) -> None:
    """Open the workspace (asking how to make one if needed) and its first image."""
    if folder is not None:
        win.images.open_folder(folder)
    ws = C.STATE.workspace
    if ws is not None and ws.has_settings:
        rows = ws.status()
        if rows:
            try:
                win.images.open_image(rows[0]["sha256"])
            except RecapError as e:
                win.say(str(e))
    else:
        win.say("Open a folder of images: Images tab > Open... (or New... to make one a workspace).")
