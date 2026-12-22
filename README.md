# Document Anonymizer

Offline PII detection, pseudonymization, permanent redaction and independent
verification for native-text PDFs. Core detection runs entirely locally: no
cloud, no API calls, no telemetry. The one exception, by design: on first
launch the app asks you to choose and download a local LLM model (see
"What ships in an installer" below) - after that one-time download, it too
runs entirely offline, same as everything else.

Built for de-identifying client documents before they are shared with an AI
tool or an outside vendor.

---

## Status

**0.42.0**: fail-closed authorization. One policy (`app/decisions/authorization.py`)
decides what may be pseudonymized without a person; everything uncertain is listed for
review and left readable until you press Redact, Keep or Edit, and the check is repeated
at the transformation boundary. Installers are built only by GitHub Actions - see
[RELEASE_GUIDE.md](RELEASE_GUIDE.md).

**0.41.0**: strict PII-only - only confirmed PII is pseudonymized automatically. A model or
pattern guess is applied only when a field label, a table column header or a label-confirmed person
backs it up; anything else is listed for review and left readable. Text this app already replaced
(in its replacement red) is never re-replaced. Organization and employer names are kept unless you
choose to replace them. `python -m benchmark.run_fp_benchmark` measures false positives.

**0.40.0**: one person, one synthetic identity. Name roles (given/surname) are learned
from labels and full names before any pseudonym is generated; lone first names and
surnames are replaced consistently when their context confirms them and held for review
when it does not; joint filers stay separate people in order; possessives and titles are
kept. Replacements stay red, written on the original baseline in the value's own font and
size; removal is per glyph so labels beside a value survive. Output filenames keep their
structure with only confirmed names replaced (no suffix). Mapping workbooks are written to
a private per-user folder (`~/.document-anonymizer/mappings`, owner-only); delete that
folder to remove them.

**0.39.0**: accuracy audit against real, software-prepared multi-page tax returns.
Form fields are now bound by column (every box on a row, not only the leftmost);
form text is recognised by its typeset style; short (2-3 letter) surnames, scanline
name controls, unlabelled birth dates and `(510)555-0142` phones are found; the
cross-page label veto compares the same page only; redaction no longer erases the
line above a value; IRS/agency mailing addresses, states alone, placeholders such as
"Self-Prepared" and form headings are left alone; Presidio can no longer reach the
network. Accuracy is now measured on the WRITTEN file
(`python -m benchmark.run_forms_benchmark`, see "Accuracy measurement" below).

**0.38.2** (includes 0.38.0): the local model is told which form label each value sits under. **0.38.0** adds protected regions with a unified candidate gate, the local model as a real proposal layer, identity-level Apply to All with a document-wide rescan, script-independent name matching, and a golden-corpus benchmark (`python benchmark/golden.py`). See IMPLEMENTATION_STATUS.md for what is tested and what is not.

**v0.1.0 — working engine, minimal GUI, release pipeline in place.**

What is implemented and covered by tests:

| Area | State |
|---|---|
| Native-text PDF extraction with character-level geometry | done |
| Scanned / image-only page detection (`OCR REQUIRED`) | done |
| Deterministic rule detection (30 rules, external YAML) | done |
| Local spaCy NER | done |
| GLiNER label-conditioned PII model (ONNX, offline) | done |
| Partial values widened to the whole value | done |
| Joint / compound name fields ("JP & ML") split per person | done |
| Subject identification and document-wide propagation | done |
| AI review | **user-chosen model, downloaded on first launch.** Reviews every page: finds what the other layers missed (redacted AND flagged for review - Keep to undo), checks each redaction, and flags a name/company/place whose type looks wrong (flag only). It never holds back or removes a value the app is sure of: automatic redactions are the same with the AI review on, off or skipped (0.44.1). Slow on slow machines: the AI review checkbox (saved) turns it off, Skip AI review stops it at once - even in the middle of a page - and keeps what it already found, and the progress line shows an estimate. DOCANON_LLM_BUDGET_SECONDS adds a time cap (none by default) |

| Settings window (Ctrl+, / Cmd+,): Change AI model, Fast mode, AI review, Careful mode, output folder - saved between sessions | done (0.43.0) |
| Fast mode: skip the AI review and the re-check (same automatic redactions, fewer review suggestions) | done (0.43.0) |
| Check leftovers: every occurrence of a value being changed that is still readable, incl. name parts; auto-run in final review | done (0.43.0) |
| Sideways (rotated) pages read upright; replacements written in the page's own direction | done (0.44.0) |
| Apply to all occurrences: a caption-confirmed value replaced on every page, one pseudonym | done (0.44.0) |
| Skip: ends the AI review and the re-check of the current document, keeps what was found | done |
| Ask for a change: plain-language requests in review, final review and after the file is written ("change all X to John Doe", "black out all SSNs", "remove the anonymization on page 5", "page 4 has non-PII redacted, fix it", "re-check", "undo"); shown before applied, every occurrence unless pages are named, the downloaded AI model only translates unusual wording | done (0.45.0) |
| Light / dark mode toggle (saved; follows the system until chosen) and smooth cross-fade / slide transitions | done (0.45.1) |
| Long files: model answers reused for repeated text (same decisions, ~1.8x faster on 108-page returns) | done (0.46.0) |
| Statements and letters: mailing blocks, same-row captions, plain-text table headers | done (0.46.0) |
| Client roster + pseudonym mapping workbook | done |
| DOB, citizenship, birthplace, gender categories | done |
| Name titles and suffixes (Jr, III, Dr) | done |
| Measurement harness (precision/recall) | **not started** |
| Progress reporting in the UI | **not started** |
| Metadata / annotations / attachments / bookmarks stripped | done |
| Network-blocked test proving offline operation | done |
| Batch: tabs, approve/dismiss, queue, cancel | done |
| Custom input files or folder, custom output folder | done |
| Completion view: what changed + redacted preview | done |
| Application icon | done |
| Automatic re-scan of the transformed output, merged into one review list | done |
| Manual review: search, pseudonymize or black out | done |
| Manual review: drag to draw a blackout area | done |
| Page-level context windows for the model | done |
| Lookalike character normalization | done |
| Table column typing from header rows | done |
| Form text protection: headers, footers, instructions, headings | done |
| Type-or-skip: never replace a value nothing could identify | done |
| Careful mode: high-confidence detections only | done |
| Final review stage with dismissable changes | done |
| Final review sidebar: every item, still editable | done |
| Final review mandatory before Process | done |
| Propagation exempt from repeated-position form-text veto | done |
| Standalone joint-name detection, independent of labels | done |
| Final safety pass: labels never exposed by widening/propagation | done |
| Careful mode keeps label-confirmed (GROUP) evidence | done |
| Address spelling variants share one pseudonym | done |
| Presidio proposal layer with label-context boosting (optional) | done |
| Evidence-based adjudication (confirmed/probable/unresolved, per-type thresholds) | done |
| PII type coverage matrix, generated and CI-checkable | done (47/47 types) |
| Precision/recall benchmark harness with golden fixture corpus | done |
| Presidio paragraph-context pass for unlabelled prose blocks | done |
| Font weight/slant (bold/italic) and baseline preserved on replacement | done |
| Geometric (bounding-box) label exclusion, independent of Line objects | done |
| Boilerplate vocabulary: voucher/cut-line fragments | done |
| Tax-form lexicon veto (IRA/rollover/etc.) for name-shape matching | done |
| Cascade search closes the gap in retype-and-apply-to-all | done |
| Union-find entity graph: co-occurring fields share a reviewed mark | done |
| PIILeakError: exception wrapper around the existing leak sweep | done |
| Deterministic rules match regardless of case (opt-out per rule) | done |
| City/state address matches without a comma (condensed mailing blocks) | done |
| Model proposes, detectors confirm and type | done |
| Token-level name mapping: one person, one identity, any format | done |
| Joint names share a surname by construction | done |
| Identifiers matched in any format, keyed by digits | done |
| Replacement plausibility checks before writing | done |
| OCR for scanned pages | **not started** |
| Per-type confidence thresholds | **not started** |
| Field-label detection and label protection | done |
| Stacked and compound logical field groups | done |
| Coverage / completeness analysis | done |
| Overlap and conflict resolution | done |
| Stable pseudonyms, entity registry | done |
| Decision manager: accept / skip / edit / apply-to-all / undo | done |
| Single transformation plan shared by preview and export | done |
| True permanent redaction + real red replacement text | done |
| Independent verification of the saved file (12 checks) | done |
| Dual-pane GUI, highlight overlays, card review, keyboard flow | done |
| Batch / multi-document processing | **not started** |
| OCR | **out of scope for V1, by design** |
| Code signing and notarization | **not configured** — see Limitations |

---

## What ships in an installer

The Qt runtime, PyMuPDF, spaCy and its model, ONNX Runtime, the GLiNER weights
(46 MB), and the llama.cpp inference engine. A machine receiving the installer
needs no Python and no spaCy/GLiNER models, ever.

No LLM model weights ship in the installer at all - after a real GitHub
Releases 2 GB-per-asset limit made bundling any model a recurring, build-
breaking constraint, the model moved out of the build entirely. Instead, on
first launch the app requires choosing one from a catalog (four sizes,
0.5B-7B) and downloading it - this is the one place this app needs a network
connection. After that one-time download, it runs fully offline like
everything else. `buildtools/verify_bundle.py` checks the produced bundle
for everything that IS still supposed to be there and fails the build if
anything large is missing.

## Requirements

Git, and **Python 3.11 or 3.12**. The pinned spaCy and PySide6 publish no wheels
for 3.13+, so pip would try to compile them from source. `PUBLISH.bat` prefers a
supported interpreter automatically and offers to install one via `winget` if
none is present.

Publishing works on any Python. Only the local test run needs 3.11/3.12, and
skipping it costs nothing — GitHub runs the same suite on Linux, Windows and
macOS and refuses to build an installer unless it passes.

## Install for development

```bash
python -m pip install -r requirements-dev.txt
python buildtools/fetch_models.py   # ~50 MB, once (GLiNER only)
# Optional: the local LLM audit engine. The app itself never bundles a
# model anymore - on first launch it asks the user to pick and download
# one from a catalog (app/ui/model_picker.py). This install is only the
# inference engine the app needs to actually run whichever model gets
# chosen; skip it and the rest of detection still runs normally.
python -m pip install -r requirements-llm.txt \
  --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
python -m pip install https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
```

The spaCy model is installed from a pinned wheel URL and bundled into the
packaged application; it is never downloaded at runtime. The LLM audit
model is the opposite by design: no model ships bundled at all, and the
app downloads one at runtime after the user chooses it.

## Run

```bash
python main.py                                    # GUI
python -m app.cli analyze  path/to/file.pdf       # detect and report
python -m app.cli process  path/to/file.pdf -o out.pdf --accept-all
python -m pytest tests -q                         # regression suite
```

## Release

Double-click **`PUBLISH.bat`** (Windows) or **`PUBLISH.command`** (macOS). That is
the whole procedure.

It finds the newest `document-anonymizer-v*.zip` in Downloads, Desktop or
Documents, copies it over the project, installs anything the tests need, runs
them, then commits, pushes and tags. GitHub Actions builds the `.exe` and `.dmg`
on native runners.

Your `release/release_config.json` is never overwritten and `.git` is never
touched. The version and commit message come from the build, so nothing needs
editing by hand. With no zip present it simply publishes the project as it
stands. See `release/README.md`.

---

## Architecture

```
app/
├── document/     text providers + document model (chars, lines, blocks, pages)
├── detection/    rules, NER, labels, field groups, coverage, conflict resolution
├── entities/     stable original -> pseudonym mapping
├── pseudonymization/  deterministic local generators
├── decisions/    what the user chose to do
├── transform/    the single TransformationPlan
├── export/       redaction, red text insertion, rendering  (preview + export)
├── verification/ independent checks against the saved file
├── ui/           PySide6 main window
└── session.py    binds the above; used by both the GUI and the CLI
```

Two structural rules hold the design together:

**One transformation path.** `export.redactor.apply_plan` is the only code that
modifies a document. The live preview renders the document that function
produces, so preview and export cannot diverge.

**Labels are evidence, not targets.** A label such as `Name:` is detected,
protected from redaction, and used to decide what its value group should
contain. That is what makes stacked fields work:

```
Name, address, and zip code        Name, address, and zip code   (black, kept)
LJP                          →     GHR                            (red)
Fremont, CA                        South Kevinside, OR            (red)
123                                180                            (red)
Taxable income: $123,456           Taxable income: $123,456       (untouched)
```

`LJP` and `123` are replaced because they are value lines of a PII-bearing
label, not because any detector recognised them.

---

## Extending detection

Edit `resources/rules/pii_rules.yaml`. No Python changes needed to add a rule,
a label, or a non-PII label. Rules support `context_any`, `context_required`,
`money_guard`, and a `validator` (`ssn`, `ein`, `luhn`, `aba`).

A validator failure never deletes a detection. If the shape matches and label
context is present, the candidate survives at lower confidence and is flagged
Needs Review. Silently dropping it is how `987-65-4321` disappeared from a
column headed `SSN` during development.

---

## Accuracy measurement

Two complementary harnesses, both on invented data only:

```bash
python -m benchmark.run_forms_benchmark --out build/forms            # this build
python -m benchmark.run_forms_benchmark --app-root ../old --out build/forms_old   # any other checkout
```

`run_forms_benchmark` builds multi-page, form-shaped fixtures (`benchmark/forms_corpus.py`:
three households including a 3-letter surname, a blank form, an unrelated two-column/
landscape layout), runs the real CLI end to end, and scores the WRITTEN PDF word by word
against geometric ground truth (`benchmark/output_scoring.py`). Misses, false redactions
and collateral damage from an oversized box all count. `python benchmark/run_benchmark.py`
remains the candidate-level benchmark.

For real documents, `buildtools/qa_run.py` processes files with the real application,
verifies each output independently of the app's own verifier and writes only sanitized
results (no values, no snippets); `buildtools/qa_report.py` turns them into a PDF and a
JSON report. Keep real documents and these outputs in `qa_outputs/` (git-ignored); never
commit them, and never ship the `_private_mappings` folder qa_run writes.

## Limitations — read before relying on this

**`EXPORT VERIFIED` is not `ANONYMIZED`.** Verification proves the transformation
plan was executed against the saved file: originals gone, replacements present,
replacement text genuinely red, financial values unchanged, no partial
redaction. It cannot prove detection was complete. An entity no detector found
is an entity no verifier can look for. A human still has to read the output.

**Everything detected is redacted by default.** Uncertain items are flagged in
the Review list but still removed. For a tool whose job is de-identifying
documents before they leave the firm, a false positive costs a pseudonymised
business fact; a false negative leaks a client. Use **Keep** on anything that
should stay.

**Detection runs in four layers.** Deterministic rules (SSN, EIN, routing
checksums) still beat any model on structured identifiers. GLiNER
(`knowledgator/gliner-pii-edge-v1.0`, Apache-2.0, 46 MB quantised ONNX) supplies
labelled entities - it takes the label set as input, so "taxpayer name" comes
back as that label rather than a generic PERSON. Shape heuristics catch ALL-CAPS
and surname-first names. Field grouping ties values to their labels. GLiNER also
runs three deliberately non-PII labels (money, form number, job title) whose hits
veto competing detections.

A currency amount is dropped as a candidate regardless of what any layer says -
the model has been seen labelling "$85,000" a date of birth, and preserving
financial facts is not negotiable.

**Person-name recall also depends on `en_core_web_sm` plus shape heuristics.** The
small spaCy model is poor on form-like text, so ALL-CAPS names, lone surnames
and surname-first names are caught by shape rules instead. `en_core_web_lg` is
a drop-in improvement at the cost of installer size.

**Unrecognised labels are handled conservatively.** A label the taxonomy does
not know binds its value group only when the values look identity-bearing, so
"Filing status: Married filing jointly" and "Occupation: Software Engineer"
survive intact. Add real labels to `resources/rules/pii_rules.yaml` rather than
relying on this fallback.

**Same-name people are merged.** Two unrelated people named John Smith in one
document receive the same pseudonym. Fixing this needs relationship inference
that V1 does not attempt. Edit one of them manually if it matters.

**Unsigned builds.** The `.exe` triggers SmartScreen and the `.dmg` triggers
Gatekeeper once: open the app, then System Settings > Privacy & Security >
Open Anyway (macOS 14 and earlier: right-click the app > Open). A "damaged and
can't be opened" message means the app's own signature is broken - the build
fails on that since 0.42.7 (it shipped in 0.42.1-0.42.6). For those versions:
`xattr -dr com.apple.quarantine /Applications/DocumentAnonymizer.app`.
Distributing outside the firm needs an Apple Developer ID ($99/yr) plus
`codesign` and `notarytool` steps in the workflow, and ideally a Windows code
signing certificate.

**PyMuPDF is AGPL-3.0.** Internal use within one organisation is fine.
Distributing the binary outside the firm triggers source-disclosure obligations
unless you buy a commercial licence from Artifex.

**The packaged build has not been run.** `buildtools/build.py` and the workflow
are written and statically checked; no `.exe` or `.dmg` has been produced yet.
The first CI run is the real test.

---

## Test data

All fixtures in `tests/fixtures.py` are synthetic. Real client PII must never be
committed to this repository.
