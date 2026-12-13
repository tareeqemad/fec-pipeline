# Notes for Claude sessions on this project

The owner writes in Arabic. Read this file before changing anything.

## The owner's rules

- Reply in Arabic: the outcome first, short tables, no em-dashes or arrows. The last message must stand alone.
- Work on a branch. Merge into `main` only after the owner says "ادمج", with `git merge --no-ff`, then push `main`.
  Never open a pull request unless asked.
- Never put a key in chat or in the repository. Keys live in `.env`, which is not committed.
- **Never merge two people unless it is proven.** A wrong merge is worse than an open filing. When the owner of a
  filing is in doubt, the filing is held (`identity_status` `held`) and counts toward nobody.
- **Never change the job a donor filed.** The occupation is given a category. A reviewed row in
  `data/config/occupation_corrections.csv` may fix its spelling, write out an abbreviation, or give one wording to
  the same job (REAL ESTATE INVESTMENTS, REAL ESTATE INVESTOR). No row may guess a job the filing does not name.
- Every reviewed decision is a row in `data/rules/`, with where it comes from in its `source` column. A link to
  the FEC's individual-contributions page names its periods (`two_year_transaction_period`, 2020 to 2026 for all
  the data, and an earlier one when the filing it shows is older): with none the page searches every year and can
  time out (2 of 23 links tried on 2026-12-06 did).
- No word list and no table of patterns inside the code. They belong in `data/config/` or `data/rules/`.
- Simple code: no clever tricks, no added layers, no dense one-liners. Clear function and variable names.
- No AI model inside `clean.py`, `geocode.py` or `loader.py`: they read files only, so a run gives the same output
  every time. A model may only propose rows of `data/rules/`, outside those commands, each row with its source
  (`categorize.py`, decided by the owner on 2026-12-13). A model never merges or separates donors, never reads a
  name or an address, and never changes the text a donor filed.

## How the project runs

Each command at the root only calls `main` in its stage's `pipeline.py`. Each `pipeline.py` lists its steps, in
order, in its docstring: start reading there.

| Order | Command | Stage | Reads | Writes |
| --- | --- | --- | --- | --- |
| 1 | `python pull.py C00797670 --period 2026` | `fec/pull` | FEC API | `data/raw/contributions.csv` (adds new filings, drops those the FEC replaced) |
| 2 | `python clean.py` | `fec/cleaning`, `fec/matching` | the raw file, `data/rules`, `data/config` | `data/output/contributions_cleaned.csv` (with `employer_status` and previous employers), `data/cache/donor_keys.csv` |
| 2b | `python categorize.py`, then `clean.py` again | `fec/categorize` | `data/reports/new_occupations.csv`, the Claude API | rows of `data/rules/occupation_categories.csv`, `data/reports/categorized_occupations.csv` |
| 3 | `python geocode.py` | `fec/geocoding` | the cleaned file, `data/cache/geocode_cache.json` | latitude and longitude columns, `data/reports/address_review.csv` |
| 4 | `python loader.py --reset` | `fec/database` | the cleaned file, `data/reference` | PostgreSQL, rebuilt from scratch in one transaction |

`resolve.py` went on 2026-12-12: it read no coordinates, so `clean.py` sets the employer status and the previous
employers itself (`resolve_employers` in `fec/cleaning/work/previous_employer.py`) and runs the checks once.

Names: `read_` reads a file, `load_` writes to the database, `apply_` applies reviewed rules, `clean_` is a
cleaning step. A name starting with `_` stays inside its file.

## Checking a change

- `ruff check . && ruff format --check .` and `python -m pytest -q tests` must pass.
- `tests/test_golden.py` runs clean on 8,862 filings of 1,074 whole donors in about 10 seconds and
  names every cell that changed. It is the fast check, not the proof: a rule that touches no donor of the sample
  passes it, so the full run and the byte comparison below stay required. After a change whose differences were
  read and accepted (a rules edit included), rewrite the accepted output with
  `python tests/fixtures/build_golden.py --expected`.
- Run steps 2 and 3 and compare `data/output/contributions_cleaned.csv` with the one on `main`. Every difference
  must be explained to the owner before a merge. Unexplained differences mean the change is not done.
- For the loader, compare the database content by what each row names (donor key, address, company name), not by
  internal IDs: the IDs change whenever rows are inserted in another order.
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
| Docstrings (`D`, convention `pep257`) | PEP 257: https://peps.python.org/pep-0257/ |
| Every `zip()` says `strict=` (`B905`) | PEP 618: https://peps.python.org/pep-0618/ . `strict=True` where both sides come from one frame; `strict=False` with its reason in the two places that pair unequal sides on purpose |
| Likely bugs, hidden built-ins, loop variables (`B`, `A`, `PLW2901`, `RUF`) | The rule pages of Ruff: https://docs.astral.sh/ruff/rules/ |
| One thing is written once | The owner's rule in this file ("no word list inside the code") and the rule of 2026-11-29: one CSV for one purpose |

Left out on purpose: `PD008` (pandas documents `.at` for one cell), `FBT` (boolean arguments) and `PLW0603` (three
module-level states: the log set up once, the time of the last map request, the time of the last FEC request).

## How the word lists are kept (2026-11-29)

- Every word list is a list of `data/config/word_lists.csv` (58 lists, 1,432 rows) and is read with `words()` or
  `ordered_words()`. Six one-column files (roles, sectors, job titles, their main and extra words, category
  names) were folded into it, and `read_set` went. A test checks that the file has three fields on every row and
  no word twice in a list. A list name the file lacks stops the run: it used to give an empty list, which
  switched a rule off without a word.
- A legal form is written once, in the list `legal_forms`, with its source in the note: the corporate forms from
  the Model Business Corporation Act 4.01 as Vermont enacted it, LLC, LP and LLP from the Delaware Code, PLLC and
  PC from New York law, PA from the Florida Statutes; APC, APLC and PLC have no statute read and are there
  because filings end in them. `fec/vocabulary/legal_forms.py` builds the rest from it. Before, seven lists
  named the same forms in 95 rows; now five lists hold 40 rows. `employer_key_suffix_words` (3 rows), a list
  `legal_forms.py` read, went with the loose key on 2026-12-07.
- The loose key that compared two employer texts (`employer_text_key`) went on 2026-12-07, with its table of
  abbreviations. It answered one question, in `fill_occupation_from_donor`: does the occupation repeat the
  employer? Of the 62,630 filings it was asked of, none does, with that key or with `company_spelling_key`, which
  asks it now: `_settle_same_text` has already settled such pairs.
- A text that only spells a status (`status_spellings.csv`, `retired_words`) names no company: the list
  `status_slips_beyond_rule`, which repeated five of them, went.
- The words that are no answer: `missing_values` (a box emptied when it is first read), `refusal_employers` (an
  employer box that names nothing; `placeholder_employers` and thirteen refusals of `not_real_employer_own`
  joined it), `skip_employers_own` (`employer_status_values_own` joined it). A word of `missing_values` is
  written in no other list: the sets built in `fec/vocabulary/work_words.py` include it.
- The job words: `jobs_as_employer` is one list for what were `occupation_as_employer`, `job_title_as_employer`,
  `self_employed_occ_as_emp`, `job_titles` and `job_words`. Kept apart, each for a measured reason: `roles` (its
  words are also read as the first word of a described role: merged, a company named MANAGEMENT ... became a
  committee), `sectors` (a field empties the employer, a job moves to the occupation), `job_title_main_words` and
  `role_nouns` (a company one letter from a title head was read as a slip of it: with PARTNER among the heads,
  GARTNER was no employer; that one-letter rule went on 2026-12-07, it read no text of any filing, and the two
  lists have not been measured as one since), and the three style lists of the occupation style rules (`work_fields.py`).
- Donor matching compares two employers by whole words: `normalize_employer` is the company's name without THE
  and a closing legal form (`company_spelling_key`). The old one cut " CO", " INC" and " LP" out of the middle of
  a name (ACME CORP was ACMERP) from a list of its own, which went. Measured on a copy on 2026-11-29: no donor's
  filings are grouped differently and no cell of the cleaned file changes.

## The audit of the cleaned file (2026-11-29)

Every individual filing was read beside what the donor filed. Of 121,393 filings, 93,254 keep both work boxes as
filed; most changes are SELF written out, a reviewed company name, a typo or an abbreviation. Wrong results
found, each fixed where it started (with the second pass below, 1,171 cells differ from `main`: 614 employers,
185 employer statuses, 105 names, 83 occupations, 26 donor keys):

| Wrong result | Filings | Cause and fix |
| --- | --- | --- |
| SCHWARTZ, ALAN shown as ALANAN; LOEWENTHAL, ROD as RODDY | 98 | The longest given name won, even one filed once. A name hardly anyone files that is the usual one plus two letters is a slip (`_is_slip_of`) |
| A field as the employer and the company lost (REAL ESTATE MANAGEMENT, SKY MANAGEMENT CORPORATION) | 7 | A company in the occupation box replaced only an empty employer. A job in the employer box is swapped with it |
| MEDICAL in both boxes kept as nothing | 1 | The same text in both boxes was a job only if a short list held it. The job lists and the sectors decide |
| NOT PROVIDING, NOT SAYING kept as employers | 2 | The refusal pattern knew NOT PROVIDED only; and a refusal read by a pattern now empties the box as one read from the list does |
| A homemaker's employer was NOT EMPLOYED, HOMEMAKER or SELF-EMPLOYED | 60 | Two tables gave a status its employer at two steps. One table, one answer: NOT EMPLOYED |
| PRIVATE, CONFIDENTIAL kept as the occupation NOT DISCLOSED while N/A left none | 16 | Six rows of `occupation_corrections.csv` now clear the box |

Also made whole-word: the donor's own name inside a text (AL was found in ALLENCOMM; no filing was wrong yet).

What the filing itself does not say was put to the owner, who decided on 2026-11-29:

- LAW and MED stay as filed. They were written out as LAWYER and MEDICAL DOCTOR, jobs the filings do not name; one
  donor who files MED is a mediator (her four filings are corrected to MEDIATION, as her other ten say).
- A one- or two-letter employer still names nothing, unless a reviewed rule of that donor says what it is: the
  text is kept aside while the work fields are read (`_short_employer`) and named once donors are known
  (`_name_short_employers`). Seven donors file the full name themselves (NM and NORTHWESTERN, TH and TEAMHEALTH,
  AN, TO, KO, CG): 169 filings have their employer back. The same two letters can be two firms: AN is AMERICAN
  NITRILE for one donor and ADVANCE NUTRITION for another, so such a row is never written for everyone.
  Not named, for want of proof: GB (12 filings of one attorney; a firm with those initials exists, nothing ties
  him to it) and TO of one other donor.
- INDUSTRY, DATA, FOUNDATION and DEVELOPMENT alone name a kind of workplace: they joined `sectors`. FEDERAL is
  FEDERAL INDUSTRIES INC for the donor who files both; STATE is the US State Department for the Foreign Service
  Officer who files it.
- Left as they are: the 35 filings with a short occupation (OT, ED, BD, FDE), each open to more than one reading;
  and the 192 filings of 42 donors who say SELF EMPLOYED beside their own company and are `active` because their
  job was found in their other filings, while 467 like them whose job is unknown are `self_employed`. Both
  descriptions are true; one label for both needs a column carried through clean, resolve, the loader and the
  site. Decide again if a count of self-employed donors becomes a figure the site shows.

### Second pass: company names, addresses, donor identity (2026-11-29)

The owner asked for what was left to be decided for him. What was read, what was found, what was done:

**Company names.** One donor filing two spellings of one employer is the proof that they are one company. It is a
rule, not a row per case: `_join_own_spellings` in `fec/cleaning/work/company_names.py`, run after donors are
matched, so it never changes who a donor is.

- Within one confirmed donor, a name that is THE, a legal form or a typing slip away from another takes the
  other's spelling: the reviewed one, else the one that donor files more, else the one more donors file.
- A slip is the spacing, or one letter (two in a name of twelve letters or more, none under seven). A number is
  never a slip. A name other donors file too is a name of its own.
- Nobody else's filing changes. On 2026-11-29 the rule joined 71 filings of 44 donors a slip apart (ACUTIY CAPITAL,
  STIFLE NICOLAUS, JAYNE ANDERSON RUDNICK) and 79 filings of 28 donors a legal form apart (CROSSLAND, CROSSLAND LLC).
- What one donor's filings cannot decide stays apart and is listed, with what parts the names (`apart_by`), in
  `data/reports/employer_spellings.csv` (17 groups on 2026-11-29). A reviewed row decides: 39 rows were
  written in this pass, each with the filings that prove it. Two donors of one family at one firm (VITERBI GROUP, RMS
  INVESTMENT GROUP, ADVOCATE BROKERAGE), a short name one donor uses for the firm that donor also files in full
  (BBR, SABAN GROUP, RIDA, MORGAN: for that donor only), a name cut short by the form, a name filed as often
  each way (the fuller one is kept).
- Kept apart, because nothing ties the filers: ARC, BOLD, COMPASS, COMPASS BUSINESS SOLUTIONS, IDT, JBS, JNS, KCC,
  LEX, MCR, USG, ADAMS AND COMPANY REAL ESTATE, LEGAL AID SOCIETY (two societies in two states); GOLDMAN is the
  Goldman family's own firm, not GOLDMAN SACHS; and four pairs filed once or twice each way by one donor (GOLDEN
  PET, IRA KATZ CONSULTING, KOOLAU LIVING, REGENCY GROUP).
- ADVOCATE BROKERAGE and R-PAC: donor matching still reads their legal forms as filed, as the identity review of
  2026-10-24 found them; the one name shown for Ronald Binday is joined after matching, from his own filings.
- Joining spellings can change the job shown. A donor who files SELF EMPLOYED beside his own company took the one
  job filed at that exact spelling; once the spellings are one company with several jobs, SELF EMPLOYED stays as
  filed (8 filings of two donors).

**Addresses.** Every filing whose state (56), ZIP beyond its first five digits (300) or city (6,113 filings, 320
different changes) differs from what was filed was read beside the filing. Every state and ZIP change rests on a
reviewed row of `address_rules.csv` or on the same donor's other filings at that street; a city is the USPS full
name or the one that donor files most at that street. Found:

- A state typed after the city by its name (BETHESDA, MARYLAND 20817) was dropped only when typed by its code.
- Twelve reviewed address rules matched no filing: the filings they were written for are now filed in the
  corrected form. They went, so the warning means something when it shows.
- Three addresses got a reviewed row (2302 DUXBURY CURCLE with ZIP 00034, KCMO, JAX BCH). `[CLEAR]` also empties
  a ZIP: a rule can say that the ZIP filed belongs to another home.

**Donor identity.** 617 names are held by more than one donor key. Only eight pairs share a home or an employer:

- Five are one person and were merged, each with its filings as proof (`donor_identity_rules.csv`): a founder who
  moved (MY YOGA PRACTICE, METROPOLITAN MANAGEMENT), an owner filing from home and from the firm (WEBSTER LOCK
  CO, JMBM), the head of one small firm (AFFILIATE.COM).
- Three stay apart: SMALL, ALBERT (a family firm, one filing says JR), ROSEN, DAVID (AMI names too many firms),
  and the Meyers couple.
- 62 keys hold more than one cleaned name: each is one person with and without a middle name, or a reviewed
  merge.
- The joint filings of one household (MEYERS, STUART SARA) were held one filing at a time, and four filed after
  the review had gone to one spouse. They are held by name and address now (`hold_address`): ten rows became
  three, and a later filing is held too.

**The load.** The loader's role cannot make a database of its own for a trial (`fec_owner` has no CREATEDB, and
`earthdistance` needs a superuser), so the owner said on 2026-11-29 to load the local `fec_db` itself. `loader.py
--reset` committed in 1m 37s: 227,972 contributions, 20,401 donors, 10,457 employers, 56 states and territories.
The chatbot's `python -m cli check` passed on it, and so did its 86 critical eval cases and the 33 cases whose
checks hold figures from the data. One figure of the chatbot's evals moved with the five merges (the average AIPAC
donor: $6,560.09). The load is one transaction; the data before it comes back with `loader.py --reset` from `main`.

## State on 2026-11-30

Lines of Python: cleaning stage (`fec/cleaning`, `fec/matching`, `fec/vocabulary`) 4,148; database 1,049;
pull 411; geocoding 377; common 354; resolve 139; 6,479 in all (9,912 on 2026-11-10). The owner's target for the
cleaning stage is 4,000. It was 3,981 on 2026-11-15; the 167 lines since are the join of one donor's own spellings
of an employer and its report (`_join_own_spellings`, `employer_spellings.csv`, 2026-11-29) and the name merges
tied to their states (2026-11-19). Option still measured but not done: turn nine small steps into rows of
`filing_corrections.csv` (about 170 lines); it stops fixing new filings automatically.

A fresh clone of `main` runs steps 2 to 4 and reproduces the committed output byte for byte (227,972 filings,
20,339 donor groups, 121 tests; checked 2026-11-30).

The join of one donor's own employer spellings was read pair by pair on 2026-11-30: it changes 147 filings of 70
donors, 28 pairs apart only by THE or a legal form and 46 by a typing slip (ACUTIY, ACUITY CAPITAL). Every pair is
one company. Fifteen joins were decided by a margin of one filing; in thirteen the two spellings are a legal form
or an evident typo apart, so either is right. In two the spelling kept was not the firm's own, and each got a
reviewed row for that donor (2026-11-30): PRINCETON ENTERPRISES for Matt Lester, SIGMA INVESTMENT COUNSELORS for
Denise Farkas, who files the full name nine times herself. Six employer cells changed, nothing else.

## Simplification of 2026-12-07

The owner asked what in the code is more than it needs to be, and which data file is doubled or not needed. No
function or constant was unused (650 checked) and every data file had a reader. What went changes no output: a
real run of steps 2 to 4 gives the cleaned file byte for byte, and a second run on the smaller keys file gives it
again. Lines of Python now: cleaning stage 3,999; database 978; pull 401; geocoding 361; common 329; resolve 135;
6,204 in all (6,479 before). 118 tests.

- Cleaning: the work boxes are no longer emptied by the raw person flag and put back from a copy (the flag is
  wrong for 73,754 of 121,446 people); the status slips are read inside `clean_box_text`; the rule type for a
  garbled first name became three `sub_id` rows; the one-letter job-title rule, which never fired, went.
- Matching: the profile id and the hold group are worked out once per filing; the committee key is one line.
- Database: the four loaders are one file, `filing_tables.py`; `with conn:` does the commit and the rollback.
- Geocoding: one rule for an address abroad (no US state, no map point). Pull: the pace is four plain lines.
- `fec/vocabulary` is four files, `fec/database` nine. `resolve.py` takes no `--apply` (it is ignored if given).
- Data: `employer_key_expansions.csv` and `cyrillic_lookalikes.csv` went (no filing has a Cyrillic letter);
  `fec_source_fields.csv` lost two columns that held one value; `data/reports/` is written by each run and is no
  longer in git; `data/cache/donor_keys.csv` holds only the rows the next run reads (121,392 of 228,031). That
  file is not a cache: without it 177 donors change key and three reviewed merges come apart.

Left on purpose: about 50 lines of branches no filing reaches yet (they guard texts to come); the scores of the
matcher; reviewed rows that match no filing today. Three gaps found then were closed the same day (next section).

## Simplification and the address review of 2026-12-12

The owner's manager found the code hard; every part was measured against common practice. Done (each one checked
by a full run of steps 2 to 4 and the golden test):

- `tests/test_golden.py`: clean and resolve on 8,862 filings of 1,074 whole donors, every cell compared.
- Three slow pandas loops written as whole-column steps (`canonicalize_donor_names`, `_set_city_most_filed`,
  `_separate_network_filings`): `clean.py` takes under 2 minutes (4 to 6 before). Same output.
- Six rare cases of the address parser (98 filings at 54 addresses) became rows of `address_rules.csv`, at the top
  of the file. Same output.
- One donor's spellings never pick a letter glued to a number (866 E8TH ST is 866 E 8TH ST): 12 streets, 12 units.
- `geocode.py` checks every address with the Census batch geocoder and writes `data/reports/address_review.csv`
  (1,705 addresses, 13,249 filings on 2026-12-12; the first 200 cover 71% of those filings). The cache file lost
  three fields no code read and the Census address of exact matches (3.7 MB to 2.6 MB); no entry was removed.

The address review list (`data/reports/address_review.csv`) holds only the addresses no map found: the Census
not exactly, and neither OpenStreetMap nor Google at the house number. Of the first 1,705 the Census did not
find exactly, the other maps placed 1,569: the Census writes them its own way (2165 MAYA PALM DR E), does not
know them (offices, unique business ZIPs such as 10151) or matched another street (2221 PEACHTREE RD NE to
PEACHTREE ST). A Census suggestion is never applied by itself.

How an address of that list is decided (2026-12-12; 34 rows of `address_rules.csv`, 102 addresses left):
- Only from the same donor's other filings, at an address the maps place, and only when one donor files the odd
  form.
- A different house number is a slip only when both forms are filed in the same months (7925 and 7295 BALLANTRAE
  CT). Forms filed at different times may be a move on the same street: FAIRWAY DR, MANDARIN RD, E 63RD ST and
  2243 SUNRISE FLATS ST were withdrawn for that reason.
- The same street and number under another city or ZIP is one building: the maps give its place (525 S FLAGLER DR
  is West Palm Beach 33401, not Jupiter).
- A rule whose street has no house number holds only for the filings it was written for (`match_sub_id`, one row
  each): a rule matches every filer at a street, state and ZIP, and a shared street is the strongest matching
  evidence.
- The row of 2026-10-01 that turned 888 SARBONNE RD into SORBONNE was wrong (the donor files SARBONNE 14 times,
  a neighbour files 900 SARBONNE RD, the Census matches SARBONNE): replaced on 2026-12-12.

Decided by Claude at the owner's word ("take a decision on what is open", 2026-12-12):
- The small files left (`coordinate_checks`, `pull/rows`, `database/input_checks`) stay: each is a whole idea,
  not a slice of its one user. Only files that were a step of their user's job were folded (`text_cleanup`,
  `self_employed`, `occupation_style` into `work_fields.py`).
- `fec/matching` stays a folder of its own. It and `fec/cleaning` import each other, but `clean.py` runs both as
  one stage; moving the folder would change paths everywhere for no change in what the code does.
- The table of filed work pairs is not built: it would need about 300 new pairs read by hand each month and stop
  fixing new filings by itself.
- Geocodio is not tried: the addresses are already above the usual standard (99.6% of cities are a USPS name of
  their ZIP) and it would send them to another company.
- Still worth doing: a measured error rate of donor matching (no figure exists today).

Measured and not done, so a later session need not try them again:

- Cleaning addresses the usual campaign-finance way (scourgify, ZIP5, the confident city rule, reviewed rules, no
  per-donor alignment; the Accountability Project's campfin does this): about 220 lines instead of 704, but 19,627
  filings change, the Census finds ours better on 1,539 filings and the trial better on 25, 611 more spellings of
  one address, and the reviewed separation of JACOBSON, STANLEY is joined (the run stops).
- scourgify alone for the street: it fails on 4.7% of the 25,452 distinct US addresses, so our parser stays.
- Removing the per-donor alignment: the Census finds it right on 359 filings and wrong on 25; it stays.
- A street key for matching and the per-donor choice moved after matching (by donor_key, not name): the city
  follows what the donor files most on 42 filings against 3, but the code is not shorter (722 lines), four streets
  get worse, and six donors change group (GOLDSTEIN, ALBERT and RUBEN, BRUCE split wrongly). Several pairs score 45
  against a threshold of 50, so any change before matching flips them. Counting name rarity by ZIP instead of by
  profile joined the reviewed separation of WEINBERG, BARBARA. The patch is not kept in the repository.
- Splink or another library for donor matching: the matcher is a hand-weighted Fellegi-Sunter model, stricter than
  the known projects; what it lacks is a measured error rate.
- Of the 704 lines of `fec/cleaning/addresses`, 490 are code. A large cut needs an outside service that returns the
  standard address and the point together (Geocodio: 2,500 lookups a day free); not tried, it needs an account.

## The rule gaps closed on 2026-12-07

The owner asked for a second look at three gaps, each proved from a source. 120 filings changed, each one read.

- **Committee names.** A committee merge used to list the filings it applied to, so filings pulled later kept
  the old name. The FEC registers each of these committees under one number with both names (`/committee/{id}/`
  and its history): a row now holds for the whole key and for later filings, and the `sub_ids` column and its
  code went. Changed: 7 filings of ANDY BARR FOR SENATE, INC. took the full name; 1 filing of SUN POLITICAL ACTION
  COMMITTEE joined its donor. One SUN filing carries the number of KWEISI MFUME FOR CONGRESS, a slip in the
  filer's report: name and address are SUN PAC's.
- **GINDI.** Two `separate` rows named GINDI, ISAAC S; the filing reads `S.` and a cleaned name keeps the period
  a donor files. The rows now match. The two men were apart already.
- **Joint names.** Ten names of two people (LERNER, HARRYGLORIA; RUB, BENY MARTA and eight more, 26 filings)
  stood as donors of their own while the same case elsewhere (MEYERS, MORRIS) is held. They are held now by name
  and address (`hold_address`): 86 filings are held. In seven of the ten both people also file alone.
- **Sources.** Every row of `filing_corrections.csv` has one: the filing itself and, where the row rests on
  them, the donor's other filings (`data/raw/contributions.csv sub_ids=...`), or the page. The two CHENG, ALINA
  filings from the Good Health address give no employer now, as KELLOGG, SARAH's: the address alone had been
  read as her employer.
- **Previous employers.** Of the 77 rows with no source, 67 have one: the donor's own FEC filing (30 from the
  donor's street), an official or professional page that was opened and read, or both. Seven rows were wrong or
  unproven and were corrected from the donor's own filings: HANERFELD (WEST CREEK CAPITAL, not ORKNEY PARTNERS,
  which is his street), DASKAL (LEGACY HEALTH SERVICES), MARGOLIN and COHEN, LEONARD (self-employed), BORSUK
  (MIDSTATE RADIOLOGY ASSOCIATES), RICH, MARTIN (cleared: the employer was Richard Martinson's, whom the FEC's
  name search returns for RICH, MARTIN) and ROBERTS, ALEXANDER (cleared: another man files TIGER MGMT).
- **Not proven, left as they were, with no source:** SNYDER, JEFFREY (CRT MANAGEMENT); SORBARO, SHERYL; STIER,
  SETH; WEINER, MICHELLE (no trace of a Lein Management anywhere). No FEC filing in any state since 2004 and no
  page that can be opened names the employer. Shown only in part: EICHEL, ENGEL (Belo), LAHR (he built
  pharmaceutical companies; the name is not given), MILSTEIN, SHERMAN (he is the name for service of process,
  not the CEO).
- A second search the same day settled six more: MILLER, KENNETH is proved by an SEC exhibit (co-founder of
  Long, Miller and Associates, Greensboro); AVIDAN was corrected to THE AVIDAN GROUP, his own firm (BAG
  INVESTMENTS is named nowhere); BERGER, DAVID, MEYERS, ROBERT and SNOW, JEFFREY were cleared, because the
  employer is filed by another man of the name from another place. Four filings lost a previous employer.
- The FEC's name search is full text: RICH, MARTIN returns MARTINSON, RICHARD. Check the name and the street of
  a filing before it is taken as the donor's. A filing from another street in the same ZIP is not proof (TALLES).

## Pull and identity check of 2026-12-06

**Pull.** UDP: 59 new filings of September 2026 ($1,383,137.48 net; two are negative lines from committees).
AIPAC and DMFI: none, and no amended report since 2026-11-14. The three committees' pre-general and post-general
reports (to 2026-11-23) are received but not yet in the processed data `pull.py` reads; in 2026 that took 25 to
47 days. To see whether anything is new without changing a file: the count and newest date per committee and
period (`/schedules/schedule_a/` with `per_page=1`) beside the raw file, and the reports received (`/filings/`).
After the pull: 228,031 filings, 19,654 individual donors, 20,348 donor groups loaded.

Kerry Vickar's eleven earlier retired filings took the previous employer LKV MANAGEMENT LLC: his latest filing
now says retired.

**Is any donor two people?** The owner asked. Every confirmed individual donor (19,638) was sorted by what its
filings share: 17,776 one street, 1,132 a real employer, 70 one street typed two ways, 56 a reviewed rule, and
604 the name and the place alone. The matcher joins those 604 in two ways: the same cleaned name in one city and
state is one profile before any score; and a name with at most two profiles joins across two cities of one state
on the rare-name bonus (LANDAU: state 10, rare name 35, one side retired 10; the threshold is 50).

The pipeline's own filings cannot tell a move from a namesake. The FEC's filings to every committee can: for a
name and a ZIP, `/schedules/schedule_a/` with `contributor_name` and `contributor_zip`, one period at a time.
Two addresses filing in the same years, each with its own work, are two people. One address ending as the other
begins is a move.

- Read here: the 32 donors whose work conflicts between two addresses, and the 75 most common names. Read
  against the FEC: 18 donors.
- Five are two people and got a `separate` row; 12 filings moved to a donor of their own: COHEN, RICHARD (New
  York), LANDAU, DAVID, FRIEDMAN, JONATHAN, WEINSTEIN, DAVID, JACOBSON, STANLEY.
- Left joined, because the FEC shows the same work at both addresses or one address ending as the other begins:
  EPSTEIN, ROBERT (Austin; PCM at both, retired from both on one day), COHEN, MARK (Miami Beach), SCHWARTZ,
  MICHAEL (Glenview), COHEN, ROBERT (Boca Raton), DAVIS, LAURA, GROSS, LAUREN, COHEN, CHERYL, FRIEDMAN, JERRY,
  EISENBERG, RUTH, GOLDMAN, STUART, FINKELSTEIN, HARVEY, STONE, SUSAN, KASS, MICHAEL.
- The other 599 were then read against the FEC as well: 1,100 lookups of a name at a ZIP, the four periods in
  one request, 137 minutes at 15 requests a minute. For 454 donors no two addresses file in the same years (one
  ends as the other begins, the same employer is filed from both, or it is one street typed two ways). For 145
  two addresses do; each was read.
- One of the 145 is two people: HABER, JIMMY (New York). 252 E 78th St and 145 E 57th St file BLT Restaurant
  Group and Juno Investments; 30 E 71st St files Point72 Asset Management in the same years. Both men file as
  James and as Jimmy, so four `separate` rows keep 30 E 71st St (six filings) as its own donor.
- The second man moved to 133 E 80th St in 2024: one gift of 2025-10-20 is filed from both of his addresses.
  That street is in the first man's ZIP, and a name is split by ZIP at the finest, so his seven filings from
  there are held (`hold_address`) rather than counted for the wrong man. Counting them for him needs a split by
  street. 60 filings are held now.
- The other 144 are one person each: a home and an office, a PO box, a second home, or a move while one
  committee still files the old address. Joined with no proof either way: KAPLAN, ALAN (Greensboro and Roswell,
  Georgia), NEUMAN, CHARLES (Elgin and St Charles, Illinois), FISHER, ISAAC (Miami and Coral Gables), ABRAMS,
  GREG (Calabasas), ANSTEY, JOSEPH (Westport).
- The FEC timed out or held more filings than were read for STONE, SUSAN, LEVINSKY, STEVEN and KRETZMER, PETER.
- 351 donors hold two different filed first names. The 34 that could be two people were read; each is one.
- Seen and left: GROSSMAN at 10516 Starling Way is shown as GABRIELLE while 19 of his 21 filings say GABRIEL.

**Source links.** A link to the FEC's individual-contributions page with no period makes the page search every
year. All 539 such links in `data/rules/` now name their periods, and each was asked of the FEC as the page asks
it: 517 return filings (23 only on a second or third try: the FEC answers slowly). Two got an earlier period too,
for the one filing they show (HELD, JONATHON 2016; WEINBERG, GLENN in Baltimore 2007). Left as they are:

- 7 show nothing with or without periods, because the link names a joint or misspelled filed name the FEC's
  search does not find: BLECHER, LEEMIA; DAITCH, LOREN STUART; GOLDBERG, AMIRAADAM; IRIS, KERRY; MARTUS, JAY;
  MORRIS, ELLENSTU; SPELLMAN, MARC MELISSA.
- 15 time out with or without periods, a search by an initial or by a common name at a ZIP: ERICKSON, S. OSBORN;
  FRIEDMAN, EL; GOLDFEDER, A; HUTSON, L ROGER; JULIS; KLEIN, DANIEL; KREISMAN, DAVID S; LEVINE, J.; MILLER,
  DAVID; NEWMAN, J.P.; OSHER, L.; RICH, ALAN; ROSE, P; SHAPIRO, DAVID; WOLF, A.

### First real run on the owner's machine: what to watch

1. **First real pull, 2026-11-14 (September 2026).** AIPAC: 5,369 new filings ($3,028,232). DMFI and UDP: none yet.
   A second run added nothing. AIPAC's amended reports of 2026-03-30, 2026-04-14 and 2026-05-13 had re-issued
   14,752 filings of September, October and December 2025 and January 2026 under new sub_ids (same
   transaction_id, date and amount; corrected names, addresses and employers). `pull.py` now replaces them, as the
   FEC does: see `data/raw/replaced_filings.csv`. Rules and donor keys followed the new IDs.
2. An amended report can change who a filing names. On 2026-11-14 one held MORRIS joint filing ($1,000,
   2025-09-09) came back as MORRIS, ELLEN alone; the owner decided the FEC's version stands and it counts for
   Ellen. A pipeline stop on a separation pair after a pull means the same: read the amended filing, then decide.
3. New filings bring new texts. After `clean.py`, read `data/reports/new_occupations.csv` (occupations not yet in
   `data/rules/occupation_categories.csv`) and the warnings listed in the README.
4. `geocode.py` looks up only addresses not in the cache; the public Nominatim server allows one request per
   15 seconds, so many new addresses take long. The cache holds paid lookups: never delete it.
5. The README asks for Python 3.12 and PostgreSQL 18; this work was run with Python 3.13 and PostgreSQL 16. The
   schema needs PostgreSQL 15 or later (`UNIQUE NULLS NOT DISTINCT`).
6. Internal database IDs change on every load. Anything that points at a donor must use `donor_key`.

### The 55 open filings

53 filings are held and 2 are unresolved (counted 2026-11-30; the September pull brought four more joint MEYERS
filings), on purpose. Since 2026-12-07 there are 86 held: seven HABER filings (2026-12-06) and 26 joint-name
filings of ten households that had stood as donors of their own. They were researched again on 2026-11-11 and nothing
proves an owner, so nothing was changed. The rows are in `data/rules/donor_identity_rules.csv` (`hold`).

| Case | Filings | Why it is open |
| --- | --- | --- |
| Joint filings naming two people: MEYERS (14), MORRIS (14), BRAVERMAN, ZELDIN, SPELLMAN, SANDERSON, TAUBER, TISHKOFF | 38 | The filing does not say whose money it is. The full FEC record does not either: these are earmarked gifts and FEC carries no running total for them. Earlier decisions by "first-named person" were withdrawn at the owner's request (commit 316767d) |
| GOLDSTEIN, RICHARD, retired, 200 SE Mizner Blvd, Boca Raton | 12 | Probably the Nixon Peabody attorney: his Boca filings stop in 2024-01 and these start in 2024-10 in the same ZIP, three of the same candidate committees, and he files as retired from Chevy Chase in 2025. Not proven: the name is common in Boca Raton. The closest case to proof, if the owner wants to restore one |
| HEALTH, GOOD (Good Health Inc address) | 2 | A company name filed as a person. Eight payments of $1,875 came from that address in 2022 under several names, which suggests one pledge of the CEO, without proof |
| VIOLIN, JON | 1 | Filed once from the address of Joan and George Violin; maybe a slip for JOAN, not proven |
| SEATTLE POLITICAL NETWORK | 2 | No public trace of the name was found |

Do not look up private people's home addresses to settle these; use the filings themselves and professional or
official pages.

### Decisions worth knowing

- Occupation categories: `data/rules/occupation_categories.csv` (3,021 texts; 2,976 read by hand on 2026-11-11, the
  rest in the September 2026 pull). A text not in it takes the category of its last word listed in
  `data/config/occupation_category_words.csv`, else OTHER, and is listed in the new-occupations report.
- New occupations get their category from `categorize.py` (2026-12-13). Measured first on the 3,021 reviewed rows,
  half the table as examples for the other half: Sonnet alone accepted 2,605 (94% the reviewed category), Opus
  settled 395 doubtful texts (78%), 21 were held; $1.68 in all. Of 25 disagreements read, about 7 were the model
  more exact (PACKAGE HANDLER is TRANSPORTATION), 3 the table, and 15 either (a rank or a field). Rows it writes
  start their source with `categorize.py` and are never shown to the model as examples; a row a person writes
  over one of them wins, as any reviewed row.
- Occupation typos are reviewed rows of `data/config/occupation_corrections.csv` (2026-11-15); the code no longer
  learns them from the filings, because one new listed text could silently switch off another text's fix. A new
  misspelling shows in the new-occupations report: add it there as a row with the note `typo`.
- A category is a field (REAL ESTATE, LEGAL) or a rank (EXECUTIVE / C-SUITE, MANAGEMENT), read from the text of
  each filing. One person can file CEO one month and REAL ESTATE the next: both are kept, neither is an error.
  Only an occupation that names no field (`fieldless_occupations` in `word_lists.csv`: BROKER, AGENT, ADVISOR,
  ADVISER, ANALYST, ASSOCIATE) takes the field of the donor's other filings at the same employer, when they name
  exactly one (`categorize_from_donor`; 161 filings of 29 donors on 2026-11-15). The quality gate checks the same.
- The work fields are read once, after the entity type is known.
- Roster people (`leaders.csv`, `key_accomplices.csv`) are read as rows shaped like filings and go through the
  same loaders as the filings.
- The Nominatim settings (`NOMINATIM_URL`, `NOMINATIM_USER_AGENT`, `NOMINATIM_DELAY_SECONDS`) are optional and
  documented in the README.

### Company names (2026-11-13)

- An `&` in a company name is written `AND`, in filed names and in reviewed names alike, so one firm has one
  spelling (KIRKLAND AND ELLIS LLP). A reviewed name with a glued `&` keeps it (S&P GLOBAL). The website and the
  chatbot treat `&` and `AND` as the same word when they search.
- Across donors, code never decides that two names are one company: it tidies punctuation, and after every
  `clean.py` it lists in `data/reports/employer_spellings.csv` the names that may be one company. A reviewed row
  decides. A blanket rule was measured and refused on 2026-11-29: it would have joined COMPASS and LEGAL AID
  SOCIETY, which different organisations share. Within one donor the donor's own filings decide (the second pass
  of 2026-11-29, above).
- One decision is one row. A row with `anchor_sub_id` holds for that donor in all their filings (the `cycle`
  column and its 114 repeated rows went on 2026-11-29; the same donor writing the same text means the same firm).
  CAPITAL GROUP is one row for every filer: all six donors who file it are at the Capital Group Companies.
- `employer_name_rules.csv` has two actions. `rename` (the older rows) also says the text is a company.
  `spelling` (937 rows added 2026-11-13) only joins spellings of one firm that differ by a legal form, spacing,
  punctuation, a short form or a typo (GOOGLE LLC, GOOGLE; NYULANGONE, NYU LANGONE; RAYMKND JAMES, RAYMOND JAMES).
  Names one letter apart that can be two organisations stay apart (AES and ARES MANAGEMENT, STAMFORD and STANFORD). Spelling rows are not evidence that
  a text names a company, so they do not change how the work fields are read.
- Kept apart on purpose: generic names that different organisations share (LEGAL AID SOCIETY, EAR NOSE THROAT
  CENTER, COMPASS, BAIN, FORBES, HEALTH FIRST and 50 more). R-PAC and ADVOCATE BROKERAGE have no global row for
  their legal forms: the donor identity review of 2026-10-24 read them as filed. Add a `spelling` row only after
  reading who files each spelling.
- Offices follow the reviewed names in code (`offices_under_reviewed_names`, at load): when spellings join, their
  office rows join, one row per address, and the reviewed name's own primary office stays primary.
  `data/reference/employer_locations.csv` needs no edit for a join.
- `data/reference/us_states.csv` is the one list of states: code, name, territory mark and map bounds. The
  database loads its first three columns. It replaced two word lists and `state_bounds.csv` on 2026-11-29, when
  the five territories were added (filings come from PR and VI). Their codes are the Census Bureau's:
  https://www.census.gov/library/reference/code-lists/ansi/ansi-codes-for-states.html
- Effect on the output, measured against `main`: 6,261 employer and 374 previous-employer values take the joined
  spelling (11,004 distinct employers become 10,201). 35 occupations of 7 donors change through
  `fill_occupation_from_donor`, which fills an empty or SELF-EMPLOYED occupation only when the donor has one role at
  that employer: joined spellings can add or remove that one role. Three organisations whose own name was joined
  get a new donor key. No person was merged or split; OCHSTEIN's two keys, already joined by a reviewed
  `merge_keys` row, are now joined by matching itself.
