"""The Modules window (top bar > Modules): the workspace's modules, adding and sharing them,
running their analyses, and the drafts the assistant wrote (review, enable, discard).
Each button calls the library (recap.modules, recap.ai.drafts), like `recap modules ...`."""

from __future__ import annotations

import json
from pathlib import Path

from qtpy.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from recap.counts import default_counter_name
from recap.errors import RecapError
from recap.gui import common as C


class ReviewDialog(QDialog):
    """A draft's history and every file, to read before enabling it."""

    def __init__(self, root: Path, name: str, parent=None):
        from recap.ai import drafts
        from recap.modules import vcs

        super().__init__(parent)
        self.setWindowTitle(f"recap: review draft {name}")
        lay = QVBoxLayout(self)
        folder = drafts.draft_folder(root, name)
        hist = "\n".join(f"{e['commit']}  {e['message']}  ({e['author'].split(' <')[0]})" for e in vcs.log(folder))
        text = f"History (newest first):\n{hist}\n"
        for rel in drafts.files(root, name):
            text += f"\n===== {rel} =====\n{drafts.read_file(root, name, rel)}"
        self.text = QPlainTextEdit(text)
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        lay.addWidget(QLabel("Read the code before enabling it: enabled modules run on your images."))
        lay.addWidget(self.text)
        self.resize(900, 700)


class ModulesWindow(QDialog):
    COLUMNS = ["module", "version", "from", "state", "offers"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("recap: modules")
        lay = QVBoxLayout(self)
        intro = QLabel(
            "Modules do the image processing. Each pipeline is a counting method (recap's own: hsv1-nuclei); "
            "every method keeps its own results, and the window shows the active one (★, and Method in the top "
            "bar). Others add analyses. recap-modules.lock pins their exact versions, so results can be reproduced."
        )
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.table = C.table(self.COLUMNS)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        add = QPushButton("Add")
        menu = QMenu(add)
        menu.addAction("From GitHub...", self.add_github)
        menu.addAction("From a git address...", self.add_git)
        menu.addAction("From a folder...", self.add_folder)
        menu.addAction("From a file (.recapmod)...", self.add_file)
        add.setMenu(menu)
        row.addWidget(add)
        for label, fn, tip in (
            ("Remove", self.remove, "Take the module out of this workspace"),
            (
                "Use for counting",
                self.use_pipeline,
                "Make this module's method the active one (★): what the window "
                "shows and Run counts with; the other methods' results are kept",
            ),
            ("Update", self.update, "Move to the newest version its range allows, and lock it"),
            ("Lock", self.lock, "Write recap-modules.lock again (after editing recap-modules.yaml)"),
            ("Export...", self.export, "Save as a .recapmod file, for a computer without internet"),
        ):
            b = QPushButton(label)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        own = QHBoxLayout()
        for label, fn, tip in (
            ("New module...", self.new_module, "Start a module of your own from recap's template"),
            ("Test", self.test, "Run the module's tests"),
            ("Release...", self.release, "Commit, tag and lock a version of your own module"),
            ("Publish to GitHub...", self.publish, "Push your module's versions to a GitHub repository"),
        ):
            b = QPushButton(label)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            own.addWidget(b)
        own.addStretch()
        lay.addLayout(own)
        lay.addWidget(self._analysis_box())
        lay.addWidget(self._drafts_box())
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        lay.addWidget(self.msg)
        self.resize(900, 760)
        self.refresh()

    # ---- helpers ------------------------------------------------------------------------------
    @property
    def ws(self):
        return C.STATE.workspace

    def mm(self):
        from recap.modules.manager import ModuleManager

        if self.ws is None:
            raise RecapError("Open a workspace first.")
        return ModuleManager(self.ws.root)

    def say(self, text: str) -> None:
        self.msg.setText(text)

    def selected(self) -> str | None:
        r = self.table.currentRow()
        item = self.table.item(r, 0) if r >= 0 else None
        return item.text().lstrip("★ ").strip() if item else None

    def _do(self, fn, done: str | None = None) -> bool:
        try:
            out = fn()
        except (RecapError, ValueError, OSError) as e:
            self.say(f"Not done: {e}")
            return False
        self.refresh()
        C.STATE.changed()
        if done:
            self.say(done.format(out=out))
        return True

    def refresh(self) -> None:
        if self.ws is None:
            C.fill(self.table, [])
            return
        try:
            rows = self.mm().status()
        except RecapError as e:
            self.say(str(e))
            rows = []
        C.fill(
            self.table,
            [
                [
                    ("★ " if r["pipeline"] else "") + r["name"],
                    (r["version"] or "-") + (f" (API {r['api']})" if r.get("api") else ""),
                    r["source"],
                    r["state"] + (f": {r['error']}" if r["error"] else ""),
                    ", ".join(r["pipelines"] + r["analyses"]),
                ]
                for r in rows
            ],
        )
        self.rows = rows
        self.module_box.blockSignals(True)
        self.module_box.clear()
        for r in rows:
            if r["analyses"]:
                self.module_box.addItem(r["name"], r["analyses"])
        self.module_box.blockSignals(False)
        self._fill_analyses()
        self.drafts.clear()
        from recap.ai import drafts

        self.drafts.blockSignals(True)
        for d in drafts.list_drafts(self.ws.root):
            what = f" (changes {d['revises']})" if d.get("revises") else ""
            self.drafts.addItem(f"{d['name']}: {d.get('title') or d.get('error')}{what}", d["name"])
        self.drafts.blockSignals(False)
        self._show_choice()

    # ---- adding and changing ---------------------------------------------------------------------
    def add_github(self) -> None:
        repo, ok = QInputDialog.getText(self, "recap", "GitHub repository (OWNER/REPO):")
        if ok and repo.strip():
            ver, ok = QInputDialog.getText(self, "recap", "Version range (empty: the newest), e.g. >=1.0,<2:")
            self._do(
                lambda: self.mm().add(f"github:{repo.strip()}", version=ver.strip() if ok else ""),
                "Added {out[0]} {out[1].version}.",
            )

    def add_git(self) -> None:
        url, ok = QInputDialog.getText(self, "recap", "git address (https://...):")
        if ok and url.strip():
            self._do(lambda: self.mm().add(url.strip()), "Added {out[0]} {out[1].version}.")

    def add_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "A module folder (with recap-module.yaml)")
        if d:
            self._do(lambda: self.mm().add(d), "Added {out[0]} {out[1].version}.")

    def add_file(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "A module file", "", "recap modules (*.recapmod)")
        if f:
            self._do(lambda: self.mm().add(f), "Added {out[0]} {out[1].version} (its hash was checked).")

    def remove(self) -> None:
        name = self.selected()
        if (
            name
            and QMessageBox.question(self, "recap", f"Remove {name} from this workspace?")
            == QMessageBox.StandardButton.Yes
        ):
            self._do(lambda: self.mm().remove(name), f"Removed {name}.")

    def use_pipeline(self) -> None:
        name = self.selected()
        if not name:
            return
        try:
            methods = [m.id for m in self.mm().methods() if (m.module.name if m.module else m.id) == name]
        except RecapError as e:
            return self.say(str(e))
        if not methods:
            return self.say(f"{name} has no pipeline: it offers analyses only.")
        method = methods[0]
        if len(methods) > 1:
            method, ok = QInputDialog.getItem(self, "recap", f"{name} has several pipelines. Which one?", methods, 0,
                                              False)  # fmt: skip
            if not ok:
                return
        self._do(
            lambda: self.mm().use_pipeline(method),
            f"{method} is the active counting method now (the other methods' results are kept).",
        )

    def update(self) -> None:
        name = self.selected()
        if name:
            self._do(lambda: self.mm().lock(update=[name]).modules[name].version, f"{name}: version {{out}}.")

    def lock(self) -> None:
        self._do(lambda: len(self.mm().lock().modules), "Locked {out} module(s).")

    def export(self) -> None:
        from recap.modules.store import export_archive

        name = self.selected()
        if not name:
            return
        d = QFileDialog.getExistingDirectory(self, "Save the .recapmod file in")
        if d:
            folder = next(r.folder for r in self.mm().sync() if r.name == name)
            self._do(lambda: export_archive(folder, Path(d)), "Saved {out}.")

    # ---- your own modules --------------------------------------------------------------------------
    def _own(self) -> Path | None:
        from recap.modules.manager import module_folder

        name = self.selected()
        try:
            return module_folder(self.ws.root, name) if name else None
        except RecapError as e:
            self.say(str(e))
            return None

    def new_module(self) -> None:
        name, ok = QInputDialog.getText(self, "recap", "Name (lower case, dashes), e.g. cell-area:")
        if ok and name.strip():
            if self._do(
                lambda: self.mm().new(name.strip(), who=default_counter_name(), add=True),
                "Created {out} from the template and added it: edit module.py, then Test and Release.",
            ):
                pass

    def test(self) -> None:
        from recap.modules.loader import builtin_folder
        from recap.modules.manager import run_module_tests

        name = self.selected()
        folder = builtin_folder(name) if name else None
        folder = folder or self._own()
        if folder:
            ok, out = run_module_tests(folder)
            self.say(("Tests pass." if ok else "Tests FAIL:") + "\n" + out.strip()[-1500:])

    def release(self) -> None:
        from recap.modules.manager import release

        folder = self._own()
        if folder is None:
            return
        version, ok = QInputDialog.getText(self, "recap", "New version (e.g. 1.0.0):")
        if ok and version.strip():
            name = self.selected()
            self._do(
                lambda: (release(folder, version.strip(), default_counter_name()), self.mm().lock(update=[name]))[0],
                "Released ({out}) and locked.",
            )

    def publish(self) -> None:
        from recap.modules.manager import publish

        folder = self._own()
        if folder is None:
            return
        repo, ok = QInputDialog.getText(self, "recap", "GitHub repository to publish to (OWNER/REPO):")
        if ok and repo.strip():
            self._do(lambda: publish(folder, repo.strip()), "Published: {out}")

    # ---- analyses ----------------------------------------------------------------------------------
    def _analysis_box(self) -> QGroupBox:
        box = QGroupBox("Run an analysis")
        lay = QVBoxLayout(box)
        row = QHBoxLayout()
        self.module_box = QComboBox()
        self.module_box.currentIndexChanged.connect(self._fill_analyses)
        self.analysis_box = QComboBox()
        self.on_box = QComboBox()
        self.on_box.addItems(["the open image", "images selected in the Images tab", "every image with results"])
        self.params = QLineEdit()
        self.params.setPlaceholderText('parameters (JSON), e.g. {"min_area": 50}')
        run = QPushButton("Run")
        run.clicked.connect(self.run_analysis)
        for w in (self.module_box, self.analysis_box, QLabel("on"), self.on_box, run):
            row.addWidget(w)
        lay.addLayout(row)
        lay.addWidget(self.params)
        self.results = C.table(["image", "numbers"])
        lay.addWidget(self.results)
        return box

    def _fill_analyses(self, *_) -> None:
        self.analysis_box.clear()
        self.analysis_box.addItems(self.module_box.currentData() or [])

    def shas(self) -> list[str]:
        on = self.on_box.currentIndex()
        if on == 0:
            return [C.STATE.sha] if C.STATE.sha else []
        if on == 1:
            win = self.parent()
            return win.images.selected_shas() if win is not None and hasattr(win, "images") else []
        return [r["sha256"] for r in self.ws.status() if r["state"] in ("up to date", "out of date")]

    def run_analysis(self) -> None:
        shas = self.shas()
        if not shas:
            return self.say("No image to run it on.")
        try:
            params = json.loads(self.params.text()) if self.params.text().strip() else {}
            out = self.mm().run_analysis(
                self.ws, self.module_box.currentText(), self.analysis_box.currentText(), shas, params
            )
        except (RecapError, ValueError) as e:
            return self.say(f"Not run: {e}")
        C.fill(self.results, [[r["image"], ", ".join(f"{k}={v}" for k, v in r["numbers"].items())] for r in out])
        self.say(f"Done: saved next to each image's results (modules/{self.module_box.currentText()}/).")

    # ---- drafts ------------------------------------------------------------------------------------
    def _drafts_box(self) -> QGroupBox:
        from qtpy.QtWidgets import QCheckBox

        box = QGroupBox("Drafts (modules the assistant is writing: they run nowhere until they are enabled)")
        lay = QVBoxLayout(box)
        row = QHBoxLayout()
        self.drafts = QComboBox()
        self.drafts.currentIndexChanged.connect(self._show_choice)
        row.addWidget(self.drafts, 1)
        for label, fn in (("Review", self.review), ("Enable...", self.enable), ("Discard", self.discard)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.auto = QCheckBox("Enable it automatically when its tests pass (asked when the assistant started it)")
        self.auto.setToolTip(
            "On: the assistant's module is enabled, as a new version, as soon as its tests pass; you need not "
            "read its code. Off: you review it and enable it yourself."
        )
        self.auto.toggled.connect(self._set_choice)
        lay.addWidget(self.auto)
        return box

    def _show_choice(self, *_) -> None:
        from recap.ai import drafts

        name = self.drafts.currentData()
        self.auto.blockSignals(True)
        self.auto.setEnabled(bool(name))
        self.auto.setChecked(bool(name) and drafts.choice(self.ws.root, name).get("enable_when_ready", False))
        self.auto.blockSignals(False)

    def _set_choice(self, on: bool) -> None:
        from recap.ai import drafts

        name = self.drafts.currentData()
        if name:
            drafts.set_choice(self.ws.root, name, on, default_counter_name())
            self.say(
                f"{name}: " + ("enabled automatically when its tests pass." if on else "you review and enable it.")
            )

    def review(self) -> ReviewDialog | None:
        name = self.drafts.currentData()
        if name:
            d = ReviewDialog(self.ws.root, name, self)
            d.show()
            return d
        return None

    def enable(self) -> None:
        from recap.ai import drafts

        name = self.drafts.currentData()
        if not name:
            return
        ok = QMessageBox.question(
            self, "recap", f"Enable {name}? Its code will run on this workspace's images. Have you reviewed it?"
        )
        if ok != QMessageBox.StandardButton.Yes:
            return
        default = drafts.next_version(self.ws.root, name)
        version, ok = QInputDialog.getText(self, "recap", "Its version:", text=default)
        if ok:
            self._do(
                lambda: drafts.enable(self.ws.root, name, version.strip() or default, default_counter_name()),
                f"{name} {{out}} enabled and locked.",
            )

    def discard(self) -> None:
        from recap.ai import drafts

        name = self.drafts.currentData()
        if name and QMessageBox.question(self, "recap", f"Delete draft {name}?") == QMessageBox.StandardButton.Yes:
            self._do(lambda: drafts.discard(self.ws.root, name), f"Draft {name} deleted.")
