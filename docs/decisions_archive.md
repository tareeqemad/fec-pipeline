# Decisions and reviews: the archive

The dated record of every review of this project until 2026-12-16 (branch 31): what was read, what was measured,
what was decided and why. It was moved out of `docs/project_rules.md` on 2026-12-13, word for word, and out of
`docs/decisions.md` on 2026-12-16 (branch 32), word for word again: no section below was edited. Figures are as of
their date, and many sections describe code or files that have changed since. What holds today, with its reasons,
is [decisions.md](decisions.md), which links to the sections below. A source of `data/rules/` that names
`docs/decisions.md` and a review by its date or title (the address review of 2026-12-12, Company names) points to a
section of this file. Nothing new is written here: a new review goes at the end of `decisions.md`.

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

**Company names.** One donor filing two spellings of one employer is the proof that they are one company. It was a
rule, not a row per case: `_join_own_spellings` in `fec/cleaning/work/company_names.py`, run after donors are
matched, so it never changed who a donor is. (The rule went on 2026-12-14 and its decisions became rows: see
"Employer names, from the root" below. What follows is the record of 2026-11-29.)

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

Decided at the owner's word ("take a decision on what is open", 2026-12-12):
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
- **GINDI.** Two `separate` rows named GINDI, ISAAC S; the filing reads `S.` and a cleaned name kept the period
  a donor files. The rows now match. The two men were apart already. (Since 2026-12-14 no person's name holds a
  period, and the rows read GINDI, ISAAC S again: see "One form for a name".)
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

## The previous employer as of each filing (2026-12-14)

**Found.** `previous_employer.py` took the donor's latest job filing whatever its date, and wrote it only when the
donor's latest working-or-retired filing said retired. For 94 donors that job was filed after their first retired
filing and was written on retired filings older than itself; a cell on a 2022 filing came and went as 2026
filings arrived; 15 retired filings that name their own company (FIT FOR LIFE / RETIRED) showed nothing; and a
retired filing and a job filing on one day (CALMAS, ELLEN, 2026-09-08) were settled by row order.

**Decided.** The previous employer is a fact as of each retired filing: the reviewed row of the donor, else the
company the filing names, else the company named by the donor's most recent earlier filing (a working filing's
employer, or an earlier retired filing's own company), in the order (date, sub_id). Never a later filing; there
is no "retired now" condition. Held donors keep only their own filing's company, as before.

**Effect on the output** (only `previous_employer` changed; no donor key; 846 cells of 195 donors):

| Kind | Filings | Donors |
| --- | --- | --- |
| Gained, from an earlier filing of a donor who was not retired now | 341 | 115 |
| Gained, the reviewed row of a donor who was not retired now | 80 | 6 |
| Gained, the filing names the company itself | 16 | 3 |
| Lost: the value came from a later filing, and no earlier filing names a company | 369 | 60 |
| Changed: the old value came from a later filing; the new one is the earlier company | 40 | 12 |

Checked: deleting each donor's last filing, or the later half of their filings, changes no earlier cell (200
donors with several filings, no reviewed row); the whole file in shuffled row order gives the same column (the
old code gave 25 cells different).

Seen, and left for the owner: most of the 369 lost cells belong to donors who file RETIRED for years and name
one company in a short run between (HAMMER, SUSAN: BRACH EICHLER; MOSS, MARK: SAN DIEGO JEWISH JOURNAL; FRIEDMAN,
AVI: AIPAC). That company is most likely the one they retired from, but nothing earlier names it, so the earlier
retired filings now show none. A reviewed row of `previous_employers.csv` restores it for a donor, from a source.

**Three filings fixed with it**, each read in the donor's own filings (5 employers, 5 statuses, 3 previous
employers change; nothing else):

- `UCLA RETIRED,RETIRED` left `status_spellings.csv`: it threw the company away, while RETIRED FROM DAIICHI
  SANKYO keeps it. ROZENGURT, NORA's two filings stay retired, with UCLA as the previous employer.
- REICH, VERONICA filed REICH AND TRUAX (SEMI RETIRED) / ATTORNEY once, between 8 and 5 filings as a lawyer at
  the firm: a `filing_corrections.csv` row keeps REICH AND TRUAX as her employer. SEMI RETIRED in general is not
  decided.
- SHAMIE, SAM filed SELF EMPLOYED / RETIRED/REAL ESTATE MANAGEMENT four times; the employer box says SELF
  EMPLOYED on all four, and he files SELF EMPLOYED / REAL ESTATE MANAGEMENT between them: four rows make them
  self-employed, the occupation as it was.

## Second look at the retired donors (2026-12-14)

After the previous employer became a fact as of each filing, the open points were measured on the data.

- **The last company or the one filed most?** 529 retired donors have an earlier working filing of their own; 444
  file one company only, so any rule gives the same answer. For 40 the last company and the most-filed one
  differ. Read one by one in date order: about 22 are one firm spelled two ways (MMT and MASSACHUSETTS MATERIALS
  TECHNOLOGIES), about 14 really changed job and the last company is the right one (BERG: FIRST REPUBLIC eight
  times, then STEWARD PARTNERS), 1 is the other way (RUDY) and 3 cannot be told. The rule stays "the last company
  filed before": a rule by count would be wrong for about 14 donors to be right for one.
- **RUDY, RICHARD** has a reviewed row: BASCO. The FEC shows him as CEO of BASCO at the Michigan address until
  2026-06 and retired from 2025-12; KINZIE HOUSE DESIGNS is filed once, in 2026-05, after his first retired filings.
- **Short forms of a donor's own employer.** 20 `spelling` rows, each for one donor who files both the short form
  and the full name with the same work (JGDB and JAFFA GROUP DESIGN BUILD, ETC and EVEREDE TOOL COMPANY, GMU and
  GEORGE MASON UNIVERSITY, PMSCO and PM SEGAL AND CO, MCAN FINANCIAL). 62 employer cells and 13 previous-employer
  cells take the full name. Left apart, because they may be two entities or two names over time: WAYPOINT and
  ADVANTAGE WAYPOINT, LOGS LEGAL NETWORK and LOGS GROUP LLC, AMROCK LLC and AMROCK HOLDINGS LLC, the EMA names
  of MUSCHEL, RPK and RPK DEVELOPMENT, AFC and APPROVED FINANCIAL.
- **MORSE, BRENT.** Four filings say MORENERGY EXPLORATION COMPANY, SELF EMPLOYED. While MORENERGY was a separate
  spelling, `fill_occupation_from_donor` gave them LANDMAN, the one job at that exact spelling. Joined, the
  company has three jobs (LANDMAN, BUSINESS OWNER, OWNER), so the four keep SELF-EMPLOYED as filed and their
  status is self_employed.
- **Three donors suspected of being two people**, read against the FEC's filings to every committee.
  WEXLER, PETER (Palo Alto): one person; 86 filings to 40 committees, engineer and retired from both 1078 Forest
  Ave and 420 Seale Ave, the second street from 2024-05. TANGER, DOUGLAS (Palm Beach Gardens): one person; retired
  at 124 Porto Vecchio Way until 2024-06 and at 126 Via Florenza from 2024-08. SCHLESINGER, SHERI: not proven;
  Santa Barbara files retired in 2026-06 and Beverly Hills files self-employed decorator in 2026-07 and 2026-09,
  and no filing ties the two. A `separate` row makes each address its own donor (one filing, $750, takes a new
  key). Her husband's office is in Beverly Hills, so one household with two homes is likely; a filing that ties
  the addresses would justify a merge row.
- Not done: SEMI RETIRED (8 filings) still reads as retired; the 380 donors who alternate between working and
  retired keep one status per filing, which is what each filing says.

## One form for a name (2026-12-14)

Every step of `clean.py` was wrapped and thirteen columns were copied after each of the 34 steps, to find the
cells that more than one step writes. Most cells change once. In the name column 112,565 cells changed, 9,400 by
two steps, 204 by three or more, and 327 went back to an earlier value.

- **The period after an initial.** `clean_names` took the period out of the name and left it in the first-name
  box; `canonicalize_donor_names` then built the name from the box and put the period back. The file held both
  forms: 897 filings of 118 donors with `PHILIP H.` and 1,613 filings of 191 donors with `PHILIP H`, while only
  423 filings were filed with a period. Decided by the owner: no period. `read_name` now returns the name and its
  two boxes without a period, so no later step has one to put back. The website may add a period when it shows a
  name; the stored name has one spelling.
- **Committee names and the legal form.** A filed committee name loses its legal form (5,688 filings), but three
  reviewed names kept one: DAVID TRONE FOR MARYLAND, INC. (267 filings), ANDY BARR FOR SENATE, INC. (166) and
  SETH FOR MASSACHUSETTS, INC (55). The three `canonical_name` values now have none, and GLENN F. IVEY FOR
  CONGRESS (1,274) is written GLENN F IVEY FOR CONGRESS. A period inside a committee's own name stays
  (ELECTGABEEVANS.COM): the rule is for the names of people and for reviewed names.
- **Rule rows.** Three rows of `contributor_name_rules.csv` (GINDI, ISAAC S; EPSTEIN, DAVID A, twice) and two
  `separate` rows of `donor_identity_rules.csv` (GINDI) are written without the period, so they match the names
  the code now produces.
- **A test for it.** `test_reading_a_cleaned_name_again_changes_nothing` reads every filed name of the sample
  twice: the second reading must change nothing and no period may remain. On all 20,950 filed names of the raw
  file the check found one person's name that a second reading changed (`STEVENELERMAN@GMAIL., STEVEN`, a space
  left before the comma), fixed in `_without_periods`.
- **Measured against `main`,** steps 2 and 3 on the whole file: `contributor_name` 2,659 cells (897 of people,
  889 of them a period only and 8 double initials such as `J.R.` now `J R`; 1,762 of the four committees above),
  `contributor_first_name` 894, `contributor_last_name` 3 (the held joint filing DIANE R TISHKOFF). No other
  column and no donor key changed: 20,337 donors, 86 held and 2 unresolved, as before.
- Not done: the 1,286 committee filings whose occupation box says CONDUIT TOTAL LISTED IN AGG. FIELD pass every
  work step before they are emptied at the end. The output is right and a step to empty them earlier would be
  code for no change in the file.

## What the cleaned file contradicts itself on (2026-12-14)

The cleaned file was read for cells that contradict each other, not step by step. Sound: no RETIRED category
without the retired status, no previous employer on a working filing or equal to the current one, no employer
equal to the occupation, every ZIP of five digits, no transaction twice. Two things were changed.

- **An empty occupation is NO OCCUPATION.** 908 filings with no occupation had the category OTHER, beside WIZARD
  and LOAFER: OTHER says the filing names a job that fits no category. `category_of` gives an empty text
  NO OCCUPATION, a new row of `category_names` (not NOT PROVIDED, which is a word of `missing_values`); it is in `generic_occupation_categories` and
  `categories_without_a_field` as OTHER is, so matching and the donor's field read it as before. Its note starts
  with "not a person", so `categorize.py` does not offer it to the model. 908 cells of `occupation_category`
  changed and nothing else.
- **One donor, one name.** 61 donor keys (1,086 filings) carried more than one name. This was known on
  2026-11-29 ("62 keys hold more than one cleaned name") and left; the owner asked for one name. A first version
  joined every same first name with an added word and showed the fuller form. The owner asked for it to be read
  by more than one mind, and three independent reviews (the code, the 56 donors in the raw file, the open cases
  against the FEC) found it wrong in four ways, so it was rewritten:
  - A fuller form filed once could rename every filing: one CARLOS DAVID filing renamed 19 filings of MICHAN,
    CARLOS, while MICHAN, DAVID is another donor at the same firm. JASMINE JOSEPH (1 of 12) and CHARLES STEVE
    (2 of 10) are the same doubt: a middle name, or a second person on the card.
  - Two fuller forms were settled by file order: WESLEY's plain filings took GLASSEE, the slip.
  - An initial was ignored: JOHN M beside JOHN PAUL would all have become JOHN PAUL (no case in the file).
  - A `donor_name` row was not checked: a name with no comma, two rows for one key, a key that matches nobody.
- **The rule now.** `_fuller_form_filed_often` joins a given name with its fuller form only when the donor files
  the fuller form three times or more (the count that makes a first name rare in the same module), there is one
  fuller form, the shorter filings carry no initial, and the added word is not a name the donor files alone.
  24 donors are joined by it (WAGONER, PAMELA KAUFMAN 24 times beside PAMELA 4). Everything else is a reviewed
  `donor_name` row, which shows the donor under `canonical_name` on all filings of the key, later ones included
  (`apply_reviewed_donor_names`). The rows are checked when read, and a key that matches no donor is warned of.
- **21 `donor_name` rows**, each read in the raw file:
  - 11 for two forms code cannot tell are one name: a transliteration (JOEL and YOEL, OURIEL and URIEL, ERWIN
    and IRWIN), a nickname (JEROME and JERRY, JERROLD and JERRY), a first initial (J DAVID, J ALLEN, P HOWARD),
    two given names (NEWMAN, JAY PAUL: JAY comes first in 21 of 35 and he also files JP), and GOTTESMAN, whose
    merge row already says Archie is Margery's public name. GAHFI is shown as ALBERT, the form filed 9 times of
    13: his two fuller forms disagree on the order.
  - 7 for an added word filed once or twice that something else carries: an employer (LAW OFFICES OF IRA
    BENJAMIN KATZ), a surname (SWEET, PRICE, SHAPELL, MAIZLISH, KESSLER), or other filings from the address
    (BERNTON, TASHOF).
  - 3 for the cases below.
- **Three cases settled against the FEC's filings to every committee.** An earmarked gift is reported twice: by
  the conduit and by the committee that receives it, under the name that committee holds, with the same day and
  amount and an earmark memo.
  - DENNIS, 289 Brookside Ave, Cresskill: one man under two keys. The STEVE MARVIN gifts are reported by their
    recipients as DENNIS, MARVIN (EMMER and SCALISE 2024-09-23, AUCHINCLOSS 2025-05-05, MENENDEZ 2025-06-23), and
    AIPAC has no MARVIN filing on those days. In 200 filings the forms never share a month. A `merge_keys` row
    joins the keys (58 filings take the key 103e66e8f345) and he is shown as DENNIS, MARVIN STEPHEN. The 2024
    period was read in part: the first 100 of 505 rows.
  - WESLEY, EILEEN: GLASSER is her name. Of her 31 filings from the address 7 say GLASSER, from 2020 to 2026,
    and 2 say GLASSEE, both for one gift of 2025-06-16.
  - ISHOFSKY: DAVID AVI is one man, a first and a middle name. The two DAVID AVI filings, held since 2026-12-07
    as a joint name, are reported by SCHIFF FOR SENATE and DEBBIE WASSERMAN SCHULTZ FOR CONGRESS as ISHOFSKY,
    DAVID with the earmark memo; AVI and DAVID file MEETUP from one address in 2020 and MOZILLA from another in
    2024. The `hold_address` row was withdrawn: the two filings ($1,750) count for him and 84 filings are held.
    No page that prints the full name was found; the verdict rests on the FEC's filings.
- **Left with two forms, for a reader:** 12 donors whose fuller form was filed once or twice with nothing else
  to carry it: DANIELPOUR (JASMINE JOSEPH), MICHAN (CARLOS DAVID), SAKA (CHARLES STEVE), SHAMIE (JOSEPH LOUIS),
  RACHLIN (JOHN KALB), NEWMAN (ROBERT ALAN), CHRYSTAL (GLENN STUART), AMIR (ANGELICA LEA), ENGLAND (ELIZABETH
  SUZANNE), SIMKOVITZ (MARC DANIEL), LIBER (JEFFREY ROBERT), DIAZ (JOSE FELIX). The recipient's record of an
  earmarked gift would settle each. KOSINSKI, JUDI DEOBRAH (6 of 7) is DEBORAH misspelled and is shown as filed:
  no row corrects the spelling of a person's name without a source. The 3 held donors (MEYERS, MORRIS, HABER)
  keep what each filing says.
- **Leads the review found, not acted on:** other keys with the same surname at the same address that may be
  the same person: SCHARF, DAVID beside YEHUDA DAVID; BERNTON, J TASHOF and TASHOF beside JOHN TASHOF; REISS,
  FREDDIE beside M FREDDIE; HUTSON, ROGER beside LOWELL ROGER; REITBERGER, S JASON; SPILKA, ED; WEINBERG,
  BARBARA ANN at "1094 WILSHIRE BLVD" beside BARBARA ANNE at 10940. Leads, not proof.
- **Measured against `main`,** steps 2 and 3 on the whole file: `occupation_category` 908 cells,
  `contributor_name` and `contributor_first_name` 426 each (45 donors), `donor_key` 60 (58 DENNIS, 2 ISHOFSKY),
  `identity_status` 2 (ISHOFSKY, held to confirmed). No surname and no other column changed: 20,335 donors,
  84 held and 2 unresolved.
- **Read and left as filed:** NOT EMPLOYED with an occupation (72 filings of 27 donors: MD, OWNER, CEO), RETIRED
  with HOUSEWIFE or PHYSICIAN (659), negative amounts (858, refunds, all but one to committees), and 13 DMFI
  filings of December 2020 and 2021 in the next period (the period is the report's).
- **Found and not done yet:** 133 cases of one donor at one ZIP and house number with two spellings of the
  street (TIMBERSIDE CIR DR and TIMBERSIDE CIRCLE DR, BROADWAY and BRODWAY); 12 addresses whose unit box holds a
  cut text (FALS, DRFI, OPTI); 4 streets ending in a cut city name; NEWTON CENTER and NEWTON CENTRE in one ZIP;
  STUDENT as an employer while a homemaker's employer is NOT EMPLOYED.

## Employer names, from the root (2026-12-14)

The owner felt that choosing between a shorter and a longer employer name was wrong, and asked for the problem
to be solved at its root, not case by case. Two engineers and two readers worked apart, none given the others'
conclusions.

**What was wrong.** Two questions were answered in one act: are these two texts one company (it needs proof),
and how is that company written (it needs a decision). Code answered both by counting: within one donor, a name
THE, a legal form or a typing slip away took the name that donor filed more (`_join_own_spellings`, 2026-11-29).
17 of its 73 joins were decided by one filing, so one new filing could change the name on a donor's old filings
with no reviewed decision. And a name that starts with all the words of another (ARDEA, ARDEA PARTNERS) had no
place in the code and no report: 636 such pairs of one donor (594 when first counted on the cleaned names) stood
apart, unseen.

**What was measured.** One reader labelled the 594 pairs from each donor's raw and cleaned filings: 502 one
company written short, 48 a unit of a larger body (CEDARS-SINAI IMAGING MEDICAL GROUP, WELLS FARGO ADVISORS),
34 a name with text glued to it (GIBBONS PC 1 GATEWAY CTR, BENIKO IN), 6 unclear, 3 a firm renamed (CBIZ MARKS
PANETH), 1 another body. No rule on the text is safe:

| Rule | Right | Wrong |
| --- | --- | --- |
| The longer name always wins | 534 | 60 (34 glued texts become the name, 13 units) |
| The name filed more wins | 289 | 205 (176 go to the less exact name) |
| Longer wins when it adds only a general word, one longer form, same occupation | 112 | 0, but 461 pairs untouched |

Stripping every legal form was measured too: it would change 16,382 filings and join 12 pairs, most of them
kept apart on purpose. It was not done: it is a change of appearance, and the owner's to decide.

**What was decided.**

- Code never chooses between two names. `_join_own_spellings` went; its 73 decisions are anchored `spelling`
  rows (source: "count rule of 2026-11-29"), and the output was byte for byte the same after that step.
- A third action, `apart`, in `data/rules/employer_name_rules.csv`: a person read the two names and they are
  not one company, or nothing proves it. It holds for every donor and takes no anchor. The 13 groups kept apart
  since 2026-11-29 (COMPASS, LEGAL AID SOCIETY and the others) are rows now.
- A row that joins what an `apart` row keeps apart stops the run, and so does a donor's row that leads to another
  row of the same donor (it must name the last name: YS YECH is written to YS TECH USA). A donor's row whose
  anchor filing is gone, held or not confirmed is reported as a warning instead of being dropped in silence.
- `data/reports/employer_spellings.csv` lists what a person should read: names a legal form apart (any donors),
  and one donor's two names a slip apart or one starting with the other, with the donor key and a filing to
  anchor a row on. A `spelling` or an `apart` row takes a pair off the list.
- A second reader, who did not see the first labels, read the same 594 pairs. Both readers were model sessions,
  not people, so their rows say so: their source starts "proposed 2026-12-14, not yet read by the owner" and
  names the "two independent model readings". A row was written only where both agreed and both were sure,
  neither rested on general knowledge of the company, and every longer form of that short name was settled.
- A third model review read every row against the donor's filings and found eleven to withdraw, which went:
  four sent one donor to a long name while a reviewed row gives the firm its short name (ODEON CAPITAL, SKADDEN
  ARPS, SCULPTOR CAPITAL, GUNSTER: those long names are now global `spelling` rows to the reviewed name, so the
  firm has one name again), two did the same more mildly (BDT AND MSD, BANK OF AMERICA/MERRILL), LAW OFFICES
  gave a generic text a firm's name, ATLANTA HAWKS is a name split over the employer and occupation boxes (a
  filing correction, not a company row), NYU LANGONE HEALTH HUNTINGTON MEDICAL is a text cut at 38 characters,
  and MICRO STAMPING and MERIDIAN CAPITAL GROUP rested on too little.
- What stays: 278 short forms take the full name the donor also files, 8 names lose a cut or mistyped legal form,
  a street address or a ticker (LAW OFFICE OF KEVIN R FISHER LLCLC, GIBBONS PC 1 GATEWAY CTR), and 2 pairs are
  kept apart (MCGUIREWOODS and MCGUIREWOODS CONSULTING, a firm and its foundation). Each `spelling` row is for
  one donor only, so a relative or colleague who files the short name keeps it until a row is read for them.
- Left for the owner, in the report: 335 pairs of one donor. Among them the units (is CEDARS-SINAI MEDICAL
  CENTER shown as CEDARS-SINAI?), the names followed by a second firm (3 ARTS ENTERTAINMENT / MICHAEL ROTENBE,
  SUMMIT HEALTH / VILLAGEMD), the pairs resting on general knowledge, the short names with several longer forms,
  the eleven withdrawn, and 42 pairs nobody has read.

**Effect on the output, against `main`.** 1,145 employer cells of 289 donors and 32 previous-employer cells
take the fuller name (10,099 distinct employers of people become 9,848). No donor key and no identity status
changed. Four filings of three donors changed elsewhere, all through rules that read a donor's roles at one
employer: ERICKSON's empty occupation is filled from his one role at US HOUSE OF REPRESENTATIVES, ADVISOR at
FIDELITY INVESTMENTS takes the field of FELDMAN's other filings there, and two filings BAR YADIN filed as
SELF-EMPLOYED show SELF-EMPLOYED again, because CBG and CBG REAL ESTATE together hold two roles, not one.

**Not done.** The FEC cuts an employer at 38 characters: 630 filings (193 names) reach the limit and about 94
names are visibly cut with no reviewed full name. Code cannot restore a cut word; a report of them would be the
next step. 22 names end in a cut legal form at the limit.


## The cycle report (2026-12-14)

**What it does.** `python changes.py` (stage `fec/changes`) compares the cleaned file with the one on `main` and
writes `data/reports/changes.csv`, one row per donor and change, most important first: earlier donor keys now one
(`joined`) or one now two (`split`), each with the names, places, ZIP5 and employers of every side; filings no
longer in the file (`removed`); each new filing of a person joined to an earlier donor with no shared street,
ZIP5 or employer; earlier filings that show another value, one row per donor, column and change; then, per
committee, the new filings of earlier donors and the new donors. `changes_summary.csv` counts them. It reads
files only, so the same two files give the same report, and a file against itself gives empty reports.

**The stop.** A `joined` or `split` row of earlier keys needs a reviewed row of `donor_identity_rules.csv`, with the
actions that exist: `merge_keys` naming the earlier keys (one person), or a `separate` row for the two sides (two
people); either answer also takes the row off the next report when it undoes the change. Until then the command
exits 1 and names the row to write. Why: the owner's rule is that two people are never joined unless it is proven,
and until now the matcher could join or split earlier donors on new filings with nothing to show it.

**Measured, by simulating one cycle.** The raw file without the filings dated 2026-08 and 2026-09 (219,166 of
228,031) was cleaned, then the whole file on top of that run's donor key cache, rules unchanged. The 8,865 new
filings ($8.87M) changed 1,584 earlier filings:

| Kind | Rows | Filings |
| --- | --- | --- |
| `joined`: HABER (Wellesley and Brookline), GILL and PORTER GILL (two streets of Fort Lauderdale), SHAMAH (Brooklyn and New York) | 3 | 74 |
| `split`: one FRIEDMAN, HOWARD (PO box, Pikesville) left the Baltimore key: an unrelated namesake raised the name count | 1 | 39 |
| New filings joined to an earlier donor with no shared street, ZIP5 or employer | 43 (36 donors) | 43 |
| Earlier filings showing another value: shown name 30 rows (MATT to MATTHEW), city 7, street 2, occupation 3, category 4, status 2, previous employer 35 | 83 | 1,710 cells |

None of the four identity changes had a reviewed row: all four would have stopped the command. The 35 previous
employer rows are partly an artefact of cycling backwards (the rules of `previous_employers.csv` already name the
new filings). Without the first- and last-name columns the old-filing rows are 68, the figure of the team review.

**The check on GitHub.** The job `full-run` of `.github/workflows/checks.yml` runs `clean.py` and
`geocode.py --cache-only` (no map service: an address the cache lacks stays without a point, and is counted) and
fails when `data/output` or `data/cache/donor_keys.csv` differ from the commit, then runs `changes.py` against
`main`. Checked here on Python 3.12 with the pinned packages: 66 s and 20 s, the output byte for byte the one on
`main`, and `changes.py` writes no row. Before, the byte comparison with `main` was a step done by hand.

## No join without proof (2026-12-14)

**The owner's decision**, in his words: "do what is needed: whoever is not certain to be the same person, do not
merge them".

**What was measured.** A copy of the matcher logged every join it made on the committed data, with the evidence
behind it: 2,014 joins of two profiles (one name in one place). 277 of them rested on no shared street, ZIP5 or
employer: the same name in the same state or ZIP area, plus a bonus for a name that is rare in this file. They held
266 donors; the smaller side of each join carried $4.37M. 357 joins passed only thanks to that rarity bonus, and
108 of them would have broken as soon as one more profile of the same name appeared anywhere. That happened in the
cycle simulated for the cycle report: an unrelated FRIEDMAN, HOWARD in Pasadena raised the name count from 2 to 3,
and the Pikesville PO box filings left the Baltimore donor. Rarity inside this file is not rarity among people:
SHAPIRO, DANIEL (Los Angeles, Encino) and COHEN, NEIL (Sunny Isles Beach, Palm Beach) were joined that way.

**The rule.** A pair of profiles joins only on proof: the same street (as cleaned: house number and street), the
same ZIP5, or the same employer (as matching compares it, not RETIRED, SELF-EMPLOYED or another word of
`skip_employers`). The score still decides among proven pairs, as before; the same name, state, ZIP3 or rarity
alone never joins. A reviewed `merge_keys` or `merge_names` row still joins: it is proof read by a person. Code:
`_share_proof` in `fec/matching/phases.py`, checked in `_merge` for every phase. No threshold or word was added.

**What a person reads.** `clean.py` writes `data/reports/identity_proposals.csv`, most money first:
- `no_shared_proof`: two donors that scored as one person with no shared proof. Both sides as filed: names,
  cities, ZIP5, streets, employers, first and last date, filings, money, a filing to anchor on, and the distance
  between their two nearest homes from `data/cache/geocode_cache.json` when both have a street point. A
  `merge_keys` row joins them; nothing else is needed while they stay apart.
- `one_name_one_city`: one full name in one city is one profile, joined without a pair to score. When its filings
  fall into parts no shared street, ZIP5 or employer links, and two parts name an employer, the profile is listed.
  It is listed, not split: of the 14 read (JACOBSON, JONATHON at HIGHFIELDS CAPITAL and HIGHSAGE VENTURES; KEIL,
  DAVID at home and at his second firm's office; COHEN, LEE at LM COHEN AND CO and LMC), all 14 were one person
  changing jobs, filing from the office, or writing the firm two ways. Splitting all 34 would make false splits,
  among them a $6.6M donor. A `separate` row with the two ZIP codes separates a profile that is two people.

**Effect, measured against `main`** (the key cache of `main`, then `clean.py`, `geocode.py --cache-only`,
`changes.py`):

| Measure | Before | After |
| --- | --- | --- |
| Confirmed person donors | 19,621 | 19,890 |
| Earlier donors split | | 262 (7 into three parts) |
| Filings that took a new key | | 666, $7,287,685 |
| All the money of the split donors | | $19,618,402 |
| Joins, held filings, other donors | | none changed |

Every split was checked against the join log: each one held a join without proof, and the pairs of
`identity_proposals.csv` link all its new keys. 4 of the 266 donors with such a join stay one key: CUTLER, MELVIN
and WEILAND, DOUGLAS by a reviewed `merge_keys` row, HABER, JIMMY and SIMCOX, STEPHEN by another join with a
shared employer. The only other cells that changed are on the split donors: 41 filings show the name they filed
(RASKIN, KEN no longer takes RASKIN, KENNETH from the other part; JAKOBOVITS, EDWARD keeps its spelling), and 169
retired filings lose a previous employer that came from the other part. The FRIEDMAN, HOWARD PO box filings were
already apart on `main` and now stay apart whatever namesake a pull brings.

The report lists 276 `no_shared_proof` pairs ($19.77M on both sides) and 34 `one_name_one_city` profiles
($7.41M). Of the 252 pairs with both points, the nearest homes are within 10 km in 112, within 25 km in 187,
within 80 km in 226, and over 200 km apart in 7 (ds_places counted 192 of 255 within 25 km on its own reading of
the cache). A short distance is a lead, not proof: two people of one name can live in neighbouring towns.
The top pair by money: KOUM, JAN, Santa Clara ($2.0M) and Burlingame ($5.0M), 40 km apart, both RETIRED.

**`changes.py`.** Each of the 262 splits is an identity change with no `separate` row. Writing 262 `separate`
rows would record as proven what is not, so a split whose keys `identity_proposals.csv` links (no shared proof)
is marked `proposal` in `changes.csv`: kept apart by this rule, waiting for the owner. It does not stop the run.
Any other split, and every join, still needs a reviewed row.

## One house, one spelling (2026-12-14)

The team review of 2026-12-14 found 126 houses (one confirmed donor, one ZIP, one house number) filed under two
or more street spellings, 246 filings on the fewer spelling (133 when first counted with other filters).

**Why the alignment missed them.** 122 of the 126 have the same filed name and city, so the alignment's key on
the filed name was not the cause. `unify_street_types` and `unify_street_spacing` join only texts that are equal
once the type or the spaces are set aside; a direction in another place (6620 N 24TH ST, 6620 24TH ST N), a
number written as a word (7 and SEVEN MILE), a letter glued to the number (230 W78 ST), a long type beside a short
one, a slip or a tail of place text all leave two texts. The steps compared texts, not houses.

**What was measured.** The 126 by kind: 18 read alike once the direction's place, number words, ordinals, glued
letters and long types are set aside; 23 are one street plus a tail (place, unit, N/A); 10 have a direction in one
spelling only; 2 are E and W (two streets); 18 another type (AVE and DR); 21 a cut or shortened name; 6 a small
slip (BRODWAY); 28 another name. Of the 120 with two map points, 97 are within 100 m and 17 over 500 m (1903
RAYMOND PL and 1903 PINE LN, 6.9 km, never filed in one month: a move). 100 m does not prove one house: 35 E 67TH
and 35 E 68TH are 95 m apart, E and W MERRILL ST 44 m. 36 houses have spellings whose dates do not overlap.

**What was decided.**
- `align_houses` (`donor_addresses.py`) runs after matching, in `standardize_donors` before
  `unify_units(donor="donor_key")`: by donor key, ZIP and house number, the spellings that read alike
  (`street_reading`) take the one the donor files most, through the same `_find_most_filed` as the other steps (a
  split or glued number never wins). It adds a step and moves none: the trial of 2026-12-12 that moved the
  alignment after matching changed six donors' groups; this one cannot change a key. The words it reads are in
  `address_words.csv` (number, ordinal, and a new kind `street_word`: SAINT is ST); directions and street types
  come from the USPS tables of usaddress-scourgify, as in `standard_form.py`.
- E and W, a direction in one spelling only, another type and another name are never joined in code. `geocode.py`
  writes `data/reports/house_spellings.csv`: both spellings, their filings, first and last dates, whether both
  were filed in one month, and the distance of their map points. A slip becomes a row of `address_rules.csv`.

**Effect on the output, against `main`** (steps 2 and 3, `geocode.py --cache-only`): 65 street cells of 18
donors, one house each, $109,551. 3 unit cells follow, because `unify_units` now sees one street: MESSER's 2
filings `APT 7B` take `# 7B`, the form he files 26 times; BARATZ's `# 1660` takes `STE 1660`. 38 filings of 6
donors take the map point of the kept spelling, 1 to 67 m from the old one (MESSER 26, LASSON 8, ACKERMAN, RISHTY,
SMITH, ZUCKER). Every kept spelling was already in the cache: no new lookup. No donor key, identity status, name,
city, ZIP or work cell changed; `changes.py` exits 0. The houses and their kept spellings: 6620 24TH ST N (from N
24TH ST), 7904 SEVEN MILE LN (from 7 MILE LN, filed 8 times of 9: the number right after the house number reads
as a split house number and never wins, and the street is Seven Mile Lane), 3626 TIMBERSIDE CIRCLE DR, 3110 W GOLF
COURSE RD, 230 W 78TH ST (from W78, filed 26 times), 40 E 83RD ST, 5672 ASHLEY SQ S, 2655 E LAKE OF THE ISLES
PKWY, 17 AVE OF TWO RIVERS S, 430 W 9 MILE RD, 27 SAINT JAMES DR, 132 E 74TH ST, 600 HWY 169 S, 7 VIA PARAISO W,
478 SOUTH PKWY, 101 S WESTON LN, 111 MORRIS LN S, 456 N PARKWAY. The golden sample changed in 11 of these cells and
was rewritten. The report lists 110 pairs at 106 houses.

## What was not needed (2026-12-14)

The owner asked to delete what is not needed. Removed, with the cleaned output byte for byte the same after
`clean.py` and `geocode.py --cache-only`:

- Columns no code reads: `combined_amount` of `donor_identity_rules.csv` (a sum that went stale with every pull),
  `address_source` of `employer_locations.csv`, `fetched_at` of `zip_centroids.csv`.
- 62 global rows of `employer_name_rules.csv` whose text no filing carries any more, at any step (amended away:
  MORRISONCOHEN, C/O SCHUWARGER AND ASSOCIATES). A first list of 71 held 9 that still act on a text inside the
  cleaning (STAND WITH US, a name cut at 38 characters): the run showed the difference and they stayed. Rows
  whose name is a work status (NOT EMPLOYED, RETIRED) stay for the next pulls.
- Kept on purpose: `occupation_categories.csv` and `occupation_corrections.csv` rows for texts not filed today.
  They are dictionaries of jobs and typos, not decisions about one filing, and a new pull can bring them back.
  The `merge_keys` row of NEWMAN, JP looked dead (neither key in the file) but still joins him: without it
  `changes.py` stopped on a split, so it stayed.

## The split pairs, read twice (2026-12-14)

The owner asked who the donors split by "no join without proof" are. The 100 pairs of
`data/reports/identity_proposals.csv` (`no_shared_proof`) with the most money (94% of it) were read from the
filings and from professional or official pages only (firm pages, press releases, bar and NPI registries, SEC
filings, news); no home address and no people-search site. A first reading called 40 pairs one person, 60 not
proven and none two people. A second reading, which did not see the first one's evidence, read the 40 again.

| Result | Pairs | What it means |
| --- | --- | --- |
| Proven by both readings | 28 | a `merge_keys` row each, source starting "proposed 2026-12-14 by two separate readings, not yet read by the owner"; 634 filings, $6.05M join |
| One person to both readings, but the proof is weak | 5 | GROSSMAN, SANFORD and GROSSMAN, NAAVA (filings only), GLAZIER, LOUIS and SHIRKEN, BRIAN (the page was seen only in a search result), LOEFFLER, JOSEF (no page): no row |
| Not proven in the second reading | 7 | GOLDSTEIN, PHIL (three keys, a common name), SHOR, TOBY, DEUTSCH, PETER, NORSOPH, ELLIS, FUNK, MARSHALL: no row |
| Not proven in the first reading | 60 | mostly retired donors who moved or file from two homes: nothing public ties the two sides |

The join also moves three filed names to the donor's shown name (AARON, JONATHAN S, NEWMAN, JAY PAUL, WEINBERG,
BARBARA ANNE) and gives three donors an earlier employer (FISCHMANN, ROMBOM, LEFFELL). The 175 pairs with less
money were not read.

## The other 175 split pairs, read twice (2026-12-14)

The 175 `no_shared_proof` pairs left after the first 100 ($727K) were read the same way: filings and
professional or official pages only. The first reading called 36 one person and 139 not proven; none was two
people. The second reading, blind to the first, proved 34 of the 36.

| Result | Pairs | Names |
| --- | --- | --- |
| Proven by both readings, with a public page | 30 | a `merge_keys` row each ("not yet read by the owner"); 173 filings, $111,840 join; CARMINE's retired filing takes CARLOW UNIVERSITY as previous employer |
| Proven by the filings alone, no page | 4 | CUTTLER, ILANA; WAISSMANN, HENRY; SCHEINER, JACOB; HOLZ LEWIS, CLAIRE: no row, as GROSSMAN and LOEFFLER |
| Not proven in the second reading | 2 | GELLER, MICHAEL; WEPRIN, STUART |
| Not proven in the first reading | 139 | mostly retired donors who moved, or common names |

One key may hold two people: RICHTER, WESTON (pair 160, side A) files as a veterinarian and as a managing director
of Levine Leichtman Capital Partners, who public pages show are two men. It was not changed; it needs a reading.
## Simplification, step 1: repeated rows and jobs not filed (2026-12-14)

A read of every file of `data/` (2026-12-14) found rows that another row already gives, and rows that break the
owner's rules. Step 1 removes them; each was measured with the full run and `changes.py`.

| Removed | Rows | Effect on the output |
| --- | --- | --- |
| Global employer rows whose lookup key repeats another row (GIBSON, DUNN x2, EDW C LEVY x4 and others); where the repeat was a rename followed by a spelling row, the rename went and the spelling row keeps the chain | 20 | none |
| Status spellings written as company renames (NO EMPLOYER, NOTEMPLOYS, NAT EMPLOYED, SE;F EMPLOYED, SEND-EMPLOYED, SEPT EMPLOYED, RETIREDE): `status_word` already reads them | 7 | none |
| SEF (LUBARSKY): the donor no longer files it | 1 | none |
| `hold` rows whose filings a `hold_address` row of the same group holds (GOLDSTEIN, RICHARD 12, HEALTH, GOOD 2, VIOLIN, JON 1) | 15 | none, the same 84 held |
| Name rows the amended filings made true (DAITCH, EISENBERG) | 2 | none |
| HOUSWIFE in `homemaker_employer_values`; BROWN & BROWN, BAKER TILLY, NFI INDUSTRIES in `known_company_occupations` (reviewed names already); UNEMPLOYED in `employer_from_occupation.csv` (made NOT EMPLOYED before it is read) | 5 | none |
| Jobs the filing does not name: SHOKRIAN's FOUNDER / CEO (news pages), ART to ARTIST (the shape of LAW to LAWYER, rejected 2026-11-29), BERLINER's job taken from another filing, ACMIO and REMD emptied as web text (real titles), BORMAN's SELF-EMPLOYED as a job | 9 cells | 18 filings show the job as filed |
| Previous employers with no source, called not proven on 2026-12-07 (SNYDER, SORBARO, STIER, WEINER) | 4 | 110 retired filings show no previous employer |

`zcta_state_rel.csv` is read by nothing in the pipeline but the website and the chatbot query its table (the
owner, 2026-12-14): it stays.

## The city of each street (2026-12-15)

`align_place` gave every filing of one donor in one ZIP the city that donor files most in that ZIP, across
streets. Its comment said it was for a unit row with the city cut short; measured on the whole file it changed 97
filings and none had a cut city: all were another town of the same ZIP, filed at another street (HIDDEN HILLS
became CALABASAS 21 times, INDIAN CREEK VILLAGE became SURFSIDE 15, SHERWOOD FOREST became NORTHRIDGE 13, GOLDEN
BEACH became NORTH MIAMI BEACH 5). The decision of 2026-11-29 is the city the donor files most at that street.
A second, city-only pass of the address rules existed only to undo it for one donor (1150 KANE CONCOURSE).

Both went (the owner, 2026-12-15). 89 filings of 28 donors keep the city filed at their street; no donor key
changes. Three cities the step had hidden are not towns and took reviewed address rules from the donor's own
filings: NOT HISPANIC OR LATINO (GLADNER, REDMOND), NY (EZRAPOUR, BRONX, whose filing then joins his house
spelling 350 W 245TH ST) and TEMPLE EMANUEL GREENSBORO (GUTTMAN, GREENSBORO). Nine new lookups found one map point;
24 filings moved under 1.5 km, and one (4613 N UNIVERSITY DR, CORAL SPRINGS) has no point until it is found.

## How rare a name is: the Census, not this file (2026-12-15)

The score that decides among proven pairs added up to 70 points for a rare name, and "rare" was the number of
profiles of the name in this file (3 or fewer). Measured on the whole file:

| Test | Donors split | Filings | Money |
| --- | --- | --- | --- |
| As it was | 0 | 0 | 0 |
| One more namesake in a later pull | 37 | 583 | $4.01M |
| No rarity score at all | 217 | 3,155 | $15.07M |

So a namesake arriving in a pull could split a donor with nothing new to say he is two people, and a common name
(STEVEN PRICE, about 900 people in the country) counted as rare because one donor files it here.

The rarity now is the expected number of people in the United States with the first and last name: the surname
count of the 2010 Census (every surname held by 100 people or more; one it lacks counts 50) times the share of the
first name in the 1990 Census (the larger of the men's and the women's share, halved; one it lacks takes the
smallest listed). Rare is at most 100 people, very rare at most 10. Sources:
https://www.census.gov/topics/population/genealogy/data/2010_surnames.html and
https://www.census.gov/topics/population/genealogy/data/1990_census/1990_census_namefiles.html . The Social
Security first-name file refused the download (403); the Census lists cover the same names.

On the whole file: no new join, and 20 donors of a common name tied only by an employer in two cities split. Two
separate readings of public pages proved 10 of them one person (a firm the donor founded or runs: Stein Industries,
Chief Executive Group, The Reliant Group, NewAmsterdam Pharma, The Closet Works, Townsquare Media, Surry
Investment Advisors, US Health Partners, Derek Smith Law Group, LISCR); each has a `merge_keys` row "not yet read
by the owner". The other 10 (84 filings, $89,445) stay apart and are listed in `identity_proposals.csv` as
`proof_below_line`, a new kind: two donors who share a street, ZIP5 or employer but scored under the line. Two
filed names follow their own donor again (GREGORY, RON; JACOBS, BILLY), and MILLER, MIRIAM's five Los Angeles
filings no longer borrow RE INVESTMENT from her Tampa filings (they file LOADING...). 31 pairs left the
`no_shared_proof` list: with a common name they no longer score as one person.

## One definition of proof (2026-12-15)

Proof (a shared street, ZIP5 or employer) was written four times: `_share_proof` in matching, `Evidence.anchored`
in the score, `_share_proof` and `_employer_proof` in the proposals, and `_shares_an_anchor` in `changes.py`, which
took the employer as filed and only when both filings were `active`, so a self-employed donor's company was proof
in matching and no proof in the report. All four are now `fec/matching/proof.py`: `employers_as_proof` (the
employer as matching compares it, empty for RETIRED, SELF-EMPLOYED and the other words that name none),
`proof_of_filings` and `share_proof`.

Two caps on the score went with them: `_adjust_cross_name_score` (a first-name variant without proof scored 49 at
most) and the cap of `_limit_without_geography` (a pair with no shared place scored 49 at most unless a rare name
shared an employer). Since `_merge` checks proof, neither could join or keep apart anyone; they only kept pairs
that score as one person without proof out of the proposals report, against the rule that such pairs are listed.

Measured on the whole file: `contributions_cleaned.csv` is the same byte for byte, `changes.py` finds no change.
`identity_proposals.csv` lists 44 more `no_shared_proof` pairs (230 in all, $1.75M on both sides of the new ones;
27 with one name, 17 with a nickname or a variant, CAYRE, JOSEPH and CAYRE, JOE the largest at $760,100). Nothing
was removed from the report. Each waits for a reviewed row like the others.

## Word lists out of the code (2026-12-15)

The owner's rule says no word list lives in the code. The audit of 2026-12-14 found these, now lists of
`data/config/word_lists.csv` (or lists that already held the same words):

| Was in | Words | Now |
| --- | --- | --- |
| `work_fields.py` | SELF, SSELF, SELFF (the whole box) | `self_marker_alone` |
| `work_fields.py` | `--CHOOSE--` before the text | `form_menu_prefixes` |
| `work_fields.py` | EXECUTIVE as a job in the employer box | `jobs_as_employer` |
| `work_fields.py` | EMPLOYED beside the skipped employers | already in `missing_values`, so the test went |
| `employer_status.py` | RET, BLANK | `not_real_employer_own` |
| `employer_status.py` | STUDENT, HOMEMAKER, NOT EMPLOYED, HOUSEWIFE, UNEMPLOYED | `status_words` without RETIRED and SELF-EMPLOYED |
| `employer_status.py` | SELF EMPLOYED (no cleaned employer reads so) | gone |
| `entity_types.py` | REP, SEN after a comma | `office_words_after_name` |
| `retired.py` | OF, FOR, THE, AND, & before RETIRED | `name_joining_words` |
| `contributor_names.py` | INC, LLC, LLP, CORP, JR, SR, PA as a committee tail | `committee_tail_kept`, each as the whole tail |
| `contributor_names.py` | MR, MRS, MS, DR, JR, SR, II, III, IV before a period | `committee_title_periods` |
| `contributor_names.py` | IV, V after a comma | `endings_after_a_comma` |
| `donor_names.py` | O, D; L before a vowel | `surname_prefix_initials`, `surname_prefix_initials_before_a_vowel` |
| `standard_form.py` | NA, NONE as a unit | `missing_values` (a word of it is written in no other list) |
| `standard_form.py` | HWY, RTE, FWY, EXPY | `numbered_road_types` |
| `standard_form.py` | USA, US | `country_words` |

The nine `filing_corrections.csv` rows of EMERSON-FLEMING, NOAM swapped the same filed pair by hand (EXECUTIVE
ASSISTANT in the employer box, ALLEGIANCE STRATEGIES in the occupation box), because `swap_job_titles` lacked
the title. The title is now in the list and the rows went, so the donor's next filing is read the same way.

Measured on the whole file after each step: `contributions_cleaned.csv` is the same byte for byte. A committee
tail is kept only when it is the whole tail: with INC to SR read as the start of a tail, as the code did, the output
is the same too; read that way PA would keep PAT REP. and split two campaign committees.

## A correction for the donor, not the filing: measured, not done (2026-12-15)

`filing_corrections.csv` holds one row per filing, so a donor's next filing of the same text comes back
uncorrected. Tried: a `scope` column whose `donor` rows hold for every filing of the donor with the same employer
and occupation. Keyed on the text as it reads when the corrections run, it was wrong: by then the automatic steps
have changed it (SHULMAN, JEFFREY's empty occupation beside VP had been filled with MANAGING DIRECTOR, so his row
turned eight MANAGING DIRECTOR filings into VICE PRESIDENT, a job he did not file; ROSE, PAMELA's NONE filing took
SELF-EMPLOYED). Done right it must key on the text as filed, carried through cleaning, and the quality gate, which
reads the saved file without that text, would need it too. Left for the owner's decision.

What the trial found is fixed with rows: three filings had the same filed text as a corrected filing of the same
donor and no row (KRESS, MIMI BRODSKY's two COO, SANDY SPRING BUILDERS of 2026-01-09; KLEIN, JESSE's EXEC SEARCH of
2026-09-20). SINGER, KEVIN's COURT RECIEVER row says OTHER while his COURT RECEIVER filing reads LEGAL from the
category table: two readings of one job, left as they are until the owner decides the category of a court receiver.

## One copy of each small thing (2026-12-15)

The audit of 2026-12-14 found small pieces of code written two or three times, and writes that a later step
writes again. Each is now written once:

| What | Was | Now |
| --- | --- | --- |
| The distance between two map points | `proposals.py`, `house_spellings.py` | `fec/common/places.py` `distance_km` |
| The geocode cache key | `proposals.py`, `geocoding/pipeline.py` | `fec/common/places.py` `address_keys` |
| `[CLEAR]` | three constants | `fec/common/files.py` `CLEAR` |
| Joining parts that share something | a class in `matcher.py`, a function in `proposals.py`, a loop in `compare.py` | `UnionFind` in `matcher.py` |
| The category of an occupation filled from the donor | written by `fill_occupation_from_donor`, written again by `recategorize_occupations` | `recategorize_occupations` only |
| A reviewed category of a filing | written by `apply_filing_corrections`, written again right after | `categorize_with_corrections` only |
| Periods in a person's name | taken out by `read_name`, again in `normalize_name`, `extract_middle`, `canonicalize_donor_names` | `read_name` only |
| `US_STATE_NAMES` | read by nothing | gone |

Measured: `contributions_cleaned.csv`, `house_spellings.csv`, `address_review.csv`, `employer_spellings.csv` and
`new_occupations.csv` are the same byte for byte as on `main`; `identity_proposals.csv` lists the same pairs. In a
`one_name_one_city` row the two parts are ordered by money; at equal money the order was whatever the old join
produced, and it is now the part filed first (BANAFSHE, PAYUM shows its sides the other way round).

## Reviewed entity types before matching (2026-12-15)

A filing such as BANK, FIRST CENTRAL was typed a person before its reviewed name (FIRST CENTRAL SAVINGS BANK) was
written, so it was matched by the person matcher and saved a person key. After matching,
`canonicalize_donor_names` rebuilt LAST, FIRST from its boxes, a second `apply_name_corrections` put the reviewed
name back, and `apply_entity_overrides` made it an organisation. The second pass changed exactly four filings, all
of them these organisations.

Now `apply_entity_overrides` runs in `_clean_people`, right after the reviewed names, so an organisation is typed
before matching; the second name pass and the call after matching went. Every row of `entity_overrides.csv`
names an organisation or a committee, so the branch that gave a person back the LAST, FIRST name (and the category
OTHER, against the rule that an empty occupation is NO OCCUPATION) went too; a row naming a person now stops the
run.

Measured on the whole file: three `donor_key` cells change, and no other cell. FIRST CENTRAL SAVINGS BANK, WHITE
LAKE REAL ESTATE CAPITAL LLC and LISA LEHMAN TRUST take the organisation key of their name instead of a person key;
`donor_keys.csv` loses those three rows and WEINER MARC FOUNDATION's (organisation keys are not stored). Each old
key becomes one new key: nobody is joined or split.

## The category fallback written once, and the order of the retired step said (2026-12-15)

- `categorize.py` had its own copy of the fallback a text not in the table gets (the category of its last listed
  word, else OTHER). Both now call `category_of_last_word` in `occupation_categories.py`.
- `categorize.py` chose the categories it offers the model by the text of a note ("not a person"). The seven
  categories that are not a job (NO OCCUPATION and the six contributor types) are now the list
  `categories_not_for_a_job` of `word_lists.csv`; the model is offered the same 28 categories.
- `settle_retired_employer` runs after matching because matching reads a retired filing's company as proof;
  measured on 2026-12-14, run before matching it splits one donor. Its docstring now says so.
- Measured and left: the warning at 30 days ahead and the quality gate at 60 are two jobs (a warning and a stop);
  the restore of the foreign addresses at the end keeps them as filed through every step, matching included.

The output is the same byte for byte.

## Occupation spellings read once more after the style step (2026-12-15)

`occupation_corrections.csv` was read only when the text is first read, before the style step (compounds,
plurals, CO-, slashes). So a plural or a compound of a listed text needed a row of its own, and three filing rows
existed only because the plural was removed after the table was read (MANAGIN PARTNERS beside the row MANAGIN
PARTNER). A reviewed occupation written by `filing_corrections.csv` skipped the style step, so the file and the
output could spell one job two ways.

Now `read_occupation_spelling` applies the style, then the reviewed spelling, and both the filed occupations and
the reviewed occupations of `filing_corrections.csv` are read through it. The employer and occupation values of
`filing_corrections.csv` are written as the output shows them (MONARCH CASINO AND RESORT INC, ALLIED UNIVERSAL,
GOOD HEALTH INC DBA PREMIER PHARMACY SERVICES, EMERALD / COHEN AND COMPANY LLC, MANAGING MEMBER/CO-FOUNDER).

Removed, because the style step now gives them: 25 rows of `occupation_corrections.csv` (CO CEO, CO FOUNDER,
COFOUNDER, HOME MAKER, HOME-MAKER, NON PROFIT, NON-PROFIT, REALESTATE, VICE-PRESIDENT and 16 plurals such as
ATTORNEYS and MANAGING PARTNERS); the filing rows of MANAGIN PARTNERS and COMMERICAL REAL ESTATE INVESTOR/DEVELOP;
and the occupation cell of SINGER, KEVIN's row (COURT RECIEVER is a row of `occupation_corrections.csv`; his
category OTHER stays, waiting for the owner).

Measured on the whole file: one cell changes. AUSPITZ, REUBEN's reviewed occupation MANAGING MEMBER & CO-FOUNDER is
written MANAGING MEMBER/CO-FOUNDER, the form the style step gives every filed pair of titles. Removing the rows
changed nothing more.

## Addresses the owner found suspect (2026-12-15)

The owner read the output for addresses the website places badly (`suspect-addresses.csv`, 61 rows) and listed
four cleaning problems and one gap in a reference table.

**Foreign addresses, one rule.** Twelve foreign filings of nine donors kept the US state and ZIP they were filed
with: Madrid with IL and 28012 (a Madrid postcode, a ZIP of North Carolina), Efrat IL, Jerusalem NY, Kragujevac
NY, Papara CA, Toronto OH, and three addresses in Israel filed with a real US ZIP (Netanya WA 98040, Rehovot CA
95066, Savyon CA 91367), which put them in ZIP and distance searches near Mercer Island, Scotts Valley and Woodland
Hills. Since 2026-12-15 every foreign filing (`foreign_address_mask`) keeps its street and city as filed and ends
with the FEC's state code ZZ and no ZIP; the filed state and postcode stay in `data/raw`. The state ZZ itself now
marks a filing foreign (it did not: NASSAU BAHAMAS was cleaned as a US address, and an address rule existed only to
put its street back). Rolle (ZIP 00000) loses the placeholder ZIP.

**One address, two spellings.** 1 PATRIOT PL, ZIP 02035, was filed FOXBORO and FOXBOROUGH by the KRAFT family and
KRAFT GROUP LLC. Both are USPS names of the ZIP, so the code kept each as filed. A reviewed address rule gives the
address the USPS primary city, FOXBORO (8 filings change). The owner's own check found no other city spelled two
ways in one ZIP: the 265 ZIPs with two city names are neighbouring towns that share a ZIP.

**US addresses with no ZIP, left as they are.** NAPA, CA (MARKS, GARY) was filed with no street and ZIP 00000.
SIEGEL, PAULINA filed 1111 W 46TH ST, KCMO, MO with ZIP 60647, a Chicago ZIP, which the cleaning drops as another
state's. Finding the right ZIP would mean looking up a private home address, which the owner's rule forbids; the
website can place both by their city.

**ZIP centers.** `zip_centroids.csv` comes from the Census ZCTAs, which leave out ZIPs of one building or of post
office boxes. 68 ZIPs of the output had no center. 59 now have one from the GeoNames postal codes
(https://download.geonames.org/export/zip/US.zip, CC BY 4.0, source `geonames_postal_2026` as the 272 rows added
before), each checked to lie in the state USPS gives the ZIP. Nine stay without one: 00902, 33148 and 36210 are
USPS ZIPs GeoNames does not list, and 11376, 11567, 23209 (filed with NC; a Virginia ZIP), 33450, 80114 and 86259 are
no USPS ZIP at all: a slip in the filing, with no center to give.

Measured on the whole file: 33 cells change (8 cities, 12 states, 13 ZIPs), no donor key.

## One fact in one place, in the config and the reference files (2026-12-15)

From the data audit of 2026-12-14 (one fact in two places, rows no code needs):

| What | Was | Now |
| --- | --- | --- |
| NOT IN WORKFORCE, I AM RETIRED, SELF RETIRED, RETIRED MILITARY | `rename` rows of `employer_name_rules.csv`, a company file | `status_spellings.csv` |
| RETIREFT | a `rename` row, and in `retired_words` | `retired_words` only |
| REICH AND TRUAX (SEMI RETIRED) | a global `rename` row and REICH, VERONICA's filing row | the filing row only |
| SLEF, SWLF | `status_spellings.csv` and `occupation_corrections.csv` | `status_spellings.csv` |
| MOSTLY RETIRED | `status_spellings.csv`, while `read_retired` reads it the same | `read_retired` |
| HOUSEWIFE in `employer_from_occupation.csv` | a row that never matches: HOUSEWIFE is HOMEMAKER first | gone |
| A homemaker's employer | `employer_from_occupation.csv` and NOT EMPLOYED written in the code | the table |
| Foreign cities | two lists always read together (`foreign_cities_no_us_state`, `more_foreign_cities`) | `foreign_cities` |
| JAN KOUM and ARCHIE GOTTESMAN in the rosters | a donor key merged away, resolved by the loader | the surviving key |
| 2,076 rows of `employer_locations.csv` with no address and no city | never published | gone |

Measured: `contributions_cleaned.csv` is the same byte for byte; the offices the loader publishes
(`publishable_offices` after `offices_under_reviewed_names`) are the same 8,848 rows as on `main`.

## The employer box holds a company only (2026-12-15)

The owner asked whether `employer_from_occupation.csv` was a sound idea. It was not. When the employer box was
empty and the occupation a status (RETIRED, HOMEMAKER, NOT EMPLOYED, SELF-EMPLOYED, STUDENT), the code wrote a
status into the employer box (373 filings), only because `classify_employer_status` read RETIRED from that box
alone. The output's employer column mixed two things: a company, or a status (56,306 filings: RETIRED 31,980,
SELF-EMPLOYED 14,059, NOT EMPLOYED 10,249, STUDENT 18), while `employer_status` already said the status, and the
database stores a company only (`current_employer_name`).

Now:
- `classify_employer_status` reads the status from either box and the category: RETIRED as the employer beside
  LAWYER (658 filings give their profession that way) and RETIRED as the occupation with no employer are both
  retired. No status is written into the box for it; `employer_from_occupation.csv` and `fill_status_employer`
  went.
- `resolve_employers` sets the status, then keeps in `contributor_employer` the company the status lets the donor
  work at now (`current_employer_name`, as the loader did): a status word leaves the box, and so does a company on
  a `not_employed` filing (38 filings, most a student's school: AMERICAN UNIVERSITY 16).
- The quality checks say the same on the saved file: a company is named only on an active or self-employed filing,
  an active filing names its company, a RETIRED category is a retired filing. The check that recomputed the status
  from the saved boxes went: the boxes no longer hold it.

Measured on the whole file, by sub_id against `main`: `employer_status`, the company the database gets,
`previous_employer`, the occupation, its category and the donor key are all the same. 56,344 employer cells change,
all to empty. In the reports, `identity_proposals.csv` no longer shows NOT EMPLOYED as an employer where the code
had written it, and `employer_spellings.csv` loses two pairs from not-employed filings (ARTIMUS, NYU).

## Rule files written as the output reads them (2026-12-15)

- 127 `canonical` names of global rows of `employer_name_rules.csv` were written in a form the code rewrote when it
  read them: a loose `&` (MO'S BAGELS & DELI), periods (L.M. COHEN & CO.), commas (PACHULSKI, STANG, ZIEHL &
  JONES), or a name another row renames again (IDEAL FASTENER CORPORATION, CHURCHILLFORGE PROPERTIES). Each is now
  the name the output shows. Rows tied to one donor (`anchor_sub_id`) were left: their name is read in that donor's
  context.
- 34 `rename` rows then name a variant the code already reads as its canonical (GIBSON, DUNN AND CRUTCHER;
  J.S. HELD; BED, BATH & BEYOND). They stay: a `rename` row also says the text is a company, and without it a
  firm filed in the occupation box (WOLF, RIFKIN beside ATTORNEY) is no longer moved to the employer box. Today's
  filings do not show it; the work-fields test does.
- Notes that named code that no longer exists: `skip_employers_own` pointed at `status_words` (it is
  `status_spellings`), and three rows of `entity_overrides.csv` at `_NAME_CORRECTIONS` (it is
  `contributor_name_rules.csv`).
- Measured and left: PHYSICAN in `skip_employers_own`. It is in the employer box of one filing, whose occupation
  says PHYSICIAN; read as no company, it gives the right result. In the occupation box the slip is a row of
  `occupation_corrections.csv`.

The output is the same byte for byte.

## Reports a reader can close (2026-12-15)

`address_review.csv` and `house_spellings.csv` listed every item on every run, also those read and left as filed:
the address review of 2026-12-12 left FAIRWAY DR, MANDARIN RD, E 63RD ST and 2243 SUNRISE FLATS ST as filed (a move
on one street), and they came back each time. `employer_spellings.csv` already had its answer (`apart`); these two
had none.

- `data/rules/addresses_left_as_filed.csv`: a row with street, city, state and ZIP takes an address off
  `address_review.csv`; a row with a donor key, a ZIP and two streets takes a house pair off `house_spellings.csv`.
  Each row has its source. The four addresses of 2026-12-12 are its first rows; the review now lists 94.
- The reports give what a rule needs: `address_review.csv` the donor keys and a sub_id of each address,
  `house_spellings.csv` the state and a sub_id of each street (`match_state`, `match_sub_id` of an address rule).

The output is the same byte for byte; the file is read by `geocode.py` only.

## SEATTLE held, a court receiver is OTHER (the owner, 2026-12-15)

- **POLITICAL NETWORK, SEATTLE.** Two filings (2025-07-28 and 2025-11-24, $500 each) name a network and give a
  person's work (RYAN, SWANSON, CLEVELAND LLC, ATTORNEY, PO BOX 17678). A pattern in the code
  (`_separate_network_filings`) made them an organisation with the status `unresolved`, the only filings with it.
  The owner chose `held`: two `hold` rows of `donor_identity_rules.csv` hold them as filed and they count toward
  nobody, like the other open filings. The pattern and the status `unresolved` went (code, schema, docs). The three
  LA VALLEY filings the pattern also read were already settled by `contributor_name_rules.csv` (COMANOR, WILLIAM;
  DE TOLEDO, PHILIP).
- **COURT RECEIVER** is OTHER in `occupation_categories.csv` (was LEGAL): a court receiver need not be a lawyer.
  SINGER, KEVIN's filing row went (its category is the table's now); RACHLIN, JOHN's five filings follow.
- **A correction for a whole donor:** not built. The owner kept one row per filing.

Measured: 12 cells of the two SEATTLE filings (status, type, name, its boxes, employer, occupation, category,
employer status) and the category of 6 COURT RECEIVER filings. Held filings: 86; unresolved: none.

## The 44 pairs the score caps hid, read twice (2026-12-15)

The 44 `no_shared_proof` pairs that `one-proof` brought into the report ($1.75M on both sides) were read as the
pairs of 2026-12-14: a first reading of the filings and of professional or official pages, then a second, blind
reading that tried to break each SAME. No home address was looked up. Where no page names both sides, the FEC's own
earmark record may: the receiving committee reports the same gift under the name and address it holds for the
donor (the method that settled DENNIS and ISHOFSKY).

| Pair | Both readings | Proof |
| --- | --- | --- |
| HERSHBERG, MARC (Englewood NJ; Bay Harbor Islands FL) | SAME | founder and CEO of Topaz Capital Group, the employer of both sides (GRI, Commercial Observer) |
| KABINOFF, DEBORAH / DEB (Sarasota; North Port FL) | SAME | GulfStar Homes, her firm, has its headquarters at side B's address (Patch 2020); she retired to Sarasota (Sarasota Magazine 2026) |
| CAYRE, JOSEPH / JOE (Deal NJ; Brooklyn) | SAME | one gift of $87,979.26 to the Trump 47 Committee (2024-07-28) whose split to the RNC is reported under both addresses |
| ZUSMAN, MICHAEL (Atlanta; Sunny Isles Beach) | SAME | AIPAC's earmark of $1,000 (2023-12-07) is reported by Waltz for Congress, with the earmark memo, under Sunny Isles; Waltz dates every AIPAC earmark 2024-01-01 |
| DOFT, MICHAEL (Naples; New York) | SAME | two AIPAC gifts (2025-09-17 $2,000, 2025-10-22 $3,000) reported by Risch and Langworthy on the same days and amounts under New York, without a memo; no other Michael Doft files |
| DANOFF, SCHUSTER, KATZIN | one SAME, one not | not written: no page or single gift ties both sides |
| PINKUS, STEIN, COHN, FREEDMAN, GOLDSTEIN | DIFFERENT | two people (other professions or firms) |

The other 32 were not proven and stay apart. Five `merge_keys` rows, each saying it was proposed by two readings and
not yet read by the owner. Effect: 5 joins, 58 filings ($916,613); the joined donors show one name (CAYRE,
JOSEPH; KABINOFF, DEBORAH; HERSHBERG, MARC A) and CAYRE's retired filings take MIDTOWN EQUITIES, filed by him, as
the previous employer.

## The address lists read by reviewers under a supervisor (2026-12-15)

At the owner's request the four lists that waited for a reader were read by readers: one or two readers
per list, then a supervisor who checked every decision against the filings, made it "unsure" where the
filings did not prove it, and named root causes. No home address was looked up: an address is decided only from the
same donor's own filings and the Census reading kept in the geocode cache.

Written for the two address lists (every row says it was proposed by a reader and a supervisor and not yet read by
the owner):
- `address_review.csv` (94): 16 fixes as rows of `address_rules.csv` (a slip filed beside the right form, a
  number with no street, P 0 BOX for PO BOX, a care-of line cut short), 54 rows of `addresses_left_as_filed.csv`
  (no house number, an office or a box the maps do not know, a move), 22 left for the owner. Two fixes matched no
  filing when the rules run (the address in the report had been aligned after them) and were not kept.
- `house_spellings.csv` (109): 73 slips as rows of `address_rules.csv` (one row per odd spelling), 5 rows of
  `addresses_left_as_filed.csv` (two streets or a move), 21 unsure and 7 slips whose odd text holds a unit
  (STE, FL, PH): a row for them must set the unit too, so they wait.

The reports went from 94 to 29 addresses and from 109 to 29 house pairs (the three addresses new to the cache were
looked up). One donor splits: BODZY, LESLEY's 2026 filings at 520 W 28TH ST, NEW YORK were joined to her Houston
filings only through one filing that wrote 5104 CAROLINE ST with NEW YORK 10001; with that filing's own Houston ZIP
nothing links them, so the pair is in `identity_proposals.csv` for the owner.

The supervisors' root causes (the code changes that would settle these lists for the next pulls) are listed for the
owner in the next section, with what each needs his word on.

## Root causes the supervisors named (2026-12-15, not yet done)

| Cause | Where | Items it explains | Needs the owner's word |
| --- | --- | --- | --- |
| An `apart` row cannot hold for one donor, so a parent and its unit (WELLS FARGO, WELLS FARGO ADVISORS) read apart for one donor collides with a join proven for another | `read_names_kept_apart`, `company_names.py` | 36 company pairs kept apart, 5 left unsure | no: an `apart` row with `anchor_sub_id` |
| The company report groups every longer form under the short name, so one item holds several pairs needing different answers | `_names_one_donor_may_mean_as_one`, `cleaning/pipeline.py` | 47 items, 19 left unsure | no: one report row per pair, with the reviewed name and the donor's existing rows |
| A second organisation after `/`, `;`, AND or DBA is listed as a longer spelling | `_what_parts` | 13 items | no: the separators as a config list, the pair as its own kind |
| Company words written short (MGMT, MFG, DEV, ASSOC) make another name | `_tidy_employer_name` | 14 items | yes if the output should write them out; no if only the report lists them |
| A name cut at the FEC's 38 characters is offered as the firm's name | report | 19 + 11 items | no: flag it in the report |
| An apostrophe hides a pair (EDDIES, EDDIE'S), initials are no relation (MLP, MILLENNIUM) | `_what_parts` | 9 + 82 pairs not listed | no: list them; a row decides |
| A street box holding only a house number becomes a unit | `parse_line`, `standard_form.py` | 69 filings of 35 donors | yes: giving it the donor's one street at that house is a join in code |
| One donor's same house under two ZIPs or cities is compared nowhere | `house_spellings.py` | 57 houses | no: list them |
| The Census already reads one spelling as the other in 58 of 109 house pairs, but the report does not show it | `house_spellings.py` | 58 pairs | no to show it; yes to apply it in code |
| The filed ZIP+4 marks one delivery point and is in no report | `house_spellings.py` | 11 pairs | no |
| P 0 BOX (a zero for O), a care-of line cut short, CLUB shortened to CLB, SREET and other type slips | `standard_form.py`, `address_words.csv` | small, each pull brings more | no: measure first |

## The county of each ZIP, 2026-12-15

The chatbot could not answer for a county (Westchester) or for a region made of counties (Long Island), and its
count for New York City was the filings whose city reads NEW YORK: 1,595 donors, where the ZIPs of the five
boroughs hold about 2,114. Nothing in the database named a county.

- **Source.** The Census Bureau's 2020 relationship file of ZIP Code Tabulation Areas and counties,
  `tab20_zcta520_county20_natl.txt` (6.8 MB, dated 2021-12-09):
  https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_county20_natl.txt
- **What was kept.** `data/reference/zcta_county_rel.csv`: one row per ZIP area with its county's FIPS code and
  the name as the Census writes it (Westchester County, Orleans Parish, District of Columbia). 33,791 ZIP areas.
- **One county per ZIP area.** 10,186 ZIP areas lie in more than one county. Each takes the county holding the
  largest part of its land (`AREALAND_PART`), among the counties of the state `zcta_state_rel.csv` gives it; for
  42 ZIP areas that is not the largest part overall, because the largest part lies across a state line. A filing
  near a county line can so be named for the neighbouring county.
- **What it does not cover.** ZIPs that are not ZIP areas (one building, a post office: 10055, 10104) have no
  row. They have a center in `zip_centroids.csv` since the same day, from GeoNames (see "ZIP centers" above), but
  no county: a table giving each such ZIP the ZIP area it lies in would close that; not done. 196 ZIP areas of
  `zcta_state_rel.csv` (an earlier list) are not in the 2020 file and get no county.
- **In the database.** The table `zcta_county_rel` and the column `county` of the `giving` view, joined on the
  first five digits of the filed ZIP. No donor, address or filing changes.

## The county of a ZIP outside the ZIP areas (2026-12-15)

The ZIP areas of the Census leave out ZIPs of one building or of post office boxes. In the output 341 such ZIPs
had no county: 41,921 filings, 40,926 of them committees (they file from boxes: 10602 White Plains, 04402 Bangor)
and 991 of people.

`zcta_county_rel.csv` has a `source` column now: `census_2020_zcta_county` for the rows of the Census file, and
`geonames_postal_2026` for 326 ZIPs whose county comes from the GeoNames postal codes
(https://download.geonames.org/export/zip/US.zip, CC BY 4.0), the source of their centre in `zip_centroids.csv`.
Each is checked to lie in the state USPS gives the ZIP; its county name is the Census's for the same FIPS code.
The loader reads the three columns it names, so nothing else changes.

Still without a county, 232 filings of 15 ZIPs: six are no USPS ZIP (11376, 11567, 23209, 33450, 80114, 86259),
four have no county in GeoNames (00902, 00919, 33148, 36210), and five are in Connecticut, where GeoNames gives the
planning regions that replaced the counties in 2022, whose codes are not in the Census file of 2020 (06126, 06128,
06721, 06836, 06838).

## The company lists read by reviewers under a supervisor, and `apart` for one donor (2026-12-15)

**Root fix first.** An `apart` row could hold only for every donor (`read_names_kept_apart` refused an
`anchor_sub_id`), though the README already offered it for one donor. So a parent and its unit read apart for one
donor (WELLS FARGO, WELLS FARGO ADVISORS) could not be written without colliding with a join proven for another
donor. Now an `apart` row with `anchor_sub_id` holds for the donor of that filing only: the pair leaves the report
for that donor, and a row of the same donor that joins it stops the run.

**Then the rows.** The supervisor's final decisions on `employer_spellings.csv` (278 items: 168 one firm, 57
apart, 53 left for the owner) are 199 `spelling` rows and 63 `apart` rows, each for its donor only and each saying
it was proposed by a reader and a supervisor and not yet read by the owner. The 288 rows a model proposed on
2026-12-14 were read again: 287 kept (their source says so), 1 left for the owner (B WOLF).

Measured against `main`: 731 employer cells of 165 donors take the joined spelling and 6 previous employers follow
it; the report went from 278 items to 55. Three donors' occupations return to what they filed (TANSMAN, AVI's
SELF-EMPLOYED, RIMOKH, DAVID's SELF, SHACK, BRIAN's empty box): `fill_occupation_from_donor` filled them only while
the donor had one role at the employer, and the joined spellings give that employer more than one.

**Line endings.** Rows appended with Python's `csv` writer ended in `\r\n` (89 of `address_rules.csv`, 59 of
`addresses_left_as_filed.csv`, 262 here); `contributor_name_rules.csv` and `different_first_names.csv` had them
from before (a line holding only `\r` became an empty line and went). Every data file now ends its lines with
`\n` alone. Same output.

## Address root fixes from the supervisors' review (2026-12-15)

Done, measured on the whole file:
- `house_spellings.csv` shows what the Census geocoder read for each spelling (`census_a`, `census_b`), taken from
  the geocode cache. In 58 of the 109 pairs read today it named one spelling as the other; a reader now sees it
  beside the distance. Code still joins nothing.
- A zero typed for the letter O before BOX (P 0 BOX, P0 BOX) is read as a PO box. The two rows of
  `address_rules.csv` written for them today went: the code gives the same address.
- A care-of line whose street is cut after one word (C/O MICHAEL MADDIN 3257 PARKLAND) loses the care-of text as
  the longer ones did: MADDIN's filing takes his 3257 PARKLAND DR, KOTT's reads 100 M, LAVIN's 1849 GRE (his
  address rule now matches that text and gives 1849 GREEN BAY RD).
- `address_words.csv`: FLO is a cut FL (GLASER's `# 19 # FLO` is `FL 19`), and nine street types typed with a
  slip (SREET, STEEET, TERRAACE, CITCLE, AVED, BL, VLVD, BLOULEVARD, TARIL) read as the type when one donor's
  spellings of a house are aligned. Today's address rules had already fixed the houses that had them; the rows
  serve the next pulls.

Measured and not done: leaving a rare USPS type unshortened (151 BEARS CLUB, not CLB). It also turned HL, RIV
and VLG back into HILL, RIVER and VILLAGE on 171 filings, split one donor (BROSTOFF, HOWARD) and took 168 map
points; for three pairs that rows already settle it is not worth it.

Still open from the list: one donor's same house under two ZIPs (57 houses) and the filed ZIP+4 in the report.

## The company report, one row per pair (2026-12-15)

From the supervisors' root causes, the report changed; code still joins nothing:
- **One row per pair.** Every longer form of one short name used to sit in one group that took one decision: 47
  items held two or more pairs and 19 ended unsure only for that. Each row now holds one pair, with each name's
  filings, first and last date (for that donor), how many donors file it, and its reviewed name if a row gives one
  (`reviewed_a`, `reviewed_b`), so a new row does not contradict an old one.
- **New kinds.** A second organisation after `/`, `;` or DBA (`company_name_separators` in `word_lists.csv`) is
  "second name after a separator", not a longer spelling. One name that is the initials of the other (BMA, BRAMAN
  MANAGEMENT ASSOCIATION) is "initials": 65 pairs no report showed before. An apostrophe no longer hides a pair
  (EDDIES, EDDIE'S OF ROLAND PARK).
- **Cut at 38.** `cut_at_38` marks a side whose filed text fills the FEC's 38-character field, so a cut text is not
  taken for the firm's name.

The report holds 150 pairs: 80 shorter name, 65 initials, 4 slips, 1 after a separator. The output is the same
byte for byte.

## Root fixes designed by three engineers and decided with a reviewer (2026-12-15)

At the owner's request three software-engineer reviewers, each in a worktree of its own, measured a root fix for
the five open items on the whole file from one lens each (correctness, simplicity, risk), and a supervisor
decided each item with them. Done:
- **A house number filed alone** (2655 in the street box) is the house, kept as filed, no longer a unit `# 2655`
  with an empty street (`standard_street`, when the second line is empty; a lone number on the second line is
  still a unit). It is no proof in matching (`proof_of_filings`: two namesakes filing 2 share no street), it gets
  no map point (`is_street_address`: a lookup could return another street's house with that number), and
  `house_number` reads it so the house report lists it beside the donor's street at that number. 66 filings of
  32 donors; no donor key changes. COLCHAMIRO, EVAN's 306 E93RD , 2A, read as 306 before, takes a row: 306 E 93RD
  ST # 2A, with its map point.
- **One street under two ZIPs** is listed: a house of the report is one donor's house number in one state, and
  each side a place (street and ZIP), so `house_spellings.csv` has `zip_a` and `zip_b`;
  `addresses_left_as_filed.csv` has `other_zip` for such a pair. Code joins nothing. 53 houses are filed under two
  ZIPs (counted by exact street; the 57 of the earlier section counted otherwise).
- **The filed ZIP+4** is shown beside each side (`plus4_a`, `plus4_b`), read from `data/raw` by sub_id; the
  output keeps five digits. A +4 covers a block face or a building, not one house: 563 ZIP+4 codes are filed
  with more than one street, and BURNSTEIN's E and W MERRILL ST share one. Evidence for a reader, never a rule.
- **Company words written short** are a kind of the company report ("short word"): `company_short_words.csv`
  gives each short word the words it can stand for (ENT is ENTERTAINMENT for one firm, ENTERPRISES for another),
  compared word by word; no name is written out. 13 pairs.

The reports: `house_spellings.csv` 118 pairs, `employer_spellings.csv` 163 pairs, `address_review.csv` 27.
The output: 67 filings of 33 donors (the house number moves from the unit to the street, and COLCHAMIRO's row);
no other cell, no donor key.

Left, measured: applying the Census reading in code. Of today's pairs it would drop a unit or floor the donor
filed in 4 of 7 (ISAACSON UNIT 304, GLASER 19TH FLOO), write a direction one never filed (MILLER), and clean.py
would read what an online service wrote into the cache after an earlier run, so two runs could differ: against
the rule that a run gives the same output every time.

For the owner's word: settling in code a ZIP that is not one of the filed city's (21 filings of 14 donors at most,
KHODARI 90310 to 90210), and giving a house number filed alone the donor's one street at that number (46 filings
of 20 donors, after matching, no key changes).

Found in passing and not measured as a change: street proof compares the street text without its ZIP, so 100
MAIN ST in two states is a shared street (the owner's definition of proof; measure before asking); unit text left
inside the street when the parse fails keeps 7 house pairs open (19TH FLOO, TSDE, BOX 366).

## One street rule for matching and the proof (2026-12-15)

The guard of the same day ("a house number filed alone is no proof") was written in `proof_of_filings`, which the
proposals and `changes.py` read, but matching builds its profiles' streets itself in `build_profiles`
(`matcher.py`), so there a bare 2655 still counted as a street two namesakes could share. Both now read
`streets_as_proof` in `proof.py`. Today no two names share a bare number, so the output is the same byte for byte;
the rule holds for the next pulls.

Measured the same day and not done: tying a street to its ZIP5 in the proof (100 MAIN ST in two states would no
longer be shared). On the whole file it splits 6 donors (133 filings, $546,660): WEINER, ERIC (Palm Springs and
Lake Worth FL), SIMON, BEN (Calabasas and Agoura Hills), THALHEIMER, RICHARD (Ross and San Rafael, $415,000),
SATTER, STEWART (Lantana and Manalapan), NYE, TIMOTHY (Silvana and Arlington WA) and SASSOON, LILY (San Francisco
and New York, $50). In five of them one street under two neighbouring ZIPs (a box ZIP, a town line) is one house,
so the split would be wrong; only SASSOON may be two people, and she is in the house report. The street stays
proof as it is.

## A unit typed after the street (2026-12-15)

Eight house pairs were one street with a unit, a floor or a box typed after it in the street box (19TH FLOO,
26TH FLO, PH 703, UNIT 304 PACIF, BOX 366, N/A). The review of 2026-12-12 decided that such one-off texts are rows,
not parser code, and the supervisor agreed. Seven rows of `address_rules.csv` give each its donor's street and
put the unit in the unit box (FL 19 serves CYPERS and GLASER at 10250 CONSTELLATION BLVD); for BEDNYAK's 57 MAPLE
HILL ROAD N/A the row of 2026-12-12 that fixes his city now gives the street too. Each row says it was proposed
from the donor's own filings and not yet read by the owner. KAVANA's TSDE is left: what it stands for is not clear.

Effect: 14 filings of 8 donors; two of them take a map point a few metres from the old one. The house report went
from 118 to 110 pairs.

## Two fills from the donor's own filings, agreed by the owner (2026-12-15)

The owner answered the two questions of the root-fix review: yes, if convinced. Both were measured on the whole
file and every changed filing read beside what the donor filed; no donor key changed.

- **A ZIP that is no USPS ZIP of the filed city** (`settle_zip_by_city`, in `clean_addresses` after
  `align_place`): one donor's house under one name, street, city and state, filed with a ZIP USPS does not give
  that city, takes the one ZIP of the same house that it does, when that ZIP is filed as often or more. 21
  filings of 14 donors ($451,136): KHODARI 90310 to 90210, GOLDSTEIN, LAWRENCE 33148 to 33418, CHANIN 20714 to
  20814, WEINSTOCK 33180 to 33480. Five of the slips were no USPS ZIP at all (11376, 11567, 80114, 33148, 36210),
  which had no centre and no county. Two ZIPs that both belong to the city, and two cities, stay as filed in
  the house report. The ZIP+4 is not used.
- **A house number filed alone** (`fill_number_only_streets`, in `standardize_donors` after `align_houses`, by
  donor key): it takes the one street the donor files at that number in that ZIP. 46 filings of 20 donors
  (SMITH, COLIN 2655 E LAKE OF THE ISLES PKWY; ETKIN, BRUCE 70 FIVE TREES), and they take a map point. A number with
  no such street, or with two, stays as filed.

The house report went from 110 to 76 pairs.

## The patches left after the review, removed or kept (2026-12-15)

The owner asked for the remaining patches to go. Each step was measured on the whole file.

| Patch | What was done |
| --- | --- |
| A committee's name boxes emptied in `clean_names` and again for every non-person at the end of the donor steps | the first went; same output |
| A committee registered under one FEC number had its keys joined by `apply_curated_key_merges` and again by `canonicalize_committee_names` | the second only writes the reviewed name now; same output |
| The rosters (`leaders.csv`, `key_accomplices.csv`) loaded with their addresses as typed, so 777 THIRD AVE beside the filings' 777 3RD AVE made a second address | the loader reads roster addresses through `standard_address`, the form of the filings; one leader today |
| Held filings take a temporary key (donor key and sub_id) during the donor steps, then their group key back | kept: it is three lines; the alternative is a test in eight steps |
| Foreign addresses cleaned, then put back as filed | kept (measured earlier): it keeps them as filed through every step |

## The work status out of the employer box, inside the cleaning too (2026-12-15)

Since the morning the output's employer box held a company only, but inside the cleaning it still carried the
status words (RETIRED, SELF-EMPLOYED, NOT EMPLOYED) until `resolve_employers` read the status and emptied them:
`settle_retired_employer` wrote RETIRED into the box, and `classify_employer_status` read RETIRED from it.

Now `read_work` takes a status out of the employer box into the working column `_work_status`, and the box holds a
company or nothing from there on. `settle_retired_employer` marks a retired filing in that column (its company
still goes to the previous employer), a reviewed correction that writes the employer box sets the column from
what it writes (DENLOW's correction to JAMS, MEDIATOR clears the RETIRED of RETIRED JUDGE MEDIATOR, as before),
and `classify_employer_status` reads the column first. `resolve_employers` now runs on the cleaned frame with its
working columns, then the output columns are taken.

The output is the same byte for byte.

## Unneeded CSV files and repeated code, checked (2026-12-15)

- **Every CSV is read.** Each of the 39 files under `data/` is read by the code (the raw file, rules, config,
  reference tables, caches); none is dead. `data/raw/replaced_filings.csv` is the log `pull.py` keeps of the
  filings the FEC replaced, and `zcta_state_rel.csv` is read by the website and the chatbot.
- **Rows another source gives, measured.** The three rows of `entity_overrides.csv` that restate the FEC's own type
  (AMERICAN ISRAEL PUBLIC AFFAIRS COMMITTEE, HDS HERCULES, the NON FEDERAL fund) are needed: the FEC's type is kept
  for 11% of the filings only, and without the rows their 10 filings ($51.6M) become committees.
- **`foreign_filings.csv`** holds one reviewed filing (Toronto, Ontario, filed as TORONTO, OH): Toronto, OH is a
  town, so code cannot tell, and as a row of `address_rules.csv` the filing would no longer be kept as filed. It
  stays.
- **One way to read a column as text.** `fillna("").astype(str)` was written in 16 places; it is `filled_text` in
  `fec/common/text.py`, beside `stripped_text` and `upper_text`, which now build on it. Same output.

## More code cleanup (2026-12-15)

- Two guards only the tests reached went: `_apply_fec_types` asked whether `fec_entity_type` exists and
  `_name_short_employers` whether `_short_employer` does; both columns are always there in a run
  (`_prepare_records`, `read_work`). The tests give their frames the columns.
- `clean_records` said it applied "record rules, then curated overrides", and its log line "[3/5] Applying
  corrections"; it cleans names, types and addresses and reads the work fields. Both say so now.
- `word_lists.csv` was read once for each list (about 60 times a run) and `employer_name_rules.csv` twice: each is
  read once (`word_list_rows`, `_employer_rule_rows`); `categorize.py` reads the word lists the same way.

Same output byte for byte.

Seen and left for the owner: 27 rows of `address_rules.csv` cite `data/reports/review/source_review_2026-10-13.json`
and 112 cite case IDs (A0010), and the file is gone, so their evidence cannot be opened; the raw file writes
`is_individual` four ways (f, False, t, True) because two writers filled it over time, which `clean.py` reads
either way.

## One form for the FEC's person flag in the raw file (2026-12-15)

`data/raw/contributions.csv` wrote `is_individual` four ways: `True` and `False` from `pull.py` (it writes the
API's boolean), and `t` and `f` on 170,029 older rows from an earlier writer (2021-12 to 2025-11). The owner
agreed to one form. The `t` and `f` rows now read `True` and `False`, the same in the golden sample
(`tests/fixtures/golden_raw.csv`, 6,451 rows); every other field of every line is the same character for
character. `_prepare_records` reads `True` alone. The output is the same byte for byte.

## Rule sources that pointed at deleted files (2026-12-15)

112 rows of `address_rules.csv` cited the review of 2026-10-13 or 2026-10-28 by a case ID (A0010) and a file under
`data/reports/review/` or `address_review_cases` that no longer exists (reports are not kept in git). Read again,
98 of them carry their links in the source itself (the filing's image on docquery.fec.gov, a professional or
official page) and the other 14 state their reason from the donor's own filings ("the same donor files SAINT 19
of 26 times"); none rests on the lost file alone. The pointers to the deleted files went from 51 sources (and one
each in `employer_name_rules.csv` and `filing_corrections.csv`); the reasons and links stay, and the case IDs stay
as labels of their review. Same output.

## The clean-up plan from the start (2026-12-15)

The owner asked for the whole code to be shaken out "by the book", setting aside earlier design decisions, with the
current output no yardstick: logic is. Four engineers (an architect, a data-quality reader, a minimalist and a
test engineer) each wrote a plan, read the other three and objected with evidence; a judge ruled on every
disagreement and wrote one plan. The rule it rests on: each fact is decided once, at the first point where
everything it needs is known, and nothing later writes over it; a filing's own facts come from that filing, the
reference tables and reviewed rows, never from a count over the whole file or the order of the rows. What does
not bend: no join without proof, no guessed job or employer, no model inside clean.py, geocode.py or loader.py.

The branches, in order (foundations first, identity changes last and each alone):

1. `pull-safe-raw-file`: The next real pull cannot break or corrupt the raw file.
2. `rules-read-as-arguments`: No data/rules file is read at import time, so tests can feed their own rows.
3. `proof-tools`: The tools that judge every later branch exist and can fail.
4. `changes-and-categorize-truth`: The last check before a merge cannot pass an identity change unseen, and categorize.py cannot write a row twice.
5. `delete-what-changes-nothing`: Remove code and lists with no effect, and move the word lists still in the code into data/config, byte-identical.
6. `one-home-per-decision`: One file for one kind of decision; files that duplicate another go.
7. `geocode-and-loader-fixes`: Each stage after clean answers its own question once and rightly.
8. `address-parser-slips`: The address reader loses and invents no part of a filed address.
9. `anchor-rules-on-filings`: Every per-donor reviewed row points at filings, not at a hashed key or a name prefix. Byte-identical.
10. `proposed-rows-not-applied`: A row nobody read is a proposal, in the file and in the code.
11. `no-guessed-jobs`: No code and no row writes a job or employer the filing does not name.
12. `corrections-first`: A reviewed cell is the filing's text from the first step, so matching sees it and nothing can overwrite it.
13. `work-status-one-reader`: A work status is read once, from a table, into _work_status.
14. `retired-company-read-once`: A retired filing's company, the category and the previous employer are each decided in one place.
15. `work-fields-local`: What a filing's two boxes say depends on that filing alone.
16. `foreign-by-rule`: A foreign address is marked once and never cleaned and restored.
17. `match-profile-zip5`: No two filings join without proof, and the result does not depend on row order.
18. `addresses-after-matching`: Nothing before matching compares two filings' addresses; one pass by donor key decides spelling.
19. `match-reads-donor-only`: Name comparison and rarity read only the donor and the reference tables.
20. `donor-name-column`: A filing keeps the name it filed; the donor's shown name is one separate fact.
21. `fec-entity-type`: The entity type comes from the FEC's code for every filing, not from name patterns and counts.
22. `stages-shape-and-docs`: The packages have the shape of the stages and the documents say what holds.

Left for people: reading filings or public pages to prove one person, the FEC backfill of the entity type
(it needs the owner's API key), and a real geocode.py run after the address branches.

## Branch 1: the pull cannot break the raw file (2026-12-15)

`pull.py` appended rows with the csv module's default line ending (CR LF) to a raw file whose lines end in LF;
`drop_replaced_filings` then split the whole text on CR LF and stopped, after the new rows were appended and
before any replaced filing was dropped. It also paired rows with physical lines, so a cell holding a line break or
an empty line would have dropped the wrong filing, and it rewrote the raw file before the log and the rules.

- Every writer of the pull writes LF. `drop_replaced_filings` reads and writes rows with the csv module and drops
  a row by its own sub_id. It writes `replaced_filings.csv` first, moves the rules, and replaces the raw file last,
  through a temporary file, so a stop half way leaves the raw file as it was.
- The rules followed a new ID by replacing every number in the whole text, sources and notes included. Now only
  the columns that name a filing change (`sub_id`, `anchor_sub_id`, `match_sub_id`); a source keeps the filing
  that was read, and `replaced_filings.csv` says which took its place. For that, `contributor_name_rules.csv`
  names its filing in a `sub_id` column (40 rows held it in `raw_value`).
- Four rule files had quotes the csv module does not write (around texts with no comma); they now read the same
  as the module writes them, so a rewrite changes only the cells it moves. `.gitattributes` keeps git from
  changing the line endings of data and fixtures.
- A test pulls twice into an LF file with a cell of two lines.

Same output byte for byte.

## Branch 2: the rules are read by the command, not at import (2026-12-15)

Eleven modules read a file of `data/rules` when they were imported, so a test ran on the live reviewed rows and
a change to one row could turn a code test red; tests changed rules by patching module globals. Now each file has
one reader (`read_identity_rules`, `read_company_names`, `read_filing_corrections` and the others). `clean.py` and
`loader.py` read them all once through `read_rules()` (`fec/rules.py`, one frozen record of what the readers
return); `changes.py` and `geocode.py` read only the file they need; each step is given the part it applies. A
test gives a step its own rows (`tests/rule_rows.py`); the shape of the live files is checked on purpose in
`tests/test_rule_files.py`. Deleting a row of any rules file now fails only the golden test, which runs the real
rules. Word lists in `data/config` are language, not decisions, and are still read where they are used.

Seen and left: `apply_filing_corrections` fails on a column of `filing_corrections.csv` with no filled cell
(never the case today); it goes with branch 12, which moves the corrections to the first step. Same output byte
for byte.

## Branch 4: changes.py sees every identity change, categorize.py writes a text once (2026-12-15)

- `changes.py` let a split pass as "proposal" by reading `identity_proposals.csv` from disk, whatever its kind.
  Now it decides from the two files it compares: a split whose sides share a street, ZIP5 or employer
  (`share_proof`) stops the run unless a `separate` row covers it; a split with no shared proof is listed and
  waits for a reading.
- New kinds: `renamed` (every filing of an earlier key moved to one new key; it stops while a `merge_keys` or
  `donor_name` row names the old key), `held to confirmed` (gated like a join) and `confirmed to held` (listed).
  A new filing joined to an earlier donor with no shared proof stops the run.
- `categorize.py` asked again about texts the table already had, so a second run wrote a second row that the
  reader then kept in silence. It now skips them; a text the models did not agree on gets no row and stays in
  the report; the rows it writes say "proposed" in their source. Whether `clean.py` applies them is branch 10.
- `read_map` stops on a repeated key (no live file has one). The report paths are defined once, in
  `fec/common/settings.py`.

Same output byte for byte; `changes.py` against `main` exits 0 with no row.
## Branch 3: the tools that judge a change can fail (2026-12-15)

- The golden sample is copied from `data/raw` line for line (a pandas round trip had written 100.0 for 100.00 and
  emptied N/A) and stops when a sampled donor is not whole: 10,166 filings of 1,122 donors.
- `tests/test_invariance.py` states four properties on the sample. Three fail today and are marked as expected
  failures, so the branch that fixes one turns its test green: the row order changes HELLRING, LAWRENCE (5
  filings); without the key cache KANE, STEVEN and PRICE, BRIAN split and GAHFI's shown name changes; a stranger
  with a sampled donor's surname, city and ZIP moves the city of ALTHEIM (9 filings), NEMES (3) and GANZ (2).
  `read_work` on the whole file equals `read_work` on each donor alone.
- The quality gate: a check that cannot find its column fails instead of "not run"; the ZIP of another state
  allows 0 (was 99); "half the filings have a ZIP" went; the category check reads the reviewed files instead of
  running the pipeline's own code again; new checks for the sub_id, the date, the period, a blank donor key, the
  identity status, a known committee, and a rule row whose sub_id names no filing (file, line, column). The
  loader runs the same checks. One test gives each check a row that breaks it.
- `tests/test_rule_files.py` checks every rules file: header, required fields, source, action and status, no two
  rows for one case, and FEC links with their period (the two that lacked it now name it).
- `geocode.py` refuses to save when a cleaned column it should not touch changed. GitHub loads the committed
  output into PostgreSQL 16 on every push (job `load`).

Same output byte for byte.

## Branch 5: what changes nothing goes, the lists left in code move out (2026-12-15)

Each item was taken out and the whole file run again (`clean.py`, `geocode.py --cache-only`); the cleaned file,
every report, the quality gates and the key cache are the same byte for byte as before the branch.

- Word lists deleted: `self_marker_alone` (SELF and SELFF are rows of `status_spellings.csv`, read before the
  marker is looked for; SSELF, filed by nobody, became a row there too), `skip_employers_own`,
  `not_real_employer_own`, `committee_tail_kept` (the guard fires on no filing: no committee in the file ends
  with a comma and one of its seven words; the 20 filed names that do, DEMOCRACY ENGINE, LLC among them, are
  organisations), `retired_words` (a slip of RETIRED is read by `status_word`), and the four category names no
  code writes (CONGRESSIONAL CAMPAIGN, SENATE CAMPAIGN, POLITICAL ACTION COMMITTEE, PARTY ORGANIZATION).
- Kept, though the plan listed them: `no_role` and `name_joining_words`. The whole file does not touch them today,
  but each decides a text a later pull can bring, and no other table answers it: without `no_role`, SELF, RETIRED
  TEACHER would read as a working SELF; without `name_joining_words`, BOARD OF RETIRED (a name cut at 38
  characters) would read as a retired BOARD OF. Their unit tests stay. The second `reviewed_employer_name` call
  in `_fill_from_status` stays too: it gives the reviewed name to a company read out of the occupation box
  (PRESIDENT, RELAY HUMAN CLOUD, INC). The file did not change without it only because the donor step after
  matching names every employer again, and a later step must not be what makes an earlier one right.
- A `missing_values` word is in no other list, and a test says so: EMPLOYED left `filler_words` and NA, N/A,
  NONE, UNKNOWN left `not_a_street`; both readers now read `missing_values` beside their own words.
- HOUSEWIFE is no longer taken out of the statuses that are no occupation: `status_spellings` writes it
  HOMEMAKER when the box is first read, so the exception met no text. Measured on a full run: nothing changes.
- The committee name rule type went: its two rows are `exact_name` rows, applied with the other name rows.
- Code with no effect: the first-name half of `preclean_name_punctuation` (`read_name` drops the same
  characters), the second reading of every employer in `previous_employer.py` (the cleaned box is used as it
  stands when it names a company), the counts three steps returned to nobody, two working columns the column
  filter could not keep, and in `standard_form.py` the POB and P O B before a number (the PO box pattern reads them).
- Lists moved out of the code: the care-of words and the PO box spellings (`word_lists.csv`), the ordinal endings
  (`address_words.csv`, kind `ordinal_ending`, read by `standard_form.py` and `donor_addresses.py`), the unit words
  typed before a street (now the one unit table: checked on all 25,452 distinct filed addresses, both lines,
  the same standard form), and the four Nominatim kinds of `providers.py`.
- `fec/cleaning/reports.py` writes the three reports; `CLEAN_COLUMNS` holds `employer_status`, so no stage spells
  the cleaned columns by hand. The docstrings of `fec/cleaning/pipeline.py`, `fec/matching/pipeline.py`,
  `donor_work.py` and `proposals.py` follow the code's order.
- Not done here: the literal statuses of `fill_occupation_from_donor` (branch 11 deletes the step), and the
  word-list rows said to match nothing beyond those named above (no list of them was kept; finding them takes a
  run per row). The plan asked for one commit per list; the branch is one commit, measured as a whole.

The review ran it again: base commit 2029ea4 and the branch, each with the key cache of `main`, `clean.py` then
`geocode.py --cache-only`. The cleaned file (228,031 filings), the six reports and the key cache are the same
bytes; `changes.py --base 2029ea4` says no change and exits 0; 216 tests pass, 3 xfail as before. The address
reader was compared on the 25,452 distinct filed addresses, each also with its two street lines swapped: 0 of
50,904 differ.

What the same output does not show, measured by reading invented texts with both versions:

| Text, were it filed | Before | Now |
| --- | --- | --- |
| DISABLED, HOME MANAGER, STAY-AT-HOME MOM, PHILANTHROPIST or RET alone in the employer box (0 filings each) | no company, status `missing` | kept as the employer, status `active` |
| RETIREFT in either box (0 filings) | retired | not read as retired |
| A committee filed as ACME PAC, INC or SMITH FOR CONGRESS, JR (0 filings) | the tail stays | the tail is cut, as any other tail |
| LOT 5 123 MAIN ST, FL 3 200 PARK AVE, ROOM 4 12 OAK ST (0 filings) | left as typed | 123 MAIN ST, LOT 5: every unit word of the unit table is read before a street, not four of them |
| 100 POND ST ATTENTION BOB (0 filings) | left as typed | 100 POND ST: the four care-of words are read in every place |
| SSELF alone in the occupation box (0 filings) | SSELF | SELF-EMPLOYED |

Left for the owner: the first two rows. If one of those texts is ever filed, the answer is a row of
`status_spellings.csv` (a status) or a word of `roles` (a job in the employer box), read where the box is first
read; no list of their own.

## Branch 6: one file for one kind of decision (2026-12-15)

Each decision now lives in the one file that holds its kind, and the files that repeated another went. Run on the
whole file with the key cache of `main` (`clean.py`, `geocode.py --cache-only`): the cleaned file (228,031
filings), the six reports and the key cache are the same bytes as at da26069; `changes.py --base da26069` says no
change and exits 0.

| What moved | From | To | Code that went |
| --- | --- | --- | --- |
| The reviewed type of 9 names (MANZANITA ACTION FUND, FIRST CENTRAL SAVINGS BANK, AIPAC as the paying organisation...) | `data/rules/entity_overrides.csv` | the `entity_type` column of `contributor_name_rules.csv`: 4 rows that rename a name filed as a person's give the type too, 5 rows give it to the name as it reads | `apply_entity_overrides`, `read_entity_overrides`, and the second reading of the file in `normalize_business_names` |
| The current name of 10 committees the FEC registers under two names (11 rows: SUNPAC had two) | `merge_keys` rows with `canonical_name` in `donor_identity_rules.csv` | 12 `exact_name` rows of `contributor_name_rules.csv`, one per older name as it reads (ANDY BARR FOR CONGRESS with and without ", INC."), read before matching: the two names give one key without a merge | `canonicalize_committee_names`, `IdentityRules.committee_names`; a `merge_keys` row with a `canonical_name` now stops the run |
| 3 texts that are a status (SELF-EMPLOYED PROGRAM, SELF-EMPLOYED, CONSULTANT FOR WITHIN H, NOT EMOLOYED) | `rename` rows of `employer_name_rules.csv` | `data/config/status_spellings.csv` | none |
| 8 rows that made one donor's own name in the employer box SELF-EMPLOYED (CLARA SPALTER MILLER, AZRYEL KATZ, ...) | anchored `rename` rows of `employer_name_rules.csv` | 13 rows of `filing_corrections.csv`, one per filing that carries the text (CLARA SPALTER MILLER 6) | none |
| The address cells of 7 filings (GREENSPAN 1, CHAPMAN 3, TUCHIN 1, HEYMANN 1, SAMUEL / GOOD HEALTH 1) | `filing_corrections.csv` (applied after matching) | 7 rows of `address_rules.csv` with `match_sub_id`, matched on the street as it reads when the address rules run (before matching); the file keeps the work cells only and its reader refuses any other column | none |
| The FEC's entity type, contributor ID and image number of 24,100 filings | `data/raw/fec_source_fields.csv`, joined by sub_id | the last three columns of `data/raw/contributions.csv` (empty for the 203,931 filings pulled before they were kept); `contributor_year` went (nothing read it) | `attach_fec_entity_type`, `append_source_fields`, `build_source_row`; `pull.py` stops before appending to a raw file of other columns |
| The state of each ZIP area, for the database | `data/reference/zcta_state_rel.csv` | the table `zcta_state_rel` keeps its name and columns, filled from `zcta_county_rel.csv` (the first two digits of the county FIPS) | none |

The fold was checked cell by cell: every one of the 228,031 rows keeps its 17 filed cells, and the 24,100 rows of
the source file found their filing. The golden sample (`tests/fixtures/golden_raw.csv`) was folded the same way and
its expected output did not change.

The database, loaded into an empty PostgreSQL 16: every table but `zcta_state_rel` comes from the same cleaned
file. `zcta_state_rel` has 34,117 rows instead of 32,989: 1,318 ZIP areas of the 2020 Census file and of GeoNames
are new, 190 ZIP areas of the older list are gone (no filing has one), and 5 change state, each to the state the
Census puts its county in: 67950 (Elkhart, KS, was OK), 80758 (Laird, CO, was NE), 83312 (Almo, ID, was UT), 88063
(Santa Teresa, NM, was TX) and 88220 (Carlsbad, NM, was TX). No filing has one of the five ZIPs.

What the same output does not show, for a later pull:

| Case, were it filed | Before | Now |
| --- | --- | --- |
| One of the 9 reviewed names with other punctuation (AMERICAN ISRAEL PUBLIC AFFAIRS COMMITTEE.) | the type by the name's key (punctuation aside) | the type the code reads, unless a row names that spelling: a name row matches the name as it reads |
| A new filing of one of the 8 donors with their own name in the employer box | SELF-EMPLOYED, by the donor's row | the text as filed, a company: a filing correction names one filing. A new one needs its own row |
| SELF-EMPLOYED PROGRAM or NOT EMOLOYED in the occupation box (0 filings) | left as filed | the status, as every status spelling is read in both boxes |

Kept apart, as ruled: `addresses_left_as_filed.csv` takes a pair off a report and changes no address, so it is not
an address rule.

Read again by a reviewer before the commit, from the diff and not from the report: the raw file was compared cell
by cell with the two files it replaces (228,031 rows, 0 differ; the 24,100 source rows all found their filing, none
twice; `contributor_year` was the year of the date in every row, so nothing was lost with it); `clean.py` and
`geocode.py --cache-only` were run again with the key cache of `main` and gave the same bytes; the loader was run
into PostgreSQL 16 and the ZIP figures above were counted again from the two reference files. A committee's key is
its name, so a name row joins nothing the `merge_keys` row did not: each of the 10 committees keeps the key it had.

Left for the owner: the three cases of the table above, should one be filed (a row answers each); and the 5 rows of
`contributor_name_rules.csv` that give a type and leave the name as it is, which are name rows only because the
type lives in that file.

## Branch 7: each stage after clean answers its own question once (2026-12-15)

Audit #21, #23, #24, #25. The cleaned file did not change by one byte (`changes.py` against 2d5bde3: no change).
The database was loaded from the same file before and after into PostgreSQL 16 and compared by donor key, address
and company name.

| Part | Before | Now | Measured |
| --- | --- | --- | --- |
| Geocode cache | `source` held either who placed the point or how a lookup ended (`not_found`, `transient_fail`) | `source` only names who placed the point; `lookup_status` says how the last lookup one by one ended. A one-off conversion moved 1,026 entries (1,029 with a status in all), kept every one of the 18,650 points with its value and source, and every accepted point the same | 0 coordinates changed |
| An address no lookup found | took no later Census point | takes one, like an address with no point | the 20 such addresses whose Census check had matched were asked again: none has a Census point at the filed house number and ZIP (Queens numbers written 7342 for 73-42, another ZIP), so none moved |
| `address_review.csv` | only what the Census did not find exactly | also what no lookup found (column `lookup_status`) | 28 rows, now 33: 5 the Census found exactly at no accepted point |
| Rosters | every roster person became a row; a person who files carried the roster's address and names into the donor's rows | a person who files adds only image, committees and card; one row per person the filings do not know, employer under its reviewed name, status read like a filing's | 2 roster addresses no longer linked to donors who file (1 WORLD TRADE CTR FL 65; 5588 LN LAKE RD); 4 roster employers take the reviewed or tidy name (BLACKSTONE, BLOOMBERG, US HOUSE OF REPRESENTATIVES, US DEPARTMENT OF STATE); Jeffrey Epstein's card, with no job in the roster, has an employment `missing` / NO OCCUPATION, as a filing with empty boxes |
| `leaders.csv` WULIGER, TIMOTHY | `create_if_missing=true`, though he files 73 times | `false`; the loader now stops on such a row | |
| `new_occupations.csv` | filings only | the roster people the filings do not know too | 32 roster texts listed |
| Offices | every publishable office inserted as typed, the non-primary ones deleted again after; a fallback primary that never fired (0 companies) | only the publishable primary office is inserted, in the standard form | the same 8,177 companies have an office; 3,348 offices have their unit in `street_2`, 749 a standard street, 27 the USPS city (MC LEAN); 316 offices now share the donor address of the same text, with its point (at most 2.7 km from the office's own); 6 donor PO boxes lose the point a non-primary office at the same box gave them |
| Shown names | a short word with no vowel was read as an acronym; DSCC, DCCC, NRSC, NRCC were written out | the acronyms are `name_acronyms` in `word_lists.csv`: 828 words added, those the old rule showed in capitals less the USPS street short forms filed mostly in streets (PLZ, PH, CV) and the words filed mostly as a person's name (HY, SY, WM), less BY, DRY, FRY, SHY, SKY, SPY; FL stays (Florida in MARION COUNTY FL); the four committees and six initials (JJ, CP). `name_spellings.csv` changes capitals only (a test checks it); `name_abbreviations` went with the rule that read it | stored text that changes capitals only: 210 street_1, 60 street_2, 9 company names, 8 person names (8 Farther Pt, Ph A, Sky Management, Wm B); the four party committees are shown DSCC, DCCC, NRSC, NRCC |
| `load_donors` | the latest filing by date, row order on a tie | by date, then the higher sub_id | the same names |

The review of the branch loaded the base commit and the branch again into two databases and found the same counts.
Read there, beside the table above:

- The office of a company and a donor's address of the same text are one row of `addresses`, and a row keeps the
  first point found for it, a filing's before an office's. So 316 offices now show the point of the filed address
  in place of the one typed in `employer_locations.csv`: 265 within 100 m, 41 between 100 and 500 m, 8 between
  500 m and 1 km, 2 farther (SHOLOM AND ZUCKERBROT REALTY LLC 2.7 km, MARC M KERNER MD APC 1.3 km). Three offices
  with no point of their own take the filed one (COHEN AND MALAD, NVS, UNIV OF CA).
- Every word that changed capitals was read: 52 street words (Plz, Ph, Cv, Hl, Rm, Pt, Bldg, Fwy and the like), six
  company words (Sky, By, Vlg, Bldg, Hy-Vee, Fry-Wagner) and seven person names (Hy, Sy, Wm, Bry, Vyn, Lyn, Fry).
  None was an acronym.
- `clean.py` now reads the rosters for its report, so a roster row with an unknown donor key, or one that says
  `create_if_missing=true` for a person who files, stops `clean.py` after the cleaned file is saved, where it
  stopped only `loader.py` before.
- The five address columns are named once, `ADDRESS_COLUMNS` in `fec/common/columns.py`.

Left for the owner:

- `name_acronyms` holds 828 words taken from what the old rule showed in capitals, not read one by one (LLLC and
  VP. are among them). A word shown wrongly in capitals is fixed by deleting its row.
- The 20 addresses the Census matched but placed at another house number or ZIP (Queens numbers filed 7342 for
  73-42) have no point; reading a hyphenated house number as the same house is a change to
  `_is_same_house_number` in `fec/geocoding/providers.py`, not made here.
- The six donor PO boxes that lost the point of a non-primary office, and whether a primary office at a PO box
  should give its point to a donor's box at all: `geocode.py` gives a PO box no point.
- The roster files still hold an address, employer and occupation for the people who file; nothing reads them.

## Branch 8: the address reader loses and invents no part of a filed address (2026-12-15)

Audit #6, #31, #35, #36. `changes.py` against 239ffcb: one column changed, `contributor_street_2`, on 194 filings of
18 donors ($123,253.15). No street, city, state, ZIP, donor key or map point changed: the geocode key holds no
unit, so no address lost its point.

| Part | Before | Now | Filings |
| --- | --- | --- | --- |
| A floor on the second line in Florida (`FL 4`) | the digits were stripped, `FL` read as the state, the line dropped as the place again | a unit word with an id is a unit; only the state with the first three or more digits of its ZIP (`FL 334`) is the place | 28 floors return, 7 donors: KROUSE, RODGER 12, LABOVICK 6, SCHNEUR 3, BRAMAN 2, KROUSE, HILLARY 2, GOLDBERG 2, JOBLOVE 1 |
| A second line that repeats the place, cut by the field | compared with the start of the city only | also with each word of the city and every USPS city of the ZIP, by letters: `LOUI MO` (SAINT LOUIS), `CINC OH` (CINCINNATI, a USPS city of 45249), `BERL` (WEST BERLIN), `# LAJ` (LA JOLLA), `FL BOCARA` (BOCA RATON), `OAKS` (THOUSAND OAKS, a USPS city of 91320) | 8 emptied |
| A second line naming who receives the mail (`C/O CACACE TUSCH & SANTAGATA`, `ATTN SBKHOU`) | kept in the unit box | read as on the first line: not part of the address | 155 (154 of them BLUMENTHAL FOR CONNECTICUT, unit `STE 301` stays) |
| A placeholder on the second line (`NONE`, `HOME`) | kept in the unit box | cleared, as on the first line (`clear_non_street` reads both lines) | 3 |
| A word filed twice (`8 8 MILE RD`, `13900 BORA BORA WAY`) | the second dropped | kept; only a street type typed twice is written once (`320 W 31 ST STREET`) | 0 today |
| A direction ending the street when the city starts with it (`55 CENTRAL PARK WEST`, WEST NEW YORK) | cut as the place | a single word of the city after the street counts as the place only when a comma or a period sets it off (`3208 BLOOMFIELD SHORE DRIVE, WEST`); the whole city, or two words of it, as before | 0 today |
| "Is this city a USPS city of this ZIP" | `standard_city` compared full names; `settle_state_and_zip` and `settle_zip_by_city` compared with the raw USPS list, so MOUNTAIN BROOK (USPS: MOUNTAIN BRK, 35213) was no city of its own ZIP | one function, `city_is_in_zip` in `standard_form.py`: the city against the USPS names of the ZIP each put through `standard_city` | 0 today |
| Address rules | matched the text left by earlier rows, in file order; a rule with `match_sub_id` also needed its street | each rule reads the filings as they were before any rule; `match_sub_id` names the filing alone and the street is a check that warns; two rules writing one cell of one filing stop the run; a rule that changes no cell is reported | 0 |

The rows of `data/rules/address_rules.csv` that read another row's result were written again against the filed
text, each chain one row keeping every source: RIVER RIDGE LANE UNIT 1, W RESIDENCE 210 LAVACA APT 2810, 12230
HOLLOW ROAD KAMAS 84036, 1777 REISTERSTOWN RD EAST BUILDING (the three sub_id rows of 2026-10-24 and the E BLDG row
went into the one row of the four filings). Gone: two rows that repeated another row's change for fewer filings
(70 LITTLE WEST ST APT 27B, 17555 COLLINS APT 1802), one undone by a later row for its one filing (2660 S OCEAN BLVD
APT 102N), and two that change no cell (10382 BARCAN CIR: no filing files HOWARD COUNTY any more; 1150 KANE
CONCOURSE: the filed city already reads BAY HARBOR ISLANDS, and a rule never guarded it from a later step). 510
rows became 498.

`read_address_words`, the ordinal endings, `zip_place` and `five_digit_zip` moved from `donor_addresses.py` to
`standard_form.py`, so the steps by donor can ask `city_is_in_zip` without an import cycle.

Left for the owner:

- A second line the parser cannot name and that is neither the place, a recipient nor a placeholder stays as
  filed in the unit box (PRIM AR 6, DRFI 4, FALS 4, NEW 6, SIDE, TOAD and the like, besides real units such as PH
  and BOX 346). Emptying filed text takes a reviewed row (`unit` `[CLEAR]`), so none was emptied in code and no
  new report was added for them. Counted in the output after this branch: 941 filings of 46 donors hold a
  second line that starts with no unit word, 42 different texts. Most are real (BOX 346 403 filings, a second
  street such as 213 TIOGA ST, PHA, PHD); about 25 texts, some 45 filings, look like the end of the street or of
  the city cut by the field (NEW, PRIM AR, FALS, DRFI, ROAF, KANE, WIFE). `# AP[T # 503W` (4 filings of SHEAR,
  HERB, filed `AP[T 503W`) is a typed slip of APT 503W.
- The 28 floors change no address key, but a real `geocode.py` run on the owner's machine is still the check for
  the units the website shows.

Review of the branch, the same day: the full run was made again with the key cache of `main` and gave the same
bytes as the engineer's output; `geocode.py --cache-only` looked up nothing (19,378 addresses, all cached, 145,934
rows with a point, as before); the reports did not change; `clean.py` logged no address rule that matched nothing,
moved or changed no cell, so each of the 498 rows changes a cell of a filing as filed. All 194 changed cells were
read beside `data/raw/contributions.csv` (18 groups of one donor and one filed line).

## Branch 9: per-donor rows name filings, not keys or name prefixes (2026-12-15)

A donor key is a name the run gives a group of filings; a reviewed row that names a key stops reaching its donor
when the key changes (the no-cache invariance test: KANE, PRICE, BRIAN split and GAHFI lost his reviewed name).
Every row about one donor now names a filing of theirs, which `pull.py` moves when the FEC re-issues it.

| File | Before | Now |
| --- | --- | --- |
| `donor_identity_rules.csv`, `merge_keys` (362 rows) | `donor_key_a`, `donor_key_b`, applied after the keys were named (`apply_curated_key_merges`, `resolve_donor_key`) | `sub_id_a`, `sub_id_b`: matching joins the profiles of the two filings after its phases, before keys are named (`join_reviewed_merges`) |
| `donor_identity_rules.csv`, `merge_names` (11 rows) | every profile whose name starts with `name_a`, from a state of `state_a` (`_apply_force_merges`, `is_reviewed_name`) | 11 `merge_keys` rows between the first filing of the group's first profile and of each other profile it joined; the action went |
| `donor_identity_rules.csv`, `donor_name` (21 rows) | `donor_key_a` | `anchor_sub_id`: the donor of that filing |
| `addresses_left_as_filed.csv` (5 house pairs) | `donor_key` | `anchor_sub_id` |
| `leaders.csv`, `key_accomplices.csv` | keys followed through the merge rows | the donor's key as the cache keeps it; every roster key was already a key of the output, so the following did nothing |
| `data/cache/donor_keys.csv` | the matcher's key before the reviewed merges (2,083 filings carried the key a merge row dropped) | the donor's key: those 2,083 filings take the key their donor is written under; `keep_earlier_keys` only names groups |

How each key became a filing (script kept outside the repository): the filings the key named in the cache of
`main`, the one whose name and ZIP are the row's first; a key no filing carries today, from the newest key cache
in git history that had it (76 rows); else the row's own name and ZIP. Every row was then checked: its two
filings were one donor in the output of `main`, so no row joins anyone new. Read by hand and noted in the row:

- FUCHS, RUSSELL / FUCHS, RUSS (PALM BEACH GARDENS 33410): the row's key 2ff69ec23157 now names FUCHS, RUSSELL of
  FAIRFIELD CT 06824, another profile; anchoring on it would have joined Fairfield to Palm Beach Gardens. Anchored
  on the row's own name and ZIP: both are already one donor.
- KADISH, SIDNEY / KADISH, SID: the row's ZIP 02459 is SIDNEY's other address (210 NAHANTON ST); SID files once,
  from 121 HIGHLAND ST, WEST NEWTON 02465, beside the SIDNEY of the row's key. Anchored there.
- Four rows (FEINSTEIN, LEONARD; PRICE, STEVEN; MARTUS, JAY; SCHNEUR, EUGENE) had one side whose key no filing
  carries and the other side the whole donor: a key rename, not a join. Kept, on two filings of the donor; they
  change nothing. No row was deleted.
- `merge_names`: the name prefix swept in no filing beyond the names read: MICHAN, CARLOS DAVID is the middle name
  the row was written for. KHODAR, ALBERT and MICHAN, CARLOS DAVID were already joined by matching.

Measured: with the new rules and the converted cache, `clean.py` and `geocode.py --cache-only` give the same bytes
as the commit before this branch (output and every report), and the cache they write is the one they read. `changes.py`: no change.
`changes.py` now reads a join as reviewed when `merge_keys` rows link a filing of each earlier key; a renamed key
needs no review, since no row names a key. The quality check "every sub_id a rule names is a filing" and
`pull.py` read one list of anchor columns (`RULE_SUB_ID_COLUMNS`). The no-cache invariance test passes; its mark
went.

Review, run again from the start: of the 362 `merge_keys` rows, 361 name two filings of the donor their first key
named in the earlier output and FUCHS is the one that had drifted (above); all 373 rows join two confirmed
people's filings that were already one donor, the 21 `donor_name` rows and the 5 house pairs name a filing of the
donor their key named, and the 2,083 changed cache rows each hold the key their filing has in the output. The
output and the six reports of `clean.py` and `geocode.py --cache-only` are the bytes of the commit before this
branch, run beside it. With an empty key cache, on the whole file: the same 20,550 groups of filings, 380 under
another key, and no other cell differs; before, reviewed merges and names were lost there. That run then stops
at the rosters, as it did before: `leaders.csv` and `key_accomplices.csv` still name a donor by key (KOHR, HOWARD
and LEVY, EDWARD took new keys), so the key cache is still needed for them.

Left for the owner:

- The rosters name donors by key. A sub_id column there would free them from the key cache; not done here, since
  the website reads the same keys.
- FUCHS, RUSSELL of FAIRFIELD CT (3 filings, key 2ff69ec23157) and of PALM BEACH GARDENS FL (18 filings) are two
  donors, as before: the row never joined them. KADISH, SIDNEY at 210 NAHANTON ST (3 filings) and at 121 HIGHLAND
  ST (5 filings, SID included) are two donors, as before. Either pair joins with a `merge_keys` row if read as one.
- The name, city and ZIP columns of a `merge_keys` row are what the reader wrote, not what the code reads: only the
  two filings decide.
- A `merge_keys` row that names a held filing or an organisation joins nobody and logs a warning; a row whose
  filing is gone fails the check "every sub_id a rule names is a filing".

## Redesign, branch 1: one vocabulary file (2026-12-15)

The code read its vocabulary from nine files in three shapes: `word_lists.csv` (list, word, note) and eight
two-column tables, each with its own reader call. They are now one file, `data/config/words.csv`, with the
columns `list`, `word`, `means` (what the word stands for, empty in a plain list) and `note`:

| Was | Now, list of `words.csv` |
| --- | --- |
| `word_lists.csv`, 71 lists | the same names |
| `address_words.csv`, kinds number, ordinal, ordinal_ending, street_word, unit | `address_number`, `address_ordinal`, `address_ordinal_ending`, `address_street_word`, `address_unit` |
| `nicknames.csv`, `different_first_names.csv`, `fec_entity_types.csv`, `html_entities.csv` | the same names |
| `name_spellings.csv` | `display_names` |
| `company_short_words.csv` (its `source` column) | `company_short_words` (in `note`, still saying the rows are proposed and not read) |

Every row was copied in file order inside its list; a one-off check, deleted after use, read each old file from
git and found each row, with its meaning and note, in the same order (2,489 rows, 82 lists). One reader,
`fec/common/words.py`: `words()` and `ordered_words()` for a plain list, `word_map()` for a word and its meaning
(a word written twice in one list stops the run), `word_rows()` for pairs that may repeat a word (ASSOC is
ASSOCIATES or ASSOCIATION). A list name the file lacks stops the run, as before. The legal forms moved into the same
file; the states and the ambiguous cities into `fec/common/places.py`; `read_map` into `fec/common/files.py`;
`fec/vocabulary` keeps only `work_words.py`, which a later branch removes with the work heuristics.
`ambiguous_cities.csv`, the occupation tables and `status_spellings.csv` are not touched here.

Measured twice, by the engineer and again by the reviewer, against the commit before this branch (7c435a5), with
the key cache of that commit (the cache of `main` differs from it in 2,083 lines, because the earlier branches are
not merged yet):

| Check | Result |
| --- | --- |
| Rows of the eight old files found in `words.csv`, with meaning and note, in file order | 2,489 of 2,489, in 82 lists, none added |
| `clean.py`, then `geocode.py --cache-only`: `contributions_cleaned.csv`, the key cache, the map cache | the same bytes |
| The six reports of both commands, run on both commits | the same bytes |
| `changes.py --base 7c435a5` | no change, exit 0 |
| `loader.py --reset` of both commits into an empty PostgreSQL 16, 21 tables and views compared on every column that is not an internal ID | all 21 the same |
| `ruff check`, `ruff format --check`, `pytest` | pass; 231 passed, 2 xfailed, as before |
| Changed cells, map points lost | 0 and 0 |

Lines in `fec/`: 8,158 before, 8,157 after. The plan's estimate of 130 was not reached and nothing was cut to
reach it: the readers that went are replaced by `word_map` and `word_rows` calls of the same length, and
`read_map` stays in `fec/common/files.py` because the occupation tables and `status_spellings.csv` still read
through it until their own branch.

Left for the owner:

- `docs/project_rules.md` still names the old files: `word_lists.csv` (word lists section, `fieldless_occupations`,
  `name_acronyms`), `address_words.csv` and `name_spellings.csv`. They are now `data/config/words.csv`, its lists
  `address_number`, `address_ordinal`, `address_ordinal_ending`, `address_street_word`, `address_unit` and
  `display_names`. The sessions do not edit that file on another session's word.
- The 16 rows of `company_short_words` still say they were proposed and not read.

## Redesign, branch 2: five rule files, one reader (2026-12-15)

`data/rules` held nine files in nine shapes, each with its own reader and its own checks. It now holds five, one
purpose each, read by one function (`read_rule_rows` in `fec/rules.py`) that runs one check on every row: the
header is the file's, the action is one the file knows, the cells the action needs and the `source` are filled, a
review status, a reviewed type, a category or a review date is a known one, and no two rows decide one case. The
error names the file and the line. Each step then turns the rows it needs into what it applies (`build_...`).

| Was | Now |
| --- | --- |
| `donor_identity_rules.csv` (534 rows) | `identity_rules.csv`, the same rows and columns, and a column `entity_type` |
| `contributor_name_rules.csv` (70 rows) | `identity_rules.csv`: 65 rows of action `name_fix` (`sub_id` for one filing, else `name_a` for the name as it reads, `canonical_name` the corrected name, `entity_type` kept); the 5 rows that gave a type and kept the name (MANZANITA ACTION FUND, HDS HERCULES...) are action `entity_type` |
| `address_rules.csv` (498 rows) | `address_rules.csv`, action `fix`, columns reordered |
| `addresses_left_as_filed.csv` (63 rows) | `address_rules.csv`, action `left_as_filed`, the same cells (`street`, `city`, `state`, `zip`, `other_street`, `other_zip`, `anchor_sub_id`) |
| `foreign_filings.csv` (1 row) | `address_rules.csv`, action `foreign`, `match_sub_id`; its note and source joined in `source` |
| `previous_employers.csv` (383 rows) | `filing_corrections.csv`, columns `name` and `previous_employer`; no sub_id was in both files. The cell still means the donor of that filing, on all their retired filings |
| `employer_name_rules.csv` | `employer_rules.csv`, the same bytes |

A one-off check (kept outside the repository) read every old file from git and found each row, its cells and its
source, in the new files, each new row matched once: 534, 70, 498, 63, 1, 96, 383 and 2,425 rows. The 13 address
cells of `filing_corrections.csv` the plan names had already moved to `address_rules.csv` (branch 6), and
`entity_overrides.csv` to `contributor_name_rules.csv`.

Measured against the commit before this branch (1c2d7ae), with its key cache (the cache of `main` is behind by the
earlier branches, not yet merged):

| Check | Result |
| --- | --- |
| The objects the steps apply (identity rules, names, address fixes, foreign filings, work rules, filing corrections, previous employers), built by both commits | equal; the corrections differ in one column's dtype only |
| `clean.py`, `geocode.py --cache-only`: the cleaned file, the six reports, the key cache | the same bytes |
| `changes.py --base 1c2d7ae` | no change, exit 0 |
| `ruff check`, `ruff format --check`, `pytest` | pass; 238 passed, 2 xfailed |
| Changed cells, map points lost | 0 and 0 |

The loader was not run: this checkout has no `.env`. It reads the work rules only, and they are equal.

Not done, and why:

- `separate` rows keep their names and places; they were not anchored on filings. 30 of the 95 name no place and
  keep two names apart wherever they are filed (KATZ, DAVID and SHATZ, DAVID), and 19 with two ZIPs decide which
  names are profiled by ZIP5 (`zip_split_names`). A pair of filings says neither, so anchoring changes what the rows
  do. Branch 7 of the plan makes every profile a ZIP5 one and branch 11 moves the separations into the union-find:
  the rows can be anchored there. The `merge_keys`, `donor_name` and house-pair rows and the 11 old `merge_names`
  rows were anchored on filings by branch 9 of the earlier plan.
- One action `name_fix` for a person's name and a committee's: the plan named `committee_name` too, but the code
  does the same for both; a second action would be a second name for one rule.
- Applying stays in each step (by sub_id, by anchor filing, by text): the steps keep different structures, and
  folding the appliers belongs to the rewrites of their modules (branches 5, 11, 12).

Lines in `fec/`: 8,157 before, 8,181 after (+24, not the -260 the plan estimated). The per-file readers and their
checks went (identity, names, address rules, foreign filings, addresses left as filed, filing corrections, previous
employers, the company rules' row check, the occupation table); the one reader with the declared shape of the five
files and their known values is longer than the code it replaced. Nothing was cut to reach a number.

Left for the owner: `docs/project_rules.md` still names the old files (`donor_identity_rules.csv`, `contributor_name_rules.csv`,
`addresses_left_as_filed.csv` and `employer_name_rules.csv`); they are
the files of the first table. The sessions do not edit that file on another session's word.

Review of the branch (2026-12-15), every check run again by a second session:

| Check | Result |
| --- | --- |
| Every old row in the new files, by a second script that compares whole rows, not only keys | 534, 70, 498, 63, 1, 96 and 383 rows equal cell by cell; `employer_rules.csv` and `occupation_categories.csv` the same bytes; the 534 identity rows in the same order; no empty source |
| `clean.py`, `geocode.py --cache-only` on this branch and on 1c2d7ae in a second checkout | the cleaned file (228,031 filings) and the key cache the same bytes; the six reports and `quality_gates.json` the same bytes; the log of `clean.py` the same lines |
| `changes.py --base 1c2d7ae` | no change, exit 0 |
| `ruff check`, `ruff format --check`, `pytest` | pass; 238 passed, 2 xfailed |
| Lines in `fec/` | 8,157 before, 8,181 after |

`data/reports/` is not committed, so `git status` cannot show a report that changed: the reports were compared
with a run of the earlier commit. No cell changed, so no filing was read against the raw file and the golden file
was not rebuilt.

Left for the owner and the next branches:

- The 95 `separate` rows are still keyed by names and places. The plan wanted them on filings before the ZIP5
  profile (its measurement stopped on a separation keyed by place), so branch 7 must anchor them, or read each of
  the 65 rows that name a place, before it changes the profile.
- One apply per kind of key (by filing, by donor, by text) is not written; it goes with the rewrites of the
  modules. The plan's 260 lines for this branch are therefore not saved yet.
- `rule_rows_naming_no_filing` (the quality gate) and `pull.py` still open the files of `data/rules` themselves:
  the gate needs the filings beside the rows, and the pull rewrites the files.
- The loader was not run here (no database). GitHub's `load` job runs it on the push.
- `docs/project_rules.md` names the old files and is not edited by a session on a script's word; the table above gives the
  new name of each.

## Proposed identity rows join nobody (2026-12-15)

The 73 `merge_keys` rows of `identity_rules.csv` whose source says "proposed 2026-12-14 (or 2026-12-15) by two
separate readings, not yet read by the owner" were applied by `clean.py` like reviewed rows. A row nobody has read
now says so in its `review_status`: `proposed`. The reader (`build_identity_rules`) does not apply it, logs how many
wait, and `identity_proposals.csv` lists each as a `proposed_merge` row with its `evidence` and `source` (two new
columns), most money first; that pair is not listed a second time under another kind. Only a `merge_keys` row may
be proposed: a proposed `separate`, `hold` or name row stops the run. The plan counted 74 rows; the file has 73
(six other rows match the words searched: five say "agent" for a registered agent of a company and one links an
insurance reviewers list; none says a model or a reader proposed it).

When the owner has read a row: `verified_fec` or `verified_web` joins the two donors, deleting the row keeps them
apart, and a `separate` row says they are two people.

Measured against 230ce1c (`changes.py --base`), the key cache of that commit kept:

| What changed | Donors | Filings | Money |
| --- | --- | --- | --- |
| A donor splits in two, one split per proposed row | 73 | 1,021 | $7,811,437.58 |
| The shown name: each side shows the name its own filings carry (AARON, JONATHAN; CAYRE, JOE; NEWMAN, JAY; WEINBERG, BARBI; HERSHBERG, MARC; KABINOFF, DEB) | 6 | 18 | $30,730 |
| The employer: the side keeps its own filed spelling (KANE AND KOLTUN ATTORNEYS AT LAW; THRIVE) | 2 | 3 | $950 |
| The previous employer empties: a retired side whose own filings name no employer (ROMBOM, FISCHMANN, CAYRE, CARMINE, LEFFELL) | 5 | 19 | $1,020,375 |

Every changed filing belongs to a donor one of the 73 rows joined; no other cell changed and no map point was lost.
`changes.py` lists 55 of the splits as waiting in `identity_proposals.csv` (no shared proof) and stops on 18 whose
two sides share an employer but scored under the line (MEYERS, THOMAS at STEIN INDUSTRIES, and 17 more): that is
the stop working as meant, and no row was added for it. When the score goes (the plan's branch 9), those 18 join on
their shared employer by proof alone.

Checked again by the reviewer on the full file (228,031 filings), from the key cache of 230ce1c: the run gives the
same bytes twice; each of the 73 rows splits one donor in two and no filing of another donor moves; the 40 other
changed cells (18 names, 3 employers, 19 previous employers) were each read against `data/raw/contributions.csv`
and show what that side filed. The compared run kept the cache of 230ce1c, not of `main`: `main` is several
branches behind and its cache names keys the roster rows no longer find.

Left for the owner:

- Read the 73 `proposed_merge` rows of `identity_proposals.csv`, most money first (ZALIK, DAVID, $2.57M, is the
  first), and set each row's `review_status` or delete it.
- GitHub's `full-run` job runs `changes.py --base origin/main`, which exits 1 on the 18 splits above, so the
  check on this branch is red until those rows are read or the score goes.
- Code in `fec/`: 8,181 lines before, 8,238 after (57 added, none removed; the plan counted none for this branch).

## Redesign, branch 4: one table for what an occupation text means (2026-12-15)

What a work text means was spread over four files (`occupation_categories.csv`, `occupation_corrections.csv`,
`status_spellings.csv`, `occupation_compounds.csv`), a last-word table (`occupation_category_words.csv`), the
style code (separators, compounds, the CO- prefix, title pairs, plurals), a second correction read after it, and
two steps that took a value from the donor's other filings. It is now one reviewed table,
`data/rules/occupations.csv`, with the columns `text`, `occupation` (the wording shown when it differs; `[CLEAR]`
when the text names no job), `status` (a work status the text states, read in either box), `category` and
`source`. The table is checked when read: one row per text; a wording a row gives is not read again as another
text; every row showing one wording gives it one category. The run stops and names the rows otherwise.

How it was built (a one-off script, not kept): the 3,021 category rows with their sources; the 692 correction rows,
the note kept as the source and the category of the wording they give; the 21 status rows (occupation and status
both the status word); and 198 rows for the readings only the style code made (ATTORNEYS is ATTORNEY, CEO AND
FOUNDER is CEO/FOUNDER), recorded from a full run of the code before this branch, each with the source "read by
the code until 2026-12 (occupation style code), not read by a person" and placed last in the file, most money
first ($4.94M of filings filed one of those texts). Seven texts were both a category row and a correction (CFP,
COUNCIL MEMBER, DDS, FUND RAISING, FUND-RAISING, OTHER, VENTURE CAPITALIST): their own category was never shown,
as the correction always applied; each kept the correction, its source names the old row, and every category
agreed with the wording's. Two correction rows give a company (BORN AND BROWN, OMNINET) and have no category.

Gone: the style code, the compounds and the last-word table, the second correction read, `recategorize_occupations`
(the category is set once in `read_work`, and a corrected occupation takes its category in
`apply_filing_corrections`), `fill_occupation_from_donor` (it wrote a job the filing does not name),
`categorize_from_donor` with the lists `fieldless_occupations` and `categories_without_a_field`, the gate's
exception for them, and the word lists only the style code read (`occupation_titles`, `co_prefix_roles`,
`role_nouns`). A text with no row is shown as filed with no category (OTHER is a job that fits no category, not a
text nobody read); the gate allows the empty category; `new_occupations.csv` lists those texts, most money first.
`categorize.py` writes its rows to the new table and its held texts get no category in place of the last word's.

Measured against ddbb1ff (`changes.py --base ddbb1ff`, the key cache of that commit kept): 336 filings of 78
donors change, in exactly the three expected groups, and nothing else:

| What changed | Filings | Donors |
| --- | --- | --- |
| The job the donor's other filings gave goes back to what was filed (SELF EMPLOYED, an empty or unread box): occupation and category; 144 of them now read `self_employed` in place of `active` | 164 | 46 |
| A field-less occupation takes its own text's category (ADVISOR CONSULTING, not FINANCE / INVESTMENT: 84; ANALYST MANAGEMENT: 59; BROKER FINANCE / INVESTMENT: 10; ASSOCIATE, AGENT) | 165 | 29 |
| No category in place of the last word's or OTHER (ACMIO 3, REMD 3, MANAGING MEMBER/CO-FOUNDER 1) | 7 | 3 |

No donor key moved, no address changed and no map point was lost. The 198 code-made readings, now applied when
the occupation box is first read, changed no filing. The final read of the occupation stays for a text the other
box gave it: without it 4 filings (EXEC and FINANCIAL ADVISORS filed as the employer) would show as filed.
Roster people the filings do not know whose occupation has no row (27, such as US SENATOR) now load with no
category, in place of their last word's or OTHER, and are listed in `new_occupations.csv` with no money.

Not done here, left to the next branches of the plan: the rows for statuses and jobs filed in the employer box
(branch 5 reads both boxes in this table), the reviewed category of a filing before matching (21 rows of
`filing_corrections.csv` give one; before, it was also applied before matching; measured, removing that moved no
donor key), and `categorize.py`'s two orderings and second reading (branch 10).

Checked again by the reviewer on the same day: ruff, 238 tests (2 xfails, the same two as before), a second full
run (`clean.py`, `geocode.py --cache-only`) byte-identical to the first, and every changed cell grouped against
the two boxes of `data/raw/contributions.csv`: 164 + 165 + 7 = 336, nothing outside the three groups. The golden
file's 15 changed filings are among the 336 and hold the same cells. Known limit until branch 5: a filing's
category is looked up by the wording shown, so the category written on a row that gives a wording counts only
through the check (every row showing one wording gives one category) and the wording's own row. Two rows give a
wording with no row of its own (BORN AND BROWN, OMNINET, both companies): such a filing would have no category and
be listed in `new_occupations.csv`.

Left for the owner:

- The 198 rows no person read are the last rows of `data/rules/occupations.csv`, most money first. One to read
  first: `PUBLIC AFFAIRS, COMMUNICATIONS/ PR` is shown without PR, as the reviewed row beside it already did.
- Three texts of filings have no category until a row exists: MANAGING MEMBER/CO-FOUNDER (the wording of a reviewed
  filing correction; the table has MANAGING MEMBER & CO-FOUNDER), REMD, ACMIO. 27 roster occupations too
  (`data/reports/new_occupations.csv`, 30 texts).
- The website and the chatbot must show a filing with no category (NULL): the question is still open. `loader.py`
  was not run here (no PostgreSQL server).
- `docs/project_rules.md` was not edited by this branch and still describes what went: line 14 (`occupation_corrections.csv`
  in the rule on the job a donor filed), the row of step 2b, line 162, the items on occupation categories, typos
  and field-less occupations under "Decisions worth knowing", `status_spellings.csv` under "One kind of decision
  has one file", and `fill_occupation_from_donor` at the end. All of these are now `data/rules/occupations.csv`.

Code in `fec/`: 8,238 lines before, 8,136 after (102 removed; the plan counted 240, which assumed the work reader's
own style checks went too: they are branch 5's).

## Redesign, branch 5: the two work boxes read by lookup (2026-12-16)

What a filing's employer and occupation say comes from that filing alone. Each box text is tidied (capitals,
entities, spaces, end punctuation; digits after a word in an occupation) and looked up: `employer_rules.csv` says
which texts name a company, `occupations.csv` what a text means as a job, a status or nothing, for both boxes. A
text with no row is a company in the employer box and a job, as filed, in the occupation box; one or two
characters, no letter or an email name nothing; the filer's own name says self-employed; the slip reader
(`status_word`, 39 lines) stays. One precedence decides the status: retired, then not employed, then
self-employed (a row's status, or a wording or category that is one), then active with a company, else missing.
The occupation is the occupation box's job, else the employer box's; an empty occupation takes the category of the
status, else NO OCCUPATION. The reviewed filing corrections are written first, on the filed boxes. The company a
retired filing names stays in the employer box through matching (proof reads it) and `resolve_employers` moves it
to `previous_employer`; a donor's own company rows apply once donors are known, also to an employer text that names
no company for anyone else (SCULPTOR, NM, TO). Global company rows apply once, at the read.

Gone: `company_evidence.py` (evidence levels, the count of filers over the file), `retired.py`, the SELF marker,
swap, same-text and own-name-in-firm rules of `work_fields.py`, `settle_retired_employer` (`donor_work.py`),
`work_words.py`, `is_real_employer`, `classify_employer_status`, the second reading of global company rows after
matching and the short-employer side column, and 22 word lists (587 words). The entity classifier, kept until the
FEC entity type is backfilled, now reads a legal form, a reviewed company name, a name a person files as an
employer, and the organisation words; it gives every filing the same type as before.

The readings the code made of single texts became rows, each with its source ("how the work code read this text
alone until 2026-12 ...; checked against the filings that name it, not read by the owner", or "read
from the filings that name it, not read by the owner"): 137 rows of `occupations.csv` (RETIRED in any
place, SELF beside a firm, placeholders and refusals, a few jobs), 101 rename rows of `employer_rules.csv` (the
lists `known_company_occupations` and `ok_short_employers`, companies filed in the occupation box, the firm beside
SELF or RETIRED) and 6 spelling rows turned rename (the text names a company). Moved: INDEPENDENT CONTRACTOR SATAUS
(a status, from employer_rules to occupations), BORN AND BROWN (a company, the other way), the OMNINET occupation
row (a company already named). No row is keyed by a pair of boxes and none is frozen from one filing's output. Two
reviewed filing corrections changed with the order: the CIBC row now gives the company filed in the occupation box
it replaces, and the GOOD HEALTH row went (it repeated the donor's own company row, and written first it broke the
proof that joins SAMUEL, STEPHEN).

Measured against 11f91ce (`changes.py --base 11f91ce`, the key cache of that commit kept: main's cache is older
than branches 1 to 4 and moves 209 keys by itself): 215 filings change a work cell, 8 filings of 2 donors join.

| What changed | Filings |
| --- | --- |
| An empty occupation takes the category of the status (SELF beside NA: SELF-EMPLOYED, not NO OCCUPATION) | 80 |
| A status is no longer written as the occupation (RETIRED beside NONE: occupation empty, category RETIRED) | 68 |
| Active to self-employed: SELF beside a firm (SELF, TANTUM REAL ESTATE 12, LANGDON STREET 3, ...), a doctor's own name with M.D. | 28 |
| Missing to not employed: HOME (a reviewed HOMEMAKER row) beside a job (RIMOKH, JASON CEO 6, MILLER, ROBERT 3, MERIDY 1) | 10 |
| Active to missing: an employer text the table reads as a job or nothing (ABC 4, CFP, MEDIATOR, RIA, TECH, REAL ESTATE INVESTMENT, SOME) | 10 |
| Self-employed to missing: OWNER, BUSINESS OWNER, CONTRACTOR in the employer box (rows say a job; a status would change 1,146 occupation filings) | 6 |
| Self-employed to active: a firm in both boxes holding the filer's name (SHERMAN RESIDENTIAL, PAYUM RYAN BANAFSHE) | 2 |
| Other: a job in the employer box beside RETIRED is the occupation (DR, RD, RE), a company filed as the occupation moves (SHARPE VENTURE GROUP, MIA REAL HOLDINGS, LIV AND PRECIOUS, WAXIE INDUSTRIES), previous employers REWIRED and WAXIE INDUSTRIES | 11 |

Joined, each on proof a reviewed correction gives now that corrections come first: GOLDSTEIN, PHIL (3 keys, TRUST
DEED INVESTMENTS INC, the row cites the California DRE license) and VERON, JANE (2 keys, TAP). `changes.py` exits
1 on both until a person writes a `merge_keys` row. No donor split; STEIN, ALAN (UNIVERSITY OF CONNECTICUT, the
case of 2026-12-14) stays one donor. No address changed and no map point was lost. A second run is byte-identical.

Code in `fec/`: 8,136 lines before, 7,396 after (740 removed; the plan counted 820: the entity classifier stays
until the FEC type is backfilled, and the review report of company names stays).

The table above gives each filing one line. Counted by status alone, 90 filings change it: active to
self-employed 58 (the filing says SELF beside a firm), missing to not employed 10, active to missing 10,
self-employed to active 6 (a firm in both boxes that holds part of the filer's name: MESSER 3, SHERMAN, HALPERT,
BANAFSHE), self-employed to missing 6.

Review of the branch (2026-12-16): the whole diff was read, the checks were run again (ruff, 233 tests, the full
run twice with the same bytes, `changes.py`), and every one of the 215 filings was read beside its two raw boxes.
`loader.py --reset` loaded the new output into an empty PostgreSQL 16 (228,031 contributions, 10,022 employers).
Both joins are also in the raw file: all six GOLDSTEIN, PHIL filings name TRUST DEED INVESTMENTS and both
VERON, JANE filings say CEO and TAP.

Left for the owner:

- The 238 rows above, marked not read.
- Two joins wait for a `merge_keys` row or a `separate` row (GOLDSTEIN, PHIL; VERON, JANE). `changes.py` and
  GitHub's `full-run` job stay red until then; a model writes no such row.
- One table for both boxes gives four readings a person should decide, each fixed by a row, not by code:
  HOME in the employer box beside a job reads not employed by the reviewed HOME = HOMEMAKER row (10 filings:
  RIMOKH, JASON CEO 6, MILLER, ROBERT 3, MERIDY, AARON 1; they may work from home); OWNER, BUSINESS OWNER and
  CONTRACTOR in the employer box are a job, not self-employment (6 filings go to missing; a status on those rows
  would change 1,146 occupation-box filings); NON beside SDSDS reads NONPROFIT by the reviewed NON row (1 filing,
  KANDERS, ALLISON); DR, RD and RE in the employer box beside RETIRED become the occupation DOCTOR, RESEARCH &
  DEVELOPMENT and REAL ESTATE (4 filings).
- BANAFSHE, PAYUM filed PAYUM RYAN BANAFSHE in both boxes: the text has no row, so it shows as his employer and as
  his occupation, with no category (1 filing, listed in `new_occupations.csv`).
- ABC is a placeholder by its reviewed row (4 filings go from active to missing).

## Redesign, branch 6: a foreign address is marked once (2026-12-16)

Before: `foreign_address_mask` guessed a filing abroad from its text (121 foreign city and country words of
`words.csv`, and `ambiguous_cities.csv`, 34 cities that also name US places such as LONDON, OH), kept the
filed address aside at the start of `clean.py`, let every step clean it, and put it back at the end. A step that
undoes other steps is a patch, and the city lists were a table of patterns that decided by guess.

Now a filing is abroad when it was filed with the FEC's state code ZZ, or when a `foreign` row of
`data/rules/address_rules.csv` names it (`match_sub_id`). `mark_foreign`, the first address step, gives it ZZ and
no ZIP; the address steps before matching read the US filings only, and the unit step after matching leaves a
filing abroad alone (the house and number-only steps need a ZIP, which it has not). `geocode.py` reads the state
ZZ alone: it no longer reads the foreign rows.

Measured on the whole file, before the change: the lists found 14 filings, 2 filed with ZZ (ROLLE, NASSAU
BAHAMAS) and 12 filed with a US state, one of them already a `foreign` row (Toronto, OH). The other 11 are now
`foreign` rows, each read against its filing and marked as not yet read by the owner: PAPARA (Tahiti, BP box,
98712), REHOVOT (TALPIOT COLLEGE), NETANYA (EHUD MANOR), KRAGUJEVAC (3 filings, postcode 34000), MADRID (2, CALLE,
28012), EFRAT (BAR ILAN UNIVERSITY), SAVYON (HAGIVAA), JERUSALEM, ISRAEL. A new filing abroad filed with a US
state is no longer found by code: it reads as a US address until a person writes its row.

Effect: the cleaned file, the donor key cache and every report but one are byte-identical; `changes.py` finds no
change. `identity_proposals.csv` loses one pair (338 rows, was 339): FINEGOLD, SHARON of Seattle beside her
Netanya filing, which matching used to read as WA 98040 (the mask restored ZZ only after matching) and now reads as
abroad, so the two are no longer one name in one state. They were not joined before and are not now.

Code in `fec/`: 7,396 lines before, 7,350 after (46 removed; the plan counted 90: `mark_foreign` and `is_abroad`
take 20 lines, and the code-word lists were data, not code).

Review of the branch, same day: the old mask was run once more on the raw file and names the same 14 filings as
the two ZZ filings and the 12 `foreign` rows, no more and no fewer; each of the 14 was read beside its raw filing
and ends with the street and city as filed, ZZ, no ZIP and no map point. A fresh run of the commit before the
branch and a run of the branch give the same bytes for the cleaned file, the key cache, `address_review.csv`,
`house_spellings.csv`, `employer_spellings.csv`, `new_occupations.csv` and `quality_gates.json`; 233 tests pass,
the two strict xfails of `test_invariance.py` still fail and keep their marks.

Left for the owner:

- The 11 new `foreign` rows are proposals: read them (`source` starts with "proposed 2026-12-16").
- FINEGOLD, SHARON: the Netanya filing ($250, 2023-11-27) was filed with WA 98040, a ZIP beside Seattle, where the
  other SHARON FINEGOLD files (1191 2ND AVE, 98101, $450). The pair has left `identity_proposals.csv`; if they are
  one woman, only a `merge_keys` row joins them.
- After a pull, a filing abroad filed with a US state is found by reading `address_review.csv` (no map finds its
  address): it needs a `foreign` row.

## Redesign, branch 7: a profile is one name in one ZIP5 (2026-12-16)

**The ruling.** Matching starts from profiles. Until now a profile was one name in one city and state, so every
filing of one name in one city was one donor with no pair to score and no proof read: the same name in two ZIPs
of Boston was joined although the rule of 2026-12-14 says no two profiles join without a shared street, ZIP5 or
employer. A profile is now one name in one ZIP5, with its generation suffix (`build_profiles` in
`fec/matching/matcher.py`): the shared ZIP is the proof that joins its filings. The 17 filings with no ZIP5 (14
abroad, 3 filed in the US with none) are their name at their city, state and street, and join another profile
only on proof. The ZIP-split names went with it (`split_zip`, `zip_split_names`): they were the hand-made form of
the same rule for the names a `separate` row had already split.

**A profile keeps every place its filings name.** One ZIP5 can hold filings under two city names: 89 profiles do
(ATLANTA and SANDY SPRINGS in 30327, NEWTON and NEWTON CENTER in 02459, MIAMI and SURFSIDE in 33154). A profile
therefore carries every (name, city, state, ZIP5) its filings name (`places`, read by `filed_places` in
`fec/matching/identity_rules.py`), not the city of its first filing, and the state that scores is any state both
profiles name. Read from the first filing, a `separate` row on the second city was missed in one row order and
seen in the other, and the run then stopped in `validate_separations`. No donor was hit (the only `separate` row
on one of the 89 names is COHEN, RICHARD of New York, and his two-city profile is in 55305), but the result
depended on the row order. `test_a_separate_row_on_the_second_city_of_one_zip_holds_in_either_row_order` checks
both orders.

**Separate rows.** A `separate` row with two ZIPs names two profiles (the name at each ZIP5); one without ZIPs
names every ZIP of each city; one without places names the two names everywhere. Before, a row's ZIPs counted only
when one of its names was a ZIP-split name; read this way, GOLDSTEIN, RICHARD of Boca Raton 33431 stays apart from
the one of Chevy Chase 20815, and his Boca Raton 33432 filings are not swept into that separation.

A separation now holds between whole groups, not only the pair being scored (`_kept_apart` in
`fec/matching/phases.py`). Matching, the run's own check (`validate_separations`), `changes.py` and the proposals
ask one question, `_places_kept_apart`, over every filed name and place of each side.

**Which side, when proof links a profile to both sides of a separate row.** With one-ZIP profiles WEINBERG,
BARBARA ANNE of 90024 (2 filings, 10940 WILSHIRE BLVD; with her 90210 filings at 409 DRURY LN and four BARBI
filings at 10940 WILSHIRE BLVD, joined by reviewed `merge_keys` rows, 10 filings) shares the street 10940 WILSHIRE
BLVD with WEINBERG, BARBARA (4 filings) and only the ZIP 90024 with WEINBERG, BARBARA ANN (1 filing at 1094
WILSHIRE BLVD SUITE 1960; her other 4 at 1094 WILSHIRE BLVD, 90017). The reviewed `separate` row BARBARA / BARBARA
ANN (2026-10-28) keeps the two apart, so she can join one side only. The first build of this branch joined
whichever pair it scored first: in file order BARBARA, in reverse or shuffled order BARBARA ANN (the reviewer's
measure on the whole file, 19 filings in 4 groups). Sorting the pairs would only have handed the choice to the
alphabet (it gave BARBARA ANN).

The rule now: the phases only score pairs, and `join_scored_pairs` joins them once all are scored, the strongest
proof first: a shared street, then a shared ZIP5, then a shared employer. A pair is read against the groups the
stronger proof made, so BARBARA ANNE joins BARBARA on the street, and the ZIP pair with BARBARA ANN is then refused
by the separate row. A street is the stronger proof because it names one house; a ZIP5 names thousands. It is also
the reading of the separate row's own source: the BARBARA it keeps apart is the founder of The Washington
Institute at 409 Drury Ln, whose filings are those of BARBARA ANNE and BARBI. Pairs of one strength are not read
against each other: if together they would make a group holding a separated pair or two generation suffixes, none
of them in that group joins and each is listed in `identity_proposals.csv`. On the whole file that happens nowhere;
the WEINBERG pair is the only one the strength order decides (four other refused pairs, GINDI, ISAAC and SMALL,
ALBERT, are named by their own `separate` rows directly). No WEINBERG cell changes against the commit before the
branch, which had the same groups in file order. `test_a_profile_linked_to_both_sides_of_a_separate_row_joins_the_side_of_the_stronger_proof`
runs this chain in both row orders; it failed in one before the change.

**A hyphenated surname.** The compound-surname phase (`score_compound_surnames`) proposed a longer name holding
every word of a shorter one, on the same street, but read ER-KOHEN-HURWITZ as one word, so it never proposed
ER-KOHEN or HURWITZ beside it. A hyphen in a surname now parts its words there. With the city profile this gap was
hidden: ER-KOHEN, ARIELLA of 1029 24TH ST, 90403 sat in one Santa Monica profile with the 709 10TH ST, 90402
filings, which the reviewed `merge_keys` row of 2026-10-29 joins to ER-KOHEN-HURWITZ, ARIELLA. With ZIP profiles
the 90403 part stood alone, though it shares the street and the ZIP+4 with ER-KOHEN-HURWITZ. It is not a score
question: no phase put the pair forward. Now the phase joins 16 earlier donors, each pair at one street and one
ZIP+4, the project's proof (filings in parentheses, the shown name first):

| Donor shown | Joined with | Street, ZIP |
| --- | --- | --- |
| JACOBS, ADELE (25) | JACOBS-LIEBOWITZ, ADELE (5) | 36 LONDON TER, 06825 (both at JACOBS AND WALLACE) |
| HOCHMAN, NAOMI (21) | COOPER-HOCHMAN, NAOMI (6) | 224 BARBOUR ST, 90293 (both MINOA MARKETING) |
| LAINER-FAGAN, LISA (17) | LAINER, LISA (4) | 17134 OTSEGO ST, 91316 (both SELECTIVE REAL ESTATE INVESTMENTS) |
| BEN-TZUR, RAN (14) | BEN, RAN (1) | 3225 COOLIDGE AVE, 90066 (both FENWICK AND WEST) |
| ABRAMS-ROSENBERG, LISA (11) | ROSENBERG, LISA (1) | 2536 SANCTUARY DR, 33327 |
| GENN-PITTMAN, VIVIAN (8) | GENN, VIVIAN (1) | 211 FAIRMOUNT AVE, 07452 |
| ER-KOHEN, ARIELLA (8) | HURWITZ, ARIELLA (4) | 1029 24TH ST, 90403, through ER-KOHEN-HURWITZ, ARIELLA at that house |
| WALLACE, ANITA (3) | NEVYAS-WALLACE, ANITA (1) | 231 TOWER LN, 19072 |
| BRAUNSTEIN, MERRI (2) | MATZ-BRAUNSTEIN, MERRI (1) | 4028 S OCEAN BLVD, 33487 |
| SHAPIRO-TUCHIN, MERYL (2) | TUCHIN, MERYL (1) | 1801 CENTURY PARK E, 90067 (both UCLA) |
| BEN-ARI, SIGAL (2) | BEN, SIGAL (1) | 1549 KINGSFORD DR, 95608 |
| MERENFELD-MOSCU, JUDITH, BAER-POSNER, EILEEN, GROSS, ABIGAIL, JOFFE, DENISE, SKOLNICK, TAMAR (1 each) | MOSCU, POSNER, HEPNER-GROSS, JOFFE-MANNER, TUMARKIN-SKOLNICK (1 each) | one house each |

The ER-KOHEN filings, split by the first build of this branch, are one donor again.

**Effect, measured against the commit before the branch** (its key cache, then `clean.py`, `geocode.py
--cache-only`, `changes.py --base`):

| Measure | Before | After |
| --- | --- | --- |
| Confirmed person donors | 19,907 | 20,078 |
| Earlier donors split | | 183 (4 into three parts), 2,521 filings, $15.25M in all |
| Earlier donors joined | | 16, 149 filings, $147,186 (the hyphenated surnames above) |
| Filings that took a new key | | 567, $9,381,145 |
| Held filings, identity status | | no change |
| Map points lost | | none: no address changed (145,934 filings keep a point) |

The 183 splits are 191 pairs of parts, every one listed in `identity_proposals.csv`: 134 `no_shared_proof`, 47
`one_name_one_city`, 10 `proof_below_line`. `changes.py` exits 1 on each split and join until a `merge_keys` row
(one person) or a `separate` row (two) is written.

**Splits that look alike in the cleaned file.** 13 split donors show the same employer, or the same ZIP, on both
sides of the cleaned file. For 11 of them the two profiles share no proof when matching reads them: their filed
employer texts differ, and the two texts become one company only through a row of the donor's own
(`anchor_sub_id` in `employer_rules.csv`), which `apply_donor_company_rows` applies after matching, once donors are
known. Traced on the frame that enters matching (score, then the two employer texts):

| Donor | Score | Employer texts at matching |
| --- | --- | --- |
| LAKONISHOK, GUY | 65 | LSV / LSV ASSET MANAGEMENT |
| MILLHAUSER, HOWARD | 65 | BROWARD PAPER / BROWARD PAPER AND PACKAGING |
| MAOZ, NIR | 65 | KTBS / KTBS LAW |
| SWICKLE, MATTHEW | 65 | PALESTRA CAPITAL MANAGEMENT / PALESTRA CAPITAL |
| VROBEL, ARIK | 65 | YS TECH / YS YECH |
| HORNBLASS, JONATHAN | 50 | ROYAL MEDIA GROUP, ROYAL NEWS / ROYAL MEDIA |
| COHEN, CARI | 50 | ADVANCE NUTRITION / none (AN, read as no company) |
| ARONOV, JAKE | 50 | ARONOV, ARONOV REALTY / ARONOV REALTY MANAGEMENT |
| GRAY, ALEXANDRA | 45 | JOELE FRANK WILKINSON BRIMMER KATCHER / JOELE FRANK |
| KRUPP, RICHARD | 30 | PIERPOINT, PIERPOINT CAPITAL / PIERPOINT CAPITAL MANAGEMENT |
| WOLF, MICHAEL | 30 | WOLF RIFKIN / WOLF RIFKIN SHAPIRO SCHULMAN AND, WRSSR |

A reviewed company row of one donor is not read as proof by matching. So these 11 will not rejoin when the score
goes (branch 9, matching on proof alone): each needs a `merge_keys` row. The report reads the cleaned file, so it
lists the first eight as `proof_below_line` and GRAY, KRUPP and WOLF, which matching never put forward (score
under the line and no proof), as `one_name_one_city`. Only two shared proof at matching and scored under the line:
ROBERTS, BENJAMIN (45, BANK OF AMERICA in New York and in Chapel Hill) and FEDER, DON / FEDER, DONALD in 90212
(30, the shared ZIP5; FEDER, DONALD of 90212 files TRIUMPH, the 90210 part TRIUMPH MANAGEMENT).

No `merge_keys` or `separate` row was written here. The FEC's filings to other committees would prove these
pairs, but the FEC API refuses requests from this machine without a key (403), the owner's key is not here, and
the FEC's search pages (www.fec.gov answers) are built from that API. The public DEMO_KEY is no way round: it was
refused by its rate limit (429) on 2026-12-16, and when it answered later that day its limit was 10 requests
(`x-ratelimit-limit`), against two or more requests for each of 191 pairs. No pair could be proven from this
machine. A row written from such a reading by a model would in any case be `proposed` and join nobody until the
owner reads it.

The largest splits: JACOBSON, JONATHON of Boston ($6.64M: 02116 and 02117 at HIGHSAGE VENTURES, 02108 at
HIGHFIELDS CAPITAL; read on 2026-12-14 as one man changing firms, but with no shared street, ZIP or employer in
the filings), GROSSMAN, SANFORD of Aspen (81611 and 81612, $1.47M), SHEAR, HERBERT ($1.04M), EPSTEIN, ROBERT of
Austin ($0.51M). The reading of 2026-12-14 is not proof: a `merge_keys` row with its source joins each.

Of the 183 splits, 153 have a map point on every side: 98 are within 5 km, 137 within 10 km, 152 within 25 km,
the farthest 28.9 km (the distance between the nearest homes of two parts; of three parts, the farthest such
pair). A short distance is a lead, not proof.

**The other cells that changed**, each read against the raw file:
- On the split donors, 30 filings of 5 donors show the name their part files (CEISLER, LARRY; COHEN, CHERYL;
  AFARI, AZADEH; RADOW, LINDY; and RHODA, SCHNEIDER, whose 33432 part, 600 S OCEAN BLVD, files that reversed
  form 7 times and SCHNEIDER, RHODA E once, so the shown name is the reversed form: a `donor_name` row fixes it). On the
  joined donors, 31 filings show the donor's one surname (table above).
- 17 filings of 7 split donors show the employer the filing names (A PRIORI INVESTMENTS, ARKHOUSE PARTNERS,
  TRIUMPH, ...) in place of the spelling the other part filed more.
- 177 filings of 18 split donors change their previous employer: most lose one that came from the other part's
  filings (PINCUS, ROBERT: SKADDEN ARPS); KORENVAES, HARLAN takes the one his own part names. The ROSENBERG, LISA filing joined to
  ABRAMS-ROSENBERG, LISA takes NORTH BROWARD RADIOLOGISTS PA, the reviewed correction of her donor's own filing.
- `employer_spellings.csv` gains one pair, UNIVERISTY OF WASHINGTON / UNIVERSITY OF WASHINGTON, now one donor's
  (JOFFE, DENISE).

**`identity_proposals.csv`.** The old `one_name_one_city` kind (one profile whose filings fall in unlinked parts)
cannot happen within one ZIP5 and went. The kind now lists two donors of one name (last and first) in one city
that no other kind lists and no `separate` row keeps apart, so every split is listed. Before: 224
`no_shared_proof` / 14 `proof_below_line` / 28 (old kind) / 72 proposed; after: 372 / 25 / 47 / 72.

**Row order.** Measured on the whole file: `match_donors` on the 121,362 filings that enter matching, in file
order, reversed and shuffled twice, gives the same donor groups, the same donor keys and the same pairs for a
person to read (by donor key), zero differences in each. Three things make it so: a profile is named by its ZIP5
and keeps every place its filings name; joins wait until every pair is scored and go strongest proof first
(above); and the pairs are taken in the order of their profile ids, which come from the name, place and suffix,
never from the rows, so the root that names a new group's key is the same in any order (the compound-surname phase
also reads its candidate names sorted, not in the order of a set). Before, in file order the same output; reversed,
HELLRING, LAWRENCE took another key, and shuffled, the WEINBERG family fell differently. The strict xfail of
`test_the_order_of_the_rows_changes_nothing` (HELLRING) now passes and lost its mark. Against the first build of
this branch the groups are the same; two new keys of split donors are named from another root (COHEN, CHERYL R, 3
filings; LISKOV, RICHARD, 6 filings).

Code in `fec/`: 7,350 lines before, 7,391 after (41 added; the plan counted 40 removed). The ZIP-split names and
`split_zip` went; the separation check on whole groups, the profile's places, the new proposals kind and the join
on proof after scoring, strongest first, with its check of pairs of one strength (about 60 lines, the price of an
output that no row order changes), take more than that.

### Review of branch 7 (2026-12-16)

Run again by the reviewer from the key cache of the commit before the branch (cf46dcb): `clean.py`, then
`geocode.py --cache-only`, reproduce the committed output, key cache and reports byte for byte, and a second
`clean.py` from the new key cache changes no cell. `ruff` passes; `pytest`: 240 passed, 1 xfailed. `fec/` has
7,391 lines (7,350 before): the plan's 40 fewer is not met, and nothing was cut to meet it.

| Checked | Result |
| --- | --- |
| Cells changed against cf46dcb | 892 in 736 filings: `donor_key` 567, name 61, first name 30, last name 39, employer 17, previous employer 178; every one on a split or joined donor |
| The 16 joins | each pair shares a street and a ZIP5 in the cleaned file; 5 share an employer too |
| The 183 splits (179 in two parts, 4 in three) | 191 pairs, all in `identity_proposals.csv`; 13 share proof in the cleaned file (12 an employer, FEDER the ZIP 90212), the 11 and 2 explained above |
| WEINBERG, BARB* | 22 filings, no cell changed |
| Row order, `match_donors` on the 121,362 filings entering matching, captured in a fresh run | reversed, shuffled twice (seeds 3 and 99) and sorted by sub_id: 0 groups, 0 keys and 0 of the 504 pairs to read differ |
| Held filings, map points | 86 and 145,934, as before |

Left for the owner:
- The 191 split pairs in `identity_proposals.csv`, most money first (JACOBSON, JONATHON of Boston, $6.64M):
  a `merge_keys` row joins one person, a `separate` row records two. No row was written here: the FEC key is not
  on this machine, and a model does not merge or separate donors. `changes.py --base cf46dcb` exits 1 until then.
- The 11 donors split although a company row of their own gives both parts one employer: decide whether each
  takes a `merge_keys` row.
- The rule that a street outranks a ZIP5 when a `separate` row lets a profile join one side only: today it
  decides WEINBERG, BARBARA ANNE alone, and puts her where she stood before.
- The 16 joins by a hyphenated surname at one street: read the table above; a `separate` row parts any pair that
  is two people (a mother and a daughter of one first name).
- RHODA, SCHNEIDER (8 filings, 33432) shows the reversed name her part files most: a `donor_name` row fixes it.


## Redesign, branch 8: one address pass by donor, after matching (2026-12-16)

**The ruling.** An address spelling must not decide who a donor is. Before matching each filing's address is now
read alone (`clean_addresses`: standard form, ZIP5, address rules, a ZIP of another state settled by the USPS
table); nothing there compares two filings. The steps that gave one spelling per filed name before matching went:
`unify_state`, `unify_street_types`, `unify_street_spacing`, `align_place`, `settle_zip_by_city` and the by-name
`unify_units`. After matching one pass by donor key (`align_donor_addresses` in
`fec/cleaning/addresses/donor_addresses.py`) gives each donor's filings of one house one spelling, in this order:
the ZIP by city (a ZIP left blank or not a USPS ZIP of the filed city takes, with its state, the donor's one ZIP of
that city at the same house, when filed as often or more), the street spelling (spellings that read the same take
the one filed most), the street type (a street filed without its type takes the donor's one typed street of that
name), a house number filed alone, the unit, and the city (the one filed most at the house, a USPS city of the ZIP
before any other). Where two spellings are filed as often, the longer wins, then the first in alphabetical order;
before this branch a tie stayed as filed. Every key starts with the donor key, so the pass cannot change a donor key. It replaces
`align_houses`, `fill_number_only_streets` and `unify_units` by donor key too, and runs on every donor with a key
(organisations and committees too), never on a filing abroad or a held one (a held filing has a key of its own).

**One street reading.** `street_reading` reads the house number apart from the street: the first word without
punctuation (35-11 and 3511), a letter written after it read as the street's first word (25A HANOVER RD and 25 A
HANOVER RD). The street words are read without spaces or punctuation, each street type in full and the directions
set aside (a short type glued to a word, 2425 LST NW, stays apart; SAW MILL CT and SAWMILL CT, E8TH and E 8TH, N W
and NW read the same). A first version glued the number to the street words: once the direction between them was
set aside, 200 E 83RD ST and 2008 E 3RD ST read the same, and so did 150 E 23RD ST and 1502 E 3RD ST (two groups of
18,368 readings, all four addresses filed). The review caught it before any join: the filers have different names,
but proof would have taken two namesakes at those houses for one person. The number now stays apart, so a number
split by a space (10 17 GREENTREE DR, 5 33 48TH AVE, 13 867 LE BATEAU ISLE) is not joined to 1017, 533 or 13867:
it stays as filed and is listed in `address_review.csv` (`two_streets`), which pairs two streets of one donor when
their first numbers match or when the digits they start with match read across a space (a listing only). Proof (`fec/matching/proof.py`)
compares streets by the same reading, and a street filed without its type is the same street filed with it
(`share_street`): 19539 TULSA and 19539 TULSA ST, 8631 W THIRD and 8631 W 3RD ST. Two different types (595 WICKLOW RD
and CT) are two streets.

**One report.** `house_spellings.py` and `addresses_read.py` went. `address_review.csv` lists the addresses no map
found (`reason` `no_map`, as before) and one donor's house number in one state filed under two places the pass did
not join (`two_streets`), with the distance of their map points. The +4 digits of the ZIP and the Census reading
of each side, which `house_spellings.csv` showed, are not in the new rows: the Census reading of the first place
is (`census_check`, `census_address`), and the +4 stays in `data/raw`.

Measured on the whole file against 003bf7f (`changes.py --base 003bf7f`):

| What | Count |
| --- | --- |
| Lines in `fec/` | 7,391 to 7,254 (137 fewer; the proof of a street filed without its type added 27, the review pairs of a split number 18) |
| Cells changed | 254 in 252 filings: city 206, street 27, unit 16, ZIP 1, donor key 1 |
| Cities | all 206 now a USPS city of the filing's ZIP: 76 replaced a city USPS does not give the ZIP (STRICKLAND FOR WASHINGTON, 61 filings at 98516 filed TACOMA, now OLYMPIA, which the committee files there 26 times), 130 took another city of the ZIP. Counted inside the city step, on the cities as the step reads them: 74 lost to a city filed more at the house, 67 to a USPS city of the ZIP filed less than theirs, 55 at a tie (1 to 1, 2 to 2, 4 to 4, 6 to 6) where the longer name won: SANDY SPRINGS over ATLANTA, NEWTON CENTER over NEWTON, PIKESVILLE over BALTIMORE 4 to 4 (ATTMAN), PORT WASHINGTON over SANDS POINT 6 to 6 (MASTERS); AURORA over DENVER (GROSS) is alphabetical, both of one length. 10 keep the city they filed, which the by-name steps had changed (CORNFELD, RICHARD, CREVE COEUR) |
| Streets | 13 filings take the donor's spelling filed most at one house in one ZIP: LASSON, JEREMY 7904 7 MILE LN (8 filed) over SEVEN MILE LANE (1), 9 filings, where 003bf7f took SEVEN MILE; LOCKERMAN (185-44 80 RD to 18544 80TH RD, 3) and FINKEL (1). 10 keep what they filed: the by-name steps had aligned them across two ZIPs (RABER 91325 and 91326, LIDJI 75201 and 75209, BAKER 33131 and 33138) or the slip is one the reading does not join (2425 LST NW, 60 E 88 TH ST, 9W WALTON ST). 4 more keep a number split by a space (IZOWER, ARON 5 33 48TH AVE, 2; WEINER, I RICHARD 10 17 GREENTREE DR, 1; KASSOFF, ERIC 13 867 LE BATEAU ISLE, 1). Each kept pair is in `address_review.csv` |
| Units | 16 filings take the unit their donor files most at that street (LOU CORREA FOR CONGRESS, HAKIMI; IZOWER's 3 filings at 533 48TH AVE take PH 3, filed 2 to 1, since his 2 filings at 5 33 48TH AVE with UNIT PH-3 are another street to the pass) |
| A letter after the number | KLEIN, JACOB (25A and 25 A HANOVER RD, 17 filings) and BLANK, GEORGE (148A and 148 A OLD YORK RD, 25) stay one spelling, as at 003bf7f |
| ZIP | FRANKEL, DOVID files 620 MADISON AVE with WEST HEMPSTEAD 11552 10 times and with NEW YORK 10022 7 times; his one filing of NEW YORK with 11552 now follows its city (10022) where it used to follow its ZIP. The two places are a `two_streets` pair of `address_review.csv`, 27 km apart: the owner's to read |
| Donor key | STROM, CAREY: 8631 W THIRD at 90049 (1 filing) joins his 8631 W 3RD ST at 90048 (9 filings) by the street reading; `changes.py` asks for a row |
| State | EPSTEIN, NANCY (AVENTURA, NJ 07094) and FISCH, SHERI (MERRICK, VT 11567) keep the state and ZIP of their own filings at that house, as before, now by the ZIP-by-city step |
| Map points | 18 filings at 11 spellings have no cached point until a lookup; 144 points change |
| `address_review.csv` | 31 no map (33 before: two spellings went) and 85 house pairs (70 in `house_spellings.csv` before; 11 come from the pairing by digits read across a space: the three split numbers above, and a number with a letter beside it without (25A and 25 CRESCENT DR, 145E E 76TH ST, 9W WALTON ST, 148 OLD YORK RD # A)) |
| Golden sample | 23 cells, the same kinds; the stranger test's xfail (ALTHEIM, NEMES, GANZ) now passes and its mark went |

**Review (2026-12-16).** The reviewer ran the three checks (243 tests), the full run from the key cache of 003bf7f
and `geocode.py --cache-only`, and got the engineer's output byte for byte. Every changed street, unit, ZIP and key
cell was read against `data/raw/contributions.csv`, and the cities of eleven donors. All 18,813 streets of the raw
file in standard form were grouped by `street_reading`: 71 groups hold two spellings or more, none holds two house
numbers, and the 39 that differ by more than spacing were read (SAINT and ST, MOUNT and MT, a direction moved, a
type misspelt as USPS lists it: TARIL, SREET, CITCLE). No held filing changed. Without a cached point: 82,097
filings before, 82,114 now (18 lost at 11 new spellings, 1 gained).

Known and left: two one-letter directions filed apart read as their two-letter direction only for NW and SW
(N W, S W); N E and S E read apart from NE and SE. It keeps apart, never joins, and such a pair shows in
`address_review.csv`.

Left for the owner:

- STROM, CAREY: `changes.py --base 003bf7f` stops on this one join (8631 W THIRD, 90049, 1 filing, with 8631 W
  3RD ST, 90048, 9 filings). A `merge_keys` row confirms it, a `separate` row undoes it. No row was added.
- The split numbers and spacing slips now left as filed, each a `two_streets` row of `address_review.csv` waiting
  for an address rule: IZOWER 5 33 48TH AVE (2 filings), WEINER 10 17 GREENTREE DR (1), KASSOFF 13 867 LE BATEAU
  ISLE (1), BOOK 9W WALTON ST (2), KOHR 2425 LST NW (1), SILVERSTEIN 60 E 88 TH ST (1), and one street without its
  type across two ZIPs (RABER 19539 TULSA, 3; LIDJI 9024 BROKEN ARROW, 2).
- FRANKEL, DOVID: 620 MADISON AVE in WEST HEMPSTEAD 11552 (10 filings) and in NEW YORK 10022 (8), 27 km apart: one
  of the two is probably a slip, and only a reviewed row can say which.
- The tie rule for a city (the longer name, 55 filings) is a choice, not a fact: both names are USPS cities of the
  ZIP and the donor files both as often. A reviewed address rule overrides it for any house.
- 11 addresses need a lookup on the owner's machine (`python geocode.py`): 18 filings have no map point until then.

## Redesign, branch 9: proof alone (2026-12-16)

What was measured. In `phases.py` no pair ever joined without `share_proof`: the match score (`scoring.py`, with
the Census name rarity of `name_rarity.py` and the occupation categories of each profile) was a second gate that
could only keep a proven pair apart. The truncated first names (TIM, TIMOTHY) were read by counting the other first
names filed with the surname in this file, so a stranger of the same surname could change who a donor is.

What was done. A candidate pair of the five phases joins when it shares a street, ZIP5 or employer, the strongest
proof first, unless two different middle names (`middle_names_conflict`: two different initials, DAVID A and
DAVID S, are a conflict, as the score's penalty of 30 points made them; an initial of the other's name or a
one-letter slip of a longer name is not), a JR beside a SR, or a `separate` row stops it. Turning the penalty into
this guard split and joined no donor of the whole file. `scoring.py`, `name_rarity.py`, `census_surnames.csv`, `census_first_names.csv` and the
list `generic_occupation_categories` went; matching no longer reads `occupation_category`. A first name is read
alone: the nickname rows of `words.csv` (a word may now name two full names, JON for JOHN or JONATHAN) or a short
form at most two letters shorter. The count of first names went; six short forms it had joined became
`nicknames` rows (TIM, BRAD, MEL, ZACH, MICH, JON for JONATHAN and JONATHON), so no donor split.

The identity proposals. `no_shared_proof` is now every candidate pair filed in one state with no proof (it was
the pairs that scored as one person); it holds what `one_name_one_city` listed, which went. `proof_below_line`
went with the score; a pair that shares proof in the cleaned file and was not joined is `proof_not_joined`. New:
`employer_only_join`, two profiles joined on an employer alone whose filings share no state, listed every run
until a reviewed `merge_keys` row names a filing of each side. It does not read the key cache: a first build listed
only the pairs that were not one donor in the cache, and since `clean.py` rewrites the cache with the joined keys,
a second run listed none (20 rows, then 0). On the whole file: 531 `no_shared_proof` ($27.0M), 206
`employer_only_join` ($14.52M: LAUDER, GARY MARK; GELLER, MARTIN; MOELIS, KENNETH D first), 62 `proposed_merge`,
14 `proof_not_joined`; 813 rows in all (514 before). Most of the 206 are donors the score joined before this branch
too; they are listed because no person has read them, and a second `clean.py` lists the same rows.

Effect against 9995a89, run on the key cache of 9995a89 (`git show 9995a89:data/cache/donor_keys.csv`; the cache
on `main` differs from it, and the comparison is with 9995a89's output): 22 groups joined (45 earlier keys, 329 filings, $1,013,128.67), 0 split.
Cells: donor_key 76 filings (the other filings keep an earlier key), contributor_name and first name 16 filings of 3
donors (LEVIN, MICHAEL to LEVIN, MICHAEL E; GREGORY, RON to GREGORY, RONALD; JACOBS, BILLY to JACOBS, WILLIAM: one
name per donor), previous_employer 9 retired filings of LEVIN, MICHAEL E (SPOKE REAL ESTATE CAPITAL, named by his
filing of 2022-09-29 from Columbus). No address changed. The 22: 20 on one employer across two states (PRICE, STEVEN
at TOWNSQUARE MEDIA; LEVIN at SPOKE; GROSS, MARK at SURRY INVESTMENT ADVISORS; MILLER, CAROLINE at DEREK SMITH LAW
GROUP; SHERMAN, JOSEPH at RELIANT GROUP; DAVIDSON, MICHAEL at NEW AMSTERDAM PHARMA; COHEN, ADAM at LISCR; COOPER,
WAYNE at CHIEF EXECUTIVE GROUP; MEYERS, THOMAS at STEIN INDUSTRIES; SOLOMON, STEVEN at UC BERKELEY; MILLER, MIRIAM
at CORDARY; SUTTON, JACK at CUDLIE; SNYDER, AARON at US HEALTH PARTNERS; MOSES, MICHAEL at GBX GROUP; ROBERTS,
BENJAMIN at BANK OF AMERICA in NY and NC; ROSEN, DAVID at AMI; MILLER, ERIC at GREYWOLF CAPITAL; CUTLER, DAVID at
THE CLOSET WORKS; JACOBSON, STEPHEN at MESIROW; ALLEN, ELLEN at TRANSATLANTIC DESIGN), 2 in one ZIP5 (GREGORY, RON
and RONALD, retired, Palm Desert; JACOBS, BILLY and WILLIAM, Greenwich). `changes.py` stops on each until a
person's row joins or separates it: no row was written here, since a model never merges or separates donors.

The plan measured 12 joins before the build; the build gives 22. None of the 22 groups files two different middle
initials, so the old 30-point penalty explains none of the extra 10: they are common names at one employer in two
states that the Census rarity held under the score's line, and that the employer alone now joins.

Three joins the filings themselves put in doubt, to read first:
- LEVIN, MICHAEL at SPOKE REAL ESTATE CAPITAL. The Tequesta FL profile files RETIRED (66 filings, 2021-12 to
  2026-09); the Columbus OH profile files active at SPOKE (10 filings, 2022-09 to 2026-07). The only link is 4
  Tequesta filings of 2023-10-20 that name SPOKE. The join renames the 10 Columbus filings to LEVIN, MICHAEL E, an
  initial only Tequesta files, and writes SPOKE as `previous_employer` on 9 more retired Tequesta filings.
- ROBERTS, BENJAMIN at BANK OF AMERICA: NY 10003 (SALES, 2022), NY 10044 and Tarrytown, and Chapel Hill NC
  (FINANCIAL ADVISOR). A common name at a very large employer.
- JACOBS, BILLY (18 HERONVUE RD, employer WHITE LAKE) and JACOBS, WILLIAM (17 HERONVUE RD, SELF) in Greenwich: two
  house numbers, joined on the ZIP5.

Not done. The FEC pages of the 22 were not read on this branch; each waits for the owner's `merge_keys` or
`separate` row.

### Review of branch 9 (2026-12-16)

What was rerun. `ruff check`, `ruff format --check`, 244 tests (the golden and invariance tests unchanged, no
xfail left), `clean.py` and `geocode.py --cache-only` on the key cache of 9995a89, then `clean.py` a second time:
the cleaned file, the key cache and `identity_proposals.csv` are the same bytes on both runs.
`python changes.py --base 9995a89` exits 1 on the 22 joins, as it should until each has a reviewed row.

What was read. Every changed cell against `data/raw/contributions.csv`: 76 donor keys (22 groups, 0 split), 16
names of 3 donors, 9 `previous_employer` cells of LEVIN. Every one of the 22 pairs shared proof before this branch
and was kept apart by the score alone; the plan's 12 are all among them. Why the plan counted 12 and not 22 was
not measured again: it measured before the branches built since.

Lines in `fec/`: 7,254 before, 7,150 after, 104 removed against the 210 planned. Nothing was cut to reach a
number: `Profile`, the middle-name guard and the `employer_only_join` rows took back part of what the score freed.

Left for the owner:
- The 22 joins, each a `merge_keys` or a `separate` row. Read LEVIN, MICHAEL first: the join writes SPOKE REAL
  ESTATE CAPITAL as the previous employer of 9 Tequesta filings that say only RETIRED, on the strength of 4
  Tequesta filings of 2023-10-20 that name SPOKE. If they are two men, a `separate` row takes all of it back.
- `employer_only_join` lists all 206 such pairs ($14.52M), not only new ones: `clean.py` reads files only and
  cannot know which join is new. Most were joined before this branch. A `merge_keys` row takes a pair off the list.
- This reverses the choice of 2026-12-15 to read how rare a name is from the Census tables.

## Branch 10: categorize.py asks once (2026-12-16)

What was decided. The plan's ruling: once the category leaves matching (branch 9), a row `categorize.py` writes
cannot move a donor key, so it may apply without a person, marked as not read. The second ordering of the
examples, the second reading of doubtful texts, the held texts and `data/reports/categorized_occupations.csv` went.

What it does now. One Sonnet 5.5 call per batch of 120 texts. The answer must be one of the categories offered;
UNSURE, an answer that is no category, a refusal, a cut answer or an answer from a fallback model writes no row,
and the text stays in `new_occupations.csv` for the next run or a person. Only texts the table lacks are asked,
so a second run before `clean.py` writes no row twice and a person's row is never touched. A row names the text
and a category: occupation and status stay empty. Its source is
`categorize.py <day>: claude-sonnet-5-5; not read by the owner`. The log lists every text with its answer or
"no row"; `--try` stays.

A row may change the category and nothing else. The review of the first build found that it did not:
`clean.py` reads a text with a row of `occupations.csv` as a job in either box (the rule of 2026-12-16 for the
employer box) and reads a category that is a status as the filing's status. Measured with rows for the 31 texts
of the report: BANAFSHE, PAYUM (2 filings, $10,000) files PAYUM RYAN BANAFSHE as his employer on both filings and
as his occupation on one; the row made it a job, emptied his employer and the shared employer that joins his two
filings, and split him. The answer RETIRED for ACMIO made the three ZEITOUNI, JOSEPH filings retired and moved
JACKSON to previous employer. Fixed in the command, where the row is written, not after:
- `read_person_categories` leaves out the status words (`status_words` of `words.csv`) as well as the
  categories that are no job, so the model cannot answer one; the instructions ask for UNSURE on a text that
  states a status. The 97 reviewed rows with a status category (44 of them with an empty status column) are not
  shown as examples any more, since they show an answer the model may not give: 3,847 examples instead of 3,944.
- `texts_read_otherwise` names the texts a row would read otherwise than `clean.py` did, and they are not asked:
  a text filed in an employer box (a filing's, after `filing_corrections.csv`, or a roster's), or in an
  occupation box that the cleaned file does not show as that job (a status filed with a slip, the filer's own
  name, a company, a text that names nothing). It reads `clean.py`'s input and output; a filing the output lacks
  (a pull since the last `clean.py`) counts as read otherwise, so the text waits.
- Left as it is: a roster person's occupation box is not compared, only the rosters' employer boxes are read.
  A roster text read as no job and listed from another filing is the one case not covered; none exists today.

Measured after the fix, with the command run against a stub that answers OTHER for every text (RETIRED for
ACMIO in a first pass, which wrote no row for it): 30 of the 31 texts got a row, PAYUM RYAN BANAFSHE none.
`clean.py`, then the cleaned file against the one before: one column changed, `occupation_category`, on 7
filings of 3 donors, each the text of its occupation box (ZEITOUNI, JOSEPH, ACMIO, 3; PARTRICH, SPENCER, REMD, 3;
AUSPITZ, REUBEN, MANAGING MEMBER/CO-FOUNDER as corrected, 1), empty before. The other 27 texts are the rosters'.
`tests/test_categorize.py` runs the same check on the golden sample with these four donors: every text of
either box the table lacks, answered OTHER; only `occupation_category` may change, and only on filings whose
occupation is one of the written texts. With the employer box let through, the test fails on `donor_key`,
`contributor_employer` and `previous_employer`.

Not measured: how often the one call gives the reviewed category. The 94% of 2026-12-13 was for the 2,605 texts
on which the two orderings agreed; the other 395 went to a second reading. One call that may answer UNSURE is another
acceptance, and there is no key in this checkout. The owner's first real run measures it.

Committed output: `clean.py` and `geocode.py --cache-only` give the same bytes as 3038dad (`changes.py`: no
change). Lines in `fec/`: 7,150 before, 7,116 after, 34 removed against the 150 planned: the two orderings, the second reading
and the holds went (about 80 lines), and the check of what a row would change and the status words came (about 50).
Nothing was cut to reach a number.

Read again by the reviewer on 2026-12-16, with a stub that answers OTHER (RETIRED for REMD): 30 texts asked,
PAYUM RYAN BANAFSHE not asked, REMD no row, 29 rows written, none on a second run. After `clean.py`, every column
but the map point compared on all 228,031 filings: 4 cells changed, all `occupation_category` from empty to OTHER
(ZEITOUNI, JOSEPH, ACMIO, 3; AUSPITZ, REUBEN, 1), no donor key, employer or status. Rows and output then restored.

Left for the owner:
- The first real run, with his key: read the rows it writes (their source says not read) and how many texts
  came back unsure.
- PAYUM RYAN BANAFSHE (1 filing, $5,000) waits in `new_occupations.csv`: his own name with a middle name, filed
  as his occupation. A person's row decides.
- A filer's name typed in the occupation box can reach the model as an occupation text, as before this branch.

## Branch 11: the matcher, compact (2026-12-16)

The same partition, names and keys, written once:

- `matcher.py` went into `phases.py`: one pair generator (`candidate_pairs`, the five name phases) and one join
  test (`_Matcher`: the proof strength, the middle-name, JR/SR and separate-row guards). The union-find keeps the
  profiles of each group, so the separations are read on the groups it holds; the reviewed merges join last, in
  the same union-find, before the keys are named. `match_donors` returns the key, the profile and the pairs a
  person should read for each filing, in place of a result class and a second writer in `pipeline.py`.
- Profiles and proof are one file (`proof.py`): the street, ZIP5, employer and typed street of each filing are
  read once, for a profile and for `proof_of_filings` alike; `normalize_employer` moved there from
  `name_compare.py`.
- Keys, earlier keys and holds are one file (`donor_keys.py`): `held_groups` moved there, and the JR/SR check and
  the separation check are one `validate_donors`.
- A separate row's place is a tuple (name, city, state, ZIP5 or '' for the city), not a joined string.
- One name per donor is one pass (`name_donors`): a donor with a reviewed `donor_name` row takes it, any other
  donor the name its filings give. The name rules themselves are unchanged.
- `identity_proposals` reads the noted pairs with one helper and builds each row by side.

The root of a group still names its key, so the union order is the one of before: the strongest proof first, the
pairs in order, then the merge rows in file order.

Measured, on the whole file (228,031 filings, 20,076 individual donors):

- With the key cache as committed: `clean.py` and `geocode.py --cache-only` give the same bytes as a66c7bb, the
  cleaned file, the key cache and every report included (`changes.py --base a66c7bb`: no change, exit 0). No cell
  changed, so no filing was read against the raw file and no map point was lost.
- Without the key cache, so that nothing hides a new key: the code of a66c7bb and this code, each run under another
  hash seed, write the same cleaned file and the same keys, byte for byte. The groups and the profile that names
  each group are the same, not only the keys the cache keeps.
- `ruff` and the 243 tests pass; no xfail changed and the golden file was not rebuilt.

Lines in `fec/matching`: 1,482 before, 1,198 after; in `fec/`: 7,116 before, 6,832 after (284 removed against the
450 planned, the matcher at 1,198 against a budget of 780). What stayed over: the name rules of `donor_names.py`
(235 lines against about 150) were not rewritten, since every branch of them decides a shown name and a rewrite
could not be shown to keep them (the plan's rule: a rewrite that cannot stay identical is not merged and the count
is reported higher); `proposals.py` is 118 lines against about 80; the docstrings pep257 asks for. Nothing was cut
to reach a number.

The review changed three small things, with the same output: the name pairs of phases 2 and 3 are read in sorted
order, so no result can depend on the order of a set; the proof joins and the pairs to read are two plain
statements, in that order; two dense expressions were written out.

Left for the owner:

- The matcher is 418 lines over its budget. Bringing `donor_names.py` to about 150 lines means choosing simpler
  name rules (reviewed row, then the form filed three times or more, then the most filed), which changes shown
  names: a measured branch of its own, if he wants it.
- Nothing else: no output changed.

## Branch 12: the clean pipeline and its gates (2026-12-16)

The same output, with the steps of `clean.py` listed once and the checks reduced to what real input can break:

- `fec/cleaning/pipeline.py` lists every step once, in order: read, filing corrections, names, addresses, work,
  matching, the by-donor pass (`_align_donors`, which was `standardize_donors` in `fec/matching/pipeline.py`),
  `resolve_employers`, gates, save, donor keys, reports. `clean` is the one function that runs them, for `main`,
  the golden sample and the invariance tests alike (`clean_and_match` and `clean_records` went).
- `contributor_names.py` and `entity_types.py` are one file, `names.py`, with one entry, `read_names`: the filed
  name's punctuation, the type the name shows (the classifier, over which the FEC's code wins), the person's name
  read once (`read_name`), the reviewed `name_fix` and `entity_type` rows, whose name and type win, then the
  organisations' reviewed company names. The entity type is written once, in that order of precedence.
- The three reports are written by one writer (`write_reports`), each builder returning its table.
- The quality gates went from 23 to 10. Kept, because a new filing, a reviewed row or a reference table can break
  them: sub_id a unique number, transaction_id unique, a readable amount, a readable date, no date more than 60
  days ahead, a two-year period that is a number, a known committee, no `` ` ; [ ] @ `` in a name, no work status or
  no-answer text as an employer (a company row can name one), every sub_id a rule names is a filing. Dropped,
  because a step sets the value by construction and the check repeated it: the category is the table's (it
  re-derived `read_work`), a known category (`read_rule_rows` checks every category), the four employer-status
  checks (`resolve_employers`), a donor key and an identity status on every filing (`identify_donors`), a ZIP of
  the state (`settle_state_and_zip`, and the by-donor pass moves a ZIP with its state), no email street
  (`parse_line`), a RETIRED category on a retired filing, no NAN text and the surname NULL (`read_pipeline_csv`).
  The 30-day date warning of the reading step went with them: the gate at 60 days says it.
- One column check for every stage (`check_input`, with the columns that stage reads): the loader's
  `check_loadable` and geocode's `check_output` (geocode writes the columns it built) went. `read_map`, which no
  code read, went.

Measured, on the whole file, with the key cache of c64d912: `clean.py` and `geocode.py --cache-only` write the same
bytes as c64d912, the cleaned file, the key cache and every report; `quality_gates.json` lists the 10 checks, all
at 0. `changes.py --base c64d912`: no change, exit 0. The golden sample is the same; no xfail changed.

Lines in `fec/`: 6,832 before, 6,619 after (213 removed against 330 planned). The clean pipeline, gates and
reports are 404 lines against a budget of 240 (the employer-spellings report, kept, is 90 of them), and names 288
against 200: the name classifier (about 60 lines) goes only after the owner's pull backfills the FEC entity type.
Nothing was cut to reach a number.

Read again by the reviewer on 2026-12-16, against a separate copy of c64d912 run from scratch: the cleaned file
(228,031 rows), the key cache and the four reports of `clean.py` and `geocode.py --cache-only` are the same bytes;
145,917 rows have a map point, 11 addresses are not in the cache, as before, so no address lost its point. The key
cache used is the one of c64d912, not the one of `main`: the earlier branches of this plan changed keys on
purpose, and the comparison is with the commit before this branch. Tests: 228 pass (230 before: the `read_map`
test went, and the gate tests are one breaking row per gate). The dropped gates were probed on the sample with
broken filings: an email as a street comes out empty, a city or a street left out comes out empty and never as
the word NAN, a ZIP of another state is settled. `check_input` now reads the file's columns once.

Left for the owner:

- The FEC's code is still given to a name by the code most of its filings carry (`_filed_types`), a count over the
  file. Reading each filing's own code would change the output, so it waits for a measured branch, after his pull
  has backfilled `fec_entity_type` (his FEC key, his machine); the name classifier, about 60 lines, goes then.
- A filing with no contributor name stops `clean.py` with a Python error, on this branch and before it alike (the
  raw file has none today). No gate ever caught it: if the FEC ever sends one, the stop should say which filing.
- `geocode.py` still checks that it changed no column `clean.py` wrote: a guard against a code bug, left for the
  geocode branch.
- The line count: 6,619 in `fec/`, against about 3,600 wanted at the end of the plan.

## Branch 13: changes.py from one table of key moves (2026-12-16)

**What changed.** `fec/changes/compare.py` went (344 lines); the stage is its `pipeline.py` alone (314 lines).
No behaviour changed: the options, the columns of `changes.csv`, the kinds, the four stop messages and the exit
code are as before.

| Part | Before | Now |
| --- | --- | --- |
| Joins, splits, renames, status changes | four finders and four row builders, each with its own loop over the keys | `key_move_rows`: one frame of the old filings (key before, key after, status before and after); a join is a key now holding more than one earlier key, a split an earlier key now under more than one, a rename one key for one key, a status change a group of that frame |
| Is a join reviewed | `keys_joined_by_rules`, `is_reviewed_join` | one `UnionFind` of the earlier keys the `merge_keys` rows join, read for a join and for a held filing confirmed under an earlier donor |
| Is a split reviewed | `is_reviewed_split`, `keys_share_proof`, `_split_review` | `split_review`: a `separate` row (`filings_kept_apart`), else `share_proof` |
| Changed cells | one loop per column, one group per column | `changed_cell_rows`: every changed cell in one long frame, one groupby (column, donor, name, before, after) |
| A row of the report | ten dictionaries spelled by hand | `report_row` (kind, name, filings, money, and the cells given) |

**Measured.** The old command (a copy of 64ab8f7) and the new one were run on the same pairs of cleaned files, by
the engineer and again by the reviewer; `changes.csv` and `changes_summary.csv` are the same bytes, the log lines
and the exit codes the same, on every pair:

| Pair | Rows of `changes.csv` | Exit |
| --- | --- | --- |
| Branch 3 (ddbb1ff against its parent) | 92 (73 splits, 19 changed cells) | 1 |
| Branch 7 (003bf7f against its parent) | 269 (16 joins, 183 splits) | 1 |
| Branch 9 (3038dad against its parent) | 29 (22 joins) | 1 |
| `main` against 64ab8f7, and the reverse | 891 each (29 joins and 242 splits, then 242 and 29; 16 columns of changed cells) | 1 |
| 003bf7f against the parent of ddbb1ff (reverse over two branches) | 663 | 1 |
| A made pair: 4,000 filings dropped from each side, 30 filings forced held, 40 held forced confirmed under an earlier donor, rows shuffled | 2,936: every kind (joined, split, renamed, both status changes, removed, new place, changed cells, new filings, new donors) | 1 |

`clean.py` and `geocode.py --cache-only` on this branch write the same bytes as 64ab8f7 (the branch touches no
code they run); `changes.py --base 64ab8f7`: no change, exit 0. No address lost a map point. The key cache used is
the one of 64ab8f7: with the cache of `main`, `clean.py` stops on a roster key (Jan Koum), since the earlier
branches changed keys on purpose. Tests: 228 pass, the 15 of `test_changes.py` unchanged. The golden file was not
rebuilt and no xfail changed.

Lines in `fec/`: 6,619 before, 6,430 after (189 removed against 350 planned). The stage is 315 lines against a
budget of 170. What is left is the reading from git, the summary file, the evidence text and the stop messages:
each is something the owner reads, so none was cut to reach the number.

Left for the owner:

- The stage stays `fec/changes/pipeline.py`, as every root command calls its stage's `pipeline.py`; one file
  `fec/changes.py` belongs to the reshuffle of modules, if he wants it.
- In `key_move_rows` some cells of a row are passed to `report_row` by name and the rest joined as a dictionary,
  to keep each row on three lines. It reads less evenly than one call; spelling every cell by name costs about 20
  lines.
- The line count: 6,430 in `fec/`, against about 3,600 wanted at the end of the plan.

## Branch 14: geocoding, compact (2026-12-16)

**What changed.** The stage is two files: `fec/geocoding/pipeline.py` (the steps, the two coordinate checks and
the address review) and `providers.py` (the two map services). `coordinate_checks.py` and `address_review.py` went
into the pipeline; `fec/matching/proposals.py` reads `accepted_coordinates` from there.

| Part | Before | Now |
| --- | --- | --- |
| Order of lookups | cache, Census batch, then Nominatim and the Census single-address geocoder one by one | cache, Census batch, then Nominatim one by one; the single-address Census request is gone (ruling "Census single-address retry") |
| Requests | `_get_json` for GET, `_post_census_batch` for the batch, each with its own retry loop | `_request`, one loop for both services: 429 and 5xx are asked again twice, any other refusal stops at once (the batch used to retry a 4xx too) |
| Readers of an answer | three (Nominatim, Census single, Census batch row), with `_is_same_house_number` and `_is_same_us_place` | one per service, both through `_is_same_house` (number, state, ZIP) |
| Coordinate checks | four functions in their own file | `can_have_point` and `accepted_coordinates` |
| `--cache-only` | `count_uncached`, a copy of the first half of `geocode_addresses` | `geocode_addresses(df, cache, cache_only)` |

One behaviour changed: an address no map can place (a PO box, a house number alone, a street starting with
punctuation) is no longer counted or sent to the one-by-one step, so a new one gets no `not_found` entry in the
cache. Nothing read that entry: the review and the coordinates already left such addresses out. The log line of
addresses counts 18,496 in place of 19,318 (822 such addresses); the 11 not looked up are the same.

**Measured.** `clean.py` (with the key cache of c12ed28) and `geocode.py --cache-only` write the same bytes as
c12ed28: `contributions_cleaned.csv`, and `address_review.csv` (116 rows), `identity_proposals.csv`,
`employer_spellings.csv`, `new_occupations.csv` against the code of c12ed28 run on the same files.
`data/cache/geocode_cache.json` has the same bytes before and after. `changes.py --base c12ed28`: no change.
No address lost a map point (145,917 of 228,031 rows have one). Tests: 227 pass (the Census single-address tests
went; a batch-row reader test and a test that a PO box and a filing abroad reach no service came in).

Lines in `fec/`: 6,430 before, 6,274 after (156 removed against 430 planned). The stage is 488 lines against a
budget of 300: the address review (about 110 lines) stays whole, since it is where address rows come from, and
nothing else was cut to reach the number.

**Review.** The reviewer ran the code of c12ed28 and of this branch on the same files, each with `clean.py` then
`geocode.py --cache-only`: `contributions_cleaned.csv`, `donor_keys.csv`, `geocode_cache.json` and the four
reports came out with the same bytes. 0 cells, 0 filings, 0 donors changed; no address lost a map point.

Left for the owner:

- The line budget was missed: 156 lines removed against 430 planned, and the stage is 488 lines against 300. The
  address review was kept whole on purpose.
- The compared run used the key cache of c12ed28, not the one on `main`: with `main`'s cache `clean.py` stops on
  a roster key that an earlier branch changed on purpose.
- A real run (with the network) was not made here. On the owner's machine the one difference to expect is that a
  new address the Census batch and OpenStreetMap both miss is no longer asked of the Census a second time; it is
  listed in `address_review.csv`.
- `fec/matching/proposals.py` now imports `accepted_coordinates` from `fec/geocoding/pipeline.py`, so `clean.py`
  loads the geocoding module (and `requests`) without asking any service.

## Branch 15: the loader, one insert (2026-12-16)

**What changed.** Every row goes into the database through one function, `insert_rows(cur, table, frame,
returning, key)` in `fec/database/tables.py`: the frame's columns are the table's, and with `returning` it gives
back each new ID by the row's values in the key columns. It takes the place of thirteen hand-written `INSERT`
statements in four files (`filing_tables.py`, `reference_tables.py`, `rosters.py`, `input_checks.py`, all gone).
`schema.sql` is unchanged; `zcta_state_rel` is still filled from `zcta_county_rel` (ruling: not now).

| Part | Before | Now |
| --- | --- | --- |
| Inserts | one `execute_values` per table, each with its own SQL, `RETURNING` list and key | `insert_rows` |
| Company office | `employers` inserted, then an `UPDATE ... FROM (VALUES ...)` gave each its office | addresses first, then each company inserted with its office's `address_id` |
| Company of a filing | `current_employer_name` and `referenced_employers` checked again that a company sits only on a working filing and a previous one only on a retired one | read as `clean.py` wrote them (`resolve_employers` decides it once); both functions went from `employer_status.py` |
| `previous_self_employed` | set when a previous employer read SELF-EMPLOYED | left to the schema's default, false: a quality gate already stops a work status as a previous employer, and the two together broke the schema's own check, so the path never ran |
| Committee IDs | read back with a `SELECT` after the insert | returned by the insert |
| Input checks | own file | `read_load_input` in `pipeline.py`, the office check in `offices.py` |

The roster people stay rows shaped like filings (`fec/cleaning/rosters.py`); display names still come from the
`display_names` list of `words.csv`; offices still follow the reviewed company names.

**Measured.** The committed `contributions_cleaned.csv` was loaded into two empty PostgreSQL 16 databases, one by
the loader of df0d3d5 and one by this branch's. Every table and view was dumped by what each row names (donor key,
address text and coordinates, company name, committee short name, category name), with no internal ID, and
sorted: all 19 dumps are the same bytes (691,303 rows: 228,031 contributions, 20,829 donors, 27,952 addresses,
10,030 companies, 28,661 employments, 23,959 donor addresses, the rosters, the reference tables, `giving`,
`mv_donor_profile` and the reader's grants). `clean.py` and `geocode.py --cache-only` write the same bytes;
`changes.py --base df0d3d5`: no change. Tests: 227 pass (the database tests now give the loader filings as
`clean.py` writes them: no SELF-EMPLOYED or RETIRED text as a company).

Lines in `fec/`: 6,274 before, 6,118 after (156 removed against 400 planned). `fec/database/` is 600 lines of
Python against a budget of 480; nothing was cut to reach the number. `schema.py` (95) and `display_names.py` (82)
are as they were.

**Review, the same day.** The load was done again into two new empty PostgreSQL 16 databases, from df0d3d5 and
from the branch: the 19 dumps are the same bytes again (691,303 rows). `clean.py`, `geocode.py --cache-only` and
`changes.py --base df0d3d5`: no change, no address lost a map point. What the loader no longer checks was read at
its source: `resolve_employers` empties the company of every filing whose status is not active or self-employed
(a committee's and an organization's too), and `new_donor_rows` does the same for a roster person and writes no
empty text. In the cleaned file: 63,363 filings name a company, all active (62,680) or self-employed (683); 9,215
name a previous employer, all retired; none of a committee or an organization. In the database loaded by the old
loader, `previous_self_employed` is true on 0 of 28,661 employments.

Left for the owner:

- `previous_self_employed` stays in `schema.sql` (the column, its two checks, the `Self-Employed` text of two
  views) and is false on every row. Taking it out is a schema change, which this branch was told not to make.
- The line budget: 600 lines against 480. What is left is `schema.py` (role and ownership checks), the display
  names (82) and the office reading (76); none repeats another, so nothing more was cut.
- `case_stored_text` still rewrites the stored capitals after the load, with an `UPDATE` per table. It is the one
  step of the loader that writes over rows already inserted; casing each frame before its insert would end it,
  but the loaders pair rows with their IDs by the capital text, so it was left for a branch of its own.
- A cleaned file edited by hand (a company on a retired filing) is now loaded as it reads. GitHub's `full-run`
  job fails when the committed file is not what `clean.py` writes.

## Branch 16: pull.py, compact (2026-12-16)

`fec/pull/` (four files, 407 lines) is one module, `fec/pull.py` (324 lines). What it does is the same: every
page of the committee's period, the filings not saved yet appended through the csv module, and, after a scan
that saw every filing the FEC counts, the saved filings it no longer lists dropped, recorded in
`replaced_filings.csv`, with the rows that named them moved to their successor.

- **One retry rule.** Before, a temporary failure had two counters: six attempts for no answer or a server error
  (500, 502, 503, 504), and 65 minutes of waiting for the rate limit (429 or `OVER_RATE_LIMIT`). Now every one of
  them waits the server's `Retry-After` when it sent a readable one, else 1, 2, 4 ... up to 120 seconds by the
  number of the attempt, and the pull stops once the waits for one page would pass 65 minutes. The smallest wait
  is 1 second, a `Retry-After` of 0 or less included (the old rate-limit branch had the same floor): without it a
  server answering `Retry-After: 0` adds nothing to the waits and is asked for ever (a review measured 5,000
  requests with no stop). So the pull gives up once its retry waits for one page add up to 65 minutes: at worst
  3,900 one-second waits, and since the request spacing (4 seconds at `FEC_RPM` 15) is not counted as a wait,
  about 4 hours and 20 minutes of asking. A server that is down is now asked for up to 65 minutes, not about 30 seconds: the pull
  runs unattended, and the hourly rate limit needs that long anyway. A test answers 503 and 429 with
  `Retry-After: 0` and expects the stop.
- The `[DONE]` log line keeps its counts: new, skipped (already saved), no_sub_id (a result with no ID, counted,
  not saved) and pages.
- **The rules followed through the files `fec/rules.py` knows** (`rule_paths`, the order of `RULE_FILES`), not
  every CSV in `data/rules`; the quality gate that stops on a row naming no filing reads the same list. The five
  files are the only ones there, so nothing read changes.
- The column check of the raw file and the reading of its saved IDs are one read.

Not changed: the raw file's columns and bytes (a test runs a pull with no new filing and compares the bytes), the
replaced-filings record, the request spacing (`FEC_RPM`). `clean.py`, `geocode.py --cache-only` and
`changes.py --base f878885`: no change.

Lines in `fec/`: 6,118 before, 6,041 after (77 removed against 190 planned). The module is 324 lines against a
budget of 230: the 20 column names are one per line (Ruff refuses a split string and the formatter puts each
name of a long list on its own line), and nothing more was cut.

Review of the branch (2026-12-16): the diff was read whole and every check run again. Ruff passes, 227 tests pass
(19 of the pull), and the full run gives the same bytes as f878885 (228,031 filings, no cell, donor or key
changed; no map point lost). The raw file, the donor key cache and the five rule files were each read and written
back the way `drop_replaced` and `_move_anchors` do it: every one came back byte for byte.

Left for the owner:

- No real pull was run here (it needs the FEC key and the owner's machine). The first real pull is the proof of
  the retry rule against the FEC itself.
- A server that is down now keeps the pull waiting up to 65 minutes before it stops (before: six attempts, about
  30 seconds). If a quick stop is wanted for a dead server, say so: it is one constant.
- Any request error (`requests.exceptions.RequestException`), not only a timeout or a lost connection, is now
  retried by the same rule.
- The line budget was not met: 324 lines against 230, 77 removed against 190. No feature was cut to get closer.

## Branch 18: one module per stage (2026-12-16)

The last branch of the redesign's shape: each stage is one module or one small folder, and no file moved
behaviour. 53 files of `fec/` became 22:

| Module | Was | Lines | Budget |
| --- | --- | --- | --- |
| `fec/common.py` | `fec/common/` (settings, log, files, text, words, columns, committees, places) | 394 | 280 with `rules.py` |
| `fec/rules.py` | `fec/rules.py` and `cleaning/filing_corrections.py` | 210 | (above) |
| `fec/pull.py` | unchanged | 331 | 230 |
| `fec/clean/pipeline.py` | `cleaning/pipeline.py`, `quality_gates.py`, `reports.py` | 394 | 240 |
| `fec/clean/names.py` | `cleaning/names.py` | 281 | 200 (150 after the entity backfill) |
| `fec/clean/addresses.py` | `cleaning/addresses/` (standard form, address rules, the filing pass, the donor pass) | 741 | 400 |
| `fec/clean/work.py` | `cleaning/work/` (status slips, occupations, company names, employer status, work fields, previous employer) | 668 | 420 |
| `fec/match/` | `matching/`: `proof.py` (name reading, proof, proposals), `phases.py` (phases, `identify_donors`), `keys.py` (identity rows, keys), `names.py` | 1,135 | 780 |
| `fec/geocode.py` | `geocoding/pipeline.py` and `providers.py` | 495 | 300 |
| `fec/changes.py` | `changes/pipeline.py` | 312 | 170 |
| `fec/database/` | `pipeline.py` (with `schema.py`), `tables.py` (with `offices.py`), `rosters.py` (from `cleaning/`), `display_names.py` | 702 | 480 |
| `fec/categorize.py` | `categorize/pipeline.py` | 222 | 100 |

The six root commands are 61 lines (budget 55). `fec/` is 5,887 lines, from 6,041: 154 removed against 230
planned (code 4,023 to 3,968, the imports between files that became one; docstrings 842 to 792; blank 912 to
863; comments 264). The docstrings of the files that were merged were kept, folded into the docstring of their new
module, so each module still says what each part does; that is most of the 76 lines short of the plan. Two names
that were the same in two merged files were renamed (`_STATUSES` became `_STATUS_LETTERS` in the slip reader and
`_EMPLOYER_STATUS_OF` in the employer status).

Every module is over its budget, and the total is 5,887 against about 3,600. No feature was cut to get closer:
the budget assumed cuts in the earlier branches (the work heuristics, the address steps, the score) that were made,
and rewrites of each module that were made compact without reaching their number (branches 11 to 16 each report
their own count).

Measured: ruff passes, the 227 tests pass, `clean.py` and `geocode.py --cache-only` give the same bytes as
de32a1a in `data/output`, `data/reports` and `data/cache` (228,031 filings, no map point lost), and
`changes.py --base de32a1a` says "No change". The loader was run on the same output with de32a1a's code and with
this branch's, each into an empty PostgreSQL 16 database: the two data dumps are the same line for line.

Tests: the plan asked them to fall to about 1,500 lines by dropping the unit tests of deleted modules. None is
left: the branches that deleted a module deleted its tests. The 3,833 lines that remain test code that runs today
(each a reviewed decision, a rule action or a gate), so they were only pointed at the new module names, and none
was cut to meet the number. Cutting them is the owner's choice.

The review of the branch, the same day, did not take the report on trust:

- Every top-level function, class and constant of the 53 old files was compared, as parsed code, with the 22 new
  ones: 493 names, all the same but the two renamed constants, `PROJECT_ROOT` (one folder higher) and two `main` functions that
  now call `load_env` by its own name. No name is defined twice in one module.
- Run again: ruff, the 227 tests, `clean.py` and `geocode.py --cache-only` (no file of `data/` differs from
  de32a1a, so no cell was there to read against the raw file), `changes.py --base de32a1a` ("No change"), and the
  loader with the old and the new code into two empty PostgreSQL 16 databases (442,490 dumped lines each, the same).
  The key cache was de32a1a's, not `main`'s: `main` is many branches behind and its keys stop the roster check.
- One change by the review: in four merged modules (`clean/work.py`, `clean/addresses.py`, `geocode.py`,
  `database/pipeline.py`) the log was set up in the middle of the file, where the old file had started. It is now
  under the imports, as everywhere else.

Left for the owner:

- The tests are 3,833 lines, not about 1,500. Cutting them means choosing which protections go; nothing was cut.
- `fec/` is 5,887 lines against about 3,600. The shape is the plan's; the count is not.
- `fec/clean/pipeline.py` and `fec/categorize.py` read the rosters from `fec/database/rosters.py`, as the target
  shape placed them: the clean stage imports one file of the database folder (it opens no database).
- Nothing ran on GitHub before the push; the checks run on the pushed branch. The merge waits for "ادمج".

## Branch 19: proof that proves (2026-12-16)

The owner's ruling of 2026-12-16, "fix it from the root", on the five joins the research of the same day
(`docs/identity_research_2026-12-16.csv`) read as unsure: ROBERTS, BENJAMIN (Bank of America in NY, then NC) and
ROSEN, DAVID (AMI, IN and IL) joined on an employer alone across states; LEVIN, MICHAEL E joined a retired
Tequesta FL filer and a working Columbus OH filer through four filings naming Spoke; GREGORY, RONALD (RON at one
street, RONALD at another) and JACOBS (BILLY at 18, WILLIAM at 17 Heronvue Rd) joined on a ZIP5 alone.

What each proof joined before: a shared street (read by `street_reading`), any shared ZIP5, any shared employer.

The rule now, in `share_proof` (`fec/match/proof.py`), the one definition matching, the proposals and `changes.py`
read:

- A street is proof, as before.
- A ZIP5 is proof unless the two sides file two different first-name forms (the first word after the comma) and
  each files a street in that ZIP5 that the other does not. One name in one ZIP5 is one profile already, so a
  shared ZIP5 only ever links two spellings; when the first names differ and the houses differ, nothing filed says
  one person. One first name at two streets of one ZIP5 (JOHN and JOHN A) still joins.
- An employer is proof only when the two sides also share a state. An employer text is not a person: a large
  bank or a short name (AMI) is filed by many people, and a firm in two states is two pools of people.

Why both conditions for the ZIP5: "two streets in one ZIP5 are never proof" alone would also part JOHN and JOHN A
at two houses of one ZIP5, which the earlier reviews joined; "two first names in one ZIP5 are never proof" alone
would also part a nickname filed with no street. The employer rule is the only one of the shapes tried that refuses ROBERTS, ROSEN
and LEVIN without a name list or a size of firm: each crosses states, and nothing else they share is proof. No
name is special-cased.

A pair refused this way is never joined in code. It is listed in `identity_proposals.csv` as `proof_refused`, with
the refused fact in `evidence`; a `merge_keys` row joins it. The kind `employer_only_join` (a join on an employer
alone with no common state, listed for review) went: that join no longer happens.

Measured on the whole file against 53b1930 (the commit before this branch), with its key cache: 180 earlier donors
split, 2,833 filings, $14.05M took a new key; no donor joined. 173 of the 180 were the `employer_only_join` pairs
the report already listed as joined and waiting for a row (LAUDER, GARY MARK; GELLER, MARTIN; MOELIS, KENNETH D
first). The other 7 are ZIP5 pairs: GREGORY, JACOBS, ANSTEY (JOSEY, JOSEPH), SHRAIBERG (STEVE, STEPHEN), RADIN
(LEN, LEONARD), CARSON (BEN, BENJAMIN) and HELLRING (LARRY on S Bayshore Dr, LAWRENCE on Grove Isle Dr, 33133).
The five unsure joins are all apart, and `changes.py --base main` no longer lists them. The other cells that
changed follow the splits: the name shown for a donor (20 donors, 68 filings: each split side shows its own
spelling), the employer (21 filings: a company row anchored on the other side no longer applies, so the filing
shows the company it filed) and the previous employer (11 filings filed RETIRED that had taken it from the other
side). No address changed, so no map point was lost.

Five splits are still stopped by `changes.py`, because the two sides share proof read as whole donors, while the
profiles that would join them are not a candidate pair or are refused one by one:

- HELLRING, LAWRENCE: the research read all 17 filings as one person. Its `merge_keys` row names the PO box filing
  and a LARRY filing; the Grove Isle filings joined them only through the ZIP5, now refused. A row naming
  4052320221492927932 and 4011420231698186227 (the research's own pair) would join them.
- HELLER, J DAVID: the Cleveland filing (1228 Euclid Ave, The NRP Group's office) joined Boca Raton on the
  employer across states; the Chagrin Falls filing that shares Ohio and NRP is filed as DAVID, not a candidate of
  J DAVID.
- STUDNER, JOSEPH BRETT: two JOSEPH BRETT filings at 716 SE 9th St joined the Wayne PA group on the employer
  across states; the J BRETT filings at that street are joined to it by a row, and J is not a candidate of JOSEPH.
- GOLDSTEIN, ALBERT: ALBERT and AL at 1900 N Hoyne Ave, Chicago, joined Coral Gables on STOICLANE across states;
  AL is not a candidate of ALBERT, so the two Chicago filings are two donors at one street.
- ARONOV, JAKE: the research left the split unsure. The Atlanta filings and the Thomas Ave, Montgomery filing had
  joined on the employer across GA and AL: refused now, so the earlier donor is three. The Thomas Ave filing and
  the Montgomery president share Aronov Realty only after the donor's own company row (ARONOV), which is no proof
  for matching, so they stay listed as `proof_not_joined`.

Lines: `fec/` went from 5,887 to 5,902 (the two refusal rules and the refused kind, less the employer-only list).

### Review of branch 19 (2026-12-16)

The reviewer ran everything again from 53b1930 with that commit's key cache: `clean.py` and
`geocode.py --cache-only` gave the same cleaned file, key cache and reports, byte for byte, as the engineer's.
`changes.py --base 53b1930` shows 180 splits (2,833 filings, $14,047,199.76), 20 donors with a new shown name
(68 filings), 21 employer cells and 11 previous-employer cells, and nothing else; each employer cell is now the
text of its own filing (TKO, ASE GROUP, CAMBRIDGE INFO GROUP) and each emptied previous employer is on a filing
filed RETIRED in both boxes. The 24 joins the research read as one person are still joined, the 5 unsure ones are
apart, and every reviewed `merge_keys` row still joins its two filings. The ZIP5 test now checks the shape that
must still join (RONALD and RONALD A at two streets of one ZIP5); the comments added inside test functions went.

Left for the owner:

- The five splits `changes.py --base main` stops on (HELLRING, HELLER, STUDNER, GOLDSTEIN ALBERT, ARONOV): a
  `merge_keys` or a `separate` row each. No row was added here.
- The 173 `proof_refused` pairs of `identity_proposals.csv` ($13.45M): most are plainly one person who files from
  two states (LAUDER, MOELIS, BARG in Vienna VA and Washington DC), and each needs a read `merge_keys` row to join.
- `docs/project_rules.md` still describes `employer_only_join` and "a shared street, ZIP5 or employer" without the two new
  conditions (section "Donor matching, what is measured"). It was not edited: only the owner changes that file.
- AL and ALBERT, J and JOSEPH, DAVID and J DAVID are not candidate pairs: outside this branch.

## Short comments (2026-12-16)

The owner's rule of 2026-12-16: the top of every Python file says what it does in at most ten words, every function
and class has one docstring line of at most ten words, and no function holds a comment. The longer docstrings and the
comments that went are kept below, word for word, grouped by file and by the function (or module line) that held them,
so no reason is lost; a module's docstring keeps its layout, as the steps of each stage were listed there. They
describe the code at commit 87bcbe9; the sections above remain the reasoned record, and this one repeats them in
places. A test function keeps its name as its statement: a docstring that only repeats the name was not added.
`tests/test_short_comments.py` checks the rule. Output, reports and the key cache are byte-identical.

Measured by the reviewer on 2026-12-16, against commit 87bcbe9: `fec/` went from 5,902 to 5,233 lines (669 fewer)
and the six root commands from 61 to 42; 221 docstrings were shortened and 267 comments inside functions deleted.
With the docstrings taken out, the syntax tree of every changed file is the same as before, but for one fake in
`tests/test_categorize.py` (a lambda with a `noqa` became a small function). Each of the 1,063 removed comment and
docstring lines of four words or more is found below. `clean.py` and `geocode.py --cache-only` gave the same bytes
(228,031 rows, every report, the key cache), `changes.py --base 87bcbe9` said "No change.", 229 tests pass. The
loader was not run (no database here); only its docstrings changed.

Left for the owner: 46 one-line labels of ten words or fewer stay above constants at module level, outside any
function (say so and they go too); the test functions have no docstring, their name being the sentence; and the
text below was moved whole, so it can be cut down to what the sections above do not already say.

### categorize.py

The module:

```text
Give each new occupation a category with Claude, as a row of the reviewed table.

Run: python categorize.py   (after clean.py, then run clean.py again)
```


### changes.py

The module:

```text
List what the cleaned file changed since the one on main.

Run: python changes.py
```


### clean.py

The module:

```text
Clean the raw FEC filings.

Run: python clean.py
```


### fec/__init__.py

The module:

```text
FEC contributions pipeline: pull, clean (with donor matching and employer status), geocode and load.
```


### fec/categorize.py

The module:

```text
Give each new occupation a category with Claude, and write it as a row of the reviewed table.

Run: python categorize.py              the occupations clean.py listed in data/reports/new_occupations.csv
     python categorize.py --try TEXT   what the model answers for these texts; nothing is written

clean.py never calls a model: it reads data/rules/occupations.csv. This command adds rows to that table and
clean.py is then run again. Only a text the table lacks is asked, so a second run before clean.py writes no row
twice, and a row a person wrote is never touched. A row gives the text a category and nothing else: it names no
wording and no status, the model is offered no category that is a work status, and a text a row would read
otherwise than clean.py read it (filed in an employer box, or in an occupation box clean.py did not show as that
job) is not asked: a person reads it. So a row changes no donor key, employer, status or previous employer. Its
source names this command, the model and the day, and says no person has read it; such rows are never shown to
the model as examples, and a person who writes over one decides.

Steps, in order (main):
    1. read_new_occupations     the texts clean.py found without a row, less those the table has now and those
                                texts_read_otherwise names
    2. ask_claude               Sonnet 5.5, one call per batch, the reviewed rows as examples; the answer must be
                                one of the categories offered; UNSURE, no answer or a refusal writes no row
    3. append_table_rows        data/rules/occupations.csv

How often the single call gives the reviewed category is not measured: the 94% of 2026-12-13 was for the texts on
which two orderings agreed, the others went to a second reading. The owner's first real run measures it.
```

- `read_new_occupations`: Return the occupations clean.py found without a row that the table still lacks and a row may
  categorize. / A text written by an earlier run, before clean.py ran again, is in the table already: it is not asked
  twice.
- `read_texts_read_otherwise`: Return texts_read_otherwise of clean.py's input, its output, the filing corrections and
  the rosters.
- `texts_read_otherwise`: Return the texts a row giving only a category would read otherwise than clean.py read them.
  clean.py reads a text with a row of occupations.csv as a job in either box. In an employer box (a filing's, as
  corrected, or a roster's) the row would put a job in the company's place; in an occupation box clean.py did not show
  as that job (a status filed with a slip, the filer's own name, a company, a text that names nothing) it would make
  one. raw and cleaned are clean.py's input and output; corrections is filing_corrections.csv.
- `read_person_categories`: Return the categories the model may give a job, with their notes, from words.csv. Neither a
  category that is no job (an empty box, a contributor type) nor one that is a work status (RETIRED): clean.py reads a
  status category as the filing's status, so only a person writes one.
- `read_reviewed_examples`: Return (text, category) of the reviewed rows whose category is offered, leaving out those
  this command wrote. A reviewed row with a category the model may not answer (a status) would show it an answer it
  cannot give.
- `build_request`: Return the system prompt and the answer format every batch is sent with. / The examples are the same
  in every batch: they are cached after the first.
- `ask_claude`: Return {text: category} for the texts the model gave one of the categories; any other answer is left
  out. / A refusal, a cut answer or an answer from a fallback model is no answer: those texts get no row.
- `append_table_rows`: Add one row per answered text to the end of occupations.csv, in the file's own line endings.
- `main`: Categorize the new occupations, or only show the answers for the texts given with --try.
- line 57: Every row this command writes starts its source with this: such rows are never shown to the model as
  examples.

### fec/changes.py

The module:

```text
List what the cleaned file changed since the one on main, and stop on an identity change no row reviews.

Run: python changes.py                       the cleaned file against the one on the branch main
     python changes.py --base origin/main    against another git branch or commit
     python changes.py --base-file PATH      against a cleaned file on disk

Steps, in order (main):
    1. read_cleaned        data/output/contributions_cleaned.csv, and the earlier one from git or a file
    2. key_move_rows       one frame of the old filings' keys and statuses before and after: earlier keys now
                           one donor (joined), an earlier key now two (split), a key renamed, a status changed;
                           each join or split checked against identity_rules.csv and share_proof
    3. removed_rows        filings no longer in the file, per earlier donor
    4. new_place_rows      new filings joined to an earlier donor from a place with no shared street, ZIP5 or employer
    5. changed_cell_rows   old filings showing another value: one groupby by donor, column, before and after
    6. new_filing_rows     per committee: new filings of earlier donors, and new donors
    7. write_csv_atomic    data/reports/changes.csv and data/reports/changes_summary.csv
    8. stop_on_unreviewed  exit 1 while a row of steps 2 or 4 says reviewed "no"

Both files are read as text, so a value compares as the file shows it, and a file compared with itself gives empty
reports. A filing is old when its sub_id is in both files. Only filings confirmed in both take part in joins, splits
and renames: a held filing counts toward nobody. A held filing confirmed now under an earlier donor is a join.
```

- `read_cleaned_from_git`: Read the cleaned file as git holds it at a branch or commit.
- `money`: Return the amount of each filing as a number (0 when it cannot be read).
- `report_row`: Return one row of the report about these filings: their count, their money, and the cells given.
- `describe_donor`: Write what a donor's filings say: names, places with ZIP5, employers.
- `describe_keys`: Write the evidence of each key in turn, each starting with the key.
- `split_review`: Say whether a split is reviewed: yes (a separate row), no (the keys share proof) or no shared proof.
  The owner's rule of 2026-12-14: donors that share no street, ZIP5 or employer stay apart until a person reads them
  (identity_proposals.csv). Donors that share one were split by something else: a person decides.
- `key_move_rows`: List joins, splits, renames and status changes of the old filings, from one frame of their keys. /
  The earlier keys that merge_keys rows of identity_rules.csv join into one person. / A rename moves no filing between
  donors and no reviewed row names a key, so it needs no review.
- `removed_rows`: List, per earlier donor, the filings no longer in the file (the FEC replaced or withdrew them).
- `new_place_rows`: List each new place of an earlier donor that shares no street, ZIP5 or employer with the donor's
  others. A place is a name in a city and state, as matching builds a profile: a new filing at a place the donor already
  filed from joins nothing. A new place joins only on proof, or on a merge_keys row: a donor holding a filing a
  merge_keys row names is reviewed.
- `changed_cell_rows`: List the old filings that show another value now, one row per donor, column, value before and
  value after. / A change of donor key or of identity status is listed by key_move_rows.
- `new_filing_rows`: Sum up, per committee, the new filings of earlier donors and the donors seen for the first time.
- `build_report`: Compare two cleaned files and return the rows of changes.csv, identity changes first. rules are the
  reviewed rows that may join or split earlier donors (build_identity_rules).
- `summarize`: Count rows, donors, filings and money per kind and column, in the order of the report.
- `stop_on_unreviewed`: Exit 1, naming the rows to write, while an identity change has no reviewed row.
- `main`: Compare the cleaned file with the earlier one, write the two reports and stop on unreviewed changes.

### fec/clean/__init__.py

The module:

```text
Cleaning stage: each filing alone (names, addresses, work), then the steps by donor key, gates and reports.
```


### fec/clean/addresses.py

The module:

```text
Addresses: each filing alone before matching (clean_addresses), then one pass by donor key after it.

One standard form for a filed US address, offline and the same for the same filing: usaddress names each word of a
street line; the USPS Publication 28 tables of usaddress-scourgify give the short forms; the USPS ZIP table of
zipcodes names the cities of a ZIP. A line the parser cannot name stays as filed, without its punctuation.

Steps of clean_addresses, in order, each filing read alone (nothing compares two filings):
    0. mark_foreign            a filing abroad (filed state ZZ, or a foreign row of address_rules.csv) takes the
                               state ZZ and no ZIP; the steps below read the US filings only, so a filing abroad
                               keeps its street and city as filed
    1. standardize_addresses   USPS standard form of street, unit, city, state and ZIP
    2. clear_non_street        a street line that holds the filer's own name, a placeholder in either line
    3. _clean_zips             five-digit US ZIP codes
    4. apply_address_rules     the fix rows of address_rules.csv: a row names one filing by match_sub_id, or else
                               every filing whose street, state and ZIP (and unit, when given) read so in standard
                               form, before any rule is applied; it replaces the cells it fills, and [CLEAR] empties
                               the street, the unit or the ZIP. Rules do not read each other's results, so their
                               order does not matter, and two rules that write one cell of one filing stop the run.
    5. settle_state_and_zip    a ZIP of another state: the state when the city belongs to the ZIP, else the ZIP

One donor, one house, one spelling: once donors are known, one pass (align_donor_addresses) gives each donor's
filings of one house one spelling. Every key starts with the donor key, so this pass cannot change who a donor is.
Steps, in order:
    1. ZIP by city      a ZIP left blank, or one USPS does not give the filed city, takes (with its state) the one
                        ZIP of the city that the donor files at the same house, when filed as often or more
    2. street spelling  the spellings of one street that read the same (street_reading) take the one filed most
    3. street type      a street filed without its type takes the donor's one typed street of that name
    4. number alone     a house number filed alone (2655) takes the donor's one street at that number
    5. unit             APT 4, UNIT 4 and # 4 at one street are one unit, written as filed most
    6. city             the city filed most at the house, a USPS city of the ZIP before any other, the longer at a
                        tie (PIKESVILLE over BALTIMORE 4 to 4); also where none was filed
Two streets that do not read alike (E and W, another type, another name) are never joined: geocode.py lists them in
address_review.csv, and a reviewed address rule decides.
```

- `zip_place`: Return the state of a ZIP and the cities USPS names for it, in USPS order.
- `five_digit_zip`: Return the first five digits of a filed ZIP or ZIP+4, with the leading zeros it lost put back.
- `parse_line`: (street, unit) of one filed line; None when the parser cannot name every word. / an email address is no
  street
- `standard_street`: Return the two street lines in standard form: the street, then the unit. / BOX 137 alone on the
  first line / A house number filed alone, its street left out (2655): the house, not a unit, kept as filed. / C/O a
  company, then the street / a second street line
- `standard_city`: Return the city in full, read through the USPS names of its ZIP: no short form, no slip of a letter.
- `city_is_in_zip`: Say whether a city, as standard_city writes it, is a USPS city of the ZIP (MOUNTAIN BROOK, 35213).
- `settle_state_and_zip`: Settle a ZIP of another state: the state is wrong when the city belongs to the ZIP, else the
  ZIP is.
- `standard_address`: Return the standardized street, city, state and ZIP of one address.
- `standardize_addresses`: Rewrite every address in its standard form (clean_addresses passes the US filings only).
- `clear_non_street`: Clear a street line that only repeats the donor's own name, or either line holding a placeholder
  (HOME, NONE).
- `build_address_fixes`: Read the fix rows of address_rules.csv (fec.rules.read_rule_rows); a [CLEAR] unit names the
  unit it clears.
- `apply_address_rules`: Apply each rule (build_address_fixes) to the filings it names, as they read before any rule. /
  the filing no longer reads as the rule says it was filed / A rule that matches nothing, or changes nothing, is
  mistyped or no longer needed.
- `clean_addresses`: Mark the filings abroad, then clean every US address: standard form, ZIPs, rules, state and ZIP.
- `mark_foreign`: Give a filing abroad the FEC's state code ZZ and no ZIP, and return which filings are abroad. Abroad
  is a filing filed with the state ZZ, or one a foreign row of address_rules.csv names (filed with a US state, as
  Toronto, OH). A foreign postcode is no US ZIP; the filed state and postcode stay in data/raw. / Text with NaN for no
  ZIP, the type _clean_zips gives the US ZIPs, so both parts join as one column.
- `house_number`: Return the house number a street starts with (6620 of 6620 N 24TH ST), or "" when it has none. / a
  number filed alone is a house whose street was left out
- `street_reading`: Read a street so that two spellings of one street at one house read the same. 6620 24TH ST N and
  6620 N 24TH ST, 7904 SEVEN MILE LN and 7904 7 MILE LANE, 230 W78 ST and 230 W 78TH ST. The house number is the first
  word, read without punctuation (35-11 and 3511), and stays apart from the street name: 200 E 83RD ST and 2008 E 3RD ST
  are two houses, and so are 533 48TH AVE and 5 33 48TH AVE. A letter written after the number is read as the street's
  first word, so 25A HANOVER RD and 25 A HANOVER RD read the same. The street words are read without spaces or
  punctuation, each street type in full: 2108 SAWMILL CT and 2108 SAW MILL CT (a short type glued to a word, 2425 LST
  NW, stays apart). The directions are kept, only their place is set aside: E and W, or a direction filed in one
  spelling only, still read as two streets; NW and N W read the same. with_type=False leaves out a common street type
  ending the street (103 STANTON and 103 STANTON AVE). / Each type word in full, so that a word glued to it reads the
  same: SAW MILL CT and SAWMILL CT.
- `unit_core`: Return the bare id of a unit; a floor or a building keeps its kind.
- `align_donor_addresses`: Give each donor's filings of one house one spelling (the steps of this module's docstring).
- `_take_most_filed`: Filings sharing a key take the spelling filed most among them, the longer at a tie; a blank cell
  takes it too. A spelling of a preferred filing (a city USPS gives the ZIP) comes before any other, however often
  filed. / 866 E 8TH ST over 866 E8TH ST: a letter glued to the number after it, however often it is filed / At a tie in
  count the longer spelling wins (NEWTON CENTER over NEWTON), then the first in alphabetical order, / so the result does
  not depend on the row order.
- line 70: The ending of a number written as an ordinal, by its last two digits (11TH), else its last digit (21ST).
- line 77: A unit word typed before the street: UNIT 8606 7485 VICTORY LANE.
- line 85: Placeholders written in the street box: a box that holds no answer (N/A, NONE), or HOME.
- line 88: A number after one of these road types is the road (HIGHWAY 101), not a unit.
- line 92: Words that start a street's name but that the parser reads as a street type before it: BEACH 137TH ST
- line 94: PO BOX 12, P 0 BOX 12, POB 12: the box and its number.
- line 96: C/O, ATTN: a line or the rest of a line that names who receives the mail, not where.
- `_build_street`: CENTRAL EXPRESSWAY / 750 SOUTH ST: a direction alone before the type is the street's name / 9 W 57 ST
- `_drop_type_typed_twice`: 320 W 31 ST STREET: a street type typed twice is written once; 8 8 MILE RD and BORA BORA
  keep both words.
- `_build_unit`: 5TH FLOOR / PMB #333 is PMB 333 / APT 10 F is APT 10F
- `_strip_line_extras`: C/O JFI 410 PARK AVENUE; C/O MICHAEL MADDIN 3257 PARKLAND, the street cut after one word /
  13764RIVOLI / the unit typed first / 100 POND ST C/O IRVING KEMPNER
- `_find_street_end`: Where the street words end; HIGHWAY 101 (a road number) and RICHMOND D (a cut-off type) stay
  street.
- `_is_unit_with_id`: FL 4 and STE 2 are a unit, in Florida and in Sterling too; the state with the first digits of its
  ZIP (FL 334) / is the place.
- `_repeats_the_place`: The city, state and ZIP again, often cut by the field: BALT MD, NEW, # LA, ANTA GA3034, FL USA,
  LOUI MO / (SAINT LOUIS), CINC OH (CINCINNATI, a USPS name of the ZIP), FL BOCARA (BOCA RATON).
- `_drop_place_after_street`: 22649 SHAKER BLVD BEACHWOOD OH 441: the place typed after the street. A part of the city,
  the rest cut by the / field, after a street type: 490 HOLIDAY DRIVE, HALLANDALE BEAC. One word of it counts only when
  a comma or a / period sets it off, since it can be the street's own (55 CENTRAL PARK WEST in WEST NEW YORK).
- `_read_unnamed_second_line`: A second line the parser cannot name: NUM 303 is a unit, a designator alone or a line
  naming who receives / the mail (C/O, ATTN) is nothing, the rest stays as filed (PH, BOX 346).
- `_spell_out_city`: ST LOUIS and FT WORTH in full; a last word with no vowel is a USPS short form (MOUNTAIN BRK,
  MAYFIELD HTS).
- `_is_shortening`: The word counts are compared on the next line, so the two sides may differ here. / NEWTON is no
  short form of NEWTONVILLE
- `_find_full_zip_names`: USPS lists its own short forms too (PARADISE VLY, SLC): only the full names are answers
- `_clean_zips`: ZIPs below 00501 are unassigned typos.
- line 559: The common street types: a street filed without one of these is the same street filed with it.
- line 563: Longest first, so that NE83 reads NE and 83, not N and E83.
- line 565: SEVEN MILE and 7 MILE, FIFTH AVE and 5TH AVE, SAINT JAMES and ST JAMES.
- line 573: Unit designators: APT, UNIT and #. A floor or building is not a unit (FL 3).
- `_read_street_word`: W78 is W 78, E8TH is E 8TH / 78TH and 78 / CIRCLE and CIR
- `_house_key`: The place (donor and ZIP, or donor and city) and the street of each filing, read by street_reading when
  it / has a house number (PO BOX 940 as filed); empty where the place or the street is missing, or the number was /
  filed alone.
- `_settle_zip_by_city`: BEVERLY HILLS 90310 once beside 90210 29 times: 90310 is no ZIP of the city. Two ZIPs of the
  city stay. The / state comes with the ZIP: AVENTURA, NJ 07094 once beside AVENTURA, FL 33160.
- `_align_streets`: 103 STANTON takes the type of the same donor's 103 STANTON AVE; beside AVE and ST it stays as filed.
  / A house number filed alone (2655) takes the donor's one street at that number in that ZIP.
- `_the_one_value`: For each row, the value its key has among the rows of among when it has exactly one; else NaN.
- `_count_of`: The number of filings of each row's (key, value) in counts, 0 where there are none.

### fec/clean/names.py

The module:

```text
A contributor's name and type, each read once (read_names).

In order:
    1. _tidy_filed_names     the filed name without backticks, semicolons, stray dots and double commas
    2. _filed_types          the type the name and the employer show; the FEC's own code wins over it
    3. read_name             a person's name from its three boxes; a committee's name loses its tail and periods
    4. the reviewed rows     a name_fix or entity_type row of identity_rules.csv, by filing or by the name as it
                             now reads: its name and its type win over the filed ones
    5. _business_names       an organisation's reviewed company name, a committee's name without a legal form
```

- `NameRule`: A reviewed name of identity_rules.csv: the name a filing is given, and its type ('' when none). A reviewed
  type is ORGANIZATION or COMMITTEE/PAC: a name filed as a person's (BANK, FIRST CENTRAL) or a fund the committee words
  make a committee (MANZANITA ACTION FUND) can be an organisation.
- `build_name_rules`: Read the name_fix and entity_type rows of identity_rules.csv: by filing (sub_id) and by the name
  as it reads. A row names one filing by sub_id or a name by name_a, not both; one name has one row. An entity_type row
  keeps the name.
- `read_names`: Write each filing's name, its two name boxes, its entity type and, for a non-person, its category. A
  reviewed type names an organisation or a committee: it has no employer or occupation. / A person's corrected LAST,
  FIRST also fills the two name boxes.
- `is_committee_name`: Tell whether a name holds a committee word, a word ending in PAC, or a campaign phrase.
- `_company_evidence`: Return, for each name, whether it is certainly a company and whether it may be one. Certain: a
  legal form (LLC, never CO or PA, which a person's name can hold), a reviewed company name, a name a person files as
  their employer, or an organisation word after a proper name (KAHAN TRUST, DAVID). May be: an organisation word
  anywhere (TRUST, MARK names a person when the filer says so).
- `_filed_types`: Return each filing's type: the FEC's code given to its name, else the committee phrase and company
  evidence. The filer's flag says a person when the name boxes are filled; a name written LAST, FIRST is a person unless
  the company evidence is certain: a surname can be BANK.
- `read_name`: (contributor_name, first, last) of a person, from the three filed boxes, the name written LAST, FIRST. /
  W.DAVID becomes W. DAVID / JOHN SMITH in both boxes / More given names in the filed name than in the first-name box:
  HARRIS, S. WOLF. / One form for every person's name: no period, in the name and in its two boxes alike (PHILIP H. and
  / PHILIP H are one spelling). A period carries no information, and a later step must not put it back.
- `_business_names`: Give organisations their reviewed name and committees a name without a legal form. / A documented
  company alias can also fix committee names.
- line 28: Words that mark an organisation when a proper name stands beside them (KAHAN TRUST).
- line 30: A campaign before the comma or an office after it: TENNEY FOR CONGRESS, CLAUDIA REP.
- line 36: The words after a comma that end a committee name: TEAM HAGERTY, BILL SEN.
- line 40: IV and V end a surname only when its box has a comma: SMITH, IV.
- line 42: An initial or a title before a period in a committee name: J. SMITH, DR. JONES.
- line 44: A first-name box that holds only a title or a credential: MRS, MD.
- `_tidy_filed_names`: The first-name and surname boxes need no step of their own: read_name drops the same characters
  from them. / Remove dots after the comma, keeping dotted tails like "N.A.". / trailing dash ("LEVY, ALLAN -") would
  leak into first_name / Separate "W.DAVID" while keeping abbreviations like "N.A.".
- `_read_surname_and_given_name`: LAST, MD, FIRST: a credential between the surname and the given name. / An empty
  surname box: the surname is the part before the comma.
- `_drop_titles`: A title before the given name: DR, MRS. One word always stays.
- `_drop_endings`: A generation or a credential after the surname: JR, III, MD. One word always stays. / IV and V count
  only when the surname box has a comma: SMITH, IV.
- `_without_periods`: The space a period leaves before the comma goes too, so that reading the result again changes
  nothing.
- `_committee_name`: TEAM HAGERTY, BILL SEN. is TEAM HAGERTY; J. SMITH is J SMITH.

### fec/clean/pipeline.py

The module:

```text
Clean the raw FEC filings, match donors, check and save the cleaned CSV.

Run: python clean.py

Steps, in the order clean and main run them:
    1. read_pipeline_csv         data/raw/contributions.csv; read_rules reads data/rules once
    2. _read_filings             drop a repeated sub_id; read the dates, the FEC's person flag and the generation
    3. apply_filing_corrections  the reviewed work boxes of single filings, written on the filed cells
    4. read_names                each name and entity type: a reviewed row, else the FEC's code, else the name
    5. clean_addresses           USPS standard form and the reviewed address rules, each filing alone
    6. recipient_committee       committee names; only the cleaned and working columns stay
    7. read_work                 company, occupation, category and work status, from the filing's own two boxes
    8. identify_donors           one donor key per person, joined on proof (fec/match)
    9. _align_donors             one name, the donor's own company rows, one spelling of each house per donor
   10. resolve_employers         each filing's employer status, and the previous employer of a retired filing
   11. run_quality_gates         then data/output/contributions_cleaned.csv
   12. _save_donor_keys          data/cache/donor_keys.csv, so keys stay stable next month
   13. write_reports             new occupations (of the rosters too), employer spellings, identity proposals

The quality gates (run_quality_gates) are the checks the cleaned data must pass before it is saved or loaded; each
returns the filings that break it. clean.py runs them before it writes the cleaned file, loader.py the same list
before it touches the database. Each holds what a new filing, a reviewed row or a reference table can break: a step
that sets a value by construction is not checked again. A check needing a column the file does not hold fails.

The reports (write_reports) are what is still to be read by a person: new_occupations.csv (occupations with no
category yet, of the rosters too), employer_spellings.csv (company names that may be one company) and
identity_proposals.csv (donors that may be one person, not joined: fec/match/proof.py).
```

- `clean`: Return the matched filings, with the working columns the reports read, and the cleaned output.
- `_align_donors`: Give each donor one name, their own company rows and one spelling of each house; no step changes a
  key. / A held filing stands alone here.
- `main`: Read the raw filings, clean them, run the checks and save the cleaned CSV.
- `rule_rows_naming_no_filing`: Return the place of each rule row whose sub_id (a column of RULE_SUB_ID_COLUMNS) names
  none of these filings.
- `run_quality_gates`: Run every check: {'passed', 'rows', 'checks': {what must hold: filings that break it}, 'issues'}.
  Last, every sub_id a row of rules_dir names must be a filing: a row whose filing the FEC replaced or dropped stops the
  run with its file and line.
- `write_reports`: Write each report and say how many rows wait in it; matched holds the working columns of the matcher.
- `new_occupations`: List the occupations no row of occupations.csv gives a category, most money first, with their
  filings. The filings and the roster people the filings do not know (new_donor_rows), whose job the loader loads like a
  filing's.
- `employer_spellings`: List pairs of employer names that may be one company, one row per pair; a reviewed row decides.
  Code cannot tell whether COMPASS and COMPASS INC are one company: "spelling" joins them, "apart" says a person read
  them as two (for every donor, or with anchor_sub_id for that donor only) and takes them off this list. / Names apart
  only by THE or a legal form, whoever files them. / One donor's two names: a slip, a shorter name, a second name after
  a separator, initials.
- line 87: Read while cleaning and matching, never written: the FEC's own entity type and the generation of the filed
  name.
- line 89: What only a person has: a committee or an organisation leaves them empty.
- `_read_filings`: Foreign and unknown states do not invalidate contributions. / The FEC's own flag, written True or
  False by pull.py.
- `_save_donor_keys`: Only a matched filing (an individual who is not held) has a matched key: the next run reads no
  other.
- `_find_not_an_employer`: A company row of employer_rules.csv, or a status text no row of occupations.csv reads, can
  name a status.
- line 326: The FEC's employer field holds 38 characters: a filed text that long may be cut.
- `_pair_row`: own: the names as the donor (or, with no donor, everyone) files them; everyone: how many donors file
  each.

### fec/clean/work.py

The module:

```text
A filing's employer, occupation, category and status from its own two boxes; then employer status by donor.

Each box text is tidied (capitals, entities, spaces, end punctuation), then looked up:
    employer_rules.csv      a row names the text as a company, under its reviewed name: in the employer box any row
                            joining names (a donor's own row too), in the occupation box a "rename" row
    occupations.csv         the text as a job (its wording and category), a status it states, or nothing
    status_word             a status filed with a slip (RETIERD, SE;F EMPLOYED, SELF-EMPLO); a different word for
                            the same thing (MYSELF, JOBLESS) is a row of occupations.csv (status column)
A text with none of these is a company in the employer box and a job, as filed, in the occupation box, unless it
has one or two characters, no letter or an email address (it names nothing) or is the filer's own name (the filer
is self-employed). A text with no row of occupations.csv has no category and is listed in new_occupations.csv for a
person (or categorize.py) to give it a row.

The filing's work status is the first its boxes state of: retired, not employed, self-employed. Its company is the
employer box's, else the occupation box's; its occupation is the occupation box's job, else the employer box's,
else the status the occupation box states. An empty occupation takes the category of the status, else NO
OCCUPATION. Nothing in read_work reads another filing.

Company names: the reviewed rules file decides; code tidies punctuation and lists what a person should read. A
donor's own company rows apply once donors are known (apply_donor_company_rows).

read_work leaves in contributor_employer the company each filing names, whatever its status, so that matching
reads it as proof. Once donors are known, resolve_employers writes the status and moves the company where it
belongs: a working filing keeps it, a retired filing names it as its previous employer, a filing of a donor with no
work names none. Every retired filing of a person takes, in this order:
1. the reviewed answer for the donor (the previous_employer of a row of data/rules/filing_corrections.csv, read from
   their filings to other committees), on all the donor's retired filings; [CLEAR] means none;
2. the company the retired filing itself names (RETIRED FROM ACME, or ACME beside RETIRED);
3. else the company named by the donor's most recent earlier filing, working or retired. Earlier means before this
   filing in the order (contribution_receipt_date, sub_id), so a tie on the date is settled the same way on every run.
A filing's value never depends on a later filing. A donor whose identity is not confirmed keeps only what their own
filing names.
```

- `status_word`: Return the status a text means: one slip away (two for long words) or a start of SELF-EMPLOYED.
- `build_occupations`: Read the rows of occupations.csv; stop on a wording that reads on, or on one job with two
  categories. So a text is read once: the wording a row gives is final, and every row showing one wording gives one
  category.
- `company_spelling_key`: Return the name without a leading THE and a closing legal form; spellings sharing it may be
  one company.
- `_tidy_employer_name`: Tidy punctuation only: & becomes AND, commas become spaces, plain dots go; the words stay. / A
  reviewed name keeps a glued & as the reviewer wrote it (S&P GLOBAL); a filed name never does.
- `_read_name_rules`: Read variant -> canonical rules; a "spelling" row joins spellings but, unlike "rename", proves no
  company. A row with anchor_sub_id holds only for the donor of that filing, in all of that donor's filings. An "apart"
  row joins nothing and is read by _read_names_kept_apart.
- `_read_names_kept_apart`: Read the "apart" rows: two names a person read and found not to be one company. A row with
  no anchor_sub_id holds for every donor; a row with one holds for the donor of that filing only (WELLS FARGO and WELLS
  FARGO ADVISORS: a unit for one donor, while another donor's row joins them).
- `build_company_names`: Read the rows of employer_rules.csv (fec.rules.read_rule_rows); stop on two rows that
  contradict each other. / Resolve explicit chains; a spelling cannot acquire two meanings globally.
- `documented_employer_name`: Return the reviewed name for a company spelling, or None if the rules do not list it.
- `names_kept_apart_for_donors`: Return (donor, pair) for each "apart" row that holds for one donor only.
- `reviewed_employer_name`: Return the reviewed spelling of an employer name for every donor, else the name with its
  punctuation tidied.
- `apply_donor_company_rows`: Apply the reviewed company rows of one donor (anchor_sub_id), once donors are known. A row
  names the company a donor's filings mean by a text: the company read_work found, or, when it found none, the text of
  the employer box (SCULPTOR, NM: a word or two letters that name no company for anyone else).
- `_differ_by_short_words`: Tell whether two names have the same words but for words written short in one (ROBICO MGMT,
  MANAGEMENT).
- `_is_slip`: Tell whether two company names are a typing slip apart: the spacing, or one letter (two in a long name). /
  A number is never a slip: STORE 12 and STORE 13 are two stores. / Measured on the filings of 2026-11-29: 58 pairs of
  one donor at these lengths, each read, each one company.
- `_what_parts`: Return what parts two company names of one donor. "legal form", "slip", "shorter name" (one name starts
  with every word of the other), "second name after a separator" (ACME / BETA beside ACME: two organisations named
  together), "initials" (BMA beside BRAMAN MANAGEMENT ASSOCIATION), "short word" (ROBICO MGMT beside ROBICO MANAGEMENT),
  or nothing. An apostrophe is no difference here (EDDIES, EDDIE'S OF ROLAND PARK).
- `own_spelling_pairs`: Find two employer names of one confirmed donor that may be one company and that no reviewed row
  settles. Each pair is (donor, name, other name, what parts them): "legal form" when only THE or a legal form does,
  "slip" when a typing slip does, "shorter name" when one name starts with all the words of the other. Code joins none
  of them: the same text can be one firm written short, a unit of it, a firm renamed, or another firm
  (docs/decisions.md, 2026-12-14). A reviewed row decides.
- `employer_status`: Return retired, not_employed or self_employed as the boxes state it, else active with a company or
  missing.
- `employer_statuses`: Return the employer status of every filing; a committee and an organisation are named for their
  type.
- `WorkRules`: What the reviewed rules say about a work text: employer_rules.csv and occupations.csv.
- `BoxReading`: What one box text names: a company, a job (the wording shown), a status, the job's category.
- `tidy_box_text`: Return a box text in capitals, entities written out, single spaces, no end punctuation; '' for no
  answer. Digits after a word are keying noise in an occupation (OWNER3, DENTIST 3779), part of a name in an employer
  (ROC360).
- `read_box`: Read one tidied box text by lookup; employer says which box it was filed in, filer is (first, last name).
  / One or two characters, no letter or an email address name nothing, unless a rename row says otherwise (HP). / A text
  a company row names is a job only when its row gives the wording (PRESIDENT, ACME INC). / The status the row states:
  its status, else a wording or a category that is one (SELF-EMPLOYED).
- `_status_of`: Return the first status of: RETIRED, a status of no work (as NOT EMPLOYED), SELF-EMPLOYED.
- `read_filing_work`: (company, occupation, category, status) of one filing from its two tidied boxes; filer is (first,
  last).
- `read_work`: Set the company, occupation, category and work status of every person from the boxes of their filing.
  contributor_employer holds the company the filing names, whatever its status, so that matching reads it as proof;
  _work_status holds the status; _employer_text keeps the employer box for a donor's reviewed company rows.
  reviewed_categories is the category a row of filing_corrections.csv gives a filing, by sub_id.
- `_company_named_earlier`: Return, for each filing, the company named by the same donor's most recent earlier filing,
  or ''. / The last company named up to and including each filing, then moved one filing down, / so that each filing
  sees only the filings before it.
- `previous_employers`: Return the previous employer on each retired filing of a person, as of that filing. / The
  company each filing names that counts for later ones: a working or a retired filing's. / A donor whose identity is not
  confirmed keeps only what their own filing names.
- `resolve_employers`: Set each filing's employer status, the previous employer of each retired filing, and the current
  employer. reviewed_rows are the rows of filing_corrections.csv that give a previous employer.
- line 62: status word -> its letters alone; on a tie the earlier status wins
- line 94: The wording shown for a text that reads otherwise (ATTY is ATTORNEY); '' when the text names no job.
- line 146: An & that is not glued between two letters or digits: the one in "A & B", not the one in S&P.
- line 148: A dot that does not start a web ending: the ones in "L.L.C.", not the one in AMAZON.COM.
- `_check_names_kept_apart`: One row says the two are one company and another says they are not: a person must settle
  it.
- line 243: (anchor sub_id, spelling, reviewed name): a row that holds for the donor of that filing only.
- line 245: Two names a person read and found not to be one company: for every donor, and for the donor of one filing.
- line 248: The texts a "rename" row for every donor writes or reads, as employer_rule_key writes them: each names a
  company wherever it is filed.
- line 251: The texts any row joining names writes or reads, for every donor or for one: filed as an employer, each is
  the name of a company to someone, so it is read as one there.
- `_anchor_donors`: Resolve evidence to its current donor; never match by company.
- `_check_donor_rules`: A row for one donor may not join what is kept apart, nor lead to another row of that donor.
- line 361: What starts a second organisation written after the first one in one box.
- line 363: A company word written short and a word it can stand for (ENT is ENTERTAINMENT or ENTERPRISES): read only to
  find a pair for the report, word by word; no name is written out.
- line 444: The work status read_work took from the boxes, and the employer_status it gives.
- line 463: A box that holds no answer at all (N/A, NONE, INFORMATION REQUESTED).
- line 465: RETIRED, SELF-EMPLOYED and the statuses of a filer with no work (NOT EMPLOYED, HOMEMAKER, STUDENT).
- `_names_the_filer`: The filer's own name, without a legal form: MICHAEL KOSS, not ROBERT C GILBERT PA.
- `_reviewed_previous_employers`: The text the donor filed elsewhere, read as an employer box is.

### fec/common.py

The module:

```text
Shared by every stage: the log, settings and paths, files, text helpers, the vocabulary, columns and places.
```

- `setup_logging`: Send every message, as written, to the console; set up once. / force UTF-8 on Windows: cp1256/cp1252
  can't encode some log characters
- `read_rows`: Read a CSV file into a list of row dicts; a byte-order mark left by Excel is ignored.
- `read_pipeline_csv`: Read a pipeline CSV, keeping ID leading zeros and surnames like NULL and NA.
- `write_csv_atomic`: Write CSV, without the row numbers, to a temporary file, then replace the target.
- `name_words_without_initials`: Word set of a personal name, ignoring order, punctuation and initials.
- `_rows_by_list`: Every row of words.csv, grouped by list in file order, read once.
- `word_rows`: Return the rows of one named list, in file order; a name the file lacks is an error.
- `word_map`: Map each word of one named list to what it means, in file order; a word written twice stops the run.
- `check_input`: Stop when a column the stage reads is missing: the file was written by an older stage.
- `is_abroad`: Mark the filings whose state is the FEC's code for abroad.
- `address_keys`: Return the key the geocode cache uses for each filing: street|city|state|zip.
- `distance_km`: Return the distance in km between two (latitude, longitude) points on the Earth (the haversine
  formula).
- `load_env`: don't override existing env vars
- line 105: Built-in spellings and the one vocabulary file; reviewed decisions stay in data/rules.
- line 111: Raw FEC data, kept the same as the FEC by pull.py. The second file lists the filings the FEC replaced (an
  amended report) or withdrew, and when.
- line 118: Reference files, added to by hand: the committee list and the company offices.
- line 124: Reviewed decisions, every row with its source: the five files of data/rules, read by fec/rules.py.
  categorize.py adds rows to the occupation table.
- line 128: Kept between runs: map points already looked up, and each matched filing's donor key so keys stay stable.
- line 132: Reports written for a person to read, each by one command: clean.py, categorize.py, geocode.py, changes.py.
- line 142: A reviewed cell that empties the value it names, in every file of data/rules.
- line 280: The legal forms of a company name (LLC, INC, LLP), longest first, so PLLC is read before LLC and APC before
  PC.
- line 282: A form that is also a word (CO, PA) proves no company when it stands inside a person's name.
- line 284: The form at the end of a name, as it may be written: LLC, L.L.C., "ACME, INC.". CO stays on the name: a name
  the FEC cut short often ends in CO (CHAMBER OF CO), and CO is also Colorado.
- line 290: The columns of data/rules that name a filing by its sub_id. pull.py moves them to the filing the FEC
  re-issues, and the quality checks stop on one that names no filing.
- line 321: The five boxes of a filed address, in the order standard_address takes and returns them.
- line 332: What the loader reads: the file after the last stage, where geocode.py writes the map point before the work
  status.
- line 368: One table for the states: the database loads its code and name columns, the checks here read the rest.
- line 375: The FEC's state code for an address abroad: every foreign filing ends with it, and nothing else does.

### fec/database/display_names.py

The module:

```text
Store names as people read them: HAIM SABAN is stored as Haim Saban, 251 H ST NW as 251 H St NW.

The FEC files names in capitals. Cleaning, matching and loading keep working on those capitals; the last load
step rewrites donor names, streets, cities, company names, jobs and job categories in the database, so the
website and the chatbot show them as they are. Only the capitals change: a job stays the words the donor filed.
```

- `case_stored_text`: Rewrite stored names, places and work in normal capitals, once every row is linked.
- `cased_name`: Write a stored name, place or job in normal capitals; an empty value stays as it is. / Each part around
  a hyphen or slash is cased on its own: Smith-Jones, N/A.
- `_name_word`: One word with its commas and brackets: (VP), CEO, and VP, keep their capitals.
- `_cased_word`: One word of a name: listed acronyms kept (name_acronyms), ActBlue, McDonald, O'Brien, 31st, 4B.

### fec/database/pipeline.py

The module:

```text
Load the cleaned FEC data into PostgreSQL in one transaction.

Run: python loader.py --reset

Steps, in order (main -> _reload_tables), all in one transaction:
    1. read_load_input (before the database is touched), check_reader_role, verify_extensions
    2. reset_schema, create_schema (schema.sql), load_lookups (occupation categories, committees)
    3. load_donors, load_addresses, load_employers (with their primary office), load_donor_links, load_contributions
    4. load_reference_tables, load_roster_tables
    5. case_stored_text, refresh_donor_profiles, grant_read_access

The roster people the filings do not know are added to the filings as rows without a contribution
(new_donor_rows), so step 3 loads their donors, addresses and jobs too; a roster person who files is that donor,
and adds only an image, committees and a card (step 4). Every row goes in through insert_rows (tables.py).
```

- `verify_extensions`: Require the extensions the schema uses; only a superuser can add them.
- `reset_schema`: Drop every public table and view, after checking the loader owns them all.
- `grant_read_access`: Leave the reader login with SELECT on every table and view, and nothing else.
- `read_load_input`: Read and check the cleaned filings and the company offices, under the reviewed company names. The
  filings pass the quality gates of clean.py; only the offices of companies in this data are checked.
- `main`: Entry point: reset and reload the database from the cleaned CSV. / One transaction from the drop to the
  grants: `with conn` commits at the end, and rolls back on a failure, / which keeps the old database.
- line 59: pg_trgm for name search; cube and earthdistance for map radius queries.

### fec/database/rosters.py

The module:

```text
The leader and key-accomplice rosters, read once for clean.py's report and for the loader.

A roster person the filings know is that donor: the roster adds their image, committees and card text only. A
person the filings do not know becomes a donor of their own, read as a row shaped like a filing, so that the donor,
address and employment loaders treat them like a filing without a contribution. Their employer and occupation are
read like a filing's: the reviewed company name, the category of the occupation, the work status of the two.
```

- `read_rosters`: Return the people of both rosters, each under their donor key. filed_keys are the donor keys of the
  cleaned filings. A roster person who files is named by their donor's key, which the key cache keeps from one run to
  the next; one who does not file has a key of their own.
- `new_donor_rows`: Return one row shaped like a filing for each roster person the filings do not know: the first
  roster's. / leaders.csv has no name columns; its names are written LAST, FIRST. / Read like a filing: the two boxes
  alone. / The roster's address in the standard form of the filings (777 THIRD AVE is 777 3RD AVE): one address row
  each. / A coordinate that is not a number stops the load, so that a typing slip is seen.
- line 17: Roster file and the prefix of its name, address and job columns.

### fec/database/tables.py

The module:

```text
Fill the tables: every row goes in through insert_rows, in the order pipeline.py calls the loaders.

Each loader of the filing tables adds the IDs it created to df as a new column, which the next one reads.
The filings come as clean.py decided them: a company only on a working filing, a previous one only on a retired one.
Company offices: each company's primary office, when it is publishable, under the company's reviewed name.
```

- `offices_under_reviewed_names`: Put each office under its company's reviewed name, so a rule that joins two spellings
  joins their offices. A row that comes from a joined spelling is dropped when it has no address or repeats one the
  company has, and its primary mark gives way to the company's own primary office. / The company's own rows first, in
  file order; then the rows of its other spellings.
- `check_employer_locations`: Stop on a company with no or two primary offices, or an office of unknown trust.
- `publishable_offices`: Return the primary office of each company, when it is publishable, in the standard form of the
  filings. The office's street is read like a filed one: the unit goes to the second street line (848 BRICKELL AVE PH1
  is 848 BRICKELL AVE, # PH1), so an office at a donor's address is that address. / A town alone is a location; a row
  with neither street nor town is not.
- `missing_as_none`: Return the frame with Python values, None where a value is missing.
- `to_rows`: Return the frame's rows as tuples, None where a value is missing.
- `row_keys`: Return each row as insert_rows keys it: a tuple, or one value alone when the frame has one column.
- `insert_rows`: Insert the frame into table, its columns named as the table's. With returning, the ID column, return
  each new ID by the row's values in the key columns (all by default).
- `load_lookups`: Load the occupation categories and the committees, add their IDs to df and return committee IDs by
  short name. / committees.csv has the columns of the committees table. / A committee with no short name receives no
  filing and no roster names it.
- `load_donors`: Load each donor as named on their latest filing (the higher sub_id on one day); return the IDs by donor
  key. / A committee or organization has only a full name; it is stored as the last name.
- `employer_names`: Return the companies the filings name: current employers, and the previous ones of retired filings.
- `load_addresses`: Load each donor and office address once, add address_id to df and return the IDs by address. / An
  address keeps the first coordinates found for it: a filing's, then a company office's, then a roster's.
- `load_employers`: Load the companies with their primary office and add employer_id and previous_employer_id to df.
- `load_donor_links`: Load each donor's addresses and distinct employments; add donor_address_id and donor_employment_id
  to df. / Committees and organizations have no employment.
- `load_contributions`: Load every filing with the IDs of its donor, committee, donor address and employment.
- `load_reference_tables`: Load the state and ZIP reference CSV files, then the state of each ZIP area. / The state of a
  ZIP area is the state of its county: a county FIPS code starts with its state's.
- `load_roster_tables`: Load the images, the leaders with their committees, and the key accomplices' cards. The people
  are read by fec/database/rosters.py; those the filings do not know were loaded as donors first. / A leader's
  committees are written as {AIPAC,DMFI}; blank for a leader of no committee. / A person on both rosters keeps the image
  of the roster loaded last. / A display order that is not a number stops the load.
- line 17: How far a company address is proven; only the first two are published.
- line 90: The address columns of the addresses table, in the order of ADDRESS_COLUMNS.
- line 93: Filing column and the donor_employments column it fills; together they are the table's UNIQUE key.

### fec/geocode.py

The module:

```text
Find map points for the cleaned addresses: the cache first, the Census batch, then OpenStreetMap one by one.

Run: python geocode.py
     python geocode.py --cache-only   asks no map service: an address the cache lacks stays without a point
                                      (the check on GitHub runs this way)

Steps, in order (main):
    1. read_pipeline_csv       data/output/contributions_cleaned.csv
    2. read_geocode_cache      data/cache/geocode_cache.json: the answer of every earlier lookup, by address
    3. geocode_addresses       check new addresses with the Census batch (check_with_census), then look up in
                               OpenStreetMap what it did not place (nominatim), and save the cache; with
                               --cache-only, only count them
    4. apply_coordinates       latitude and longitude from the cache, when accepted_coordinates accepts the point;
                               a filing abroad (state ZZ) stays empty
    5. write_address_review    data/reports/address_review.csv: the addresses no map found (no_map), and one
                               donor's house number filed under two places that the pass by donor
                               (fec/clean/addresses.py) did not join (two_streets: a slip, E and
                               W, a number split by a space, a move, one street under two ZIPs), with the distance
                               of their points. A decision is a row of data/rules/address_rules.csv: a fix, or a
                               left_as_filed row, which takes the address (no other_street) or the house pair
                               (other_street, and other_zip when the ZIPs differ, for the donor of anchor_sub_id)
                               off the list
    6. write_csv_atomic        save the CSV with the coordinates, once the columns clean.py wrote are found
                               as they were read (_clean_columns_as_text)

The two map services: the Census batch checks many addresses at once, Nominatim (OpenStreetMap) one at a time. Each
has one reader of its answer, which keeps a point only at the same house number in the same state and ZIP.
```

- `nominatim`: Look up a US address in OpenStreetMap; a territory is also asked under its own country code.
- `census_batch`: Check up to CENSUS_BATCH_SIZE addresses ("street|city|state|zip") in one Census batch request. Each
  answer says whether the Census found the address exactly (Exact), only after a correction (Non_Exact, with the address
  it found), more than once (Tie) or not at all (No_Match), and its point when it found it.
- `read_geocode_cache`: Read the cache of every earlier lookup by address "street|city|state|zip", or empty on a first
  run. An entry holds a point (lat, lng, country) and its source, the service or person that placed it; the Census batch
  check (census_check, and census_address when the Census corrected the address); and lookup_status, how the last lookup
  one by one ended (found, not_found, transient_fail). An entry without a point has no source.
- `can_have_point`: Return whether the address of a cache key (street|city|state|zip) is a US street a map can place.
  Not an empty street, a PO box, a street starting with punctuation (#10 MAIN ST) or a house number alone (2655), which
  names no street: a lookup would return some other street's house with that number. An address abroad gets no map
  point.
- `accepted_coordinates`: Return the (lat, lng) of a cache entry, or None when the address or the point fails a check.
  The point must come from a source that places the street address itself, and lie in the US (or the territory) within
  one degree of the state's bounding box.
- `check_with_census`: Check with the Census batch every address the cache holds no Census check for. The answer is kept
  in the cache entry (census_check, and census_address when the Census corrected the address). An address with no
  accepted point yet, one an earlier lookup did not find included, takes the Census point; a point an earlier lookup
  found is kept.
- `geocode_addresses`: Check new addresses with the Census batch, then look up in OpenStreetMap what it did not place.
  The cache is saved as the lookups go. With cache_only, nothing is asked and the cache is not written: the addresses a
  lookup would ask about are only counted.
- `apply_coordinates`: Set latitude and longitude from the accepted cache entries; a filing abroad (state ZZ) stays
  empty.
- `write_address_review`: Write the addresses no map found and the houses one donor files under two places, for a person
  to read.
- `main`: Read the cleaned data, geocode the addresses not yet in the cache and save. / The coordinates go before
  employer_status, in the order the loader reads.
- line 75: The batch form takes at most 10,000 addresses a file
  (https://geocoding.geo.census.gov/geocoder/locations/addressbatch?form); a file of 10,000 can take longer than the
  server keeps the request open, so the addresses go 2,000 at a time.
- line 84: Nominatim answers of these kinds are an area or a road, not the address itself.
- line 87: Without a house number, an answer of these kinds is the place itself: a building, a shop, an office.
- `_seconds_between_nominatim_requests`: The public server asks for slow use; one's own server (NOMINATIM_URL) may go
  faster, never under a second.
- `_request`: A busy service (429, 5xx) or a broken connection is asked again twice; any other refusal stops at once.
- `_is_same_house`: The answer's house number, state and ZIP against the address asked; a part the answer lacks is not
  checked.
- `_read_census_batch_row`: A row: id, address sent, Match / No_Match / Tie, Exact / Non_Exact, address matched,
  "lng,lat", ...
- line 217: Cache sources that place a point at the street address itself.
- line 221: The Census answers for an address it did not find exactly where it was filed.
- `_needs_lookup`: An address no lookup found is not asked again; one the services could not answer is.
- `_look_up_and_record`: A point an earlier run stored is kept when this lookup finds none.
- `_record_census_check`: Only an address the Census corrected keeps what the Census found, for the review list.
- `_addresses_no_map_found`: An address OpenStreetMap or Google placed at its house number exists, even when the Census
  writes it another / way (2165 MAYA PALM DR E for 2165 E MAYA PALM DR) or does not know it.
- `_one_house_number`: Two streets filed at one house number: the same first number, or the same digits read across a
  space (10 17 / GREENTREE DR and 1017 GREENTREE DR). Only a listing: nothing is joined by it.
- `_km_apart`: The distance between the map points of two places, or empty when one has none.
- `_houses_under_two_places`: Every two places of one confirmed donor's house number in one state, the place filed most
  first; a pair a / person read and left as filed is not listed.
- `_clean_columns_as_text`: geocode.py adds the coordinates only: the columns clean.py wrote must be written back as
  they were read.

### fec/match/__init__.py

The module:

```text
Matching stage: profiles and proof, the name phases, donor keys, and one name per donor.
```


### fec/match/keys.py

The module:

```text
The reviewed rows of identity_rules.csv about who a donor is, and the keys of the donors matching found.

merge_keys    the donors of two filings (sub_id_a, sub_id_b) are one person; a row whose review_status is proposed
              has not been read by a person: it joins nobody and waits in identity_proposals.csv
separate      two names, optionally at a place (a city, or two ZIP5s), are different people
hold          one filing belongs to no confirmed donor
hold_address  a name at a street and ZIP belongs to no confirmed donor
donor_name    the donor of one filing (anchor_sub_id), who files two forms of their name, is shown under canonical_name

A row about one donor names a filing of theirs, never a donor key: a key is a name the run gives, and a filing
stays the same filing from one run to the next (pull.py moves the anchor when the FEC re-issues it).

Keys: a key per group, the earlier key when the group had one, a key per held group. A held filing (a joint name,
an unproven owner) belongs to no donor: it takes no part in matching and counts toward nobody. The checks after the
keys stop the run when one donor holds a JR and a SR, or a reviewed separate pair.
```

- `IdentityRules`: The reviewed donor identity rules, as build_identity_rules reads them; a test may give its own.
- `build_identity_rules`: Read the rows of identity_rules.csv (fec.rules.read_rule_rows) about who a donor is. / A row
  with two ZIPs names two profiles (one name in one ZIP5); a row without them, every ZIP of each city.
- `filed_places`: Return each filing's (name, city, state, ZIP5), the place a separate row is read against.
- `places_kept_apart`: Tell whether a separate row names a place of each side (filed_places): they are different people.
- `filings_kept_apart`: Tell whether a separate row names a name and place of each side: the two sides are different
  people.
- `separated_places_in`: Return two names and places of these filings that a separate row keeps apart, or None.
- `group_key`: Return the key of a group named by text: its root profile, a committee's name, a held group.
- `held_groups`: Return a hold rule's group per row: by sub_id, else by name, street and ZIP; '' for a filing not held.
- `apply_donor_key`: Write the key of each matched filing; a committee or an organisation hashes its name without dots
  and spaces.
- `keep_earlier_keys`: Give each group the earlier key its filings had (skip: held filings claim none); return earlier
  keys unused. It only names the groups: who is one donor was decided in matching, reviewed merges included. / A new key
  must not land on an earlier key now held by someone else.
- `hold_unproven_filings`: Give each group of held filings (held_groups) a key of its own and the status held, away from
  totals.
- `validate_donors`: Stop when one donor holds two generation suffixes (JR and SR) or a pair a separate row keeps apart.
- line 33: Two names that are different people, and two places that are: (name, city, state, ZIP5 or '' for the city).
- line 36: Two filings whose donors are one person (merge_keys rows): matching joins them before keys are named.
- line 38: The merge_keys rows nobody has read (review_status proposed), each as the row: listed, never applied.
- line 40: A filing -> the one name its donor is shown under (LAST, FIRST) when their filings carry two forms of it.
- line 42: sub_id -> hold group, and (name, street, zip5) -> hold group for later filings too.

### fec/match/names.py

The module:

```text
One name per donor.

The surname is the one the donor files most. A given name is shown in its fullest spelling (MATTHEW over MATT),
slips aside: a rare one-letter slip (ZIPORAH beside 87 ZIPORA), or a spelling that no other donor files and that
only adds stray letters inside one this donor files more often (BASAHEVA beside 29 BASHEVA). MARTIN beside MARTY
is a name, and ELIHU beside ELIE a fuller one. A middle or maiden name the donor
files often is shown on all their filings (JOHN beside JOHN KALB); one filed once or twice waits for a reviewed
donor_name row, which also decides between two forms of a name (JOEL and YOEL). Another given name under the same
donor (a spouse on a joint account) keeps its own.
```

- `_is_slip_of`: Tell whether a given name is a slip of one filed more often, not a name or a fuller spelling of it. / A
  name hardly anyone files: one letter away, or the other name with two letters after it (ALANAN, ALAN).
- `_adds_stray_letters`: Tell whether a spelling is another with letters added inside it, not at its end (BASAHEVA,
  BASHEVA).
- `_fuller_form_filed_often`: Return the one fuller form of a given name that the donor files often: JOHN beside JOHN
  KALB. A fuller form filed once or twice can be a slip or a filing that names a second person, and two fuller forms
  (EILEEN GLASSEE, EILEEN GLASSER) do not say which is right: a reviewed donor_name row decides those. / MARGERY ARCHIE
  beside ARCHIE: the added word is a name this donor also files alone.
- `donor_names`: Return the donor's surname and, for each filing, the given name to show; everywhere counts all donors'
  names. / the surname typed again in the first-name box is no given name
- `name_donors`: Give each donor one surname and each of their given names one spelling, or the reviewed name of a
  donor_name row. reviewed_names: a filing of the donor -> the name (LAST, FIRST), shown on every filing of that donor
  when their filings carry two forms of it (JOEL and YOEL). / Worked out donor by donor in plain lists, then written to
  the frame once.
- line 23: The same count that makes a first name rare in name_donors.
- line 25: One letter before the surname that is part of it: O NEIL, D ANGELO; L only before a vowel or H (L ESPERANCE).
- `_strip_asides`: JOHN.
- `_find_surname_root`: KARNEY GUREN beside GUREN: the same surname when the donor files KARNEY as a given name
- `_group_given_names`: P R beside P RICHARD: initials that a fuller filing spells out are the same name

### fec/match/phases.py

The module:

```text
Give every person one donor key; fec/clean/pipeline.py then aligns each donor's filings.

Steps of identify_donors, in order:
    1. held_groups                  the filings a reviewed rule holds, read once: they are not matched
    2. match_donors                 one name in one ZIP5 is a profile (proof.py); find candidate name pairs,
                                    then join them on proof, strongest first; then the reviewed merges join
                                    the donors of their two filings
    3. apply_donor_key              write the key on every matched filing, committee and organisation;
                                    the pairs left apart go in _unproven_with, for
                                    data/reports/identity_proposals.csv (proof.py)
    4. keep_earlier_keys            reuse last month's keys (data/cache/donor_keys.csv): it names groups only
    5. hold_unproven_filings        filings whose owner is not proven count toward nobody
    6. validate_donors              stop if a JR and a SR, or a reviewed separation, were joined

The five phases that find a candidate pair of profiles:
1. the same normalised name (LAST|FIRST)
2. first-name variants of one surname: nickname, typo, truncation
3. surname variants, sharing a street, or a ZIP5 and an employer
4. other formats of one name: FIRST, LAST or the words reordered, sharing a street or a ZIP5
5. a surname inside a compound surname, on the same street

A candidate pair joins when it shares proof (a shared street, ZIP5 or employer, proof.py) and no guard stops it:
two different middle names, two generation suffixes (JR and SR), or a reviewed separate row. No score sits beside
the proof (2026-12-16): the same name in the same state, however rare, is no proof (the owner, 2026-12-14), and
two profiles that share proof are not kept apart for a common name. A candidate pair filed in one state with no
proof is listed in data/reports/identity_proposals.csv, where a reviewed merge_keys row can join it. The phases
only find pairs; the joins come after, the strongest proof first, so no join depends on the order of the rows or
of the phases. The reviewed merges join the profiles of their two filings last, before the keys are named.
```

- `UnionFind`: Track connected items, and the items of each group, with path compression and union by rank.
- `UnionFind.find`: Return the root of item's group, adding item as its own group if new.
- `UnionFind.union`: Join the groups of item_a and item_b; return False if they were already one group.
- `match_donors`: Match donor profiles (one name in one ZIP5) on proof, then join the reviewed merges. Return each
  filing's donor_key and _profile_id and, on the first filing of a profile, the sub_ids of the first filings of the
  profiles it was left apart from (_unproven_with): the pairs a person should read in identity_proposals.csv. / The
  pairs to read are those left apart once the proof joins are made, and before the reviewed merges. / A row whose filing
  is not matched here (held, or not in these filings) joins nobody. / A group's key is read from its root profile: last
  month's keys are reused later (keep_earlier_keys).
- `candidate_pairs`: Return every pair of profiles the five name phases find, each as its two profile ids in order.
- `_variant_name_pairs`: Phases 2 and 3: two first names of one surname that may be one; two surnames a typo apart, one
  first name.
- `_compound_surname_pairs`: Phase 5: a longer name adds up to two words to a shorter one and holds its first name
  (ER-KOHEN-HURWITZ). / A hyphen joins the words of a compound surname (ER-KOHEN-HURWITZ holds ER-KOHEN).
- `_name_format_pairs`: Phase 4: other formats of one name (FIRST, LAST; LAST, MIDDLE FIRST; FIRST-MIDDLE), sharing a
  street or ZIP.
- `middle_names_conflict`: Tell whether two profiles file two different middle names: two different people. The same
  words in another order (LAST, MIDDLE FIRST) name one person, so their middle names are not compared. A middle name on
  one side only, an initial of the other side's middle name or a one-letter slip of a longer middle name is no conflict;
  two different initials are (DAVID A and DAVID S).
- `_Matcher`: The profiles, their groups so far, and the reviewed separations no group may cross.
- `_Matcher._kept_apart`: Tell whether a reviewed separation names a profile of each group: the whole groups then stay
  apart.
- `_Matcher.may_join`: Tell whether the groups of two profiles may join: one generation suffix at most, and no separate
  row. / A suffix on one side only (JR beside no suffix) joins only on a shared street.
- `_Matcher.join_on_proof`: Join the candidate pairs that share proof, the strongest first. The strongest proof is a
  shared street, then a ZIP5, then an employer, so when proof links a profile to both sides of a separate row its street
  decides (WEINBERG, BARBARA ANNE, 2026-12-16). Pairs of one strength are read against the groups the stronger ones
  made, never against each other: if together they would make a group that a separate row or two generation suffixes
  forbid, none of them in that group joins.
- `_Matcher._without_conflict`: Return the pairs whose joins together make no group holding a separated pair or two
  generation suffixes.
- `_Matcher.pairs_to_read`: Return the candidate pairs left in two groups that no guard stops: no proof in one state, or
  proof refused. Proof is refused when pairs of one strength together would make a group a separate row or two
  generation suffixes forbid, or when the fact they share is not proof (refused_proof).
- `identify_donors`: The hold rules change this status later. / A held filing (a joint name, an unproven owner) belongs
  to no donor and cannot join two people. / Saved by clean.py so the next run reuses these keys: it reads those of the
  matched filings, no others.

### fec/match/proof.py

The module:

```text
Donor profiles, what may join two of them into one person, and the pairs listed for a person to read.

A filed name is read as matching compares it, and two first names or surnames may be one (a nickname, a typo).
What may join two profiles is a shared street, ZIP5 or employer: the owner's rule of 2026-12-14, the same name,
however rare, never joins on its own. Since 2026-12-16 a ZIP5 is no proof when the two sides file two first-name
forms at two streets in it, and an employer is no proof when the two sides share no state. Matching (phases.py),
the identity proposals below and changes.py all read proof through this file, so it means one thing everywhere.

identity_proposals lists the donors that may be one person but share no proof (identity_proposals.csv). Four kinds
of rows, most money first:
    proposed_merge      the donors of the two filings of a merge_keys row nobody has read (review_status proposed),
                        with its evidence and source. The owner's reading turns it into a reviewed row, or deletes it.
    no_shared_proof     two donors of candidate names (one name, or a nickname or a typo of it) filed in one state,
                        with no shared street, ZIP5 or employer: matching did not join them. One name in two ZIPs of
                        one city is such a pair, since a profile is one name in one ZIP5. A reviewed merge_keys row
                        joins them; a separate row records that they were read apart.
    proof_not_joined    two donors of candidate names who share a street, ZIP5 or employer in the cleaned file and
                        were not joined: pairs of one proof that together would join what a separate row keeps
                        apart, or a donor's own company row (anchor_sub_id), applied once donors are known, that
                        makes two employer texts one (LSV, LSV ASSET MANAGEMENT). A reviewed merge_keys row joins
                        them.
    proof_refused       two donors of candidate names who share a fact that is not proof (evidence names it): an
                        employer filed in two states with no state in common, or one ZIP5 where the two sides file
                        two first-name forms at two streets. A reviewed merge_keys row joins them.
A pair is listed once: a proposed row takes the place of its pair in the other kinds. A pair a separate row keeps
apart is not listed: matching does not note it.
Each row shows both sides as filed: names, cities, ZIPs, streets, employers, first and last date, filings, money,
and the distance between their nearest two homes when the geocode cache places both.
```

- `filed_name_words`: Every word of the filed name, initials included, whatever the order.
- `normalize_name`: Normalize to LAST|FIRST (drop middle, suffixes, apostrophes); read_name already took every period
  out.
- `first_names_may_match`: Tell whether two different LAST|FIRST names of one surname have nickname, near or short first
  names. A short form is a first name of three letters or more that begins the other and is at most two letters shorter
  (CHRIS, CHRISTA); a shorter one is a nickname row (TIM, TIMOTHY). Both names are read alone: which other first names
  this file holds changes nothing (2026-12-16).
- `is_surname_variant`: Tell whether two different surnames of four letters or more are at most two edits apart (KHODAR,
  KHODARI).
- `Proof`: The facts of one donor, or one profile, that may prove two of them one person.
- `Profile`: One name in one ZIP5: what its filings share, the evidence a pair of profiles is compared on.
- `normalize_employer`: Return the employer as donor matching compares it: without THE, a closing legal form and
  apostrophes.
- `_street_as_proof`: Read a street as proof: its house number and street_reading; a number filed alone names no street.
  Two spellings of one street (6620 24TH ST N and 6620 N 24TH ST) are one street, as the address pass by donor reads
  them. A street with no house number is compared as filed.
- `proof_of_filings`: Return the streets, ZIP5s and employers of some filings, written as matching compares them.
- `share_street`: Tell whether two sides share a street; a street filed without its type is the same street filed with
  it.
- `share_proof`: Tell whether two sides share a street, a ZIP5 or an employer.
- `build_profiles`: Build profiles by cleaned name, ZIP5 and generation suffix; return them and each filing's profile
  id. One name in one ZIP5 is one profile: the ZIP is the proof that joins its filings. A filing with no ZIP5 (abroad,
  or none filed) is its name at its city, state and street, and joins another profile only on proof. A profile's id is
  NAME|@ZIP5 or NAME|CITY|STATE|STREET, then |SUFFIX when it has one. / A ZIP5 can hold filings under two city names
  (NEWTON, NEWTON CENTER): the profile keeps every one. / The first filing of each profile gives its name; every filing
  has the same name, ZIP5 and suffix.
- `identity_proposals`: Return the rows of identity_proposals.csv from the cleaned filings (with the columns matching
  notes). / Two filings already of one donor, or a filing held or gone, leave nothing to decide. / A pair a reviewed row
  or another proven path already joined is no longer a question.
- `_noted_pairs`: Return, as (side, side), the pairs matching noted in column, both of whose filings are listed in
  side_of.
- line 44: A first name -> the full names it is short for: JON is JOHN or JONATHAN, so a word may have several rows.
- line 48: First names that look alike but name different people (DAN / DANA).
- line 127: The streets filed with a type, read without it: 19539 TULSA ST is the street filed as 19539 TULSA.
- line 139: Every (name, city, state, ZIP5) its filings name, as filed_places reads them: a ZIP can hold two city names.
- `_proof_columns`: Only a street whose type was left out reads otherwise.
- line 272: What each side shows, as filed: the column of the report -> the column of the cleaned file.

### fec/pull.py

The module:

```text
Pull one committee's Schedule A contributions from the FEC API, so the raw file matches the FEC.

Run: python pull.py C00797670 --period 2026

Steps, in order (main -> pull_committee):
    1. saved_ids           the filing IDs of this committee and period already in data/raw/contributions.csv,
                           after checking that the file has the columns a pulled row has
    2. fetch_page          every page of the period, following the FEC's cursor; one retry rule for every
                           temporary failure
    3. raw_row             each filing not saved yet, appended through the csv module, page by page
    4. drop_replaced       after a complete scan, the saved filings the FEC no longer lists: an amended report
                           replaced them (same transaction_id, new sub_id) or the committee withdrew them. They are
                           listed in replaced_filings.csv, and the rows of data/rules and the donor key cache that
                           name an old sub_id name its successor.
```

- `fetch_page`: Fetch one page; on a temporary failure wait and ask again, until the waits pass MAX_TOTAL_WAIT. / Every
  request, a retry too, starts the asked time after the one before.
- `iter_pages`: Yield every page of one query, following the FEC's cursor until no results or cursor remain.
- `raw_row`: Build the raw row of one filing: the date without its time, a checked amount, the FEC's source fields.
- `saved_ids`: Return the filing IDs saved for this committee and period; stop when the file has other columns.
- `_write_rows`: Write the whole file beside the old one, then put it in its place in one step.
- `_move_anchors`: Point the rows of data/rules and the donor key cache at the filing that replaced the one they named.
  Only the columns that name a filing change. A source or a note keeps the sub_id that was read: replaced_filings.csv
  says which filing took its place.
- `drop_replaced`: Make this period's saved filings the ones the FEC lists now; record what left and move the anchors
  along. An amended report keeps each contribution's transaction_id and gives it a new sub_id; a filing with no
  successor was withdrawn. The record of what left is written first and the raw file last, so a run that stops half way
  leaves the raw file as it was and can be run again.
- `pull_committee`: Scan the full period, append the filings not saved yet, then drop the ones the FEC no longer lists.
  / Only a complete scan may remove saved filings; a cut scan would look like missing filings.
- line 48: Waiting for the FEC: an answer that asks to wait (429, OVER_RATE_LIMIT, a temporary server error) or no
  answer.
- line 51: seconds of waiting for one page before giving up: the hourly rate limit clears in this
- line 54: The filed fields, saved under the API's names, apart by spaces.
- line 74: FEC fields saved under a column name of their own, after the filed ones: the column, and the API field it
  holds. Filings pulled before 2026-09 have them empty. The filing page:
  https://docquery.fec.gov/cgi-bin/fecimg/?<image>
- `_retry_delay`: The server's Retry-After when it sent a readable one, else 1s, 2s, 4s ... up to the longest delay.
  Never under / 1s, so the waits always grow toward MAX_TOTAL_WAIT (a Retry-After of 0 would otherwise ask for ever).
- `_read_answer`: The error text holds the request URL, and the URL holds the key.
- `main`: An unexpected failure: the traceback says which line failed.

### fec/rules.py

The module:

```text
The reviewed decisions of data/rules: one reader and one check for its five files, read once by a command.

identity_rules.csv       who a filer is: two filings of one person, two names of different people, a held filing,
                         the one name a donor is shown under, a filed name corrected, a name's reviewed type
address_rules.csv        an address corrected, an address or a house pair read and left as filed, a filing abroad
employer_rules.csv       which company a text names: one company, spellings of one, two read and kept apart
filing_corrections.csv   reviewed cells of one filing, and the previous employer of the donor of that filing
occupations.csv          what an occupation text means: its wording, the status it states, its category

A row names a filing by its sub_id, a donor by a filing of theirs (anchor_sub_id), or a text as it reads. No
module reads a file of data/rules when it is imported: clean.py and loader.py call read_rules, changes.py and
geocode.py read the one file they need. A test gives a step its own rows, so a reviewed row changes no code test.

filing_corrections.csv is applied first, on the filed cells, before anything reads the boxes
(apply_filing_corrections): a corrected employer or occupation is then read as a filed one is, and nothing later
writes over it. A filled cell replaces the filed text and [CLEAR] empties it. A row's occupation_category is the
category of that filing (read_work), and its previous_employer the previous employer of the donor of that filing
(resolve_employers). An address is corrected by a row of address_rules.csv.
```

- `apply_filing_corrections`: Write the reviewed employer and occupation box of each filing a row names, as if it had
  been filed so.
- `Action`: The cells a row of one action fills besides its source, and those that say which case it decides. Each is
  written as column names apart by spaces.
- `rule_paths`: Return the path of each rule file in folder that exists, in the order of RULE_FILES.
- `read_rule_rows`: Read one file of data/rules, each cell stripped; stop on a row that is not a known, whole, single
  decision. A row stops the run when it has another number of cells than the header, an action the file does not know,
  an empty cell its action fills or an empty source, a value the column does not know, or a case another row already
  decides. The error names the file and the line, as a person finds it in an editor.
- `Rules`: Every file of data/rules that clean.py reads, each as its step uses it.
- `read_rules`: Read every file of data/rules that clean.py reads; a file with an invalid row stops the run.
- line 73: Each file: its columns, apart by spaces, and its actions ('' for a file without an action column).
- line 84: A filed name corrected: of one filing (sub_id) or as it reads (name_a); entity_type may give its type.
- line 86: The reviewed type of a name as it reads, the name unchanged.
- line 112: A row says at least one of occupation, status and category; build_occupations checks the table as a whole.
- line 117: proposed: a row nobody has read yet (a model's or a reader's proposal); clean.py does not apply it.

### geocode.py

The module:

```text
Find map points for the cleaned addresses.

Run: python geocode.py
     python geocode.py --cache-only   use the cache alone, ask no map service
```


### loader.py

The module:

```text
Load the cleaned data into PostgreSQL.

Run: python loader.py --reset
```


### pull.py

The module:

```text
Pull new FEC contributions of one committee.

Run: python pull.py C00797670 --period 2026
```


### tests/fixtures/build_golden.py

The module:

```text
Build the golden sample for tests/test_golden.py.

Run: python tests/fixtures/build_golden.py           pick the sample and write the expected output
     python tests/fixtures/build_golden.py --expected rewrite only the expected output, after a change
                                                      whose differences were read and accepted

The sample is whole donors, never single filings: matching and the choice of one name per donor read a
donor's other filings. It holds the cases most likely to break: work pairs whose answer depends on the
donor, held filings, rows touched by reviewed corrections, foreign addresses, retired
donors, committees and organisations, and a fixed random set of other donors.
```

- `pick_sample`: Write the raw rows and the donor keys of the key cache, unchanged, of the chosen donors.
- `read_sample`: Return the sampled raw filings and their earlier donor keys, {sub_id: donor_key}.
- `clean_sample`: Run clean on these filings, in memory: nothing under data/ is written.
- `as_text`: Return the frame as the CSV file shows it, so a date or a number compares as written.
- line 32: A committee files thousands of times; a donor with more filings than this is left out, to keep the sample
  small.
- `_copy_rows`: Through the csv module, line for line: a pandas round trip would write 100.0 for 100.00 and empty N/A.
- `_stop_unless_whole`: A donor is whole when every filing of its key, in the cleaned file and in the key cache, is in
  the sample.

### tests/rule_rows.py

The module:

```text
Reviewed rows a test writes itself: no code test reads data/rules, so a reviewed row never turns one red.

Each helper writes the rows to a file of the same name in a folder of its own and reads them with the reader the
commands use (fec.rules.read_rule_rows), so a row a test writes passes the same check as a reviewed one.
```

- `rule_rows`: Write these rows to a file of data/rules' shape named name, and read them back as the commands do.
- `company_names`: Read employer rules given as (variant, canonical[, action[, anchor_sub_id]]); a rename by default.
- `occupations`: Read rows of occupations.csv, each a dict of the cells it fills.
- `work`: Return the work rules of these company name rows, occupation categories and occupation rows (none by default).
- `identity_rules`: Read donor identity rules: each row gives its action and fields.
- `name_rules`: Read the name rows of identity_rules.csv (name_fix, entity_type), each a dict of the cells it fills.
- `address_fixes`: Read address fix rows, each a dict of the cells it fills.
- `filing_corrections`: Read filing corrections, each row a dict of the cells it fills.
- `_identity_rows`: The review columns are filled in for the actions that need them.

### tests/test_addresses.py

The module:

```text
Tests of address cleaning: the USPS form and the reviewed address rules.
```

- `_left_as_filed`: A left_as_filed row of address_rules.csv: a pair of the house of one filing's donor read and left as
  filed.
- `_address_rules`: Read fix rows, each written
  match_street,match_state,match_zip,street,unit,city,state,zip,source,match_unit, match_sub_id.
- `test_standard_address_follows_usps_with_no_table_of_ours`: SQUARE is the name / SOUTH is the name / BEACH starts the
  name / a real type stays one short form / a unit is never a place / the city and state cut short / the place typed
  after the street / one slip, read through the ZIP / a USPS name of the ZIP stays / another city is not rewritten / the
  standard form is stable
- `_house_filings`: As geocode.py holds them: numbers, empty where no map placed the address.
- `test_two_spellings_of_one_street_read_the_same`: The house number stays apart from the street name, also when a
  direction stood between them. / Without its type: a street filed without the type reads as the same street with it
  (19539 TULSA).
- `test_one_donor_house_takes_one_spelling_and_nothing_else_moves`: a glued letter never wins, though filed more / Two
  streets, another donor, another ZIP and a held filing keep what was filed.
- `test_a_house_under_two_streets_is_listed_with_the_distance_of_its_points`: Before the address pass, the house of a1
  is listed too; after it only the two-street houses would remain. / BRODWAY has no map point
- `test_one_donor_keeps_the_city_filed_at_each_street_of_one_zip`: Hidden Hills and Calabasas share ZIP 91302: the city
  filed at a street stays with that street.
- `test_one_house_takes_the_city_usps_gives_its_zip_and_a_street_filed_without_its_type_takes_it`: Filed by STRICKLAND
  FOR WASHINGTON: TACOMA 61 times at 98516, a ZIP of OLYMPIA, filed there 26 times.
- `test_a_foreign_address_keeps_street_and_city_and_takes_zz_and_no_zip`: Abroad: the filing a foreign row of
  address_rules.csv names (Madrid, filed with IL), and one filed with ZZ.
- `test_a_house_pair_read_and_left_as_filed_leaves_the_report`: The place filed most first; at a tie, in alphabetical
  order (5 OAK LN, then 5 OAK RD).
- `test_a_house_number_filed_alone_stays_the_house_and_proves_nothing`: Kept as the street, not read as a unit; listed
  by its house number; never sent to a map.
- `test_a_street_filed_without_its_type_proves_the_same_street_and_two_types_prove_nothing`: Filed by RABER, SHERRY at
  91325 and 91326, and by STROM, CAREY at 90048 and 90049.
- `test_a_zip_no_usps_list_gives_the_city_takes_the_house_s_own_zip`: Filed by KHODARI, ALBERT: 90310 is no ZIP of
  BEVERLY HILLS; the ZIP left blank is filled too.
- `test_a_house_number_filed_alone_takes_the_donor_s_one_street_at_that_number`: Donor m files two streets at 70: the
  number stays as filed.
- `test_the_parser_keeps_every_part_of_a_filed_street`: Filed by KROUSE, RODGER (12 filings): a floor in Florida is a
  floor, not the state again. / the state and its ZIP / A word filed twice is two words; only a street type typed twice
  is written once (320 W 31 ST STREET). / A direction ending the street stays, though the city starts with it; set off
  by a comma it is the city.
- `test_a_second_line_that_repeats_the_place_or_names_the_recipient_is_no_unit`: Filed by CANTOR, MARK and KANTER, FRED:
  a word of the city, a USPS city of the ZIP, cut by the field. / C/O names who receives the mail, on the second line as
  on the first. / A line read as nothing else stays as filed.
- `test_a_city_written_in_full_is_a_city_of_its_zip`: USPS lists MOUNTAIN BRK for 35213; standard_city writes MOUNTAIN
  BROOK.
- `test_address_rules_read_the_filings_as_they_were_before_any_rule`: The second rule was written against the first
  one's result: it reads the filed street, so it names nothing. / A rule with a sub_id names that filing alone, whatever
  its street reads. / Two rules that write one cell of one filing stop the run.

### tests/test_categorize.py

- `_FakeClient`: Answer each listed text from a fixed table, as the API would.
- `test_its_rows_change_only_the_category`: Every text these filings hold in either box that the table lacks, answered
  OTHER: the worst case.
- `test_a_second_run_writes_no_row_twice_and_asks_no_text_read_otherwise`: ACME is filed in an employer box too: a row
  would read it there as a job. / One row for the text it was sure of; the person's ACTUARY row stays; the unsure
  ZORBLAT and ACME get none.
- line 123: Four donors whose occupation box held a text no row had on 2026-12-16: BANAFSHE, PAYUM files that text in
  his employer box too (the shared employer joins his two filings); ZEITOUNI, AUSPITZ and PARTRICH file it as a job.

### tests/test_changes.py

The module:

```text
Tests of the changes report: identity joins and splits, removed, changed and new filings, and the stop.
```

- `_after`: New filings of keyE: one from a new place that shares nothing with the donor's others, one from its home. /
  A new donor.
- `test_reviewed_rows_let_the_identity_changes_pass`: Filing 1 of keyA and filing 2 of keyB are one person. / The new
  place of ROATH (filing 7) joins on a reviewed merge_keys row naming it and a filing of his home.
- `test_a_split_that_shares_proof_stops`: keyC and keyF share the employer ACME LLP: the split needs a reviewed row.
- `test_a_key_renamed_passes_even_when_a_rule_names_the_donor`: A reviewed row names a filing, never a key: a new key
  for the same filings leaves it in force.
- `test_a_held_filing_that_joins_an_earlier_donor_stops_like_a_join`: A status change is listed once: not again as a
  changed value.
- `test_a_new_filing_joined_without_proof_stops`: A new filing from a place the donor already filed from joins nothing.

### tests/test_cleaning.py

The module:

```text
Tests of the cleaning stage.

Names, entity types, work fields, categories and filing corrections.
```

- `_read`: (company, work status, occupation) as read for filings. Each filing is given as (name, filed employer, filed
  occupation).
- `_previous_employers_of`: Run previous_employers on filings of (donor, date, status, employer, own company, identity).
  / read_work leaves the company a filing names in its employer box: a retired filing's own company. / the same filings,
  with the same sub_ids, in another row order
- `test_employer_names_write_and_for_ampersand`: A filed & becomes AND; a reviewed name keeps a glued & (S&P GLOBAL). /
  A reviewed legal-form-only rule joins spellings of one firm.
- `test_word_lists_are_well_formed`: A note with a comma must be quoted, or the reader loses its second half.
- `test_each_legal_form_is_written_once_with_its_source`: Every other list of legal forms is built from this one. / CO
  stays: a name the FEC cut short often ends in it. Dotted letters are not split.
- `test_spellings_apart_only_by_the_or_a_legal_form_share_a_key`: A legal form alone is a name, and other words keep
  names apart. / A legal form inside a word is part of the word.
- `test_entity_type_from_committee_signal_and_company_evidence`: The filer's own flag keeps a person whose name box
  holds an organisation word. / No FEC type for these filings: the type is read from the name and the employer.
- `test_an_occupation_with_no_row_has_no_category`: its row / No guess from a word (SURGEON) and no OTHER, which is a
  job that fits no category: no category until a row. / No occupation filed is not a job that fits no category: the
  category of the status, else NO OCCUPATION.
- `test_occupations_csv_reads_a_text_once_and_gives_one_job_one_category`: A wording that is read again as another text:
  ATTY would read ATTORNEY, then ATTORNEY AT LAW. / One job, two categories: ATTY shows ATTORNEY, whose own row says
  LEGAL.
- `test_status_word_reads_a_slip_and_leaves_other_words`: transposition / a wrong key / truncated / itself / The slip is
  read where a box finds no row, in the form the tables use: UNEMPLOYED is NOT EMPLOYED.
- line 289: Occupations the work tests read as listed in the occupation table, each with its category.
- line 306: Rows of occupations.csv the work tests read: a status spelling, a text written out, a text that names no
  job.
- line 320: Company names the work tests read as reviewed: a company name wherever it is filed, a second spelling of
  one, the company a text names beside RETIRED.
- `test_wrong_results_the_audit_of_2026_11_29_found`: a field in the employer box and the company in the occupation box:
  each text goes where it belongs / the same field in both boxes is the occupation, not lost / a refusal in other words
  names no employer, and leaves no occupation
- `test_a_company_one_letter_from_a_job_noun_is_still_an_employer`: No slip of a job title is guessed: GARTNER is one
  letter from PARTNER and names a company.
- `test_a_field_is_kept_as_filed_not_written_out_as_a_job`: LAW was rewritten to LAWYER and MED to MEDICAL DOCTOR: jobs
  the filings do not name.
- `test_a_short_employer_is_named_only_by_a_rule_of_its_donor`: TH is TEAMHEALTH for the donor of filing
  4072420241978925735 only. / Read alone, two letters name nothing.
- `test_donor_matching_compares_employers_by_whole_words`: " CO" and " INC" inside a word are letters of that word, not
  a legal form.
- `test_code_never_chooses_between_two_names_of_one_donor`: A slip, a legal form, a shorter name: each stays as filed,
  however often the donor files the other.
- `test_two_names_of_one_donor_that_may_be_one_company_are_listed_for_a_reviewed_row`: One name starts with every word
  of the other: a short form, a unit, a renamed firm or another firm. / A number is never a slip, a short name is too
  little to go on, and two donors prove nothing.
- `test_a_pair_kept_apart_for_one_donor_leaves_the_list_for_that_donor_only`: The row is anchored on filing 0, donor a:
  donor b's same pair is still listed.
- `test_rules_that_contradict_each_other_stop_the_run`: A global row joins what another row keeps apart. / A donor's row
  joins what a row keeps apart. / A donor's row leads to another row of that donor instead of naming the last name.
- `test_the_status_is_read_from_either_box_and_the_box_keeps_a_company_only`: A retired filing names its company as the
  previous employer; a filer with no work names none.
- `test_work_fields_are_read_from_the_filed_pair`: each box by lookup / a text a row reads as a status and a company:
  the company is kept, for resolve_employers to move / a status fills no occupation; the empty occupation takes the
  category of the status / a category that is a status states it / the first status of retired, not employed,
  self-employed / an employer that names nothing / a job in the employer box is the occupation when the occupation box
  names none / a spelling row joins names but says nothing of the occupation box / the donor's own name is no employer,
  unless it carries a legal form
- `test_a_name_is_read_once_from_its_three_boxes`: no period, in the name and in its two boxes alike / filed given names
  kept / a title is no first name
- `test_reviewed_filing_cells_replace_or_clear`: A reviewed cell is written on the filed box, to be read as a filed one
  is. / A row may fill every column of the file.
- `test_previous_employer_comes_from_an_earlier_filing_never_a_later_one`: MAGIC, then retired, then not employed: the
  earlier job is the former employer / retired, then a new job: the later job is not written back onto the earlier
  filing / a NOT EMPLOYED filing between passes it on / only retired filings carry one
- `test_a_retired_filing_keeps_the_company_it_names_when_the_donor_works_later`: its own company comes before the
  earlier job / an earlier retired filing's own company is carried on
- `test_two_filings_on_one_day_give_the_same_answer_in_any_row_order`: on one day the lower sub_id comes first: the job
  of sub_id 1001 is before the retired 1002
- `test_initials_and_a_second_name_after_a_separator_are_listed_as_their_own_kind`: An apostrophe is no difference: the
  two names are listed.
- `test_iv_ends_a_surname_only_after_a_comma`: endings_after_a_comma: SMITH, IV is the fourth; SMITH IV may be the name
  itself.
- `test_a_reviewed_name_row_gives_the_name_and_the_type`: The FEC's codes give the filed types: two people, a committee
  and one the row says is not. / An organisation has no employer or occupation; a person keeps theirs and takes the
  corrected name boxes.

### tests/test_database.py

The module:

```text
Tests of the database stage: addresses, employments, offices, rosters and stored names.
```

- `FakeDatabase`: Tables as lists of rows; a returned column that was never inserted is the row's serial ID.
- `_load`: Run the employer and employment loads and return each filing's employment row. The filings are as clean.py
  writes them: a company only on a working filing, a previous one only on a retired one.
- `FakeDatabase.insert`: the UNIQUE NULLS NOT DISTINCT key of schema.sql
- `test_offices_of_a_joined_spelling_go_under_the_reviewed_name`: GOOGLE's own rows stay; the joined spelling adds no
  empty row and no address GOOGLE already has.
- `test_roster_people_the_filings_do_not_know_are_read_as_rows_shaped_like_filings`: Jane files: the roster adds no row
  for her. Richard's first roster row gives his job, read like a filing's.

### tests/test_geocoding.py

The module:

```text
Tests of the geocoding stage: the cache, the coordinate checks, the two map services and the review.
```

- `use_providers`: Replace the services by functions taking the address fields (the batch takes the keys).
- `web`: Answer provider requests from a prepared list; record requests and sleeps.
- `test_only_new_failed_or_rejected_addresses_are_looked_up`: outside Texas: rejected, so asked again
- `test_coordinates_are_accepted_only_for_a_street_address_in_the_right_place`: Chicago / An address of no US state gets
  no map point, wherever its point is. / London, Ohio
- `test_an_openstreetmap_answer_is_kept_only_when_accepted`: a point in Tennessee
- `test_the_census_batch_places_new_addresses_and_checks_the_old_ones`: a PO box is never sent / an exact match keeps no
  address / its point stays / Both have a point at the house from OpenStreetMap: they exist, and the review list is
  empty. / No map found 2 B ST: it is listed.
- `test_an_address_no_lookup_found_takes_a_later_census_point_and_is_listed_until_then`: The Census found it exactly but
  gave no point at its house: no map placed it, so it is listed.
- `test_a_busy_service_is_asked_again_twice_then_reported_unavailable`: each retry waits, then keeps the 15 seconds
  between requests
- `test_cache_only_asks_no_provider_and_leaves_an_uncached_address_without_a_point`: The review reads donor columns this
  frame lacks; it is tested in test_addresses.py. / No reviewed row: the foreign filings and the addresses left as filed
  are none. / A step that changed a column clean.py wrote stops before the cleaned file is saved.

### tests/test_golden.py

The module:

```text
Clean a fixed sample of whole donors and compare every cell with the accepted output.

When a change is meant to alter the output, read the differences this test prints, then accept them with
python tests/fixtures/build_golden.py --expected
```


### tests/test_invariance.py

The module:

```text
What the cleaning must not depend on, measured on the golden sample (tests/fixtures).

The order of the rows, the key cache, a stranger in the file and the other donors' filings must not change what is
written for a donor. A property that does not hold today is marked xfail, strict, with the cases measured on
2026-12-15: when a later change makes it hold, the test turns red until the mark is taken off.
```

- `StoppedBeforeReadWorkError`: Raised in place of read_work, once the frame it receives is kept.
- line 16: One stranger for each of this many surnames of the sample.
- `_strangers`: A person nobody filed: one filing of a sampled donor, under another first name, street and job.
- `test_read_work_reads_a_donor_alone_as_among_the_others`: read_work reads each filing from its own two boxes: a donor
  who files an employer text another donor files / too is read alone as among the others.

### tests/test_matching.py

The module:

```text
Tests of donor matching: keys, matching phases, holds and the name each donor gets.
```

- `test_keys_stay_with_their_filings_across_runs`: 1-3 were one donor, 4-5 another; 6 is new; the old donor split from
  3.
- `test_a_nickname_row_matches_a_short_first_name_on_proof`: TIM / TIMOTHY (a nickname row) at one street are one donor;
  with no shared proof they stay apart.
- `test_a_short_form_with_no_nickname_row_matches_neither_long_name`: MARI beside MARIANNE and MARISOL names nobody in
  particular: no row reads it, and the other first names / filed with the surname are not counted.
- `test_held_filing_takes_no_part_in_matching`: A reviewed hold keeps a filing outside the donor its name and street
  would join.
- `test_a_donor_gets_one_surname_and_the_fullest_given_name.names`: No other donor files these first names: everyone's
  count is this donor's own.
- `test_a_donor_gets_one_surname_and_the_fullest_given_name`: the full name over the nickname, then a rare slip / a
  common name is no slip / a name hardly anyone files, with letters added after the usual one, is a slip of it / a rare
  name with letters added in front is still a slip / a fuller form filed less often is no slip; letters added inside a
  name filed more often are / an initial in the surname box / the surname typed twice / a middle or maiden name the
  donor files often is shown on all their filings / filed once or twice it can be a slip or a second person: a reviewed
  donor_name row decides / two fuller forms do not say which is right / an initial the donor files is not written over
  by another middle name / nor is the added word a name the donor also files alone: that filing names two people /
  another given name under the same donor keeps its own: a spouse on a joint account
- `test_a_reviewed_merge_joins_the_donors_of_its_two_filings_only`: Without the row the two homes share no proof and
  stay two donors.
- `test_a_reviewed_donor_name_is_shown_on_all_the_filings_of_its_donor`: The row names filing 2: its donor is a.
- line 254: No join without proof (the owner, 2026-12-14): a shared street, ZIP5 or employer, else a proposal for
  review.
- `_two_cities`: A retired filer: the work reader leaves no company in the employer box.
- `test_a_proposed_merge_keys_row_joins_nobody_and_is_listed_with_its_evidence`: The pair is listed once, as the
  proposal, with what the reader found.
- `test_one_name_in_one_city_in_two_zips_without_proof_is_two_donors_and_is_listed`: A profile is one name in one ZIP5:
  the city alone proves nothing. / A separate row records that the two were read apart: the pair is no longer listed.
- `test_a_separate_row_on_the_second_city_of_one_zip_holds_in_either_row_order`: One ZIP5 holds filings under two city
  names: the profile keeps both, so a separate row on either holds. / the shared employer joins them without the row
- `test_a_profile_linked_to_both_sides_of_a_separate_row_joins_the_side_of_the_stronger_proof`: WEINBERG (2026-12-16):
  BARBARA ANNE shares a street with BARBARA and only a ZIP5 with BARBARA ANN, whom a / separate row keeps apart from
  BARBARA. The street decides her side, in either row order.
- `test_a_hyphenated_surname_that_extends_another_joins_it_on_the_same_street`: another street in another ZIP, and no
  employer: nothing proves one person
- `test_proof_is_one_definition_a_street_a_zip5_or_an_employer_that_names_a_company`: No company (the work reader leaves
  none for SELF-EMPLOYED or RETIRED) proves nothing. / A legal form apart is one employer, as matching compares it.
- `test_l_before_a_vowel_is_part_of_the_surname`: surname_prefix_initials_before_a_vowel: L ESPERANCE is one surname; L
  SMITH is an initial and SMITH.
- `test_a_merge_keys_row_gives_no_committee_name`: A committee's name is a name_fix row of identity_rules.csv, read
  before matching.

### tests/test_pull.py

The module:

```text
Tests of the pull stage: rate limits, retries, paging and appending only new filings.
```

- `Session`: Answer each request with the next prepared response, remembering the parameters sent.
- `_write_raw`: Write a raw file of these filings, as pull.py writes it.
- `_pull_with_pages`: Point the pull at files in tmp_path and answer its requests with these pages.
- `test_one_retry_rule_waits_as_the_server_asks_else_doubling`: Retry-After when readable, else 1s, 2s, 4s ... by the
  number of the attempt.
- `test_fetch_page_gives_up_when_the_waits_pass_the_limit`: the next wait, 8 seconds, would pass 10
- `test_a_retry_after_of_zero_waits_one_second_and_still_ends`: A Retry-After of 0 (or less) waits 1 second, so the
  waits reach MAX_TOTAL_WAIT and the pull stops.
- `test_request_starts_are_spaced_also_before_a_retry`: The retry delay; then, 1 second after the first request started,
  the rest of the 4 seconds between starts.
- `test_pull_committee_appends_only_new_sub_ids`: The FEC's own fields are columns of the same row, written as the API
  gives them, uppercased.
- `test_main_returns_1_when_the_pull_fails_for_another_reason`: The traceback is logged with the message, so the failing
  line can be found.
- `test_an_amended_filing_replaces_the_saved_one_and_rules_follow_it`: The FEC now lists 1 as before, 9 in place of 2
  (same transaction), and no longer lists 3.
- `test_replaced_filings_leave_an_lf_file_with_a_multiline_cell_whole`: Only a column that names a filing follows the
  new ID; the source keeps the sub_id that was read.
- `test_a_cut_scan_removes_no_saved_filing`: The FEC says 2 filings exist, but the scan only saw one of them.

### tests/test_quality_gates.py

The module:

```text
Each quality gate fails on one filing that breaks it, and passes on a filing that breaks nothing.
```

- line 33: For each check, the cells of a second filing that break it, and only it.

### tests/test_rule_files.py

The module:

```text
Tests of the five files of data/rules and of their one reader (fec.rules.read_rule_rows).

The first tests read the reviewed files on purpose. A code test never does: it writes its own rows (tests/rule_rows.py).
```

- `test_data_rules_holds_the_five_files_and_each_reads_without_an_invalid_row`: read_rule_rows stops on a row without
  its fields or source, an unknown action or value, or a case decided twice; / read_rules on two rows that contradict
  each other.
- `test_every_link_to_the_fec_individual_contributions_names_its_period`: With no two_year_transaction_period the page
  searches every year and can time out (the project rules).
- `test_a_shown_spelling_changes_only_the_capitals`: display_names says how a word is shown (ActBlue, MacArthur); it
  adds no word the filing does not have.
- line 43: One whole row of each action of each file: the reader takes it, and stops when a cell it needs is emptied.

## Branch 21: one leadership table (2026-12-16)

The owner's design of 2026-12-16. The tables `key_accomplices`, `leaders`, `leader_committees` and `donor_images`
and the files `leaders.csv` and `key_accomplices.csv` are replaced by one table `leadership` and one file
`data/reference/leadership.csv`: one row per person and committee, with `is_leader`, `is_key_accomplice`, the name,
the card text (`sign`, `subtitle`, `body_text`, `display_order`) and `image_path`. `donor_id` names the donor when
the person files (79 leaders and 23 key accomplices, 98 people as one of the five in both files is not a donor); it
is NULL for the 62 people with no filing. `fec/database/rosters.py` went (96 lines).

How the two files became one (a script, run once, checked against the old files: every leader membership, card,
committee, text and image is in the new file, 0 missing):

- A leader of two committees is two rows with the same name, text and image (5 people: AIPAC and AIEF).
- A person in both files has one row per committee: both flags on the committee they lead and their card names
  (KOHR, HOWARD, AIPAC; MELLMAN, MARK, DMFI), one flag on each other row (SCHUSTERMAN, STACY: leader of AIEF, card
  under DMFI; LEVY, EDWARD: AIPAC and UDP; BRANDT, ELLIOT: AIPAC and a card that names no committee). Giving both
  flags to every row would have made a leader of a committee the person does not lead.
- A card that names no committee is one row with `committee` empty (56 cards). 85 leaders, 90 memberships and
  80 cards make 168 rows.
- The name is the card's first and last name; a leader's `LAST, FIRST` was split and written in normal capitals
  by the loader's own `cased_name`. Four people the old tables showed under the donor's filed name now show the
  file's: Alan (filed Alan D) Levow, Alan (Alan Irwin) Franco, Archie (Margery Archie) Gottesman, Gary (Gary Mark)
  Lauder. The filed name stays in `donors`, reached through `donor_id`.
- Dropped columns: addresses, employer, occupation, coordinates, country, role (it repeated the subtitle or was not
  loaded), the full name and `create_if_missing`.

The roster no longer creates donors. The 62 people with no filing were loaded as donors with an address and an
employment built from the roster (JEFF YASS, MIRIAM ADELSON, CHARLES SCHUMER and 59 more): a donor row with no
filing, and an employer no filing names. `clean.py` read the rosters only to add their occupations to
`new_occupations.csv` and `categorize.py` to read their employers; both stopped. The loader reads the file, maps
`donor_key` to `donor_id`, stops naming the person on a key the cleaned file lacks or an unknown committee, and
inserts through `insert_rows`. The two flags are written `true` or `false`, as the old files wrote
`create_if_missing`, and read without regard to capitals; any other value, and a row with neither flag, stops the
load naming the person, so a hand-edited row cannot drop a person from the website in silence. The steps for rows without a filing went from `load_addresses` and
`load_contributions`.

Measured by the reviewer, base and branch run side by side: `clean.py` and `geocode.py --cache-only` give the same
bytes for the cleaned file, the key cache and every report but one (`changes.py --base 68453a0`: no change).
`new_occupations.csv` goes from 31 rows to 4: the 27 that went are jobs written in the roster for people with no
filing (US SENATOR, RADIO HOST, EDITOR EMERITUS), each with $0; the 4 left are filed occupations. Two loads into an empty PostgreSQL 16, compared by what each row names:
`contributions`, `giving`, `committees`, `occupation_categories` and the reference tables are identical; `donors`,
`mv_donor_profile`, `donor_addresses` and `donor_employments` lose exactly the 62 roster-only people, `addresses`
42 rows and `employers` 40 names only they held (5W PUBLIC RELATIONS, LAS VEGAS SANDS, NEWS CORP, ...).
`leadership` holds 168 rows: the 90 leader memberships and 80 cards of the old tables, and 109 images as
`donor_images` had. `fec/` went from 5,233 to 5,122 lines (111 fewer). 229 tests pass.

Left for the owner: the website and chatbot change below; the four names above (the file's short form or the
filed name); and a donor key that changes after a new pull stops the load until the key is rewritten in
`leadership.csv`, as the old files did.

For the website and the chatbot: they must read `leadership` (filter `is_leader` or `is_key_accomplice`) in place
of `leaders`, `leader_committees`, `key_accomplices` and `donor_images`, and must not expect a donor profile for
the 62 people with no filing.

## Branch 22: one style (2026-12-16)

The owner asked on 2026-12-16 whether any code is needlessly complex or written in another style. A read-only
review of b57882a found 25 findings; this branch makes the code read as one hand wrote it and changes no output.

What changed in the code:

- Held filings are aligned alone through a grouping column (`donors` in `_align_donors`): the donor key is no longer
  rewritten to `key|sub_id` and back. `name_donors` and `align_donor_addresses` take that column.
- `identify_donors` returns the unproven pairs of filings beside the frame, and `identity_proposals` reads that list:
  the `_unproven_with` text column went.
- `changes.py` lists key moves in four functions like the other `*_rows`: joined, split, renamed, status.
- `pull_committee` writes pages through `_append_new_filings` and `_write_page`: at most three levels of nesting.
- Every rule row carries `where` (`<file> line N`), and every rule error names it; the address rule line numbers were
  counted among the `fix` rows only and were wrong whenever another action came first. The quality gate reads the
  rows `read_rules` read (`Rules.named_filings`), not the files again. `categorize.py` reads `occupations.csv` once.
  `rows_of` is in `fec/common.py`; the name rows are a `NameRules` dataclass; `build_identity_rules` is split in
  three; the employer rules are read in one pass.
- One definition each: `ADDRESS_COLUMNS` (the database's own is `ADDRESS_TABLE_COLUMNS`), `MISSING_VALUES`,
  `STATUS_WORDS`, `confirmed_people`, `initials`, `only_letters`, `only_letters_and_digits`, `allowed_slips`,
  `cities_in_zips`, `read_text_csv`. `read_work` writes its columns once.
- Commands stop one way (`logger.error`, then `SystemExit(1)`); `pull.py` exits 1 where it returned 2, and an
  unexpected error stops it with its traceback. Warnings carry their level from the log, not a typed prefix.
  Settings are read with `get_env`. `sub_id` is text from `_read_filings` on.
- Words moved from code to `words.csv`, with the same values: `vowels`, `city_word_vowels`, `surname_prefix_vowels`,
  `committee_word_endings` (PAC), `cased_name_prefixes` (MC), `apostrophe_name_prefixes` (O, D, L),
  `legal_forms_kept_in_committee_names` (CO), `glued_letter_patterns`; the ordinal endings of the display names are
  read from `address_ordinal_ending`, and SELFEMPLOYED from `status_words`. `organisation_words` is spelt
  `organization_words`.

Measured, by the engineer and again by the reviewer: `clean.py` and `geocode.py --cache-only` with the key cache of
b57882a give the same bytes for the cleaned file and the key cache (`git status` shows neither). The reports are
not committed (`data/reports/` is ignored by git), so they were compared with a run of b57882a in a second
checkout: `new_occupations.csv`, `employer_spellings.csv`, `identity_proposals.csv`, `address_review.csv`,
`quality_gates.json`, and the `changes.csv` and `changes_summary.csv` of `changes.py --base main` are the same
bytes. `changes.py --base b57882a` says no change; `--base main` exits 0. The log is the same line for line, but
the note that `.env` is missing now starts with `WARNING:`. Geocode: 0 new lookups, 145,917 of 228,031 rows with
coordinates, as before; no map point lost. 229 tests pass; the golden file is unchanged; no xfail of
`test_invariance` changed. The display casing (`cased_name`) gives the same text, before and after, for each of the
68,660 distinct names, places and work texts of the cleaned file. `fec/` went from 5,122 to 5,222 lines (100 more,
where the plan expected about 150 fewer): the four `changes.py` functions, the split of the identity rows,
`NameRules`, the level formatter and the review rows written as named columns cost more lines than the duplicates
saved. No feature was cut.

Not measured: the database. `loader.py --reset` was not run (the local PostgreSQL role has no password set here);
the loader reads the same cleaned bytes, and its own changes are the gate's argument, `read_text_csv`, the way it
stops, one constant's name and the casing constants. GitHub's job `load` runs it on the push.

Read by the reviewer and kept: `initials` in `fec/common.py` skips a word that starts with no letter, which the
copy in `addresses.py` did not; it changes a reading only for a city with a word starting with a digit beside a
second line that spells that city's initials, and no filing does. The reviewer put back the committee and period
on the progress bar of `pull.py`, lost in the split.

Left as they were, with the reason:

- `read_filed_name` (one reader of last, first, middle and suffix for `proof.py`): `normalize_name` gives a name
  with no comma whole, without `|`, and the compound-surname phase skips it for that reason; a four-part reader
  would have to keep that case apart, or the phase would pair such names. Not done.
- The PO BOX pattern of `can_have_point` in `geocode.py`: it reads any spelling of PO BOX in a cache key, while
  `po_box_patterns` reads a filed street with its box number; one is not the other with the same values.
- `pull.py`'s own CSV writer: `write_csv_atomic` writes through pandas with the system's line ending, which on
  Windows would rewrite the raw file and the rule files with CRLF.
- The two street-name distance functions and the 12-letter slip threshold (they change joins).

Measured for the owner, not changed: `fec/match/names.py` reads two counts of first names over the whole file
(`everywhere`, `rare`) to choose the name a donor is shown under. Counting only the donor's own filings instead
changes the shown name of 163 filings of 16 donors, and nothing else: every one takes the shorter form.

| Donor | Shown now | Without the whole-file counts | Filings | Amount |
| --- | --- | --- | --- | --- |
| 7fad72d08aff | KIMMELMAN, STEVEN | KIMMELMAN, STEVE | 50 | $449,200 |
| ec8e7fb665bf | SELATI, ROBIN | SELATI, ROB | 5 | $158,000 |
| 30057ba8afaf | ROSMAN, JOSHUA | ROSMAN, JOSH | 4 | $17,500 |
| 10ca0d0d7fd1 | MARTINI, STEVEN | MARTINI, STEVE | 25 | $16,500 |
| 843ff9ef94c8 | FEIN, STEVEN | FEIN, STEVE | 10 | $16,500 |
| 474e51a33b1c | GROSSMAN, GABRIELLE | GROSSMAN, GABRIEL | 21 | $10,500 |
| b08522a82b82 | KLEIN, JESSIE | KLEIN, JESSE | 5 | $9,800 |
| ce87a954f36a | BELLINSON, CAROLYN | BELLINSON, CARLYN | 3 | $9,300 |
| 2165f73dc672 | KLEIN, PHILIP | KLEIN, PHIL | 11 | $8,000 |
| 704a7ab60977 | DUCKER, JESSIE | DUCKER, JESSE | 7 | $5,000 |
| c2bac19bffd8 | WEIL, STEVEN | WEIL, STEVE | 3 | $4,000 |
| 7f8cc22273dc | KUNIK, BURTON | KUNIK, BURT | 5 | $2,700 |
| 0f9514339bdd | HAYM, JOSEPH | HAYM, JOSE | 4 | $850 |
| 36a734397b2b | WEBB, PETER | WEBB, PETE | 3 | $600 |
| 107d53ed955d | ROSS, JOSHUA | ROSS, JOSH | 4 | $144 |
| 80ba4abd82ed | KATZERMAN, LOUIS | KATZERMAN, LOU | 3 | $130 |

Without the counts a full first name the donor filed once or twice reads as a slip of the short form the donor
files more. Some of the 16 are a nickname beside the full name (STEVE, STEVEN), and the full name is the better
one to show; some are two names that are not one (JESSIE and JESSE, GABRIELLE and GABRIEL, CAROLYN and CARLYN,
JOSEPH and JOSE), where neither rule should choose. A reviewed `donor_name` row for each of the 16 would let the
counts go without any change to what is shown.

Left for the owner: the 16 names above (a `donor_name` row each, or leave the counts); whether the three steps left
as they were should be done on a branch of their own, each with its byte comparison; and the line count, which
this branch did not bring down.

## Branch 23: the shown first name from the donor's own filings (2026-12-16)

The owner left the shown-name rule to the judge on 2026-12-16. The ruling: the first name a donor is shown under
comes from that donor's own filings only; nothing is counted over other donors. The surname rule and the middle-name
rule (three filings, no initial against it) stay as they were.

The rule, in `fec/match/names.py`:

1. A reviewed `donor_name` row wins.
2. Count the donor's own filings per first word. An initial counts only when nothing longer is filed.
3. A short form counts for the full name it means when the donor files that full name too (a `nicknames` row of
   `words.csv`; with two full names filed, as JON beside JOHN and JONATHAN, the one filed more).
4. Show the form filed most; a tie shows the longer, then the first in alphabetical order. The middle names are then
   chosen as before, with every spelling read under that first name.
5. A donor who files two first names that no row links is listed in `data/reports/name_forms.csv` (kind
   `unlinked_first_names`, the forms with their counts, most money first). A `donor_name` row, or a `nicknames` row
   when the two are a short form and its name, takes the donor off the list.

Gone: the slip test (`_is_slip_of`, `_adds_stray_letters`), the count of each first name over the whole file
(`rare`, `everywhere`) and the rank by length. A stranger's filings can no longer change a donor's name (tested).

Rows added to `data/config/words.csv`: `nicknames` BURT/BURTON, PETE/PETER, LOU/LOUIS, LOU/LOUISE. Three rows that
were `nicknames` are two spellings of one name, not a short form: STEPHEN/STEVEN, PHILLIP/PHILIP and
FREDRIC/FREDERICK. Read as short forms they would show STEVEN for RITCHIE, STEPHEN (filed STEPHEN 93 times, STEVEN
once), ROSEDALE (26 and 1) and MENDELL (28 and 2). They are now the list `first_name_spellings`, and
`fec/match/proof.py` reads it once: a short form of one spelling is a short form of the other (STEVE means STEVEN
and STEPHEN, FRED means FREDERICK and FREDRIC, PHIL means PHILIP and PHILLIP), and matching reads the two spellings
as one name, as it did when they were `nicknames` rows. Two first names are linked when they are one name or share
a full name (`first_names_share_a_name`, the one test matching and the report read): DAN and DANNY share DANIEL, ED
and EDDIE share EDWARD, so a donor filing both is not listed. No HAL/HALLEY row: TARR, HAL is one donor by a
verified merge row and is shown as HAL (266 filings to 1).

A given name with no first word (an aside alone, `(BOB)`, or no letter at all) is shown as filed: the first-name
count has nothing to count and changes no spelling. Before this branch `(BOB)` passed and `-` or `.` alone stopped
the run with an IndexError; neither stops it now (tested). No filing of today's file has one.

New column `contributor_name_filed` in the cleaned file: each filing's name as filed after the reviewed corrections,
before the shown name is written. The loader fills a new table `donor_name_forms` (donor_id, name_form, filings,
with a trigram index) from it, so the website can search a donor under every name filed ("also filed as").

Measured on the whole file, with the key cache of 1154e2c (`clean.py`, `geocode.py --cache-only`): no donor key
moved (the cache file is byte-identical, `changes.py` lists no join, split or rename), so the four new rows and the
spelling list join nobody. Against 1154e2c, 50 donors (962 filings, $2,074,420) show another first name, in
`contributor_name` and `contributor_first_name` and no other column, each the form they file most: HAL for HALLEY
(TARR), MITCH, MARTY, STAN, FRANK, DON, DONNY, VIC, JUDY, JUDI and others for the longer form filed less, JAMES for
JIMMY (HABER: JIMMY 23 and JAMES 19 count 42 for JAMES), BENJAMIN J for BENJAMIN (GENET: BENJAMIN 28, BEN 6 and BEN
J once, read as one name, and the middle-name rule keeps the filed initial), JORDAN for JORDON (one each:
alphabetical). A donor filing STEVE and STEPHEN shows STEPHEN, as before this branch (ROSENBERG STEVE 5, STEPHEN 3;
KAPLAN 4 and 2; SIMCOX 6 and 2; WEINSTEIN 6 and 3), and FRED beside FREDRIC shows FREDRIC (TOBIS 14 and 3, ROLLMAN
9 and 3). One changes through that: GOULD, FREDERIC is now GOULD, FREDRIC. He files FRED 2, FREDERIC 2, FREDRIC 1 and
FREDRICH 1; FRED counts for FREDRIC, the spelling of FREDERICK a row names, and no row names FREDERIC, so FREDRIC has
3. He is in `name_forms.csv` (FREDERIC, FREDRIC and FREDRICH are linked by no row): a `donor_name` row, or a
`first_name_spellings` row FREDERIC/FREDERICK measured first, decides. Three take a name of the other form of a
given name, as the donor files it most: GROSSMAN, GABRIEL (GABRIEL 19, GABRIELLE 1, GABRIELE 1), DUCKER, JESSE (6
to 1) and KLEIN, JESSE (4 to 1); all three are in `name_forms.csv` for a person to read. Every donor who files both
BILL and WILLIAM (12) shows WILLIAM, and both BRAD and BRADLEY (5) shows BRADLEY. Against main, on the filings both files hold, 57 donors
(951 filings) show another first word: 49 of these 50 and 8 that earlier branches changed. 6,681 filings have a filed name that differs
from the shown one. Geocode: no address changed, 145,917 of 228,031 rows with coordinates as before.

What the owner should expect of `name_forms.csv` (201 donors): it lists every donor whose first names no row
links, whatever the reason. 75 to 78 rows, by how a slip is counted, are a typing slip of one name beside it (two letters or fewer apart and neither
starting with the other: JEFFREY 303 and JEFREY 17, DENNIS 70 and DWNNIS 5); the name shown is the right one and the
donor stays listed until a `donor_name` row exists. 32 rows show a first word that a longer form filed less starts
with: most are a short form with no `nicknames` row (MITCH, STAN, MARTY, DON, VIC, PAM, CLIFF, RUSS), shown as filed
most, while BILL beside WILLIAM shows WILLIAM because a row links them; a few are another name (GABRIEL beside
GABRIELLE). A `nicknames` row is a matching row too, so each must be measured on the whole file before it is added.

The review (2026-12-16) ran everything again from 1154e2c's key cache and got the same bytes as the engineer: the
cleaned file, `name_forms.csv` and the key cache. All 50 changed donors were read against
`data/raw/contributions.csv`: each shows the first name it files most (the short form counted for its full name
where a row links them), and no column but the two name columns differs. `contributor_name_filed` is never empty;
1,075 donors file under two or more names (at most 6) and `donor_name_forms` would hold 21,797 rows for 20,620
donors. The schema was applied to an empty PostgreSQL 16; the loader itself was not run here (it must run as
`fec_owner`, whose password this machine does not give), so GitHub's `load` job is the proof of the load.

Left for the owner: read `name_forms.csv` from the top (201 donors, most money first) and write a `donor_name` row
where the shown name is wrong, GOULD, FREDRIC first; decide which short forms deserve a `nicknames` row (MITCH,
MARTY, STAN, DON, VIC, PAM, CLIFF, RUSS, ZACH for ZACHARY), each measured on the whole file because it is a
matching row too; and tell the website it can search `donor_name_forms`. Lines in `fec/`: 5,222 before, 5,284
after (+62, where the plan hoped for 60 fewer): the slip code went, and the report, the filed-name column, the
table and the spelling list cost more than it saved. No feature was cut.

## Schema v1.3 (2026-12-16)

The owner's schema v1.3 is the target for `fec/database/schema.sql` and the loader. The database now matches it apart
from `leadership.donor_id` (the owner approved it) and `zcta_county_rel` (it stays, untouched: the `giving` view reads it for the county).

What changed, and what each part did before:

| Part | Before | Now |
| --- | --- | --- |
| `donor_name_forms` | one row per donor and filed name with its filings (21,797 rows), loaded by `load_name_forms`; no view read it | gone, with its index, comment, loader code and test. `contributor_name_filed` stays in the cleaned file and `name_forms.csv` stays a report |
| `donor_employments.previous_self_employed` | false on every row (nothing filled it); two CHECKs and the UNIQUE named it; `v_donor_current_employment` passed it on and `v_donor_profile` wrote Self-Employed as the previous employer when it was true, which never happened | gone. The CHECK keeps a previous employer on a retired row only; the UNIQUE holds the other six columns |
| `donors.identity_status` | loaded from the cleaned file (confirmed or held), with a CHECK and a comment. `v_donor_profile`, and `mv_donor_profile` through it, showed the column; no view filtered, counted or joined on it, `giving` never read it, and the grant is SELECT on every table, with no column grant | gone from the database. The cleaned file keeps it: `clean.py`, `geocode.py`, `changes.py` and the quality gates read it |
| `zip_centroids.fetched_at` | absent | `TIMESTAMPTZ DEFAULT now()`: the time of the load (the transaction's start). `data/reference/zip_centroids.csv` has no date column (zip, lat, lng, source) |

Why the held filings can lose the column (the owner: held filings are a matter between us and are loaded anyway):
measured on the cleaned file, the 86 held filings have 22 donor keys of their own and none of them is a key of a
confirmed filing, so in the database each stands as its own donor and adds to no one else's total.

Measured: two loads of the same cleaned file into PostgreSQL 16, before (72b3161) and after, compared relation by
relation on the columns both have. Every table and view holds the same rows (addresses 27,909, contributions
228,031, donor_employments 28,517, donors 20,620, giving 228,031, mv_donor_profile 20,620, leadership 168,
zip_centroids 34,123 and the rest), except the table `donor_name_forms` (gone), the columns `identity_status` (donors,
v_donor_profile, mv_donor_profile) and `previous_self_employed` (donor_employments, v_donor_current_employment), and
the new `fetched_at`, the same load time on all 34,123 rows. The cleaned file and the reports are byte-identical:
`clean.py` was not touched.

The review loaded both versions again into PostgreSQL 16 and found the same: 19 relations equal on their shared
columns, 0 rows of `donor_employments` joined by the narrower UNIQUE (28,517 both times; `previous_self_employed` was
true on 0 rows), 22 donors `held` and 20,598 `confirmed` in the earlier `donors` table, 86 held filings ($74,369) under
22 keys, 0 of them a key of a confirmed filing. Lines in `fec/`: 5,284 before, 5,276 after (-8, where the plan hoped
for 30: what went was mostly SQL, which is not counted).

Left for the owner: the database no longer says which donors are held, so the website and the chatbot show the 22
(the joint names, HEALTH, GOOD, POLITICAL NETWORK, SEATTLE) like any donor and count their $74,369 in totals by
state, county or committee; only `data/output/contributions_cleaned.csv` tells them apart. No schema v1.3 file is in
the repository: the schema follows the list of the plan, so `fetched_at` allows NULL (the loader fills every row); say
if v1.3 has it NOT NULL. The search "also filed as" has no table now.

## Leadership not linked to donors (2026-12-16)

The owner asked for the `leadership` table exactly as in his schema v1.3: no `donor_id`. He does not need the
donations to show who is a leader or a key accomplice. `donor_key` left `data/reference/leadership.csv`, the
`donor_id` column left the table, and the loader no longer maps keys or stops on a key the cleaned file lacks.
The cleaned file does not change; the database differs only in that column (168 rows, the same people,
committees, texts and images).


## Company-name pairs judged by the reviewer (2026-12-16)

The owner asked that the reviewer take the best decision on the 163 pairs of `employer_spellings.csv`, as he would, and
that nothing in doubt be joined. Four readers read each donor's filings (and, where needed, company pages); a
skeptical reviewer kept a `spelling` only where no reasonable reader would see two organizations or a unit of
one. The verdicts, with reasons and sources, are in the git history (commit ace12d2, `docs/employer_pairs_2026-12-16.csv`).

| Verdict | Pairs | Row written |
| --- | --- | --- |
| spelling (one company) | 96 | `spelling`, for that donor only (`anchor_sub_id`) |
| apart (two organizations, a unit, a renamed firm, glued text) | 17 | `apart`, for that donor |
| unsure | 49 | none: the names stay apart and the pair stays in the report |
| spelling to a name the pair does not hold (TURNKEY STAFFING) | 1 | none, held as unsure |

Each row's source says it was judged by a model on the owner's instruction and not read by him. Two earlier rows of
one donor whose name a new row renamed again (LNC to LNC LLC, EMA INV and its slips) point to the last name, so no
rule leads to another. Measured against the commit before: 396 filings of 92 donors take the joined company name,
1 previous employer changes, no donor key, join or split changes, and the report goes from 163 pairs to 46.

## Branch 25: a simpler load (2026-12-16)

The owner: the least complexity; nobody minds waiting during a night load, which takes under 3 minutes. So the
load stays one transaction with `execute_values` (no staging table, no COPY, no schema swap, no table of runs), and
only what made it complex or patched went.

| Before | After |
| --- | --- |
| Each insert returned its IDs (`RETURNING`), read back into dicts keyed by text tuples (`row_keys`) | Each table's ID is its row number after sorting by its natural key (`numbered`), set before the insert; foreign keys are matched in pandas (`ids_of`) |
| Committee IDs in file order (AIPAC 1), addresses in an order mixed from filings and offices | Committees by short name (AIEF 1, AIPAC 2), addresses by their five columns, links by donor and address, employments by their six columns |
| `case_stored_text` rewrote the capitals with an `UPDATE` per table after the load (a step repairing the insert) | `insert_rows` writes the capitals as it inserts (`CASED_COLUMNS` of `display_names.py`) |
| No check of what was loaded | `check_loaded_totals`: count and sum of the contributions per committee and cycle equal the cleaned file, else the transaction rolls back |
| A loader error was a traceback | `RuntimeError` or `ValueError` in the transaction: `logger.error`, roll back, exit 1 |

SERIAL stays the column type; the loader writes the ID and then moves each sequence to the largest ID
(`set_id_sequences`, read from the schema, so no list of tables in code).

Measured on PostgreSQL 16 with the committed cleaned file (228,031 filings, 20,620 donors): the old and the new code
loaded into two empty databases give the same content in all 18 tables and views, compared on every column that is
not an ID, and in five joins that name each link by its content (employer office, donor address, employment,
contribution, leadership); every sequence ends at the same value. Two loads of the new code give the same IDs in
every table; only `zip_centroids.fetched_at` (the time of the load) differs. Load time: 19 s before, 17 to 18 s
after. The cleaned file and the reports do not change (`changes.py`: no change). Lines in `fec/database`: 524
before, 531 after; in `fec/`, 5,269 before, 5,276 after. The plan hoped for 40 fewer: the check before COMMIT, the
sequence step and the clean stop are new lines, and the numbering and matching in pandas take about what the
returned IDs took.

Review, the same day, on three fresh databases: the old code once and the new code twice. Content equal in 23 of 23
comparisons; the two new loads equal in every ID (18 of 19 tables and views, `zip_centroids.fetched_at` apart);
the 106,583 filings of committees and organisations have no employment row in both, as before; the next donor ID
after the load is 20,621. A load whose totals were made to differ stopped with exit 1 and left the 228,031 filings
of the load before it in place. Loads took 20 s (old) and 17 and 18 s (new). `clean.py`, `geocode.py --cache-only`
and `changes.py --base 4cd1cc0`: no change; no address lost its map point.

Left for the owner: the IDs of this load differ from the last one made with the old code (AIPAC was committee 1 and
is 2), so anything outside the database that kept an internal ID must be read again by `donor_key`, `sub_id` or the
committee's short name. GitHub's `load` job runs on the push of this branch. The line count did not go down.

## Branch 26: the loader does not clean (2026-12-16)

The owner: the cleaned file is the last stage of cleaning; a loader that cleans again means the cleaning is not
finished. Every step of `fec/database` that changed a value was listed and moved, but one.

| Loader step until now | Where it is now |
| --- | --- |
| `offices_under_reviewed_names`: company offices under the reviewed spelling, the reviewed name's primary kept | `clean_employer_offices` in `fec/clean/work.py`, run by `clean.py` |
| `publishable_offices`: the primary office with a place and a publishable trust, in `standard_address` form | the same function; written to `data/output/employer_offices_cleaned.csv` (8,171 companies the filings name) |
| `check_employer_locations`: one primary office per named company, known trust | the same function: `clean.py` stops before it saves anything |
| `ADDRESS_TRUST_VALUES`, `PUBLISHABLE_ADDRESS_TRUST`, two word sets in code | list `address_trust` of `words.csv`, `means` `publish` or `withhold` |
| `load_donors` gave an organization with no last name its whole name | `_align_donors` writes it into `contributor_last_name` where it empties the person boxes of an organization |
| `load_leadership` lowered and checked the flags and committees | `check_leadership` in the loader's input check, gates style (`LEADERSHIP_CHECKS`), before the database is touched; a flag must be written `true` or `false`, as all 168 rows are |

Left in the loader: the display capitals (`cased_name` at insert). The plan asked to write them into the cleaned
file, with the readers of that file fixed at their root, or to stop and say why. Stopped: four stages read the
cleaned file's uppercase text as text, and each would need a second, cased reading of a value it now reads once.
`geocode.py` keys its cache by the address text: with cased streets and cities, 3 of the 19,308 cached addresses
would still be found (measured), and the `left_as_filed` rows of `address_rules.csv` and the house-number reading
of the address review are uppercase. `categorize.py` compares the cleaned occupation with the occupation box as
filed (114,946 filings would read as "shown otherwise" and never be asked). `changes.py` reads proof on the
streets with `street_reading`, whose words are uppercase. Re-keying the geocode cache, which holds paid lookups,
is not a simple change. Capitals are how the website shows a name, not what the name is; the USPS standard form
the cleaning writes is uppercase.

Measured: `clean.py` with the key cache of `main`, `geocode.py --cache-only`, `changes.py --base d4759d3`: one
column changed, `contributor_last_name`, in 106,583 filings of 691 committees and organisations (106,287
COMMITTEE/PAC, 296 ORGANIZATION), each from empty to the filing's `contributor_name`; no other cell, no report, no
donor key, no map point. Loaded into two empty PostgreSQL 16 databases (the old loader on the old cleaned file,
the new loader on the new files): every table and view equal by content, IDs resolved to what they name, apart
from `zip_centroids.fetched_at` (the time of the load). Lines: `fec/database` 531 to 479, `fec/clean` 1,836 to
1,891, `fec/common.py` 9 more; `fec/` 5,276 to 5,288. The plan hoped for 40 fewer: the code moved rather than
went, and the leadership checks became one named check per rule.

Review of the same day: the diff was read whole and every check run again (ruff, 242 tests, `clean.py` with the
key cache of `main`, `geocode.py --cache-only`, `changes.py`, the two loads). The cleaned file and the offices file
came out byte for byte as the engineer's; all 106,583 changed cells were checked by script (empty before, the
filing's own `contributor_name` now, no organisation left without one) and twelve read beside the raw file
(BELLFORMISSOURI, WESLEY MR is BELL FOR MISSOURI by its reviewed name row). The two databases are equal in all 19
tables and views; `zip_centroids` is equal once the load time is left out.

Left for the owner: (1) the display capitals are the one value the loader still changes. Moving them means writing
the geocode cache again under cased keys, or keeping the cleaned file uppercase and calling capitals a matter of
display; the owner chooses. (2) `leadership.csv` flags must now be written `true` or `false` and `is_primary` of
`employer_locations.csv` `True` or `False`, exactly; every row is today, another spelling stops the run and names
the row. (3) `data/output/employer_offices_cleaned.csv` is committed with the cleaned file, and GitHub's `full-run`
job fails when it differs from what `clean.py` writes.


## Review files decided by the reviewer (2026-12-16)

The owner asked that the reviewer decide every item left in the review files, as he would, and that nothing in doubt be
changed. the reviewer read each case (the donor's own filings, and FEC or public pages where it says so); its final
verdicts, with their reasons and sources, are in `docs/case_reviews_2026-12-16.csv` (1,086 cases). A verdict is
written as a row of `data/rules/` only where the owner's rules let a model's reading stand; every such row's source
says "judged by an automatic reading on the owner's instruction of 2026-12-16 [...], not read by the owner", followed by
the reason and the sources.

A model never merges or separates donors, and only a `merge_keys` row may wait as a proposal. So the identity
verdicts join and separate nobody: a "one person" verdict is a `merge_keys` row with `review_status` `proposed`
(the reviewer's reason in `evidence`), listed in `identity_proposals.csv` as `proposed_merge` until the owner reads it
(`verified_web` or `verified_fec` then joins the pair, deleting the row leaves it apart). A "two people" verdict
writes no row: it stays in the decisions file and the pair stays in the report. Some "one person" verdicts are not
proof by this project's standard (COOPER, WAYNE of Greenwich CT and Jaffrey NH: an employer shared across two
states; MEYERS, THOMAS of FL and MN), and 115 of the 192 cite no page: the owner reads each before it joins.

| Report | Verdict | Cases | Row written |
| --- | --- | --- | --- |
| `identity_proposals.csv` | one person | 192 | 177 new `merge_keys` rows, `proposed`; the 15 rows already `proposed` stay so, their source gains the reviewer's reading |
| | two people | 58 | none: the verdict waits in the decisions file for the owner |
| | unsure | 192 | none |
| `name_forms.csv` | the full name | 38 | `donor_name` row with that name (DONNY to DONALD, VIC to VICTOR) |
| | the shown name | 161 | `donor_name` row with the name as shown |
| | unsure | 2 | none (FUTROVSKY, TARR) |
| `occupations.csv` rows not read by a person | kept | 334 | the source gains "read and kept by an automatic reading" |
| | unsure | 4 | none |
| `foreign` rows of `address_rules.csv` | kept | 12 | the source gains the same note |
| `new_occupations.csv` | a category | 1 | MANAGING MEMBER/CO-FOUNDER, EXECUTIVE / C-SUITE |
| | unsure | 3 | none |
| `address_review.csv`, `two_streets` | one house | 70 | 111 `fix` rows, one per filing (`match_sub_id`), for 66 houses; 4 not written (below) |
| | two places | 4 | a `left_as_filed` row |
| | unsure | 15 | none |

Open for the owner: the project rules says a model "never reads a name or an address". The 199 `donor_name` rows (38 of
them change a shown name), the 111 address `fix` rows and the rewritten earlier row for 143 BEAR'S CLUB DR
(2026-10-02, now 143 W BEARS CLUB DR) are a model's reading of names and addresses, written as reviewed rows on the
owner's instruction of 2026-12-16. They need his confirmation in his own words before a merge, and the project rules must
then say what holds; until then they can be deleted without touching anything else.

A ZIP slip (the same street under two ZIPs) is written as a `fix` row that writes the ZIP the reviewer named; the city
then follows the house in the pass by donor. Four houses were not written: 249 HOMEWOOD RD (the reviewer's own reason leaves
the right ZIP in doubt); FRANKEL, DOVID (seven filings carry the valid Manhattan ZIP+4 10022-1620, so moving them to
WEST HEMPSTEAD 11552 is a doubt); 7241 ARCADIA CT (TANSMAN, AVI) and 1400 POST OAK BLVD (FEIN, MARTIN), where the
slipped ZIP is the one proof that joins the donor's other address, so the row would split a donor. They stay in
`address_review.csv` for the owner.

Measured against the commit before (433183f), on the whole file: no donor key and no identity status changes (0
joins, 0 splits; `donor_keys.csv` unchanged). 38 donors show another name (559 filings), all by the name rows. 115
filings of 66 donors take another street, unit, city or ZIP: 111 by their own row, 4 that follow their house in the
pass by donor (IZOWER's unit PH 3 as UNIT PH-3, MENDELL's 143 W BEARS CLUB DR); no filing loses its map point, 16
gain one and 86 take the point of their new spelling. One filing takes a category (MANAGING MEMBER/CO-FOUNDER).
No employer, previous employer, employer status or office changes. Reports: `identity_proposals.csv` 442 to 442
(`proposed_merge` 15 to 192; `no_shared_proof` 402 to 238, `proof_refused` 23 to 11, `proof_not_joined` 2 to 1),
`name_forms.csv` 201 to 2, `address_review.csv` 120 to 49 (`two_streets` 89 to 19, `no_map` 31 to 30),
`new_occupations.csv` 4 to 3, `employer_spellings.csv` 46 to 46. `changes.py` against 433183f and against `main`
exits 0.


## Review of the reviewed rows, branch 27 (2026-12-16)

The reviewer read the whole diff of branch `review-rows` against 433183f and ran every check again: `ruff`,
242 tests, `clean.py` with the key cache of `main`, `geocode.py --cache-only` (the output came out byte for byte as
the engineer left it), `changes.py` against 433183f and against `main` (both exit 0).

What was read against `data/raw/contributions.csv`:

| Kind of change | Read | Found |
| --- | --- | --- |
| Donor key, identity status | all 228,031 rows | none changes; the 234 `proposed` rows join nobody |
| Shown name | all 38 donors | each new first name is one the donor filed (VIC 66, VICTOR 16; FRANK 18, FRANKLIN 1) |
| Street, unit, city, ZIP | all 115 filings, the filed addresses of 23 donors in full | each takes the form the donor files most at that house; none changes a donor key |
| Map point | 102 filings | 16 gain a point, 86 take the point of the new spelling, none loses one |
| Category | 1 filing | AUSPITZ, REUBEN, MANAGING MEMBER/CO-FOUNDER, as the reviewed rows of the same words |
| Old rows of `data/rules/` | every cell | only `source` changes (334 occupations, 12 `foreign` rows, 15 `merge_keys` rows), and the street of the 143 BEAR'S CLUB DR row |

Where the branch leaves the spec, on purpose: a model never merges or separates donors, so the 192 "one person"
verdicts are `proposed` rows, not `verified_*`, and the 58 "two people" verdicts write no `separate` row. Four of
the 70 houses are not written (reasons in the section above).

Left for the owner:

1. The 199 `donor_name` rows and the 111 address `fix` rows carry `verified_fec` or `verified_web` because the
   file allows no other status for them, but a model read them, not a person; their source says so. the project rules says
   a model "never reads a name or an address". They wait for the owner's word, and can be deleted alone.
2. `name_forms.csv` (201 to 2) and `address_review.csv` (120 to 49) no longer list what the reviewer decided: the
   verdicts are in `docs/case_reviews_2026-12-16.csv`.
3. Some single filings moved to the donor's usual street had a valid ZIP+4 of their own (36 TILLOU CT, 9300 SW
   63RD CT, 40 COVE RD, 143 BEARS CLUB DR): the reviewer read each as a slip between filings of the usual street.
4. the project rules was not edited on this branch. It still says 73 proposed `merge_keys` rows (there are 234, of which
   192 are listed as `proposed_merge`) and 201 donors in `name_forms.csv` (now 2).
5. The 192 proposed joins, the 58 "two people" verdicts and the 4 houses, each to be read.

## The owner's reading of the reviewer's review (2026-12-16)

The owner asked that a join carry a link to what proves it. Of the reviewer's 192 "one person" verdicts, 77 cite a page:
47 a professional, official or news page (`verified_web`) and 30 the FEC's own filings (`verified_fec`). Those now
join (75 earlier donors, 1,183 filings, $5.51M; two pairs were already one donor). The 115 decided from the filings
alone stay `proposed` and join nobody until a page proves them (the FEC API, with the owner's key, can give the
filings to every committee). The 58 "two people" verdicts are `separate` rows. Every source the reviewer wrote reads
`reviewed: <reason> <link>` with no date in the text (the `reviewed_at` column holds the day the file requires).
HEALTH, GOOD is Good Health Inc., a pharmacy licensed at the filings' address (California Board of Pharmacy,
https://www.pharmacy.ca.gov/enforcement/fy1920/ac196863_rph46795): two `name_fix` rows load it as the organization
GOOD HEALTH INC and its hold went, so 84 filings are held. `changes.py --base main` exits 0.

## Branch 28: no needless arguments (2026-12-16)

The owner asked that every argument, conversion, copy, wrapper and parameter earn its place, with the output
byte-identical. Ruff now also checks `FURB` (refurb) and `PD` (pandas-vet) beside `SIM`, `C4`, `PIE`, `RET`, `UP`
and `PERF`, which were already on; `PD008` stays ignored (pandas documents `.at` for one cell). Every finding was
fixed by hand: `.iat[0]` is `.iloc[0]`, `re.S` is `re.DOTALL`, `.values` is `.to_numpy()` and `.nunique() == 1` is `len(set(...)) == 1` in the tests.

What went, read line by line in `fec/` (5,288 lines before, 5,257 after):

| Kind | Count | Examples |
| --- | --- | --- |
| Conversion of a value already of that type | 30 | `str(donor)` on a donor key; `.astype(str)` on employers that are text; `pd.to_numeric` on amounts and periods `read_pipeline_csv` reads as numbers |
| Repeated strip, upper or fill | 24 | `upper_text(...).str.strip()`; `.fillna("").astype(str)` before `upper_text`; `stripped_text` on a status `read_work` writes |
| Copy of a frame never changed, or a subset (pandas 3 copies on write) | 4 | `df.loc[~abroad].copy()`; `.copy()` after `drop_duplicates`; `cleaned[...].copy()` before one new column |
| A step that repeated a later one | 1 | `_read_filings` tidied the state, which `standardize_addresses` and `mark_foreign` write again for every filing |
| Wrapper, parameter or branch not needed | 9 | `_strip_periods`, `to_rows` and `_employers_of_confirmed_donors` inlined; `rule_paths(folder)` and the `named_filings` default only tests used; `parse_args(sys.argv[1:])`; the empty-frame branch of `_filed_types` |
| Same computation twice | 4 | `streets.map(read)` in `_proof_columns`; `street[named].unique()` and `right_place.str.split` in the address pass; the `_CONFIGURED` check in `get_logger` |
| Default passed again, or `.get` on a column the file always has | 6 | `keep="first"` in `drop_duplicates`; `committee.get("committee_number")`; `row.get(f"city_{side}")` in `_separate_place` |

Kept on purpose, after measuring: `.astype("str")` on the ZIP in `mark_foreign` (without it a missing ZIP is
`pd.NA` and `held_groups` fails), `.astype(object)` on reviewed names in `read_names` (an empty frame otherwise has
no `.str`), `encoding="utf-8"` on every `open` (Python's default follows the machine's locale), `strict=` on every
`zip` (PEP 618), and `kind="stable"` on the four sorts that keep it: in `numbered` and `load_addresses` the order of
equal keys decides which row is kept or numbered first, in `_offices_under_reviewed_names` it keeps each company's
own primary office before a joined one, and the employer spellings report keeps pairs in the order they were found.
The quality gates still strip and read numbers as text, since the loader runs them on a CSV it has just read.

Measured: `clean.py` and `geocode.py --cache-only` with the key cache of the commit before write the same bytes
(output, reports, key and map caches); `changes.py --base` that commit says "No change."; a load into PostgreSQL 16
gives the same rows in every table but the load time in `zip_centroids.fetched_at`; 242 tests pass.

The review (same day) ran the checks again and compared the reports folder too, which git does not track: the base
commit was run in a second checkout and every file of `data/` is the same. The same bytes on today's filings do not
show what a new filing would do, so the 10,166 filings of the golden sample were run through both versions with a
third of them changed in one box: lowercase, title case, spaces around, two spaces inside, emptied, each box in
turn, and every state lowercase or padded. Both versions gave the same output every time but one: a filing the FEC
codes as a person (`IND`) with no name in any box ran before and stopped this branch with an `AttributeError` in
`normalize_name`, which had lost its `str(name or "")`. `build_profiles` now reads the profile's name from the
filled name it already holds (the `filed_name` column, a second copy of it, went), and that filing gives the same
output as before. The two loads were made again: the 13 tables and 5 views hold the same rows.

Left for the owner: the spec expected about 100 lines and 31 went; nothing else was needless without cutting a
feature. A filing coded `IND` with no name at all is still written as a confirmed donor with an empty name and no
gate stops it (0 of 228,031 filings today; it was so before this branch): a gate for it is a choice, not a clean-up.
`data/reports/house_spellings.csv` on a machine that ran an older version is a leftover no command writes.

## Branch 29: clear names and structure (2026-12-16)

The owner asked that anyone who opens the code to change something can find the place, and that a usual change
touch one place. Output byte-identical; nothing was decided differently.

What changed, by kind:

| Kind | Change |
| --- | --- |
| Paths | Every path constant moved from `common.py` to `fec/paths.py`, named for what the file holds: `RAW_CSV` is `RAW_FILINGS`, `CLEANED_CSV` `CLEANED_FILINGS`, `EMPLOYER_OFFICES_CSV` `CLEANED_OFFICES`, `DONOR_KEYS_CSV` `DONOR_KEYS_CACHE`, `GEOCODE_CACHE_JSON` `GEOCODE_CACHE`, `SCHEMA_SQL` `DATABASE_SCHEMA`, each report `<NAME>_REPORT`; new `ENV_FILE`, `LEADERSHIP` (read by `read_load_input`), `STATES`, `OUTPUT_DIR`. `CLEAN_COLUMNS` is `CLEANED_COLUMNS`. The loader's reference tables are still read as `REFERENCE_DIR / <table>.csv`: the table name is the file name, one loop |
| Imports | The project's own code is imported as modules (`from fec.clean import work`, then `work.read_work`), at the top of the file, absolute; no file imported a name through another module that re-imports it, so no import had to move for that. Ruff `TID252` with `ban-relative-imports = "all"` (https://docs.astral.sh/ruff/rules/relative-imports/); `tests/test_imports.py` checks the module form and that no import sits in a function (the tests held 60 such imports; none was needed to break a cycle). `banned-module-level-imports` was not set: it names modules to keep out of the top of a file, and none has to be |
| File names | `fec/match/names.py` is `fec/match/donor_names.py` and `fec/database/pipeline.py` is `fec/database/load.py`: with modules imported by name, `clean/pipeline.py` would have had two `names` and the loader would have read `pipeline` for two files |
| Order | In every file but `common.py` and `paths.py`: constants, then `main`, then the functions in the order the run first calls them, each private helper below its first caller (measured from the six commands, so a function used by an earlier stage sits where that stage reaches it) |
| Function names | One rule, written in the project rules: every function name starts with a verb (`read_`, `load_`, `apply_`, `clean_`, `list_` for a report's rows, `find_` for matching rows or values, `get_` for one value computed from the arguments, `build_` for a new frame or object), and a yes-or-no function is the question (`is_`, `are_`, `has_`, `can_`, `may_`, `needs_`, `share_`, or a verb of the subject: `differ_`, `repeats_`). Only `main`, `__init__` and `logging.Formatter.format` keep the name Python gives them. 136 function names of the base renamed (106 of them after the first review), among them: `numbered` `number_rows`, `ids_of` `find_ids`, `status_word` `read_status_word`, `held_groups` `find_held_groups`, `proof_strength` `rank_proof`, the report builders `list_new_occupations`, `list_employer_spellings`, `list_identity_proposals` (was `identity_proposals`), `list_name_forms`; `words`, `ordered_words`, `word_map`, `word_rows` are `get_words`, `get_ordered_words`, `get_word_map`, `get_word_rows`; `rows_of` `select_action_rows`; `street_reading` `get_street_reading`; `city_is_in_zip` `is_city_in_zip`; `standard_street`, `standard_city`, `standard_address` `standardize_*`; `nominatim` `ask_nominatim`, `census_batch` `ask_census_batch`; `raw_row` `build_raw_row`; `proof_of_filings` `collect_proof`; `middle_names_conflict` `has_middle_name_conflict`; `filings_kept_apart` `are_filings_kept_apart`; `UnionFind.union` `UnionFind.join`; `cased_name` `case_name`; `filled_text`, `stripped_text`, `upper_text`, `upper_single_spaced` `fill_text`, `strip_text`, `uppercase_series`, `uppercase_text` |
| Variable names | `cur` and `conn` are `cursor` and `connection`; a `Rules` object is `reviewed_rules`, an `IdentityRules` one `identity_rules`, so neither hides the module `rules` or `keys`; `norm_name` is `name_key` |
| Values in function bodies | Moved to a named constant at the top of their file: the slip lengths of matching (`proof.SHORTEST_FIRST_NAME_COMPARED`, `SHORT_FORM_LETTERS_LESS`, `SHORTEST_SURNAME_COMPARED`, `SURNAME_EDITS_ALLOWED`, `phases.SHORTEST_NAME_WORD`, `MOST_EXTRA_SURNAME_WORDS`), of company names and work boxes (`work._SHORTEST_NAME_WITH_A_SLIP`, `_SHORTEST_NAME_WITH_TWO_SLIPS`, `_SHORTEST_STATUS_TEXT`, `_LONGEST_TEXT_NAMING_NOTHING`, `names._FEWEST_LETTERS_OF_A_FILED_EMPLOYER`), of words (`common.SHORTEST_WORD_WITH_TWO_SLIPS`, `SHORTEST_INITIALS`, read by `addresses` and `work`), of addresses (`addresses.LONGEST_SHORT_FORM_DROPPING_CONSONANTS`, `SHORTEST_CITY_WITH_A_SLIP`, `FEWEST_LETTERS_OF_A_PLACE`, `SHORTEST_PLACE_TEXT` for the three tests of a place text, `STREET_WORDS_BEFORE_THE_PLACE`, `SHORTEST_ZIP_START`, `SHORTEST_NAME_IN_A_STREET_BOX`), the gate's 60 days (`pipeline.MOST_DAYS_DATED_AHEAD`, also in the gate's text), the key length (`keys.KEY_LENGTH`), the pull's timeout, user agent, requests per minute and replaced-file columns, the model's answer length and beta, the contributions columns of the loader, and the ten sub_ids a `changes.csv` row shows (`show_sub_ids`, once, where four places sliced them). Slices of a list by position became named lists: `addresses.MATCH_TEXT` (was `MATCH[:4]`), `common.OFFICE_ADDRESS_COLUMNS` and `OFFICE_POINT_COLUMNS` (were `OFFICE_COLUMNS[1:6]` and `[6:]`). The sentinel 99 of `read_status_word` is `math.inf` |
| Arguments | A function takes the field it reads: `read_load_input` the named filings, `list_employer_spellings` the company names, `changes.list_joins`, `list_status_changes`, `list_new_places` and `_group_reviewed_joins` the reviewed merges (`identity_rules.merges`), `proof.list_identity_proposals` the proposed merges. `list_splits` keeps the whole `IdentityRules`: `are_filings_kept_apart` reads its separations |

Values left inside a body, and why: a fact of a format, not a choice (a ZIP5 is five digits, a ZIP+4 nine, a date
ten characters, an HTTP status 403, 404, 429 or 500, a name pair two words, `[0]` and `[-1]`), and the number of
examples a log line shows (`[:5]`, `[:3]`), which changes no output.

Step 1, a fresh read for what branch 28 missed. Measured with a scan of the syntax tree of every file of `fec/`:
0 calls pass an argument equal to its default; 8 functions are one call (`fill_text`, `strip_text`,
`uppercase_series`, `is_abroad`, `_strip_punctuation`, the three `_find_unreadable_*` gates), each doing its own
work, kept. Every `.copy()`, `astype` and `fillna("")` was read: `raw.copy()` and `matched.copy()` keep a frame a
later step reads unchanged, `sub_id` turns the `string` dtype into text as the One style rule says, the rest fill a
column that can be empty. Nothing was found to remove. The 99 lines the first build removed (5,257 to 5,158) came
from the import blocks: 358 import lines became 148 (module imports), less the 44 lines of `fec/paths.py` and about
67 lines that ruff wraps where a name now carries its module. The second build adds 60: the 33 lines of the new
constants and their comments, and lines ruff wraps under the longer verb names.

The map of the code and where each usual change goes is `docs/code_map.md`. Adding a column to the cleaned file
and the database still touches four places (the column list, the step that fills it, the table in `schema.sql`,
its load in `tables.py`): each is a different fact, so none was merged. `keys.are_filings_kept_apart` is defined
in matching and read only by `changes.py`: it reads the `separate` rows as matching does, so it stays beside them.

Left for the owner and the orchestrator:

- The newcomer test (a fresh agent with only the code and the map, asked twelve questions) is not done: it needs a
  second agent this session could not start. The map answers the twelve in its last two tables, checked by hand.
  Run it once the branch is committed.
- CI's `load` job runs on the push; a red check means the branch is not ready to merge.

The review (2026-12-16) read the change function by function: each of the 330 functions of `fec/` was paired with
its form at 8a3ee68 and compared after undoing the renames. What is left is the list above and nothing else: 137
function names, the variable names, the module prefixes, the new constants holding the values the bodies held, and
the narrower arguments. Three bodies are worded anew with the same result (`may_first_names_match`,
`is_surname_variant`, `_is_slip`), and `read_status_word` starts from `math.inf` in place of 99. The base commit
was run beside the branch: the two cleaned files, the key cache, the map cache and the six reports of
`data/reports` are byte-identical. The load was compared in a throwaway PostgreSQL 16 set up as CI does: the 13
tables, 5 views and the materialized view hold the same rows under both commits, IDs included (228,031
contributions, 20,544 donors, 9,900 employers); only `zip_centroids.fetched_at`, the time of the load, differs.

Measured: `fec/` 5,257 lines before, 5,218 after (39 fewer); 243 tests pass; ruff check and format pass. With the
key cache of `main`, `clean.py` and `geocode.py --cache-only` write byte-identical `contributions_cleaned.csv`,
`employer_offices_cleaned.csv`, `donor_keys.csv`, `geocode_cache.json` and reports; `changes.py --base 8a3ee68`
says "No change.": 0 cells changed.

## Branch 30: the entity type is the FEC's code (2026-12-16)

**The backfill.** 203,931 of the 228,031 filings of `data/raw/contributions.csv` had been pulled before the raw file
kept the FEC's entity type, contributor ID and image number. `pull.py <committee> --period <year>
--fill-source-fields` (`fill_source_fields`) asks the same FEC pages as a pull, through the same reader
(`iter_pages`, `fetch_page`, the same rate and retry rules), and fills those three columns, and nothing else, of the
saved filings that lack them, by sub_id. It saves every 50 pages and asks only for filings dated on or before the
newest one still empty, so a stopped run starts again where it stopped (this one was stopped three times by the
session's time limit, and waited twice for the FEC's hourly limit). Run on 2026-12-16 for the ten committee periods: all 203,931 filled,
none the FEC no longer lists. Checked against the file before: no other cell of any row changed, no filled cell was
written over, the row order is the same. The FEC gives no contributor ID for 45,112 filings (people); it gives an
entity type and an image number for every one. Codes now: IND 121,454, CCM 104,530, PAC 1,753, ORG 292, COM 2.

**The classifier went.** `read_names` takes a reviewed row (`name_fix` or `entity_type` with a type), else the FEC's
code of that filing (`fec_entity_types` of `words.csv`; CAN is a person). Gone: `_get_filed_types`,
`_find_company_evidence`, `is_committee_name`, the spread of one filing's code to every filing of the same name, the
`is_individual` flag (nothing else read it), `LEGAL_FORMS_NEVER_WORDS`, and five word lists (119 rows of `words.csv`:
`organization_words`, `committee_words`, `committee_word_endings`, `office_words_after_name`,
`legal_forms_also_words`). A filing with neither a code nor a reviewed type now stops `clean.py` at the gate "every
filing has an entity type", and every failing gate names its first five sub_ids. None does today.

**Measured against the commit before (950c064), with its key cache.** The classifier and the FEC agreed on all but
three filings:

| Filing | Filed | FEC code | Before | Now | Why |
| --- | --- | --- | --- | --- | --- |
| 4072320241978428552, LEVELFIELD, New York, $2,106.48 to UDP | no employer, no occupation | ORG | committee | organization | the FEC is right: a company, not a committee. Same donor key |
| 4102420231807009795, KAHAN TRUST, DAVID, Troy MI, $1,000 | NOT EMPLOYED | IND | organization (DAVID KAHAN TRUST) | unchanged | the reviewed `name_fix` row says "a trust filed in person-name order" and renames it, but gave no type: the classifier gave it. Read as a person, the renamed name has no comma and the shown name then depended on row order and the key cache (three invariance tests failed). Its `entity_type` is now written in that row (ORGANIZATION), which keeps what the row decided; no row was added |
| 4062420241962022358, SUNPAC, SUNPAC, Coral Gables FL, $5,000 (2024-05-03) | NOT EMPLOYED | IND | SUN POLITICAL ACTION COMMITTEE, committee | a person, SUNPAC, SUNPAC, NOT EMPLOYED, a new donor key (dce33a545245) | the classifier read a committee, cut ", SUNPAC", and the reviewed `name_fix` row of the name SUNPAC (C00378216) named it. The FEC codes this one filing IND; the other 42 filings of the committee are PAC. Not changed: one filing split from the committee (43 filings, $92,900), and `changes.py` stops on it |

For the owner: SUNPAC, SUNPAC is very likely the committee SUNPAC filed in a person's two boxes (same name, same city,
the committee's own name in both boxes). A `name_fix` row naming filing 4062420241962022358 with `canonical_name` SUN
POLITICAL ACTION COMMITTEE and `entity_type` COMMITTEE/PAC would join it back; leaving it gives $5,000 to a person
named SUNPAC.

Five `entity_type` rows now restate the FEC's own code (MANZANITA ACTION FUND, UNITED ASSOCIATION POLITICAL ISSUES
FUND, the NON FEDERAL POLITICAL EDUCATIONAL FUND of the building trades, AMERICAN ISRAEL PUBLIC AFFAIRS COMMITTEE,
HDS HERCULES: each ORGANIZATION, each coded ORG): deleting them changes no cell. They were kept, as reviewed rows; the
other seven typed rows change one filing each.

Lines of `fec/`: 5,218 before, 5,215 after. The classifier and its readers went (52 lines of `names.py`, 1 of
`common.py`); the backfill added 47 to `pull.py` (the command, `fill_source_fields`, and the query and the source
fields now read once for both uses) and the gate 2 to `pipeline.py`. Every filing now carries the FEC's code and
every new pull writes it, so `fill_source_fields` has no further use: removing it and its option would take about 40
lines more, the owner's choice. The golden sample's raw rows took the same three columns from the raw file; its
expected output did not change.

**Review of branch 30 (2026-12-16).** Run again from the commit before (950c064) with its key cache: ruff clean, 245
tests pass, `clean.py` and `geocode.py --cache-only` give the same cleaned file and key cache as reported, byte for
byte. The raw file against the one of 950c064, cell by cell: 228,031 rows in the same order, 203,931 entity types,
163,017 contributor IDs and 203,931 image numbers filled, 0 cells written over, 0 other cells changed; the golden
sample's raw rows carry the same three values as the raw file (0 of 10,166 differ). Six filings asked again from
the FEC by image number (the three of the table and three drawn at random) give the same code, contributor ID and
image number as the file. A filing with its code blanked in the sample reaches the gate, which names it. The
cleaned file differs from 950c064 in 2 rows ($7,106.48): LEVELFIELD (type, category and status, same key) and
SUNPAC, SUNPAC (name, last name, occupation NOT EMPLOYED as filed, type, category, status, a new key); no address
changed, so no map point was lost.

What waits for the owner:

| What | Numbers | The choice |
| --- | --- | --- |
| SUNPAC, SUNPAC (4062420241962022358) | 1 filing, $5,000, split from the committee's 43 ($92,900) | Filed at 60 EDGEWATER DR # 17E, Coral Gables, the address of 37 of the committee's own filings, so very likely the committee. A `name_fix` row with `match_sub_id`, the committee's name and COMMITTEE/PAC joins it back. Until then `changes.py --base main` exits 1, and so does GitHub's `full-run` job (it passed before this branch) |
| `fill_source_fields` and `--fill-source-fields` | 47 lines of `pull.py` | Done its work; kept so the fill can be repeated. Removing it brings the branch to about 50 lines fewer |
| Five `entity_type` rows that repeat the FEC's ORG | 0 cells | Delete or keep |
| `is_individual` of the raw file | 1 column | No code reads it now; `pull.py` still asks the FEC for it and saves it |

Lines of `fec/`: 5,218 before, 5,215 after; the plan expected 60 fewer and the backfill command took 47 of them.

## Branch 31: each test once (2026-12-16)

Only `tests/` changed; no line of `fec/` and no data file.

| What | Before | After |
| --- | --- | --- |
| Lines of `tests/` | 3,867 | 3,667 |
| Tests counted by pytest (a parametrized case counts as one) | 245 | 310 |
| Lines of `fec/` run by the whole suite | 2,912 of 3,196 | 2,912 of 3,196, the same lines in every file |
| Lines of `fec/` | 5,215 | 5,215 |

Five tests went because another test checks the same behaviour:

| Removed | Checked by |
| --- | --- |
| `test_same_donor_gets_one_key` | the ZARNOW tests (one name in one ZIP, under two cities too) |
| `test_same_name_retirees_need_real_shared_evidence` | `test_a_name_in_one_state_without_proof_stays_two_donors_listed_with_the_distance` |
| `test_a_reviewed_merge_keys_row_joins_a_pair_without_proof` | `test_a_reviewed_merge_joins_the_donors_of_its_two_filings_only` (FAIN) |
| `test_a_split_that_shares_proof_stops` | `test_a_split_of_an_earlier_key_lists_both_keys_now` |
| `test_raw_row_keeps_the_fec_source_fields` | `test_fill_source_fields_fills_only_the_three_empty_columns` (now files `org `) and `test_pull_committee_appends_only_new_sub_ids` |

Tests that differed only in their cases became tables: the street and city standard forms (34 and 4 cases), proof
(`share_proof`, 9 cases, the street cases of `test_addresses.py` included), the three ways two cities join, the
employer names, the work boxes, `read_name`, one donor's two company names (15 cases), the quality gates. Three
cases of the work table went (43209876, A@B.COM, NM): `test_a_box_without_a_row_is_a_company_or_a_job_unless_it_names_nothing`
reads the same three texts. One test was made to test what its name says: two middle initials at one employer in
two states never reached the middle-name guard (an employer in two states is no proof), so it is now one state,
and DAVID beside DAVID A joins.

**Review (2026-12-16).** The whole diff was read. Ruff clean, 310 tests pass. Coverage measured again before and
after: the same 2,912 lines. Coverage does not say a test still checks a line, so twelve small faults were put in
`fec/` one at a time (a street without its type no longer proof, an employer proof without the shared state, the
ZIP5 guard off, the FEC code not stripped or not in capitals, an accepted point looked up again, a reviewed company
name not applied, the unproven pairs not returned, a `merge_keys` row not applied, the middle-name guard off): the
changed unit tests catch eleven; the twelfth (an employer with no row not tidied) is caught by the golden test
alone, as it was before this branch. The reviewer put one case back as the audit of 2026-11-29 wrote it (REAL ESTATE
MANAGEMENT in the employer box, SKY MANAGEMENT CORPORATION in the occupation box), which the branch had turned
round. `clean.py` and `geocode.py --cache-only` with the key cache of the commit before (fd6d1bc): `data/output`
and `data/reports` byte for byte the same, `changes.py --base fd6d1bc` says "No change." and exits 0. No address
changed, so no map point was lost.

What waits for the owner:

| What | Numbers | The choice |
| --- | --- | --- |
| The plan asked for 800 lines fewer | 200 removed | Every test left checks a case no other test checks. Going further means dropping named cases (GARTNER, the JR/SR and middle-name guards, the address parser) and trusting the golden sample for them |
| `_python_files`, written in `test_imports.py` and in `test_short_comments.py` | about 6 lines | Left: a name starting with `_` stays inside its file |
| GitHub's checks | not seen from here | `full-run` was already red before this branch (SUNPAC, branch 30) |

## Identity proved from the FEC's filings to every committee (2026-12-16)

With the owner's FEC key, the filings of every name in the 307 open pairs were read from the FEC API, to every
committee, 2020 to 2026 (331 queries, 33,162 filings). the reviewer decided each pair from them, and a skeptical second
reading kept a join only where the filings prove one person: one gift reported under both addresses (the conduit
and the receiving committee), the same employer at both addresses, or one record that moves from one address to
the other. 171 pairs are one person (`merge_keys`, `verified_fec`, with the FEC link), 17 are two people
(`separate`), 119 stay open. Against main: 161 earlier donors joined (2,071 filings, $4.44M), no split, and
`changes.py --base main` exits 0. Every verdict, with its reason and link, is in the git history (commit ace12d2, `docs/fec_proof_2026-12-16.csv`).

## Moved from the project rules (2026-12-19)

History paragraphs that the project rules held until 2026-12-19, word for word. the project rules keeps only what holds today.

### How the project runs: the columns that went (branch 34)

(2026-12-15). Every column of the cleaned file maps to a database column of schema v1.3 (2026-12-16, branch 34):
`identity_status`, `contributor_name` and `contributor_name_filed` went. The status and the full name stay
working columns inside `clean.py`; a report

### How the project runs: resolve.py

`resolve.py` went on 2026-12-12: it read no coordinates, so `clean.py` sets the employer status and the previous
employers itself (`resolve_employers` in `fec/clean/work.py`) and runs the checks once.

### Donor matching: the proposed rows

The rows still proposed wait there (69 on 2026-12-18, 54 of them joins read again and undone for want of proof; the proposed rows whose two filings later joined on proof went).

### First real run on the owner's machine: items 1 and 2

1. **First real pull, 2026-11-14 (September 2026).** AIPAC: 5,369 new filings ($3,028,232). DMFI and UDP: none yet.
   A second run added nothing. AIPAC's amended reports of 2026-03-30, 2026-04-14 and 2026-05-13 had re-issued
   14,752 filings of September, October and December 2025 and January 2026 under new sub_ids (same
   transaction_id, date and amount; corrected names, addresses and employers). `pull.py` now replaces them, as the
   FEC does: see `data/raw/replaced_filings.csv`. Rules and donor keys followed the new IDs.
2. An amended report can change who a filing names. On 2026-11-14 one held MORRIS joint filing ($1,000,
   2025-09-09) came back as MORRIS, ELLEN alone; the owner decided the FEC's version stands and it counts for
   Ellen. A pipeline stop on a separation pair after a pull means the same: read the amended filing, then decide.

### The 84 open filings: the dated story

53 filings are held and 2 are unresolved (counted 2026-11-30; the September pull brought four more joint MEYERS
filings), on purpose. Since 2026-12-07 there are 86 held: seven HABER filings (2026-12-06) and 26 joint-name
filings of ten households that had stood as donors of their own. They were researched again on 2026-11-11 and nothing
proves an owner, so nothing was changed. The rows are in `data/rules/identity_rules.csv` (`hold`).
Since 2026-12-14 there are 84: the two ISHOFSKY, DAVID AVI filings are one man's (a first and a middle name).
Since 2026-12-15 there are 86 held and none unresolved: the two SEATTLE POLITICAL NETWORK filings are held by
`hold` rows, in place of a pattern in the code and the status `unresolved`, which went (the owner's choice).

Since 2026-12-16 there are 84: HEALTH, GOOD is Good Health Inc., a licensed pharmacy at the filings' address (California
Board of Pharmacy), loaded as the organization GOOD HEALTH INC by two `name_fix` rows.

### Decisions worth knowing: occupation categories

- Occupation categories: `data/rules/occupations.csv` (2026-12-16; it holds the 3,021 texts read by hand on
  2026-11-11 and in the September 2026 pull, and the rows `categorize.py` proposed, marked as not read). A text not
  in it has no category

### Decisions worth knowing: steps that run twice

- Steps that run twice, measured on 2026-12-13 by turning each repeat off on the whole file: needed, and kept, the
  name corrections before matching (30 donor keys change; a name row also gives the reviewed entity type, in its
  `entity_type` column). The units ran by name and by donor key until 2026-12-16; they now run once, by donor key.
  The reviewed filing corrections are written
  once, first, on the filed boxes, and read as filed text (2026-12-16): a corrected employer is proof for matching
  (it joined GOLDSTEIN, PHIL and VERON, JANE on 2026-12-16), and no later step writes over it.

### Company names: the count rule

The count rule of 2026-11-29 went and its 73 decisions are rows.

### Company names: the pairs waiting

49 pairs wait in the report (2026-12-16; 335 on 2026-12-14).

### Company names: the cycle column

(the `cycle` column and its 114 repeated rows went on 2026-11-29; the same donor writing the same text means the same firm)

### Company names: the spelling rows

`spelling` (937 rows added 2026-11-13)

### Company names: us_states.csv

It replaced two word lists and `state_bounds.csv` on 2026-11-29, when the five territories were added (filings come from PR and VI).

### Company names: the effect on the output (2026-11-13)

- Effect on the output, measured against `main`: 6,261 employer and 374 previous-employer values take the joined
  spelling (11,004 distinct employers become 10,201). (`fill_occupation_from_donor`, which then changed 35
  occupations, went on 2026-12-16: an occupation is what the filing says.) Three organisations whose own name was joined
  get a new donor key. No person was merged or split; OCHSTEIN's two keys, already joined by a reviewed
  `merge_keys` row, are now joined by matching itself.
