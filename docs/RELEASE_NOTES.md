### What changed in 0.46.0

**Faster on long files, same results.** Analysis of a 108-page return went from about
3.5 minutes to about 2 minutes on the test machine (4 cores), and a repetitive 117-page
file from 85 s to 24 s. Nothing is skipped: text the AI models have already read (a
running header, a page repeated in a packet, and especially the re-check, which re-reads
every unchanged block) is answered from memory instead of being read again. The
decisions were compared value by value, old version against new, on three real
108-page returns and eight test files: identical.

**Statements, letters and 1099s are anonymized much more completely.** A test set of a
brokerage 1099, a bank statement, an RSU release, an engagement letter and an e-file
authorization went from 23 to 68 of 73 identity words replaced, with no other word
changed. What changed:

* A client's mailing block - name, street, city/state/ZIP stacked at one left edge, as
  printed on every statement and letter - now counts as confirmation on its own, the way
  a caption does. A block whose first line is not a person (the bank's own address, a
  payer, an agency) is never treated this way.
* Captions such as "Email:", "Phone:", "Member number:" bind a value further to the
  right on the same row (statement layout).
* New captions: Participant, Account holder, Joint owner, Member number, Client number.
* "Dear Priyanka and Anselm," is two first names - "Dear" is no longer read as part of
  a name.
* A plain-text table header ("Employee name   SSN   Salary") types its columns, and
  names in the name column are found even when no AI model recognises them.

Still held for review (listed, left readable until you decide): a company under a bare
"Company:" caption, and a signature name with no caption.

### What changed in 0.45.1

**Light and dark mode.** A sun/moon button at the top right switches between a light and
a dark look instantly, with a soft cross-fade. Your choice is remembered; until you pick
one, the app follows your computer's setting.

**Smoother motion.** Screens, view modes (Original / Redacted / Side by side) and final
review cross-fade instead of snapping; the "Ask for a change" panel slides open and shut;
a card glows briefly when you decide it; fades are a little softer. Slightly rounder
corners throughout.

**The chat is minimisable and has one input box.** "Ask for a change" is now a single
bar: click it to fold the chat away or open it again (remembered). The conversation is
shown as chat bubbles - yours on the right, the app's on the left - instead of a bordered
box that looked like a second place to type; the only place to type is the box at the
bottom. Typing while it is folded opens it.

**Fixed:** in a shorter window (or with the chat open) the review cards could be squeezed
until their Redact / Keep / Edit buttons were cut off. The list now scrolls instead.

### What changed in 0.45.0

**Ask for a change, in your own words.** A chat box - "Ask for a change" in the review
panel, always shown in final review, and on the "What changed" screen after the file is
written. Examples:

* "change all Jane Roe to John Doe" - every place, and the other ways the same person
  is written ("Roe" alone becomes "Doe"). You can also name the replacement you see.
* "black out 512-48-7391", "black out all SSNs", "anonymize Acme Holdings",
  "don't anonymize Federal"
* "anonymize all PII on page 3", "remove the anonymization on page 5"
* "page 4 has a lot of non-PII redacted, fix it" - lists what looks like the form's own
  text (labels, form words, amounts, line numbers) and restores it
* "re-check everything" - looks again, and replaces every remaining occurrence of a value
  already being changed
* "undo" - reverses the whole last request

Every request first shows what it will change - how many places, on which pages - and
nothing changes until you press Apply. A change applies to every occurrence unless you
name pages ("only on page 2"). After the file is written, "Update the file" writes it
again with your changes and runs the export check. If your wording is unusual and an AI
model is downloaded, the model only translates the request into one of these same
actions on your computer; the pages always come from your own words.

### What changed in 0.44.3

**Skip AI review stops at once, on every machine.** Reported on a Mac with the
Largest model: after pressing Skip the window stayed on "Stopping the AI review" and
the original and redacted panes looked the same. The app used to wait for the model to
notice the stop request, and on a Mac the model can do part of its work on the graphics
chip, where that request is not guaranteed to be seen - so it finished its current page
first, which with the Largest model can take minutes. Now the app stops waiting the
moment you press Skip and finishes the document straight away with every automatic
redaction; the abandoned model step ends on its own in the background. Tested with a
model that ignores the stop request completely: analysis finished within seconds, with
exactly the same automatic redactions as with the AI review off.

### What changed in 0.44.2

Re-checked on real 108-page returns and on fictional returns with the AI review on
(default 1.5B model) and off. Every value replaced everywhere, one replacement per
value, nothing left readable in the saved file.

**Apply to all, made consistent.**
* A confirmed person's surname or first name standing on its own (a page header, a
  line of names) is replaced there too; before, it stayed readable on a few pages.
* The same name gets ONE replacement everywhere. Where a caption bound the wrong value,
  one person's name had been treated as an address, a company or even an SSN or date
  of birth on some pages - and got a different replacement there (sometimes digits).
  A name confirmed as a person is that person everywhere.
* A family member's name carried over as an address on later pages is the person.
* A name repeated in a page header is replaced like everywhere else (it waited for
  review because the header repeats on every page).
* Each occurrence keeps its own capitals: "LIN" and "Lin" become "ABERNATHY" and
  "Abernathy", not the capitals of whichever came first.

**AI review: less noise.** The AI review no longer lists the form's own text (line
numbers like "11b", checkbox options like "Full-time") for review - on a test joint
return the review list went from 34 such items to 1. Its note now says what really
happens: an AI-only suggestion is left readable until you press Redact.

**macOS / Windows build check.** The built app's self-test now anonymizes a whole
(fictional) document inside the shipped app - every occurrence replaced on both pages,
one replacement per value, export check passed - on the app copied out of the DMG.

**Known:** a page that is a scanned image (no text layer) cannot be read - the app
marks it OCR REQUIRED and the export check reports it; review that page by eye.

### What changed in 0.44.1

**The AI review no longer holds back PII the app is sure of.** With a model
downloaded (the AI review on), the app redacted fewer values automatically than with
the AI review off, missed some values on later pages, and pressing Skip AI review
did not bring them back. The cause: when the AI model objected to a value - and the
small models often do - even a value confirmed by its own field label (a name, an
SSN, an address) was moved to the review list instead of being redacted, which also
stopped it from being applied to its other pages; some confident detections were
removed outright.

Now everything the app is sure of - a value its field label confirms, an identifier
matched by a strict rule, another occurrence of a confirmed person or value - is
redacted exactly as with the AI review off or skipped. The AI review still adds
suggestions and comments on uncertain items in the review list; it can no longer
hold back or remove a sure value. Tested with a stand-in model that objects to every
value: the automatic redactions are identical to the AI-off run, including when Skip
is pressed part-way.

### What changed in 0.44.0

**Sideways pages are read the right way up.** Tax software often prints a landscape
form (Form 4562, Schedule E continuation sheets) turned sideways on a portrait page.
Their captions were never matched to the values beside or below them, so names and
identifying numbers there were missed, and replacements were squeezed into tiny
horizontal text. Such pages are now read as a person reads them: captions bind as on
any other page, and each replacement is written in the page's own direction, at the
original size.

**"Apply to all occurrences" for every confirmed value.** A value a caption confirms on
one page - a name, company, city, ZIP code, SSN, EIN or account number - is now
replaced on every page where it appears, including continuation sheets and headers
with no caption at all. It gets the same pseudonym everywhere. Previously such
occurrences could be missed, held for review, or given a different replacement when a
model typed them differently (a city read as a person, a ZIP as "shape only").
Family members who share a confirmed person's surname are treated as people too. A
surname joined to a company word ("Smith & Wesson") still waits for your review.

**More captions recognised:** "Identifying number" (SSN or EIN), "Business code" /
"Enter code from instructions", "Principal business or profession", "Trade or
business", "Business or activity to which this form relates", "Name of activity".
The business a return is about is treated as identifying, like a company name.

### What changed in 0.43.0

**Settings window.** One place for every preference: the Settings button in the
toolbar, Ctrl+, on Windows, or Settings... in the application menu (Cmd+,) on a Mac.
Choices are saved as you make them and apply to the next document analysed.
* **Change AI model** - switch between the downloaded models instantly, or download
  another one; the next analysis uses it (no restart). "Delete other downloaded
  models" frees the disk space of models you no longer use. Model changes wait until
  the current analysis has finished.
* **Fast mode** (also a toolbar switch) - skips the AI review and the re-check of the
  redacted result. Both only ever add suggestions to the review list, so the values
  redacted automatically are the same: on our three test sets the results were
  identical with Fast mode on. The check of the saved file still runs.
* Careful mode and the default output folder are now remembered between sessions.

**Check leftovers.** A new button beside Find: is any occurrence of a value being
changed still readable anywhere? It checks every value that will be changed, and each
part of a person's name on its own, on every page, and lists what is still readable -
never detected, or held for review - with Redact this value / Redact all listed. It
runs automatically when you enter final review and warns if anything is left.

**Skip works for the whole optional part of the analysis.** Skip AI review now also
skips the re-check of the redacted result (shown as "Skip re-check" when the AI review
is off). Everything already found is kept; the layers that decide what is redacted
always finish. Closing a document's tab while it is analysed also stops its extras.

**Fix: the same identifier written differently is replaced automatically.** An SSN
printed without dashes on another line ("512487391") was held for review although its
labelled field had confirmed "512-48-7391" - a detection model had called the bare
digits a ZIP code. The same digits as a confirmed identifier are now that identifier.

**macOS.** Settings sits in the application menu, with Cmd+O / Cmd+Shift+O / Cmd+, on
the File menu. The built app's self-test now also loads the bundled AI engine, so a
broken engine fails the build instead of shipping. The app never needs Ollama or any
other separate install: the engine is inside the app, and only the model file is
downloaded on first launch.

**Display:** checkboxes and radio buttons are clearly visible in the dark theme.

### What changed in 0.42.7

**macOS: the app no longer shows "damaged and can't be opened."** Since 0.42.1 the
build wrote the version number into the app after its signature was applied, which
broke the signature, and macOS calls a downloaded app with a broken signature
"damaged" with no way to open it. The signature is now re-applied after that step,
and the build fails if it is not valid. The DMG is still not signed by an Apple
developer account or notarized, so macOS asks once before the first launch: open the
app, then System Settings > Privacy & Security > Open Anyway (macOS 14 and earlier:
right-click the app > Open). After that it opens normally.

### What changed in 0.42.6

**A person's first name or surname alone is replaced everywhere.** Once a field label
confirms the person ("Your first name", "Last name"), the name on its own is replaced
on every page, in sentences too ("Dear Ines,", "Quell agreed", "the Okonkwo family"),
with the same pseudonym as everywhere else. The one exception: a surname joined to
another name or a company word ("Smith & Wesson", "Smith Holdings LLC") names
something else and waits for your review.

**A first name a model mistook for a company is the person again.** If a model called
the spouse's first name an "employer name" on one page, that wrong type was carried
into later sentences and the name waited for review; a label-confirmed name now wins.

**The W-2 control number (box d) is replaced.** Its value is centred in a wide box
far from its caption, so it was never tied to the caption; it is now, and it keeps its
format ("A7731-0042" becomes another letter-digit code of the same shape).

### What changed in 0.42.5

**Amounts are never changed automatically - enforced at the last step.** Whatever any
detector, label or model concludes, a value shaped like an amount ($1,200.00,
612450.00, 2,905., (1,500), 12.5%) is left for a person. The export check now also
compares bare amounts as tax forms print them (W-2 "176100.00"), not only "$" amounts.

**One pseudonym per value across the whole document, for every kind of value.**
Addresses are now replaced part by part, like names: the same street, city and ZIP get
the same replacement wherever they appear ("Cupertino" in the 1040 City box and
"Cupertino, CA 95014" on the W-2). The state is never changed. State tax IDs keep
their own format.

**Firm and employer names are replaced** when their caption identifies them (Firm's
name, W-2 box c Employer's name). A company only a model guessed at still waits for
your review.

**Short surnames** (Lin, Lim, Wu...) in their own name fields and in the IRS name
control are replaced; a lone surname in ordinary sentences still waits for review.

**Fixes:** the macOS test failure (a model's guess could hide a confirmed person's
name in a sentence); form numbers 8814/4972 and the W-2 "22222" are form text;
the export check no longer fails on words a form shares with a firm's name.

### What changed in 0.42.4

Tested on the official IRS Form 1040 and Form W-2, filled with an invented return.

**Form W-2 wage and tax amounts are never changed.** "3 Social security wages" and
"5 Medicare wages and tips" were read as SSN and Medicare-number fields, so their
amounts were replaced. A box caption is now typed by its last word - "wages",
"withheld", "tips", "benefits" describe amounts.

**More of every return is replaced automatically** (all of it on the test 1040 and
W-2, except the firm/employer name, which is always your decision):
* dependents 2-4 on the 1040 (only the first dependent column was recognised);
* the ZIP and State boxes when the value is centred in its box;
* the W-2 employee address (its caption is printed under the box);
* the preparer's PTIN (it was guessed to be a medical record number);
* the same address repeated on a cover letter, the IRS name control on the payment
  voucher, and a confirmed person's surname in a later statement;
* names and IDs in a table under "Employee | Employee ID" style headers;
* "Ordering provider: Dr. ..." and similar medical roles.

**Fewer false alarms in the review list:** form line numbers ("1a", "24"), "Are
blind", "Software Architect" and "Deceased MM DD YYYY" are no longer proposed.

**Replacement phone numbers are valid US numbers** (no area code starting with 0/1).

Measured on the fictional benchmark returns: recall 84.5% -> 99.1%, with zero form
or amount words changed (precision 100%).

### What changed in 0.42.3

**Fixes SSNs, routing and account numbers leaking on the IRS fillable Form 1040.**
When a return is filled in the IRS's own fillable PDF (or printed by software that
puts one digit in each box), every digit of an SSN, routing number and account
number sits in its own box. Earlier versions read each box as a separate one-digit
value: on a test 2025 Form 1040, 7 of the 9 digits of each SSN and the full bank
routing and account numbers stayed readable in the output - and the export check
still said EXPORT VERIFIED, because it read the saved file the same broken way.
Boxed digits are now read as one value, so they are detected and replaced; and
the export check reads boxed fields the same way, so a boxed SSN that survives
now fails verification.

Still held for your review on a Form 1040 (left readable until you decide):
dependents in the 2nd-4th columns, the preparer's PTIN, the ZIP code, and the
firm name.

### What changed in 0.42.2

**A labelled name the detection model mistook for a job title is pseudonymized
again.** "Dependent: Duong Thi Hong" was found and confirmed by its field label, but
the detection model read the unfamiliar name as an occupation, so it waited for review
instead of being replaced. A verified name label now settles that guess - only for a
value shaped like a name with no occupation word in it; "Dependent: Full-time
Student" is still held for review.

### What changed in 0.42.1

**Fixes a crash on macOS during the first-launch model download.** Choosing an AI
model larger than 2 GB (the 7B option, recommended on Macs with 16 GB of memory or
more) crashed the app ("DocumentAnonymizer quit unexpectedly", thread
`_DownloadWorker`). The download progress was passed between threads as a 32-bit
number, which a byte count above 2 GB overflows. Progress now carries the exact
byte count. The app's own version also shows in macOS dialogs (it read 0.0.0).

If the crash interrupted a download, choose the same model again: the part that
already arrived is kept and the download resumes.

### What changed in 0.42.0

**Only confirmed PII is changed without you.** One authorization policy decides, for
every detection, whether it may be pseudonymized automatically:
* a value of a recognised field label of the right type (e.g. "Your first name"),
* an identifier named by its own caption with a passing check (e.g. "SSN: ..."),
* another occurrence of a person or value a label already confirmed.

Everything else that may be personal (a name a model guessed, a bare number, a
surname in a sentence, an AI suggestion, anything flagged) is **listed for your
review and left readable** until you press Redact, Keep or Edit. Form labels,
headings, instructions, amounts, public agency addresses, organization and employer
names stay untouched. The check is repeated right before the PDF is written, and the
"redact everything" buttons and the `--accept-all` flag can no longer approve
uncertain items. The export status reads `EXPORT VERIFIED - REVIEW INCOMPLETE` while
items still wait for you.

Also: a same-row label and value are bound together; one street gets one pseudonym in
its original capitals; text an earlier version already replaced is never re-replaced.

### Known limitations
* Pages with no text layer are not analysed (no OCR); the app lists them.
* Names that no label identifies wait for review rather than being replaced
  automatically - expect more items in the review list than before.
* macOS: Apple Silicon only. Windows: x64 only; the installer is not code-signed.
