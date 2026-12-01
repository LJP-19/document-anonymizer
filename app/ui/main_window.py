"""Main window: a tabbed batch workspace.

    add files or a folder
        -> one tab per document
        -> review each, then Approve or Dismiss it
        -> approved documents appear in the queue
        -> Process writes them to the output folder
        -> a summary shows what changed, beside the redacted preview

Nothing is written until Process is pressed, and Start over never touches files
already written.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import weakref

import logging

import shiboken6

from PySide6.QtCore import (
    QObject,
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QButtonGroup,
    QDialog,
    QFileDialog,
    QGraphicsOpacityEffect,
    QGridLayout,
    QSizePolicy,
    QSplitter,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..batch import Batch, BatchItem, BatchProgress, ItemState
from ..decisions.manager import DecisionState, OccurrenceGroup
from ..session import Status
from ..version import APP_NAME, __version__
from . import theme
from .dialogs import AddPiiDialog, EditDetectionDialog, FindResultsDialog, LeftoversDialog, UnreviewedPrompt
from . import motion
from .assistant_panel import AssistantPanel
from .widgets import KEEP, REDACT, DetectionCard, DocumentView, TaskRunner, stop_all_runners

log = logging.getLogger(__name__)


def _build_summary() -> str:
    """Version and active layers, on screen at all times.

    Several rounds of bug reports turned out to be an older binary. The running
    version must never be something the user has to go looking for.
    """
    from ..detection.auditor import llm_audit_enabled
    from ..detection.gliner import GlinerDetector

    layers = ["rules", "layout"]
    try:
        if GlinerDetector().available:
            layers.append("GLiNER")
    except Exception:  # noqa: BLE001
        pass
    try:
        if llm_audit_enabled():
            layers.append("LLM review")
    except Exception:  # noqa: BLE001
        pass
    return f"v{__version__} \u00b7 {' + '.join(layers)} \u00b7 runs entirely on this machine"

ICON_PATH = Path(__file__).resolve().parents[2] / "resources" / "icons" / "app.svg"


_ANIMATIONS: "weakref.WeakSet[QPropertyAnimation]" = weakref.WeakSet()


def stop_all_animations() -> None:
    """Stop every fade. An animation driving a destroyed widget's effect is a
    use-after-free, which shows up as an intermittent bus error."""
    for animation in list(_ANIMATIONS):
        try:
            if shiboken6.isValid(animation):
                animation.stop()
        except (RuntimeError, ReferenceError):
            pass
    motion.stop_all()


def slide_in(widget: QWidget, distance: int = 14, duration: int = 190) -> None:
    """Nudge a widget into place. Used when a list is rebuilt."""
    if not shiboken6.isValid(widget):
        return
    start = widget.pos()
    animation = QPropertyAnimation(widget, b"pos", widget)
    animation.setDuration(duration)
    animation.setStartValue(start + QPoint(0, distance))
    animation.setEndValue(start)
    animation.setEasingCurve(QEasingCurve.OutCubic)
    animation.start(QPropertyAnimation.DeleteWhenStopped)
    widget._slide = animation


def flash(widget: QWidget, colour: str, duration: int = 420) -> None:
    """Briefly tint a widget so a decision is visibly acknowledged."""
    if not shiboken6.isValid(widget):
        return
    motion.glow(widget, colour)
    original = widget.styleSheet()
    widget.setStyleSheet(original + f"\n#Card {{ border-color: {colour}; }}")
    QTimer.singleShot(
        duration,
        lambda: widget.setStyleSheet(original) if shiboken6.isValid(widget) else None,
    )


def fade_in(widget: QWidget, duration: int = 230) -> None:
    """A short fade so panels appear rather than snap into place.

    A fade already running is stopped and cleared first. Restarting one on top
    of another can leave the opacity effect attached at a partial value, which
    shows up as a permanently dimmed panel.
    """
    running = getattr(widget, "_fade", None)
    if running is not None:
        running.stop()
        widget.setGraphicsEffect(None)
        widget._fade = None

    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", widget)
    animation.setDuration(duration)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.OutCubic)
    def _clear() -> None:
        widget.setGraphicsEffect(None)
        widget._fade = None

    animation.finished.connect(_clear)
    _ANIMATIONS.add(animation)
    animation.start(QPropertyAnimation.DeleteWhenStopped)
    widget._fade = animation  # hold a reference so it is not collected mid-run


class DocumentTab(QWidget):
    """Review surface for a single document."""

    changed = Signal()

    def __init__(self, item: BatchItem):
        super().__init__()
        self.item = item
        self.zoom = 1.0
        self.view_mode = "split"
        self.filter_mode = "flagged"
        self.search_text = ""
        self.selected_key: Optional[tuple] = None
        self.cards: list[DetectionCard] = []
        self._placeholder: Optional[QLabel] = None

        self.original_task = TaskRunner(self)
        self.preview_task = TaskRunner(self)
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(140)
        self._preview_timer.timeout.connect(self._refresh_preview)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(1)
        self.sidebar = self._sidebar()
        self.final_review = False
        splitter.addWidget(self.sidebar)
        self.final_sidebar = self._final_review_sidebar()
        self.final_sidebar.setVisible(False)
        splitter.addWidget(self.final_sidebar)
        splitter.addWidget(self._viewer())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([380, 1000])
        self.splitter = splitter
        layout.addWidget(splitter)

    @property
    def session(self):
        return self.item.session

    # -- construction ------------------------------------------------------

    def _sidebar(self) -> QWidget:
        side = QWidget()
        side.setObjectName("Sidebar")
        side.setMinimumWidth(300)
        side.setMaximumWidth(560)
        side.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        column = QVBoxLayout(side)
        column.setContentsMargins(14, 14, 14, 12)
        column.setSpacing(10)

        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search detected values\u2026")
        self.search_box.textChanged.connect(self._on_search)
        column.addWidget(self.search_box)

        chips = QGridLayout()
        chips.setSpacing(6)
        self.chip_group = QButtonGroup(self)
        self.chips: dict[str, QPushButton] = {}
        for index, (key, label) in enumerate((
            ("flagged", "To review"), ("unlabelled", "Unlabelled"),
            ("reviewed", "Done"), ("all", "All"), ("kept", "Kept")
        )):
            chip = QPushButton(label)
            chip.setObjectName("Chip")
            chip.setCheckable(True)
            chip.clicked.connect(lambda _c=False, k=key: self.set_filter(k))
            self.chip_group.addButton(chip)
            self.chips[key] = chip
            chip.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            # Two per row, so a narrow panel wraps rather than clipping.
            chips.addWidget(chip, index // 3, index % 3)
        self.chips["flagged"].setChecked(True)
        column.addLayout(chips)

        self.list_area = QScrollArea()
        self.list_area.setWidgetResizable(True)
        self.list_host = QWidget()
        self.list_layout = QVBoxLayout(self.list_host)
        self.list_layout.setContentsMargins(0, 0, 6, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.addStretch(1)
        self.list_area.setWidget(self.list_host)
        column.addWidget(self.list_area, 1)

        bulk = QHBoxLayout()
        bulk.setSpacing(6)
        redact_all = QPushButton("Redact everything")
        redact_all.clicked.connect(self.redact_all)
        undo = QPushButton("Undo")
        undo.clicked.connect(self.undo)
        keep_all = QPushButton("Keep everything")
        keep_all.setToolTip("Leave every detected value in the document unchanged")
        keep_all.clicked.connect(self.keep_all)
        add_missed = QPushButton("Add missed item\u2026")
        add_missed.clicked.connect(self.add_missed)
        bulk.addWidget(redact_all, 1)
        bulk.addWidget(keep_all, 1)
        bulk.addWidget(add_missed)
        bulk.addWidget(undo)
        column.addLayout(bulk)

        # 0.45.0: plain-language requests ("change all X to Y", "black out the
        # SSNs", "page 4 has non-PII redacted, fix it"). One panel per document;
        # it moves into the final-review sidebar when that is shown.
        self.ask_button = QPushButton("Ask for a change\u2026")
        self.ask_button.setCheckable(True)
        self.ask_button.setToolTip("Type what you want changed, in your own words")
        self.ask_button.toggled.connect(lambda on: motion.reveal(self.assistant_panel, on, 230))
        column.addWidget(self.ask_button)
        self.assistant_panel = AssistantPanel(side)
        self.assistant_panel.setVisible(False)
        self.assistant_panel.setMinimumHeight(200)
        self.assistant_panel.setMaximumHeight(230)
        self.assistant_panel.changed.connect(self._after_assistant_change)
        self._review_column = column
        column.addWidget(self.assistant_panel)

        decide = QHBoxLayout()
        decide.setSpacing(6)
        self.approve_button = QPushButton("Approve for processing")
        self.approve_button.setObjectName("Primary")
        self.approve_button.clicked.connect(self.approve)
        self.dismiss_button = QPushButton("Dismiss")
        self.dismiss_button.clicked.connect(self.dismiss)
        decide.addWidget(self.approve_button, 1)
        decide.addWidget(self.dismiss_button)
        column.addLayout(decide)
        return side

    def _final_review_sidebar(self) -> QWidget:
        """Every detected item, listed for a last check - not the full working
        panel. Each row still supports Keep / Redact / Edit, same as review."""
        side = QWidget()
        side.setObjectName("Sidebar")
        side.setMinimumWidth(300)
        side.setMaximumWidth(560)
        side.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        column = QVBoxLayout(side)
        column.setContentsMargins(14, 14, 14, 12)
        column.setSpacing(10)

        heading = QLabel("Final review")
        heading.setObjectName("DocTitle")
        column.addWidget(heading)

        self.final_summary = QLabel("")
        self.final_summary.setObjectName("CardMeta")
        self.final_summary.setWordWrap(True)
        column.addWidget(self.final_summary)

        # Run automatically on entering final review: anything still readable of a
        # value being changed elsewhere is the last thing to catch before writing.
        self.final_leftovers = QPushButton("")
        self.final_leftovers.setObjectName("Warning")
        self.final_leftovers.setVisible(False)
        self.final_leftovers.clicked.connect(self.check_leftovers)
        column.addWidget(self.final_leftovers)

        self.final_list_area = QScrollArea()
        self.final_list_area.setWidgetResizable(True)
        self.final_list_host = QWidget()
        self.final_list_layout = QVBoxLayout(self.final_list_host)
        self.final_list_layout.setContentsMargins(0, 0, 6, 0)
        self.final_list_layout.setSpacing(8)
        self.final_list_layout.addStretch(1)
        self.final_list_area.setWidget(self.final_list_host)
        column.addWidget(self.final_list_area, 1)
        self._final_column = column
        self._final_panel_index = column.count()

        self.process_here_button = QPushButton("Process \u2192")
        self.process_here_button.setEnabled(False)
        self.process_here_button.setObjectName("Primary")
        column.addWidget(self.process_here_button)
        return side

    def rebuild_final_list(self) -> None:
        """Every group, in one list, still editable - the last chance to change
        anything before Process is pressed.

        takeAt() detaches a widget from the layout IMMEDIATELY, before
        deleteLater() actually frees it on the next event loop turn. A rapid
        second rebuild (a decision made right after entering final review, in
        the same call stack) that instead trusted layout.count() to already
        reflect an old removeWidget()/deleteLater() call touched a widget mid
        deletion and crashed the process.
        """
        while self.final_list_layout.count() > 1:
            item = self.final_list_layout.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.deleteLater()

        groups = self.groups()
        redacted = len([g for g in groups if self._state_of(g) is not KEEP])
        kept = len([g for g in groups if self._state_of(g) is KEEP])
        self.final_summary.setText(
            f"{len(groups)} distinct value(s) \u00b7 {redacted} will be pseudonymized "
            f"\u00b7 {kept} kept as-is. Anything here can still be changed."
        )
        for group in groups:
            card = DetectionCard(group, self._state_of(group), group.needs_review, True)
            card.selected.connect(self.select_group)
            card.decided.connect(self.decide_group)
            card.set_selected((group.pii_type, group.normalized) == self.selected_key)
            self.final_list_layout.insertWidget(self.final_list_layout.count() - 1, card)

        # "Process (#)" only once at least one item has actually been decided
        # here - not a static label that implies readiness before anything
        # has been approved in this pass.
        decided = len([g for g in groups if self._is_reviewed(g)])
        self.process_here_button.setEnabled(decided > 0)
        self.process_here_button.setText(
            f"Process ({decided}) \u2192" if decided else "Process \u2192"
        )

    def _viewer(self) -> QWidget:
        wrapper = QWidget()
        column = QVBoxLayout(wrapper)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)

        toolbar = QWidget()
        toolbar.setObjectName("Toolbar")
        toolbar.setFixedHeight(48)
        bar = QHBoxLayout(toolbar)
        bar.setContentsMargins(14, 8, 14, 8)
        bar.setSpacing(6)

        self.view_buttons: dict[str, QPushButton] = {}
        group = QButtonGroup(self)
        for key, label in (
            ("original", "Original"), ("redacted", "Redacted"), ("split", "Side by side")
        ):
            button = QPushButton(label)
            button.setObjectName("Chip")
            button.setCheckable(True)
            button.clicked.connect(lambda _c=False, k=key: self.set_view(k))
            group.addButton(button)
            self.view_buttons[key] = button
            bar.addWidget(button)
        self.view_buttons["split"].setChecked(True)
        bar.addSpacing(16)

        self.page_spin = QSpinBox()
        self.page_spin.setMinimum(1)
        self.page_spin.setFixedWidth(62)
        self.page_spin.valueChanged.connect(lambda v: self.go_page(v - 1))
        self.page_total = QLabel("of 0")
        self.page_total.setObjectName("CardMeta")
        bar.addWidget(self.page_spin)
        bar.addWidget(self.page_total)
        bar.addStretch(1)

        self.zoom_label = QLabel("100%")
        self.zoom_label.setObjectName("CardMeta")
        self.zoom_label.setFixedWidth(38)
        self.zoom_slider = QSlider(Qt.Horizontal)
        self.zoom_slider.setFixedWidth(130)
        self.zoom_slider.setRange(50, 300)
        self.zoom_slider.setValue(100)
        self.zoom_slider.valueChanged.connect(self._on_zoom)
        bar.addWidget(self.zoom_label)
        bar.addWidget(self.zoom_slider)
        column.addWidget(toolbar)

        manual = QWidget()
        manual.setObjectName("Toolbar")
        manual.setFixedHeight(46)
        strip = QHBoxLayout(manual)
        strip.setContentsMargins(14, 8, 14, 8)
        strip.setSpacing(6)

        self.search_doc = QLineEdit()
        self.search_doc.setPlaceholderText("Find text in the document\u2026")
        # Enter LOOKS; it never changes anything. (It used to pseudonymize every match.)
        self.search_doc.returnPressed.connect(self.find_in_document)
        self.search_doc.textChanged.connect(self._on_find_text_changed)
        strip.addWidget(self.search_doc, 1)

        find_button = QPushButton("Find")
        find_button.setToolTip("Show every occurrence and whether it is detected. Changes nothing.")
        find_button.clicked.connect(self.find_in_document)
        strip.addWidget(find_button)
        self.find_button = find_button
        self._find_dialog = None
        self._find_hits = []

        find_pseudo = QPushButton("Pseudonymize")
        find_pseudo.clicked.connect(self.search_and_pseudonymize)
        find_black = QPushButton("Black out")
        find_black.clicked.connect(self.search_and_blackout)
        strip.addWidget(find_pseudo)
        strip.addWidget(find_black)

        self.leftovers_button = QPushButton("Check leftovers")
        self.leftovers_button.setToolTip(
            "Is any occurrence of a value being changed still readable somewhere?\n"
            "Checks every value and each part of a person's name, on every page. Changes nothing."
        )
        self.leftovers_button.clicked.connect(self.check_leftovers)
        strip.addWidget(self.leftovers_button)
        self._leftovers_dialog = None

        self.final_button = QPushButton("Go to final review \u203a")
        self.final_button.setObjectName("Primary")
        self.final_button.setCheckable(True)
        self.final_button.toggled.connect(self.set_final_review)
        strip.addWidget(self.final_button)

        self.box_button = QPushButton("Draw blackout box")
        self.box_button.setObjectName("Chip")
        self.box_button.setCheckable(True)
        self.box_button.toggled.connect(self.set_box_mode)
        strip.addWidget(self.box_button)
        column.addWidget(manual)

        canvases = QWidget()
        row = QHBoxLayout(canvases)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(1)
        self.left_canvas = DocumentView("original")
        self.right_canvas = DocumentView("anonymized preview")
        row.addWidget(self.left_canvas)
        row.addWidget(self.right_canvas)
        for a, b in ((self.left_canvas, self.right_canvas), (self.right_canvas, self.left_canvas)):
            a.verticalScrollBar().valueChanged.connect(b.verticalScrollBar().setValue)
        self.left_canvas.region_drawn.connect(self.on_region_drawn)
        self.right_canvas.undo_requested.connect(self.on_undo_requested)
        column.addWidget(canvases, 1)
        return wrapper

    # -- population --------------------------------------------------------

    def populate(self) -> None:
        if not self.session or not self.session.document:
            return
        total = self.session.document.page_count
        self.page_spin.setMaximum(max(1, total))
        self.page_total.setText(f"of {total}")
        self.assistant_panel.set_session(self.session)
        self.rebuild_cards()
        self.rebuild_views()
        fade_in(self)

    def groups(self) -> list[OccurrenceGroup]:
        if not self.session or not self.session.detection:
            return []
        return self.session.decisions.occurrence_groups(self.session.candidates)

    def _state_of(self, group: OccurrenceGroup) -> DecisionState:
        return self.session.decisions.state(group.candidates[0])

    def _is_unlabelled(self, group: OccurrenceGroup) -> bool:
        """Found, but nothing could say what it is - so nothing replaces it."""
        from ..detection.types import PiiType

        return group.pii_type is PiiType.UNCLASSIFIED_GROUP_VALUE

    def _is_reviewed(self, group: OccurrenceGroup) -> bool:
        return all(self.session.decisions.is_reviewed(c) for c in group.candidates)

    def visible_groups(self) -> list[OccurrenceGroup]:
        groups = self.groups()
        if self.filter_mode == "unlabelled":
            groups = [g for g in groups if self._is_unlabelled(g)]
        elif self.filter_mode == "flagged":
            groups = [g for g in groups if not self._is_reviewed(g) and not self._is_unlabelled(g)]
        elif self.filter_mode == "reviewed":
            groups = [g for g in groups if self._is_reviewed(g)]
        elif self.filter_mode == "kept":
            groups = [g for g in groups if self._state_of(g) is KEEP]
        if self.search_text:
            needle = self.search_text.lower()
            groups = [
                g for g in groups
                if needle in g.display.lower() or needle in g.pii_type.value.lower()
            ]
        return groups

    def _clear_cards(self) -> None:
        for card in self.cards:
            card.setParent(None)
            card.deleteLater()
        self.cards = []
        if self._placeholder is not None:
            self._placeholder.setParent(None)
            self._placeholder.deleteLater()
            self._placeholder = None

    def rebuild_cards(self) -> None:
        self._clear_cards()
        groups = self.visible_groups()
        if not groups:
            message = {
                "flagged": "Everything here has been reviewed.",
                "unlabelled": (
                    "Nothing unidentified. Every detected value has a type, so every "
                    "one has a matching replacement."
                ),
                "reviewed": "Nothing reviewed yet. Tick an item to move it here.",
                "kept": "Nothing is being kept \u2014 every detection will be pseudonymized.",
                "all": "No detections. If that looks wrong, the page may need OCR.",
            }[self.filter_mode]
            placeholder = QLabel(message)
            placeholder.setObjectName("EmptyState")
            placeholder.setWordWrap(True)
            placeholder.setAlignment(Qt.AlignCenter)
            self.list_layout.insertWidget(0, placeholder)
            self._placeholder = placeholder
        else:
            for group in groups:
                card = DetectionCard(
                    group, self._state_of(group), group.needs_review, self._is_reviewed(group)
                )
                card.selected.connect(self.select_group)
                card.decided.connect(self.decide_group)
                card.reviewed_changed.connect(self.mark_reviewed)  # kept for the API
                card.page_clicked.connect(self.jump_to_page)
                card.set_selected((group.pii_type, group.normalized) == self.selected_key)
                self.list_layout.insertWidget(self.list_layout.count() - 1, card)
                self.cards.append(card)
            fade_in(self.list_host, 140)
            slide_in(self.list_host, 10, 170)
        self._update_chips()
        self.changed.emit()

    def _update_chips(self) -> None:
        groups = self.groups()
        flagged = len(
            [g for g in groups if not self._is_reviewed(g) and not self._is_unlabelled(g)]
        )
        reviewed = len([g for g in groups if self._is_reviewed(g)])
        kept = len([g for g in groups if self._state_of(g) is KEEP])
        unlabelled = len([g for g in groups if self._is_unlabelled(g)])
        self.chips["unlabelled"].setText(f"Unlabelled \u00b7 {unlabelled}")
        self.chips["flagged"].setText(f"To review \u00b7 {flagged}")
        self.chips["reviewed"].setText(f"Done \u00b7 {reviewed}")
        self.chips["all"].setText(f"All \u00b7 {len(groups)}")
        self.chips["kept"].setText(f"Kept \u00b7 {kept}")

    # -- interaction -------------------------------------------------------

    def set_filter(self, mode: str) -> None:
        self.filter_mode = mode
        if not self.chips[mode].isChecked():
            self.chips[mode].setChecked(True)
        self.rebuild_cards()

    def _on_search(self, text: str) -> None:
        self.search_text = text.strip()
        self.rebuild_cards()

    def select_group(self, group: OccurrenceGroup, scroll: bool = True) -> None:
        self.selected_key = (group.pii_type, group.normalized)
        for card in self.cards:
            card.set_selected((card.group.pii_type, card.group.normalized) == self.selected_key)
        first = group.candidates[0]
        self.rebuild_views()
        if scroll:
            # Same reason as jump_to_page: the views were just rebuilt.
            QTimer.singleShot(0, lambda: self._scroll_both(first.page_no, first.rect))
            QTimer.singleShot(180, lambda: self._scroll_both(first.page_no, first.rect))

    def jump_to_page(self, group: OccurrenceGroup, page_no: int) -> None:
        """Show the value's pages, then scroll to the one that was clicked.

        select_group rebuilds both scrollers, and a widget that has not been
        laid out yet reports position 0 - so the scroll has to wait a turn.
        """
        self.select_group(group, scroll=False)
        QTimer.singleShot(0, lambda: self._scroll_both(page_no))
        QTimer.singleShot(180, lambda: self._scroll_both(page_no))

    def _pdf_rect(self, page_no: int, rect):
        """Model rect -> the PDF's own coordinates, which the canvases draw in.
        Differs only on a page read in a rotated frame (document/frame.py)."""
        if rect is None or not self.session or not self.session.document:
            return rect
        pages = self.session.document.pages
        return pages[page_no].to_pdf_rect(tuple(rect)) if 0 <= page_no < len(pages) else rect

    def _model_rect(self, page_no: int, rect):
        """A rect from the canvas (PDF coordinates) -> model coordinates."""
        if rect is None or not self.session or not self.session.document:
            return rect
        pages = self.session.document.pages
        return pages[page_no].to_model_rect(tuple(rect)) if 0 <= page_no < len(pages) else rect

    def _scroll_both(self, page_no: int, rect=None) -> None:
        if not shiboken6.isValid(self):
            return
        rect = self._pdf_rect(page_no, rect)
        self.left_canvas.scroll_to_page(page_no, rect, self.zoom)
        self.right_canvas.scroll_to_page(page_no, rect, self.zoom)
        if self.page_spin.value() != page_no + 1:
            self.page_spin.blockSignals(True)
            self.page_spin.setValue(page_no + 1)
            self.page_spin.blockSignals(False)

    def clear_focus(self) -> None:
        self.selected_key = None
        for card in self.cards:
            card.set_selected(False)
        self.rebuild_views()

    def _flash_card(self, group: OccurrenceGroup, colour: str) -> None:
        for card in self.cards:
            if (card.group.pii_type, card.group.normalized) == (group.pii_type, group.normalized):
                flash(card, colour)
                break

    def decide_group(self, group: OccurrenceGroup, state: DecisionState) -> None:
        if state is DecisionState.EDITED:
            current = self.session.registry.lookup(group.pii_type, group.normalized)
            dialog = EditDetectionDialog(
                self,
                original=group.display,
                pii_type=group.pii_type,
                replacement=current.pseudonym if current else "",
            )
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            from .dialogs import coerce_type

            new_type, replacement, apply_all = dialog.result_values()
            new_type = coerce_type(new_type)
            edited_value = dialog.edited_value()

            # The detected span itself can be wrong. Correcting it re-adds the
            # value as the user typed it and drops the bad span.
            if edited_value and edited_value.lower() != group.normalized.lower():
                self.session.decisions.set_state(group.candidates, KEEP)
                added = self.session.add_manual_text(
                    edited_value,
                    replacement=replacement or None,
                    pii_type=new_type,
                    cascade=True,
                    apply_to_same=True,
                )
                if not added:
                    QMessageBox.information(
                        self, "Not found",
                        f"\u201c{edited_value}\u201d does not appear in this document.",
                    )
                    self.session.decisions.set_state(group.candidates, REDACT)
                self._after_decision()
                return

            if apply_all:
                # A confirmed value is swept across the WHOLE document, not
                # just the occurrences already caught. Matching only against
                # existing candidates here is exactly how "Mark Lang" typed
                # correctly on page 1 stayed missed on page 3 - that page's
                # occurrence was never a candidate at all, so nothing existing
                # to match against. add_manual_text's cascade search adopts
                # every match it already knows about AND finds new ones.
                self.session.last_apply_message = ""
                targets = self.session.add_manual_text(
                    group.normalized,
                    replacement=replacement or None,
                    pii_type=new_type,
                    cascade=True,
                    apply_to_same=True,
                )
                if self.session.last_apply_message:
                    QMessageBox.information(self, "Applied to all", self.session.last_apply_message)
            else:
                targets = group.candidates
                for candidate in targets:
                    candidate.pii_type = new_type
                if replacement:
                    self.session.decisions.edit(targets, replacement)
                else:
                    # Retyping regenerates the pseudonym so it matches the new kind.
                    self.session.registry.forget(group.pii_type, group.normalized)
                    self.session.decisions.set_state(targets, REDACT)
        else:
            # The same person written another way ("Smith, John", "JOHN SMITH") is the
            # same decision; occurrences that never became candidates are found too.
            result = self.session.apply_to_entity(group.candidates[0], state, also=group.candidates)
            if result.created or result.ambiguous:
                self.setToolTip(result.message)
        # Deciding is reviewing. The item moves to Done with no extra click.
        self.session.decisions.mark_reviewed(group.candidates, True)

        # Anything co-occurring with this value - the same stacked field, the
        # same line - is already known to belong together, so a decision on
        # one carries a "reviewed" mark to the rest. This never changes their
        # OWN decision, only that they no longer need a separate look.
        if state is not DecisionState.EDITED:
            from ..detection.entity_graph import build_entity_graph

            graph = build_entity_graph(self.session.candidates, self.session.detection.groups)
            for member in group.candidates:
                for linked in graph.linked(member):
                    self.session.decisions.mark_reviewed([linked], True)

        self._flash_card(group, theme.OK if state is REDACT else theme.TEXT_FAINT)
        self._after_decision()

    def remove_group(self, group: OccurrenceGroup) -> None:
        """Drop a detection: the text stays exactly as it is.

        Different from Keep only in intent - Keep is a decision about a real
        value, this says the detector was wrong to flag it at all.
        """
        self._guard("Remove detection", lambda: self._remove_group(group))

    def _remove_group(self, group: OccurrenceGroup) -> None:
        ids = {c.id for c in group.candidates}
        self.session.decisions.set_state(group.candidates, KEEP)
        self.session.decisions.mark_reviewed(group.candidates, True)
        self.session.detection.candidates = [
            c for c in self.session.detection.candidates if c.id not in ids
        ]
        self._after_decision()

    def mark_reviewed(self, group: OccurrenceGroup, value: bool) -> None:
        self.session.decisions.mark_reviewed(group.candidates, value)
        self.rebuild_cards()

    def set_final_review(self, enabled: bool) -> None:
        """Last look before writing: manual tools, and every change dismissable.

        The detection list steps aside. What is left is the document as it will
        be written, with an x on every change, plus search, draw and add.
        """
        if enabled != getattr(self, "final_review", False):
            motion.crossfade(self)
        self.final_review = enabled
        self.sidebar.setVisible(not enabled)
        self.final_sidebar.setVisible(enabled)
        self._place_assistant(enabled)
        if enabled:
            self.rebuild_final_list()
        self.right_canvas.set_badges(enabled)
        self.set_view("redacted" if enabled else "split")
        self.final_button.setText(
            "\u2039 Back to review" if enabled else "Go to final review \u203a"
        )
        if enabled:
            self._refresh_final_leftovers()
        self.changed.emit()
        if enabled:
            fade_in(self.right_canvas, 220)

    def on_undo_requested(self, page_no: int, rect: tuple) -> None:
        """The x on a change in the preview: put that value back.

        Matched with a tolerance, not exact float equality - the rect a click
        reports has been through a widget-to-PDF coordinate conversion and a
        zoom multiply/divide round trip, and exact equality against the
        original candidate rect is not guaranteed to survive that.
        """
        def close(a: tuple, b: tuple, eps: float = 0.75) -> bool:
            return all(abs(x - y) <= eps for x, y in zip(a, b))

        rect = self._model_rect(page_no, rect)

        matches = [
            c for c in self.session.candidates
            if c.page_no == page_no and close(c.rect, rect)
        ]
        if not matches:
            return
        self.session.decisions.set_state(matches, KEEP)
        self.session.decisions.mark_reviewed(matches, True)
        self._after_decision()

    def set_box_mode(self, enabled: bool) -> None:
        self.left_canvas.set_box_mode(enabled)
        self.box_button.setText(
            "Drawing \u2014 click again to stop" if enabled else "Draw blackout box"
        )

    def on_region_drawn(self, page_no: int, rect: tuple) -> None:
        """A drawn area is blacked out: a pseudonym cannot stand in for a mark."""
        added = self.session.add_manual_region(page_no, self._model_rect(page_no, rect))
        if added is None:
            return
        self._after_decision()

    # -- find (read-only) --------------------------------------------------

    def find_in_document(self) -> None:
        self._guard("Find", self._find_in_document)

    # -- leftover check ------------------------------------------------------

    def check_leftovers(self) -> None:
        self._guard("Check leftovers", self._check_leftovers)

    def _check_leftovers(self) -> None:
        if not self.session or not self.session.detection:
            return
        leftovers = self.session.find_leftovers()
        if self._leftovers_dialog is None:
            dialog = LeftoversDialog(self)
            dialog.hit_chosen.connect(self._show_leftover)
            dialog.redact_values.connect(self._redact_leftovers)
            dialog.recheck_button.clicked.connect(self.check_leftovers)
            dialog.closed.connect(self._clear_find_highlights)
            self._leftovers_dialog = dialog
        self._leftovers_dialog.show_results(leftovers)
        self._leftovers_dialog.show()
        self._leftovers_dialog.raise_()
        self._refresh_final_leftovers(leftovers)

    def _show_leftover(self, hit) -> None:
        self._find_hits = [hit]
        if hit.page_no not in self.left_canvas.views:
            self.selected_key = None
            self.rebuild_views()
        self._set_find_highlights(0)
        QTimer.singleShot(0, lambda: self._scroll_both(hit.page_no, hit.rect))
        QTimer.singleShot(180, lambda: self._scroll_both(hit.page_no, hit.rect))

    def _redact_leftovers(self, values: list) -> None:
        def run() -> None:
            for value in values:
                self.session.add_manual_text(value)
            self._after_decision()
            self._check_leftovers()
        self._guard("Redact leftovers", run)

    def _refresh_final_leftovers(self, leftovers: Optional[list] = None) -> None:
        if not getattr(self, "final_review", False) or not self.session or not self.session.detection:
            self.final_leftovers.setVisible(False)
            return
        if leftovers is None:
            try:
                leftovers = self.session.find_leftovers()
            except Exception:  # noqa: BLE001 - a check must never block final review
                log.exception("leftover check failed")
                leftovers = []
        count = sum(len(lo.hits) for lo in leftovers)
        self.final_leftovers.setVisible(bool(count))
        self.final_leftovers.setText(
            f"\u26a0  {count} occurrence(s) of values being changed are still readable \u2014 review"
        )

    def _find_in_document(self) -> None:
        needle = self.search_doc.text().strip()
        if not needle or not self.session:
            return
        self._find_hits = self.session.search_occurrences(needle)
        if self._find_dialog is None:
            dialog = FindResultsDialog(self)
            dialog.hit_chosen.connect(self._goto_find_hit)
            dialog.redact_requested.connect(self._redact_undetected)
            dialog.closed.connect(self._clear_find_highlights)
            self._find_dialog = dialog
        self._find_dialog.show_results(needle, self._find_hits)
        self._find_dialog.show()
        self._find_dialog.raise_()
        self._set_find_highlights(0 if self._find_hits else -1)

    def _set_find_highlights(self, current: int) -> None:
        from dataclasses import replace

        shown = [replace(h, rect=self._pdf_rect(h.page_no, h.rect)) for h in self._find_hits]
        self.left_canvas.set_find_hits(shown, current)
        self.right_canvas.set_find_hits(shown, current)

    def _goto_find_hit(self, index: int) -> None:
        if not (0 <= index < len(self._find_hits)):
            return
        hit = self._find_hits[index]
        if hit.page_no not in self.left_canvas.views:
            # A selected detection narrows the view to its own pages; a hit elsewhere
            # (typically an undetected one) needs every page shown.
            self.selected_key = None
            self.rebuild_views()
        self._set_find_highlights(index)
        QTimer.singleShot(0, lambda: self._scroll_both(hit.page_no, hit.rect))
        QTimer.singleShot(180, lambda: self._scroll_both(hit.page_no, hit.rect))

    def _clear_find_highlights(self) -> None:
        self._find_hits = []
        self._set_find_highlights(-1)

    def _on_find_text_changed(self, text: str) -> None:
        if not text.strip() and self._find_hits:
            self._clear_find_highlights()

    def _redact_undetected(self, blackout: bool) -> None:
        self._search_and_add(blackout=blackout)
        if self._find_dialog is not None and self._find_dialog.isVisible():
            self._find_in_document()  # statuses change once the matches are covered

    def _search_and_add(self, blackout: bool) -> None:
        needle = self.search_doc.text().strip()
        if not needle or not self.session:
            return
        hits = self.session.find_text(needle)
        if not hits:
            QMessageBox.information(
                self, "Not found",
                f"\u201c{needle}\u201d does not appear in this document's text.\n\n"
                "If the page is a scan, its text cannot be searched.",
            )
            return
        added = self.session.add_manual_text(needle, blackout=blackout)
        if not added:
            QMessageBox.information(
                self, "Already handled", f"\u201c{needle}\u201d is already in the list."
            )
            return
        self._after_decision()
        action = "blacked out" if blackout else "pseudonymized"
        QMessageBox.information(
            self, "Added",
            f"{len(added)} occurrence(s) of \u201c{needle}\u201d will be {action}.",
        )

    def search_and_pseudonymize(self) -> None:
        self._guard('Search and pseudonymize', lambda: self._search_and_pseudonymize())

    def _search_and_pseudonymize(self) -> None:
        self._search_and_add(blackout=False)

    def search_and_blackout(self) -> None:
        self._guard('Search and black out', lambda: self._search_and_blackout())

    def _search_and_blackout(self) -> None:
        self._search_and_add(blackout=True)

    def add_missed(self) -> None:
        self._guard('Add missed item', lambda: self._add_missed())

    def _add_missed(self) -> None:
        """Let the user add a value the detectors never found."""
        if not self.session or not self.session.detection:
            return
        dialog = AddPiiDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        text, pii_type, replacement, cascade, apply_same = dialog.result_values()
        added = self.session.add_manual_text(
            text,
            replacement=replacement or None,
            pii_type=pii_type,
            cascade=cascade,
            apply_to_same=apply_same,
        )
        if not added:
            QMessageBox.information(
                self, "Not found",
                f"\u201c{text}\u201d does not appear in this document's text.\n\n"
                "Check the spelling, or the page may need OCR.",
            )
            return
        # Show it immediately. Marking it reviewed sent it straight to Done,
        # where the user could not see that anything had happened.
        self.session.decisions.mark_reviewed(added, False)
        self.set_filter("all")
        self.rebuild_views()
        self._after_decision()
        for card in self.cards:
            if card.group.normalized.lower() == added[0].normalized.lower():
                self.select_group(card.group)
                break
        QMessageBox.information(
            self, "Added",
            f"Found {len(added)} occurrence(s) of \u201c{text}\u201d on "
            f"{len({c.page_no for c in added})} page(s).",
        )

    def keep_all(self) -> None:
        self._guard("Keep everything", lambda: self._keep_all())

    def _keep_all(self) -> None:
        groups = self.groups()
        answer = QMessageBox.question(
            self,
            "Keep everything?",
            f"All {len(groups)} detected value(s) will be left in the document "
            "unchanged, and moved to Done.\n\nNothing is written until you press Process.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.session.decisions.set_state(self.session.candidates, KEEP)
        self.session.decisions.mark_reviewed(self.session.candidates, True)
        self._after_decision()

    def redact_all(self) -> None:
        self._guard('Redact everything', lambda: self._redact_all())

    def _redact_all(self) -> None:
        held = self.session.decisions.awaiting_review(self.session.candidates)
        answer = QMessageBox.question(
            self,
            "Redact everything confirmed?",
            "Every item the app confirmed as PII will be pseudonymized.\n\n"
            f"{len(held)} uncertain item(s) are NOT included: each needs your own "
            "Redact, Keep or Edit and stays readable until then.\n\n"
            "Nothing is written until you press Process.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        # Fail closed (0.42.0): a bulk button approves only what the policy
        # auto-approves; it is not a judgement on each uncertain item.
        approved = self.session.decisions.approve_auto_eligible(self.session.candidates)
        self.session.decisions.mark_reviewed(approved, True)
        self._after_decision()

    def undo(self) -> None:
        if self.session.decisions.undo():
            self._after_decision()

    def _guard(self, what: str, action) -> bool:
        """Run a review action, reporting failure instead of doing nothing.

        An exception inside a Qt slot is discarded: the button appears to work
        and nothing happens. Every user-triggered action goes through here.
        """
        try:
            action()
            return True
        except Exception as exc:  # noqa: BLE001 - surfaced to the user
            import traceback

            detail = traceback.format_exc()
            log.error("%s failed:\n%s", what, detail)
            box = QMessageBox(self)
            box.setWindowTitle("That did not work")
            box.setText(f"{what} failed.\n\nNothing was changed.")
            box.setDetailedText(detail)
            box.exec()
            return False

    def _place_assistant(self, final: bool) -> None:
        """The chat keeps its conversation (and its undo) across both sidebars."""
        panel = self.assistant_panel
        if final:
            if self._final_column.indexOf(panel) == -1:
                self._final_column.insertWidget(self._final_panel_index, panel)
            panel.setVisible(True)
        else:
            if self._review_column.indexOf(panel) == -1:
                index = self._review_column.indexOf(self.ask_button) + 1
                self._review_column.insertWidget(index, panel)
            panel.setVisible(self.ask_button.isChecked())

    def _after_assistant_change(self) -> None:
        self._after_decision()
        self.changed.emit()

    def _after_decision(self) -> None:
        """Refresh everything a decision can change.

        Only re-queueing the preview left the rendered pages stale whenever the
        set of visible pages changed - which is why edits and additions did not
        appear to do anything.
        """
        self.rebuild_cards()
        self.draw_overlays()
        if getattr(self, "final_review", False):
            self._draw_applied_badges()
            self.rebuild_final_list()
            self._refresh_final_leftovers()
        self._preview_timer.stop()
        self._refresh_preview()

    def _draw_applied_badges(self) -> None:
        """Mark every change that will actually be written, so it can be undone."""
        if not self.session or not self.session.detection:
            return
        applied = {t.candidate_id for t in self.session.plan().targets}
        by_page: dict[int, list] = {p: [] for p in self.visible_pages()}
        for candidate in self.session.candidates:
            if candidate.id in applied and candidate.page_no in by_page:
                by_page[candidate.page_no].append(
                    (self._pdf_rect(candidate.page_no, candidate.rect), "redact", False))
        for page_no, overlays in by_page.items():
            self.right_canvas.set_overlays(page_no, overlays)

    def approve(self) -> None:
        self.item.state = ItemState.APPROVED
        self.changed.emit()

    def dismiss(self) -> None:
        self.item.state = ItemState.DISMISSED
        self.changed.emit()

    # -- rendering ---------------------------------------------------------

    def set_view(self, mode: str) -> None:
        if mode != self.view_mode:
            motion.crossfade(self.left_canvas.parentWidget())
        self.view_mode = mode
        self.rebuild_views()

    def _on_zoom(self, value: int) -> None:
        self.zoom = value / 100
        self.zoom_label.setText(f"{value}%")
        self.rebuild_views()

    def go_page(self, page_no: int) -> None:
        self._scroll_both(page_no)

    def visible_pages(self) -> list[int]:
        if not self.session or not self.session.document:
            return []
        total = self.session.document.page_count
        if self.selected_key is None:
            return list(range(total))
        pages = sorted({
            c.page_no for c in self.session.candidates
            if (c.pii_type, c.normalized) == self.selected_key
        })
        return pages or list(range(total))

    def rebuild_views(self) -> None:
        if not self.session or not self.session.document:
            return
        pages = self.visible_pages()
        show_original = self.view_mode in ("original", "split")
        show_redacted = self.view_mode in ("redacted", "split")
        self.left_canvas.setVisible(show_original)
        self.right_canvas.setVisible(show_redacted)
        self.left_canvas.build(pages if show_original else [])
        self.right_canvas.build(pages if show_redacted else [])

        if show_original:
            zoom = self.zoom
            self.original_task.run(
                lambda: self.session.preview_originals(pages, zoom),
                lambda images: self._apply(self.left_canvas, images, zoom, True),
                lambda message: self._on_render_error("original", message),
            )
        if show_redacted:
            self._preview_timer.start()
            if getattr(self, "final_review", False):
                QTimer.singleShot(260, self._draw_applied_badges)

    def _on_render_error(self, which: str, message: str) -> None:
        """Surface a failed render instead of leaving a blank page.

        These were discarded silently, which is why a preview could show nothing
        but page headers with no indication anything had gone wrong.
        """
        log.warning("%s render failed: %s", which, message)
        canvas = self.left_canvas if which == "original" else self.right_canvas
        if shiboken6.isValid(canvas):
            canvas.clear(f"Could not render the {which}:\n{message}")

    def _apply(self, canvas, images: dict, zoom: float, overlays: bool) -> None:
        if not shiboken6.isValid(self) or not shiboken6.isValid(canvas):
            return
        for page_no, png in images.items():
            canvas.set_png(page_no, png, zoom)
        if overlays:
            self.draw_overlays()

    def _refresh_preview(self) -> None:
        if not shiboken6.isValid(self) or not shiboken6.isValid(self.right_canvas):
            return
        if not self.session or self.view_mode == "original":
            return
        pages, zoom = self.visible_pages(), self.zoom
        self.preview_task.run(
            lambda: self.session.preview_transformed_pages(pages, zoom),
            lambda images: self._apply(self.right_canvas, images, zoom, False),
            lambda message: self._on_render_error("redacted preview", message),
        )

    def draw_overlays(self) -> None:
        if not shiboken6.isValid(self) or not self.session or not self.session.detection:
            return
        by_page: dict[int, list] = {p: [] for p in self.visible_pages()}
        for candidate in self.session.candidates:
            if candidate.page_no not in by_page:
                continue
            state = self.session.decisions.state(candidate)
            kind = "keep" if state is KEEP else ("review" if candidate.needs_review else "redact")
            focused = (
                self.selected_key is not None
                and (candidate.pii_type, candidate.normalized) == self.selected_key
            )
            by_page[candidate.page_no].append(
                (self._pdf_rect(candidate.page_no, candidate.rect), kind, focused))
        for page_no, overlays in by_page.items():
            self.left_canvas.set_overlays(page_no, overlays)

    def stop(self) -> None:
        # The debounce timer must die first. Left running, it fires ~140ms after
        # the tab is gone and renders into a destroyed widget.
        self._preview_timer.stop()
        stop_all_animations()
        self.original_task.stop()
        self.preview_task.stop()
        self.assistant_panel.stop()


class ResultsView(QWidget):
    """What changed, beside the finished document."""

    def __init__(self):
        super().__init__()
        self.items: list[BatchItem] = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        left = QWidget()
        left.setObjectName("Sidebar")
        left.setFixedWidth(580)
        column = QVBoxLayout(left)
        column.setContentsMargins(16, 16, 16, 16)
        column.setSpacing(10)

        heading = QLabel("What changed")
        heading.setObjectName("DocTitle")
        column.addWidget(heading)

        self.doc_picker = QHBoxLayout()
        self.doc_picker.setSpacing(6)
        column.addLayout(self.doc_picker)
        self.doc_buttons: list[QPushButton] = []

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Type", "Original", "Pseudonym", "Pages"])
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        column.addWidget(self.table, 1)

        self.summary = QLabel("")
        self.summary.setObjectName("CardMeta")
        self.summary.setWordWrap(True)
        column.addWidget(self.summary)

        # 0.45.0: ask for changes to the written document in plain words. A
        # change is applied to the review session; "Update the file" rewrites
        # the PDF (and its export check) from it.
        self.assistant_panel = AssistantPanel(
            left, intro="The document is written. Ask for any change - \u201cchange all Jane Roe to "
                        "John Doe\u201d, \u201cremove the anonymization on page 5\u201d, \u201cre-check "
                        "everything\u201d - then press Update the file.")
        self.assistant_panel.setMinimumHeight(240)
        self.assistant_panel.changed.connect(self._on_assistant_change)
        column.addWidget(self.assistant_panel, 1)
        self.update_button = QPushButton("Update the file")
        self.update_button.setObjectName("Primary")
        self.update_button.setVisible(False)
        self.update_button.setToolTip("Write the document again with the changes from the chat, and verify it")
        column.addWidget(self.update_button)
        self._current = -1

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.open_folder_button = QPushButton("Open output folder")
        self.open_folder_button.setObjectName("Primary")
        self.start_over_button = QPushButton("Start over")
        buttons.addWidget(self.open_folder_button, 1)
        buttons.addWidget(self.start_over_button)
        column.addLayout(buttons)

        layout.addWidget(left)
        self.preview = DocumentView("redacted preview")
        layout.addWidget(self.preview, 1)

    def show_results(self, items: list[BatchItem], output_folder: Optional[str]) -> None:
        self.items = [i for i in items if i.state is ItemState.DONE]
        for button in self.doc_buttons:
            button.setParent(None)
            button.deleteLater()
        self.doc_buttons = []
        for index, item in enumerate(self.items):
            button = QPushButton(item.name[:24])
            button.setObjectName("Chip")
            button.setCheckable(True)
            button.setChecked(index == 0)
            button.clicked.connect(lambda _c=False, i=index: self.select(i))
            self.doc_picker.addWidget(button)
            self.doc_buttons.append(button)

        total = sum(len(i.changes) for i in self.items)
        verified = len([i for i in self.items if i.verified])
        where = output_folder or (
            str(Path(self.items[0].output_path).parent) if self.items and self.items[0].output_path
            else "their source folders"
        )
        written = "\n".join(
            f"  \u2022 {Path(i.output_path).name}" for i in self.items if i.output_path
        )
        self.summary.setText(
            f"{len(self.items)} document(s) written to:\n{where}\n{written}\n\n"
            f"{total} distinct value(s) replaced \u00b7 {verified} passed export verification.\n"
            "The mapping workbook is in the mappings subfolder \u2014 never send it with the PDF."
        )
        if self.items:
            self.select(0)
        fade_in(self)

    def _on_assistant_change(self) -> None:
        item = self.current_item()
        if item is not None:
            item.dirty = True
            self.update_button.setVisible(True)
            self.update_button.setText(f"Update the file \u2014 {item.name[:28]}")

    def current_item(self):
        return self.items[self._current] if 0 <= self._current < len(self.items) else None

    def select(self, index: int) -> None:
        if not (0 <= index < len(self.items)):
            return
        for position, button in enumerate(self.doc_buttons):
            button.setChecked(position == index)
        item = self.items[index]
        self._current = index
        self.assistant_panel.set_session(item.session)
        self.update_button.setVisible(bool(getattr(item, "dirty", False)))
        if getattr(item, "dirty", False):
            self.update_button.setText(f"Update the file \u2014 {item.name[:28]}")

        self.table.setRowCount(len(item.changes))
        for row, change in enumerate(item.changes):
            values = [
                change.pii_type.replace("_", " ").title(),
                change.original,
                change.pseudonym,
                ", ".join(str(p) for p in change.pages[:6]),
            ]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setFlags(cell.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(row, column, cell)

        if item.output_path and Path(item.output_path).exists() and item.session:
            from ..export.redactor import render_originals

            pages = list(range(min(6, item.session.document.page_count)))
            self.preview.build(pages)
            for page_no, png in render_originals(item.output_path, pages, 1.0).items():
                self.preview.set_png(page_no, png, 1.0)


class ProcessingView(QWidget):
    """Shown while documents are being written."""

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(60, 60, 60, 60)
        layout.setSpacing(14)
        layout.addStretch(1)

        self.heading = QLabel("Processing")
        self.heading.setObjectName("DocTitle")
        self.heading.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.heading)

        self.status_line = QLabel("Starting\u2026")
        self.status_line.setObjectName("CardMeta")
        self.status_line.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.status_line)

        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        layout.addWidget(self.bar)

        self.detail = QLabel("")
        self.detail.setObjectName("CardMeta")
        self.detail.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.detail)

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setFixedWidth(140)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.cancel_button)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addStretch(2)


class _AuditProgress(QObject):
    """Carries model-phase progress from the analysis thread to the GUI thread
    (a Qt signal emitted off-thread is delivered on the receiver's thread)."""

    message = Signal(str)


class MainWindow(QMainWindow):
    #: Emitted from the worker thread; Qt queues it onto the GUI thread. Widgets
    #: must never be touched directly from a worker - that is what made the app
    #: vanish when processing started.
    progress_reported = Signal(str, int, int)

    def __init__(self):
        super().__init__()
        self.batch = Batch()
        self.tabs_by_item: dict[str, DocumentTab] = {}
        self.analysis_task = TaskRunner(self)
        self.process_task = TaskRunner(self)

        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1620, 1000)
        theme.set_mode(theme.preferred_mode())
        self.setStyleSheet(theme.STYLESHEET)
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))
        self._build()
        self.progress_reported.connect(self._on_progress, Qt.QueuedConnection)
        self._shortcuts()
        self._analysing_name = ""
        from ..detection import auditor

        self._audit_progress = _AuditProgress(self)
        self._audit_progress.message.connect(self._on_audit_progress)
        auditor.set_progress_listener(self._audit_progress.message.emit)
        self._set_status(Status.IDLE, "Add documents to begin")

    # -- construction ------------------------------------------------------

    def _build(self) -> None:
        root = QWidget()
        column = QVBoxLayout(root)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._header())
        column.addWidget(self._folders())

        self.stack = QStackedWidget()
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(lambda _i: self._refresh_queue())

        self.empty = QLabel(
            "Add files or a folder to begin.\n\nNothing is written until you press Process."
        )
        self.empty.setObjectName("EmptyState")
        self.empty.setAlignment(Qt.AlignCenter)

        self.results = ResultsView()
        self.results.open_folder_button.clicked.connect(self.open_output_folder)
        self.results.start_over_button.clicked.connect(self.start_over)
        self.results.update_button.clicked.connect(lambda _checked=False: self.update_written_file())
        self.rewrite_task = TaskRunner(self)

        self.processing = ProcessingView()
        self.processing.cancel_button.clicked.connect(self.cancel)
        self.status_line = self.processing.status_line
        self.progress_detail = self.processing.detail

        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.tabs)
        self.stack.addWidget(self.processing)
        self.stack.addWidget(self.results)
        # Wired per-tab once the tab exists; see DocumentTab construction.
        column.addWidget(self.stack, 1)
        column.addWidget(self._queue())
        self.setCentralWidget(root)

    def _show_page(self, widget: QWidget) -> None:
        """Switch the main area with a cross-fade instead of a snap."""
        if self.stack.currentWidget() is not widget:
            motion.crossfade(self.stack)
        self.stack.setCurrentWidget(widget)

    # -- light / dark ------------------------------------------------------

    def _theme_icon(self) -> str:
        return "\u263c" if theme.MODE == "dark" else "\u263e"

    def toggle_theme(self) -> None:
        """Switch light/dark, remember it, and restyle in place (cross-faded)."""
        from .. import settings

        new = "light" if theme.MODE == "dark" else "dark"
        motion.crossfade(self, 300)
        theme.set_mode(new)
        try:
            settings.put("theme", new)
        except OSError:
            logging.getLogger(__name__).exception("could not save the theme")
        self._restyle()

    def _restyle(self) -> None:
        self.setStyleSheet(theme.STYLESHEET)
        self.theme_button.setText(self._theme_icon())
        self.theme_button.setToolTip(
            "Switch to light mode" if theme.MODE == "dark" else "Switch to dark mode")
        self._set_status(getattr(self, "_last_status", Status.IDLE))
        for index in range(self.tabs.count()):
            tab = self.tabs.widget(index)
            if isinstance(tab, DocumentTab) and tab.session is not None:
                tab.rebuild_cards()
                tab.draw_overlays()
                if getattr(tab, "final_review", False):
                    tab.rebuild_final_list()

    def _header(self) -> QWidget:
        header = QWidget()
        header.setObjectName("Header")
        header.setFixedHeight(62)
        row = QHBoxLayout(header)
        row.setContentsMargins(18, 10, 18, 10)
        row.setSpacing(10)

        add_files = QPushButton("Add files")
        add_files.clicked.connect(self.add_files)
        add_folder = QPushButton("Add folder")
        add_folder.clicked.connect(self.add_folder)
        row.addWidget(add_files)
        row.addWidget(add_folder)

        titles = QVBoxLayout()
        titles.setSpacing(1)
        self.title_label = QLabel(APP_NAME)
        self.title_label.setObjectName("DocTitle")
        self.subtitle_label = QLabel(_build_summary())
        self.subtitle_label.setObjectName("DocSubtitle")
        titles.addWidget(self.title_label)
        titles.addWidget(self.subtitle_label)
        row.addLayout(titles, 1)

        self.status_pill = QLabel(Status.IDLE)
        self.status_pill.setObjectName("StatusPill")
        row.addWidget(self.status_pill)

        # 0.45.0: light / dark, saved between sessions.
        self.theme_button = QPushButton(self._theme_icon())
        self.theme_button.setObjectName("ThemeToggle")
        self.theme_button.setFixedSize(36, 36)
        self.theme_button.setCursor(Qt.PointingHandCursor)
        self.theme_button.setToolTip("Switch to light mode" if theme.MODE == "dark" else "Switch to dark mode")
        self.theme_button.clicked.connect(lambda _checked=False: self.toggle_theme())
        row.addWidget(self.theme_button)
        return header

    def _folders(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("Toolbar")
        bar.setFixedHeight(46)
        row = QHBoxLayout(bar)
        row.setContentsMargins(18, 8, 18, 8)
        row.setSpacing(8)

        label = QLabel("Output folder")
        label.setObjectName("CardMeta")
        row.addWidget(label)
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Choose where anonymized files are written")
        from .. import settings

        self._default_output = str(Path.home() / "Documents" / "Anonymized")
        default = settings.output_folder(self._default_output)
        self.output_edit.setText(str(default))
        self.batch.output_folder = str(default)
        self.output_edit.textChanged.connect(
            lambda text: setattr(self.batch, "output_folder", text.strip() or None)
        )
        self.output_edit.editingFinished.connect(self._remember_output_folder)
        row.addWidget(self.output_edit, 1)
        browse = QPushButton("Choose\u2026")
        browse.clicked.connect(self.choose_output_folder)
        row.addWidget(browse)
        open_button = QPushButton("Open")
        open_button.setObjectName("Ghost")
        open_button.clicked.connect(self.open_output_folder)
        row.addWidget(open_button)

        self.ai_review_box = QCheckBox("AI review")
        self.ai_review_box.toggled.connect(self._set_ai_review)
        row.addWidget(self.ai_review_box)
        self._refresh_ai_review_box()

        self.conservative_box = QCheckBox("Careful mode")
        self.conservative_box.setToolTip(
            "Only change values that were positively identified.\n"
            "Finds less, but will not alter figures or form text.\n"
            "Use Add missed item for anything it leaves behind."
        )
        self.conservative_box.setChecked(settings.careful_mode())
        self.conservative_box.toggled.connect(self._set_conservative)
        row.addWidget(self.conservative_box)

        self.fast_box = QCheckBox("Fast mode")
        self.fast_box.setToolTip(
            "Skips the AI review and the re-scan of the redacted result.\n"
            "The same values are redacted automatically - both only add suggestions\n"
            "to the review list. Applies to the next document analysed."
        )
        self.fast_box.toggled.connect(self._set_fast)
        row.addWidget(self.fast_box)

        self.settings_button = QPushButton("Settings")
        self.settings_button.setToolTip("All settings, including Change AI model (Ctrl+, / \u2318,)")
        self.settings_button.clicked.connect(self.open_settings)
        row.addWidget(self.settings_button)
        self._refresh_mode_controls()
        return bar

    def _refresh_mode_controls(self) -> None:
        """Every toolbar switch shows the EFFECTIVE setting (Settings window, saved
        file or environment variable - whichever decides)."""
        from .. import settings

        for box, value, env in (
            (self.fast_box, settings.fast_mode(), "DOCANON_FAST"),
            (self.conservative_box, settings.careful_mode(), "DOCANON_CONSERVATIVE"),
        ):
            box.blockSignals(True)
            box.setChecked(value)
            locked = settings._env_flag(env) is not None
            box.setEnabled(not locked)
            box.blockSignals(False)
        self._refresh_ai_review_box()
        if not self._analysing_name_safe():
            self.subtitle_label.setText(_build_summary())

    def _analysing_name_safe(self) -> str:
        return getattr(self, "_analysing_name", "")

    def open_settings(self) -> None:
        from .settings_dialog import SettingsDialog

        # _analysing_name is set for exactly as long as a document is being analysed.
        dialog = SettingsDialog(self, default_output=self._default_output,
                                busy=bool(self._analysing_name_safe()))
        dialog.changed.connect(self._refresh_mode_controls)
        dialog.exec()
        self._refresh_mode_controls()

    def _set_fast(self, enabled: bool) -> None:
        from .. import settings

        try:
            settings.put("fast_mode", bool(enabled))
        except OSError:
            log.exception("could not save Fast mode")
        self._refresh_mode_controls()

    def _set_conservative(self, enabled: bool) -> None:
        from .. import settings

        try:
            settings.put("careful_mode", bool(enabled))
        except OSError:
            log.exception("could not save Careful mode")
        if self.batch.items:
            QMessageBox.information(
                self, "Applies to the next analysis",
                "Careful mode changes what gets detected, so it takes effect when a "
                "document is next analysed. Re-add anything already open.",
            )

    def _queue(self) -> QWidget:
        footer = QWidget()
        footer.setObjectName("Footer")
        footer.setFixedHeight(62)
        row = QHBoxLayout(footer)
        row.setContentsMargins(18, 10, 18, 10)
        row.setSpacing(10)

        self.queue_label = QLabel("")
        self.queue_label.setObjectName("CardMeta")
        row.addWidget(self.queue_label, 1)

        self.progress = QProgressBar()
        self.progress.setFixedWidth(220)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        row.addWidget(self.progress)

        # The model phase of analysis can be slow on a slow machine and used to
        # be unstoppable. This ends just that phase; the rest of the analysis
        # (every other detection layer) completes normally.
        self.skip_ai_button = QPushButton("Skip AI review")
        self.skip_ai_button.setToolTip(
            "Stops the AI review of this document right now, even in the middle of a page.\n"
            "Everything it already found is kept; the other detection layers are unaffected."
        )
        self.skip_ai_button.setVisible(False)
        self.skip_ai_button.clicked.connect(self._skip_ai_review)
        row.addWidget(self.skip_ai_button)

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setVisible(False)
        self.cancel_button.clicked.connect(self.cancel)
        row.addWidget(self.cancel_button)

        self.start_over_button = QPushButton("Start over")
        self.start_over_button.clicked.connect(self.start_over)
        row.addWidget(self.start_over_button)

        self.process_button = QPushButton("Continue to final review")
        self.process_button.setObjectName("Primary")
        self.process_button.setEnabled(False)
        self.process_button.clicked.connect(self.process)
        row.addWidget(self.process_button)
        return footer

    def _remember_output_folder(self) -> None:
        from .. import settings

        text = self.output_edit.text().strip()
        if text:
            try:
                settings.put("output_folder", text)
            except OSError:
                log.exception("could not save the output folder")

    def _shortcuts(self) -> None:
        # Qt maps "Ctrl" to the Command key on macOS, so these are Cmd+O etc. there.
        import sys

        menu_keys = (
            ("Add files\u2026", "Ctrl+O", self.add_files, None),
            ("Add folder\u2026", "Ctrl+Shift+O", self.add_folder, None),
            ("Settings\u2026", "Ctrl+,", self.open_settings, "preferences"),
        )
        if sys.platform == "darwin":
            # The native menu bar. A key bound both to a QShortcut and to a menu
            # action is "ambiguous" to Qt and then fires NEITHER, so on macOS these
            # keys live on the menu actions only. Settings... carries the
            # Preferences role, which Qt moves to the application menu (Cmd+,),
            # where every Mac app keeps it.
            from PySide6.QtGui import QAction

            menu = self.menuBar().addMenu("File")
            for text, keys, slot, role in menu_keys:
                action = QAction(text, self)
                action.setShortcut(QKeySequence(keys))
                if role == "preferences":
                    action.setMenuRole(QAction.MenuRole.PreferencesRole)
                action.triggered.connect(lambda _checked=False, f=slot: f())
                menu.addAction(action)
            plain = ()
        else:
            plain = tuple((keys, slot) for _t, keys, slot, _r in menu_keys)
        for keys, slot in plain + (
            ("Ctrl+E", self.process),
            ("Escape", self._clear_focus),
        ):
            QShortcut(QKeySequence(keys), self, activated=slot)

    # -- status ------------------------------------------------------------

    def _set_status(self, status: str, detail: str = "") -> None:
        self._last_status = status
        self.status_pill.setText(status)
        colour = {
            Status.NEEDS_REVIEW: theme.WARN,
            Status.READY: theme.OK,
            Status.VERIFIED: theme.OK,
            Status.VERIFICATION_FAILED: theme.DANGER,
            Status.EXPORT_FAILED: theme.DANGER,
            Status.OCR_REQUIRED: theme.WARN,
        }.get(status, theme.TEXT_DIM)
        self.status_pill.setStyleSheet(
            f"color: {colour}; background: {theme.rgba(colour, 0.12)};"
            f"border: 1px solid {theme.rgba(colour, 0.35)};"
        )
        if detail:
            self.subtitle_label.setText(detail)

    # -- input -------------------------------------------------------------

    def add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Add PDFs", "", "PDF files (*.pdf)")
        if paths:
            self.add(self.batch.add_files(paths))

    def add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Add a folder of PDFs")
        if not folder:
            return
        added = self.batch.add_folder(folder)
        if not added:
            QMessageBox.information(self, "Nothing added", "No PDFs were found in that folder.")
        self.add(added)

    def add(self, items: list[BatchItem]) -> None:
        for item in items:
            tab = DocumentTab(item)
            tab.changed.connect(self._refresh_queue)
            # Processing the panel's own button writes every approved document,
            # same as the footer button - a batch is written together.
            tab.process_here_button.clicked.connect(
                lambda _checked=False: self._process_after_final_review(self.batch.approved)
            )
            index = self.tabs.addTab(tab, item.name[:26])
            self.tabs.setTabToolTip(index, item.source_path)
            self.tabs_by_item[item.source_path] = tab
        if self.tabs.count():
            self._show_page(self.tabs)
        self._refresh_queue()
        self.analyse_next()

    # -- AI review (the model phase of analysis) ---------------------------

    def _refresh_ai_review_box(self) -> None:
        """Show the EFFECTIVE state, and say why when it cannot be changed."""
        from .. import settings
        from ..detection import auditor

        box = self.ai_review_box
        box.blockSignals(True)
        try:
            if auditor.llm_env_override() is not None:
                box.setChecked(auditor.llm_audit_enabled())
                box.setEnabled(False)
                box.setToolTip(
                    "Set by the DOCANON_LLM environment variable, which overrides this switch."
                )
            elif not auditor.LlmAuditor().configured:
                box.setChecked(False)
                box.setEnabled(False)
                box.setToolTip("No AI model is ready, so there is nothing to switch on.")
            elif settings.fast_mode():
                box.setChecked(False)
                box.setEnabled(False)
                box.setToolTip("Fast mode skips the AI review. Turn Fast mode off to use it.")
            else:
                box.setChecked(auditor.llm_audit_enabled())
                box.setEnabled(True)
                box.setToolTip(
                    "The local AI model reviews every page: it looks for what the other "
                    "layers missed, checks each redaction, and flags a type that looks "
                    "wrong.\nMore thorough, but slower. "
                    "Applies to the next document analysed."
                )
        finally:
            box.blockSignals(False)

    def _set_ai_review(self, checked: bool) -> None:
        from .. import settings

        try:
            settings.put("ai_review", bool(checked))
        except OSError:
            logging.getLogger(__name__).exception("could not save the AI review setting")
        if not self._analysing_name:
            self.subtitle_label.setText(_build_summary())


    def _begin_ai_review_ui(self) -> None:
        """Skip ends the OPTIONAL extras of the current document - the AI review and
        the re-check of the redacted result. Every layer that decides what is
        redacted always completes."""
        from ..detection import auditor
        from ..session import second_pass_enabled

        auditor.reset_stop()
        ai = auditor.llm_audit_enabled()
        self.skip_ai_button.setEnabled(True)
        self.skip_ai_button.setText("Skip AI review" if ai else "Skip re-check")
        self.skip_ai_button.setVisible(ai or second_pass_enabled())

    def _end_ai_review_ui(self) -> None:
        self.skip_ai_button.setVisible(False)
        self._analysing_name = ""

    def _skip_ai_review(self) -> None:
        from ..detection import auditor

        ai = self.skip_ai_button.text() == "Skip AI review"
        auditor.request_stop()
        self.skip_ai_button.setEnabled(False)
        self.skip_ai_button.setText("Stopping")
        if self._analysing_name:
            self._set_status(
                Status.ANALYZING,
                f"Analyzing {self._analysing_name} - "
                + ("stopping the AI review (what it already found is kept)" if ai
                   else "skipping the re-check of the redacted result"),
            )

    def _on_audit_progress(self, text: str) -> None:
        from ..detection import auditor

        # A progress message queued just before Skip was pressed must not
        # replace the "stopping" message.
        if self._analysing_name and not auditor.stop_requested():
            self._set_status(Status.ANALYZING, f"Analyzing {self._analysing_name} - {text}")

    def analyse_next(self) -> None:
        pending = [i for i in self.batch.items if i.state is ItemState.PENDING]
        if not pending:
            self._end_ai_review_ui()
            self.progress.setVisible(False)
            self._set_status(Status.NEEDS_REVIEW, "Review each tab, then approve it")
            return
        item = pending[0]
        self._analysing_name = item.name
        self._begin_ai_review_ui()
        self._set_status(Status.ANALYZING, f"Analyzing {item.name}\u2026")
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.analysis_task.run(
            lambda: self.batch.analyse(item),
            self._on_analysed,
            lambda message: self._on_analysis_error(item, message),
        )

    def _on_analysed(self, item: BatchItem) -> None:
        self._end_ai_review_ui()
        tab = self.tabs_by_item.get(item.source_path)
        if tab is not None:
            tab.populate()
        self._refresh_queue()
        self.analyse_next()

    def _on_analysis_error(self, item: BatchItem, message: str) -> None:
        self._end_ai_review_ui()
        item.state = ItemState.FAILED
        item.error = message
        self._refresh_queue()
        self.analyse_next()

    def _close_tab(self, index: int) -> None:
        tab = self.tabs.widget(index)
        if isinstance(tab, DocumentTab):
            if tab.item.state is ItemState.ANALYZING:
                # Its analysis cannot be killed mid-step, but its optional extras
                # (the AI review, the re-check) need not run for a closed document.
                from ..detection import auditor

                auditor.request_stop()
            tab.stop()
            self.batch.remove(tab.item)
            self.tabs_by_item.pop(tab.item.source_path, None)
        self.tabs.removeTab(index)
        if self.tabs.count() == 0:
            self._show_page(self.empty)
        self._refresh_queue()

    def _clear_focus(self) -> None:
        tab = self.tabs.currentWidget()
        if isinstance(tab, DocumentTab):
            tab.clear_focus()

    # -- queue -------------------------------------------------------------

    def _refresh_queue(self) -> None:
        approved = self.batch.approved
        ready = [i for i in self.batch.items if i.state is ItemState.READY]
        dismissed = [i for i in self.batch.items if i.state is ItemState.DISMISSED]
        failed = [i for i in self.batch.items if i.state is ItemState.FAILED]
        parts = [f"{len(approved)} approved"]
        if ready:
            parts.append(f"{len(ready)} awaiting review")
        if dismissed:
            parts.append(f"{len(dismissed)} dismissed")
        if failed:
            parts.append(f"{len(failed)} failed")
        self.queue_label.setText(" \u00b7 ".join(parts))
        if failed:
            # The exact bar the user reported seeing ("1 failed") gave no
            # way to see why. One or two lines of the real error(s), right
            # on the summary itself - no click, no hunting through a log
            # file for something that was already captured.
            detail = "\n".join(
                f"{item.name}: {item.error}" for item in failed[:3] if item.error
            )
            self.queue_label.setToolTip(detail or "See each failed tab for details.")
        else:
            self.queue_label.setToolTip("")
        self.process_button.setEnabled(bool(approved))
        self.process_button.setText(
            f"Continue to final review ({len(approved)})"
            if approved else "Continue to final review"
        )
        for index in range(self.tabs.count()):
            tab = self.tabs.widget(index)
            if isinstance(tab, DocumentTab):
                marker = {
                    ItemState.APPROVED: "\u2713 ",
                    ItemState.DISMISSED: "\u2014 ",
                    ItemState.FAILED: "! ",
                }.get(tab.item.state, "")
                self.tabs.setTabText(index, marker + tab.item.name[:24])
                # A failed item previously showed only "! name" with no way
                # to see why - item.error already captured the real
                # exception message, it just never reached the GUI. A
                # tooltip on the tab is the least invasive place to put it:
                # no new dialog, no extra click, just hover where the
                # failure marker already is.
                if tab.item.state is ItemState.FAILED and tab.item.error:
                    self.tabs.setTabToolTip(index, f"Failed: {tab.item.error}")
                else:
                    self.tabs.setTabToolTip(index, "")

    # -- output ------------------------------------------------------------

    def choose_output_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose an output folder")
        if folder:
            self.output_edit.setText(folder)
            self._remember_output_folder()

    def open_output_folder(self) -> None:
        folder = self.batch.output_folder
        if not folder:
            done = self.batch.completed
            folder = str(Path(done[0].output_path).parent) if done and done[0].output_path else None
        if not folder or not Path(folder).exists():
            QMessageBox.information(
                self, "No output yet", "Choose an output folder, or process a document first."
            )
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def process(self) -> None:
        approved = self.batch.approved
        if not approved:
            return

        # Final review is mandatory. Pressing Process from the footer sends the
        # user there first, on the first approved tab that has not been through
        # it yet; the actual write only happens from that stage's own button.
        pending_review = [
            tab for tab in self._tabs_for(approved)
            if not getattr(tab, "final_review", False)
        ]
        if pending_review:
            first = pending_review[0]
            index = self.tabs.indexOf(first)
            if index >= 0:
                self.tabs.setCurrentIndex(index)
            self._show_page(self.tabs)
            first.set_final_review(True)
            return

        self._process_after_final_review(approved)

    def _tabs_for(self, items) -> list:
        wanted = {item.source_path for item in items}
        return [
            tab for tab in self.tabs_by_item.values()
            if tab.item.source_path in wanted
        ]

    def _process_after_final_review(self, approved: list) -> None:
        reviewed, unreviewed = self.batch.reviewed_counts()
        if unreviewed:
            prompt = UnreviewedPrompt(self, reviewed=reviewed, unreviewed=unreviewed)
            if prompt.exec() != QDialog.DialogCode.Accepted:
                return
            if prompt.choice == prompt.KEEP_REVIEWING:
                self._show_page(self.tabs)
                return
            if prompt.choice == prompt.PROCESS_REVIEWED:
                if not reviewed:
                    QMessageBox.information(
                        self, "Nothing reviewed yet",
                        "No items have been reviewed, so there is nothing to apply.",
                    )
                    return
                self.batch.keep_unreviewed()
            elif prompt.choice == prompt.PROCESS_ALL:
                self.batch.redact_everything()
            else:
                return

        self.batch.reset_cancel()
        self.progress.setVisible(True)
        self.progress.setRange(0, len(approved))
        self.progress.setValue(0)
        self.processing.bar.setRange(0, len(approved))
        self.processing.bar.setValue(0)
        self.processing.heading.setText(
            f"Processing {len(approved)} document" + ("s" if len(approved) != 1 else "")
        )
        self.processing.status_line.setText("Starting\u2026")
        self.processing.detail.setText("")
        self._show_page(self.processing)
        fade_in(self.processing, 220)
        self.cancel_button.setVisible(True)
        self.process_button.setEnabled(False)
        self._set_status(Status.PROCESSING, "Writing anonymized documents\u2026")
        self.process_task.run(
            lambda: self.batch.process_approved(progress=self._report),
            self._on_processed,
            self._on_process_error,
        )

    def _report(self, progress: BatchProgress) -> None:
        """Called ON THE WORKER THREAD. Only emit; never touch a widget here."""
        suffix = f" \u2014 {progress.document}" if progress.document else ""
        self.progress_reported.emit(progress.text + suffix, progress.current, progress.total)

    def _on_progress(self, text: str, current: int, total: int) -> None:
        """Runs on the GUI thread via a queued connection."""
        if not shiboken6.isValid(self):
            return
        self.status_line.setText(text)
        self.queue_label.setText(text)
        if total:
            self.progress.setValue(current)
            self.processing.bar.setRange(0, total)
            self.processing.bar.setValue(current)
            self.progress_detail.setText(f"{current} of {total}")

    def _on_processed(self, done: list[BatchItem]) -> None:
        self.progress.setVisible(False)
        self.cancel_button.setVisible(False)
        self.process_button.setEnabled(True)
        self._refresh_queue()
        if self.batch.cancelled:
            self._set_status(
                Status.READY, f"Cancelled \u2014 {len(done)} document(s) completed and kept"
            )
            self._show_page(self.results if done else self.tabs)
            if done:
                self.results.show_results(self.batch.items, self.batch.output_folder)
            return
        unverified = [i for i in done if not i.verified]
        if unverified:
            self._set_status(
                Status.VERIFICATION_FAILED,
                f"{len(done)} written, {len(unverified)} did not pass verification",
            )
        else:
            self._set_status(Status.VERIFIED, f"{len(done)} document(s) written and verified")
        self.results.show_results(self.batch.items, self.batch.output_folder)
        self._show_page(self.results)
        fade_in(self.results, 240)

    def _on_process_error(self, message: str) -> None:
        self._show_page(self.tabs if self.tabs.count() else self.empty)
        self.progress.setVisible(False)
        self.cancel_button.setVisible(False)
        self.process_button.setEnabled(True)
        self._set_status(Status.EXPORT_FAILED, message)
        QMessageBox.critical(self, "Processing failed", message)

    def update_written_file(self) -> None:
        """Write the selected document again with the chat's changes, and verify it."""
        from ..batch import rewrite_item

        item = self.results.current_item()
        if item is None or item.session is None:
            return
        self.results.update_button.setEnabled(False)
        self.results.update_button.setText("Writing and verifying\u2026")
        self._set_status(Status.PROCESSING, f"Writing {item.name} again")

        def done(updated) -> None:
            self.results.update_button.setEnabled(True)
            self.results.update_button.setVisible(False)
            self.results.show_results(self.batch.items, self.batch.output_folder)
            self.results.select(self.results.items.index(updated) if updated in self.results.items else 0)
            if updated.verified:
                self._set_status(Status.VERIFIED, f"{updated.name} updated and verified")
            else:
                self._set_status(Status.VERIFICATION_FAILED, f"{updated.name} updated but did not pass verification")
            self.results.assistant_panel._say(
                "The file was written again" + (" and passed the export check." if updated.verified
                                                 else " but did NOT pass the export check - see the status."))

        def failed(message: str) -> None:
            self.results.update_button.setEnabled(True)
            self.results.update_button.setText(f"Update the file \u2014 {item.name[:28]}")
            self._set_status(Status.EXPORT_FAILED, message)
            QMessageBox.critical(self, "Could not write the file", message)

        self.rewrite_task.run(lambda: rewrite_item(self.batch, item), done, failed)

    def cancel(self) -> None:
        self.batch.cancel()
        self.queue_label.setText("Cancelling after the current document\u2026")
        self.cancel_button.setEnabled(False)
        QTimer.singleShot(1500, lambda: self.cancel_button.setEnabled(True))

    def start_over(self) -> None:
        """Clear the workspace. Files already written are left alone."""
        if self.batch.items:
            answer = QMessageBox.question(
                self,
                "Start over?",
                "This clears the documents from the workspace.\n\n"
                "Anything already written to the output folder is kept.",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        for index in reversed(range(self.tabs.count())):
            tab = self.tabs.widget(index)
            if isinstance(tab, DocumentTab):
                tab.stop()
            self.tabs.removeTab(index)
        self.tabs_by_item = {}
        self.batch.clear()
        self._show_page(self.empty)
        self._refresh_queue()
        self._set_status(Status.IDLE, "Add documents to begin")

    def closeEvent(self, event):  # noqa: N802 - Qt naming
        self.analysis_task.stop()
        self.process_task.stop()
        # Every tab, not just the ones still in the index: a tab removed from
        # the widget can still own a running render thread.
        for index in range(self.tabs.count()):
            widget = self.tabs.widget(index)
            if isinstance(widget, DocumentTab) and shiboken6.isValid(widget):
                widget.stop()
        for tab in list(self.tabs_by_item.values()):
            tab.stop()
        stop_all_animations()
        stop_all_runners()
        super().closeEvent(event)


def run() -> int:
    app = QApplication.instance() or QApplication([])
    app.setApplicationName(APP_NAME)
    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))
    # Mandatory first-launch gate: no model ships bundled anymore (see
    # app/llm/__init__.py), and the main window must not open without one
    # selected - there is deliberately no skip option. A model already
    # chosen and downloaded on a prior launch returns immediately without
    # showing anything.
    from .model_picker import ensure_model_selected

    if not ensure_model_selected():
        return 0
    window = MainWindow()
    window.show()
    try:
        return app.exec()
    finally:
        stop_all_runners()
        from ..detection import auditor

        auditor.set_progress_listener(None)
