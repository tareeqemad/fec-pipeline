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

Open the `.env` file you copied in step 1 and set two values:

| Setting | What to put |
| --- | --- |
| `PG_PASSWORD` | the password you gave `fec_owner` in step 2 |
| `FEC_API_KEY` | your FEC key, free from https://api.data.gov/signup/ (only needed for pulling) |

Leave the rest as it is. Never commit `.env`.

## 4. First run: load what is already in the project

The project comes with the data already pulled and cleaned. To put it in your database:

```bash
python loader.py --reset
```

It takes about a minute and ends with `Database load committed.`

## 5. Every month: pull, clean, load

Run these in order. If one fails, fix the cause and start again from `clean.py`.

```bash
python pull.py C00797670 --period 2026
python pull.py C00710848 --period 2026
python pull.py C00799031 --period 2026
python clean.py
python geocode.py
python resolve.py
python loader.py --reset
```

| Command | What it does | How long |
| --- | --- | --- |
| `pull.py` | Asks the FEC for one committee's contributions, adds the new ones to `data/raw/contributions.csv` and removes the ones the FEC replaced with an amended report (listed in `data/raw/replaced_filings.csv`). The three lines are AIPAC, DMFI and UDP | minutes |
| `clean.py` | Cleans names, employers, occupations and addresses, gives every person one donor key, and checks the result | about 3 minutes |
| `geocode.py` | Finds the map point of each new address. Addresses seen before come from the cache | seconds, or long when there are many new addresses |
| `resolve.py` | Sets each person's work status and the previous employer of retired donors | seconds |
| `loader.py --reset` | Replaces every table in `fec_db` with the new data, all or nothing | about a minute |

Good to know:

- `--period` is the two-year election period: `2026` covers 2025 and 2026.
- Running `pull.py` twice is safe: the second run adds nothing.
- The FEC is the source: when a committee amends a report, the FEC gives its filings new IDs and drops the old ones. `pull.py` does the same after a complete scan, and moves the rules in `data/rules` and the donor key cache to the new IDs, so reviewed decisions and donor keys stay.
- `resolve.py` refuses a file it already resolved. Run `clean.py` again first.
- To pull a new committee, first add a row for it in `data/reference/committees.csv`.

## 6. What the cleaning does

`clean.py` reads `data/raw/contributions.csv` and writes `data/output/contributions_cleaned.csv`. In order:

1. **Names**: fixes punctuation and spelling slips, splits first and last name.
2. **Who is it**: decides whether each contributor is a person, an organization or a committee.
3. **Work**: reads the employer and the occupation together (RETIRED, SELF-EMPLOYED, a job written in the employer
   box, a company written in the occupation box) and gives each occupation a category. The job a donor filed
   is never replaced by another one.
4. **Addresses**: writes every address in the standard USPS form.
5. **Reviewed corrections**: applies the decisions in `data/rules/`.
6. **Donors**: gives every filing of the same person the same donor key. Two people are never joined without
   proof; a filing whose owner is not proven is held and counts toward nobody.
7. **Checks**: if a check fails, nothing is saved and the old file stays.

After `clean.py`, read its warnings:

| Warning | What to do |
| --- | --- |
| `New occupations: N` | Open `data/reports/new_occupations.csv`. A misspelled or shortened occupation goes to `data/config/occupation_corrections.csv`; any other gets its category in `data/rules/occupation_categories.csv` |
| `Company names that may be one company: N groups` | Open `data/reports/employer_spellings.csv`: names apart only by THE, a legal form or, in one donor's filings, a typing slip, that the donor's own filings did not settle (`ARC` and `ARC LLC` filed by two unrelated donors). Read who files each one; when they are one firm, add a `spelling` row to `data/rules/employer_name_rules.csv`. Names that different organisations share (`COMPASS`, `LEGAL AID SOCIETY`) stay apart |
| `Donor identity rules joined a separation pair` (the run stops) | Usually after a pull: an amended report now names another person on a filing. Read the filing, then change the rule or the hold |
| `address rules matched no filing` | A row in `data/rules/address_rules.csv` is mistyped or no longer needed |
| `donor merge rules found no donor` | A row in `data/rules/donor_identity_rules.csv` needs an updated key |
| `earlier donor keys no longer used` | A donor was split or merged since the last run; check it |
| `previous employer rules found no filing` (from `resolve.py`) | A `sub_id` in `data/rules/previous_employers.csv` is mistyped |

### Where each decision goes

Nothing below needs a code change: add a row, then run `clean.py` again.

| To do this | Add a row to | A row looks like |
| --- | --- | --- |
| Give an occupation its category | `data/rules/occupation_categories.csv` | `DMD,MEDICAL / HEALTHCARE,why` |
| Fix a misspelled or shortened occupation | `data/config/occupation_corrections.csv` | `ATTORNY,ATTORNEY,typo` |
| Say a word names no field, so the donor's other filings at the employer give it | `data/config/word_lists.csv`, list `fieldless_occupations` | `fieldless_occupations,BROKER,` |
| Join two spellings of one company | `data/rules/employer_name_rules.csv`, action `spelling` | `GOOGLE LLC,GOOGLE,why,spelling,` |
| Rename a company, and say the text is a company | the same file, action `rename` | `SPGI,S&P GLOBAL,why,rename,` |
| Join a spelling for one donor only, when the text can name several firms (`APOLLO`) | the same file, with the `sub_id` of one of the donor's filings last; it holds for all of that donor's filings | `APOLLO,APOLLO GLOBAL MANAGEMENT,why,spelling,4033120261434810952` |
| Fix one filing (a title in the employer box, a wrong city) | `data/rules/filing_corrections.csv`, by `sub_id` | see the rows there |
| Fix how a person's name is written | `data/rules/contributor_name_rules.csv` | see the rows there |
| Fix an address | `data/rules/address_rules.csv` | see the rows there |
| Join two donors, keep two apart, or hold a filing | `data/rules/donor_identity_rules.csv` | see the rows there |
| Name a retired donor's previous employer | `data/rules/previous_employers.csv` | see the rows there |
| Give a company its office address | `data/reference/employer_locations.csv`. When a rule joins two spellings, the loader puts their offices under the reviewed name: no second edit | see the rows there |
| Add a state or territory, or change its map bounds | `data/reference/us_states.csv`, the one list of states | see the rows there |

How an occupation is read, in order: its spelling is corrected, an empty one takes the donor's one role at the
employer, it gets its category from the table (else from its last listed word, else OTHER), and last a word that
names no field takes the donor's field at the employer. The job a donor filed is never replaced by another one.

## 7. Review what the cleaning could not decide

After `clean.py`, some things need a person: an occupation with no category yet, two company names that may be
one company. The review app shows them on one page and writes your decision into the rules files.

```bash
python review.py
```

Then open http://127.0.0.1:8000 in your browser.

| Tab | What you do there | What it writes |
| --- | --- | --- |
| Summary | See how much waits, whether the checks passed, and which rule files you changed | nothing |
| New occupations | Choose the category of each new occupation | `data/rules/occupation_categories.csv` |
| Company spellings | Read who files each name, then say "one company" or "different companies" | `data/rules/employer_name_rules.csv` or `data/rules/employer_names_kept_apart.csv` |
| Held filings | Read the filings that count toward nobody, and why | nothing |

Every decision needs its source: what you read that proves it. A decision changes a rules file only. To make the
data follow, run `clean.py`, `geocode.py` and `resolve.py --apply` again, then commit the rules files.

The app has no login and listens on your own machine only. Do not put it on a server as it is.

## 8. Where things are

| Folder | What is in it |
| --- | --- |
| `data/raw/` | FEC data as `pull.py` keeps it, the same as the FEC. Never edit it by hand |
| `data/output/` | The cleaned file the database loads |
| `data/reports/` | Lists to review after `clean.py`: `new_occupations.csv`, `employer_spellings.csv`. Each run writes them; they are not kept in git |
| `data/rules/` | Reviewed decisions, every row with its `source`: names, companies, addresses, occupation categories, who is the same donor |
| `data/config/` | Spelling tables and `word_lists.csv`, the one file of word lists the code reads |
| `data/reference/` | Committees, company offices, leaders, states and ZIP centres |
| `data/cache/` | Map points and donor keys from earlier runs. Keep it: the map points save lookups, and without `donor_keys.csv` donors change key and reviewed merges come apart |
| `fec/` | The code, one folder per command: `pull`, `cleaning` (with `matching`), `geocoding`, `resolve`, `database` |

Each folder's `pipeline.py` lists its steps in order at the top; start reading there.

## 9. Optional settings

In `.env`, only if you need them:

| Setting | Use |
| --- | --- |
| `FEC_RPM` | FEC requests per minute (15 is safe) |
| `REVIEW_PORT` | The port of the review app (8000) |
| `NOMINATIM_URL`, `NOMINATIM_USER_AGENT`, `NOMINATIM_DELAY_SECONDS` | Use your own map server instead of the public one, name your project to it, or wait longer between requests |

## 10. Update the code and run the tests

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

Code rules: every function has type hints and a docstring; a name starting with `_` is used only in its own file;
`read_` reads a file, `apply_` applies reviewed rules, `clean_` is a cleaning step, `load_` writes to the
database; word lists live in `data/config/` and reviewed decisions in `data/rules/`, never inside the code.
