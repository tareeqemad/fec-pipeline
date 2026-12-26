# Donor ETL Pipeline

Takes political donations from the FEC, cleans them, and loads them into PostgreSQL.

The cleaned data is already in the project. To only load the database, do steps 1 to 4.

## 1. Install

The commands are for Ubuntu 24.04 or later.

Install Python, Git and PostgreSQL 18:

```bash
sudo apt update
sudo apt install -y git python3-venv postgresql-common
sudo /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y
sudo apt install -y postgresql-18
```

Download the project:

```bash
git clone https://ns3114398.ip-54-38-192.eu:8929/yasser-team/donor-etl-pipeline.git
cd donor-etl-pipeline
```

Make the Python environment, turn it on, and install the requirements:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

You see `(.venv)` at the start of the line. It works.

Each time you come back:

```bash
cd donor-etl-pipeline
source .venv/bin/activate
```

**To give the environment another name** (here `donor`), delete it and make it again:

```bash
deactivate
rm -r .venv
python3 -m venv .venv --prompt donor
source .venv/bin/activate
pip install -r requirements.txt
```

Do the same if you rename or move the project folder.

## 2. Make the database

Open PostgreSQL:

```bash
sudo -u postgres psql
```

**Make the two users.** Write your own passwords:

```sql
CREATE ROLE fec_owner LOGIN PASSWORD 'your_password_here';
CREATE ROLE fec_app LOGIN PASSWORD 'another_password_here';
```

| User | What it does |
| --- | --- |
| `fec_owner` | Loads the data. Do not change this name |
| `fec_app` | Only reads. The website uses it. Do not change this name |

**Make the database** and enter it:

```sql
CREATE DATABASE fec_db OWNER fec_owner;
\connect fec_db
```

**Turn on the three extensions:**

```sql
CREATE EXTENSION pg_trgm;
CREATE EXTENSION cube;
CREATE EXTENSION earthdistance;
```

**Give the permissions,** then leave:

```sql
REVOKE ALL PRIVILEGES ON DATABASE fec_db FROM PUBLIC;
GRANT CONNECT ON DATABASE fec_db TO fec_owner, fec_app;
REVOKE ALL PRIVILEGES ON SCHEMA public FROM PUBLIC;
GRANT ALL PRIVILEGES ON SCHEMA public TO fec_owner;
GRANT USAGE ON SCHEMA public TO fec_app;
ALTER DEFAULT PRIVILEGES FOR ROLE fec_owner IN SCHEMA public REVOKE ALL PRIVILEGES ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE fec_owner IN SCHEMA public GRANT SELECT ON TABLES TO fec_app;
\quit
```

## 3. Write the password

Open `.env`:

```bash
nano .env
```

Change only `PG_PASSWORD`. Write the password of `fec_owner`:

```ini
PG_HOST=localhost
PG_PORT=5432
PG_DBNAME=fec_db
PG_USER=fec_owner
PG_PASSWORD=your_password_here
```

The two keys are needed only for new data:

| Key in `.env` | Needed for | Where to get it |
| --- | --- | --- |
| `FEC_API_KEY` | `pull.py` | https://api.data.gov/signup/ (free, comes by email) |
| `ANTHROPIC_API_KEY` | `categorize.py` | https://platform.claude.com (paid) |

The maps need no key. Never put `.env` in git.

## 4. Load the database

```bash
python loader.py --reset
```

The loader rebuilds the database in one transaction. Run it only on the intended database.
Keep the cleaned files, rules, committee history and `data/cache/donor_keys.csv` from the same run.
The loader checks the confirmed individual keys against that cache before resetting the schema.

### Committee contributions

Use [the committee reconciliation](docs/committee-audit/results.md) to compare the full ledger with confirmed contributions.
A payer, the committee filing the receipt and the earmarked beneficiary can have three distinct FEC IDs.
Committee donor keys now use the registered payer ID. Refresh any stored committee links by receipt ID.

| View | Coverage |
| --- | --- |
| `v_committee_receipts` | Every committee movement, including holds, memo lines, refunds and operating offsets |
| `v_committee_contributions` | Confirmed committee payers on non-memo line 11C, one row per receipt |
| `v_committee_stats` | The same contributions grouped by payer ID, also used for committee profile totals |
| `v_earmarked_contributions` | Non-memo contribution lines with a resolved destination, across all entity types |

```sql
SELECT count(*) FROM v_committee_stats WHERE total_amount >= 500;

SELECT receipt_id, contributor_committee_id, reported_committee_id, resolved_committee_id, amount
FROM giving WHERE resolution_status = 'held'
OR (entity_type = 'COMMITTEE/PAC' AND identity_status = 'held');
```

To refresh the FEC registry for a single committee and cycle, run
`python pull.py C00573949 --period 2024 --history-only`. This command reads committee and candidate metadata only.
Review the registry diff before cleaning. A missing cycle, an unreviewed payer name or a date outside the
registered filing window leaves that role open. Use the same output and references through geocoding and loading.

### Counting donors and receipts

In schema v1.6, `donors.identity_status` and `giving.identity_status` distinguish `confirmed` from `held`.
A held key groups receipts with unresolved ownership. It does not identify a person.
Use `v_receipt_group_stats` for totals per key including held groups. See the [28-case audit](docs/held-review.md).
A standalone filing counts under its own reviewed group. Its real-world relationship to namesakes remains unknown.
Use `v_donor_stats`, `v_donor_profile` or `mv_donor_profile` for confirmed donors.
Use `giving` for the full ledger, including held receipts exactly once. When grouping people
directly from `giving`, filter on `identity_status = 'confirmed'` and `entity_type = 'INDIVIDUAL'`.

```sql
SELECT count(*) FROM mv_donor_profile
WHERE entity_type = 'INDIVIDUAL' AND total_amount >= 500;

SELECT identity_status, count(*) AS receipts, sum(amount) AS amount
FROM giving GROUP BY identity_status;
```

Before commit, every receipt is checked against the cleaned file, including previous employer
and work status. The loader also checks receipt coverage and confirmed profile totals after refresh.

## 5. Get new data

| Committee | Committee ID |
| --- | --- |
| AIPAC | `C00797670` |
| DMFI | `C00710848` |
| UDP | `C00799031` |

**Quick run.** The usual one. It takes only the new donations:

```bash
python pull.py C00797670
python pull.py C00710848
python pull.py C00799031
python clean.py
python geocode.py
python loader.py --reset
```

**Full run.** Once a month. It reads everything again and finds old donations that the FEC changed. AIPAC takes about
50 minutes:

```bash
python pull.py C00797670 --full
python pull.py C00710848 --full
python pull.py C00799031 --full
python clean.py
python geocode.py
python loader.py --reset
```

**An older year** (here 2023 and 2024):

```bash
python pull.py C00797670 --full --period 2024
```

| Command | What it does |
| --- | --- |
| `pull.py` | Brings the donations from the FEC |
| `clean.py` | Cleans them and finds who is the same donor |
| `geocode.py` | Finds each address on the map (US Census, then OpenStreetMap) |
| `geocode.py --cache-only` | The same, but asks no map website. Takes a few seconds |
| `loader.py --reset` | Loads the database again |

OpenStreetMap takes one address every 15 seconds. You can stop `geocode.py` and run it again; it continues.

**If a command stops:** read the message, fix it, run the same command again, then continue with the next ones.

## 6. The CSV files

### Made by the commands. Do not edit them

| File | Made by | What it is |
| --- | --- | --- |
| `data/raw/contributions.csv` | `pull.py` | Every receipt as the FEC gives it: donations, fees, refunds and the rest |
| `data/raw/replaced_filings.csv` | `pull.py --full` | Old donations that the FEC replaced |
| `data/output/contributions_cleaned.csv` | `clean.py`, then `geocode.py` adds the map points | Every receipt, cleaned, and the campaign each is meant for. This goes to the database |
| `data/output/employer_offices_cleaned.csv` | `clean.py`, then `geocode.py` | One office for each company. This goes to the database |
| `data/cache/donor_keys.csv` | `clean.py` | Keeps the same key for each donor. Never delete it |
| `data/cache/geocode_cache.json` | `geocode.py` | Addresses already found. Never delete it |

### Reports: what you review

They are in `data/reports/`. Nothing is joined or changed until you write a row.

| Report | Made by | What it shows | What you do |
| --- | --- | --- | --- |
| `new_occupations.csv` | `clean.py` | Jobs with no category | **First.** Run `python categorize.py`, then `python clean.py`. If some stay, write them in `occupations.csv` |
| `committee_review.csv` | `clean.py` | Open payer or beneficiary with a link to the filing | Check the registered ID, cycle and counterpart filing |
| `identity_proposals.csv` | `clean.py` | Two donors who may be one person | Sure and you have proof: write a row in `identity_rules.csv`. Not sure: leave them apart |
| `address_review.csv` | `geocode.py` | Addresses not found on the map, or one house written in two ways | Write the right address in `address_rules.csv` |
| `employer_spellings.csv` | `clean.py` | Two company names that may be one | Write `spelling` (one company) or `apart` (two) in `employer_rules.csv` |
| `name_forms.csv` | `clean.py` | A donor with two first names | Wrong name shown: write the right one in `identity_rules.csv` |

The first one matters in every run. The others can wait; the biggest amounts are at the top.

### Rules: what you write

They are in `data/rules/`. One row is one decision. After you write, run `clean.py` and the commands after it.

| File | Write here to |
| --- | --- |
| `committee_rules.csv` | Verify one receipt role against a unique counterpart filing |
| `identity_rules.csv` | Join two donors, keep two apart, fix a name |
| `address_rules.csv` | Fix an address |
| `employer_rules.csv` | Join two spellings of a company, or keep them apart |
| `occupations.csv` | Give a job its category |
| `filing_corrections.csv` | Fix the company or job of one donation |

- Every row needs a `source`: the reason and a link.
- Never join two people without proof.

The columns of each file, with examples: [`docs/review_guide.md`](docs/review_guide.md).

### Lists the project needs. Change them only when needed

| File | What it is |
| --- | --- |
| `data/reference/committees.csv` | The committees. Add a new one here |
| `data/reference/earmarked_committees.csv` | Legacy list of campaigns discovered by the receipt pull |
| `data/reference/committee_history.csv` | Cycle-specific FEC IDs, historical names, date bounds, candidate links and sources for cleaning and SQL |
| `data/reference/leadership.csv` | The leaders the website shows |
| `data/reference/employer_locations.csv` | Company addresses |
| `data/reference/us_states.csv`, `zip_centroids.csv`, `zcta_county_rel.csv` | States, ZIP codes and counties |
| `data/reference/employer_types.csv` | A list of company types, for your information. No command reads it |
| `data/config/words.csv` | The word lists used in cleaning |

## 7. Change the code

```bash
pip install -r requirements-dev.txt
ruff check .
ruff format --check .
python -m pytest
```

Read [`docs/code_map.md`](docs/code_map.md) first: it shows what each file holds. The rules are in
[`docs/project_rules.md`](docs/project_rules.md), and the reasons are in [`docs/decisions.md`](docs/decisions.md).
