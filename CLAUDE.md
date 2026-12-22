# Working rules for this repository

The repository is the single source of truth. A change that exists only in a
chat reply has not been made.

## Every substantive turn

Before: read the files you are about to change. The current code wins over any
earlier description of it, including this file.

After: leave the tree consistent — imports resolve, tests reflect the change,
`requirements*.txt`, `buildtools/build.py` and `.github/workflows/` still match
what the app now needs. Say which files you actually changed.

## Non-negotiable behaviours

1. **Labels are never redacted.** `Name:` stays; the value goes.
2. **A logical field group is transformed as a unit.** If a label implies PII,
   every value line bound to it is a target, including lines no detector
   classified. Partial coverage of a value line is a critical bug.
3. **Redaction is permanent.** `add_redact_annot` + `apply_redactions`. Never a
   white box, never an annotation, never an overlay.
4. **Replacement text is real red text in the content stream**, verified by
   reading span colour back from the saved file.
5. **One transformation path.** `export.redactor.apply_plan` only. If you write
   a second one, preview and export will diverge and the tests will not catch it.
6. **Financial values are preserved** unless explicitly targeted.
7. **A failed validator never deletes a detection** when label context supports
   it. Lower the confidence and flag Needs Review instead.
8. **Never claim more certainty than the checks support.** The status string is
   `EXPORT VERIFIED`, not `VERIFIED`, and never `ANONYMIZED`.
9. **No real PII in the repository**, including in tests and sample files.
10. **No network at runtime.** Models and rules are bundled. GitHub is for
    source control and CI only.

## Accuracy rules learned the hard way

GLiNER sees a sliding window of the PAGE in reading order, never a single
layout block. A block on a form is often one line, which left the model
classifying an isolated fragment.

Character normalization at extraction is strictly 1:1. A ligature expanding to
two characters shifts every offset after it and misplaces rectangles.

Column typing applies only to a real HEADER ROW - two or more labels on one
line. A lone stacked label belongs to the field-group logic; treating it as a
column header made it claim unrelated values down the page.

## Widening guards

`_complete_partial_lines` must keep whitespace when inspecting the uncovered
remainder. Joining only the non-space characters merged "Taxpayer SSN" into
"TaxpayerSSN", which matched no vocabulary entry, so the label was swallowed
into the value.

## One process

Analysis is a single process. The re-scan of the transformed output is a pass
inside it, not a stage with its own list or filter: its findings join the review
list like any other detection. Do not reintroduce a separate section for them.

## Deterministic rules are case-insensitive by default

`load_rules()` compiles every rule with re.I UNLESS the rule sets
`case_sensitive: true` in the YAML. Before this, every value-matching rule
(street suffixes, PO Box, unit markers) was case-SENSITIVE while labels were
already case-insensitive - so "4049 MICHAEL CMN" matched nothing on an
all-caps government notice and was typed PERSON by a heuristic fallback
instead, producing a garbage pseudonym.

The ONE rule that must opt OUT: city_state_zip. Half the two-letter state
codes are common English words (OR, IN, HI, ME, OK...), and matching them
case-insensitively turned "you, or your spouse" into a detected address.
Never remove `case_sensitive: true` from that rule without re-checking this.

Also fixed in the same rule: the comma between city and state is optional
now - many real mailing blocks (IRS notices among them) omit it entirely
("CINCINNATI OH 45280-2502"), and the original pattern required one.

## Cascade search on retype (main_window.py decide_group, apply_all)

When apply_all is true, route through `session.add_manual_text(..., cascade=True,
apply_to_same=True)`, never a plain list-comprehension match against
`self.session.candidates`. Matching only existing candidates is how a value
confirmed correctly on one page stayed missed on another that was never
detected at all - `add_manual_text` already does a document-wide search and
adopts what it finds; the gap was simply not calling it from this path.

## Entity graph (app/detection/entity_graph.py)

Union-find over co-occurrence (same line, or sibling value lines under one
compound header from groups.py). Deciding one candidate marks every candidate
in its connected component reviewed too - it NEVER changes what another
node's own decision is, only that it stops needing a separate look. Reads
groups.py's output; never re-derives grouping.

## PIILeakError (app/verification/verifier.py raise_if_leaked)

A thin exception wrapper around the EXISTING verify() report, for a caller
that wants exception-based flow control. Adds no new checking logic - `verify()`
already re-opens the saved file and confirms every accepted original is gone.
Only CRITICAL checks raise; a non-critical failure (financial preservation is
cosmetic-severity in some contexts) passes through.

## A cross-line match needs one Candidate per physical line

Paragraph-context Presidio can find a match spanning a "\n" join between two
Line objects ("Marisol\nEtxeberria"). There is no single Line spanning two
rows, so `_split_across_lines` breaks it into one candidate per line it
actually touches - never try to build one Candidate covering two Line
objects.

## The insert_text fallback must NEVER be dropped from _insert_replacement

insert_textbox has an internal HEIGHT requirement - roughly 1.6-1.7x the font
size for one line - that a tightly-capped, neighbour-aware pad can
legitimately fail to satisfy (real, dense documents have rows that close
together). When all four fitting attempts fail on height, the ONLY remaining
path is insert_text, which places at a baseline point with no box-height
check at all. This block was ACCIDENTALLY DROPPED during an edit in this
session and caused two replacements in an ordinary paragraph fixture to
vanish entirely - no error, no warning, just missing text. Every edit to
this function must end by confirming `"insert_text("` still appears in it.

## Plain get_text() is not proof of a visual merge - sample pixels or spans

PyMuPDF's plain get_text() joins two adjacent spans into ONE STRING with no
space whenever there is no whitespace CHARACTER between them, even when
there is real, visible pixel separation on the page. A "Mark & Macey Lang"
->"Fischer Robert Smith" APPEARING merged in plain get_text() output is not,
on its own, proof the page renders badly - sample actual pixels (a blank
horizontal run) or check get_text("dict") span x-coordinates before
concluding two replacements visually collide. Chasing this distinction
without checking it first can waste a lot of time solving a problem that
does not visually exist.

## The redactor was reverted to the LITERAL v0.8.3 code, on direct instruction

The user provided an actual archived zip of v0.8.3 rather than asking for a
memory-based reconstruction. `_insert_replacement`/`_fit_font_size`/`_safe_font`
now match that file exactly (font-flags-aware weight selection kept, since it
is unrelated to spacing). Every headroom/neighbour-capping function
(`_headroom_above/_below/_right`, `_row_headroom`) is REMOVED, not dormant -
they do not exist in this file anymore.

Known, ACCEPTED trade-off, not an oversight: this has zero protection against
two adjacent targets' boxes overlapping on a VERY tightly-spaced document
(rows a fraction of a point apart). One test
(`test_every_occurrence_survives_to_the_final_output` in test_propagation.py)
is marked xfail for exactly this synthetic case. Do NOT silently re-add
headroom capping to "fix" that xfail - it was tried, and the neighbour-aware
version was reported as rendering WORSE on real documents, repeatedly and
consistently, which is why this revert happened. Only change this again on
explicit instruction, not on grounds of "this looks more robust."

Everything else built later this session that is NOT about padding/growth
stays: `_merge_overlapping_targets` in plan.py (fixes duplicate-detection
overlaps, confirmed absent from v0.8.3's plan.py, unrelated to this),
blackout mode, font flags/origin capture, the entity graph, Presidio,
case-insensitive rules, all detection-side work untouched per the user's
explicit "only redaction, not detection" instruction.

## Simplifying the redactor's box-growth logic has been tried twice and failed both times

Removing growth/neighbour-capping "back to something simpler" broke a real,
previously-working tight-spacing case within minutes, twice, in different
ways (a missing replacement, then an empty page). The neighbour-aware
padding and growth caps are not complexity for its own sake - they are the
fix for specific, reproduced collision bugs on real dense documents. Do not
attempt a broad simplification of this function again without a specific,
reproduced problem to fix; if asked to, point back to this entry.

## Horizontal box growth must be capped against the NEXT same-row target too

`_headroom_right` in redactor.py mirrors `_headroom_above`/`_headroom_below`:
rightward growth (for a replacement wider than the original) is capped at
the nearest OTHER target on the same row, never just at the page edge. Left
uncapped, one short replacement's box grew straight into the next one on the
same line - "Mark & Macey Lang" -> "Fischer" and "Robert Smith" rendered
merged into one run, "Fischer Robert Smith", with the "&" separator
untouched between them but visually swallowed by the overlap. This was open
as a known xfail for several rounds; fixed properly, not just accepted.

## Font flags/origin are captured for weight and precise baseline ONLY

`Span.flags`/`Span.origin` preserve bold/italic and exact baseline position.
`_safe_font` reads the FLAGS BITMASK first (bit 4 = bold, bit 1 = italic),
falling back to the font-name substring check only when flags are 0 - flags
catch an obfuscated embedded font name a substring check cannot see at all.
Color is NEVER touched by any of this: replacement text stays red, always -
it is a deliberate, verified security signal (`replacement text is red` is
one of the 14 automated checks). Do not add color fidelity without the
person explicitly asking to trade that signal away.

## Geometric label exclusion is a SEPARATE safety net from strip_label_overlaps

`veto_by_label_geometry` in resolve.py checks true bounding-box overlap
(>=50% of the candidate's own area) against every label, regardless of which
Line either side belongs to. `strip_label_overlaps` only clips overlap
WITHIN one Line by character offset - it misses extraction splitting one
visual line into two Line objects, and a proposal landing on a different but
geometrically overlapping line. Keep both; they catch different failures.

## Presidio is a proposal layer only (app/detection/presidio_adapter.py)

Optional dependency, matching the LLM's pattern (requirements-presidio.txt).
It runs AFTER groups.py, since its context comes from groups.py's own label
output - never re-parses labels itself. Reuses the already-loaded
en_core_web_sm spaCy model (never en_core_web_lg, never a second copy). Every
result is a Source.NER candidate capped at confidence 0.6 with needs_review -
it proposes; the deterministic layers, label strip and form-text veto still
decide. An entity type with no ENTITY_MAP mapping stays UNCLASSIFIED, so
type-or-skip holds for it too.

If touching this file: the real presidio-analyzer NlpEngine ABC requires
get_supported_entities, is_loaded, and process_batch in addition to
process_text/is_stopword/is_punct - verified against the installed package,
not assumed. Check the real interface again if presidio-analyzer's major
version changes.

## Final review widget removal must detach before deleting

`rebuild_final_list` uses `layout.takeAt(0)` to remove a widget IMMEDIATELY,
then `deleteLater()` on the detached widget. The previous version relied on
`layout.count()` staying accurate after a `setParent(None)` + `deleteLater()`
call - but deleteLater only frees the object on the NEXT event loop turn, so a
second rebuild in the same call stack (deciding an item right after entering
final review) touched a widget mid-deletion and segfaulted the process. This
is very likely what "(Not Responding)" in the app title bar was.

## Careful mode must not exclude Source.GROUP

GROUP is label-confirmed evidence, not a guess, and it is the ONLY mechanism
that creates a joint name's household split. Excluding it (as an earlier
version did) makes Careful mode miss every joint name and stacked-field value.

## Joint names need a standalone detector, not only a grouped one

`detect_joint_names` in heuristics.py matches "X & Y Z" / "X and Y Z" on ANY
line, independent of any label or field group. The group-based household split
only fires when a name-type label is nearby; a joint name in a signature block
or elsewhere with no such label was invisible without this.

## Label words need a wide vocabulary, not just the field's own abbreviation

`INLINE_LABELS` must include every word of a multi-word label ("social",
"security", not just "ssn"), or widening can absorb part of the label into a
value on the same line. There is now also a FINAL strip_label_overlaps pass
after every widening/propagation/joint-name step, as a safety net for
whatever the per-word list still misses.

## Repetition suppression must exempt ANY already-detected line, not just labelled ones

`detect_form_text` takes the full `candidates` list, not only `labels`/`groups`.
Every line a detector has already put a candidate on is exempt from the
repeated-position veto - the previous, narrower fix only exempted group-bound
values, which missed a very common real shape: an address, ID or other value
block printed identically on every page of a multi-page return with NO
preceding label at all. Never narrow this exemption back to labels/groups only.

## Button labels must match what a button actually does

The footer button still read "Process N approved" after the mandatory
final-review gate changed what it does (redirect, not write). Renamed to
"Continue to final review (N)". Any behaviour change to a control's action
requires checking its label in the same edit.

`detect_form_text`'s repeated-position rule fires on any line at the same spot
across 3+ pages - which is exactly what a name field filled into the same box
on every page of a form looks like. It must exclude every line already bound to
a PII-typed field's value (via `groups`, not just `labels`), and propagated
hits (Source.COVERAGE) must never be re-vetoed by it on a later pass, since
propagation already confirmed the value belongs to the document's subject.

## Text-box padding: symmetric by default, capped by REAL neighbours only

Replacement text padding is 0.35x font size, up AND down, matching every
version through v0.25.0. Do not make it asymmetric or scale it to the target's
own height "for safety" - that under-pads ordinary documents to guard against a
collision that only happens on unusually tight synthetic fixtures. If a
collision case needs guarding, cap the pad using the REAL nearest neighbouring
target on the page (`_headroom_above`/`_headroom_below` in redactor.py), never
a guess based on the target's own geometry.

`_insert_replacement`'s box growth is downward-only, scaled to the target's OWN
row height (never the font size against absolute page coordinates). The old
symmetric 0.35x-font-size pad could exceed the gap to the row above on tightly
leaded documents and render replacement text overlapping the label two rows up.

## Qt lambdas connected to a signal must accept the signal's argument

A zero-arg lambda connected to `.clicked` (which emits `checked: bool`) can
silently fail to fire depending on binding path. Always `lambda _checked=False: ...`.
A GUI test helper that builds tabs by hand instead of through the real
add-tab path will silently skip any button wiring done there - mirror the real
path exactly, do not shortcut it.

## The LLM flag is --with-llm, everywhere

Renamed from --no-llm when the model went opt-in. When touching build.py or
verify_bundle.py, grep for BOTH names before editing - a half-renamed flag
passed PyInstaller successfully on both platforms and only failed at the very
last self-check step, which is expensive to catch.

## The audit model is off

It proposed form labels, headings and figures as often as real misses, and each
acceptance was a chance to damage a document. `DOCANON_LLM=1` re-enables it;
nothing ships it. GLiNER stays - it TYPES values rather than proposing them,
which is the safe direction.

## The review model is advisory (when enabled)

Its output is filtered by `is_acceptable_finding` against what the
deterministic layers already know: label regions on the page, form vocabulary,
currency patterns. Never widen the model's authority by loosening that filter -
a prompt cannot be relied on to keep a model away from captions and figures.
Company words are the one exception: a client's business IS identity.

`check_replacements` runs before anything is written: scrambled output, a date
that stopped being a date, a pseudonym repeating the original.

## Only values, never the form

`app/detection/form_text.py` identifies the document's own text - running
headers and footers, instructions, headings, recognised labels - and vetoes any
candidate sitting on it. The signals are structural, not semantic, so they hold
on forms nobody wrote a rule for. The veto runs twice: after label clipping, and
again after the later passes that add candidates.

A manual addition is never vetoed. The user has said what they want.

## Detection layers

Rules -> GLiNER -> shape heuristics -> field groups -> resolution -> compound
split -> subject identification -> propagation -> value widening -> coverage.

`LINE_GAP_FACTOR` in groups.py is measured, not guessed: within a field, lines
sit ~0.02 of line height apart; the gap before the next field is ~0.6. Do not
raise it above 0.45 without re-measuring.

Edits to constants must be verified by reading the file back. A failed
string-replace is silent and looks exactly like a fix that did not work.

## Accuracy rules learned the hard way

GLiNER sees a sliding window of the PAGE in reading order, never a single
layout block. A block on a form is often one line, which left the model
classifying an isolated fragment.

Character normalization at extraction is strictly 1:1. A ligature expanding to
two characters shifts every offset after it and misplaces rectangles.

Column typing applies only to a real HEADER ROW - two or more labels on one
line. A lone stacked label belongs to the field-group logic; treating it as a
column header made it claim unrelated values down the page.

## Widening guards

`_complete_partial_lines` must keep whitespace when inspecting the uncovered
remainder. Joining only the non-space characters merged "Taxpayer SSN" into
"TaxpayerSSN", which matched no vocabulary entry, so the label was swallowed
into the value.

## One process

Analysis is a single process. The re-scan of the transformed output is a pass
inside it, not a stage with its own list or filter: its findings join the review
list like any other detection. Do not reintroduce a separate section for them.

## Deterministic rules are case-insensitive by default

`load_rules()` compiles every rule with re.I UNLESS the rule sets
`case_sensitive: true` in the YAML. Before this, every value-matching rule
(street suffixes, PO Box, unit markers) was case-SENSITIVE while labels were
already case-insensitive - so "4049 MICHAEL CMN" matched nothing on an
all-caps government notice and was typed PERSON by a heuristic fallback
instead, producing a garbage pseudonym.

The ONE rule that must opt OUT: city_state_zip. Half the two-letter state
codes are common English words (OR, IN, HI, ME, OK...), and matching them
case-insensitively turned "you, or your spouse" into a detected address.
Never remove `case_sensitive: true` from that rule without re-checking this.

Also fixed in the same rule: the comma between city and state is optional
now - many real mailing blocks (IRS notices among them) omit it entirely
("CINCINNATI OH 45280-2502"), and the original pattern required one.

## Cascade search on retype (main_window.py decide_group, apply_all)

When apply_all is true, route through `session.add_manual_text(..., cascade=True,
apply_to_same=True)`, never a plain list-comprehension match against
`self.session.candidates`. Matching only existing candidates is how a value
confirmed correctly on one page stayed missed on another that was never
detected at all - `add_manual_text` already does a document-wide search and
adopts what it finds; the gap was simply not calling it from this path.

## Entity graph (app/detection/entity_graph.py)

Union-find over co-occurrence (same line, or sibling value lines under one
compound header from groups.py). Deciding one candidate marks every candidate
in its connected component reviewed too - it NEVER changes what another
node's own decision is, only that it stops needing a separate look. Reads
groups.py's output; never re-derives grouping.

## PIILeakError (app/verification/verifier.py raise_if_leaked)

A thin exception wrapper around the EXISTING verify() report, for a caller
that wants exception-based flow control. Adds no new checking logic - `verify()`
already re-opens the saved file and confirms every accepted original is gone.
Only CRITICAL checks raise; a non-critical failure (financial preservation is
cosmetic-severity in some contexts) passes through.

## A cross-line match needs one Candidate per physical line

Paragraph-context Presidio can find a match spanning a "\n" join between two
Line objects ("Marisol\nEtxeberria"). There is no single Line spanning two
rows, so `_split_across_lines` breaks it into one candidate per line it
actually touches - never try to build one Candidate covering two Line
objects.

## The insert_text fallback must NEVER be dropped from _insert_replacement

insert_textbox has an internal HEIGHT requirement - roughly 1.6-1.7x the font
size for one line - that a tightly-capped, neighbour-aware pad can
legitimately fail to satisfy (real, dense documents have rows that close
together). When all four fitting attempts fail on height, the ONLY remaining
path is insert_text, which places at a baseline point with no box-height
check at all. This block was ACCIDENTALLY DROPPED during an edit in this
session and caused two replacements in an ordinary paragraph fixture to
vanish entirely - no error, no warning, just missing text. Every edit to
this function must end by confirming `"insert_text("` still appears in it.

## Plain get_text() is not proof of a visual merge - sample pixels or spans

PyMuPDF's plain get_text() joins two adjacent spans into ONE STRING with no
space whenever there is no whitespace CHARACTER between them, even when
there is real, visible pixel separation on the page. A "Mark & Macey Lang"
->"Fischer Robert Smith" APPEARING merged in plain get_text() output is not,
on its own, proof the page renders badly - sample actual pixels (a blank
horizontal run) or check get_text("dict") span x-coordinates before
concluding two replacements visually collide. Chasing this distinction
without checking it first can waste a lot of time solving a problem that
does not visually exist.

## The redactor was reverted to the LITERAL v0.8.3 code, on direct instruction

The user provided an actual archived zip of v0.8.3 rather than asking for a
memory-based reconstruction. `_insert_replacement`/`_fit_font_size`/`_safe_font`
now match that file exactly (font-flags-aware weight selection kept, since it
is unrelated to spacing). Every headroom/neighbour-capping function
(`_headroom_above/_below/_right`, `_row_headroom`) is REMOVED, not dormant -
they do not exist in this file anymore.

Known, ACCEPTED trade-off, not an oversight: this has zero protection against
two adjacent targets' boxes overlapping on a VERY tightly-spaced document
(rows a fraction of a point apart). One test
(`test_every_occurrence_survives_to_the_final_output` in test_propagation.py)
is marked xfail for exactly this synthetic case. Do NOT silently re-add
headroom capping to "fix" that xfail - it was tried, and the neighbour-aware
version was reported as rendering WORSE on real documents, repeatedly and
consistently, which is why this revert happened. Only change this again on
explicit instruction, not on grounds of "this looks more robust."

Everything else built later this session that is NOT about padding/growth
stays: `_merge_overlapping_targets` in plan.py (fixes duplicate-detection
overlaps, confirmed absent from v0.8.3's plan.py, unrelated to this),
blackout mode, font flags/origin capture, the entity graph, Presidio,
case-insensitive rules, all detection-side work untouched per the user's
explicit "only redaction, not detection" instruction.

## Simplifying the redactor's box-growth logic has been tried twice and failed both times

Removing growth/neighbour-capping "back to something simpler" broke a real,
previously-working tight-spacing case within minutes, twice, in different
ways (a missing replacement, then an empty page). The neighbour-aware
padding and growth caps are not complexity for its own sake - they are the
fix for specific, reproduced collision bugs on real dense documents. Do not
attempt a broad simplification of this function again without a specific,
reproduced problem to fix; if asked to, point back to this entry.

## Horizontal box growth must be capped against the NEXT same-row target too

`_headroom_right` in redactor.py mirrors `_headroom_above`/`_headroom_below`:
rightward growth (for a replacement wider than the original) is capped at
the nearest OTHER target on the same row, never just at the page edge. Left
uncapped, one short replacement's box grew straight into the next one on the
same line - "Mark & Macey Lang" -> "Fischer" and "Robert Smith" rendered
merged into one run, "Fischer Robert Smith", with the "&" separator
untouched between them but visually swallowed by the overlap. This was open
as a known xfail for several rounds; fixed properly, not just accepted.

## Font flags/origin are captured for weight and precise baseline ONLY

`Span.flags`/`Span.origin` preserve bold/italic and exact baseline position.
`_safe_font` reads the FLAGS BITMASK first (bit 4 = bold, bit 1 = italic),
falling back to the font-name substring check only when flags are 0 - flags
catch an obfuscated embedded font name a substring check cannot see at all.
Color is NEVER touched by any of this: replacement text stays red, always -
it is a deliberate, verified security signal (`replacement text is red` is
one of the 14 automated checks). Do not add color fidelity without the
person explicitly asking to trade that signal away.

## Geometric label exclusion is a SEPARATE safety net from strip_label_overlaps

`veto_by_label_geometry` in resolve.py checks true bounding-box overlap
(>=50% of the candidate's own area) against every label, regardless of which
Line either side belongs to. `strip_label_overlaps` only clips overlap
WITHIN one Line by character offset - it misses extraction splitting one
visual line into two Line objects, and a proposal landing on a different but
geometrically overlapping line. Keep both; they catch different failures.

## Presidio is a proposal layer only (app/detection/presidio_adapter.py)

Optional dependency, matching the LLM's pattern (requirements-presidio.txt).
It runs AFTER groups.py, since its context comes from groups.py's own label
output - never re-parses labels itself. Reuses the already-loaded
en_core_web_sm spaCy model (never en_core_web_lg, never a second copy). Every
result is a Source.NER candidate capped at confidence 0.6 with needs_review -
it proposes; the deterministic layers, label strip and form-text veto still
decide. An entity type with no ENTITY_MAP mapping stays UNCLASSIFIED, so
type-or-skip holds for it too.

If touching this file: the real presidio-analyzer NlpEngine ABC requires
get_supported_entities, is_loaded, and process_batch in addition to
process_text/is_stopword/is_punct - verified against the installed package,
not assumed. Check the real interface again if presidio-analyzer's major
version changes.

## Final review widget removal must detach before deleting

`rebuild_final_list` uses `layout.takeAt(0)` to remove a widget IMMEDIATELY,
then `deleteLater()` on the detached widget. The previous version relied on
`layout.count()` staying accurate after a `setParent(None)` + `deleteLater()`
call - but deleteLater only frees the object on the NEXT event loop turn, so a
second rebuild in the same call stack (deciding an item right after entering
final review) touched a widget mid-deletion and segfaulted the process. This
is very likely what "(Not Responding)" in the app title bar was.

## Careful mode must not exclude Source.GROUP

GROUP is label-confirmed evidence, not a guess, and it is the ONLY mechanism
that creates a joint name's household split. Excluding it (as an earlier
version did) makes Careful mode miss every joint name and stacked-field value.

## Joint names need a standalone detector, not only a grouped one

`detect_joint_names` in heuristics.py matches "X & Y Z" / "X and Y Z" on ANY
line, independent of any label or field group. The group-based household split
only fires when a name-type label is nearby; a joint name in a signature block
or elsewhere with no such label was invisible without this.

## Label words need a wide vocabulary, not just the field's own abbreviation

`INLINE_LABELS` must include every word of a multi-word label ("social",
"security", not just "ssn"), or widening can absorb part of the label into a
value on the same line. There is now also a FINAL strip_label_overlaps pass
after every widening/propagation/joint-name step, as a safety net for
whatever the per-word list still misses.

## Repetition suppression must exempt ANY already-detected line, not just labelled ones

`detect_form_text` takes the full `candidates` list, not only `labels`/`groups`.
Every line a detector has already put a candidate on is exempt from the
repeated-position veto - the previous, narrower fix only exempted group-bound
values, which missed a very common real shape: an address, ID or other value
block printed identically on every page of a multi-page return with NO
preceding label at all. Never narrow this exemption back to labels/groups only.

## Button labels must match what a button actually does

The footer button still read "Process N approved" after the mandatory
final-review gate changed what it does (redirect, not write). Renamed to
"Continue to final review (N)". Any behaviour change to a control's action
requires checking its label in the same edit.

`detect_form_text`'s repeated-position rule fires on any line at the same spot
across 3+ pages - which is exactly what a name field filled into the same box
on every page of a form looks like. It must exclude every line already bound to
a PII-typed field's value (via `groups`, not just `labels`), and propagated
hits (Source.COVERAGE) must never be re-vetoed by it on a later pass, since
propagation already confirmed the value belongs to the document's subject.

## Text-box padding: symmetric by default, capped by REAL neighbours only

Replacement text padding is 0.35x font size, up AND down, matching every
version through v0.25.0. Do not make it asymmetric or scale it to the target's
own height "for safety" - that under-pads ordinary documents to guard against a
collision that only happens on unusually tight synthetic fixtures. If a
collision case needs guarding, cap the pad using the REAL nearest neighbouring
target on the page (`_headroom_above`/`_headroom_below` in redactor.py), never
a guess based on the target's own geometry.

`_insert_replacement`'s box growth is downward-only, scaled to the target's OWN
row height (never the font size against absolute page coordinates). The old
symmetric 0.35x-font-size pad could exceed the gap to the row above on tightly
leaded documents and render replacement text overlapping the label two rows up.

## Qt lambdas connected to a signal must accept the signal's argument

A zero-arg lambda connected to `.clicked` (which emits `checked: bool`) can
silently fail to fire depending on binding path. Always `lambda _checked=False: ...`.
A GUI test helper that builds tabs by hand instead of through the real
add-tab path will silently skip any button wiring done there - mirror the real
path exactly, do not shortcut it.

## The LLM flag is --with-llm, everywhere

Renamed from --no-llm when the model went opt-in. When touching build.py or
verify_bundle.py, grep for BOTH names before editing - a half-renamed flag
passed PyInstaller successfully on both platforms and only failed at the very
last self-check step, which is expensive to catch.

## The audit model is off

It proposed form labels, headings and figures as often as real misses, and each
acceptance was a chance to damage a document. `DOCANON_LLM=1` re-enables it;
nothing ships it. GLiNER stays - it TYPES values rather than proposing them,
which is the safe direction.

## The review model is advisory (when enabled)

Its output is filtered by `is_acceptable_finding` against what the
deterministic layers already know: label regions on the page, form vocabulary,
currency patterns. Never widen the model's authority by loosening that filter -
a prompt cannot be relied on to keep a model away from captions and figures.
Company words are the one exception: a client's business IS identity.

`check_replacements` runs before anything is written: scrambled output, a date
that stopped being a date, a pseudonym repeating the original.

## Only values, never the form

`app/detection/form_text.py` identifies the document's own text - running
headers and footers, instructions, headings, recognised labels - and vetoes any
candidate sitting on it. The signals are structural, not semantic, so they hold
on forms nobody wrote a rule for. The veto runs twice: after label clipping, and
again after the later passes that add candidates.

A manual addition is never vetoed. The user has said what they want.

## Detection layers (detail)

Rules -> GLiNER -> shape heuristics -> field groups -> coverage -> resolution.
Never delete a layer to fix a bug in another. GLiNER is label-conditioned: add a
label to `LABELS` in `app/detection/gliner.py` rather than writing a regex for an
entity a model can name. Its non-PII labels are veto evidence, not detections.

A currency or percentage token is never a candidate, whatever the model says -
and neither is any span that OVERLAPS one. `_drop_financial_values` must run
again after propagation and after the audit pass, because both add candidates.

## Hidden content

Page text is not the whole document. Metadata, annotations, attachments and
bookmarks carry identity and are stripped or rewritten in `app/document/hidden.py`.
Verification checks the saved file for all four. Never add a code path that
writes a PDF without going through `sanitize_hidden`.

## Offline

`tests/test_offline.py` blocks every socket and runs the full pipeline. If a
change makes any layer reach the network, that suite fails. Do not skip it, and
do not remove the environment pins in `app/__init__.py`.

## Threading

MuPDF is not safe to call from several threads. Every PyMuPDF call goes through
`PDF_LOCK` in `app/document/pdflock.py`. Never open, render or save a document
outside it.

A worker still running when its widgets are destroyed crashes the process -
SIGABRT or SIGBUS, with no message. Every test that starts a TaskRunner must
stop it. Never disconnect a worker's `finished` signal: it also drives the
thread's quit(), and severing it leaves the thread alive at exit.

## Model fetching order

`fetch_models.py` downloads everything it is asked for, unconditionally. It must
never skip a model because the matching runtime is not importable yet - that
makes the contents of a build depend on CI step order, which is how two builds
shipped with no audit model. In CI it runs AFTER the runtime install.

## Shipped builds are self-contained

An installer goes to machines with nothing installed. The build fails rather
than omitting a model, and `verify_bundle.py` inspects the produced bundle -
not the source tree - before anything is published. Never restore
`continue-on-error` on the LLM install step in a job that uploads an artifact.

## Optional dependencies

`llama-cpp-python` is optional and lives in `requirements-llm.txt`. It must
never appear in `requirements.txt`: its wheel has been served corrupt from the
CPU index and twice failed an entire macOS build. Absent runtime means the audit
pass reports itself disabled; every other layer is unaffected, and the packager
drops the 1.1 GB weights rather than shipping something nothing can load.

## CI installs

Every pip install retries three times with `--no-cache-dir`. A wheel can and
does arrive corrupted; without this a bad copy is cached and replays forever.

## Partial redaction

`_complete_partial_lines` widens a detection to the whole value on unlabelled,
value-shaped lines. It must stay narrow: skip lines over 44 chars or 5 tokens,
skip anything with sentence punctuation, never cross a money token or a label,
and never treat a separator ("&", "and") as uncovered value. Prose is spans;
form lines are values.

## Names are mapped per TOKEN

`app/pseudonymization/names.py`. "John" and "Smith" each get one substitution,
and every form composes from them - full name, surname alone, given name alone,
surname-first, and both halves of a joint name. Mapping whole strings gave the
same person a different identity on every page.

A pseudonym never reuses a real name from the document: replacing "Jenny" with
"John" while a real John is present is worse than not replacing at all. Seed the
registry with `note_original` before generating anything.

Identifiers are keyed by their DIGITS, so one SSN written three ways gets one
pseudonym.

## Superseded: the lone-surname heuristic

A single capitalised word alone on a line used to become a PERSON. It found the
occasional surname and misread a great deal of a form besides. Token mapping
covers the real case. Do not reintroduce it.

## Pseudonym quality

A replacement must be the same KIND of thing as the original, readable, and
complete. Three rules, each from a shipped bug:

- never emit scrambled characters ("asdiauguw adsasd asd")
- a label inside a value stays verbatim ("... PTIN P01234567" keeps PTIN)
- every component survives ("Fremont, CA 1234" keeps a trailing number)

Values are replaced component by component in `_pseudonym_for_unclassified`,
not as one blob.

## Qt enums

Compare dialog results against the CLASS: `QDialog.DialogCode.Accepted`. Instance
access (`dialog.Accepted`) raises AttributeError in PySide6, and an exception
inside a slot is swallowed - the button simply appears to do nothing. That one
line disabled Process, Add missed item and Edit simultaneously.

## Counting

User-facing counts are DISTINCT VALUES, not occurrences. The review list groups
repeats, so counting candidates produced "42 reviewed" beside a chip showing 0.

## Blackout vs pseudonymize

Two transformation modes. Pseudonymize substitutes red text; blackout draws a
solid bar and inserts nothing. Verification must not expect replacement text for
a blackout target - check `Target.blackout` before asserting presence or colour.

## Tests must not depend on which models are installed

Do not assert a SPECIFIC value is or isn't typed/unlabelled - whether GLiNER
resolves something can go either way depending on what's installed, and CI has
it while a quick local run may not. Assert the INVARIANT instead: every value
under a label is either transformed or surfaced under Unlabelled and left
readable, never silently dropped.

A fixture value that GLiNER finds and the rules do not makes a test pass locally
and fail in CI. Run the suite BOTH ways before shipping:

    DOCANON_LLM=0 pytest tests -q                    # rules only
    python buildtools/fetch_models.py --no-llm && pytest tests -q

Assert on behaviour that holds either way.

## Expensive objects are reused, not rebuilt

`Faker()` loads every provider on construction. Building one per call ran
thousands of times per document and aborted the process inside the garbage
collector under Qt teardown. One instance per thread, seeded per call - seeding
is what gives determinism, not construction. The same caution applies to spaCy,
GLiNER and llama.cpp, all of which are already cached.

## Waiting in tests

Wait on a clock with a deadline, never on a fixed number of `processEvents()`
turns. A busy CI runner may not have started a worker thread within fifty
iterations, which fails as a real bug and is not one.

## Never ship without running the suite AFTER the last edit

A v0.18.0 archive was packaged with a missing import because the tests ran
before the final change. Package only from a tree whose last action was a green
run, both with and without the models.

## Type or skip

Nothing is replaced unless a detector said what it is. A span with no type has
no matching replacement, and generating one wrote corrupt text over real
documents. Untyped values are surfaced under "Unlabelled", left readable, and
wait for the user to name them. Two exceptions: a manual addition (the user
already said), and a blackout (needs no type).

This supersedes the earlier fail-safe rule that redacted everything found. A
miss the user can see beats damage they cannot.

## Final review

`set_final_review` hides the detection list and shows the document as it will be
written, with a dismiss badge on every applied change. The badges are drawn from
the PLAN, never from the candidate list - a candidate the user kept must not
show a badge.

## Careful mode

`DOCANON_CONSERVATIVE=1`, or the checkbox, restricts transformation to values
that were positively identified: matched rules, model hits above threshold, and
labelled fields. It exists because the widening passes are what damage a
document when they misfire. Manual additions always survive it.

## Overlapping targets must never both be applied

`_merge_overlapping_targets` in plan.py runs after every retyping and widening
pass, right before anything is drawn. Two candidates on the same or adjacent
geometry both redacting-and-inserting is how one replacement got drawn over
another without clearing it - visible as doubled, jumbled text in real output.

The threshold is AREA OVERLAP FRACTION (>=0.35 of the smaller rect), never
distance/padding. Padding-based adjacency merged legitimate neighbouring
fields and silently dropped one of them, which is worse than the bug it was
meant to fix.

## Name heuristics need an English-word guard

Title-case shape alone matches any short phrase. `looks_like_person` rejects a
mixed-case candidate containing any FORM_VOCABULARY word - "Need to Keep" has
three. FORM_VOCABULARY carries general English stopwords for this reason, not
only tax-form terms.

## A single-type field ends when the shape changes

A "Taxpayer name" label absorbed the street and city/state/zip lines below it
and typed all three PERSON - hiding an undetected address as a mistyped one.
`_shape_mismatch` in groups.py stops stacking when a line under a PERSON-only
label looks like a street or city/state/zip. `NAME_LIKE_MAX_LINES` also caps a
name field at 2 lines even before that check fires. Only applies to single-type
labels; a multi-type label ("name, address, and zip code") is supposed to
absorb several kinds of line.

## Bug protocol

Reproduce, find the layer that is actually wrong, fix it there, add a regression
test to `tests/test_regression.py`, run the suite. Do not patch the symptom.

Bugs already fixed and locked behind tests — do not reintroduce them:

- coverage threshold below ~0.95 leaves fragments like ` 4B` in the output
- Faker reusing a token of the original (`John Smith` -> `John Glass`)
- `(555)` matching the accounting-negative money pattern
- SSN checksum failure silently deleting a real detection
- substring containment reporting `123` as surviving inside `$123,456`
- a group value line the user skipped being reported as residue
- replacing a `QThread` that is still running
- unanchored label matching turning a value line ("Daytime phone 408.555.0198")
  into a label, which deleted every detection on it
- spaCy tagging single capitalised form words ("Daytime") as PERSON
- 8-digit hex alpha in a Qt stylesheet (Qt needs `rgba()`)
- a render landing on a canvas the window has already destroyed
- clearing the cancel flag on entry to process_approved, losing a cancel that
  arrived first
- restarting a fade animation over a running one, leaving a panel dimmed
- moving an existing git tag instead of creating a new one, so every release
  overwrote v0.2.0
- a merge keeping old versions of edited files beside brand-new ones, so the
  tree imported file-by-file but not together
- picking the release archive by file timestamp, so a stale v0.2.0 download was
  applied over a v0.7.2 project and committed as a release
- a preflight gate that could not tell a missing third-party package from a
  broken tree, blocking every release on a machine without the dependencies
- a QThread destroyed while running at interpreter exit: every test passed but
  the process aborted with code 134, failing CI. TaskRunner.stop() must quit
  and join unconditionally, not only when isRunning() is true
- GLiNER labelling "$85,000" a date of birth
- a field value redacted in fragments because one detector's span stopped short

## UI rules

Redact is the default for every detection; Keep is the explicit exception.
`app/ui/theme.py` owns all colour, spacing and type. Widgets do not carry
ad-hoc stylesheets except for per-item accent colour.

## Layer map

A detection change propagates: taxonomy -> detector -> confidence -> grouping ->
coverage -> resolution -> plan -> transformation -> verification -> tests.

A dependency change propagates: `requirements.txt` -> `requirements-dev.txt` ->
`buildtools/build.py` (`COLLECT_ALL`) -> `.github/workflows/build-release.yml`.


## Propagation must not depend on guessing every real document's label wording

`identify_subjects` in entities_pass.py now qualifies a subject if the LABEL'S
OWN RECOGNISED TYPE matches the candidate's type (group.expected_types), not
only if the label text matches a hand-curated word list (PRIMARY_LABEL). The
word list alone meant any document whose actual label wording was not on it
never qualified ANYTHING as a subject, so propagation silently never ran at
all regardless of page count. Keep the type-based check as the PRIMARY
signal; the word list is now a fallback, not the only path.

## Bare role labels need their own list, separate from the "...name" pattern

The person-label pattern requires the literal word "name" ("taxpayer name",
"full name"). A form saying just "Policyholder" or "Beneficiary" with no
trailing "name" does not match it at all - there is a SEPARATE bare-word
list in pii_rules.yaml for exactly this shape (responsible party, trustee,
beneficiary...). Add missing real-world role words there, never to the
name-suffix pattern.

## Business names need core-name keying, not just whole-string normalization

`EntityRegistry._org_core` strips the entity suffix (LLC/Inc/Corp/etc) for
KEYING only - "Acme Holdings LLC", "Acme Holdings, L.L.C.", and a bare "Acme
Holdings" (suffix dropped by one occurrence) all key to the same pseudonym.
The FIRST occurrence's cached pseudonym (with its own suffix) is what every
later occurrence reuses, same as every other type already works - this is
not new behaviour, just extending it to ORG_PRIVATE, which previously had no
token- or core-name fallback the way PERSON already did.

## SUPERSEDED - see "en_core_web_trf is the production default" below

An earlier version of this file argued en_core_web_sm should stay the
default and en_core_web_trf should be opt-in only via requirements-trf.txt.
That file has since been deleted - its contents were folded directly into
requirements.txt once trf became the mandatory default. Do not resurrect
either the file or that argument; see the superseding entry later in this
file for why and what actually ships now.

## Filename anonymization routes name tokens through NameRegistry, never a placeholder

`safe_output_name()` in session.py must map a bare name token in the filename
to the SAME per-token pseudonym the document body uses (via
`self.registry.names.pseudonym(token)`), never to a generic placeholder like
"REDACTED" - that was a real, shipped bug: "Lance" in a filename became the
literal word "REDACTED" instead of whichever given name "Lance" became
inside the document. A name-shaped filename token with no matching document
candidate still gets a stable pseudonym via the same registry (spec: filename
PII need not occur in the PDF body), but the stopword list guarding this must
stay wide - filenames are full of ordinary title-cased English words (Report,
Final, Files, Documents...) that the lone-surname heuristic is permissive
enough to mistake for names on a single bare token.

## Adjudication is additive - never replace how confidence is set elsewhere

`app/detection/adjudication.py` reads a candidate's existing `.evidence` list
and computes a SEPARATE judgement (`Candidate.adjudication`:
CONFIRMED/PROBABLE/UNRESOLVED) using per-type thresholds. It must never become
the thing that sets `.confidence` itself - every existing pass that sets
confidence directly stays as the single source of truth for that field.
Adjudication is a second read of the same evidence, layered on top.

## UNRESOLVED broadens type-or-skip; it does not replace it

`decisions/manager.py`'s `register()` defaults a candidate to SKIPPED when
either: (a) its type is UNCLASSIFIED_GROUP_VALUE (original rule - no type
means no valid replacement), or (b) its `.adjudication` is UNRESOLVED (this
addition - a known type with too little evidence is the same failure shape).
Both exemptions for Source.MANUAL stay separate and must both be preserved;
do not collapse them into one condition.

## The coverage matrix is generated, not remembered

Before claiming a PiiType is "supported," run
`python buildtools/generate_coverage_matrix.py`. It cross-checks every type
against every real detector mapping (regex types, label expects, GLiNER
LABELS, Presidio ENTITY_MAP) and fails non-zero if any type has none. Do not
add a new PiiType member without also giving it at least one real path in
that check - a taxonomy entry with no detector is exactly the trap this
script exists to catch (it already caught ACCOUNT_ID, FAX, MARITAL_STATUS,
MATTER_ID, MEDICARE_ID, PAYROLL_ID, SOCIAL_HANDLE, STATE_TAX_ID,
URL_PERSONAL once).

## The widening guard in _complete_partial_lines needs an ENGLISH-WORD check, not just FORM_VOCABULARY

`ENGLISH_FUNCTION_WORDS` in engine.py (pronouns, prepositions, everyday verbs)
is checked separately from FORM_VOCABULARY (tax/form terms) in the leftover-
token check. A short identifier inside an ordinary sentence ("Follow me
@handle on Instagram") slid under the length/token-count guard and got
widened to the whole sentence, because FORM_VOCABULARY has no reason to
contain words like "follow" or "on" - it is about tax/form terminology, not
general English. If a future widening leak involves an ordinary English
word, extend ENGLISH_FUNCTION_WORDS, not FORM_VOCABULARY.

## Run the benchmark before claiming an accuracy fix works

`python -m benchmark.run_benchmark` runs the real pipeline against 18 golden
fixtures and reports precision/recall/F1 and, most importantly, which
documents (by name) had ANY missed true positive. It is wired into the
ordinary pytest run too. A "the detector should catch X now" claim is not
verified until this reports 0 documents with any missed PII - checking a
single synthetic case in isolation is not the same thing, as the benchmark's
own discovery (the ENGLISH_FUNCTION_WORDS bug) demonstrated: an isolated
check of the new rule passed while the FULL pipeline still ate the sentence
around it.


## en_core_web_trf is the production default now - REVERSED from earlier guidance

Earlier entries in this file argued against trf as the default. That guidance
was correct given the information at the time, but the person made this call
twice more, explicitly addressing the performance concern with a real
tiered-execution architecture. Continuing to refuse a third time would have
been substituting my judgment for theirs on their own repository - I
implemented it as the actual default, not merely an opt-in. Do not silently
revert this back to en_core_web_sm on the strength of the OLD entries below;
if performance becomes a live problem again, that is a new decision for the
person to make with current evidence, not a reason to reach for stale
reasoning already superseded once.

Real, measured cost of this: ~1.8 GB installed (torch CPU wheel +
spacy-transformers + the model), 5-6s one-time load per process (cached via
lru_cache(maxsize=1) - already existed, verified still correct), ~0.18s
inference per short block. `spacy.require_cpu()` is called explicitly in
load_nlp() - GPU must never even be attempted, not just left unused.

## en_core_web_trf tokenizes differently than en_core_web_sm - do not assume parity

Switching the default model surfaced two real, model-specific behaviour
differences neither prior testing against sm ever hit:

1. trf's entity span for a name split across a line break can include a
   trailing newline INSIDE the span ("Marisol\n") where sm did not. Any code
   converting a model's character span to Document geometry must trim
   leading/trailing whitespace from the span FIRST (see the trim in
   detect_ner's loop) - assuming a model's boundary is exactly the visible
   text is not safe across models.
2. trf segments a name split across a line break into TWO separate
   single-token entities, where sm apparently returned ONE combined
   two-token span. `_implausible_person`'s blanket single-token rejection
   (added to filter "Daytime"/"Preparer") silently ate this until a second,
   independent signal (`looks_like_a_lone_surname`) was added to let a
   single token through when it genuinely looks name-shaped. If another
   model swap happens later, re-verify this function against a name split
   across a line break specifically - it is the exact case this class of
   bug hides in.

## Tiered NER execution: skip blocks with nothing left for the model to find

`_fully_covered_or_no_letters` in ner.py skips calling the transformer on a
block once money/percent matches and FORM_VOCABULARY words are stripped from
it and nothing alphabetic remains - a pure financial table row, a page
footer. Verified this costs zero recall (same candidate count with and
without tiering on a 30-row financial-table fixture) while genuinely skipping
those rows. Do NOT widen this check casually - FORM_VOCABULARY has grown to
include many ordinary English words for narrow, unrelated fixes earlier in
this project's history (the "Need to Keep" fix, the tax-lexicon fix), and
reusing it as a "should we even run the model" gate is a much more dangerous
use of that list than its original purpose (rejecting a name-shape match on
one line). Test any change here against an ordinary prose paragraph, not
just a financial table, before trusting it.

## verify_bundle.py must actively REJECT en_core_web_sm/lg, not just require trf

Two separate checks, not one: REQUIRED now lists en_core_web_trf/spacy-
transformers/torch, and a SEPARATE loop actively fails the build if
en_core_web_sm or en_core_web_lg are present at all, even alongside trf.
Absence from the required list is not the same guarantee as active
rejection - a bundle could satisfy "trf is present" while still shipping sm
too "just in case," which the spec explicitly forbids.

## This sandbox has ~3.9 GB RAM - real full-suite runs against live trf were not completed here

The benchmark (18 fixtures) and a representative ~160-test subset ran clean
against REAL en_core_web_trf inference (not the sm speed-override). Running
the full ~320-test suite against live trf in THIS environment hit a hard
OOM kill partway through, reproducibly, at roughly the same point each time.
Traced the obvious causes first (duplicate model loading, a caching gap) and
ruled both out - the cache was already correct, Presidio already reuses the
shared instance. This is very likely this sandbox's RAM ceiling rather than
a shipped-application defect, since a typical office machine has
meaningfully more headroom, but it was never independently confirmed on a
real, larger machine within this engagement. If a user reports memory
pressure on an ordinary machine after this change, this note is the
starting point, not a reason to be surprised.


## item.error is captured everywhere it can happen - it must also be DISPLAYED

A user reported "1 failed" at the bottom of the queue with no way to find
out why. item.error already captured the real exception (type + message) at
both places a batch item can fail (analysis in batch.py, and process/export/
verify) - it was simply never READ anywhere in the GUI, only written to
app.log (~/.document-anonymizer/app.log). Fixed by surfacing it as a
tooltip on the failed tab AND on the queue summary label itself
(_refresh_queue in main_window.py). If a NEW failure path is added anywhere
(a new except block setting ItemState.FAILED), it must also set item.error
with a real message, and that message must reach one of these two tooltips
- capturing an error without ever displaying it is the same practical
failure as not capturing it at all.


## numpy must stay pinned below 2.0 - a real, confirmed root cause, not a guess

`numpy<2` in requirements.txt exists because a genuinely fresh resolve pulls
numpy 2.5.3 (spacy's own constraint is only numpy>=1.19.0), and thinc/blis
(spaCy's compiled Cython internals) were built against numpy 1.x's C-API,
which numpy 2.0 broke. This produced a real, reported crash in the packaged
app: every document analysis failed instantly with `SystemError: <class
'ImportError'> returned a result with an exception set` - a well-known
signature of exactly this class of ABI mismatch. Confirmed by direct
evidence, not inference: the real CI install log showed numpy resolving to
2.5.3; a genuinely fresh venv with the `numpy<2` pin resolves to 1.26.4 and
imports/runs en_core_web_trf + torch together with no error. Do not remove
or loosen this pin without re-testing en_core_web_trf + torch + thinc/blis
together in a GENUINELY FRESH environment first - a sandbox that already has
an older numpy installed from unrelated earlier work will not catch a
regression here, which is exactly how this shipped in the first place.


## Every CI smoke test used unfrozen Python - none could catch a PyInstaller bundling bug

`python -m app.cli` in CI runs the runner's own, normal, unfrozen Python
interpreter, with every package's compiled binaries properly isolated in
their own site-packages directory. That structurally cannot detect a bug
that only exists in the FROZEN bundle - PyInstaller merges every package's
binary files into one flat directory, and if two packages (torch and numpy,
most plausibly, though never fully confirmed) each vendor their own copy of
an overlapping shared library, the frozen build can collide in a way a
normal venv never would. This is very likely how a real, reported
`SystemError: <class 'ImportError'> returned a result with an exception
set` shipped: every existing smoke test passed cleanly, right up until the
actual .exe tried the same operation.

`app/main.py`'s `--self-test` flag and the CI steps that invoke it
(`DocumentAnonymizer.exe --self-test` / `DocumentAnonymizer.app/Contents/
MacOS/DocumentAnonymizer --self-test`, immediately after each platform's
Build step) are the fix: the FIRST point in the whole workflow that
actually executes the shipped artifact, not just builds and uploads it.
Keep this invocation immediately after Build on both platforms - do not
let a future refactor of the workflow move it later or drop it, since
nothing else in CI can catch this class of bug.

## test_self_test_mode_exists_and_reports_failure_clearly calls the function in-process

Deliberately not via a subprocess. A second, fully separate interpreter
reloading the whole torch/spacy/trf stack on top of an already-heavy
pytest run is real resource contention in a constrained sandbox - a fact
about the TEST's footprint, not about what it verifies. The real
frozen-executable self-test always runs as its own dedicated CI step, never
nested inside a long test run, so testing the function in-process here does
not weaken what CI actually checks.


## --self-test's output must never depend on console attachment working

A --windowed PyInstaller build (which this project's build IS: confirmed
directly in the CI build log) is a GUI-subsystem Windows executable with NO
console attached, ever - not "attached but empty," genuinely absent. print()
output from such a process goes nowhere when run from cmd.exe/PowerShell,
and the terminal returns to the prompt with no visible error either way. A
real user ran `DocumentAnonymizer.exe --self-test` and got exactly this:
blank output, no crash, nothing. My own testing never caught it because
every test ran `python -m app.main --self-test` directly - ordinary console
Python, nothing like what --windowed actually does. Same class of gap as
the unfrozen-CLI-smoke-test issue two passes earlier: my test environment
kept not matching the real frozen behaviour.

Fixed two ways, deliberately redundant rather than picking one:
1. `_attach_console_for_self_test()` calls `AttachConsole(-1)` (the standard,
   documented Windows fix) so print() becomes visible when a console
   happens to exist - best-effort, silently skipped on any failure or on
   non-Windows platforms.
2. Every exit path writes the full result - stdout lines AND the traceback
   on failure - to `~/.document-anonymizer/self-test-result.txt`,
   unconditionally, regardless of whether console output worked at all.

Do not remove #2 on the theory that #1 makes it redundant. #1 is a nicety
that depends on Windows console API behaviour I cannot verify from this
sandbox; #2 is the one guarantee that survives no matter what the terminal
does. Any future change to this function must keep writing the result file
on every exit path, success and failure both.


## Propagation must not transform a known person into a different entity's name

Word-boundary matching alone is not enough for propagate(): "LJP" inside
"LJP Manufacturing Inc." passes a word-boundary check cleanly (it IS a
genuine standalone token), but propagating the known person "LJP" onto
that occurrence produces "[pseudonym] Manufacturing Inc." - a real,
reproduced failure, and the exact canonical example from the original
spec. `ORG_SUFFIX_AFTER` in entities_pass.py checks what immediately
follows a candidate match; if it's an organizational suffix (Inc., LLC,
Corp., Manufacturing, etc.), that occurrence is never propagated as the
person at all - not demoted, skipped outright, per the spec's own wording
("should not automatically transform ... into the PERSON entity"). Scoped
to PiiType.PERSON only - an SSN or address has no equivalent "this might
be a different thing" signal from what follows it. Do not weaken this to
a confidence penalty; the whole point is that this occurrence is not the
same person, full stop.

## The verifier must know that a value can legitimately survive more times than were redacted

Fixing the guard above exposed a second, separate bug: the verifier's leak
checks (`_check_originals_absent`, `_check_group_completeness`,
`_check_partial_redaction`, `_check_group_residue`) all did a naive
whole-document substring/count search assuming EVERY occurrence of an
accepted value must vanish. That's wrong whenever an occurrence was
correctly never a candidate at all (the org-suffix case above). Fixed by
computing `plan.expected_residual_counts` once, at build_plan() time, from
the ORIGINAL document (total occurrences of a value minus how many became
targets), and comparing against that instead of assuming zero.

The token-level checks (`_check_partial_redaction`, `_check_group_residue`)
need the more careful version of this: a token surviving standalone is
only excused when EVERY one of its standalone occurrences is accounted for
by an INTACT full-phrase occurrence of the complete original value/line,
itself within the proven residual (`min(allowance, full_phrase_count)`).
A token appearing more often alone than the full phrase appears AT ALL
means at least one occurrence broke off from an intact phrase - exactly
the "John redacted, Smith survives alone" partial-redaction failure this
check exists to catch - and that must always still fail, regardless of any
allowance existing elsewhere in the same document. Do not simplify this
back to "allow if the value has only one token" - that was the first,
too-narrow version of this fix, and it wrongly flagged the far more
realistic multi-word case ("Marcus Feldman Manufacturing Inc.") as a
failure on a document that was actually handled correctly.

## A short, all-caps token is a bad choice for testing subject-identification logic

`en_core_web_sm` can initially classify a short all-caps string like "LJPS"
as ORG_PRIVATE rather than PERSON, with a LATER pass correcting it - and
identify_subjects()/propagate() run BEFORE that correction, so they
legitimately see nothing to propagate. This is a real, separate
pipeline-ordering fact, not a bug in either the org-suffix guard or the
residual-count fix. Any future test of subject-identification/propagation
should use an unambiguous full name (e.g. "Marcus Feldman"), not a short
acronym-shaped placeholder, or it will fail unpredictably depending on
which detector happens to type the seed candidate first - which is exactly
what made this take three attempts to pin down.


## transformers must be in COLLECT_ALL - a dependency of a bundled package is not itself bundled

spacy_transformers depends on transformers, but PyInstaller bundling a
package's traced imports into the PYZ archive is not the same as
preserving its loose files on disk. transformers.models scans its OWN
package directory with os.listdir() at import time - a dynamic filesystem
read no static import-analysis can trace - so leaving it out of
COLLECT_ALL is invisible until the model actually tries to load, which
none of the unfrozen CI smoke tests can ever catch (they use the CI
runner's own properly-installed transformers, not the frozen bundle's).
This produced a real crash - FileNotFoundError on
Contents/Frameworks/transformers/models/__init__.pyc - on the very first
real run of the --self-test step added specifically to catch exactly this
class of bug. It worked: caught in CI, before it ever reached a person.

Fixed two ways, matching the "the self-test itself is not the whole
guarantee" lesson: `transformers` added to COLLECT_ALL in build.py (the
actual fix), AND `verify_bundle.py`'s REQUIRED list now checks for
`transformers/models/__init__.py*` specifically - the exact file that was
missing - so this defect is caught immediately after packaging, before
paying for a full model-load in the self-test step. If a future dependency
does its own os.listdir()-based dynamic package scanning the same way,
the same two-part pattern (COLLECT_ALL entry + a REQUIRED check for the
specific file its runtime needs) is the right fix, not just one or the
other.


## chardet must be excluded from the build entirely

spacy/__init__.py unconditionally imports its OWN cli/download subsystem
(the `spacy download <model>` command-line tool - never invoked by this
app, since the model ships bundled and is never fetched at runtime), which
pulls in `requests`, which optionally tries `chardet` before falling back
to `charset_normalizer`. requests' own fallback only catches plain
ImportError - but a real, reported crash on the second real Windows CI run
showed chardet breaking with the SAME SystemError signature as the earlier
numpy ABI issue when frozen (`SystemError: <class 'ImportError'> returned
a result with an exception set`), which is NOT an ImportError and escapes
the fallback, breaking `import spacy` entirely.

Verified directly (not just inferred from the traceback): with chardet
made genuinely unimportable, `requests` correctly falls through to
`charset_normalizer` and `spacy` imports cleanly end to end. Confirmed
nothing else installed imports chardet unguarded either. `chardet` is now
in build.py's `EXCLUDE_MODULES` and passed via `--exclude-module`; do not
add it back "just in case" - it is provably unused, and its presence is
what caused the crash. verify_bundle.py's REQUIRED-rejection list also
checks it is genuinely absent, the same way it already rejects en_core_web
sm/lg, so a future accidental re-inclusion is caught immediately after
packaging rather than only surfacing again as a frozen-build-only crash.

This is the third distinct real crash surfaced by real CI runs of the
--self-test step (numpy ABI mismatch, missing transformers package files,
now this). Each was invisible to every unfrozen CLI smoke test and would
have shipped silently without --self-test actually executing the frozen
artifact. When a NEW frozen-only import crash appears with this same
`SystemError: <class 'ImportError'> returned a result with an exception
set` signature, the pattern to check first is: (1) is this a real ABI/
version issue (like numpy), or (2) is the crashing package actually
unused and excludable (like chardet) - check for a graceful, already-
existing fallback in the code path before assuming a version pin is
needed.


## --collect-all does NOT keep a package's .py/.pyc files as loose files - a real regression that shipped twice

Adding "transformers" to COLLECT_ALL (v0.37.10) was NOT sufficient - the
exact same crash (FileNotFoundError on
Contents/Frameworks/transformers/models/__init__.pyc) happened again on the
next real macOS CI run. PyInstaller's own docs are explicit about this:
collect_data_files() (what --collect-all uses under the hood) excludes
.py/.pyc files BY DEFAULT; they normally get compiled into the PYZ archive
instead of staying as loose files, unless include_py_files=True is passed
explicitly. transformers.models does its own os.listdir() scan of its
package directory at import time - it needs real loose files, not just
importable code. Verified this directly against the real installed
package (collect_data_files("transformers", include_py_files=True)
genuinely returns the missing file) before writing the fix.

Fixed with `buildtools/hooks/hook-transformers.py`, wired in via
`--additional-hooks-dir` in build.py. Do not revert this to a plain
COLLECT_ALL entry on the theory that it's redundant - it demonstrably is
not; that was tried first and failed on a real CI run. If a FUTURE package
does its own filesystem introspection of its own directory the same way,
this hook-with-include_py_files=True pattern is the fix, not another
--collect-all attempt.

## verify_bundle.py existed but was never actually run in CI - a second real gap

The REQUIRED-list check for the transformers/models file (added in
v0.37.10) would have caught the missing-py-files regression immediately
after packaging, for a fraction of the self-test's cost. It did not,
because verify_bundle.py was never wired into build-release.yml at all -
it sat in the repo, complete and correct, doing nothing. Now runs as its
own step on both platform jobs, immediately after Build and before
Self-test. Keep this ordering: cheap file-presence checks before the
expensive full model-load, on both platforms, every time a new build step
is added to this workflow.


## Tests that import PyInstaller directly must skip cleanly, not fail, when it is absent

PyInstaller is a build-time-only tool, deliberately not in
requirements-dev.txt - the Linux "test" CI job runs the full pytest suite
without ever installing it, correctly, since that job never builds
anything. A test that does `from PyInstaller.utils.hooks import ...` at
module or test level without `pytest.importorskip("PyInstaller")` first
will hard-fail there, not because anything is broken, but because the
test itself assumed an environment it does not actually run in. This
happened for real: the very first genuine CI run of the full suite after
the hook-transformers.py fix failed on exactly this, with the real fix
(the hook, the build.py wiring, the CI wiring) all correct and unaffected.
Any future test that needs PyInstaller's own API to verify something
about the build (as opposed to just reading build.py's source as text,
which needs no import) must guard with importorskip.


## Tests asserting exact path strings must normalize separators - Windows CI catches what a Linux sandbox cannot

`collect_data_files`'s dest paths are built via `str(pathlib.Path...)`,
which is platform-native: backslash-separated on Windows, forward-slash on
POSIX. A test written and verified only in this Linux sandbox
(`dest == "transformers/models"`) hardcoded the POSIX form and could never
have passed on the real Windows CI job, regardless of whether the actual
fix worked - this happened for real, on the second genuine full-suite
Windows run. Fixed by normalizing separators explicitly
(`dest.replace("\\", "/")`) before comparing, and - since this sandbox
cannot literally run on Windows to re-verify - added a second, standalone
test that exercises the same normalization logic directly against a
simulated Windows-style path string, so the fix is actually verified here
rather than merely asserted to be correct. Any future test asserting an
exact path string from a PyInstaller/pathlib-derived value needs this same
normalization, or the same Linux-passes-but-Windows-fails gap repeats.


## transformers also needs its own runtime dependency METADATA bundled, not just its source files

A SEPARATE gap from the include_py_files=True fix, surfaced only once that
one was resolved: transformers checks its own runtime dependencies at
import time (transformers/dependency_versions_check.py,
pkgs_to_check_at_runtime) by reading each package's INSTALLED METADATA
(.dist-info) via importlib.metadata.version() - a different thing entirely
from the package's source files. collect_data_files()/--collect-all do not
bundle .dist-info folders; only copy_metadata() does. A real macOS CI run
proved this: PackageNotFoundError for "regex", the first package in that
check list, immediately after the include_py_files fix got past the
earlier FileNotFoundError.

Read transformers/dependency_versions_check.py directly to get the real,
complete pkgs_to_check_at_runtime list (tqdm, regex, requests, packaging,
filelock, numpy, tokenizers, huggingface-hub, safetensors, pyyaml -
excluding "python", not a real package, and "accelerate", which this
project does not install and transformers itself skips checking when
absent) rather than fixing one missing-metadata package at a time across
N future builds. hook-transformers.py now calls copy_metadata() for all
of them. If transformers' own runtime dependency list ever changes, re-
read dependency_versions_check.py directly rather than guess at the diff.

## A test's platform-specific path assumption is a real category of bug, not just style

collect_data_files() builds its returned dest paths via
str(pathlib.Path(...).relative_to(...)), which renders with the OS-native
separator - backslash on Windows, forward-slash on POSIX. A test that
hardcodes a forward-slash comparison will genuinely fail on a real Windows
CI run regardless of whether the thing it is testing actually works -
this happened for real and briefly looked like the underlying fix itself
had failed on Windows, when it was only the test's own assertion that was
wrong. Any test asserting on a path PyInstaller's hook utilities return
must normalize separators before comparing (dest.replace("\\\\", "/") or
equivalent), and where practical, verify the normalization logic directly
against a simulated Windows-style string (not just against whatever this
sandbox's own OS happens to produce), since this sandbox cannot reproduce
a real Windows path separator to catch this by running the test locally.


## Two independently-derived transformers packaging fixes both failed identically on real CI - the community-maintained hook was the actual answer

Verified-correct logic in isolation (collect_data_files(..., include_py_
files=True) genuinely returns the missing file when called directly) did
NOT translate into correct behavior in a real PyInstaller build - the
EXACT same FileNotFoundError on transformers/models/__init__.pyc
reproduced identically on both a real Windows and a real macOS CI run
after that fix shipped. The actual cause: pyinstaller-hooks-contrib (a
REQUIRED, hard dependency of pyinstaller itself - confirmed via `pip show
pyinstaller`) already ships its own hook-transformers.py, using a
different, PyInstaller-native mechanism this project's custom hook was
not using: `module_collection_mode = 'pyz+py'`, a module-level variable
PyInstaller's Analysis pass reads directly, documented by PyInstaller
itself as "the preferred way" over collect_data_files(...,
include_py_files=True). A custom hook for the same module name almost
certainly SHADOWED the contrib one - PyInstaller applies one hook per
module name, not a merge - meaning the custom hook replaced an
already-correct, community-maintained mechanism with a narrower, unproven
one.

hook-transformers.py now sets `module_collection_mode = "pyz+py"`
directly, keeps the include_py_files data collection as a harmless
supplement, and reuses the contrib hook's OWN broader metadata-copying
technique (checking transformers' full dependency table dynamically via
get_module_attribute/is_module_satisfies, not a hardcoded package list).
"transformers" was REMOVED from COLLECT_ALL entirely - --collect-all and
a hook's own settings are two different, possibly-conflicting paths to
bundle the same package, and after three real attempts this is not a
variable worth leaving unexamined.

**The general lesson**: when a THIRD-PARTY hooks-contrib package already
exists for a library, check what it does FIRST, before writing a custom
hook - a custom hook for the same module name does not supplement an
existing one, it silently replaces it. Verifying a fix's logic in
isolation (in a plain Python call) is necessary but was proven NOT
sufficient here - it does not prove the fix survives a real PyInstaller
Analysis pass with all its own hook-precedence and merging rules, which
this sandbox cannot reproduce.


## 'pyz+py' does NOT force loading from the external file - PYZ staying set means the archive still wins

Verified this against PyInstaller's own loader source
(PyInstaller/loader/pyimod02_importers.py, `_fixup_frozen_stdlib`), not
just inferred from a traceback: 'pyz+py' = PYZ|PY flags together - it adds
an external loose .py copy ALONGSIDE the archived one, it does not replace
it. The loader still imports the archived copy by default, and for such a
module synthesizes `__file__` as
`os.path.join(sys._MEIPASS, *orig_name.split('.')) + '.pyc'` - the
loader's own comment says this exists "to be consistent with our
PyiFrozenLoader" - a conventional path that need not correspond to a real
file on disk, regardless of whether an external .py copy exists
elsewhere under a different path. transformers.models reads
`_file = globals()["__file__"]` and hands it to `os.listdir()`; as long as
PYZ stays set for the module, this stays broken no matter how many loose
copies also get bundled elsewhere.

'pyz+py' reproduced the IDENTICAL FileNotFoundError on a real macOS CI
run, proving this precisely. `module_collection_mode = "py"` (PY alone,
no PYZ) is the actual fix: with no archived alternative at all, the
loader has no choice but to use the real, on-disk external file, which
has a genuine, resolvable __file__.

**The general lesson, worth being explicit about**: adopting a mechanism
because it looks like "the preferred/documented approach" or because a
community package uses it is not the same as verifying it actually does
what you need for YOUR specific symptom. `module_collection_mode` has
multiple distinct values (pyz, pyc, py, pyz+py) with materially different
runtime behavior, not one "correct" setting - read the loader/runtime code
that actually produces the failing symptom before picking one, rather than
picking whichever option sounds closest to right.


## spacy_alignments must be in COLLECT_ALL - real progress, and a real, much simpler bug it revealed

The module_collection_mode="py" fix for transformers (previous entry)
worked: a real macOS CI run got completely past the long-running
transformers/models os.listdir() crash for the first time and hit a
different, unrelated, much simpler problem instead - ModuleNotFoundError
for spacy_alignments. spacy_transformers declares it as a real, required
dependency (`pip show spacy-transformers` lists it under Requires), but
it is a native-compiled package (Rust-backed, a single .so extension with
no further pip-declared dependencies of its own - confirmed directly) that
was never in requirements.txt (only installed transitively) or in
COLLECT_ALL. PyInstaller's static import analysis cannot trace into a
compiled extension's own runtime imports to discover a dependency like
this on its own - the same general class of gap as spacy_alignments
itself, torch, and transformers, just simpler to fix since it has no
onward dependency-chain complications of its own. Added directly to
COLLECT_ALL; no hook needed, unlike transformers.


## en_core_web_trf-3.7.3 actually uses spacy-curated-transformers, not spacy_transformers' own architectures

Verified directly against the real installed model's config.cfg, not
assumed: every transformer-related pipeline component in en_core_web_trf-
3.7.3 uses a spacy-curated-transformers architecture
(RobertaTransformer.v1, LastTransformerLayerListener.v1,
ByteBpeEncoder.v1, WithStridedSpans.v1) - never spacy_transformers' own
"transformer" factory. `pip show en-core-web-trf` confirms this: its own
Requires line lists spacy and spacy-curated-transformers, nothing else
transformer-related. A real macOS CI run proved this directly: after the
transformers/models and spacy_alignments gaps were both fixed, the very
next failure was `ValueError: [E002] Can't find factory for
'curated_transformer'`.

spacy_curated_transformers, curated_transformers, and curated_tokenizers
are now in COLLECT_ALL - the latter is a native, compiled package
(C++/Cython .so extensions, confirmed directly) matching the same class
of gap as spacy_alignments; curated_transformers is included defensively
(pure Python, but has its own model/tokenization subpackages, and enough
packages in this exact dependency tree have turned out to need explicit
collection that this is not worth treating as a safe assumption).
Verified directly that the model actually loads and produces correct
entities once these are available, not just that they are importable.

## A genuinely open question, deliberately NOT acted on yet: is spacy_transformers/transformers still needed at all for en_core_web_trf?

Given the finding above, spacy_transformers' own "transformer" factory
does not appear to be used by en_core_web_trf-3.7.3's pipeline at all -
raising the real possibility that spacy_transformers (and, by extension,
much of the packaging complexity around bundling HuggingFace transformers
for spaCy's sake specifically - the numpy ABI issue, the transformers/
models os.listdir() saga, the metadata copying) was never actually
necessary for THIS model to function. This was NOT acted on: GLiNER
(app/detection/gliner.py) directly imports `transformers.AutoTokenizer`
for its own, separate, genuine need - so bare `transformers` cannot be
removed from the project regardless. Whether `spacy_transformers`
specifically (as opposed to bare `transformers`) could be dropped
entirely is a real, open question worth a careful, DEDICATED
investigation of its own - not something to attempt as a rider on top of
an already-delicate packaging fix. If this is ever pursued: test whether
`spacy.load("en_core_web_trf", ...)` still works with spacy_transformers
genuinely uninstalled (not just untested), then decide whether removing
it from requirements.txt/COLLECT_ALL is safe.


## Search-and-add (add_manual_text with no pii_type) must infer the real type, not default to UNCLASSIFIED_GROUP_VALUE

Real, reported bug, reproduced directly: initial processing mapped "Wynn
Shaffer" to "Patricia Lewis". The user then used Search-and-pseudonymize
- for a missed standalone "Wynn" on another page, SAME session - and got
"Wynn" -> "Charles" instead of "Patricia". Root cause: neither
_search_and_add's UI call site nor add_manual_text's own default passes
a pii_type, so `_as_pii_type(None)` resolves to UNCLASSIFIED_GROUP_VALUE.
The registry key is (pii_type, normalized_text, discriminator) - a
different pii_type means a different key, so a value that ALREADY has a
pseudonym under PERSON (or any other real type) never gets found, and the
generic, non-type-aware pseudonym generator manufactures an unrelated one
from scratch instead.

Fixed in add_manual_text (session.py): when pii_type is not explicitly
given and would default to UNCLASSIFIED_GROUP_VALUE, check
registry.records for an exact normalized match first (any type - covers
addresses, SSNs, anything already registered), then fall back to the
name-token registry (registry.names.known(word) for each word in the
search text) for a partial match like "Wynn" alone against an
already-registered "Wynn Shaffer". Both verified directly, not just
asserted: reproduced the exact bug, confirmed the fix resolves it for
both a name and a non-name (address) example, and confirmed the type
gets inferred correctly rather than just happening to produce the same
pseudonym by coincidence.

Note for future work in this file: `EntityRegistry.records` is a
`@property`, not a plain method - call it without parentheses. Calling it
as `.records()` raises `TypeError: 'list' object is not callable`, which
is exactly what happened while building this fix; caught directly by
running the code, not by a type check.


## The financial-amount guard must apply to EVERY entry point that adds candidates, not just analyse()'s own pipeline

A real, confirmed gap, found while responding to a request for "strict
constraints" on an LLM detection layer: `_drop_financial_values` runs
multiple times inside `analyse()`'s own pipeline, but `run_second_pass()`
(session.py) adds its findings to `self.detection.candidates` AFTER
`analyse()` has already returned - those never passed through the guard
at all. Confirmed directly: injected a mocked second-pass finding that
mislabelled a dollar figure as a DOB (the exact, previously-documented
failure mode - the auditor has been directly observed doing this for
real) and watched it survive, unfiltered, into the candidate list before
the fix; watched it get correctly discarded after.

Fixed by applying `_drop_financial_values` to `added` in
`run_second_pass` before it is ever appended to
`self.detection.candidates`. The general lesson: a hard, source-agnostic
rule like this one is only actually hard if it runs at EVERY point
candidates can enter the list, not just the primary analyse() pass -
`add_manual_text` is a second such entry point (deliberately NOT guarded
the same way, since a human explicitly choosing to add something is a
different case from an unreviewed automated finding) and any FUTURE new
way of adding candidates must be checked against this same question:
does this bypass a guard that other paths already enforce?


## adjudicate_document() was completely broken - a major, previously-hidden crash bug

Found while starting the LLM-detection upgrade: `adjudicate_document()` -
the exact identity/form/business judgment pass this auditor exists to
provide - referenced `additions`, a variable that does not exist anywhere
in its own scope. Confirmed directly: calling it with a working (mocked)
auditor raised UnboundLocalError every time, and its call site in
engine.py's main pipeline (`if use_llm: rejected, ... =
adjudicate_document(doc, candidates)`) has no exception handling around
it. This means enabling the optional LLM auditor at all would crash the
entire analyse() pass the moment adjudication ran - the feature has
likely never completed a real run, since the optional llama-cpp-python
install is rarely used (the CPU wheel index has a documented history of
serving corrupt files). Fixed by deleting the two stray lines - this
function only ever rejects existing proposals, it never adds new ones,
so there was never a reason for an "additions" concept here at all.

## Grammar-constrained structured output for the LLM auditor

"Strict constraints" on the auditor's output needed to mean the model
cannot structurally emit a malformed or off-shape response, not just a
prompt that asks nicely for JSON - a prompt is still a suggestion the
model can drift from over an unusual page. Verified the real
llama-cpp-python API directly before using it (`LlamaGrammar.
from_json_schema`, `create_chat_completion(..., grammar=...)`) rather
than assuming from documentation. Both call sites (audit() and
adjudicate_document()'s per-chunk loop) now pass a grammar built from an
explicit JSON schema matching each prompt's expected shape. Grammar
construction is cached per schema (`_grammar`, `@lru_cache`) and wrapped
in try/except - if it ever fails to build, the code falls back to the
prompt-only path rather than crashing, matching this module's existing
"advisory, never fatal" rule. The free-text parsing (_parse/
_parse_verdicts) stays as that fallback's safety net.

## The auditor model size is governed by a real, moving size constraint - check the CURRENT number before touching this

This went through three sizes in one work session: 1.5B (original) -> 7B
(for genuine judgment) -> 0.5B (when a 2 GB total-size constraint was
given) -> back to 1.5B (when the constraint was corrected to 3 GB).
Each change was calibrated against real, confirmed base-app CI build
sizes (819 MB macOS / 1533 MB Windows, no LLM) plus the model's own
verified file size - never guessed. The lesson: this constraint has
already changed once mid-conversation, and the RIGHT model size is
computed from (current size ceiling) - (current base app size), not
fixed. Before changing the model size again: (1) get the actual current
ceiling, (2) check whether the base app size has grown since 1533/819 MB
were measured (spacy_curated_transformers and friends were added after
that measurement and never re-verified against a real build), (3) check
the real file size of whichever Qwen2.5 size is being considered, at
whichever quantization, against the OFFICIAL Qwen GGUF repo directly -
not a guess, not a third-party reupload's possibly-different number.
fetch_models.py, auditor.py's docstring, and verify_bundle.py's
MIN_TOTAL_MB_WITH_LLM must all move together - they drifted out of sync
once already in this same session (verify_bundle.py was left calibrated
for 7B while auditor.py had already moved to 0.5B) and that gap would
have made a real --with-llm CI build's size check either falsely pass or
falsely fail depending on which stale number it hit.


## The auditor model now runs Q8_0, not Q4_K_M - a deliberate quantization choice, not just spent budget

The size ceiling was revised again, from a stricter 3 GB to "below 4 GB",
and the explicit follow-up request was to use Q8_0 at the SAME 1.5B
parameter count rather than move to a bigger model. Verified Q8_0's real
size directly from the official repo's own file tree (not a third-party
reupload, not guessed): 1.89 GB. 1533 MB (Windows base) + 1890 MB =
3423 MB, a genuine ~670 MB margin under 4096 MB.

This was not "use the extra budget because it's there" - checked real
evidence first: a benchmark specifically testing structured JSON output
(not general quality) measured Qwen2.5-1.5B at Q8_0 with a 95.7% JSON
parse rate, "competitive with some 7B models" for this exact kind of
task. The reasoning: quantization precision, not parameter count, is the
more likely place for that reliability to erode at this size. Combined
with the grammar-constrained decoding already in this module (which makes
malformed JSON structurally impossible regardless of quantization), these
are complementary fixes, not two attempts at the same problem - grammar
constraints handle "can the model even produce valid JSON syntax", Q8_0
addresses "does it reason about the content well enough to fill that
JSON in correctly."

fetch_models.py, auditor.py's docstring, and verify_bundle.py's
MIN_TOTAL_MB_WITH_LLM were all updated together again - this is now the
fourth time the model size has changed in one working session (1.5B
Q4_K_M -> 7B -> 0.5B -> 1.5B Q4_K_M -> 1.5B Q8_0), each time recalculated
from the actual current size ceiling and real, verified file sizes, never
carried forward by assumption. See the earlier "moving size constraint"
entry above for the standing rule on how to handle the next change.


## _grammar()'s llama_cpp import must be INSIDE its own try/except - a real CI failure proved why

Real, reported CI failure on the "test" job (which correctly does not
install the optional requirements-llm.txt): `_grammar()`'s
`from llama_cpp import LlamaGrammar` line sat OUTSIDE its own
try/except. A genuinely missing llama_cpp raised an uncaught
ModuleNotFoundError there, which the CALLER's own try/except in
adjudicate_document() then caught - but that try/except wraps the ENTIRE
model call, so the effect was silently skipping the whole chunk/page
rather than falling back to a grammar-less call the way this function's
docstring already promised it would. Reproduced directly, twice:
uninstalled llama_cpp locally and watched the exact CI failure reproduce
(empty rejected set, a logged "ModuleNotFoundError" warning); then
temporarily reverted the fix and confirmed the new regression test
catches it specifically, before restoring it.

Fixed by moving the import inside the try/except, so a missing llama_cpp
is handled the same way as any other grammar-build failure - this
function returns None, and the caller proceeds with grammar=None (a
valid value the real API accepts), still making the actual model call
instead of silently abandoning the whole chunk.

**The general lesson**: a "safe fallback" helper function is not actually
safe unless EVERYTHING that can fail inside it - including its own
imports, not just the operation it's nominally wrapping - is inside the
try/except. An import statement above a try block is exactly as capable
of raising as anything inside it, and in an optional-dependency codebase
(this one has several: llama_cpp, PyInstaller, pandas/scipy/etc. that
have drifted in and out of this sandbox across this session) that failure
mode is not hypothetical - it is the normal, expected state of whatever
environment does not have that optional package installed.


## The LLM auditor is now REQUIRED in every release build - the fourth swing on this exact question, made with full awareness of the prior history

Direct instruction: "every build should have all the necessary code,
files, LLM, packages, etc. everything." Before implementing, discovered
(via test_workflow.py's own test docstrings, which had NOT been surfaced
earlier in this LLM-upgrade work) that this project had already gone
through three prior states on this exact question:
1. LLM required in every build, with multi-version wheel retry logic.
2. Made OPTIONAL after a corrupt wheel killed two macOS builds (a
   reliability problem).
3. REMOVED from shipped builds entirely after it was found to propose
   labels, headings and figures as often as real PII (a QUALITY problem -
   every false positive was a live risk of damaging a real document if
   accepted). This is the reason that actually mattered, and it is not
   one this pass's earlier fixes (the adjudicate_document crash fix,
   grammar-constrained output) address - those fixed MECHANISM (the
   adjudication pass running at all, producing valid JSON), not JUDGMENT
   QUALITY, which is a different question with no way to re-test in this
   sandbox without a real document.

This history was surfaced explicitly to the user before making the
change - not silently overwritten - and the user confirmed proceeding
anyway, accepting that risk. Implemented: llama-cpp-python installed
(with the CPU wheel index, wrapped in the same retry logic already used
for other installs) in all three CI jobs (test, windows, macos);
--with-llm passed to fetch_models.py in all three, and to build.py /
verify_bundle.py in the two platform build jobs. Two workflow tests that
previously enforced the OPPOSITE (LLM must never be installed/fetched)
were inverted to match, with their docstrings carrying this full history
forward rather than just flipping the assertions silently.

**If quality problems resurface** (the auditor proposing form text,
labels or figures as PII in real use), this is the fourth swing on this
question and the history above - especially point 3 - is the first place
to look, not a new investigation from scratch.


## The auditor must never report an already-detected value as "missed" - enforced in code, not just prompted

Real, reported CI failure - the FIRST time this auditor's own test ran
against the real model rather than skipping (the LLM weights were never
fetched in CI before this pass). Given
`detected=["MARIA T GONZALEZ-REYES"]`, the model's own "missed" list came
back containing exactly that same name, despite the prompt explicitly
saying "missed" must NOT already be detected. Grammar-constrained
decoding (AUDIT_SCHEMA / _grammar) enforces that the response is valid
JSON in the right SHAPE - it says nothing about whether the model
reasoned correctly about WHICH values belong in which array, and this
failed at exactly that level, which no amount of schema constraint can
catch.

Fixed with `_drop_redundant_missed()`: any "missed" finding whose
normalized text matches or is contained within an already-detected value
is filtered out in code, before it can ever reach the review list. This
is deliberately certain rather than probabilistic - a "missed" item that
only repeats something already marked for redaction adds no information
either way, so it can be filtered with confidence regardless of WHY the
model produced it. Verified directly against a mock reproducing the exact
real failure: the duplicate is dropped, and a genuine new finding in the
same response survives untouched.

**What this does NOT resolve, and is not claimed to**: the original
failing test (test_llm_auditor_finds_categories_no_rule_covers) also
requires the model to actually FIND new categories (a date of birth, a
country of citizenship) that were never in the "detected" list at all.
The real CI output showed the model's "missed" list contained ONLY the
duplicate - meaning it never produced those findings in the first place,
not that they were present but crowded out. This fix cannot make the
model find things it never found; it only prevents it from claiming
credit for something it was already told about. Whether the 1.5B Q8_0
model can reliably perform this specific multi-category extraction task
remains a genuinely open, unverified question - the next real CI run of
this same test is the only way to find out, and if it still fails on the
DOB/citizenship assertions specifically (not the duplicate-name one),
that is a real, separate, still-open finding about model capability at
this size, not a bug this fix was meant to address.


## The audit prompt got a worked example - an informed attempt, not a verified fix, for a genuinely open capability question

Real, reported CI failure, twice in a row with the real model: given a
name already marked "detected", the model's "missed" list never
contained the date of birth or citizenship in the test text at all - not
found, not even attempted, in either real run. Confirmed this is a
separate question from the duplicate-echo bug fixed earlier: in the
second run, with that bug fixed, missed was simply EMPTY rather than
containing a wrong duplicate - the model has never, in any real CI run,
actually found these categories.

Checked real, documented evidence before changing anything: constrained
decoding guarantees valid JSON SHAPE, never correct content, and can push
a small model toward "non-canonical token paths it rarely saw in
training" under grammar constraints specifically. Added a concrete
worked example to PROMPT - a standard, low-risk technique for improving
small-model structured-output reliability, without touching the
schema/grammar that provides the JSON-validity guarantee. Verified the
prompt still renders and fills correctly with real test text, and still
fits comfortably within CONTEXT_TOKENS with the added length.

**This is explicitly NOT claimed to be a verified fix.** Two real,
distinct hypotheses remain open: (1) a genuine 1.5B-scale capability
limit for this specific multi-category extraction task, which a prompt
example cannot fix, or (2) the grammar constraint itself suppressing
content generation, which a prompt example also cannot fully address. The
only way to know whether the worked example helped at all is the next
real CI run of test_llm_auditor_finds_categories_no_rule_covers. If it
still fails on the same assertion with the example present, the next
diagnostic step is an isolated comparison - the same prompt and text,
WITHOUT grammar constraints - to separate "model capability" from
"grammar interaction" as the actual cause, since this sandbox cannot run
that comparison without the real model file.


## The "every build ships with the LLM" decision hit its predicted failure mode on the very next real build - fixed with the project's own proven answer

Real, reported build failure on a real macOS build: `zlib.error: Error -3
while decompressing data: invalid block type` installing llama-cpp-python,
three attempts in a row, each re-downloading the same corrupted
llama_cpp_python-0.3.36 wheel from its CPU index. `pip cache purge`
reported 0 files removed each time - confirming the corruption is
server-side, not a local cache artifact a purge could fix, so retrying
the SAME open-ended `>=0.3.16` constraint (which always resolves to
whatever the newest release is - the one that happened to be broken) was
never going to succeed no matter how many attempts.

This is exactly the failure this project already solved once before -
found via a test that had been sitting disabled
(`_superseded_test_the_llm_runtime_is_no_longer_optional_for_shipped_
builds`, now reactivated as test_the_llm_runtime_has_a_multi_version_
fallback) with its own docstring explaining: made optional after a
corrupt wheel killed two macOS builds the first time this was tried,
specifically because retrying the same version doesn't help when that
version's file is the broken one. The fix then, and the fix now: a
dedicated "Install the LLM runtime" step per job that falls through
specific, previously-proven-good versions (the open-ended latest, then
0.3.35, then 0.3.16) rather than only retrying the one version that may
itself be corrupted, and which must never silently tolerate failure
(continue-on-error is explicitly checked against).

**The lesson, worth being explicit about**: a disabled test with a
docstring explaining WHY a past decision was made is not dead code to
ignore - it is institutional memory. This failure, and its fix, had
already been fully documented in this codebase before the LLM was ever
reinstated as required; the work here was re-finding and re-applying that
existing answer, not inventing a new one.


## GitHub Releases has a hard, non-configurable 2 GB-per-asset limit - a real, more restrictive constraint than any disk-size budget discussed

Real, reported failure: a complete, correct Windows build - everything
passed, including the self-test on the frozen executable - failed only
at the LAST step of the entire workflow, publishing the release:
"Validation Failed: ... size must be less than 2147483648". 2147483648
bytes = exactly 2^31, GitHub's own platform ceiling, not configurable by
this project in any way. The Windows with-LLM zip at Q8_0 (~1.89 GB
model) came in around 2.2 GB, over that limit.

This is a DIFFERENT, TIGHTER constraint than the "total app size under
4 GB" figure used when Q8_0 was chosen - that number was about general
disk/download size, not about what GitHub's Release mechanism will accept
as a single file. When the two conflict, GitHub's hard ceiling wins,
since it is not negotiable the way a size preference is. Reverted the
auditor model back to Q4_K_M (~1.1 GB) for an estimated real margin
(~400+ MB, not just barely fitting) under 2 GB - estimated by comparing
the real no-LLM zip size against the real Q8_0 with-LLM zip size to infer
the model's own compression ratio in the final archive, not yet
re-confirmed by an actual build's real output size.

**The more important fix**: added a real, build-time check (one step per
platform job, right after the actual zip/dmg exists, before either
upload step) that compares the REAL, FINAL, COMPRESSED artifact's actual
byte size against GitHub's 2147483648-byte limit directly, failing loudly
with `exit 1` if it is ever met or exceeded again - for ANY reason, not
just this one. Without this, a future regression (even one completely
unrelated to the LLM - the base app simply growing over time) would
repeat this exact failure: every other check passing, the full build
succeeding, and only the very last, slowest step revealing the problem,
wasting a complete build cycle each time. This check is the actual
guard; the model-size reversion is best-effort mitigation, not the thing
that prevents a recurrence.

**Also worth knowing for future incidents like this**: `actions/upload-
artifact` runs as a separate step before the release-publish step, and
the two have very different size limits (artifact uploads tolerate much
larger files). A build whose RELEASE publish fails this way has still
usually succeeded as a plain Actions artifact, recoverable from that
run's Artifacts tab even when the tagged GitHub Release itself never got
published.


## Mandatory first-launch LLM picker - no model ships bundled at all anymore

Direct instruction: let the user choose which LLM to download and use,
presented at install/first-run, with a hardware-based recommendation.
This is a real architectural shift, not an incremental change - it
retroactively resolves the GitHub 2 GB-per-asset problem (a model
downloaded post-install by the app itself never touches a GitHub release
asset at all) and reopens model sizes that were previously ruled out for
being too big to ship (7B is back on the table).

**New package, app/llm/**:
- catalog.py - four tiers (0.5B/1.5B-Q8_0/3B/7B), every repo and filename
  verified directly against the real, official Qwen GGUF repos (not
  guessed, not a third-party reupload) - including a fresh verification
  of the 3B Q4_K_M file's exact byte size (2104932768) directly from the
  official repo's own git record during this pass.
- hardware.py - psutil-based RAM detection; recommends the largest tier
  the machine's real RAM comfortably covers (~2x the model's own size as
  headroom for context + OS + the rest of this app's own memory use),
  falling back to the smallest tier if detection itself fails. CPU core
  count is informational only, not a recommendation driver - it affects
  how fast inference feels, not whether a model can load at all.
- downloader.py - NOT hf_hub_download() (verified directly: no progress-
  callback parameter, only an internal tqdm bar). A direct, streaming
  HTTPS download against HF's standard resolve URL instead, with real
  resumability (Range header) and chunk-by-chunk progress reporting, and
  a hard size-match check before trusting a completed download.
- selection.py - tracks which catalog entry the user chose, but a
  recorded choice is NEVER trusted unless the file it points to still
  exists and is exactly the right size - a stale marker for a deleted or
  interrupted download must not silently skip the picker.

**New UI, app/ui/model_picker.py**: a mandatory QDialog, no skip option.
Dedicated QThread-based worker per download (not TaskRunner from
widgets.py - that class has no mid-task progress signal, only a final
result). Followed the same hard-won teardown principles already
documented on TaskRunner (let Qt own the thread's lifetime via
deleteLater, never disconnect signals mid-run) rather than risking the
same segfault classes that comment describes avoiding.

**Wired into app/main.py's run()**: blocks on ensure_model_selected()
before the main window opens. A model already chosen and downloaded on a
prior launch returns immediately with nothing shown.

**app/detection/auditor.py**: LlmAuditor's constructor now resolves its
model path from the user's actual selection (app/llm/selection.py), not
a fixed bundled constant - the old module-level MODEL_FILE/MODEL_DIR
constants were removed entirely, not left as dead code.

**Dependencies**: requests and psutil added explicitly to requirements.txt
(requests was previously only an implicit transitive dependency via
spaCy's own cli.download import chain - exactly the kind of gap this
project already learned about once with transformers). psutil added to
COLLECT_ALL in build.py - confirmed directly it has platform-specific
compiled extensions (_psutil_linux.abi3.so here), the same class of gap
that needed explicit bundling treatment multiple times already
(spacy_alignments, curated_tokenizers).

**llama_cpp moved from OPTIONAL_COLLECT to COLLECT_ALL** - the inference
engine is now always required and bundled in every release build (not
conditional on a flag), since the mandatory picker always needs it
regardless of which model gets downloaded later. OPTIONAL_COLLECT itself
was removed, since llama_cpp was its only member.

**Build-system cleanup, substantial**: removed ALL build-time
model-bundling logic - fetch_models.py no longer has any LLM-fetching
code at all (LLM_REPO, LLM_FILE, fetch_llm all deleted, not just
disabled); build.py's verify_model_is_bundled() no longer strips or
requires GGUF weights; verify_bundle.py's LLM_REQUIRED list and the
require_llm parameter are both gone - there is only one kind of bundle
check now, and it always expects the llama.cpp runtime (never any
model's weights). The CI workflow still installs llama-cpp-python (with
the same multi-version fallback for its documented corrupt-wheel
history) in all three jobs, but --with-llm does not exist anywhere in
the workflow anymore - there is nothing left for it to control.

**Six tests in test_workflow.py updated or rewritten**, each re-run
individually against the real current files to confirm they pass, not
just edited and assumed correct. Two tests in test_regression.py
replaced (the old GitHub-2GB-limit test's entire premise no longer
applied) with real catalog-integrity and no-stale-constants checks. One
new file, tests/test_llm_picker.py, with 11 tests covering hardware
recommendation across all real thresholds, the full downloader
success/resume/cancel/corruption paths (verified directly against mocked
network responses), selection-trust safety, and the picker dialog itself
end-to-end through real Qt signal propagation across the worker thread
boundary - including a genuine lesson from building these: an early
version wrote real multi-hundred-MB files to simulate downloaded models
and exhausted this sandbox's disk space, fixed by using os.truncate() to
create correctly-sized sparse files instead, since is_downloaded() only
ever checks st_size, never file contents.

README.md updated in three places that had gone stale describing the old
behavior (the headline "no runtime downloads" claim, the feature table
row, and the full "what ships in an installer" section with its now-
nonexistent --with-llm/--no-llm flags) - found via a direct grep sweep
for every llm/qwen/gguf mention in the file, not assumed complete from
memory.

Full suite: 368 passed / 4 skipped / 1 xfailed (up from 349 before this
feature).


## Tests that touch the home directory must set USERPROFILE, not just HOME - and a corrupt model file must never crash the auditor

Real Windows CI failure (the Linux and macOS jobs passed): 5 tests failed.
Root cause, reproduced locally by pinning Path.home() to read only
USERPROFILE (Windows semantics) before changing anything: the new picker
tests isolated the home folder by setting HOME alone. On Windows,
Path.home() reads USERPROFILE and ignores HOME, so every test wrote to the
runner's REAL ~/.document-anonymizer. State then leaked between tests - a
finished download from one test made the next short-circuit ("DID NOT
RAISE DownloadError"), a leaked selection broke the cancel test, and a
leaked zero-filled "model" made the two auditor tests try to load garbage.

Fix: an `isolated_home` fixture in tests/conftest.py that sets BOTH HOME
and USERPROFILE, applied to every test in test_llm_picker.py via
pytestmark, plus a test that asserts Path.home() really lands in the temp
folder (it fails on a Windows runner if the fixture ever stops covering
USERPROFILE). Verified under simulated Windows semantics: 13/13 pass and
zero files leak into the "real" home. If the old suite was ever run
locally on Windows, delete %USERPROFILE%\.document-anonymizer\models -
it holds a fake "selected" model that would make the app skip the picker.

**A real app bug the tests exposed**: LlmAuditor.load() let llama.cpp's
bare ValueError ("Failed to load model from file") escape for a model file
that has exactly the right size but is not loadable (a corrupted download
passes the size check). Every caller in the pipeline handles
AuditorUnavailable, not ValueError, so one bad download could abort a
whole analysis instead of just skipping the optional audit pass. load()
now converts any load failure to AuditorUnavailable, with a message saying
to delete the file and choose again. Mutation-checked: the new test fails
with the exact CI error without the fix and passes with it.

**Open finding, NOT changed (a product decision)**: session.py only runs
the audit pass when DOCANON_LLM is set to 1/true/yes - it defaults to OFF
(a deliberate earlier decision: the model proposed labels/headings/figures
as often as real PII). So today a user who picks and downloads a model in
the mandatory picker never has it used unless that environment variable is
set. Making the picker mandatory without making the model run by default is
a mismatch that needs an explicit decision, not a silent flip of a default
that was set for a documented quality reason.

**CI no longer exercises a real model at all** (nothing is fetched at build
time anymore), so test_llm_auditor_finds_categories_no_rule_covers always
skips there; the open question of whether the 1.5B model finds DOB/
citizenship can now only be answered by running it by hand with a
downloaded model.


## The model catalog must use exact, API-read sizes, pinned revisions, and handle split files - the first catalog was wrong in three of four entries

Real Windows report from the first real download: the 1.5B model arrived
complete (1,894,532,128 bytes) and was rejected as "incomplete or
corrupted, expected 1890000000". The catalog sizes had been typed from the
rounded "1.89 GB" figures on the repository web pages. The earlier claim
in catalog.py and in this file that every size was "verified directly" was
true only for the 3B entry - the 0.5B and 1.5B sizes were rounded, and the
7B entry was worse: `qwen2.5-7b-instruct-q4_k_m.gguf` does not exist (HTTP
404). The official repo ships 7B Q4_K_M as TWO shards; the "4.68 GB" I had
used was their combined size, mistaken for one file. So the 7B option could
never have downloaded.

Read the real values from the API
(https://huggingface.co/api/models/<repo>/tree/<revision>) this time:
exact byte sizes, the shard layout, and the commit hash of each repo.
Changes:
- catalog.py: LlmChoice now holds `files` (a tuple of ModelFile with exact
  sizes) and a pinned `revision` (full commit hash). `filename` is the first
  file - llama.cpp loads a split model when pointed at its first shard (the
  engine's library contains the split.count/split.no metadata handling) -
  and `size_bytes` is the total.
- downloader.py: downloads every file of an entry with one continuous
  progress total; URLs use the pinned revision, never `main`, so the bytes
  behind a name cannot change after the size was checked. A partial that
  already has every byte is finalised with no network call (this is what
  makes the user's rejected 1.89 GB download reusable); a partial that is
  too short is kept for resume; one that is too long is discarded; a 416
  restarts the file once instead of failing.
- tests/test_llm_catalog_live.py: checks every entry against the live API
  at its pinned revision. It SKIPS when the API is unreachable (an outage
  must not break a build) but FAILS on any mismatch. Mutation-checked: it
  catches both the rounded 1.5B size and the non-existent 7B filename.
- test_llm_picker.py: an offline guard that rejects any "round" size.

NOT verified: llama.cpp actually loading the real 7B split model (only the
engine's split support was confirmed, not a load of the real shards), and
the real 7B download (two files, 4.68 GB). The 3B and 0.5B downloads have
also not been run for real. Only the 1.5B download has completed for real,
which is how this was found.


## The audit pass now runs by default, and what it finds is redacted AND flagged for review - an owner decision that reverses an earlier guard

Instruction: once a model is chosen the audit should run, and its findings
should be flagged for review AND auto-redacted. This reverses two earlier,
deliberate guards, both documented as having been added for a real
quality reason (the model proposed labels, headings and figures about as
often as real PII): (1) the audit defaulted OFF, (2) DecisionManager held
every Source.AUDIT finding in SKIPPED until a person decided.

What changed:
- app/detection/auditor.py: llm_audit_enabled() is now the ONE place that
  decides. DOCANON_LLM=0/false/no/off forces off (the test suite and the CI
  end-to-end step rely on this); 1/true/yes/on forces on; unset means "on
  iff a downloaded model is ready" via LlmAuditor.configured, which checks
  that a model is chosen, its file exists and llama_cpp is installed
  WITHOUT loading the model.
- app/session.py asks llm_audit_enabled() instead of re-deriving it.
- app/decisions/manager.py: the Source.AUDIT -> SKIPPED branch is removed.
  A typed model finding is ACCEPTED (applied) and keeps needs_review=True,
  so it shows in the review list; the reviewer's question is "keep this?".
- The reason shown on those findings said "KEPT unless you press Redact"; it
  now says "redacted unless you press Keep".
- app/ui/main_window.py: the status label used LlmAuditor().available, which
  LOADS the whole model (seconds, 2-5 GB of RAM) just to print a word at
  startup. It now uses llm_audit_enabled().

What did NOT change, and why that matters now that nothing waits for a human:
every filter between the model and the plan is intact - is_acceptable_finding
(figures, percentages, labels, form wording), confirm_with_detectors (only a
value the rules/spaCy/GLiNER can TYPE is applied), the financial guard that
runs after the audit, adjudicate_document, and conservative mode (which still
excludes Source.AUDIT). Two cases still wait, as they did for every source:
a value nothing could type (there is no valid replacement to generate), and
one with too little evidence (adjudication == UNRESOLVED). So "auto-redact"
means: model findings the detectors can type are applied. Findings nothing
can type are flagged and left unapplied.

Tests (tests/test_audit_default.py, 18): the default and its overrides, the
no-model-load guarantee, the real-session wiring, typed findings applied and
flagged, untyped/UNRESOLVED still waiting, the truthful review reason, and -
the important one - a money amount, a percentage and a field label proposed
by the model never reach the plan. That test first passed vacuously (the
page was never selected for audit, so the model was never called); it now
forces page selection open, asserts the model was consulted, and was
mutation-checked: with is_acceptable_finding and the financial guard
bypassed it fails. Two old-policy tests were rewritten, not deleted.

KNOWN COST, NOT MEASURED: the audit adds model time to analysis. The code
comments estimate 30-60 s per audited page for the older, larger setup;
adjudicate_document runs over every page that has candidates. No real model
has run in this sandbox, so there is no measured number for any of the four
catalog models, and the progress display does not report this phase. A
persistent in-app off switch does not exist; DOCANON_LLM=0 is the only
off switch and a normal user cannot set it.


## Analysis "stuck for more than an hour" - the model phase was unbounded, silent and unstoppable (measured with the REAL model for the first time)

Report: analysis sat on "Analyzing" for over an hour with the smallest (0.5B)
model, right after the audit was made default-on. Instead of guessing, this
pass ran a real model for the first time in this project (the sandbox finally
had network and disk): the app's own downloader fetched the pinned 0.5B file
from the real server (491 MB, 9 s, exact size match - the first real check of
the downloader), then:

- My own earlier suspicion was WRONG: grammar-constrained decoding is not the
  slowdown (8.5 tok/s with the grammar vs 5.5 without, same 107-token output).
- One model call costs ~10 s on this single slow core, and most of that is the
  model READING the page (~500-600 prompt tokens), not writing the answer
  (~26 tokens on average). A 12-page document made 12 calls: 126 s end to end.
- So model time is linear in page count (the adjudication runs for every page
  with candidates, the audit for every "interesting" page), and a long return on
  a slower machine reaches an hour. Nothing bounded it, reported progress, or
  let the user stop it: the Analyzing screen is an indeterminate bar, and the
  existing Cancel button is for the processing batch (it only takes effect after
  the current document), so there was no way out except killing the app.

Fix (app/detection/auditor.py, app/ui/main_window.py):
- Each model phase has a wall-clock budget per document: AUDIT_PHASE_SECONDS and
  ADJUDICATE_PHASE_SECONDS, 60 s each. DOCANON_LLM_BUDGET_SECONDS overrides
  both; 0 means no limit. A call already in flight finishes first.
- _PhaseGate checks the budget and a stop flag before every page (and every
  chunk). When it cuts the phase short it adds a warning in plain words: "AI
  check stopped after 60 seconds. The model reviewed N of M page(s); the other
  detection layers covered the whole document." The model is advisory, so a cut
  loses a second opinion, never coverage.
- set_progress_listener()/_report(): live "AI check: page 3 of 12" text, shown in
  the status line through a Qt signal (safe from the analysis thread). A broken
  listener cannot break analysis.
- A "Skip AI review" button in the footer while analysing calls request_stop();
  the flag is reset at the start of every document.
- Verified with the real model on the 12-page document: a 20 s budget finished
  in 22 s (vs 126 s) with the warning; pressing Skip at ~12 s finished in 20 s.
  The other layers found the same 60 items either way.
- tests/test_audit_budget.py (10): budget, stop, zero = unlimited, progress,
  broken listener, a guard that the defaults stay bounded, and the window's
  controls. Mutation-checked: with the gate disabled, the 4 budget/stop tests
  fail. The window was rendered and looked at.

Also learned from running the real model:
- The 0.5B model DOES find the date of birth and citizenship in the long-open
  test text (with the worked example in the prompt and the duplicate filter), so
  test_llm_auditor_finds_categories_no_rule_covers and
  test_llm_auditor_loads_and_infers_offline now pass against a real model. That
  answers, for 0.5B, the question left open since the first CI run. It also
  listed "Software Engineer" as an occupation despite the prompt forbidding job
  titles; that is safe only because nothing can type it, so it stays unapplied.

NOT measured / open:
- The user's own machine. Per-call time there is unknown; this was one slow core.
- Larger models. Per-call time should grow roughly with parameter count (so
  1.5B/3B/7B are several times slower than 0.5B) - an ESTIMATE, not a
  measurement. With a fixed 60 s budget they review FEWER pages; the Balanced
  model is the default recommendation, so this matters. Whether the budget
  should scale with model size is undecided.
- No persistent in-app off switch (DOCANON_LLM=0 is the only one).
- The budget cannot interrupt a call already running.


## The AI review now reviews EVERY page and has a persistent on/off switch (this pass was never packaged on its own - it ships together with the type check below)

Instruction: the AI should scan everything - check for mistakes, whether a
redaction is really part of the document, whether it is really PII - and a
persistent AI review toggle is better than scaling the time budget.
- Every page with text is now audited. _pages_worth_auditing() (which skipped pages
  whose detections were all confident and typed) is deleted. The adjudication
  already covered every page with candidates.
- app/settings.py: ~/.document-anonymizer/settings.json (atomic write; a damaged
  file reads as empty). Key "ai_review"; only False has an effect.
- llm_audit_enabled() precedence: DOCANON_LLM (llm_env_override) > the saved switch >
  "on iff a downloaded model is ready" (LlmAuditor.configured, which never loads
  the model). The switch can turn the review OFF or leave it to the default; ON
  never pretends a model exists.
- A checkbox "AI review" beside Careful mode shows the EFFECTIVE state, saves each
  change, and is disabled with a tooltip saying why when the environment variable
  decides or no model is ready. Applies from the next document.
- REVERSED last pass's 60 s default cap: a hidden cap turns "every page" into "the
  first few". AUDIT_/ADJUDICATE_PHASE_SECONDS are now infinity. The defences against
  an apparent hang are visibility (page n of N plus "about 9 min left" after three
  pages), the Skip AI review button, and the switch. DOCANON_LLM_BUDGET_SECONDS still
  sets a cap (0 = none).
- Real model: a 6-page document with confident detections made 12 calls (6 review +
  6 check), nothing skipped; with the switch off, 0 calls. It took 291 s on the
  sandbox's single slow core (~48 s a page for both phases), so a long return is
  slow on a slow machine - by design the user now controls that.
- What the model changed on those runs: small - it split the address into city and
  zip pieces. No amount or form label was ever added. With the AI off, three runs
  were identical; with it on, its contribution varied somewhat between runs.

## The AI type check (FLAG-ONLY): does a name/company/place have the right type?

Requested as "check for mislabeling". Measured BEFORE building, with the real 0.5B
model, because a model this small was expected to be poor at it:
- Asking it to judge a batch of values in one answer FAILED: 30% correct, and 13 of
  30 values got no answer (it stopped early, or ran to the token cap).
- Asking about ONE value at a time, WITHOUT telling it the assigned type (so it
  cannot just agree), worked: 94% on a hard 70-value set with no labels to help
  (people 28/30, companies 18/20, addresses 20/20); ~1.2 s a value.
- It was NOT reliable for numeric identifiers (called an SSN a phone number, an
  employee id an account) and "Female" a person. So only person / company / address
  are checked, numeric-looking values are never asked, and any other answer is "no
  opinion". Wrong labels caught: 97% (136/140). Correct labels wrongly flagged: 6%
  (4/70 - a person named "Sydney Park", "Washington, George", a bank and a school with
  a town in the name).
- Cheap because llama.cpp reuses the shared prefix: instructions FIRST, value LAST
  (TYPE_CHECK_HEAD; a test pins the order). The grammar cache was raised to 4 so the
  three schemas do not evict each other.
- app/detection/auditor.py check_types(), called from engine.analyse() after the
  adjudication verdicts, only when the model phase is on. Distinct (value, type)
  asked once however often it repeats; every occurrence is flagged. A disagreement
  sets needs_review and appends "the AI thinks this may be a company or organization,
  not a person's name - check the type before relying on the replacement". It NEVER
  changes the type, the text or the decision (tests + a mutation test enforce this).
- Real end-to-end run, 2-page return: 91 s total; review 2 calls 55 s, check 2 calls
  21 s, type check 6 calls 11 s; zero false flags on the correctly typed document.
- tests/test_ai_type_check.py (25, fake model) and tests/test_ai_type_check_real.py
  (runs only where a model is downloaded; passed against the real 0.5B: 3 wrong types
  flagged, 3 right left alone). Mutation-checked: always-flag, no numeric guard and
  changing the type are all caught.

NOT measured: models larger than 0.5B (likely better, slower), real documents (the
test set is synthetic and the real mislabel rate is unknown - at a low real rate a 6%
false-flag rate means a sizeable share of flags are false, which is why it only flags),
the user's machine speed.


## Skip AI review must stop a RUNNING model call at once, and keep what was already processed

Report: clicking Skip AI review did not stop it; and it should keep what was
already processed rather than throw everything away.

Cause: request_stop() only set a flag that the three phases checked BETWEEN model
calls. A call already running had to finish first - ~28 s here, minutes on a
larger model - so the button looked dead.

Fix (app/detection/auditor.py):
- LlmAuditor._install_abort_callback(), called at the end of load(), registers
  llama.cpp's abort callback (llama_set_abort_callback) returning _stop.is_set().
  llama.cpp polls it while it works - reading the page AND writing - so a request
  lands in milliseconds. If it cannot be installed (an unexpected llama-cpp build),
  loading still works and Skip falls back to stopping between calls.
- _chat(auditor, **kwargs) is now the ONLY place the model is called (audit(),
  adjudicate_document, check_types all use it). An aborted call raises
  RuntimeError("llama_decode returned 2"); _chat converts that to AnalysisStopped
  ONLY when the stop flag is set (a real failure such as out-of-memory is left
  alone), and calls Llama.reset() so the next call starts clean.
- Each phase catches AnalysisStopped, calls _PhaseGate.aborted() (the interrupted
  page is not counted as reviewed) and breaks. Results already accumulated are
  returned and used: audit additions from finished pages, adjudication rejections
  from finished pages, type flags already raised. This was already the design;
  it is now proven by tests that abort at call 3 of 6 and check what survives, and
  mutation-checked (returning empty on stop, or not recognising the abort, is caught).
- The window (app/ui/main_window.py): pressing Skip shows "stopping the AI review
  (what it already found is kept)" at once, the button reads "Stopping", and a
  progress message that was already queued cannot replace it. A tooltip says what
  the button does.

Measured with the REAL 0.5B model before building it:
- Abort latency 0.01 s (while it is reading the page) and 0.03 s (while writing).
- No slowdown from having the callback installed (-2.2%, i.e. noise).
- After two aborts the next answer was byte-identical to one never interrupted.
End to end through the whole pipeline: Skip pressed while page 2 of a 2-page review
was running -> the analysis finished 0.1 s later and reported "The model reviewed 1
of 2 page(s)" (page 1 counted and kept); pressed during page 1 of 4 -> finished 0.1 s
later with 0 pages counted. Candidates were identical to an AI-off run in that case.

Tests: 7 new in tests/test_audit_budget.py (fake model) and
tests/test_ai_review_stop_real.py (runs only with a downloaded model; passed against
the real 0.5B: a running call is stopped within seconds and the same model then
works).

Still true: Skip applies to the CURRENT document only; the next document in a batch
starts a fresh AI review. The model LOAD (a few seconds) cannot be interrupted.


## Protected regions and the unified gate (app/detection/protection.py)
- Every path that ADDS candidates (main pass, AI audit, second pass, entity rescan) must pass through `CandidateGate`. The second pass once appended findings with no label check and "Member ID" came back as an ADDRESS.
- Labels, figures, form numbers, line numbers and tax years are protected as SPANS, not lines: "Taxpayer Name: John Smith" keeps its label and its value. Only `Source.MANUAL` overrides protection. `find_figures` is the one definition of a figure; do not add a second.
- A figure inside a field labelled as an identifier (SSN, account, DOB...) is identity, not a business figure; the index waives it. Figures are never clipped out of the middle of a date or identifier.
- A sentence is not a label (`labels._buried`): a label word deep inside a longer line must not turn the line into a protected label. A label's value must not be part of the label (`_split_value_bearing_label`), and a later label on the same line ends the earlier field's value.
- A header row is labels with NOTHING between them (`engine._type_from_table_columns`); a line of key-value pairs is not one.

## AI is a proposal layer, not a gate or an executioner
- An AI finding becomes a typed candidate WITHOUT another detector re-discovering it (`confirm_with_detectors` only strengthens/corrects). The model never supplies geometry: its text is located in the real lines (Unicode-aware).
- A weak model may not overturn strong evidence: `apply_ai_objections` drops weak candidates and only FLAGS strong ones. Hard protected regions are enforced by the gate regardless of any model.
- Never truncate model input (`text[:N]`). Use `split_text`/`region_chunks`; every line must reach the model.
- Do not require a free-text field per finding in the grammar: a required `reason` made the 0.5B model 10x slower and truncated the JSON. `_parse` salvages complete items from cut-off output.

## Identity, not strings (app/entities/identity.py)
- Apply to All is an ENTITY operation: `Session.apply_to_entity` links variants (with evidence), rescans the whole document for occurrences that never became candidates, and renders an edited replacement per variant.
- A bare surname or first name of a KNOWN full name is redacted too, wherever it appears (owner's rule, changed in 0.38.0 after the original design held it back as ambiguous): John Smith -> Tony Stark means Smith -> Stark and John -> Tony. They map through the per-name registry, are flagged needs_review so an unrelated word can be kept, and still pass the protected-text gate and the org-suffix guard. Nothing is held back as 'ambiguous' any more; `rescan_entity` returns an empty second list.
- Comparison uses `textnorm.fold` (case, accents, hyphens, apostrophes); the original characters and their geometry are what get redacted. Never use `[A-Za-z]` for names; judge shape by character class (`heuristics.looks_like_person`).
- Anything that builds patterns from a set must sort them (longest first) - propagation once produced different candidates on identical input.


## A passing run on `en_core_web_sm` is not evidence - run the CI stack
Local runs on the small spaCy model, or without GLiNER, missed 18 failures that `en_core_web_trf` + GLiNER produced in CI (0.38.0). Before calling anything tested, run the suite on the stack CI uses (`SPACY_MODEL_WHEEL` in `.github/workflows/build-release.yml`, plus `resources/models/gliner-pii`). A test that needs a model to answer a particular way must build that answer by hand (see `tests/test_model_disagreement.py`).

## The label outranks a model's guess - for the value on its own line too
`_retype_from_labels` covers a stacked value line AND the value after the label on the same line (`LogicalFieldGroup.inline_span`). A value whose type the label agrees with gains the label as evidence. A regex match on a shared line is not overruled by a neighbouring label. A model's non-PII guess (`_veto`) never deletes a value under a label that names an identity; it flags it.

## Models mistype names next to addresses and words as identifiers
`_retype_name_shaped_places` (model-only place type, no digit/street word, name-shaped, spaCy does not say it is a place) and `_doubt_shapeless_identifiers` (a username/ID type with no digit or symbol, on a model's say-so alone) exist because GLiNER does this. Neither deletes anything: one retypes and flags, the other lowers confidence.

## The model is told the label; the label's type is not overruled by the model
`_label_hints` feeds "value <- label" pairs to the adjudication prompt. A value whose type its label agrees with is never dropped because the model said "form" or "business" (`label_agreed` in `analyse`). Do not remove that filter: a small model will call a name "business" now and then.


## v0.39.0 audit: root causes found on real software-prepared returns

Measured on three real 108-page returns (never committed) and reproduced on the
fictional `benchmark/forms_corpus.py`. Each item has a test in
`tests/test_form_layout_regressions.py`.

- **Stacked values are found by COLUMN, not reading order** (`groups._value_lines_for`).
  The old loop walked every line below a label in page order and `break`ed at the
  first misaligned one - on a row of side-by-side labels that was the LEFT column's
  value, so only the leftmost label on any row ever bound a value. Lines in another
  column are skipped (`continue`), never fatal. Do not turn that back into `break`.
- **`veto_by_label_geometry` compares the SAME PAGE only.** It used to test every
  label on every page; on a long return nearly every x/y is a label somewhere, and
  detections were deleted document-wide.
- **A city value ending in "City"/"Town" is not a label** (`labels._is_place_name`).
  The address-label regex matched "CITY" inside "LAKESIDE CITY" and protected it.
- **Labels are typed by their HEAD NOUN** (match nearest the end): "Spouse's DOB" is
  a DOB, not a PERSON.
- **Short names (2-3 letters) are tracked** - `entities_pass._short_name_ok/_short_form_ok/
  _short_match_ok`. `MIN_PROPAGATION_LENGTH` silently excluded Li/Wu/Ng/Lim/Kim/Ho from
  identity tracking. A short token propagates only when a PERSON field label confirmed
  it, it is written Capitalised or ALL CAPS, is not a state code or form word, and it
  is flagged for review. Do not drop the case guard: lowercase "li"/"ng" in prose is
  not the person.
- **Name control on scanlines** (`name_control_hits`): first 4 letters of a known
  surname, only on code-like lines (>=50% numeric tokens).
- **Form text is recognised by TYPESET STYLE** (`layout_style.py`). A (font, colour)
  is the form's when it carries >=5 WHOLE-LINE labels and is almost never (<=3%) a
  value under a label of another style - and only when the document has a value FONT
  (judged across colours, e.g. Courier). Two earlier criteria failed on a real
  108-page return (one rejected the template font, one made the VALUE font "form");
  the measured numbers are in the docstring - re-measure before changing it.
  Uses: (1) name/org/place PROPOSALS in a form style are vetoed (main pass and second
  pass via `DetectionResult.form_styles`); (2) `groups._value_lines_for` stops a field
  at a line set in a form style, so a label never binds the instruction lines below it.
  Styles are learned from a STRICT pre-pass of the grouping (no column skipping).
- **The document's own vocabulary** (`layout_style.form_vocabulary` + running chrome
  lines): a model-only person/org made only of words this document prints in its form
  typeface (>=3 times) or in a repeated non-name chrome line is dropped, main pass and
  second pass. Never contains a word a rule or field label bound as a value. Name-shaped
  repeated lines are NOT chrome (a person in a fixed header is still a person).
- **A model-only guess no longer exempts a repeated line from the chrome veto**
  (`form_text.detect_form_text`) unless the line itself is name-shaped. Rules, labels,
  joint names and propagation still exempt it - the CLAUDE.md rule against narrowing
  the exemption to labels/groups is kept; only bare NER guesses lost it.
- **A date-only line with birth-plausible years beside an identity block is a DOB**
  (`engine._dates_beside_identity`): machine-readable state pages print values with no
  caption. Flagged for review; recent dates and lines with money are untouched.
- **Redaction removal rectangle is inset 20% vertically** (`redactor.removal_rect`).
  PyMuPDF removes EVERY character whose box intersects the rectangle; full
  ascent-to-descent boxes on a dense form erased the label row above a value. Only the
  removal rect - replacement placement is unchanged, `insert_text(` fallback intact.
- **Pseudonyms never contain a word of any detected value** (`EntityRegistry.document_words`,
  names seeded via `note_original`): a generated city equal to a real value redacted
  elsewhere put that value back into the file.
- **Public bodies' mailing addresses are form text** (`form_text.AGENCY`): the block
  under "Internal Revenue Service" etc. It lives in form_text so every path (gate,
  second pass) honours it.
- **A state alone is not PII** (`engine._drop_bare_states`); a model-only STREET with
  no digit is a public place (`_drop_numberless_model_streets`); honorifics are not
  part of the redacted name (`_trim_honorifics`); placeholders like "Self-Prepared"
  under a name label are not names (`groups.PLACEHOLDER_VALUES`).
- **Phone `(510)555-0142`** (no separator after the bracketed area code) is how tax
  software prints phones; the rule required a separator.
- **Address pseudonyms keep the original's KIND and case** - a city alone gets a city,
  a comma-less "CITY ST ZIP" line gets one, ZIP+4 stays ZIP+4.
- **Verifier fragment checks have a source baseline** (`_token_counts_outside_targets`):
  a word of a redacted value that also occurs as ordinary text outside every box is
  not a fragment. A real leak still exceeds the baseline and fails - a test pins it.

## Presidio must never reach the network, and only proposes personal dates

`presidio_adapter._force_offline_tldextract()` - presidio's EmailRecognizer calls
`tldextract.extract()`, whose default extractor downloads the public-suffix list on
first use. Observed: a runtime request to publicsuffix.org while a document was open.
`_personal_dates_only` holds DATE_TIME proposals to the deterministic DOB rule's
contract (a birth/death/personal-event cue). Presidio is also very slow on long
documents (one transformer pass per LINE): a 108-page return took >45 minutes with
it installed and ~2-4 minutes without. It is optional and not shipped.

## Output-level scoring is the accuracy measure

`benchmark/run_forms_benchmark.py` runs the real CLI and scores the WRITTEN file word
by word against geometric truth (`benchmark/output_scoring.py`). A detection that never
became a redaction, a box that erased a label, and a value missed on page 7 all count.
`--app-root` scores any other checkout for a baseline. Run it before claiming an
accuracy change works; a candidate-text benchmark cannot see collateral damage.

`buildtools/qa_run.py` produces QA outputs for real documents with an independent
verification and writes only sanitized results (no values, no snippets). Its
`_private_mappings` folder (the pseudonym workbook) holds originals - never ship it.

## A line that opens with its own caption is the NEXT field (groups._OWN_LABEL)

Column-aware binding (above) let "- Routing Transit Number:" bind the line below
it, "- Date of Withdrawal:  <date>", as its value; the date satisfied the
digit-type check and the line was typed ROUTING_NUMBER and shape-masked into
scrambled letters. A stacked candidate that starts with "<caption>:" ends the
field. Label detection also ignores a leading bullet/dash now (`labels.BULLET_RE`).
Lesson: every relaxation of the stacking loop needs a matching "this is a new
field" stop; check the real-sample previews, not only the scores.

## v0.40.0: one person, one synthetic identity (owner's phase-2 rules)

Tests: `tests/test_pseudonymization_identity.py` (owner's acceptance tests A-J).

- **Name ROLES are learned before anything is generated** (`plan._seed_name_roles`,
  `NameRegistry.seed_role/seed_full_name`): field labels first ("first name" ->
  given, "last name" -> surname), then full names longest first. Before this the
  FIRST sighting decided, and a first name met alone became a surname ("Espinoza
  Harris"). Never generate a name pseudonym before seeding.
- **Possessives are grammar** (`engine._trim_possessives`, `NameRegistry.pseudonym`):
  "Quell's" became a separate token and the person got a second surname.
- **Given-name aliases propagate, with context validation**
  (`entities_pass._component_context_is_ambiguous`). A lone component followed by an
  unregistered capitalised word ("Corin River Trail", "Smith Barney"), or written in
  lower case on a mixed-case line, is `Candidate.ambiguous`: listed for review and
  NEVER applied automatically (`decisions/manager.py`). The word BEFORE is not used
  (sentences start with capitals). The org-suffix guard looks past the person's other
  name words (`_after_known_components`: "Marcus [Feldman] Manufacturing Inc.").
- **A registered person's name word typed as a place by a model is that person**
  (`engine._retype_known_name_components`).
- **Joint names**: the standalone pattern takes a preceding name word into the first
  person ("Ann Tash & Bo Tash" -> two full names) and refuses place/form words
  (`heuristics._PLACE_WORDS`); in the form's typeface it is a proposal and is vetoed.
- **Filenames keep their structure** (`session.safe_output_name`): only CONFIRMED
  identities are replaced, with the document's own pseudonyms; no suffix is added;
  name-shaped words found only in the filename are listed in `filename_review`, never
  guessed (owner's rule - guessing rewrote words such as "Latest"/"Filed").
- **Mapping workbooks live in a private per-user folder by default**
  (`~/.document-anonymizer/mappings`, 0700; files 0600; `roster.mapping_path_for`),
  never beside the outputs. Remove them by deleting that folder.
- **Replacement text stays red** (owner, phase 2, explicitly) - `plan.RED`. Placement:
  `redactor._insert_at_baseline` writes at the value's own x and baseline, in the
  value span's own font/size (`Line.span_at`), down to 80% size if the next word or
  target on the row is close; otherwise the v0.8.3 boxed logic and its `insert_text(`
  fallback run unchanged.
- **Removal is per glyph** (`redactor.removal_rects`): one rectangle at the centre of
  each of the value's own glyphs (`Target.char_rects`), kept clear of words above and
  below. A single rectangle per value either took a touching label word with it or,
  shrunk further, left part of the value behind (verified FAIL on real returns). Every
  target glyph is always intersected; never trade that away for neighbours.
- **Form style by family**: an oblique/condensed cut of a template font in the template
  colour is form text too (`layout_style.in_form_style`).
- **Shape masking keeps words** (`generator._mask_preserving_shape`): letters are only
  substituted inside tokens that contain digits - the source of scrambled replacements.
- **Only confirmed PII is applied by default**: the QA runner uses the app's own
  decisions (`buildtools/qa_run.py`; `--accept-all` is opt-in) and reports what was held.

## v0.40.0 final-QA fixes (each found on a real return, each mutation-checked)

- **Seed surname labels first; take only the FIRST word under a given-name label**
  (`plan._seed_name_roles`). A dependents "(1) First name" column binds the whole
  "First M Last" line; seeding all of it as given names gave the surname a
  first-name pseudonym everywhere it stood alone, the output filename included.
- **An "If ...," lead-in does not bury a label** (`labels._buried`). Form 1040's
  "If joint return, spouse's first name and middle initial" had no label, so the
  spouse's first name rested on a model guess and the production model missed it.
- **House numbers keep their digit count** (`generator._match_house_number`): no
  "4817" -> "08148".
- **A name-shaped model "street" is retyped, not dropped**
  (`engine._drop_numberless_model_streets`). en_core_web_trf tags some unlabelled
  names beside an address as STREET; dropping them failed test_unicode_names on the
  CI model while the dev model passed - run the suite on trf before claiming green.

## 0.41.0: strict PII-only - ONLY CONFIRMED PII IS PSEUDONYMIZED AUTOMATICALLY (owner's release gate)

Tests: `tests/test_false_positive_regressions.py`; benchmark: `python -m benchmark.run_fp_benchmark`
(must report 0 wrongly changed words). Do not trade this away for recall.

- **Text in the replacement red is a hard protected region** (`protection.PRIOR_REPLACEMENT`,
  `prior_replacement_runs`). An earlier run already replaced it; on real inputs earlier versions had
  put pseudonyms where FORM WORDING was, and re-pseudonymizing them was 1,433 of 1,747 replacements.
  A proposal touching it is rejected before subjects are identified (`drop_prior_replacements`) and
  at the gate - so a synthetic name never enters the registry. A rule match is clipped like any
  other protected text. Manual additions still override.
- **Corroboration gate** (`protection.hold_unconfirmed_proposals`, main pass AND second pass): a
  model/heuristic/pattern proposal is applied only if label-bound, typed by a table column header,
  a name control, propagation of a label-confirmed entity, or made only of a label-confirmed
  person's name words. Otherwise `ambiguous` -> held for review, NEVER deleted.
- **Subjects come only from labels or deterministic rules** (`identify_subjects`); a confident model
  guess no longer qualifies, and held candidates never seed propagation.
- `review_unless_context` (rule YAML): a shape-only match (bare nine digits) is held.
- Organization/employer names are held (`DecisionManager.register`), never replaced unless a person
  decides. "Firm's name"/"Employer's name" are ORG labels (possessive allowed).
- Same-row binding (`groups._value_lines_for` Case C) requires a STYLE CHANGE between label and
  value, a non-label value, >=2 alphanumerics and no symbol-font glyph - each guard is a real FP.
- Strict scoring for real inputs that earlier versions processed: inherited red text is EXCLUDED
  and counted separately; counting it as PII hid exactly the damage the owner saw.

## 0.42.0: ONE fail-closed authorization policy (owner's rule - do not weaken)

Report: `docs/ROOT_CAUSE_AUTHORIZATION.md`. Tests: `tests/test_authorization.py`.
Mutation check: `qa_outputs/tools/mutation_p4.py` (private) - removing any safeguard
below fails tests.

- `app/decisions/authorization.py::assess()` is the ONLY place that decides whether a
  candidate may be transformed without a person. Never re-implement it elsewhere.
  Auto-approval needs: a VERIFIED typed label (`label_confirmed`), OR a specific
  identifier whose OWN line names its type before the value plus a passing own-rule
  validator, OR a reliable occurrence of a label-confirmed entity (propagation
  "same value as an entity", name control, or only a confirmed person's name words).
- Absolute vetoes: `needs_review`, `ambiguous`, UNRESOLVED, untyped, ORG_PRIVATE,
  blackout, own-rule validator failure. PROBABLE vetoes unless the entity rule holds.
- `label_confirmed` (annotate_label_binding) is NOT "has a group_id": `_cover_span`
  attaches group ids to anything on a value line. Only a recognised, typed (not non-PII, not unknown)
  label that expects the type binds. A verified label may clear only a DETECTOR'S doubt
  about its own type/score (`LABEL_RESOLVABLE_DOUBTS`) - never an AI objection,
  validator failure, ambiguity or soft-protection conflict.
- A rule's context list (e.g. "taxpayer") finds values; it does not authorize them.
  "Taxpayer name:" above "Reference 573918204" made an SSN once.
- `DecisionManager.register` is fail-closed; every Decision records `origin`
  (AUTO_APPROVED / REVIEW_REQUIRED / USER_*) and a reason. `set_state` = a person.
- `build_plan` re-assesses every AUTO approval, refuses anything without authorization
  (`plan.refused`), tags `Target.authorized_by` and writes `plan.authorization_log`
  (no text). `apply_plan` raises `UnauthorizedTargetError` for an untagged target.
- Bulk paths (`--accept-all`, `Batch.redact_everything`, "Redact everything") call
  `approve_auto_eligible` only. `apply_to_all`/`apply_to_entity` never approve an
  ambiguous occurrence. An explicit manual "apply to the same" approves its
  evidence-linked full forms (`_entity_variants`).
- `us_zip` and `ssn_plain_unlabelled` are `review_unless_context`; a shape-only loser
  does not create a "detectors disagree" flag (`resolve._absorb`).

## Releases are built ONLY by GitHub Actions (0.42.0)

`RELEASE_GUIDE.md` is the operator guide. `.github/workflows/build-release.yml`:
version check (tag must equal `app/version.py`) -> Linux tests + FP benchmark (zero) ->
Windows (Inno Setup `installer/DocumentAnonymizer.iss`, silent install + installed-app
self-test + uninstall) and macOS arm64 (`installer/macos/sign_and_package.sh`: signs and
notarizes only with ALL six APPLE_* secrets, otherwise an `-UNSIGNED.dmg`; DMG mounted
and the copied app self-tested) -> release job (needs all; checksums verified,
`SHA256SUMS.txt`, `build-manifest.json`, notes; `gh release create`, never overwrites).
- A `--windowed` exe must be run with `Start-Process -Wait -PassThru` in PowerShell, or
  its exit code is never seen.
- Intel macOS is not built: the pinned torch has no macOS x86_64 wheel. Do not advertise it.
- Ordinary pushes do not build. `workflow_dispatch` needs the workflow on the default
  branch to appear in the UI; a tag push runs the workflow file of the tagged commit.
- Icons are generated in `build.py` via `make_icon.py` (PyMuPDF rasterizes the SVG,
  Pillow writes .ico/.icns); generated files are git-ignored.

## A Qt signal carrying byte counts must be Signal(object), never Signal(int) (0.42.1)

A Qt `int` is 32-bit signed. `_DownloadWorker.progress` was `Signal(int, int)`;
the 7B model is 4.68 GB, so every emit overflowed. PySide6 does NOT raise: it
truncates the value and leaves an OverflowError SET in the emitting thread
(reproduced on PySide6 6.9.1), an interpreter state that can end in a fatal
error. Real report: macOS crash, "Crashed Thread: _DownloadWorker ... abort()
called". The CI `--self-test` never runs the picker, so it could not catch it;
`tests/test_llm_picker.py` now emits a >2 GiB count through the real worker
(mutation-checked). Not confirmed against the user's full backtrace - the
overflow is a reproduced defect on the crashing thread's only work, not proof
it was the sole cause. Info.plist now carries the version (`build._stamp_bundle_version`).

## GLiNER's "job title" guess on a labelled name is a detector doubt (0.42.2)

Full suite on the CI stack (trf + GLiNER) failed one case: "Dependent: Duong Thi
Hong" (Vietnamese) - label-confirmed PERSON, but `_veto` flagged it because GLiNER
called it an occupation, and that flag was not label-resolvable, so it was held.
The same test had failed earlier with GLiNER saying "address" - the model's guess
for this name varies between runs/installs, so fix the CLASS, not one wording.
`authorization._occupation_doubt_resolvable` lets a verified PERSON label clear it
only for a name-shaped value with no `OCCUPATION_WORDS` token ("Full-time Student"
passes looks_like_person, which is why the word list exists). It never clears it
together with any other doubt (an AI objection stays). Tests in
test_authorization.py build the disagreement by hand; mutation-checked both ways.
Local CI-stack run: 810 passed, 9 skipped, 1 xfailed; FP benchmark 0 of 444.

## Comb fields: one digit per box must be read as ONE value (0.42.3)

Found by running the app on the official 2025 Form 1040 (filled and flattened):
PyMuPDF reports each boxed digit as its OWN one-character line (or, in other PDFs,
one line "5 1 2 4 8 7 3 9 1" with spaces). No rule matched; 7 of 9 SSN digits and
the whole routing/account numbers survived - and the verifier said EXPORT VERIFIED
because it read the output with the same plain get_text().
- `provider._merge_comb_runs` (separate lines) and `_close_comb_spacing` (one line)
  rejoin >= COMB_MIN_RUN DIGITS on one baseline, same font/size, pitch 0.6-2.2x the
  font size and EVEN within 8%. Text stays 1:1 with glyphs (only whitespace is
  dropped, with its offset). Digits only - never glue spaced letters.
- 8%, not 25%: 1040 dependent SSN columns are 11.8 pt apart inside a field and
  13.6 pt at the column break (15%); 25% merged two dependents into 18 digits.
- `verifier` appends `comb_values_text(out)` to the text it checks. Never verify a
  saved file with plain get_text() alone.
Tests: test_regression.py (boxed SSN replaced end to end, side-by-side fields,
measured 1040 column break, no merge of short/uneven runs, verifier catches a
surviving boxed SSN); each half mutation-checked.
Open on the 1040 (held, readable, safe): dependent columns 2-4 (the row caption
binds only the first column), PTIN typed MRN and held, ZIP held as PROBABLE.

## 0.42.4: what the official 1040 and W-2 exposed (demo/f1040, demo/w2, tests/test_irs_forms.py)

- **Captions are typed by the head noun across BOTH lists** (`labels._financial_head_end`):
  "3 Social security wages" / "5 Medicare wages and tips" were SSN / MEDICARE_ID labels, the
  identity-field waiver lifted the money protection and W-2 AMOUNTS WERE REPLACED. Only the
  financial terms take part (structural "box" in "If you have a P.O. box, see instructions"
  must not turn an address caption non-PII); whole words only ("pay" in "payer"). The old
  dominance rule still wins unless the identity term ends LATER ("Federal tax ID" = EIN).
- **Row captions bind every cell of their row** (`groups._row_continuation`): 1040
  "(1) First name | dep 1 | dep 2 ..." bound only dependent 1. Same style as the first cell,
  no label/form text between, gap <= ROW_CELL_MAX_GAP.
- A value CENTRED under its caption binds (ZIP/State); a caption printed UNDER its box binds
  the lines above as a fallback (`_values_above_caption`, W-2 box f).
- Never a value: a box caption "15  State" (`_BOX_CAPTION`), text in the label's own font
  family AND colour (`_same_template`, "For Official Use Only"), a vertical watermark (Case C
  height guard). Each was found binding on the W-2.
- **Separate-line header rows** (each header its own Line) type table columns, but may only
  CONFIRM an agreeing type within 8 rows, never retype: on 1040-style pages side-by-side field
  captions look identical, and retyping by them changed SSNs, addresses and an amount (caught
  by the forms benchmark: recall fell to 0.72 before this guard). Column evidence weighs 0.6.
- Authorization (`assess`): an address made only of label-confirmed address words (+ state
  codes, >= 2 confirmed) is authorized; a confirmed person's name settles a DETECTOR doubt
  (never an AI objection); a name control's own flag is not doubt.
- `_drop_impossible_model_values`: GLiNER-only postal codes under 4 chars, usernames with
  spaces - only when NO other source backs the span (an AI finding merged in keeps it).
- `_retype_known_name_components` also retypes a multi-word span made only of a confirmed
  person's name words (macOS CI: the arm64 model typed "Torvin Quell's account" ORG).
- Forms benchmark (benchmark/run_forms_benchmark.py, GLiNER on): R 0.845 -> 0.991, P 1.000.
  When comparing against an old checkout with --app-root, copy resources/models/gliner-pii
  into it FIRST - without it the baseline silently runs without GLiNER.

## 0.42.5: owner's rules - amounts never auto, one pseudonym per value, firms are PII

- **`authorization.is_amount_shaped` is an ABSOLUTE veto in `assess()`** (before every
  other rule, after MANUAL): an amount-shaped value is never transformed without a person,
  whatever label or model typed it. `deterministic.financial_tokens` also counts BARE
  amounts (`BARE_AMOUNT_RE`), so the verifier sees a changed W-2 box.
- **Addresses are composed per component** (`app/pseudonymization/address.py`,
  `EntityRegistry._address_composer`): street, unit number, city, ZIP each mapped once per
  document; the STATE is never changed; composed every time so each occurrence keeps its
  case. A user edit still wins. Before: "Cupertino" and "Cupertino, CA 95014" got two
  cities, and a state inside a city line was changed.
- **ORG_PRIVATE is no longer an absolute veto** (owner reversed 0.41.0): label-confirmed
  firm/employer names are replaced; model-only companies still wait (corroboration gate).
  "Employer's/Payer's/Firm's name, address, and ZIP code" expects ORG first
  (`_type_organisation_group_values`).
- **A model guess never hides a confirmed entity** (CI #135, macOS): `propagate` is no longer
  blocked by a MODEL candidate of another type, and `resolve._rank` puts a "same value as an
  entity" occurrence above model guesses. Reproduced by injecting the guess (test).
- Short-name caution settled only for a value in its OWN field or the name control; a
  confirmed name settles a detector doubt only for a full name or a titled surname
  ("Mr. X"). "Smith & Wesson" beside a confirmed John Smith stays held - a test pins it.
- `_values_above_caption`: name/address/company captions only, within 80 pt, no caption in
  between (the empty W-2 copy bound the control number as an SSN and "22222" as an EIN).
- Verifier baseline (`_OutsideCounts`) counts with the check's own whole-token rule and is
  ALWAYS truthy - an empty dict subclass made `outside or {}` drop the baseline silently.
- Open: the W-2 control number (centred far from its caption) is not detected.

## 0.42.6: lone names replaced everywhere; W-2 box d (owner's rules)

- **A label-confirmed person's lone first name or surname is that person in prose too**
  (`authorization._unmistakably_the_person(c, confirmed_words)`): "Dear Ines,", "Quell
  agreed", "the Okonkwo family". It settles a detector's doubt and the short-name caution
  wherever it stands. The ONLY exception is `_joined_to_another_entity`: joined by "&",
  "+" or "and" to a capitalised word that is not one of the person's own names ("Smith &
  Wesson", "Wesson & Smith LLP"), or followed by a company word ("Smith Holdings LLC").
  Those stay held; `ambiguous` (an unregistered capitalised word right after, lower case on
  a mixed-case line) still vetoes as before. Supersedes the 0.42.5 "lone surname in prose
  waits" rule.
- **A value centred in a wide box binds to its short caption** (`groups._centred_in_box`):
  W-2 "d Control number" ends at x=99, its value starts at x=163. Starts within
  `BOX_CENTRE_MAX_OFFSET` (80 pt) right of the caption, another style AND font family than
  the caption (`_same_template` - template text in the caption's family is form text), alone
  on its row inside the column, and no other caption on the caption's row above it (that one
  owns it). Checked at the column filter too: the "another column" skip ran first and hid it.
- `^d\s+control (number|no|#)` (W-2 box d, box letter REQUIRED) is an EMPLOYEE_ID label.
  A bare "Control number" above an e-file code line is software output, not PII - the
  unanchored pattern made 7 false positives in the FP benchmark. Never drop the anchor.
- `_retype_known_name_components` also retypes a lone confirmed name word that PROPAGATION
  carried over with a model's wrong type (COVERAGE, no label evidence): GLiNER called the
  spouse's first name "employer name" once and every later "Ines" became an ORG, held as
  "detectors disagree" (forms benchmark return_b, the last missed word). A label-confirmed
  company is never retyped.

## 0.42.7: never edit a signed macOS bundle without re-sealing it

`build._stamp_bundle_version` (0.42.1) edited Info.plist AFTER PyInstaller ad-hoc
signed the .app. The signature covers Info.plist, so it broke, and macOS calls a
downloaded app with a broken signature "damaged and can't be opened" - no Open
Anyway, no right-click. 0.42.1-0.42.6 all shipped like that; CI never saw it because
its copy carries no quarantine flag and only the SIGNED path ran `codesign --verify`.
`build._reseal_bundle_signature` re-applies the ad-hoc signature and verifies it (the
build fails otherwise), and the DMG step verifies every copied app. This is not a
Developer ID signature: the DMG stays -UNSIGNED and Gatekeeper still asks once
(System Settings > Privacy & Security > Open Anyway). Any future edit inside the
.app after PyInstaller must be followed by the reseal.

## 0.43.0: Settings, Fast mode, Check leftovers, Skip covers the re-check

- **`app/settings.py` typed preferences**: `fast_mode()`, `careful_mode()`,
  `output_folder()`. An environment variable, when set, wins (DOCANON_FAST,
  DOCANON_CONSERVATIVE, DOCANON_SECOND_PASS, DOCANON_LLM); otherwise the saved
  choice. `engine.conservative_mode()` reads the setting - the window no longer
  writes os.environ (an env var it set would have overridden the saved choice).
- **Fast mode = skip the AI review and the second pass, nothing else.** Measured
  before offering it: forms (233/233), FP (0 of 440) and golden (0 of 18) benchmarks
  identical with DOCANON_SECOND_PASS=0 - second-pass findings only join the review
  list. Do not let Fast mode skip any layer that decides what is redacted. Batching
  spaCy (nlp.pipe) was measured too: no gain (8.6 s vs 8.9 s), not done.
- **`Session.find_leftovers()`** (Check leftovers, also auto-run on entering final
  review): every value that will be changed and each PERSON name part, searched
  with the same rules as Find (`_hits` over one `_search_index()` - folded once, so
  hundreds of values take milliseconds); reports occurrences that are `undetected`
  or `kept` (held/kept), never `protected` form text, never amount-shaped values.
  `search_occurrences` uses the same `_hits` - one implementation.
- **Same digits as a label-confirmed identifier is that identifier**
  (`authorization._same_confirmed_identifier`, "id:" + digits in
  `confirmed_name_words`, >= 6 digits): settles only a DETECTOR's doubt (GLiNER
  "zip code" on a bare SSN), never an AI objection or a failed validator.
- **`auditor.reset_model()`** after a model switch: `_auditor()` is lru_cached per
  process. Never call it while an analysis may be using the model - the Settings
  window disables Change AI model while `_analysing_name` is set, and deleting
  unused models never resets the loaded one.
- **Skip**: the button shows when the AI review OR the second pass is on ("Skip re-
  check"); `session.analyse` does not start the second pass once a stop was
  requested, and says so in the warnings. tests/conftest.py resets the process-wide
  stop flag around every test.
- **macOS menu**: a key bound to both a QShortcut and a menu QAction is ambiguous
  and fires neither - on darwin the Add files/Add folder/Settings keys live on the
  File-menu actions only; Settings has the Preferences role (moved to the app menu).
- **Self-test loads the bundled llama.cpp** (`llama_backend_init`) - a broken engine
  fails the frozen build instead of the AI review silently turning itself off.
  Still NOT tested in CI: loading a real model in the frozen app (no model ships).
- QGroupBox stylesheet padding is not counted when Qt sizes the box: spacing lives
  in the layout (`settings_dialog._box`), and non-wrapping hint labels are pinned to
  their size hint on show - otherwise explanation lines were clipped.

## 0.44.0: sideways pages and apply-to-all occurrences

- **A page whose text runs sideways is read in an UPRIGHT frame** (`app/document/frame.py`).
  Tax software prints landscape forms (4562, Sch E continuation) rotated 90 degrees on a
  portrait page; PyMuPDF reports every line running vertically, so no label was "left of"
  or "above" anything and nothing bound. When >= 60% of a page's characters run in one
  non-horizontal direction, `provider._build_page` converts every bbox/origin into the
  frame (`Page.frame`). Detection is unchanged. Geometry goes back to PDF coordinates
  ONLY where the real PDF is touched: the redactor (`plan.pdf_rect`, removal rects,
  blackout), `_insert_rotated` (writes at the original angle, `insert_text(rotate=...)`),
  the verifier's geometric checks, and the window's overlays (`DocumentTab._pdf_rect`).
  Any new code that draws on, or measures, the real page must map through the frame.
- **Every occurrence of a label-confirmed value is that value**
  (`engine._unify_with_confirmed_values`, `_propagate_confirmed_values`): a city, firm,
  ZIP or account confirmed by its label on one page was held or missed on pages where it
  appears without one, and when applied got a DIFFERENT pseudonym (another type, another
  registry key). Occurrences take the confirmed type and are authorized
  (`authorization`: "same value as a label-confirmed value") only when every hold reason
  is one confirmation settles (`_SETTLED_BY_CONFIRMED_VALUE`) - never an AI objection,
  context ambiguity or a failed validator. New occurrences pass the CandidateGate.
  Guards: form words, months, state codes, lower case in mixed-case prose, short names
  (`_short_match_ok`), org suffix after a person, "Smith & Wesson".
- **A household name sharing a confirmed person's word** ("<child> <confirmed surname>",
  2-4 name-shaped words, no form word) is a person (`_shares_confirmed_name`).
- Labels added: "Identifying number" (SSN/EIN/TIN), "Business code"/"Enter code from
  instructions" (ACCOUNT_ID), "Principal business or profession", "Trade or business",
  "Business or activity to which this form relates", "Name of activity" (ORG_PRIVATE,
  owner's rule: the business a return is about identifies its owner).
- A multi-identifier caption (SSN/EIN/TIN/ITIN) lists ALTERNATIVES: `groups.analyse_coverage`
  counts the field complete when any one is found (it flagged "expected EIN" on an SSN).
- Apply-to-all never overrides a deliberate hold: `_propagate_confirmed_values` skips any
  occurrence overlapping an `ambiguous` candidate and runs `_component_context_is_ambiguous`
  on a lone name word; `_shares_confirmed_name` needs the confirmed word LAST (the shared
  surname) and no unknown capitalised word after it ("Quell Harrowgate Partners").

## 0.44.1: the AI review never holds back or removes what the app is sure of (owner's rule)

Reported on a Mac (AI review on): fewer automatic redactions than Windows, values
missed on other pages, Skip did not help. Cause: `apply_ai_objections` ran right after
each AI phase, BEFORE label confirmation and apply-to-all; it flagged label-confirmed
values (needs_review - an absolute authorization veto, and it removed them from the
unify/propagate "confirmed" sets, so their other pages were missed) and DROPPED every
non-"strong" candidate, confident NER included. `check_types` flagged sure values too.
- Objections are now collected (`ai_objections`) and applied by
  `engine._apply_deferred_ai_objections` AFTER annotate_label_binding, the corroboration
  hold, unify and propagate. `apply_ai_objections(..., is_sure=)`: a candidate
  `authorization.assess` would auto-approve gets an evidence note only.
- `check_types` never asks about (or flags) an assess-eligible candidate.
- Test: `tests/test_ai_never_holds_sure_pii.py` - a model that objects to everything,
  with and without Skip part-way, must leave the automatic redactions identical to the
  AI-off run. Mutation-checked: without the fix it held the fictional SSNs, names,
  street and ZIP. Never let an AI result veto an assess-eligible candidate again.

## 0.44.2: apply-to-all and consistency, measured on the real returns (counts only)

Checker: a script that runs a document through the real session with the AI review
off and on, and reports one-replacement-per-value (case-insensitive), find_leftovers,
originals surviving in the saved file, and AI-on vs AI-off automatic redactions. Real
inputs are reported masked (hashes and shapes), never values.
- `registry.pseudonym_for`: a cached PERSON pseudonym follows THIS occurrence's case
  (`_case_like`) - "Lin" got the ALL-CAPS replacement of an earlier "LIN".
- `engine._unify_with_confirmed_values`: (a) a value confirmed as PERSON and also as a
  digit-only type (SSN, DOB... `_DIGIT_TYPES`) or a place/company is PERSON everywhere
  when it has no digit, no street/place word and no org suffix (`retype_to_person` -
  wrong-caption bindings gave one name three pseudonyms, one of them digits, and with
  several confirmed types apply-to-all skipped the value entirely); (b) a lone confirmed
  name WORD is that person (`NAME_WORD_EVIDENCE`, English/form-word guard `_common_word`,
  short-name case guard, ambiguous context excluded); (c) a value typed place/company by
  a model or carried-over type that is made of confirmed name words or a household name
  is retyped PERSON. "sits on static boilerplate text" is settled by a confirmed value.
- `_propagate_confirmed_values`: confirmed person name words on name-only lines (<= 4
  tokens, all alphabetic, no common word) - the surname alone in a page header.
- `_drop_form_text_ai_findings`: AI audit suggestions in a FORM style or shaped like a
  line number are dropped (the 1.5B model suggested 34 such items on demo/joint_tw).
- `app/main.py --self-test` anonymizes a generated fictional 2-page return inside the
  frozen app (`_self_test_document`) - CI runs it on the app copied out of the DMG.
- CI's "Install the LLM runtime" tries the known-good `llama-cpp-python==0.3.16` FIRST and
  must START the engine (`llama_backend_init`) before accepting a version: a new release
  installed cleanly on the Windows runner and crashed on start (0xe06d7363), failing the
  0.44.2 build. The open-ended `>=0.3.16` is the last resort, not the first try.


## 0.44.3: Skip never waits for the model (auditor._chat)

Report (Mac, Largest 7B model): after Skip the window sat on "Stopping the AI review"
with both panes unchanged. Not reproducible on this Linux CPU sandbox with the real
7B model (abort landed in ~1 s, 36 targets, panes differ) - the abort callback is
only guaranteed for CPU computation, and llama.cpp can hand prompt reading to Metal on
Apple silicon even with n_gpu_layers=0. Root cause addressed, not the Mac-specific
mechanism: Skip depended on the model noticing it. `_chat` now runs each call on its
own daemon thread and waits for EITHER the answer OR the stop flag; on Skip it raises
AnalysisStopped at once and the abandoned call finishes (aborted or not) in the
background holding `_MODEL_LOCK`, so the next call never runs alongside it.
`reset_model` closes a model only if it can take that lock without waiting.
Tests (`tests/test_ai_never_holds_sure_pii.py`, a "deaf" model that ignores the
abort): Skip returns in < 3 s, the whole analysis keeps every automatic redaction,
and a later call waits for the abandoned one. Mutation-checked: the old `_chat` fails
both Skip tests. Never call `create_chat_completion` anywhere but `_chat`.


## 0.45.0: Ask for a change (app/assistant/, app/ui/assistant_panel.py)

Owner's request: chat-style changes after output ("change all X to John Doe",
"blackout this", "remove the anonymization on page N", "anonymize all PII on page N",
"re-check", "page N has non-PII redacted, fix it"), consistent and applied to every
instance unless the request names pages.
- `commands.parse` is DETERMINISTIC (rules, case-insensitive, offline). Only a request
  no rule understands goes to `llm_intent.model_interpreter` (the downloaded model,
  grammar-constrained JSON, `_chat(stoppable=False)`), which may only produce one of the
  same Commands. `command_from_json` refuses a value or replacement the person did not
  write, and takes PAGES ONLY FROM THE REQUEST via `_parse_pages` - the real 1.5B model
  added "page 1, only" to a request naming no page. Never let the model decide pages.
- Nothing is applied without a `Proposal` shown first (summary, details, warning);
  `Assistant._run` snapshots candidates, decisions, reviewed set and the registry, so
  one request = one undo, and a failure mid-apply rolls back.
- It uses the review operations (add_manual_text-style candidates, apply_to_entity,
  set_state) - no second transformation path. Page-limited changes PIN the current
  replacement of the same value on other pages (build_plan writes an override into the
  registry, which would otherwise carry the new text everywhere).
- A request naming pages is the person's newest word there: it covers their earlier
  keeps on those pages; without pages, USER_KEPT stands.
- fix_non_pii never touches MANUAL or USER_* decisions; it restores applied values that
  are protected form text, in the form typeface, amounts, line numbers, only form words,
  or model-only with no label.
- The Skip button never aborts the chat's own model call: the abort callback fires only
  while `_abortable` is set (stoppable calls).
- Results screen: `batch.rewrite_item` writes the same output again via session.process
  (export check included) and refreshes the changes workbook.
- Self-test applies a chat change inside the frozen app and re-verifies.
Tests: tests/test_assistant.py (parsing, every action on a fictional 2-page return, undo,
written file, model validation), 2 GUI tests in test_gui_smoke.py.


## 0.45.1: light/dark mode and motion (app/ui/theme.py, app/ui/motion.py)

- theme.py holds two PALETTES; `set_mode()` rewrites the module-global tokens (BG, TEXT,
  ACCENT ... TYPE_COLORS) and rebuilds STYLESHEET. Widgets must read `theme.X` when they
  style/paint (never copy a token at import), or a switch will not reach them.
  `MainWindow._restyle` re-applies the sheet, the status pill and every tab's cards.
  Saved as settings "theme"; unset = the system's scheme (Qt 6.5+), else dark.
  The page canvas highlight colours (HL_*) and the PDF's red replacement text are the same
  in both modes - the page is white paper either way, and red is a verified signal.
- motion.py: `crossfade` (snapshot overlay faded out - needs nothing from the children and
  leaves no effect on them), `reveal` (maximumHeight), `glow` (drop shadow; never replaces
  an existing graphics effect). All registered and stopped by `stop_all_animations`.
  Stack changes go through `MainWindow._show_page`.
- DetectionCard has NO fixed minimum height: an explicit minimum overrides the size hint
  and squeezed cards until their buttons were clipped.
- The chat (assistant_panel.py) is ONE header bar (QPushButton#ChatHeader, click to
  minimise/open, saved as settings "chat_collapsed") + a borderless bubble transcript +
  ONE QLineEdit. The owner read the old bordered transcript with grey intro text as a
  second input field; a test pins "exactly one QLineEdit, transcript read-only".

## 0.46.0: speed without changing a decision; statements and letters

Speed (measured on the CI stack, 4 cores; decisions compared value by value against
the previous version - identical on 3 real 108-page returns and 8 synthetic files):
- `textnorm.fold_with_map` / `_fold_char` are memoised (the map is a TUPLE so a caller
  cannot corrupt the cached answer). Rules-only analysis of a 117-page file: 30 s -> 12 s.
- `ner._entities` caches spaCy's answer per (pipeline object, block text), weakly keyed
  on the pipeline so a test's stand-in never shares the real model's answers.
  `GlinerDetector.predict` caches per (words, labels, threshold, width). Both models are
  pure functions of their input; the second pass re-reads every unchanged block.
  Real 108-page returns: ~215 s -> ~122 s. Still the cost: spaCy trf (~70%), GLiNER.
- `nlp.pipe` batching was re-measured on 400 real blocks: identical entities, no gain
  (19.7 s vs 18.4 s at bs=8, slower at 32). Not used. Do not quantize either model: it
  changes outputs.
- When timing against an old checkout, use a FRESH process per file: the caches make a
  later file in the same process look faster than it is.

Accuracy (benchmark/statements_corpus.py, tests/test_statements.py; 23 -> 68 of 73
identity words, 0 non-PII changed):
- `detection/mailing_block.py`: a person's mailing block (1-3 person-only lines, then
  1-2 lines fully matched by street/po_box, then a line fully matched by
  city_state_zip, one left edge, normal spacing) sets `label_confirmed` with evidence,
  and settles DETECTOR doubts only. A block whose first line is not a person (company
  words, no PERSON candidate) confirms NOTHING - institution addresses are public. Runs
  right after `annotate_label_binding`, before the hold. Never relax the "person line"
  or "deterministic address lines" requirement.
- `groups._row_value_max_gap`: a caption ending in its own colon binds the nearest
  same-row value up to 160 pt away (80 pt otherwise) - statement layout.
- Captions: participant, account holder, joint/co-owner (a bare "Owner" stays
  unrecognised - "Owner's equity" is a balance-sheet line); member/client/customer
  number -> ACCOUNT_ID.
- `_trim_honorifics` also drops salutations (Dear/Hi/Hello/Attn) and splits "X and Y" /
  "X & Y" PERSON spans into two candidates; it runs on second-pass findings too
  (session.run_second_pass). ENGLISH_FUNCTION_WORDS has the salutations, or widening
  grows the span back over "Dear".
- `labels._header_row_cells`: a one-line table header whose every 2+-space cell is a
  recognised caption becomes one label per cell; `_type_from_table_columns` counts
  non-PII captions as cell separators, and `_person_cells_under_headers` creates PERSON
  candidates for name-shaped cells under a PERSON column (single-line headers only,
  never `confirm_only` side-by-side form captions). Golden benchmark: 1 -> 0 of 18 docs
  with a miss.
- Still held by design: a company under a bare "Company:" (issuer or employer -
  ambiguous), an uncaptioned signature name.
