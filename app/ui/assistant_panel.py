"""The "Ask for a change" chat (0.45.0; one header bar + bubbles in 0.45.1).

Type a request in plain words; the panel shows what it will change, and nothing is
applied until Apply is pressed. Understanding and changes run off the window's
thread (a request may consult the local AI model, a re-check re-scans the
document), and the panel never touches the document itself - it goes through
app.assistant, which uses the same operations as the review buttons.

Layout: ONE header bar (click to minimise / open, remembered), the conversation as
chat bubbles on the panel's own background, and ONE input box. The conversation
used to be drawn like a text box, with grey example text that read as a
placeholder - which looked like a second place to type.
"""

from __future__ import annotations

import html
from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .widgets import TaskRunner

PLACEHOLDER = "Type a request, e.g. change all Jane Roe to John Doe"
TITLE = "Ask for a change"


def _saved_collapsed() -> bool:
    try:
        from .. import settings

        return bool(settings.get("chat_collapsed", False))
    except Exception:  # noqa: BLE001 - a preference, never fatal
        return False


class AssistantPanel(QWidget):
    """A chat about ONE document's changes."""

    #: A request was applied: the owner refreshes its lists and previews.
    changed = Signal()

    def __init__(self, parent: Optional[QWidget] = None, intro: str = "", body_height: int = 220):
        super().__init__(parent)
        self.assistant = None
        self.pending = None
        self._busy = False
        self.body_height = body_height
        self.task = TaskRunner(self)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        # One bar: the title and the minimise arrow. Click anywhere on it.
        self.header = QPushButton()
        self.header.setObjectName("ChatHeader")
        self.header.setCursor(Qt.PointingHandCursor)
        self.header.clicked.connect(lambda _checked=False: self.set_collapsed(not self.collapsed))
        outer.addWidget(self.header)

        self.body = QWidget()
        column = QVBoxLayout(self.body)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        outer.addWidget(self.body)

        self.transcript = QTextBrowser()
        self.transcript.setObjectName("ChatTranscript")
        self.transcript.setOpenExternalLinks(False)
        self.transcript.setFrameShape(QFrame.NoFrame)
        self.transcript.setFocusPolicy(Qt.NoFocus)
        self.transcript.setMinimumHeight(60)
        column.addWidget(self.transcript, 1)
        self._say(intro or "Tell me what to change in this document - for example "
                  "“change all Jane Roe to John Doe” or “page 4 has non-PII redacted, "
                  "fix it”. Type “help” for more. You see what will change before "
                  "anything is applied.")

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
        self.send_button.setObjectName("Primary")
        self.send_button.clicked.connect(lambda _checked=False: self.send())
        row.addWidget(self.input, 1)
        row.addWidget(self.send_button)
        column.addLayout(row)

        self.collapsed = False
        self.body.setMaximumHeight(self.body_height)
        self.set_collapsed(_saved_collapsed(), animate=False, remember=False)

    # -- minimise ------------------------------------------------------------------

    def set_collapsed(self, collapsed: bool, animate: bool = True, remember: bool = True) -> None:
        """Fold the chat down to its header bar, or open it again."""
        from . import motion

        self.collapsed = bool(collapsed)
        self.header.setText(("▸  " if self.collapsed else "▾  ") + TITLE)
        self.header.setToolTip("Open the chat" if self.collapsed else "Minimise the chat")
        if animate and self.isVisible():
            motion.reveal(self.body, not self.collapsed, self.body_height)
        else:
            self.body.setMaximumHeight(self.body_height)
            self.body.setVisible(not self.collapsed)
        if not self.collapsed and animate:
            self.input.setFocus()
        if remember:
            try:
                from .. import settings

                settings.put("chat_collapsed", self.collapsed)
            except Exception:  # noqa: BLE001 - a preference, never fatal
                pass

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
        """One chat bubble: yours on the right in the accent tint, the app's on the left."""
        body = html.escape(text).replace("\n", "<br>")
        for d in details:
            body += f"<br><span style='color:{theme.TEXT_DIM}'>• {html.escape(str(d))}</span>"
        if warning:
            body += f"<br><span style='color:{theme.WARN}'>⚠ {html.escape(warning)}</span>"
        if who == "you":
            colour, left, right = theme.rgba(theme.ACCENT, 0.22), "18%", ""
        else:
            colour, left, right = theme.SURFACE_3, "", "12%"
        spacer_l = f"<td width='{left}'></td>" if left else ""
        spacer_r = f"<td width='{right}'></td>" if right else ""
        align = "right" if who == "you" else "left"
        bubble = (
            f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-top:6px'><tr>{spacer_l}"
            f"<td align='{align}'><table cellspacing='0' cellpadding='8' "
            f"style='background-color:{colour};'><tr><td style='color:{theme.TEXT}'>{body}</td></tr>"
            f"</table></td>{spacer_r}</tr></table>"
        )
        self.transcript.append(bubble)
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
        if self.collapsed:
            self.set_collapsed(False)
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
