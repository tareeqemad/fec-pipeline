# FEC Pipeline

Pulls political contributions from the FEC, cleans them, geocodes eligible addresses and loads everything into
PostgreSQL. Every decision a person made is a row in `data/rules/`, with its reason and a link.

## What you need

| Thing | Why |
| --- | --- |
| Git, Python 3.12 or later | to run the commands |
| PostgreSQL 15 or later (18 recommended) | the database the website reads |
| An FEC API key, free from https://api.data.gov/signup/ | only to pull new data |
| A Claude API key, from https://platform.claude.com | only to give new occupations a category (`categorize.py`) |

## 1. Set up once

Download the project and install it.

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

Each time you come back, enter the folder and activate the environment again.

Create the database: open `psql` as the administrator (on Linux: `sudo -u postgres psql`) and run:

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

`fec_owner` loads the data; `fec_app` only reads it (the website uses that one).

Set `PG_PASSWORD` in `.env` for the dedicated `fec_owner` login. Only new pulls need `FEC_API_KEY`.
Only occupation categorization needs `ANTHROPIC_API_KEY`. Never commit `.env`.

### Verify a checkout without credentials

From the checked-out branch, with the virtual environment active, run these commands in order.
They use the committed raw snapshot and cache. The database, external APIs and map services
are optional for this check. Run it in a fresh checkout because it rewrites generated files.

```bash
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pytest -q tests
python clean.py
python geocode.py --cache-only
git diff --exit-code -- data/output data/cache/donor_keys.csv
```

Compare against the remote main branch with `python changes.py --base origin/main` after fetching it.
Review any differences before loading. See [the delivery checklist](docs/delivery.md).

### Load a dedicated database

**Warning**  `loader.py --reset` replaces the pipeline tables and views in `public` within one
transaction. Use a dedicated database and check the host and database name first. Unexpected
public tables or views and dependencies outside the reset list can block the reset.

The project comes with the data already cleaned. To load it now:

```bash
python loader.py --reset
```

It ends with `Database load committed.`

## 2. Each time you want new data

Run these commands one at a time in the same checkout. Do not overlap pulls, cleaning or loads.
A partial scan leaves the raw file in place. If publication was interrupted, retry the pull first.
It finishes the staged changes before the next scan. Do not delete `data/raw/.pull-pending.tmp`.
A conflicting local edit requires reconciliation with the staged file before retrying.

```bash
python pull.py C00797670 --period 2026
python pull.py C00710848 --period 2026
python pull.py C00799031 --period 2026
python clean.py
python geocode.py
python changes.py --base origin/main
python loader.py --reset
```

| Command | What it does |
| --- | --- |
| `pull.py` | Adds the committee's new filings to `data/raw/contributions.csv` and drops the ones the FEC replaced. Safe to run twice. The three lines are AIPAC, DMFI and UDP |
| `clean.py` | Cleans names, work and addresses, assigns conservative donor keys, checks everything, and writes `data/output/`. If a check fails, nothing is saved |
| `geocode.py` | Puts each new address on the map (Census first, then OpenStreetMap). Addresses seen before come from the cache |
| `changes.py` | Compares the result with `main` and lists what changed. It stops if two donors became one, or one became two, with no reviewed row |
| `loader.py --reset` | Rebuilds the database from the cleaned files, all or nothing, and checks each transaction and the totals before it saves |

If `clean.py` reports new occupations, review them before optionally running `python categorize.py`. Suggestions go to `data/reports/occupation_proposals.csv`. A human must approve each change.
After changing any rules, repeat cleaning, geocoding and change review before loading.

### Reading donor totals

Use `donations` for contribution queries. Use `giving` for all Schedule A rows,
including memos, expense offsets, refunds and other receipts. Both views retain
the signed amount. Only contributions have a non-null `donation_amount`.
Profiles use contributions for `donation_count`, `total_amount`, averages, dates
and cycle counts. They expose all rows through `receipt_count` and `receipt_total`.
The latest profile still uses the latest filing by date and then sub_id.

The raw CSV keeps its original schema. Pulls maintain
`data/cache/receipt_types.csv` by sub_id with the original OpenFEC form, line,
label, transaction type and description, memo code and memo subtotal flag.
Keep this file with its matching snapshot. Cleaning adds only `receipt_category`
to the output. Missing, extra or duplicate IDs block publication of cleaned data.

For F3X, lines 11AI, 11B and 11C are contribution lines. Lines 15, 16 and 17
are expense offsets, refunds and other receipts respectively. Memo code X or
a true memo subtotal flag takes priority. Unknown lines and forms stay
unclassified. This line-based measure includes earmarked and non-federal
transactions reported on contribution lines, including types 24T and 10.
It does not measure direct federal giving or net cash raised.

Count confirmed keys after summing amounts across the selected periods and
committees. See [the threshold query](docs/delivery.md). An organization can
be a company, trust or other entity. One person may have multiple keys. Held
groups contribute to financial reconciliation but have masked names and are
excluded from counts of confirmed donors.

A job change at the same address can retain the same key. A shared employer in
the same state can link a move. Matching uses standardized filing details before
display corrections. A matching ZIP alone cannot link different addresses. See [matching and review](docs/review_guide.md#family-and-namesake-checks)
and [the pending splits](docs/delivery.md#matching-review).

For a candidate committee filed as CCM, a valid FEC committee ID determines its key. Keep
`data/reference/committee_keys.csv` with the project. It preserves existing public keys across name changes.
New CCM IDs receive a deterministic key. Outside CCM the same ID field can identify an intermediary or another
party, so it cannot identify an individual. A street alone cannot connect filings from disjoint states.

The loader compares the cleaned rows with the raw file when present. It checks every SQL transaction against
the cleaned file before commit. A changed amount under an existing FEC sub_id stops a pull for review.
The raw snapshot is written only after all pages pass count, ID and transaction checks.

## 3. After cleaning: what to read

`clean.py` and `geocode.py` write lists to `data/reports/`, most money first. Read them when you have time; nothing
in them is joined or changed until you write a row.

| Report | What it holds |
| --- | --- |
| `namesake_review.csv` | Conflicting address and work indicators within one name, key, ZIP and year. See the [eight reviewed keys](docs/namesake_review.md) |
| `occupation_proposals.csv` | Optional suggestions from the last successful classification run |
| `new_occupations.csv` | Occupations with no category yet |
| `identity_proposals.csv` | Donors that may be one person, kept apart until proven |
| `name_forms.csv` | Donors who file two first names that no row links |
| `employer_spellings.csv` | Company names that may be one company |
| `address_review.csv` | Addresses with no map point, and one house filed under two streets |
| `changes.csv` | What changed since `main` |

[`docs/review_guide.md`](docs/review_guide.md) explains each column of each report and each warning.

## 4. How to write a decision

A decision is one row in a file of `data/rules/`, then run `clean.py` again. No code changes.

| To do this | File |
| --- | --- |
| Join two donors, keep two apart, hold a filing, fix a name | `identity_rules.csv` |
| Fix an address, or say it stays as filed | `address_rules.csv` |
| Join two spellings of a company, or keep them apart | `employer_rules.csv` |
| Give an occupation its category or its right spelling | `occupations.csv` |
| Fix the employer or occupation of one filing | `filing_corrections.csv` |

The rules every row follows:

- The `source` column says why, with a link that proves it (an FEC page with its periods, a company or official
  page): `reviewed: <reason> <link>`.
- Two donors are joined only when it is proven. In doubt, no row: they stay apart.
- A filing whose owner is in doubt is held (a `hold` row): it is loaded as its own donor and counts toward no one
  else.
- A row never changes the job a donor filed; it may fix its spelling or give it a category.

The full table of rows, with examples, is in [`docs/review_guide.md`](docs/review_guide.md).

## 5. Where things are

| Folder | What is in it |
| --- | --- |
| `data/raw/` | The FEC data as pulled. Never edit it by hand |
| `data/output/` | The two cleaned files the database loads: filings and company offices |
| `data/reports/` | The lists to read (not kept in git) |
| `data/rules/` | Your reviewed decisions |
| `data/pending/` | Inactive decisions awaiting owner review. These never enter the pipeline |
| `data/config/` | `words.csv`, the one vocabulary file the code reads |
| `data/reference/` | Committees, company offices, leaders (`leadership.csv`), states, ZIP centres and counties |
| `data/cache/` | Map points and donor keys from earlier runs. Keep it |
| `fec/` | The code, one module per stage |
| `docs/` | `code_map.md` (every file and function, in run order), `review_guide.md`, `decisions.md` (why things are as they are) |

## 6. For people who change the code

```bash
pip install -r requirements-dev.txt
ruff check . && ruff format --check .
python -m pytest
```

Start with [`docs/code_map.md`](docs/code_map.md): it lists every file and public function in the order of the run,
and where each usual change goes. `CLAUDE.md` holds the project's rules; `docs/decisions.md` holds the reasons.

`tests/test_golden.py` cleans a fixed sample of donors and compares every cell with the accepted output. When a
change is meant to alter the output, read the cells it lists, then accept them with
`python tests/fixtures/build_golden.py --expected`.

Optional settings in `.env`: `FEC_RPM` (FEC requests per minute, 15 is safe), and `NOMINATIM_URL`,
`NOMINATIM_USER_AGENT`, `NOMINATIM_DELAY_SECONDS` for your own map server.
