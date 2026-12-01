"""The Assistant window (top bar > Assistant): chat with an AI about the open workspace.

The AI runs in a background thread; whenever it wants to change something (settings, a run) or,
with the "previews" policy, see a picture, the window asks you and the AI waits for the answer.
The first time, the window asks what the AI may see (the data policy; numbers only by default).
"""

from __future__ import annotations

import html
import threading
from pathlib import Path

from qtpy.QtCore import QObject, Qt, QThread, Signal
from qtpy.QtGui import QDesktopServices
from qtpy.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from recap.ai import config
from recap.counts import default_counter_name
from recap.errors import RecapError
from recap.gui import common as C


class PolicyDialog(QDialog):
    """What the AI may see (asked the first time; changeable later)."""

    def __init__(self, current: str | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("recap: what may the AI see?")
        lay = QVBoxLayout(self)
        intro = QLabel(
            "The assistant sends what it reads to the AI provider you chose (unless it runs on this "
            "computer, like Ollama). Choose what it may read. recap enforces this in its tools."
        )
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.group = QButtonGroup(self)
        for k, text in config.POLICY_TEXT.items():
            b = QRadioButton(text + (" (recommended)" if k == "numbers" else ""))
            b.setProperty("policy", k)
            b.setChecked(k == (current or "numbers"))
            self.group.addButton(b)
            lay.addWidget(b)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def choice(self) -> str:
        return self.group.checkedButton().property("policy")


class SettingsDialog(QDialog):
    """Connection details: model, Azure/Ollama endpoint, Microsoft tenant and app ID."""

    def __init__(self, s: config.AISettings, parent=None):
        from recap.ai.providers import PROVIDERS

        super().__init__(parent)
        self.setWindowTitle("recap: AI settings")
        form = QFormLayout(self)
        p = PROVIDERS[s.provider]
        help_ = QLabel(p.help or p.label)
        help_.setWordWrap(True)
        form.addRow(help_)
        self.fields = {}
        for key, label, tip in (
            ("model", "Model (or Azure deployment)", f"Empty: {p.default_model or 'none: give one'}"),
            ("endpoint", "Endpoint", "Azure: https://<resource>.openai.azure.com; Ollama: http://localhost:11434/v1"),
            ("api_version", "Azure API version", "Only if your IT says so"),
            ("tenant", "Microsoft tenant", "Your organisation, e.g. upmc.edu or its tenant ID"),
            ("client_id", "App (client) ID", "The app registration IT made for recap"),
        ):
            e = QLineEdit(getattr(s, key))
            e.setToolTip(tip)
            e.setPlaceholderText(tip)
            self.fields[key] = e
            form.addRow(label, e)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def apply(self, s: config.AISettings) -> None:
        for k, e in self.fields.items():
            setattr(s, k, e.text().strip())


def _local_model_installed() -> bool:
    from recap.ai import local

    try:
        return local.find_model() is not None
    except RecapError:
        return False


class ModelDialog(QDialog):
    """The built-in model: install it from a file (offline bundle, USB stick) or download it once."""

    def __init__(self, parent=None):
        from recap.ai import local

        super().__init__(parent)
        self.setWindowTitle("recap: the built-in model")
        lay = QVBoxLayout(self)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.text)
        self.progress = QLabel("")
        lay.addWidget(self.progress)
        row = QHBoxLayout()
        self.buttons = {}
        for label, fn in (
            ("From a file...", self.from_file),
            (f"Download ({local.MODEL.size / 1e9:.0f} GB)", self.download),
            ("Remove", self.remove),
            ("Check it works", self.check),
            ("Close", self.accept),
        ):
            b = QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
            self.buttons[label.split(" (")[0]] = b
        lay.addLayout(row)
        self.worker = None
        self.refresh()

    def refresh(self) -> None:
        from recap.ai import local

        st = local.status()
        self.text.setText(
            f"{st['model']}, an open model ({st['license']}) that runs on this computer: no account, no "
            "internet, nothing leaves the computer. It is slower than the online AIs and makes more mistakes.\n\n"
            + (f"Installed: {st['file']}" if st["file"] else
               f"Not installed. Choose the file {local.MODEL.file}, or the first of the two parts a recap "
               f"release comes with ({local.MODEL.file}.part1of2, the other next to it), e.g. on a USB "
               "stick; or download it once.")
            + ("" if st["llama_server"] else "\n\nllama-server (llama.cpp) is missing from this recap.")
        )  # fmt: skip
        self.buttons["Remove"].setEnabled(bool(st["file"]))

    def _run(self, fn) -> None:
        for b in self.buttons.values():
            b.setEnabled(False)
        self.worker = _Worker(fn)
        self.worker.done.connect(self._done)
        self.worker.start()

    def _say(self, step: str, done: int, total: int) -> None:
        self.bridge_progress.emit(f"{step}: {100 * done // max(total, 1)}%")

    def _done(self, r) -> None:
        for b in self.buttons.values():
            b.setEnabled(True)
        if isinstance(r, Exception):
            self.progress.setText(str(r))
        elif isinstance(r, dict) and r.get("model") is None:
            self.progress.setText(f"llama-server runs ({r['version']}); the model is not installed yet.")
        elif isinstance(r, dict):
            self.progress.setText(
                f"It works on this computer: started in {r['start_s']} s and answered with one of recap's "
                f"tools in {r['answer_s']} s."
            )
        else:
            self.progress.setText("Installed.")
        self.refresh()

    def from_file(self) -> None:
        from qtpy.QtWidgets import QFileDialog

        from recap.ai import local

        f, _ = QFileDialog.getOpenFileName(self, "The model file", "", "Model (*.gguf *.gguf.part1of*)")
        if f:
            self._start_progress()
            self._run(lambda: local.install(Path(f), self._say))

    def check(self) -> None:
        """Start the model and ask it one question with a tool, as the assistant will (a minute or two)."""
        from recap.ai import local

        self._start_progress()
        self.bridge_progress.emit("Checking: starting the model and asking it one question...")
        self._run(lambda: local.check())

    def download(self) -> None:
        from recap.ai import local

        self._start_progress()
        self._run(lambda: local.install(None, self._say))

    def _start_progress(self) -> None:
        if not hasattr(self, "bridge_progress"):
            self._sig = _Progress()
            self._sig.text.connect(self.progress.setText, Qt.ConnectionType.QueuedConnection)
            self.bridge_progress = self._sig.text

    def remove(self) -> None:
        from recap.ai import local

        if QMessageBox.question(self, "recap", "Delete the built-in model from this computer?") == (
            QMessageBox.StandardButton.Yes
        ):
            local.stop_server()
            local.remove()
            self.refresh()


class _Progress(QObject):
    text = Signal(str)


class _Bridge(QObject):
    """Questions from the AI's thread to the window, answered before the AI goes on."""

    ask = Signal(str, str, object)  # kind ("approve" / "preview" / "draft"), text, holder
    message = Signal(str)  # e.g. the Microsoft sign-in code

    def __init__(self, window):
        super().__init__()
        self.ask.connect(window._answer, Qt.ConnectionType.QueuedConnection)
        self.message.connect(window._info, Qt.ConnectionType.QueuedConnection)

    def wait_for(self, kind: str, text: str) -> bool:
        holder = {"event": threading.Event(), "answer": False}
        self.ask.emit(kind, text, holder)
        holder["event"].wait()
        return holder["answer"]


class _Worker(QThread):
    done = Signal(object)  # the answer (str) or an Exception

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as e:  # noqa: BLE001  (shown in the window)
            self.done.emit(e)


class AssistantWindow(QDialog):
    def __init__(self, parent=None, threaded: bool = True):
        from recap.ai.providers import PROVIDERS

        super().__init__(parent)
        self.setWindowTitle("recap: assistant")
        self.threaded = threaded
        self.session = None
        self.worker = None
        self.bridge = _Bridge(self)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.provider = QComboBox()
        for p in PROVIDERS.values():
            self.provider.addItem(p.label, p.id)
        self.provider.currentIndexChanged.connect(self._provider_changed)
        top.addWidget(QLabel("AI:"))
        top.addWidget(self.provider, 1)
        for label, fn in (
            ("Settings...", self.edit_settings),
            ("Sign in...", self.sign_in),
            ("What it may see...", self.edit_policy),
        ):
            b = QPushButton(label)
            b.clicked.connect(fn)
            top.addWidget(b)
            if fn == self.sign_in:
                self.sign_btn = b
        lay.addLayout(top)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: gray")
        lay.addWidget(self.status)
        split = QSplitter(Qt.Orientation.Vertical)
        self.transcript = QTextBrowser()
        self.transcript.setOpenExternalLinks(True)
        split.addWidget(self.transcript)
        side = QWidget()
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(QLabel("What the assistant did (tools):"))
        self.activity = QListWidget()
        sl.addWidget(self.activity)
        split.addWidget(side)
        split.setSizes([500, 120])
        lay.addWidget(split, 1)
        row = QHBoxLayout()
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText(
            "Ask about this workspace, e.g. 'Why does day79_03 have fewer VRC+ nuclei "
            "than my count?' or 'I need the area of each VRC+ nucleus'. Ctrl+Enter sends."
        )
        self.input.setMaximumHeight(90)
        row.addWidget(self.input, 1)
        self.send_btn = QPushButton("Send")
        self.send_btn.clicked.connect(self.send)
        row.addWidget(self.send_btn)
        new = QPushButton("New chat")
        new.clicked.connect(self.new_chat)
        row.addWidget(new)
        lay.addLayout(row)
        from qtpy.QtGui import QKeySequence, QShortcut

        QShortcut(QKeySequence("Ctrl+Return"), self.input, activated=self.send)
        s = config.load()
        self.provider.blockSignals(True)
        self.provider.setCurrentIndex(max(self.provider.findData(s.provider), 0))
        self.provider.blockSignals(False)
        self.resize(820, 760)
        self.show_status()

    # ---- settings and sign-in ----------------------------------------------------------------------
    def _provider_changed(self, *_) -> None:
        s = config.load()
        s.provider = self.provider.currentData()
        s.model = ""
        config.save(s)
        self.session = None
        self.show_status()

    def show_status(self) -> None:
        from recap.ai.auth import signed_in
        from recap.ai.providers import PROVIDERS

        s = config.load()
        p = PROVIDERS[s.provider]
        try:
            who = signed_in(s)
        except RecapError:
            who = None
        bits = [
            f"model {s.model or p.default_model or '(choose one in Settings)'}",
            f"signed in: {who}" if who else "not signed in (Sign in...)",
            "sees: " + (config.POLICY_TEXT[s.policy].lower() if s.policy else "not chosen yet"),
        ]
        if p.login == "model":
            bits[1] = "on this computer: " + (who or "the model is not installed yet (Set up the model...)")
        if not p.tools:
            bits.append("text only: recap runs the tools it asks for")
        self.status.setText(" · ".join(bits))
        self.sign_btn.setText("Set up the model..." if p.login == "model" else "Sign in...")

    def edit_settings(self) -> None:
        s = config.load()
        d = SettingsDialog(s, self)
        if d.exec():
            d.apply(s)
            config.save(s)
            self.session = None
            self.show_status()

    def edit_policy(self) -> bool:
        s = config.load()
        d = PolicyDialog(s.policy, self)
        if not d.exec():
            return False
        s.policy = d.choice()
        config.save(s)
        self.session = None
        self.show_status()
        return True

    def sign_in(self) -> None:
        from recap.ai import auth
        from recap.ai.providers import PROVIDERS

        s = config.load()
        p = PROVIDERS[s.provider]
        if p.login == "model":
            ModelDialog(self).exec()
            self.session = None
            self.show_status()
            return
        try:
            if p.login == "microsoft" or (p.login == "api_key_or_microsoft" and self._ask_microsoft()):
                self._microsoft(s)
                return
            if p.login in ("api_key", "api_key_or_microsoft"):
                key, ok = QInputDialog.getText(self, "recap", f"{p.label}: API key", QLineEdit.EchoMode.Password)
                if ok and key.strip():
                    where = auth.save_api_key(s.provider, key)
                    self._info(f"Key saved in {where}.")
            else:
                self._info(f"{p.label}: no sign-in needed.")
        except RecapError as e:
            self._info(str(e))
        self.session = None
        self.show_status()

    def _ask_microsoft(self) -> bool:
        b = QMessageBox.question(self, "recap", "Sign in with your Microsoft work account? (No: use an API key)")
        return b == QMessageBox.StandardButton.Yes

    def _microsoft(self, s) -> None:
        from recap.ai import auth

        self.worker = _Worker(lambda: auth.microsoft_login(s, self.bridge.message.emit))
        self.worker.done.connect(
            lambda r: (self._info(str(r) if isinstance(r, Exception) else f"Signed in as {r}."), self.show_status())
        )
        self.worker.start()

    def _info(self, text: str) -> None:
        if "https://" in text:  # the sign-in code: selectable, with a button to open the page
            box = QMessageBox(self)
            box.setText(text)
            box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            url = next(w for w in text.split() if w.startswith("https://"))
            box.addButton("Open the page", QMessageBox.ButtonRole.ActionRole).clicked.connect(
                lambda: QDesktopServices.openUrl(url)
            )
            box.addButton(QMessageBox.StandardButton.Ok)
            box.show()
        else:
            self._append("recap", text)

    # ---- the conversation --------------------------------------------------------------------------
    def new_chat(self) -> None:
        self.session = None
        self.transcript.clear()
        self.activity.clear()

    def _session(self):
        from recap.ai.agent import Session

        if C.STATE.workspace is None:
            raise RecapError("Open a workspace first.")
        s = config.load()
        if s.policy is None and not self.edit_policy():
            raise RecapError("Choose what the AI may see first.")
        if s.provider == "local" and not _local_model_installed():
            ModelDialog(self).exec()
            if not _local_model_installed():
                raise RecapError("The built-in model is not installed yet (Set up the model...).")
        if self.session is None or self.session.ws is not C.STATE.workspace:
            self.session = Session(
                C.STATE.workspace,
                config.load(),
                self._approve,
                self._allow_preview,
                who=default_counter_name(),
                decide_draft=self._decide_draft,
            )
        return self.session

    def _decide_draft(self, name: str, title: str, what: str, revises: str | None) -> bool:
        from recap.ai.tools import describe_draft

        text = describe_draft(name, title, what, revises)
        return self.bridge.wait_for("draft", text) if self.threaded else self._ask_draft(text)

    def _ask_draft(self, text: str) -> bool:
        box = QMessageBox(self)
        box.setWindowTitle("recap: a module from the assistant")
        box.setText(text)
        auto = box.addButton("Enable it when its tests pass", QMessageBox.ButtonRole.YesRole)
        box.addButton("Let me review it first", QMessageBox.ButtonRole.NoRole)
        box.setDefaultButton(auto)
        box.exec()
        return box.clickedButton() is auto

    def _approve(self, tool: str, args: dict) -> bool:
        import json

        from recap.ai.tools import describe_request

        text = f"The assistant wants to {describe_request(tool, args)}\n\n({tool} {json.dumps(args)})\n\nAllow it?"
        return self.bridge.wait_for("approve", text) if self.threaded else self._ask_now(text)

    def _allow_preview(self, image: str) -> bool:
        text = f"Send a small preview picture of {image} to the AI provider?"
        return self.bridge.wait_for("preview", text) if self.threaded else self._ask_now(text)

    def _ask_now(self, text: str) -> bool:
        return QMessageBox.question(self, "recap: assistant", text) == QMessageBox.StandardButton.Yes

    def _answer(self, kind: str, text: str, holder: dict) -> None:
        try:
            holder["answer"] = self._ask_draft(text) if kind == "draft" else self._ask_now(text)
        finally:
            holder["event"].set()

    def send(self) -> None:
        text = self.input.toPlainText().strip()
        if not text or (self.worker is not None and self.worker.isRunning()):
            return
        try:
            session = self._session()
        except RecapError as e:
            self._append("recap", str(e))
            return
        self.input.clear()
        self._append("you", text)
        self.send_btn.setEnabled(False)
        self.send_btn.setText("Thinking...")
        start = len(session.events)
        if not self.threaded:
            try:
                self._finish(session.send(text), session, start)
            except Exception as e:  # noqa: BLE001
                self._finish(e, session, start)
            return
        self.worker = _Worker(lambda: session.send(text))
        self.worker.done.connect(lambda r: self._finish(r, session, start))
        self.worker.start()

    def _finish(self, result, session, start: int) -> None:
        for e in session.events[start:]:
            self.activity.addItem(e)
        if isinstance(result, Exception):
            msg = str(result) if isinstance(result, RecapError) else f"{type(result).__name__}: {result}"
            self._append("recap", f"The AI could not answer: {msg}")
        else:
            self._append("assistant", result)
            C.STATE.changed()  # (it may have changed settings or run images)
        self.send_btn.setEnabled(True)
        self.send_btn.setText("Send")

    def _append(self, who: str, text: str) -> None:
        colour = {"you": "#6fa8dc", "assistant": "#93c47d", "recap": "#e8a33d"}[who]
        body = html.escape(text).replace("\n", "<br>")
        self.transcript.append(f"<p><b style='color:{colour}'>{who}</b><br>{body}</p>")
