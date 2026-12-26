# Project rules

Read this file before changing anything.

## The owner's rules

- Work on a branch. Merge into `main` only after the owner says "ادمج", with `git merge --no-ff`, then push `main`.
  Never open a pull request unless asked.
- Never put a key in chat or in the repository. Keys live in `.env`, which is not committed.
- **Never merge two people unless it is proven.** A wrong merge is worse than an open filing. When the owner of a
  filing is in doubt, the filing is held (a `hold` row; it keeps a donor key of its own) and counts toward nobody.
- **Never change the job a donor filed.** The occupation is given a category. A reviewed row in
  `data/rules/occupations.csv` may fix its spelling, write out an abbreviation, or give one wording to
  the same job (REAL ESTATE INVESTMENTS, REAL ESTATE INVESTOR). No row may guess a job the filing does not name.
- Every reviewed decision is a row in `data/rules/`, with where it comes from in its `source` column. A row read for
  the owner (2026-12-16: "take the best decision, as I would; what is in doubt, do not change") reads `reviewed: <reason> <link>`, with no date in the text; a decision that proves something carries its link
  (a professional or official page, or the FEC page of the filings). A join with no link stays `proposed` and joins nobody. A link to
  the FEC's individual-contributions page names its periods (`two_year_transaction_period`, 2020 to 2026 for all
  the data, and an earlier one when the filing it shows is older): with none the page searches every year and can
  time out (2 of 23 links tried on 2026-12-06 did).
- No word list and no table of patterns inside the code. They belong in `data/config/` or `data/rules/`.
- Simple code: no clever tricks, no added layers, no dense one-liners. Clear function and variable names.
- Short comments (the owner, 2026-12-20): every Python file starts with a docstring of at most ten words saying what it
  does, every function and class has one comment of at most ten words on the line above it, and no function holds a
  comment or a docstring. Reasons go to `docs/decisions.md`. `tests/test_short_comments.py` checks it.
- No AI model inside `clean.py`, `geocode.py` or `loader.py`: they read files only, so a run gives the same output
  every time. A model may only propose rows of `data/rules/`, outside those commands, each row with its source
  (`categorize.py`, decided by the owner on 2026-12-13). A model never merges or separates donors, never reads a
  name or an address, and never changes the text a donor filed.

## Committee roles

- A committee payer uses its own verified FEC ID. An unresolved payer keeps the isolated key `held-<sub_id>`.
  Campaign names and dates are checked against `data/reference/committee_history.csv` for the filing cycle.
- Keep the filed contributor ID, line, memo code and earmark ID alongside resolved roles.
  An unresolved destination never changes the payer key. A blank destination alone cannot establish direct giving.
- A committee review cites a unique counterpart and the original filing facts in `committee_rules.csv`.
  Reissued receipts need a fresh check. The pull does not carry these decisions to another sub-ID.
- Preserve every receipt in `giving`. Committee profiles count only confirmed payers on non-memo 11C.
  [Committee reconciliation](committee-audit/results.md) documents the views and hold counts.

## Independent filings

A reviewed `standalone` row counts one individual filing under its explicit group outside automatic matching.
It overrides an address hold only for that sub-ID. Other receipts there remain subject to the hold.

## How the project runs

Each command `X.py` at the root only calls `main` of `fec/X.py`, which calls its steps in order: start reading there.
The steps are in the stage folders `fec/cleaning/`, `fec/matching/`, `fec/geocoding/` and `fec/database/`;
`fec/shared/` holds what several stages use: `paths.py` (every file and folder), `runs.py`
(settings, log, input checks), `files.py` (CSV and JSON), `text_tools.py`, `word_lists.py`, `filing_columns.py`,
`committee_list.py`, `receipts.py` (the campaign a gift is for), `rules.py` (the six rule files) and `gates.py` (the quality gates).
Only `geocode.py` reads the geocode cache (2026-12-23). Imports go down only: a stage folder imports `shared` and the stages before
it, `database` imports `shared` alone, and nothing imports a command (`tests/test_imports.py` checks it). So the loader
loads no cleaning code, and `clean.py` does not import `geocode.py`. `docs/code_map.md` lists every file, and where a
usual change goes. The step lists the docstrings held until 2026-12-16 are in `docs/decisions_archive.md`, "Short
comments (2026-12-16)".

| Order | Command | Stage | Reads | Writes |
| --- | --- | --- | --- | --- |
| 1 | `python pull.py C00797670 --period 2026` | `fec/pull.py` | FEC API | `data/raw/contributions.csv` (reads on from the last saved date, oldest first, and compares the count with the FEC's; `--full` reads the whole period and drops the filings the FEC replaced, 2026-12-19) |
| 2 | `python clean.py` | `fec/clean.py` | the raw file, `data/rules`, `data/config`, `employer_locations.csv` | `data/output/contributions_cleaned.csv` (with `employer_status` and previous employers), `data/output/employer_offices_cleaned.csv`, `data/cache/donor_keys.csv`, the reports `identity_proposals.csv`, `name_forms.csv`, `new_occupations.csv`, `employer_spellings.csv` and `committee_review.csv` |
| 2b | `python categorize.py`, then `clean.py` again | `fec/categorize.py` | `data/reports/new_occupations.csv` (its `read_otherwise` column), the Claude API | rows of `data/rules/occupations.csv` |
| 3 | `python geocode.py` | `fec/geocode.py` | the cleaned file, `data/cache/geocode_cache.json`, the `left_as_filed` rows of `address_rules.csv`, the `hold` rows of `identity_rules.csv` | latitude and longitude columns, `data/reports/address_review.csv` (addresses no map found, and one donor's house under two places), the distances of `identity_proposals.csv` |
| 4 | `python loader.py --reset` | `fec/loader.py` | the two cleaned files, identity rules, donor key cache, `data/reference` | PostgreSQL, rebuilt from scratch in one transaction |

**The loader does not clean** (the owner, 2026-12-16): the cleaned files are the last stage of cleaning. The
loader reads them, checks its input (the quality gates, the columns, `leadership.csv`), numbers the IDs, matches
keys, inserts, checks the totals and commits. A value the database needs in another form is written so by
`clean.py`; a loader step that changes a value means the cleaning is not finished. The one exception left is the
display capitals (`display_case.get_display_case`, at insert), with its reason in `docs/decisions.md`, "Loader".

`fec/cleaning/reports.py` writes the reports of step 2, through one writer (`write_reports`; 2026-12-20). `CLEANED_COLUMNS`
(`fec/shared/filing_columns.py`) is what `clean.py` writes, `employer_status` included; no stage spells the columns by hand
(2026-12-15). The cleaned CSV omits `identity_status` and `contributor_name`. Both `geocode.py` and
`loader.py` recognize a held filing by its key (`keys.find_held_keys`, from
the `hold` and `hold_address` rows, plus `keys.find_held_filings` for isolated committee holds). Only `clean.py` builds the whole identity
rules and logs the proposals it skips. `LOADED_COLUMNS` is `CLEANED_COLUMNS` with the two coordinates after `previous_employer`.

The steps of `clean.py` are listed once, in `fec/clean.py` (2026-12-16): read, corrections, names,
committee roles, addresses, work, match, the by-donor pass, gates, save, reports. A name and its entity type are read once
(`read_names`, `fec/cleaning/names.py`): a reviewed row wins, else the FEC's code of that filing; no name classifier
(2026-12-16, branch 30: every filing carries the FEC's code; the one-time fill of the older ones went with branch 34),
and a filing with neither stops `clean.py` at a gate that names it. SUNPAC, SUNPAC (4062420241962022358, $5,000), coded IND by the
FEC, is the committee SUN POLITICAL ACTION COMMITTEE by a reviewed `name_fix` row (2026-12-16). The quality gates (`run_quality_gates` in
`fec/shared/gates.py`, the same list in `clean.py` and in the loader's input check) hold
only what a new filing, a reviewed row or a reference table can break; a value a step sets by construction is not
checked again.

`clean.py` sets the employer status and the previous employers itself (`resolve_employers` in `fec/cleaning/work.py`);
`resolve.py` went on 2026-12-12.

Names: every function name starts with a verb that says what it does (2026-12-16, branch 29): `read_` reads a
file or a filed box, `insert_` writes to the database, `apply_` applies reviewed rules, `clean_` is a cleaning step,
`list_` builds a report's rows, `find_` returns the rows or values that match, `get_` returns one value computed
from its arguments, `build_` makes a new frame or object. A function that answers yes or no is the question:
`is_`, `are_`, `has_`, `can_`, `may_`, `needs_`, `share_`, or a verb of the subject (`differ_`, `repeats_`).
Only `main`, `__init__` and `format` (a `logging.Formatter` method) keep a name Python gives them. A name of `fec/` that
only its own file uses starts with `_`, be it a function, a class or a constant, and no other name does
(2026-12-25; `tests/test_names.py` checks it; `paths.py` is a list of names and is left out).

One style (2026-12-16, branch 22): a step that changes the frame in place returns nothing; a step that builds a new
frame returns it. A command stops one way (2026-12-25): a step raises, and `main` runs the steps under
`runs.stop_on(ValueError, ...)`, which logs the error and exits with 1; every `main` returns None. An answer of the
model in another format only skips its batch, with a warning. Two things stop by themselves with `logger.error` and
`raise SystemExit(1)`: `words.csv` without a list or with a word twice (it is read at import), and a file another
program holds open. A missing file is said one way (`runs.check_file`), a missing column too (`runs.check_columns`).
The log says `Reading:` first, `[1/6]` for a step, `Saved:`, then `Completed in ... Next: ...`; a path is shown from the
project folder (`runs.show_path`). A type hint says what a list, set, tuple or map holds; one row or record is `dict`.
A writer of `files.py` takes the path first. An empty cell is tested with `.eq("")` and `.ne("")`. A constant's comment
stands on the line above it. A warning goes through `logger.warning` (the log writes its level), never a typed `WARNING:`. Every setting
is read with `get_env`. Constants, word lists and compiled patterns (named `*_RE`) sit at the top of their file;
one cache style, `@cache`. A rule row carries `where` (`<file> line N`), and every rule error names it. `sub_id`
is text as it is read. In memory a blank cell of text is always `''`, never NaN (2026-12-24): `read_text_csv`
reads every file, and `insert_rows` writes a blank as NULL. `select_action_rows` (`fec/shared/rules.py`) picks the rows of one action.

Names and imports (2026-12-16, branch 29, PEP 8): every path is a constant of `fec/shared/paths.py`, named for what the
file holds (`paths.RAW_FILINGS`, `paths.CLEANED_FILINGS`, `paths.NAME_FORMS_REPORT`). The project's own code is
imported as modules, absolute and at the top (`from fec.cleaning import work`, then `work.read_work(...)`), never a
name from a module (`tests/test_imports.py` checks it; ruff `TID252` bans relative imports). In a file: constants
first, then `main` and the functions in the order the run calls them, each private helper below its first caller.

## Checking a change

- `ruff check . && ruff format --check .` and `python -m pytest -q tests` must pass. GitHub runs the same three
  on every push (`.github/workflows/checks.yml`, Python 3.12, no `.env` and no database): a red check on a
  branch means it is not ready to merge.
- `tests/test_golden.py` runs clean on 10,166 filings of 1,125 whole donors (2026-12-19) in about 10 seconds and
  names every cell that changed. It is the fast check, not the proof: a rule that touches no donor of the sample
  passes it, so the full run and the byte comparison below stay required. After a change whose differences were
  read and accepted (a rules edit included), rewrite the accepted output with
  `python tests/fixtures/build_golden.py --expected`.
- `tests/test_matching.py`, `test_cleaning.py`, `test_pull.py` and `test_geocode_and_load.py` hold one short test per hard rule the sample may not hold (2026-12-16, branch 36): no
  join without proof, a fact that is not proof, a `separate` row, a held filing, a proposed row,
  the loader's totals, an amended filing in `pull.py`. The tests are about 800 lines (889 on 2026-12-19, 78
  tests): the quality gates, `categorize.py` and what the reports say have no test (that they are written has one); the loader's empty values, the Nominatim
  house number, a split of three keys and the source link of a `merge_keys` row have one since 2026-12-19, and the
  JR beside SR guard since 2026-12-16 (branch 37). `docs/decisions.md`, "Branch 36: tests to about 800 lines".
- `tests/test_invariance.py` checks on the same sample what the output must not depend on: the row order, the key
  cache, a stranger of the same surname and city, the other donors' filings in `read_work`. All four hold: the
  file has no xfail (2026-12-19). A new property that does not hold yet is added as a strict xfail naming the
  measured donors, and the change that makes it hold takes the mark off.
- Run steps 2 and 3 and compare `data/output/contributions_cleaned.csv` with the one on `main`. Every difference
  must be explained to the owner before a merge. Unexplained differences mean the change is not done.
  GitHub's
  job `full-run` runs steps 2 and 3 (`geocode.py --cache-only`) and fails when the committed output differs; the
  job `load` loads the committed output into an empty PostgreSQL 18.
- For the loader, compare the database content by what each row names (donor key, address, company name), not by
  internal IDs: the same cleaned file gives the same IDs, but a changed file can renumber them.
- Before a real `clean.py` run that will be compared, keep `data/cache/donor_keys.csv` as it is on `main`; it
  keeps donor keys stable between runs.
- The same output as before proves only that nothing changed, not that the output is right (the owner,
  2026-11-29). Judge a difference by what the donor filed: `data/raw/contributions.csv` beside the cleaned file.
- Compare after steps 2 and 3, on the whole file: `employer_status` depends on the word lists too (a merge of two
  lists once turned GARTNER into no employer).

## Where each rule of style comes from (2026-11-29)

The owner asked that every decision have a source. The style is what `pyproject.toml` checks; each rule set there
has its reason beside it.

| Rule | Source |
| --- | --- |
| Layout, names, imports, line breaks (`E`, `W`, `I`, `N`) | PEP 8: https://peps.python.org/pep-0008/ (an exception that is an error ends in `Error`: section "Exception Names") |
| What a file, function or class does | The owner (2026-12-20): one comment above it, ten words at most; not PEP 257, so ruff's `D` is off |
| Every `zip()` says `strict=` (`B905`) | PEP 618: https://peps.python.org/pep-0618/ . Every one is `strict=True`: no two sides of the project differ in length |
| Likely bugs, hidden built-ins, loop variables (`B`, `A`, `PLW2901`, `RUF`) | The rule pages of Ruff: https://docs.astral.sh/ruff/rules/ |
| The plain form of a call: simpler `if`, comprehension, return, modern syntax, loop and pandas call (`SIM`, `C4`, `PIE`, `RET`, `UP` for Python 3.12, `FURB`, `PERF`, `PD`) | The rule pages of Ruff: https://docs.astral.sh/ruff/rules/ (2026-12-16, branch 28) |
| One thing is written once | The owner's rule in this file ("no word list inside the code") and the rule of 2026-11-29: one CSV for one purpose |

Left out on purpose: `PD008` (pandas documents `.at` for one cell), `FBT` (boolean arguments) and `PLW0603` (two
module-level states: the time of the last map request, the time of the last FEC request).

## Where the reasons are

`docs/decisions.md` says, for each part, what holds today, why, and the dated figures, with a link to every
dated section it rests on. Those sections, every review until 2026-12-16 (what was measured, found and decided),
are in `docs/decisions_archive.md`, word for word (2026-12-16, branch 32). Read the part you are about to change
before changing it. A new review is a dated section at the end of `docs/decisions.md`, and the part it changes is
updated. This file keeps only what holds today.

| Part | Part of `docs/decisions.md` | Main sections of `docs/decisions_archive.md` |
| --- | --- | --- |
| Rules every part follows | The rules every part follows | The clean-up plan from the start (2026-12-15) |
| Pull | Pull | Branch 1: the pull cannot break the raw file; Branch 16: pull.py, compact |
| Names | Names | One form for a name (2026-12-14); Branch 23: the shown first name; Branch 30: the entity type is the FEC's code |
| Employer, occupation | Work and occupations | The audit of the cleaned file (2026-11-29); Redesign, branch 4; Redesign, branch 5 |
| Addresses | Addresses | Simplification and the address review of 2026-12-12; One house, one spelling (2026-12-14); Redesign, branch 8 |
| Donor identity, matching | Matching and identity | No join without proof (2026-12-14); Redesign, branch 7; Branch 19: proof that proves |
| Company names | Companies | Employer names, from the root (2026-12-14) |
| Loader | Loader | Branch 26: the loader does not clean; Schema v1.3 |
| Word lists, rule files, style, checks | Style and checks | How the word lists are kept (2026-11-29); Redesign, branch 2 |
| Rule sources, previous employers | Work and occupations | The rule gaps closed on 2026-12-07 |
| What was measured and not done | Measured and not done | Simplification and the address review of 2026-12-12 (end) |

## Word lists, in short

Every word list is a list of `data/config/words.csv` (columns list, word, means, note; 2026-12-16), read with `get_words()`, `get_ordered_words()`, `get_word_map()` or `get_word_rows()` of `fec/shared/word_lists.py`. A list name
the file lacks stops the run. A word of `missing_values` is written in no other list (a test checks it; a reader
that needs those words reads `MISSING_VALUES` beside its own list). Lists that look alike are
kept apart for a measured reason (GARTNER once became no employer when two were merged): read the word-list
part of `docs/decisions.md` ("Style and checks") before merging or moving words between lists.

## Donor matching, what is measured

A row about one donor names a filing of theirs (`sub_id_a` and `sub_id_b` of a `merge_keys` row, `anchor_sub_id`
of a `donor_name` row, or of a house pair in a `left_as_filed` row of `address_rules.csv`), never a donor key or a name prefix
(2026-12-15): a key is a name the run gives, a filing stays itself (`pull.py` moves the anchor when the FEC
re-issues it). Matching joins the two filings of a `merge_keys` row before keys are named, so the key cache only
names groups. `docs/decisions_archive.md`, "Branch 9: per-donor rows name filings".

The review of 2026-12-12 read, against the FEC's filings to every committee, the 135 pairs of different keys
with one name in one state and 214 joined groups. 15 of the 135 were one person (merged by `merge_keys` rows) and
1 of the 214 was two people (SWARTZ, ROBERT, separated). That is the hardest slice, not a random sample: it says
the matcher leans to keeping people apart, not what its error rate is over all donors. A random sample read by
hand would give that figure.

The matcher includes `committees.py` for receipt roles and five other files in `fec/matching`: `filed_names.py` reads names (one reader, `read_name_parts`:
key, last, first, middle, generation suffix and words; a name with no comma is its own key), `proof.py` builds the
profiles and says what proof is, `joins.py` finds the candidate pairs and joins them
(`match_donors`, `identify_donors`), `keys.py` reads the identity rows, names the groups, holds filings and runs
the JR/SR and separation checks (`check_donors`), `donor_names.py` shows one name per donor
(`name_donors`, the reviewed `donor_name` rows included).

Since 2026-12-14 no two profiles join without proof: a shared street, ZIP5 or employer (`rank_proof` in
`fec/matching/proof.py`, the one definition matching and the proposals read); the same name in one state, however rare, never joins. That split 262 donors (666
filings, $7.29M took a new key). The candidate pairs filed in one state without proof are in
`data/reports/identity_proposals.csv` (`no_shared_proof`), most money first, with the distance between the homes, which `geocode.py` fills;
a `merge_keys` row joins a pair. The kind is the reason the matcher left the two profiles apart (2026-12-16, branch
35): a side a `merge_keys` row joined later can show a shared ZIP in the columns (WEINBERG, BARBARA ANN). `docs/decisions_archive.md`, "No join without proof (2026-12-14)".

Since 2026-12-16 a profile is one name in one ZIP5 with its generation suffix (`build_profiles`): the ZIP is the
proof that joins its filings, so the same name in two ZIPs of one city is two donors until a street, a ZIP5 or an
employer links them (183 earlier donors split, 2,521 filings, $15.25M; all 191 pairs are in the report, kind
`no_shared_proof` since 2026-12-16). A filing with no ZIP5 is its name at its city, state and
street. The phases only find candidate pairs; `joins._join_on_proof` joins afterwards, the strongest proof first (street, ZIP5,
employer), so no join depends on the row order, and a profile that proof links to both sides of a `separate` row
goes with the stronger proof (WEINBERG, BARBARA ANNE). A `separate` row keeps whole groups apart; with two ZIPs it
names the name at each ZIP5, without them every ZIP of each city. A donor's own company row (`anchor_sub_id`) is
applied after matching and is no proof for it: 11 split donors show one employer on both sides of the cleaned file
(LAKONISHOK, GUY: LSV, LSV ASSET MANAGEMENT) and wait for a `merge_keys` row. The compound-surname phase reads a
hyphen as a space (ER-KOHEN-HURWITZ holds ER-KOHEN) and compares surnames only, for one first name, at one street
(2026-12-20); a name filed in another order (BARRY, HOLLANDER) joins only by a reviewed `merge_keys` row.
`docs/decisions_archive.md`, "Redesign, branch 7".

Since 2026-12-16 a candidate pair joins on proof and the guards alone, with no score (`fec/matching/joins.py`):
a shared street, ZIP5 or employer joins it unless two different middle names (two different initials too, but not
an initial of the other's name; since 2026-12-20 a one-letter slip is two names too), a JR beside a SR, or a `separate` row stops it. The Census name tables, the name rarity and the occupation
category went out of matching; the score had only kept proven pairs apart. 22 groups joined (45 earlier keys, 329
filings, $1.01M), 0 split. A first name is read alone: a short
form joins its full name through a `nicknames` row of `words.csv` (TIM, TIMOTHY; JON names JOHN or JONATHAN) or a
`first_name_spellings` row, and by nothing else (2026-12-19): no letter distance and no shared start, so ERIC and ERICA,
or a slip such as JEFREY, stay two donors until a reviewed row joins them (a `merge_keys` row with its FEC link), never
by counting the other first names of the surname in the file. A surname is read the same way (2026-12-20): two
surnames a letter or two apart (EPSTIEN and EPSTEIN, ADER and ADLER) join only by a reviewed `merge_keys` row. `docs/decisions_archive.md`, "Redesign, branch 9: proof alone".

Since 2026-12-16 (branch 19) proof proves one person (`rank_proof` in `fec/matching/proof.py`): a street is proof
when the two sides also share a state or an employer (2026-12-26);
a ZIP5 is proof unless the two sides file two different first-name forms and each files a street in that ZIP5 the
other does not; an employer is proof only when the two sides also share a state. A pair refused on that is listed
in `identity_proposals.csv` as `proof_refused`, with the shared fact that is not proof, until a reviewed
`merge_keys` row joins it. `docs/decisions_archive.md`, "Branch 19: proof that proves".

A `merge_keys` row nobody has read has the `review_status` `proposed` (2026-12-15): it joins nobody, the log counts
it, and `identity_proposals.csv` lists it as `proposed_merge` with its evidence and source. The rows still proposed wait there (72 on 2026-12-25; the report lists 70 pairs, since the two filings of DUNKELMAN, DANIEL and of WAX, CHARLES now join on proof): `verified_web` or `verified_fec` joins the pair, deleting the row leaves it apart. Only a
`merge_keys` row may be proposed. `docs/decisions_archive.md`, "Proposed identity rows join nobody (2026-12-15)".

## First real run on the owner's machine: what to watch

1. An amended report re-issues filings under new sub_ids; `pull.py --full` replaces them, as the FEC does
   (`data/raw/replaced_filings.csv`), and moves the rule rows and donor keys to the new IDs. The first real pull
   (2026-11-14) is in `docs/decisions_archive.md`, "Moved from the project rules (2026-12-19)".
2. An amended report can change who a filing names. A pipeline stop on a separation pair after a pull means
   that: read the amended filing, then decide.
3. New filings bring new texts. After `clean.py`, read `data/reports/new_occupations.csv` (occupations not yet in
   `data/rules/occupations.csv`) and the warnings listed in `docs/review_guide.md`.
4. `geocode.py` looks up only addresses not in the cache; the public Nominatim server allows one request per
   15 seconds, so many new addresses take long. The cache holds paid lookups: never delete it.
5. Python 3.12 or later and PostgreSQL 18 or later (the owner, 2026-12-20); GitHub checks run Python 3.12 and
   PostgreSQL 18.
6. Internal database IDs are the same on every load of the same cleaned file (2026-12-16, branch 25), but a new
   file can renumber them. Anything that points at a donor must use `donor_key`, a filing `sub_id`.

## The 92 open filings

92 filings ($86,479) are held on purpose, under 28 hold keys (2026-12-25): nothing proves whose they are. The rows
are in `data/rules/identity_rules.csv`: 28 `hold` rows name a filing, 24 `hold_address` rows every filing of a name
at an address. How the count came to 84 is in `docs/decisions_archive.md`, "Moved from the project rules (2026-12-19)".

| Case | Filings | Why it is open |
| --- | --- | --- |
| Joint filings naming two people: MEYERS (14), MORRIS (14), BRAVERMAN, ZELDIN, SPELLMAN, SANDERSON, TAUBER, TISHKOFF | 38 | The filing does not say whose money it is. The full FEC record does not either: these are earmarked gifts and FEC carries no running total for them. Earlier decisions by "first-named person" were withdrawn at the owner's request (commit 316767d) |
| GOLDSTEIN, RICHARD, retired, 200 SE Mizner Blvd, Boca Raton | 12 | Probably the Nixon Peabody attorney: his Boca filings stop in 2024-01 and these start in 2024-10 in the same ZIP, three of the same candidate committees, and he files as retired from Chevy Chase in 2025. Not proven: the name is common in Boca Raton. The closest case to proof, if the owner wants to restore one |
| VIOLIN, JON | 1 | Filed once from the address of Joan and George Violin; maybe a slip for JOAN, not proven |
| POLITICAL NETWORK, SEATTLE (held as filed, with RYAN SWANSON AND CLEVELAND PLLC, ATTORNEY) | 2 | No public trace of the name was found |
| Joint filings of 15 more households, each held by its address: RUB (9), BREIN (5), LERNER (4), BLECHER, DAITCH, GELLER, GOLDBERG, GROSS, HELLER (2: one filed as HELLLER, GAYLE, reported by Friends of Maria as HELLER, GAYLE DAVID), and since 2026-12-25 EDELSON, KULAK, MILLER, ROSENHAUS, SCHWARTZ, SPAETH | 31 | The filing names two people of one household and no record says which of them gave |
| HABER, JAMES, 133 E 80th St, New York | 7 | A second James Haber after a move, in the first one's ZIP; no filing says which of the two gave |
| TUCHIN, MICHAEL, Hackman Capital, 4060 Ince Blvd, Culver City | 1 | $10,000 to UDP, 2023-01-24. It had been joined to the KTBS Law attorney as a slip of UDP, but the same name files with Hackman Capital at three other committees in 2021, never with KTBS; nothing shows which Michael Tuchin gave (the random sample of 2026-12-19) |
| Total | 92 | |

Do not look up private people's home addresses to settle these; use the filings themselves and professional or
official pages.

## Decisions worth knowing

- Occupation categories: `data/rules/occupations.csv` (4,097 rows on 2026-12-19, each with its source: the texts
  read by hand on 2026-11-11 and in the September 2026 pull, and the rows of the older files and word lists it replaced; no row
  written by `categorize.py` is in it yet). A text not in it has no category (no guess from its last word, no OTHER) and is listed in the new-occupations report.
- New occupations get their category from `categorize.py`: one Sonnet call per batch, the reviewed rows as
  examples (2026-12-16). A row it writes gives a category and nothing else, and its source starts with
  `categorize.py` and says the owner has not read it; it applies at the next `clean.py`, is never shown to the
  model as an example, and a row a person writes over it wins. The model is offered no category that is a work
  status, and a text filed in an employer box, or in an occupation box `clean.py` did not show as that job, is
  not asked: a row would read it otherwise there (it split BANAFSHE, PAYUM in the first build). `clean.py` writes
  that fact in `new_occupations.csv` (`read_otherwise`, 2026-12-16, branch 35); `categorize.py` replays no step. Unsure, or not
  asked, means no row: the text stays in `new_occupations.csv` for a person. The 94% of 2026-12-13 was for the
  2,605 texts on which two orderings agreed (a second reading took the other 395); how often the one call gives the reviewed
  category is not measured yet. `docs/decisions_archive.md`, "Branch 10: categorize.py asks once (2026-12-16)".
- The reviewed name corrections apply before matching (a name row also gives the reviewed entity type, in its
  `entity_type` column), and the reviewed filing corrections are written once, first, on the filed boxes, and read
  as filed text: a corrected employer is proof for matching, and no later step writes over it.
- What a work text means is one table, `data/rules/occupations.csv` (text, occupation, status, category, source),
  read for both boxes; which texts name a company is `data/rules/employer_rules.csv`. `read_work` reads each filing
  from its own two boxes by lookup (2026-12-16, `fec/cleaning/work.py`): an employer text with a row of
  `occupations.csv` is a job, a status or nothing, unless a row of `employer_rules.csv` names it (in the employer
  box any joining row, a donor's own too; in the occupation box a `rename` row); a text with no row is a company
  in the employer box and a job, as filed, in the occupation box; one or two characters, no letter or an email
  name nothing; the filer's own name says self-employed, and with a title or a legal form (JO DOE MD, JO DOE M.D.,
  JO DOE, P.A.) it is the practice, as filed (2026-12-25); `&` reads AND in both boxes; a status is read by
  `_read_occupation` only as its own letters (SELF EMPLOYED, SELF-EMPLOYED); a slip (RETIERD) is a row (2026-12-20). The status is the first the boxes state of retired, not employed, self-employed (a row's status,
  or a wording or category that is one); else none. The occupation is the
  occupation box's job, else the employer box's. A text with no row has no category and is listed in
  `new_occupations.csv`. A new spelling that should read otherwise (RETIRED FROM ACME, SELF - ACME LLC, a company
  filed as the occupation) is a row: no pattern in code reads it.
- A category is a field (REAL ESTATE, LEGAL) or a rank (EXECUTIVE / C-SUITE, MANAGEMENT), read from the text of
  each filing. One person can file CEO one month and REAL ESTATE the next: both are kept, neither is an error.
- `read_work` writes working columns only for the employer: `_company`, the company each filing names whatever its
  status (matching reads it, so a retired filing's company is proof), `_employer_text` and `_work_status`. One
  function after matching, `resolve_employers`, writes `contributor_employer`, `employer_status` and
  `previous_employer` once each (2026-12-16, branch 35): a donor's own company rows (`anchor_sub_id`) apply there,
  also to an employer text that names no company for anyone else (SCULPTOR, NM: read from `_employer_text`, since
  only the donor key, known after matching, says it is a company); the previous employer is, in this
  order, a held filing's own company, a reviewed row's, the filing's own, the donor's last earlier one. It writes `employer_status` (2026-12-16, branch
  34: only what the filing states, `retired`, `not_employed` or `self_employed`, else empty, and always empty for a
  committee or an organization: the employer column says whether a company is filed, `entity_type` what the filer
  is), moves a retired filing's company to `previous_employer` and keeps a company on every filing that is not
  retired or not employed. A committee or an organization has no occupation category.
- A person's name holds no period, in the name and in its two boxes (`names._read_name`, 2026-12-14): PHILIP H. and
  PHILIP H are one spelling. A reviewed name in `data/rules/` is written the same way, and a reviewed committee
  name has no legal form (DAVID TRONE FOR MARYLAND). The website may add a period when it shows a name.
- The shown first name comes from the donor's own filings only (2026-12-16, branch 23, the judge's ruling the owner
  asked for): a reviewed `donor_name` row wins; else the first name the donor files most, a short form counted
  for the full name it means when the donor files that too (a `nicknames` row of `words.csv`: BILL for WILLIAM,
  BRAD for BRADLEY; JON filed beside JOHN and JONATHAN goes to the one filed more); a tie shows the longer, then
  the first in alphabetical order; an initial counts only when nothing longer is filed. The middle names filed most follow it, in the spelling filed
  most; a nickname in brackets is not shown (JAMES (JIM) shows JAMES; 2026-12-24). A middle initial makes no spelling fuller: between BARRY and BARRY A the one filed
  more shows (2026-12-20). STEPHEN and STEVEN,
  PHILLIP and PHILIP, FREDRIC and FREDERICK are two spellings (`first_name_spellings`, which matching reads like
  `nicknames`): the one filed more shows, and a short form of one is a short form of the other (STEVE beside
  STEPHEN shows STEPHEN). Nothing is counted over other donors, so no stranger changes a name; a given name with no
  first word stays as filed. A donor filing two first names that no row links (one name, or one full name shared:
  DAN and DANNY are linked) is listed in `data/reports/name_forms.csv` (HAL 266; HALLEY 1; 22 donors on 2026-12-19, 20 of them a surname filed in the first-name box; a donor with a `donor_name` row is listed too, marked `reviewed`, so a second person's name filed later at the house shows: 210 such donors), most money first, until a `donor_name` row or a
  `nicknames` row decides; a `nicknames` row is a matching row too, measured before it is added. The name each
  filing filed stays in `data/raw/contributions.csv`, by `sub_id` (the cleaned file's `contributor_name_filed`
  went with branch 34).
- One donor is shown under one name. Code shows the form filed most; it never folds a
  middle or maiden name into a longer form (2026-12-20). Anything else takes a reviewed
  `donor_name` row of `identity_rules.csv` (JOEL and YOEL, DAVID and J DAVID, a name filed once): one row
  per donor, named by one of their filings (`anchor_sub_id`), later filings included. A donor has one name, always
  (the owner, 2026-12-16, branch 35): forms the code does not join show the form filed most (a tie: the longer,
  then the first in alphabetical order), and a quality gate stops on a donor with two names instead of
  choosing. The 12 donors that kept a fuller form filed once or twice were read against their filings to every
  committee (FEC API, 2026-12-16): all 12 are one person each, so no row was needed and none was held (84
  held filings, as before)
  (`docs/decisions.md`, "Branch 35"). A hold group shows its latest
  filing's name on all its filings (2026-12-20, `name_hold_groups`), written by `clean.py`; the filed name stays in the
  raw file.
- A filing under a network's name (POLITICAL NETWORK, LA VALLEY) is a person's only when the receiving
  committee's record of the earmark names that person, or, with no earmark to read, when it carries a street, an
  employer and an occupation that person files, at a house where only that person files that work; otherwise it
  is held (2026-12-19: LA VALLEY to COMANOR and DE TOLEDO, SEATTLE held). Each is a reviewed row; no pattern in code
  reads a network name.
- The committee that receives an earmarked gift reports it too, under the name it holds for the donor, with the
  same day and amount and an earmark memo. That record settled DENNIS and ISHOFSKY on 2026-12-14: read it
  before holding a filing as a joint name.
- An empty occupation has the category of the status the filing states (RETIRED, SELF-EMPLOYED, NOT EMPLOYED),
  else NO OCCUPATION, never OTHER (2026-12-14, 2026-12-16): OTHER is a job that fits no category.
- Leaders and key accomplices are one file, `data/reference/leadership.csv`, and one table, `leadership`
  (2026-12-16): one row per person and committee, `is_leader` and `is_key_accomplice`, the person's name, city and state (`city`, `state_code`, back from the old files on 2026-12-19; no street address), card text
  and image. As in the owner's schema v1.3 it is not linked to donors (no `donor_key` in the file, no `donor_id`
  in the table; the owner, 2026-12-16: the donations need not show who is a leader). No donor row is made for a
  roster person, and `clean.py` does not read the file.
- Addresses are aligned once, after matching, by donor key (2026-12-16, `align_donor_addresses` in
  `fec/cleaning/addresses.py`). Before matching each filing's address is read alone
  (`clean_addresses`: standard form, where a direction glued to a number is split, W78 is W 78TH; ZIP5, the address
  rules, a ZIP of another state): nothing there compares two
  filings, so an address spelling never decides who a donor is. The pass by donor, in order: the ZIP by city, the
  street spelling, the street type, a house number filed alone, the unit, the city. Every key starts with the
  donor key, so the pass cannot change one; it runs on every donor with a key, never on a filing abroad.
  One donor's house, in one ZIP, under spellings that read alike (`get_street_reading`: a direction moved, a number
  written as a word, CIRCLE for CIR, SAINT for ST, SAW MILL for SAWMILL, 35-11 for 3511, 25A for
  25 A) takes the spelling the donor files most, the longer at a tie, then the first in alphabetical order.
  The house number is read apart from the street: 200 E 83RD ST and 2008 E 3RD ST are two houses, and a number
  split by a space (10 17 GREENTREE DR) is not joined to 1017. The city is the one filed most at the house, a
  USPS city of the ZIP before any other, however often filed. Two streets that do not read alike (E and W,
  another type, another name) are never joined in code: `geocode.py` lists them in `address_review.csv` (`reason`
  `two_streets`) with the distance of their map points, and a reviewed address rule decides. A pair or an address
  read and left as filed is a `left_as_filed` row of `data/rules/address_rules.csv`, so the report holds only
  what is still to be read.
- Proof reads a street by the same `get_street_reading` (2026-12-16), and a street filed without its type is the
  same street filed with it (`share_street`: 19539 TULSA and 19539 TULSA ST); two types (RD and CT) are two
  streets, and a house number filed alone proves nothing.
- An address rule reads the filings as they stand in standard form before any rule (2026-12-15), so the order
  of the rows does not matter and no row is written against another row's result. A row with `match_sub_id`
  names that filing alone; two rows that write one cell of one filing stop the run; a row that matches nothing
  or changes no cell is logged. A second street line is a unit when it starts with a unit word (FL 4 is a floor,
  in Florida too); a line that is the filed city or state, word for word (2026-12-20: a cut place such as TEAN NJ is a reviewed row), or names who receives the mail (C/O, ATTN) and a placeholder
  (NONE, HOME) are emptied; anything else stays as filed, and only a reviewed row (`unit` `[CLEAR]`) empties it.
  A filed city is read as a USPS city of its ZIP only when its letters are that city's, or a `city_spellings` row of
  `words.csv` writes it so (PBG, STAMFOTD; 2026-12-20): no slip, initial or shortening is read in code. "Is this city in this ZIP" is `is_city_in_zip` in `fec/cleaning/addresses.py`, the one definition. The state is
  settled against the ZIP inside `addresses._standardize_address`, before the rules (2026-12-16, branch 35): a ZIP of another
  state gives its state when the city is in it, else the ZIP is cleared; a rule then has the last word, and
  matches the settled state and ZIP. The cleaned file holds five-digit ZIPs only (a quality gate), so no later
  step cuts a ZIP to five.
- A filing is abroad when it was filed with the state ZZ or when a `foreign` row of `address_rules.csv` names it
  (`match_sub_id`), and by nothing else (2026-12-16): `mark_abroad`, the first address step, gives it ZZ and no
  ZIP, no later step reads it, and `geocode.py` gives it no map point. No city or country list guesses it: a new
  filing abroad filed with a US state reads as a US address, shows in `address_review.csv`, and needs its row.
- Two fills from the donor's own filings, agreed by the owner on 2026-12-15, both steps of the pass by donor key
  since 2026-12-16: a ZIP left blank, or one USPS does not give the filed city, takes (with its state) the one ZIP
  of that city the donor files at the same house, when it is filed as often or more, and a house number filed
  alone takes the donor's one street at that number in that ZIP.
- One kind of decision has one file (2026-12-15): a name's reviewed type is the `entity_type` column of
  `identity_rules.csv` (on a `name_fix` row), and a committee the FEC registers under two names is one row there per old name
  (no `merge_keys` row names a committee); a text that is a work status is a row of
  `data/rules/occupations.csv` (its `status` column), never a company rename; an address of one filing is a row of
  `address_rules.csv` with `match_sub_id`, so `filing_corrections.csv` holds only the work cells. The FEC's own
  entity type, contributor ID and image number are columns of `data/raw/contributions.csv`; the database's
  `zcta_state_rel` table is filled from `zcta_county_rel.csv` (a county's FIPS code starts with its state's).
- In the geocode cache, `source` names who placed a point and `lookup_status` says how the last lookup one by one
  ended (`found`, `not_found`, `transient_fail`); an address no lookup found is not asked again, takes a Census
  point when the Census gives one, and is listed in `address_review.csv` until then (2026-12-15).
- A stored name is shown in capitals only when its word is in `name_acronyms` of `words.csv`; no rule guesses
  an acronym from its letters. The list `display_names` of `words.csv` changes capitals only (ActBlue), never the words
  (2026-12-15).
- The loader puts every row in through one function, `insert_rows` (`fec/database/tables.py`, 2026-12-16), and
  reads a filing's company and previous employer as `clean.py` wrote them: it decides nothing about them again.
  A company is inserted with its office, after the addresses. Each table's ID is its row number after sorting by
  its natural key (`number_rows`), set in pandas before the insert; foreign keys are matched in pandas (`find_ids`);
  names, places and work are written in normal capitals as they are inserted. Each address carries one map point, set by
  `geocode.py` with one rule for homes and offices: the maps' point, else the first point `employer_locations.csv` gives
  that address (2026-12-24); the loader stops on an address with two (2026-12-20). Before COMMIT every filing is
  read back and must equal the cleaned file: donor, committee, date, amount, campaign, address, company and job
  (`check_loaded_filings`, 2026-12-26); an address or a job of another donor does not join, so it stops the load too.
  Else the load rolls back. One transaction, no staging table (the owner, 2026-12-16: a night load of under 3 minutes).
- Schema v1.5 keeps `identity_status` on donors and in `giving`. The loader checks the confirmed individual
  filing-to-key map against `donor_keys.csv`. Held receipts stay in the ledger and out of donor stats
  and profiles. Before commit, the loader verifies previous employer and employment status for every
  filing, then checks the refreshed profile totals and receipt coverage. The CSV format stays unchanged.
  `zip_centroids.fetched_at` is the load time.
- The Nominatim settings (`NOMINATIM_URL`, `NOMINATIM_USER_AGENT`, `NOMINATIM_DELAY_SECONDS`) are optional and
  documented in the README.

## Company names (2026-11-13)

- An `&` in a company name is written `AND`, in filed names and in reviewed names alike, so one firm has one
  spelling (KIRKLAND AND ELLIS LLP). A reviewed name is shown exactly as its row writes it
  (S&P GLOBAL keeps its `&`; 2026-12-24), so a row writes KIRKLAND AND ELLIS LLP, not KIRKLAND & ELLIS LLP. The website and the
  chatbot treat `&` and `AND` as the same word when they search.
- Code never decides that two names are one company, across donors or within one (2026-12-14): it tidies
  punctuation, and after every `clean.py` it lists in `data/reports/employer_spellings.csv` the names that may be
  one company: a legal form apart, or one donor's two names a slip apart or one starting with the other (ARDEA,
  ARDEA PARTNERS). A reviewed row decides: `spelling` joins, `apart` says they were read and stay two. No rule on
  the text is safe: of 594 shorter and longer pairs read, "the longer wins" was wrong 60 times and "the one filed
  more" 205 times.
- Before writing a row for a shorter and a longer name, read that donor's filings: the longer one can be the same
  firm, a unit of it (WELLS FARGO ADVISORS), a firm renamed (CBIZ MARKS PANETH), another firm, or the name with
  text glued to it (GIBBONS PC 1 GATEWAY CTR). 52 pairs wait in the report (2026-12-19). A row
  a model proposed says so in its source ("proposed 2026-12-14, not yet read by the owner").
- One decision is one row. A row with `anchor_sub_id` holds for that donor in all their filings: the same
  donor writing the same text means the same firm.
  CAPITAL GROUP is one row for every filer: all six donors who file it are at the Capital Group Companies.
- `employer_rules.csv` has three actions (`apart` is described above). `rename` (the older rows) also says the text is a company.
  `spelling` only joins spellings of one firm that differ by a legal form, spacing,
  punctuation, a short form or a typo (GOOGLE LLC, GOOGLE; NYULANGONE, NYU LANGONE; RAYMKND JAMES, RAYMOND JAMES).
  Names one letter apart that can be two organisations stay apart (AES and ARES MANAGEMENT, STAMFORD and STANFORD). Spelling rows are not evidence that
  a text names a company, so they do not change how the work fields are read.
- Kept apart on purpose: generic names that different organisations share (LEGAL AID SOCIETY, EAR NOSE THROAT
  CENTER, COMPASS, BAIN, FORBES, HEALTH FIRST and 50 more). R-PAC and ADVOCATE BROKERAGE have no global row for
  their legal forms: the donor identity review of 2026-10-24 read them as filed. Add a `spelling` row only after
  reading who files each spelling.
- Offices follow the reviewed names in code (`clean_employer_offices` in `fec/cleaning/companies.py`, run by `clean.py`
  since 2026-12-16): when spellings join, their office rows join, one row per address, and the reviewed name's own
  primary office stays primary. `data/output/employer_offices_cleaned.csv` holds, for each company the filings
  name, its primary office when its `address_trust` means `publish` (list `address_trust` of `words.csv`), in the
  standard form of the filings (unit in `street_2`). `data/reference/employer_locations.csv` needs no edit for a join.
- An organization or committee keeps its whole name in `contributor_last_name` and no first name, written once by
  `read_names` with its name (2026-12-16, branch 35); the loader no longer fills it.
- `data/reference/us_states.csv` is the one list of states: code, name, territory mark and map bounds. The
  database loads its first three columns. It holds the five territories (filings come from PR and VI). Their codes are the Census Bureau's:
  https://www.census.gov/library/reference/code-lists/ansi/ansi-codes-for-states.html
- `data/reference/zcta_county_rel.csv` gives each ZIP area one county (2026-12-15), so the chatbot can answer for
  a county or for New York City's five. The `giving` view names it in its `county` column. A ZIP area in several
  counties takes the one holding most of its land, so a filing near a county line can be named for its
  neighbour. ZIPs of one building or a post office are in no ZIP area: their county comes from the GeoNames postal
  codes, the source of their centre (`source` column). See "The county of each ZIP, 2026-12-15" and "The county of a ZIP outside the ZIP areas (2026-12-15)" in
  `docs/decisions_archive.md`.
