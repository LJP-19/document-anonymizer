"""Field label detection (spec section 13).

A label is evidence about the value near it. It is never PII itself and must
never be redacted - "Name:" stays, "John Smith" goes.
"""

from __future__ import annotations

import re
from typing import Optional

from ..document.model import Document, Line
from .deterministic import RuleSet, load_rules
from .types import LabelRegion, PiiType

COLON_RE = re.compile(r"^(?P<label>[^:]{2,60}):\s*(?P<value>.*)$")
# A trailing run of dots/underscores is a form leader, not part of the label.
LEADER_RE = re.compile(r"[.\u2026_\-]{2,}\s*$")


#: A list bullet before a label ("- Date of Withdrawal:", "• Account Number:").
BULLET_RE = re.compile(r"^[\s\-\u2010-\u2015\u2022\u25cf\u25aa*]+")


def _clean(text: str) -> str:
    return BULLET_RE.sub("", LEADER_RE.sub("", text)).strip()


GENERIC_LABEL = re.compile(r"^[A-Za-z][A-Za-z0-9 '&/().,\-]{1,44}$")

#: A label word must account for this share of the text before the text counts
#: as that kind of label. Without it, the stray "box" in "If you have a P.O.
#: box, see instructions" would classify a whole address label as non-PII.
DOMINANCE = 0.3
VALUE_MARKERS = re.compile(r"@|\d{4,}|\$\s?[\d,]+|\d{3}[.\-]\d{3}[.\-]\d{4}")


def _carries_a_value(text: str) -> bool:
    """True if the line contains data, so it cannot be a label line on its own.

    "Daytime phone 408.555.0198  Email m.gonzalez@fastmail.co" contains the word
    "phone", but it is a value line. Treating it as a label would protect it from
    redaction and delete every detection on it.
    """
    return bool(VALUE_MARKERS.search(text))


def _buried(cleaned: str, match) -> bool:
    """True when the label word sits deep inside a longer line, so the line is a
    SENTENCE that merely mentions it. "Mary Jones opened the account." matched the
    bank-account label on the word "account", turned the whole line into a protected
    label, and the client's name in it was never redacted. A real label leads with
    its phrase ("Home address (number and street). If you have ...", "Your first
    name and middle initial"): at most a couple of modifier words come before it."""
    before = cleaned[: match.start()]
    # A conditional lead-in is form idiom, not prose: "If joint return, spouse's
    # first name and middle initial". The label phrase leads once the "If ...,"
    # clause has ended at its comma. Without this the spouse's first-name field
    # on Form 1040 had no label at all, and the name depended on a model guess.
    lead_in = re.match(r"^\s*if\b[^,.;:]{0,40},\s*", before, re.I)
    if lead_in:
        before = before[lead_in.end():]
    return len(cleaned.split()) > 4 and len(before.split()) > 2


#: A place NAME ending in a label word: "Lakeside City", "SALT LAKE CITY", "Jersey City".
_PLACE_NAME = re.compile(r"^(?:[^\W\d_][\w.'’\-]*\s+){1,3}(?:city|town)\.?$", re.I)


def _is_place_name(cleaned: str) -> bool:
    """True for a city value that merely ENDS in "City"/"Town".

    The address label pattern matched the word "CITY" inside the value "UNION
    CITY", made the value a protected label, and the city was never redacted -
    on every page it appeared. A real label LEADS with its word ("City, town or
    post office") or is the word alone; a place name has its own words first.
    The words before it must not be form vocabulary, so "Your city" and
    "Home town" stay labels.
    """
    if not _PLACE_NAME.match(cleaned):
        return False
    from .heuristics import FORM_VOCABULARY

    words = [w.strip(".,'’").lower() for w in cleaned.split()[:-1]]
    modifiers = FORM_VOCABULARY | {"your", "my", "his", "her", "their", "spouse's", "mailing", "current",
                                   "previous", "birth", "resident", "residence", "foreign"}
    return not any(w in modifiers for w in words)


_FINANCIAL_TERM = re.compile(r"wages|amount|withh|deduction|rate\b")


def _financial_head_end(cleaned: str, rs: RuleSet, financial_only: bool = True) -> int:
    """Where the LAST whole-word FINANCIAL term (an amount's caption) ends, or -1.

    Only the money vocabulary takes part. Structural words ("box", "line", "form",
    "page") are furniture inside instructions: "Home address (number and street).
    If you have a P.O. box, see instructions." is an address caption, not a box.
    """
    end = -1
    for pattern in rs.non_pii_labels:
        if financial_only and not _FINANCIAL_TERM.search(pattern.pattern):
            continue
        for m in pattern.finditer(cleaned):
            a, b = m.start(), m.end()
            while a < b and cleaned[a].isspace():
                a += 1
            if b - a < 3:
                continue
            if (a > 0 and cleaned[a - 1].isalnum()) or (b < len(cleaned) and cleaned[b].isalnum()):
                continue  # "pay" inside "payer", "tax" inside "taxpayer"
            end = max(end, b)
    return end


def _match_label(text: str, rs: RuleSet) -> Optional[tuple[list[PiiType], bool, bool]]:
    """Returns (expected_types, is_non_pii, is_unknown), or None if not a label."""
    cleaned = _clean(text)
    if not cleaned or len(cleaned) > 110:
        return None
    non_pii_dominant = any(
        (m := pattern.search(cleaned)) and len(m.group().strip()) / max(len(cleaned), 1) >= DOMINANCE
        for pattern in rs.non_pii_labels
    )
    best: Optional[tuple[list[PiiType], int]] = None
    for rule in rs.labels:
        m = rule.regex.search(cleaned)
        # Require a substantial match so that a stray "name" inside unrelated
        # prose does not turn the whole line into a field label.
        if m and len(m.group().strip()) >= 3 and not _buried(cleaned, m):
            # English labels put the head noun LAST: "Spouse's/RDP's DOB" is a
            # date of birth, "Taxpayer SSN" an SSN. Ranking by match length
            # alone made the role word win ("spouse" is longer than "dob"), so
            # a DOB column was typed PERSON. Rank by where the match ENDS, then
            # by length.
            span = (m.end(), len(m.group().strip()))
            if best is None or span > best[1]:
                best = (list(rule.expects), span)
    # The head noun (the term that ends LAST) decides across BOTH lists.
    # W-2 box 3 "Social security wages" and box 5 "Medicare wages and tips" name
    # AMOUNTS: typed SSN and Medicare ID, their figures lost the money protection
    # and were replaced. The other way round, "Federal tax ID" names an EIN: a
    # dominant "federal tax" used to make it non-PII, so its value was never bound.
    fin_end = _financial_head_end(cleaned, rs)
    any_end = _financial_head_end(cleaned, rs, financial_only=False)
    if best is not None and best[1][0] > any_end:
        if _is_place_name(cleaned):
            return None
        return best[0], False, False
    if non_pii_dominant or (best is not None and fin_end > best[1][0]):
        return [], True, False
    if best is not None:
        if _is_place_name(cleaned):
            return None
        return best[0], False, False
    # Unrecognised but label-shaped. Real forms are full of these; refusing to
    # bind their values is the main source of missed PII. The values themselves
    # still have to look identity-bearing before anything is redacted.
    if GENERIC_LABEL.match(cleaned) and any(ch.isalpha() for ch in cleaned):
        return [], False, True
    return None


def detect_labels(doc: Document, ruleset: Optional[RuleSet] = None) -> list[LabelRegion]:
    rs = ruleset or load_rules()
    labels: list[LabelRegion] = []
    for page in doc.pages:
        for line in page.lines:
            labels.extend(_labels_in_line(line, rs))
    return labels


def _split_value_bearing_label(line: Line, raw: str, rs: RuleSet) -> list[LabelRegion]:
    """Labels from a pre-colon span that also contains values.

    The span is cut at runs of two or more spaces (a gap between fields). In each
    piece, the words up to the first token that carries a digit, an @ or a $ are the
    label ("Date of birth"); the rest is that field's value and is NOT label. The last
    piece is the label the colon belongs to ("Nationality:")."""
    out: list[LabelRegion] = []
    pieces = list(re.finditer(r"\S+(?: \S+)*", raw))
    for index, piece in enumerate(pieces):
        words = piece.group().split(" ")
        label_words: list[str] = []
        for word in words:
            if any(ch.isdigit() for ch in word) or "@" in word or "$" in word:
                break
            label_words.append(word)
        label = " ".join(label_words)
        if not label:
            continue
        start, end = piece.start(), piece.start() + len(label)
        if index == len(pieces) - 1 and len(label_words) == len(words):
            end += 1  # the colon belongs to the field it names
        matched = _match_label(label, rs)
        rect = line.rect_for(start, end)
        if matched is not None and rect is not None:
            expects, non_pii, unknown = matched
            out.append(LabelRegion(text=label, line=line, start=start, end=end, rect=rect,
                                   expected_types=expects, non_pii=non_pii, unknown=unknown))
    return out


_LATER_LABEL = re.compile(r"(?<=\S)(?: {2,}|\t+)(?P<lab>[A-Za-z][A-Za-z '&/().,\-]{1,40}?):")


def _later_labels(line: Line, after: int, rs: RuleSet) -> list[LabelRegion]:
    """Further labels on the same line, after a gap: "Taxpayer name: John Smith     Total
    tax: $12,500". Only the first colon used to be read, so the first value ran to the
    end of the line, took the second field with it, and the financial guard then discarded
    the whole thing for touching "$12,500"."""
    out: list[LabelRegion] = []
    for match in _LATER_LABEL.finditer(line.text, after):
        label = match.group("lab")
        start = match.start("lab")
        end = match.end()  # the colon belongs to the field it names
        matched = _match_label(label, rs)
        rect = line.rect_for(start, end)
        if matched is not None and rect is not None:
            expects, non_pii, unknown = matched
            out.append(LabelRegion(text=label.strip(), line=line, start=start, end=end, rect=rect,
                                   expected_types=expects, non_pii=non_pii, unknown=unknown))
    return out


def _labels_in_line(line: Line, rs: RuleSet) -> list[LabelRegion]:
    text = line.text
    out: list[LabelRegion] = []

    colon = COLON_RE.match(text)
    if colon and _carries_a_value(colon.group("label")):
        # "Date of birth 11/02/1979   Nationality: Brazil" - two fields on one line.
        # Everything before the first colon used to be ONE label, so the date of birth
        # sat inside a protected "label" and was never redacted (and, with the unified
        # gate, an AI finding for it was rejected as label text).
        return _split_value_bearing_label(line, colon.group("label"), rs)
    if colon:
        raw = colon.group("label")
        matched = _match_label(raw, rs)
        if matched is not None:
            expects, non_pii, unknown = matched
            start, end = 0, len(raw) + 1  # include the colon in the label region
            rect = line.rect_for(start, end)
            if rect:
                out.append(
                    LabelRegion(
                        text=raw.strip(),
                        line=line,
                        start=start,
                        end=end,
                        rect=rect,
                        expected_types=expects,
                        non_pii=non_pii,
                        unknown=unknown,
                    )
                )
        out.extend(_later_labels(line, len(raw) + 1, rs))
        return out

    # Standalone label line: "Name, address, and zip code" with the value stacked
    # underneath (spec sections 14 and 84).
    if _carries_a_value(text):
        return out

    header = _header_row_cells(line, rs)
    if header:
        return header

    matched = _match_label(text, rs)
    if matched is not None:
        expects, non_pii, unknown = matched
        if unknown:
            # A standalone line with no colon is too weak a signal on its own.
            return out
        rect = line.rect_for(0, len(text))
        if rect:
            out.append(
                LabelRegion(
                    text=text.strip(),
                    line=line,
                    start=0,
                    end=len(text),
                    rect=rect,
                    expected_types=expects,
                    non_pii=non_pii,
                    unknown=unknown,
                )
            )
    return out


_CELL_GAP = re.compile(r"\S+(?: \S+)*")


def text_cells(text: str) -> list[tuple[int, int]]:
    """(start, end) of each cell of a line whose cells are separated by runs of
    two or more spaces - how a plain-text table row is extracted."""
    return [(m.start(), m.end()) for m in _CELL_GAP.finditer(text.replace("\t", "  "))]


def _header_row_cells(line: Line, rs: RuleSet) -> list[LabelRegion]:
    """A table header extracted as ONE line: "Employee name     SSN     Salary".

    Matched as a whole, the line was one unrecognised caption, so no column was
    typed and the names in the table were never found (golden benchmark,
    table_column_typing - neither model tags a name in a whitespace-aligned row).
    Every cell must itself be a recognised caption (typed or non-PII) and at
    least one must name an identity, so a sentence never becomes a header."""
    cells = text_cells(line.text)
    if len(cells) < 2:
        return []
    out: list[LabelRegion] = []
    for start, end in cells:
        cell = line.text[start:end]
        matched = _match_label(cell, rs)
        if matched is None or matched[2]:
            return []
        expects, non_pii, _unknown = matched
        rect = line.rect_for(start, end)
        if rect is None:
            return []
        out.append(LabelRegion(text=cell, line=line, start=start, end=end, rect=rect,
                               expected_types=expects, non_pii=non_pii, unknown=False))
    if not any(lb.expected_types and not lb.non_pii for lb in out):
        return []
    return out


def label_line_keys(labels: list[LabelRegion]) -> set[tuple[int, int, int]]:
    """Lines that START with a label - never eligible as stacked value lines.

    This includes "Taxable income: $123,456", which begins a new (non-PII)
    field and must therefore terminate the preceding field's value group.
    """
    return {lb.line.key() for lb in labels if lb.start == 0}
