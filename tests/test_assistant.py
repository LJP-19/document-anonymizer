"""0.45.0: plain-language change requests ("Ask for a change"). Every value is fictional.

Owner's request: after an output is produced, say things like "change all <name> to
John Doe", "black out this", "remove the anonymization on page 3", "anonymize all
PII on page 2", "re-check", "page 4 has non-PII redacted, fix it" - consistent and
applied to every instance unless the request names pages.
"""
from __future__ import annotations

import pymupdf
import pytest

from app.assistant import Assistant, parse
from app.assistant.llm_intent import command_from_json
from app.decisions.manager import DecisionState
from app.detection.types import PiiType
from app.session import AnonymizationSession

pytestmark = pytest.mark.usefixtures("isolated_home")


@pytest.fixture(autouse=True)
def _rules_only(monkeypatch):
    monkeypatch.setenv("DOCANON_LLM", "0")
    monkeypatch.setenv("DOCANON_SECOND_PASS", "0")


# -- understanding the words -------------------------------------------------------


@pytest.mark.parametrize("text, action, value, replacement, pages, only", [
    ("can you change all Torvin Quell to John Doe", "change", "Torvin Quell", "John Doe", None, False),
    ("Replace every instance of Torvin Quell with John Doe please", "change", "Torvin Quell", "John Doe", None, False),
    ('change "Quell" to "Doe" only on page 2', "change", "Quell", "Doe", {1}, True),
    ("Torvin Quell should be John Doe", "change", "Torvin Quell", "John Doe", None, False),
    ("use John Doe instead of Torvin Quell", "change", "Torvin Quell", "John Doe", None, False),
    ("blackout 512-48-7391", "blackout", "512-48-7391", "", None, False),
    ("black out Brindlewood Fabrication on page 1", "blackout", "Brindlewood Fabrication", "", {0}, False),
    ("anonymize Brindlewood Fabrication", "anonymize", "Brindlewood Fabrication", "", None, False),
    ("don't anonymize Federal", "keep", "Federal", "", None, False),
    ("Federal is not PII", "keep", "Federal", "", None, False),
    ("remove the anonymization on page 3", "page_keep", "", "", {2}, True),
    ("undo the redactions on pages 2-4", "page_keep", "", "", {1, 2, 3}, True),
    ("anonymize all PII on page 2", "page_anonymize", "", "", {1}, False),
    ("anonymize all pii only on page 2", "page_anonymize", "", "", {1}, True),
    ("re-check again all PII", "recheck", "", "", None, False),
    ("page 4 has a lot of non-PII redacted fix it", "fix_non_pii", "", "", {3}, False),
    ("on pg 4 you redacted form labels by mistake", "fix_non_pii", "", "", {3}, False),
    ("undo", "undo", "", "", None, False),
    ("swap out Torvin Quell for Ana Ruiz but just on pg 2", "change", "Torvin Quell", "Ana Ruiz", {1}, True),
    ("could you get rid of the red text on the second page", "page_keep", "", "", {1}, True),
    ("anonymize all PII on the 3rd page", "page_anonymize", "", "", {2}, False),
])
def test_requests_are_understood(text, action, value, replacement, pages, only):
    c = parse(text)
    assert c is not None, text
    assert (c.action, c.value, c.replacement, c.pages, c.only) == (action, value, replacement, pages, only)


def test_a_kind_of_value_is_understood_as_a_type():
    c = parse("black out all SSNs")
    assert c.action == "blackout" and c.types and PiiType.SSN in c.types and c.value == ""
    assert PiiType.PHONE in parse("anonymize the phone numbers").types


def test_something_else_is_not_guessed_at():
    assert parse("what's the weather like") is None
    assert parse("") is None


# -- doing it, on a fictional two-page return -------------------------------------------


def _return(path):
    d = pymupdf.open()
    p1 = d.new_page(width=612, height=792)
    for x, y, text, font in [
        (72, 80, "Your first name and middle initial", "hebo"), (72, 92, "Torvin", "cour"),
        (260, 80, "Last name", "hebo"), (260, 92, "Quell", "cour"),
        (420, 80, "Your social security number", "hebo"), (420, 92, "512-48-7391", "cour"),
        (72, 130, "Employer's name", "hebo"), (72, 142, "Brindlewood Fabrication", "cour"),
        (72, 180, "Full name", "hebo"), (72, 192, "Torvin Quell", "cour"),
    ]:
        p1.insert_text((x, y), text, fontname=font, fontsize=7 if font == "hebo" else 10)
    p2 = d.new_page(width=612, height=792)
    p2.insert_text((72, 60), "Torvin Quell  512-48-7391", fontname="cour", fontsize=10)
    p2.insert_text((72, 100), "Statement 1 - Brindlewood Fabrication", fontname="cour", fontsize=10)
    p2.insert_text((72, 140), "Total wages   85,000", fontname="cour", fontsize=10)
    p2.insert_text((72, 180), "Prepared with Halvorsen Ledger", fontname="cour", fontsize=10)
    d.save(str(path))
    d.close()


@pytest.fixture
def session(tmp_path):
    src = tmp_path / "return.pdf"
    _return(src)
    s = AnonymizationSession(source_path=str(src))
    s.analyse()
    s.decisions.approve_auto_eligible(s.candidates)
    return s


def _ask(assistant, text):
    p = assistant.propose(text)
    assert p.apply is not None, f"{text!r} -> {p.summary}"
    return p, p.apply()


def _replacements(s, original):
    return {(t.page_no, t.replacement) for t in s.plan().targets if t.original == original}


def test_change_a_name_everywhere_with_one_replacement(session):
    a = Assistant(session)
    p, _ = _ask(a, "change all Torvin Quell to John Doe")
    assert "2 place" in p.summary or "place(s)" in p.summary
    full = _replacements(session, "Torvin Quell")
    assert {pg for pg, _ in full} == {0, 1}, full
    assert {r for _, r in full} == {"John Doe"}
    # The parts of the same person follow (Torvin -> John, Quell -> Doe).
    assert {r for _, r in _replacements(session, "Quell")} == {"Doe"}
    assert {r for _, r in _replacements(session, "Torvin")} == {"John"}


def test_change_by_naming_the_replacement_the_person_sees(session):
    a = Assistant(session)
    shown = next(t.replacement for t in session.plan().targets if t.original == "Torvin Quell")
    _ask(a, f"change {shown} to John Doe")
    assert {r for _, r in _replacements(session, "Torvin Quell")} == {"John Doe"}


def test_a_change_limited_to_a_page_stays_there_and_warns(session):
    a = Assistant(session)
    before = _replacements(session, "Torvin Quell")
    p, _ = _ask(a, "change Torvin Quell to John Doe only on page 2")
    assert "page 1" in p.warning
    after = dict(_replacements(session, "Torvin Quell"))
    assert after[1] == "John Doe"
    assert after[0] == dict(before)[0], "page 1 must keep its replacement"


def test_blackout_a_value_and_a_type(session):
    a = Assistant(session)
    _ask(a, "black out Brindlewood Fabrication")
    bars = [t for t in session.plan().targets if t.original == "Brindlewood Fabrication"]
    assert {t.page_no for t in bars} == {0, 1} and all(t.blackout for t in bars)
    _ask(a, "black out all SSNs")
    ssn = [t for t in session.plan().targets if "512" in t.original]
    assert ssn and all(t.blackout for t in ssn)


def test_anonymize_a_value_no_detector_found_everywhere(session):
    a = Assistant(session)
    assert not _replacements(session, "Halvorsen Ledger")
    _ask(a, "anonymize Halvorsen Ledger")
    got = _replacements(session, "Halvorsen Ledger")
    assert got and all(r and r != "Halvorsen Ledger" for _, r in got)


def test_keep_a_value_everywhere(session):
    a = Assistant(session)
    _ask(a, "don't anonymize Brindlewood Fabrication")
    assert not _replacements(session, "Brindlewood Fabrication")


def test_remove_every_change_on_one_page_only(session):
    a = Assistant(session)
    p, _ = _ask(a, "remove the anonymization on page 2")
    assert p.warning, "the same values stay replaced on page 1 - the person must be told"
    pages = {t.page_no for t in session.plan().targets}
    assert 1 not in pages and 0 in pages


def test_anonymize_all_on_a_page_carries_to_the_same_values_elsewhere(session):
    a = Assistant(session)
    _ask(a, "remove the anonymization on page 2")
    _ask(a, "remove the anonymization on page 1")
    assert not session.plan().targets
    _ask(a, "anonymize all PII on page 1")
    pages = {t.page_no for t in session.plan().targets}
    assert pages == {0, 1}, "values replaced on page 1 are replaced where they repeat"
    ssn = {t.replacement for t in session.plan().targets if "512" in t.original}
    assert len(ssn) == 1, "one replacement per value"


def test_non_pii_on_a_page_is_restored_and_real_pii_is_not(session):
    a = Assistant(session)
    # Make a form word look replaced, the way a misfiring detector would.
    page2 = session.document.pages[1]
    line = next(ln for ln in page2.lines if ln.text.startswith("Total wages"))
    from app.detection.types import Candidate, Source

    # What a caption binding the wrong line looks like: label-confirmed, so the
    # authorization policy approves it - but it is the form's own words.
    junk = Candidate(pii_type=PiiType.PERSON, text="Total wages", page_no=1,
                     rect=line.rect_for(0, 11), line=line, start=0, end=11, confidence=0.95,
                     source=Source.GROUP, label_confirmed=True)
    session.detection.candidates.append(junk)
    session.decisions.register([junk])
    session.decisions.approve_auto_eligible([junk])
    assert any(t.original == "Total wages" for t in session.plan().targets), "setup: it must be applied"
    p, _ = _ask(a, "page 2 has a lot of non-PII redacted, fix it")
    assert any("Total wages" in d for d in p.details)
    originals = {t.original for t in session.plan().targets}
    assert "Total wages" not in originals
    assert "Torvin Quell" in originals and "512-48-7391" in originals


def test_recheck_replaces_an_occurrence_left_readable(session):
    a = Assistant(session)
    # The person kept one occurrence by mistake earlier - no: leave one undetected.
    p2 = [c for c in session.candidates if c.page_no == 1 and "Brindlewood" in c.text]
    for c in p2:
        session.detection.candidates.remove(c)
    assert {t.page_no for t in session.plan().targets if "Brindlewood" in t.original} == {0}
    _p, message = _ask(a, "re-check everything")
    assert "Re-check done" in message
    assert {t.page_no for t in session.plan().targets if "Brindlewood" in t.original} == {0, 1}


def test_undo_restores_exactly(session):
    a = Assistant(session)
    before = sorted((t.page_no, t.original, t.replacement, t.blackout) for t in session.plan().targets)
    _ask(a, "change all Torvin Quell to John Doe")
    _ask(a, "black out all SSNs")
    _ask(a, "anonymize Halvorsen Ledger")
    for _ in range(3):
        _ask(a, "undo")
    after = sorted((t.page_no, t.original, t.replacement, t.blackout) for t in session.plan().targets)
    assert after == before
    assert a.propose("undo").apply is None, "nothing left to undo"


def test_a_value_not_in_the_document_is_reported_not_invented(session):
    p = Assistant(session).propose("change Zebulon Marsh to John Doe")
    assert p.apply is None and "could not find" in p.summary


def test_a_page_the_document_does_not_have_is_reported(session):
    p = Assistant(session).propose("remove the anonymization on page 9")
    assert p.apply is None and "2 page" in p.summary


def test_the_written_file_carries_the_chat_change_and_passes_the_export_check(session, tmp_path):
    a = Assistant(session)
    _ask(a, "change all Torvin Quell to John Doe")
    _ask(a, "black out Brindlewood Fabrication")
    out = tmp_path / "out.pdf"
    _apply, report = session.process(str(out))
    assert report.passed, [c.name for c in report.checks if not c.passed]
    with pymupdf.open(str(out)) as d:
        text = d[0].get_text() + d[1].get_text()
        red = [sp["text"] for pg in d for b in pg.get_text("dict")["blocks"] for ln in b.get("lines", [])
               for sp in ln["spans"] if sp["color"] == 0xFF0000]
    assert "Torvin" not in text and "Brindlewood" not in text and "85,000" in text
    assert any("John Doe" in r for r in red), red


# -- the AI model only translates, and may not invent ------------------------------------


def test_the_models_answer_is_validated_against_the_request():
    req = "swap out Torvin Quell for Ana Ruiz but just on pg 2"
    ok = command_from_json('{"action": "change", "value": "Torvin Quell", "replacement": "Ana Ruiz", '
                           '"pages": [2], "only_those_pages": true}', req)
    assert (ok.action, ok.value, ok.replacement, ok.pages, ok.only) == ("change", "Torvin Quell", "Ana Ruiz", {1}, True)
    # A value the person never wrote is refused, whatever the model says.
    assert command_from_json('{"action": "change", "value": "Brindlewood", "replacement": "Ana Ruiz", '
                             '"pages": [], "only_those_pages": false}', req) is None
    assert command_from_json('{"action": "unknown", "value": "", "replacement": "", "pages": [], '
                             '"only_those_pages": false}', req) is None
    assert command_from_json("not json", req) is None
    # Pages come from the request, never from the model (the real model added one).
    c = command_from_json('{"action": "change", "value": "Torvin Quell", "replacement": "Ana Ruiz", '
                          '"pages": [1], "only_those_pages": true}', "I'd rather Torvin Quell be called Ana Ruiz")
    assert c.pages is None and c.only is False


def test_an_interpreted_request_is_still_shown_before_it_is_applied(session):
    from app.assistant import Command

    a = Assistant(session, interpreter=lambda text: Command("blackout", value="Brindlewood Fabrication"))
    p = a.propose("make that firm disappear behind a bar")
    assert p.summary.startswith("I read your request as:") and p.apply is not None
    assert not any(t.blackout for t in session.plan().targets if "Brindlewood" in t.original), \
        "nothing may change before Apply"
