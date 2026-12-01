"""The Settings tab for a module's counting method: its own settings (its Module(options=...)),
with a live preview (its @MODULE.preview, else its pipeline) and saving to the workspace, the
image's batch or the image, like recap's own settings (guided.py, for recap's own method).

SettingsTab holds both and shows the one for the active method (top bar > Method)."""

from __future__ import annotations

import enum
import typing

from qtpy.QtCore import QTimer, Signal
from qtpy.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from recap.errors import RecapError
from recap.gui import common as C


def editor_for(field) -> QWidget:
    """A widget for one pydantic field: numbers, yes/no, a choice, or text."""
    ann = field.annotation
    lo = hi = None
    for m in field.metadata or []:
        lo = getattr(m, "ge", lo) if getattr(m, "ge", None) is not None else getattr(m, "gt", lo)
        hi = getattr(m, "le", hi) if getattr(m, "le", None) is not None else getattr(m, "lt", hi)
    if ann is bool:
        return QCheckBox()
    if ann is int:
        w = QSpinBox()
        w.setRange(int(lo) if lo is not None else -1_000_000, int(hi) if hi is not None else 1_000_000)
        return w
    if ann is float:
        w = QDoubleSpinBox()
        w.setDecimals(3)
        w.setSingleStep(0.05)
        w.setRange(float(lo) if lo is not None else -1e6, float(hi) if hi is not None else 1e6)
        return w
    choices = None
    if typing.get_origin(ann) is typing.Literal:
        choices = list(typing.get_args(ann))
    elif isinstance(ann, type) and issubclass(ann, enum.Enum):
        choices = [e.value for e in ann]
    if choices:
        w = QComboBox()
        for c in choices:
            w.addItem(str(c), c)
        return w
    return QLineEdit()


def get_value(w: QWidget):
    if isinstance(w, QCheckBox):
        return w.isChecked()
    if isinstance(w, QSpinBox | QDoubleSpinBox):
        return w.value()
    if isinstance(w, QComboBox):
        return w.currentData()
    return w.text()


def set_value(w: QWidget, v) -> None:
    w.blockSignals(True)
    if isinstance(w, QCheckBox):
        w.setChecked(bool(v))
    elif isinstance(w, QSpinBox):
        w.setValue(int(v))
    elif isinstance(w, QDoubleSpinBox):
        w.setValue(float(v))
    elif isinstance(w, QComboBox):
        w.setCurrentIndex(max(w.findData(v), 0))
    else:
        w.setText("" if v is None else str(v))
    w.blockSignals(False)


def changed_signal(w: QWidget):
    if isinstance(w, QCheckBox):
        return w.toggled
    if isinstance(w, QSpinBox | QDoubleSpinBox):
        return w.valueChanged
    if isinstance(w, QComboBox):
        return w.currentIndexChanged
    return w.textChanged


class MethodSettingsPage(QWidget):
    """A module method's settings for the open image, with a live preview."""

    saved = Signal(str, str)  # sha, message (as GuidedPage)

    def __init__(self, viewer):
        super().__init__()
        self.viewer = viewer
        self.sha = None
        self.method = None
        self.saved_values: dict = {}
        self.editors: dict[str, QWidget] = {}
        self.busy = self.dirty = False
        lay = QVBoxLayout(self)
        self.title = QLabel()
        self.title.setWordWrap(True)
        lay.addWidget(self.title)
        self.form_box = QWidget()
        self.form = QFormLayout(self.form_box)
        lay.addWidget(self.form_box)
        row = QHBoxLayout()
        row.addWidget(QLabel("Save to:"))
        self.level = QComboBox()
        row.addWidget(self.level, 1)
        self.save_btn = QPushButton("Save")
        self.save_btn.clicked.connect(self.save)
        row.addWidget(self.save_btn)
        lay.addLayout(row)
        self.readout = QLabel("")
        self.readout.setWordWrap(True)
        lay.addWidget(self.readout)
        lay.addStretch()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.refresh)

    # ---- loading --------------------------------------------------------------------------------------
    def load(self, sha: str | None, method: str, force: bool = False) -> None:
        from recap.modules.manager import ModuleManager, module_settings

        if sha == self.sha and method == self.method and not force:
            return
        self.sha, self.method = sha, method
        while self.form.rowCount():
            self.form.removeRow(0)
        self.editors = {}
        ws = C.STATE.workspace
        try:
            m = ModuleManager(ws.root).method(method)
        except RecapError as e:
            self.title.setText(str(e))
            return
        model = m.options_model
        about = m.function.description if m.function and m.function.description else ""
        self.title.setText(f"<b>{m.id}</b>: {m.title}" + (f"<br><small>{about}</small>" if about else ""))
        self.level.clear()
        self.level.addItem("the workspace", "workspace")
        if sha is not None:
            r = ws.resolve(sha)
            if r.batch:
                self.level.addItem(f"its batch ({r.batch})", "batch")
            self.level.addItem("this image", "image")
        if model is None:
            self.readout.setText("This method has no settings of its own; the preview shows its outlines.")
            self.saved_values = {}
        else:
            r = ws.resolve(sha) if sha is not None else None
            current = module_settings(r.cfg if r else ws.settings(), m.module.name)
            values = m.module.module.options({k: v for k, v in current.items() if k != "model"}).model_dump()
            self.saved_values = {f"modules.{m.module.name}.{k}": v for k, v in values.items()}
            for name, field in model.model_fields.items():
                key = f"modules.{m.module.name}.{name}"
                w = editor_for(field)
                set_value(w, values[name])
                where = (r.sources.get(key, "") if r else "") or ("workspace" if name in current else "default")
                w.setToolTip(f"{field.description or name}\n(from: {where.split(':')[0]})")
                changed_signal(w).connect(lambda *_: self.schedule())
                self.editors[key] = w
                self.form.addRow(f"{name.replace('_', ' ')} [{where.split(':')[0]}]", w)
            self.readout.setText("")
        self.save_btn.setEnabled(model is not None)

    def values(self) -> dict:
        return {k: get_value(w) for k, w in self.editors.items()}

    def unsaved(self) -> list[str]:
        return [k for k, v in self.values().items() if self.saved_values.get(k) != v]

    def discard(self) -> None:
        for k, w in self.editors.items():
            if k in self.saved_values:
                set_value(w, self.saved_values[k])
        self.schedule()

    # ---- preview --------------------------------------------------------------------------------------
    def schedule(self) -> None:
        if self.sha is not None and self.method is not None:
            self.timer.start()

    def refresh(self) -> None:
        from recap.modules.manager import preview

        if self.busy:
            self.dirty = True
            return
        ws, sha, method, values = C.STATE.workspace, self.sha, self.method, self.unsaved_values()
        self.busy = True
        self.readout.setText("Updating the preview...")
        C.run_in_background(lambda: preview(ws, sha, method, values), self.shown, self.failed)

    def unsaved_values(self) -> dict:
        return {k: self.values()[k] for k in self.unsaved()}

    def shown(self, res) -> None:
        from napari.utils.colormaps import DirectLabelColormap

        from recap.corrected import classes
        from recap.gui.guided import PREVIEW_COLOURS, PREVIEW_LAYERS

        self.busy = False
        pos, neg = classes(res.labels, res.table)
        for name, data in zip(PREVIEW_LAYERS[:2], (pos, neg), strict=True):
            if name in self.viewer.layers:
                self.viewer.layers[name].data = data
            else:
                layer = self.viewer.add_labels(data, name=name, opacity=0.8)
                layer.contour = 2
                colour = PREVIEW_COLOURS[PREVIEW_LAYERS.index(name)]
                layer.colormap = DirectLabelColormap(color_dict={None: colour, 0: "transparent"})
        n = len(res.table)
        npos = int(res.table["infected"].astype(bool).sum()) if n else 0
        note = "  ·  <b>unsaved changes</b>" if self.unsaved() else ""
        self.readout.setText(
            f"<b>{n} nuclei</b>, {npos} VRC+ <span style='color:magenta'>VRC+</span> / "
            f"<span style='color:#00bcd4'>VRC-</span>{note}"
        )
        if self.dirty:
            self.dirty = False
            self.refresh()

    def failed(self, e) -> None:
        self.busy = False
        self.readout.setText(f"Error: {e}")

    # ---- saving ---------------------------------------------------------------------------------------
    def save(self) -> bool:
        if self.sha is None or not self.editors:
            return False
        ws, level = C.STATE.workspace, self.level.currentData()
        reason = None
        if level == "image":
            reason, ok = QInputDialog.getText(
                self, "Settings for this image", "Why does this image need its own settings?"
            )
            if not ok or not reason.strip():
                self.readout.setText("Not saved: an image's own settings need a reason.")
                return False
        from recap import levels
        from recap.config import PipelineConfig

        d = ws.resolve(self.sha).cfg.model_dump(mode="json")
        for k, v in self.values().items():
            levels.set_path(d, k, v)
        try:
            held, _ = ws.save_effective(level, self.sha, PipelineConfig.model_validate(d), list(self.editors), reason)
        except (RecapError, ValueError) as e:
            self.readout.setText(f"Not saved: {e}")
            return False
        self.load(self.sha, self.method, force=True)
        self.saved.emit(
            self.sha, f"Saved {self.method}'s settings to {self.level.currentText()}: {len(held)} value(s)."
        )
        return True


class SettingsTab(QWidget):
    """recap's guided settings for its own method, a module method's settings for the others."""

    def __init__(self, guided, viewer):
        super().__init__()
        self.guided = guided
        self.method_page = MethodSettingsPage(viewer)
        self.stack = QStackedWidget()
        self.stack.addWidget(guided)
        self.stack.addWidget(self.method_page)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.stack)
        self.scroll = guided.scroll if hasattr(guided, "scroll") else QScrollArea()

    @property
    def current(self):
        return self.stack.currentWidget()

    def own(self) -> bool:
        ws = C.STATE.workspace
        return ws is None or ws.active_method() == "hsv1-nuclei"

    def load(self, sha, force: bool = False) -> None:
        if self.own():
            self.stack.setCurrentWidget(self.guided)
            self.guided.load(sha, force=force)
        else:
            self.stack.setCurrentWidget(self.method_page)
            self.method_page.load(sha, C.STATE.workspace.active_method(), force=force)

    def schedule(self) -> None:
        self.current.schedule()

    def unsaved(self) -> list[str]:
        return self.current.unsaved()

    def discard(self) -> None:
        self.current.discard()

    def save(self) -> bool:
        return self.current.save()
