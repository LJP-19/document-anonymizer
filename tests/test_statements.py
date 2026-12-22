"""0.46.0: the source documents behind a return - brokerage 1099, bank statement,
RSU release, engagement letter, e-file authorization (benchmark/statements_corpus.py,
all values invented) - and the structural rules found by running them.

Before this pass 23 of 74 identity words on these documents were replaced; a bank
statement came out with its holders' names, address, member number and phone intact,
because none of them had a caption the strict policy accepts. Each rule below has a
focused test; the corpus test checks the WRITTEN file word by word.
"""
from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from app.detection.deterministic import load_rules
from app.detection.types import PiiType
from app.document.provider import NativePdfTextProvider
from app.session import AnonymizationSession
from benchmark.output_scoring import PII, NOT_PII, extract_words, kept_mask, score
from benchmark.run_forms_benchmark import geometric_labeller
from benchmark.statements_corpus import build_all


def _ner_available() -> bool:
    from app.detection.ner import ner_available

    return ner_available()


def _process(path: str, out: Path) -> AnonymizationSession:
    s = AnonymizationSession(source_path=path)
    s.analyse()
    s.decisions.approve_auto_eligible(s.candidates)
    s.process(str(out))
    return s


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    directory = tmp_path_factory.mktemp("statements")
    results = {}
    for name, (path, items) in build_all(directory / "inputs").items():
        out = directory / f"{name}.out.pdf"
        _process(path, out)
        inp = extract_words(path)
        results[name] = (score(inp, kept_mask(inp, extract_words(str(out))), geometric_labeller(items)),
                         inp, kept_mask(inp, extract_words(str(out))), geometric_labeller(items))
    return results


def test_no_non_pii_word_is_changed_on_any_statement(corpus):
    """Holds with or without the models: amounts, dates, fund names, the bank's own
    letterhead address and every caption stay exactly as printed."""
    wrong = []
    for name, (s, inp, mask, lab) in corpus.items():
        for page, page_mask in zip(inp, mask):
            for word, kept in zip(page, page_mask):
                if not kept and lab(word)[0] == NOT_PII:
                    wrong.append((name, lab(word)[1]))
    assert wrong == []


@pytest.mark.skipif(not _ner_available(), reason="needs the spaCy model to name the people")
def test_statements_are_anonymized_without_captions(corpus):
    for name in ("brokerage_1099", "bank_statement", "efile_authorization"):
        s = corpus[name][0]
        assert s.fn == 0, f"{name}: {s.fn} identity word(s) left readable"
    total_tp = sum(r[0].tp for r in corpus.values())
    total_fn = sum(r[0].fn for r in corpus.values())
    # Held by design, listed for review: a generic "Company:" caption and a
    # signature with no caption.
    assert total_tp / (total_tp + total_fn) >= 0.9


# --- focused rules ---------------------------------------------------------

def _pdf(tmp_path, rows, name="t.pdf"):
    doc = pymupdf.open()
    page = doc.new_page()
    for x, y, text, colour in rows:
        page.insert_text((x, y), text, fontsize=10, fontname="helv", color=colour)
    path = str(tmp_path / name)
    doc.save(path)
    return path


BLACK, GREY = (0, 0, 0), (0.25, 0.25, 0.3)


@pytest.mark.skipif(not _ner_available(), reason="the addressee is named by the spaCy model")
def test_a_persons_mailing_block_confirms_itself(tmp_path):
    path = _pdf(tmp_path, [(54, 100, "Tobias R. Achterberg", BLACK), (54, 113, "88 Quillfeather Lane", BLACK),
                           (54, 126, "Beaverton, OR 97006", BLACK)])
    s = AnonymizationSession(source_path=path)
    s.analyse()
    applied = {c.text for c in s.decisions.approve_auto_eligible(s.candidates) or []} | {
        c.text for c in s.candidates if s.decisions.state(c).value == "ACCEPTED"}
    assert {"88 Quillfeather Lane", "Beaverton, OR 97006"} <= applied
    assert any("Achterberg" in t for t in applied)


def test_an_institutions_own_address_block_is_not_confirmed(tmp_path):
    """No person above the street: a bank's, payer's or agency's address is public."""
    from app.detection.mailing_block import EVIDENCE

    path = _pdf(tmp_path, [(54, 100, "Harborline Federal Credit Union", BLACK),
                           (54, 113, "1200 Harbor Way", BLACK), (54, 126, "Portland, OR 97208", BLACK),
                           (54, 160, "PO Box 7700, Portland OR 97208", BLACK)])
    s = AnonymizationSession(source_path=path)
    s.analyse()
    assert not any(EVIDENCE in e.detail for c in s.candidates for e in c.evidence)
    assert not [c for c in s.candidates if s.decisions.state(c).value == "ACCEPTED"]


def test_mailing_block_needs_the_deterministic_address_lines(tmp_path):
    """A name over two ordinary lines is not a block: nothing is confirmed."""
    from app.detection.mailing_block import confirm_mailing_blocks
    from app.detection.types import Candidate, Source

    doc = NativePdfTextProvider().load(_pdf(tmp_path, [(54, 100, "Tobias Achterberg", BLACK),
                                                       (54, 113, "Thanks for the update", BLACK),
                                                       (54, 126, "See you soon", BLACK)]))
    line = doc.pages[0].lines[0]
    person = Candidate(pii_type=PiiType.PERSON, text=line.text, page_no=0, rect=line.bbox, line=line,
                       start=0, end=len(line.text), confidence=0.6, source=Source.NER)
    assert confirm_mailing_blocks(doc, [person]) == 0
    assert not getattr(person, "label_confirmed", False)


def test_a_colon_caption_binds_a_value_further_right_on_its_row(tmp_path):
    from app.detection.deterministic import detect_deterministic
    from app.detection.groups import build_groups

    doc = NativePdfTextProvider().load(_pdf(tmp_path, [(54, 100, "Email:", GREY), (164, 100, "kw@fern.example", BLACK),
                                                       (54, 114, "Phone:", GREY), (164, 114, "(503) 555-0188", BLACK)]))
    groups, _labels, _c = build_groups(doc, detect_deterministic(doc, load_rules()), load_rules())
    bound = {g.label.text: [ln.text for ln in g.value_lines] for g in groups}
    assert bound.get("Email") == ["kw@fern.example"]
    assert bound.get("Phone") == ["(503) 555-0188"]


def test_new_role_and_number_captions():
    from app.detection.labels import _match_label

    rs = load_rules()
    assert _match_label("Participant", rs)[0] == [PiiType.PERSON]
    assert _match_label("Primary account holder", rs)[0] == [PiiType.PERSON]
    assert _match_label("Member number", rs)[0] == [PiiType.ACCOUNT_ID]
    # Not people: a bare "Owner" and a balance-sheet line stay unrecognised.
    assert _match_label("Owner's equity", rs)[0] == []
    assert _match_label("Owner", rs)[0] == []


def test_a_salutation_is_not_part_of_the_name_and_two_names_are_two(tmp_path):
    from app.detection.engine import _trim_honorifics
    from app.detection.types import Candidate, Source

    doc = NativePdfTextProvider().load(_pdf(tmp_path, [(54, 100, "Dear Priyanka and Anselm,", BLACK)]))
    line = doc.pages[0].lines[0]
    c = Candidate(pii_type=PiiType.PERSON, text="Dear Priyanka and Anselm", page_no=0, rect=line.bbox,
                  line=line, start=0, end=24, confidence=0.6, source=Source.NER)
    assert [x.text for x in _trim_honorifics([c])] == ["Priyanka", "Anselm"]


def test_a_single_line_table_header_types_its_columns_and_finds_the_names(tmp_path):
    """Neither model tags a name in a whitespace-aligned row; the header does."""
    from app.detection.labels import detect_labels

    path = _pdf(tmp_path, [(72, 60, "Employee name          SSN               Salary", BLACK),
                           (72, 74, "Odalys Verhoeven       123-45-6789       $85,000", BLACK)])
    doc = NativePdfTextProvider().load(path)
    assert [lb.text for lb in detect_labels(doc, load_rules())] == ["Employee name", "SSN", "Salary"]
    from app.detection.engine import _type_from_table_columns

    # The column alone must find it (no detector proposed anything here).
    cells = _type_from_table_columns(doc, [], load_rules())
    assert [(c.text, c.pii_type) for c in cells] == [("Odalys Verhoeven", PiiType.PERSON)]
    s = AnonymizationSession(source_path=path)
    s.analyse()
    found = {c.text: c.pii_type for c in s.candidates}
    assert found.get("Odalys Verhoeven") is PiiType.PERSON
    assert "$85,000" not in found
