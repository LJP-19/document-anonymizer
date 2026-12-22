"""A USPS-style mailing block confirms itself, the way a field label does.

Statements, letters, 1099 composites and notices print the client's name and
address with NO caption:

    TOBIAS R. ACHTERBERG          <- addressee (1-3 lines)
    IMANI ACHTERBERG
    88 QUILLFEATHER LANE          <- street / PO Box (1-2 lines)
    BEAVERTON OR 97006            <- city, state, ZIP

Under the strict rule (0.41.0: only confirmed PII is applied automatically)
every one of these values was HELD - the street and city/ZIP rules matched, a
model named the person, but no label backed them - so a bank statement or an
engagement letter came out with the client's name and address intact
(statements corpus: 1 of 15 identity words applied on a bank statement).

The block's STRUCTURE is the confirmation: a line fully matched by the
deterministic city/state/ZIP rule, directly under a line fully matched by the
street or PO Box rule, directly under one to three lines that are nothing but a
person's name (honorifics, "and", "&" allowed), all sharing one left edge with
ordinary line spacing. Each part corroborates the others; none is taken on a
model's word alone.

Deliberately NOT confirmed:
  * a block whose first line is not a person's name - an institution's own
    address (the bank's letterhead, a payer, a government agency) is public;
  * a street and city printed on ONE line ("PO Box 7700, Portland OR 97208"),
    the usual letterhead form;
  * anything set in the form's own typeface, and anything a model or pattern
    only guessed without a deterministic address under it.
Nothing is deleted or retyped here; candidates only gain the evidence, and the
one authorization policy (decisions.authorization.assess) still decides.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

from .types import Candidate, Evidence, PiiType, Source

EVIDENCE = "mailing block: addressee, street and city/state/ZIP stacked under one left edge"

#: Left edges within this many points are the same column.
EDGE_TOLERANCE = 4.0
#: A gap between rows larger than this many line heights ends the block.
ROW_GAP_FACTOR = 0.9
#: Share of a line's letters and digits a rule match must cover.
LINE_COVERAGE = 0.75
MAX_ADDRESSEE_LINES = 3
MAX_STREET_LINES = 2

_CITY_RULE = "rule=city_state_zip"
_STREET_RULES = ("rule=street_address", "rule=po_box")
_FILLER = {"and", "&", "mr", "mrs", "ms", "miss", "mx", "dr", "prof", "c/o", "jr", "sr", "ii", "iii", "iv"}
_COMPANY_WORDS = re.compile(
    r"\b(inc|llc|llp|ltd|corp|corporation|company|co|bank|trust|union|federal|fund|"
    r"partners|group|holdings|associates|services|securities|insurance|department|"
    r"service|agency|university|college|school|hospital|clinic|church|foundation)\b\.?",
    re.I,
)


def _alnum(text: str) -> int:
    return sum(ch.isalnum() for ch in text)


def _covered(line, cands: Iterable[Candidate]) -> int:
    marks = [False] * len(line.text)
    for c in cands:
        for i in range(max(c.start, 0), min(c.end, len(line.text))):
            marks[i] = True
    return sum(1 for i, ch in enumerate(line.text) if marks[i] and ch.isalnum())


def _rule_line(line, by_line: dict, rules: tuple) -> list:
    hits = [c for c in by_line.get(line.key(), [])
            if c.source is Source.REGEX and any(e.detail in rules for e in c.evidence)]
    total = _alnum(line.text)
    if not hits or not total or _covered(line, hits) < LINE_COVERAGE * total:
        return []
    return hits


def _person_line(line, by_line: dict) -> list:
    """The PERSON candidates making up the whole line, or [] if anything else is on it."""
    if _COMPANY_WORDS.search(line.text):
        return []
    people = [c for c in by_line.get(line.key(), [])
              if c.pii_type is PiiType.PERSON and not getattr(c, "blackout", False)]
    if not people:
        return []
    rest = list(line.text)
    for c in people:
        for i in range(max(c.start, 0), min(c.end, len(rest))):
            rest[i] = " "
    leftover = [w.strip(".,;:()").lower() for w in "".join(rest).split()]
    if any(w and w not in _FILLER for w in leftover):
        return []
    return people


def _stacked(upper, lower) -> bool:
    if abs(upper.bbox[0] - lower.bbox[0]) > EDGE_TOLERANCE:
        return False
    height = max(upper.bbox[3] - upper.bbox[1], lower.bbox[3] - lower.bbox[1], 1.0)
    gap = lower.bbox[1] - upper.bbox[3]
    return -0.3 * height <= gap <= ROW_GAP_FACTOR * height


def _line_above(line, ordered: list) -> Optional[object]:
    """The nearest line above that shares the left edge, if it is stacked."""
    best = None
    for other in ordered:
        if other is line or other.bbox[3] > line.bbox[1] + 1.0:
            continue
        if abs(other.bbox[0] - line.bbox[0]) > EDGE_TOLERANCE:
            continue
        if best is None or other.bbox[3] > best.bbox[3]:
            best = other
    if best is None or not _stacked(best, line):
        return None
    # Something else in the gap between them (another column's text overlapping
    # this edge) means they are not one block.
    return best


def confirm_mailing_blocks(doc, candidates: list, form_styles=None) -> int:
    """Mark each part of a person's mailing block as confirmed by its structure.

    Returns how many candidates gained the confirmation."""
    from ..decisions.authorization import _only_detector_doubt
    from .layout_style import in_form_style

    by_line: dict = {}
    for c in candidates:
        if c.line is not None and c.source is not Source.MANUAL:
            by_line.setdefault(c.line.key(), []).append(c)
    confirmed = 0
    for page in doc.pages:
        ordered = [ln for ln in page.lines if ln.text.strip()]
        for city_line in ordered:
            city = _rule_line(city_line, by_line, (_CITY_RULE,))
            if not city:
                continue
            block_lines = [city_line]
            parts: list = list(city)
            line = city_line
            streets = 0
            while streets < MAX_STREET_LINES:
                above = _line_above(line, ordered)
                hits = _rule_line(above, by_line, _STREET_RULES) if above is not None else []
                if not hits:
                    break
                parts.extend(hits)
                block_lines.append(above)
                line = above
                streets += 1
            if not streets:
                continue
            people: list = []
            for _ in range(MAX_ADDRESSEE_LINES):
                above = _line_above(line, ordered)
                found = _person_line(above, by_line) if above is not None else []
                if not found:
                    break
                people.extend(found)
                block_lines.append(above)
                line = above
            if not people:
                continue          # an institution's own address: public
            if form_styles and any(in_form_style(ln, form_styles) for ln in block_lines):
                continue
            for c in parts + people:
                if getattr(c, "label_confirmed", False):
                    continue
                c.label_confirmed = True
                c.evidence = list(c.evidence) + [Evidence(Source.GROUP, EVIDENCE, 0.1)]
                # The structure settles a detector's doubt about its own score or
                # type, exactly as a verified caption does - never an AI
                # objection, a failed validator or ambiguity.
                if c.needs_review and _only_detector_doubt(c.review_reason, c):
                    c.needs_review = False
                    c.evidence.append(Evidence(Source.GROUP, f"mailing block resolved detector doubt: {c.review_reason}", 0.0))
                    c.review_reason = ""
                confirmed += 1
    return confirmed
