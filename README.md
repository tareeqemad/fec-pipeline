# FEC Pipeline

Pulls political contributions from the FEC, cleans them, finds a map point for each address and loads everything
into PostgreSQL.

You need **Git**, **Python 3.12 or later** and **PostgreSQL 18**.

## 1. Download the project

Windows (PowerShell):

```powershell
git clone https://github.com/tareeqemad/fec-pipeline.git
cd fec-pipeline
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Linux / macOS:

```bash
git clone https://github.com/tareeqemad/fec-pipeline.git
cd fec-pipeline
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Every time you come back, enter the folder and activate the environment again
(`.venv\Scripts\Activate.ps1` on Windows, `source .venv/bin/activate` on Linux / macOS).

## 2. Create the database (once)

Open `psql` as the PostgreSQL administrator (on Linux: `sudo -u postgres psql`) and run:

```sql
CREATE ROLE fec_owner LOGIN;
\password fec_owner
CREATE ROLE fec_app LOGIN;
\password fec_app
CREATE DATABASE fec_db OWNER fec_owner;
\connect fec_db
CREATE EXTENSION pg_trgm;
CREATE EXTENSION cube;
CREATE EXTENSION earthdistance;
REVOKE ALL PRIVILEGES ON DATABASE fec_db FROM PUBLIC;
GRANT CONNECT ON DATABASE fec_db TO fec_owner, fec_app;
REVOKE ALL PRIVILEGES ON SCHEMA public FROM PUBLIC;
GRANT ALL PRIVILEGES ON SCHEMA public TO fec_owner;
GRANT USAGE ON SCHEMA public TO fec_app;
ALTER DEFAULT PRIVILEGES FOR ROLE fec_owner IN SCHEMA public REVOKE ALL PRIVILEGES ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE fec_owner IN SCHEMA public GRANT SELECT ON TABLES TO fec_app;
\quit
```

`fec_owner` loads the data. `fec_app` can only read it; the website uses that one.

## 3. Fill in `.env`

Open the `.env` file you copied in step 1 and set these values:

| Setting | What to put |
| --- | --- |
| `PG_PASSWORD` | the password you gave `fec_owner` in step 2 |
| `FEC_API_KEY` | your FEC key, free from https://api.data.gov/signup/ (only needed for pulling) |
| `ANTHROPIC_API_KEY` | your Claude API key, from https://platform.claude.com (only needed for `categorize.py`) |

Leave the rest as it is. Never commit `.env`.

## 4. First run: load what is already in the project

The project comes with the data already pulled and cleaned. To put it in your database:

```bash
python loader.py --reset
```

It takes about a minute and ends with `Database load committed.`

## 5. Every two months: pull, clean, load

Run these in order. If one fails, fix the cause and start again from `clean.py`.

```bash
python pull.py C00797670 --period 2026
python pull.py C00710848 --period 2026
python pull.py C00799031 --period 2026
python clean.py
python categorize.py
python clean.py
python geocode.py
python changes.py
python loader.py --reset
```

`categorize.py` and the second `clean.py` are needed only when the first `clean.py` says `New occupations: N`.
`changes.py` lists what changed since the cleaned file on `main` in `data/reports/changes.csv`; read it before
committing. It stops while two earlier donors became one, or one became two, with no reviewed row: write the row
it names in `data/rules/identity_rules.csv` (`merge_keys` when they are one person, `separate` when they are
two), run `clean.py` and `geocode.py` again, then `changes.py`.

| Command | What it does | How long |
| --- | --- | --- |
| `pull.py` | Asks the FEC for one committee's contributions, adds the new ones to `data/raw/contributions.csv` and removes the ones the FEC replaced with an amended report (listed in `data/raw/replaced_filings.csv`). The three lines are AIPAC, DMFI and UDP | minutes |
| `clean.py` | Cleans names, employers, occupations and addresses, gives every person one donor key, sets each person's work status and the previous employer on each retired filing (as of that filing), and checks the result | about 2 minutes |
| `categorize.py` | Gives each occupation in `data/reports/new_occupations.csv` a category with Claude and adds it as a row of `data/rules/occupations.csv`. Sonnet 5.5 answers once per batch, with the reviewed rows as examples. A row gives a category and nothing else: the model is offered no category that is a work status, and a text filed in an employer box, or in an occupation box `clean.py` did not show as that job, is not asked, since a row would read it otherwise there. A text it is unsure of, or does not ask, gets no row and stays in the report for a person. Each row's source names the command, the model and the day, and says the owner has not read it; writing over the row is how you decide. `python categorize.py --try "PIANO TEACHER"` shows the answer and writes nothing | seconds; cents a month |
| `geocode.py` | Checks each new address with the Census batch geocoder (2,000 to a request), which also gives most map points; what it does not place is asked of OpenStreetMap one address at a time. Addresses seen before come from the cache. Writes `data/reports/address_review.csv`. `--cache-only` asks no map service: an address the cache lacks stays without a point | seconds; long only when OpenStreetMap has many addresses to answer |
| `changes.py` | Compares the cleaned file with the one on `main` and writes `data/reports/changes.csv` and `changes_summary.csv`, most important first: two earlier donors now one (`joined`) or one now two (`split`), with the names, places, ZIP codes and employers of each side; filings the FEC removed; new filings joined to an earlier donor with no shared street, ZIP or employer; earlier filings that show another value (one row per donor and column); new filings and new donors per committee. It stops (exit 1) while a `joined` or `split` row has no reviewed row, and names the row to write. `--base` names another branch or commit, `--base-file` a file. GitHub runs it on every push | about 10 seconds |
| `loader.py --reset` | Replaces every table in `fec_db` with the new data, all or nothing | about a minute |

Good to know:

- `--period` is the two-year election period: `2026` covers 2025 and 2026.
- Running `pull.py` twice is safe: the second run adds nothing.
- The FEC is the source: when a committee amends a report, the FEC gives its filings new IDs and drops the old ones. `pull.py` does the same after a complete scan, and moves the rules in `data/rules` and the donor key cache to the new IDs, so reviewed decisions and donor keys stay.
- To pull a new committee, first add a row for it in `data/reference/committees.csv`.

## 6. What the cleaning does

`clean.py` reads `data/raw/contributions.csv` and writes `data/output/contributions_cleaned.csv`. In order:

1. **Names**: fixes punctuation and spelling slips, splits first and last name.
2. **Who is it**: decides whether each contributor is a person, an organization or a committee.
3. **Work**: reads the employer and the occupation together (RETIRED, SELF-EMPLOYED, a job written in the employer
   box, a company written in the occupation box) and gives each occupation a category. The job a donor filed
   is never replaced by another one. The work status a filing states (retired, self-employed, not employed) is
   the column `employer_status`, read from both boxes, and empty when the filing states none or the filer is a
   committee or an organization; `contributor_employer` holds a company only, the one the donor works at now.
4. **Addresses**: writes every address in the standard USPS form.
5. **Reviewed corrections**: applies the decisions in `data/rules/`.
6. **Donors**: gives every filing of the same person the same donor key. Two people are never joined without
   proof; a filing whose owner is not proven is held and counts toward nobody.
7. **Checks**: if a check fails, nothing is saved and the old file stays.

After `clean.py`, read its warnings:

| Warning | What to do |
| --- | --- |
| `New occupations: N` | Run `python categorize.py`, then `python clean.py` again. The report lists the occupations no row of `data/rules/occupations.csv` gives a category, most money first; until a row exists they have no category. A misspelled or shortened occupation is a row there with its wording in `occupation`; a category you disagree with is changed in its row (write your own source) |
| `Company names that may be one company: N pairs` | Open `data/reports/employer_spellings.csv`, one row per pair. `kind` says what parts them: THE or a legal form (any donors), or one donor's two names a typing slip apart, one starting with the other (`ARDEA`, `ARDEA PARTNERS`), a second organisation after `/`, `;` or DBA, the initials of the other (`BMA`, `BRAMAN MANAGEMENT ASSOCIATION`), or the same words with some written short (`ROBICO MGMT`, `ROBICO MANAGEMENT`; the short words are the list `company_short_words` of `data/config/words.csv`). Each side has its filings, first and last date, how many donors file it and its reviewed name if a row gives one; `cut_at_38` marks a side filed at the FEC's 38 characters, which may be cut. Code joins none of them. Read who files each name, then add a row to `data/rules/employer_rules.csv`: `spelling` when they are one firm, `apart` when they are not or nothing proves it (with `anchor_sub_id` for that donor only); either row takes the pair off the list |
| `Donors that may be one person, not joined: N` | Open `data/reports/identity_proposals.csv`, most money first. `proposed_merge`: a `merge_keys` row of `data/rules/identity_rules.csv` whose `review_status` is `proposed`, which joins nobody until it is read; read its `evidence` and `source`, then write `verified_web` or `verified_fec` in its `review_status` to join the two donors, or delete the row to leave them apart. `no_shared_proof`: two donors of one name (or a nickname of it) in one state with no shared street, ZIP5 or employer, which code never joins (one name in one ZIP5 is one profile, so two ZIPs of one city stand apart without proof); read both sides (and the distance between the homes), and when the filings or the FEC's records prove one person, add a `merge_keys` row to `data/rules/identity_rules.csv` with its source, or a `separate` row with the two ZIP codes to record that they were read as two. `proof_not_joined`: two donors who share proof and whom a guard kept apart when their groups joined; a `merge_keys` row joins them. The kind is the matcher's reason for the two filings it compared: a side that a `merge_keys` row joined later can show a shared ZIP5 under `no_shared_proof`. `proof_refused`: two donors who share a fact that is not proof, named in `evidence` (one employer filed in two states with no state in common, or one ZIP5 where they file two first-name forms at two streets); code keeps them apart and a `merge_keys` row joins them. A row nobody writes leaves the donors as they are |
| `Donors filing two first names no nickname links: N` | Open `data/reports/name_forms.csv`, most money first: each donor whose filings give two first names that no `nicknames` or `first_name_spellings` row of `data/config/words.csv` links (`forms`: HAL 266; HALLEY 1). The donor is shown under the first name filed most. When that is wrong, add a `donor_name` row to `data/rules/identity_rules.csv` with `anchor_sub_id`; when the two are a short form and its full name, add a `nicknames` row with its note. Either takes the donor off the list |
| `Donor identity rules joined a separation pair` (the run stops) | Usually after a pull: an amended report now names another person on a filing. Read the filing, then change the rule or the hold |
| `address rules matched no filing` | A row in `data/rules/address_rules.csv` is mistyped or no longer needed |
| `donor merge rules name a filing that is not matched` | A `merge_keys` row of `data/rules/identity_rules.csv` names a held filing or one that is gone |
| `Addresses for review: N` (from `geocode.py`) | Open `data/reports/address_review.csv`. Rows of `reason` `no_map` are the addresses with no map point: no lookup found them (`lookup_status` `not_found`), or the Census did not find them exactly and no other map placed them at the house number. `census_check` says what the Census answered (`Exact`, `Non_Exact` with the address it found, `Tie`, `No_Match`). Rows of `reason` `two_streets` are one donor's house number in one state filed under two places that the address pass by donor did not join: two streets that do not read alike (2373 BROADWAY and 2373 BRODWAY, E and W MERRILL ST, a move), one street under two ZIPs, a house number split by a space (10 17 and 1017 GREENTREE DR), or a house number filed alone beside two streets; each gives both places, their filings, a filing of each (`sub_id`, `other_sub_id`) and how far apart their map points are (`km_apart`). Read the donor's other filings first (`donor_keys`, `sub_id`). A fix is a row of `data/rules/address_rules.csv` with its source; an address or a house pair read and left as it is is a `left_as_filed` row of `data/rules/address_rules.csv` (for a pair: `anchor_sub_id`, a filing of the donor, `street`, `zip`, `other_street`, and `other_zip` when the ZIPs differ), which takes it off the list |
| `N donor identity changes have no reviewed row` (from `changes.py`, which stops) | Two donors on `main` are now one (`joined`) or one is now two (`split`) and no row says so. Read the evidence it prints (names, places, ZIP codes, employers of each side) and the filings, then add the row it names to `data/rules/identity_rules.csv`: `merge_keys` when they are one person, `separate` when they are two |
| `earlier donor keys no longer used` | A donor was split or merged since the last run; check it |
| `previous employer rules found no filing` | A `sub_id` of a row of `data/rules/filing_corrections.csv` that gives a `previous_employer` is mistyped |

### Where each decision goes

Nothing below needs a code change: add a row, then run `clean.py` again.

| To do this | Add a row to | A row looks like |
| --- | --- | --- |
| Give an occupation its category | `data/rules/occupations.csv` (`text,occupation,status,category,source`) | `DMD,,,MEDICAL / HEALTHCARE,why` |
| Fix a misspelled or shortened occupation (`[CLEAR]`: the text names no job) | the same file; every row showing one wording gives it one category | `ATTORNY,ATTORNEY,,LEGAL,typo` |
| Join two spellings of one company | `data/rules/employer_rules.csv`, action `spelling` | `GOOGLE LLC,GOOGLE,why,spelling,` |
| Keep two names apart after reading them | `data/rules/employer_rules.csv`, action `apart` (with `anchor_sub_id`: for that donor only) | `COMPASS,COMPASS INC,why,apart,` |
| Rename a company, and say the text is a company | the same file, action `rename` | `SPGI,S&P GLOBAL,why,rename,` |
| Join a spelling for one donor only, when the text can name several firms (`APOLLO`) | the same file, with the `sub_id` of one of the donor's filings last; it holds for all of that donor's filings | `APOLLO,APOLLO GLOBAL MANAGEMENT,why,spelling,4033120261434810952` |
| Fix the employer or occupation of one filing (a title in the employer box) | `data/rules/filing_corrections.csv`, by `sub_id` | see the rows there |
| Fix how a name is written, give a committee the name the FEC registers now, or say a name is an organisation | `data/rules/identity_rules.csv`, action `name_fix` (of one filing by `sub_id`, or of a name as it reads by `name_a`, to `canonical_name`) or `entity_type` (`ORGANIZATION` or `COMMITTEE/PAC` when the filing reads otherwise) | see the rows there |
| Fix an address, of every filing at it or of one (`match_sub_id`) | `data/rules/address_rules.csv`, action `fix` | see the rows there |
| Say a text is a work status (NOT EMOLOYED), in either box | `data/rules/occupations.csv`, columns `occupation` and `status` | `NOT EMOLOYED,NOT EMPLOYED,NOT EMPLOYED,NOT EMPLOYED,why` |
| Say an address or a house pair was read and stays as filed | `data/rules/address_rules.csv`, action `left_as_filed` (`street`, `city`, `state`, `zip`; a house pair adds `other_street`, `other_zip` and `anchor_sub_id`) | see the rows there |
| Join two donors, keep two apart, or hold a filing | `data/rules/identity_rules.csv`: a `merge_keys` row names one filing of each donor (`sub_id_a`, `sub_id_b`), as `identity_proposals.csv` gives them (`anchor_sub_id_a`, `anchor_sub_id_b`) | see the rows there |
| Name a retired donor's previous employer | `data/rules/filing_corrections.csv`, column `previous_employer` of a row naming one of the donor's filings | see the rows there |
| Give a company its office address | `data/reference/employer_locations.csv`. When a rule joins two spellings, `clean.py` puts their offices under the reviewed name (`data/output/employer_offices_cleaned.csv`): no second edit | see the rows there |
| Add a state or territory, or change its map bounds | `data/reference/us_states.csv`, the one list of states | see the rows there |

How an occupation is read: its text is looked up in `data/rules/occupations.csv`, which gives the wording shown and
the category; a text with no row is shown as filed with no category, and an empty occupation is NO OCCUPATION. The
donor's other filings never give a filing a job or a category: the job a donor filed is never replaced by another.

## 7. Where things are

| Folder | What is in it |
| --- | --- |
| `data/raw/` | FEC data as `pull.py` keeps it, the same as the FEC; the FEC's own entity type, contributor ID and image number are the last three columns, written with each filing a pull adds (the FEC gives no contributor ID for most people). Never edit it by hand |
| `data/output/` | The two cleaned files the database loads: the filings and the company offices. The loader cleans nothing again |
| `data/reports/` | Lists to review: `new_occupations.csv`, `employer_spellings.csv`, `identity_proposals.csv` and `name_forms.csv` (after `clean.py`), `address_review.csv` (after `geocode.py`), `changes.csv` and `changes_summary.csv` (after `changes.py`). Each run writes them; they are not kept in git |
| `data/rules/` | Reviewed decisions, every row with its `source`: names, companies, addresses, occupation categories, who is the same donor |
| `data/config/` | Spelling tables and `words.csv`, the one vocabulary file the code reads (`list`, `word`, `means`, `note`) |
| `data/reference/` | Committees, company offices, leaders and key accomplices (`leadership.csv`), states, ZIP centres and ZIP counties |
| `data/cache/` | Map points and donor keys from earlier runs. Keep it: the map points save lookups, and without `donor_keys.csv` donors take new keys (the same people, joined the same way) |
| `fec/` | The code, one module per stage: `pull.py`, `clean/` (with `match/`), `categorize.py`, `geocode.py`, `changes.py`, `database/`; `common.py` and `rules.py` are shared |

Each stage's main module (`pull.py`, `clean/pipeline.py`, `categorize.py`, `geocode.py`, `changes.py`, `database/load.py`) starts with `main`, which calls its steps in order; start reading there. [`docs/code_map.md`](docs/code_map.md) lists every file and public function in the order of the run, and where each usual change goes.

## 8. Optional settings

In `.env`, only if you need them:

| Setting | Use |
| --- | --- |
| `FEC_RPM` | FEC requests per minute (15 is safe) |
| `NOMINATIM_URL`, `NOMINATIM_USER_AGENT`, `NOMINATIM_DELAY_SECONDS` | Use your own map server instead of the public one, name your project to it, or wait longer between requests |

## 9. Update the code and run the tests

```bash
git pull --ff-only origin main
pip install -r requirements.txt
```

For people who change the code:

```bash
pip install -r requirements-dev.txt
ruff check .
python -m pytest
```

`tests/test_golden.py` cleans a fixed sample of 1,122 whole donors and compares every cell with the
accepted output (`tests/fixtures/golden_expected.csv`). When a change is meant to alter the output, read the cells
it lists, then accept them with `python tests/fixtures/build_golden.py --expected`.

Code rules: every function has type hints and a one-line docstring of at most ten words, and holds no comment;
a name starting with `_` is used only in its own file; `read_` reads a file, `apply_` applies reviewed rules,
`clean_` is a cleaning step, `load_` writes to the database; word lists live in `data/config/` and reviewed
decisions in `data/rules/`, never inside the code.
