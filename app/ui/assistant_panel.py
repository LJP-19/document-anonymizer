"""The "Ask for a change" chat box (0.45.0).

Type a request in plain words; the panel shows what it will change, and nothing is
applied until Apply is pressed. Understanding and changes run off the window's
thread (a request may consult the local AI model, a re-check re-scans the
document), and the panel never touches the document itself - it goes through
app.assistant, which uses the same operations as the review buttons.
"""

from __future__ import annotations

import html
from typing import Callable, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .widgets import TaskRunner

PLACEHOLDER = "e.g. change all Jane Roe to John Doe · black out all SSNs · undo"


class AssistantPanel(QWidget):
    """A chat about ONE document's changes."""

    #: A request was applied: the owner refreshes its lists and previews.
    changed = Signal()

    def __init__(self, parent: Optional[QWidget] = None, intro: str = ""):
        super().__init__(parent)
        self.assistant = None
        self.pending = None
        self._busy = False
        self.task = TaskRunner(self)

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)

        heading = QLabel("Ask for a change")
        heading.setObjectName("DocTitle")
        column.addWidget(heading)

        self.transcript = QTextBrowser()
        self.transcript.setOpenExternalLinks(False)
        self.transcript.setMinimumHeight(70)
        self.transcript.setObjectName("ChatTranscript")
        column.addWidget(self.transcript, 1)
        self._say(intro or "Tell me what to change in this document - for example "
                  "“change all Jane Roe to John Doe” or “page 4 has non-PII redacted, fix it”. "
                  "Type “help” for more. You see what will change before anything is applied.")

        actions = QHBoxLayout()
        actions.setSpacing(6)
        self.apply_button = QPushButton("Apply")
        self.apply_button.setObjectName("Primary")
        self.apply_button.clicked.connect(lambda _checked=False: self.apply())
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(lambda _checked=False: self.cancel())
        actions.addWidget(self.apply_button, 1)
        actions.addWidget(self.cancel_button)
        column.addLayout(actions)
        self._show_actions(False)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.input = QLineEdit()
        self.input.setPlaceholderText(PLACEHOLDER)
        self.input.returnPressed.connect(self.send)
        self.send_button = QPushButton("Send")
        self.send_button.clicked.connect(lambda _checked=False: self.send())
        row.addWidget(self.input, 1)
        row.addWidget(self.send_button)
        column.addLayout(row)

    # -- wiring --------------------------------------------------------------------

    def set_session(self, session, interpreter: Optional[Callable] = "default") -> None:
        from ..assistant import Assistant

        if interpreter == "default":
            from ..assistant.llm_intent import model_interpreter

            interpreter = model_interpreter
        if self.assistant is not None and self.assistant.session is session:
            return
        self.assistant = Assistant(session, interpreter=interpreter) if session is not None else None
        self.pending = None
        self._show_actions(False)

    def stop(self) -> None:
        self.task.stop()

    # -- conversation --------------------------------------------------------------

    def _say(self, text: str, who: str = "app", warning: str = "", details=()) -> None:
        colour = theme.TEXT if who == "you" else theme.TEXT_DIM
        body = html.escape(text).replace("\n", "<br>")
        if who == "you":
            block = f"<p style='margin:6px 0'><b>You:</b> {body}</p>"
        else:
            block = f"<p style='margin:6px 0; color:{colour}'>{body}</p>"
        for d in details:
            block += f"<p style='margin:0 0 0 12px; color:{theme.TEXT_DIM}'>• {html.escape(str(d))}</p>"
        if warning:
            block += f"<p style='margin:2px 0 6px 0; color:{theme.WARN}'>⚠ {html.escape(warning)}</p>"
        self.transcript.append(block)
        bar = self.transcript.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _show_actions(self, visible: bool) -> None:
        self.apply_button.setVisible(visible)
        self.cancel_button.setVisible(visible)

    def _set_busy(self, busy: bool, text: str = "") -> None:
        self._busy = busy
        self.input.setEnabled(not busy)
        self.send_button.setEnabled(not busy)
        self.apply_button.setEnabled(not busy)
        if busy and text:
            self.send_button.setText("…")
            self.input.setPlaceholderText(text)
        else:
            self.send_button.setText("Send")
            self.input.setPlaceholderText(PLACEHOLDER)

    def send(self, text: Optional[str] = None) -> None:
        text = (text if text is not None else self.input.text()).strip()
        if not text or self._busy:
            return
        self.input.clear()
        self._say(text, who="you")
        if self.assistant is None:
            self._say("Open and analyse a document first.")
            return
        self.pending = None
        self._show_actions(False)
        self._set_busy(True, "Working out what you mean…")
        self.task.run(lambda: self.assistant.propose(text), self._on_proposal, self._on_error)

    def _on_proposal(self, proposal) -> None:
        self._set_busy(False)
        self._say(proposal.summary, details=proposal.details, warning=proposal.warning)
        if proposal.apply is not None:
            self.pending = proposal
            self._show_actions(True)
            self.apply_button.setFocus()

    def _on_error(self, message: str) -> None:
        self._set_busy(False)
        self._say(f"That did not work: {message}")

    def apply(self) -> None:
        proposal, self.pending = self.pending, None
        self._show_actions(False)
        if proposal is None or proposal.apply is None:
            return
        self._set_busy(True, "Applying…")
        self.task.run(proposal.apply, self._on_applied, self._on_error)

    def _on_applied(self, message: str) -> None:
        self._set_busy(False)
        self._say(str(message))
        self.changed.emit()

    def cancel(self) -> None:
        if self.pending is not None:
            self._say("Cancelled - nothing was changed.")
        self.pending = None
        self._show_actions(False)
