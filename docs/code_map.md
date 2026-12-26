# Code map

Two rules place every file:

1. The root command `X.py` calls `main` of `fec/X.py`. That `main` lists the steps of the command: start reading there.
2. Imports go down only (`tests/test_imports.py` checks it). A command module may import any folder. No folder imports a
   command, and no command imports another.

| Folder | May import |
| --- | --- |
| `fec/shared/` | `shared` |
| `fec/cleaning/` | `shared`, `cleaning` |
| `fec/matching/` | `shared`, `cleaning`, `matching` |
| `fec/geocoding/` | `shared`, `cleaning`, `matching`, `geocoding` |
| `fec/database/` | `shared`, `database` |

## The files

```text
fec/
  pull.py            FEC API to the raw file
  clean.py           raw file to the cleaned files, the key cache and five reports
  categorize.py      new occupations to proposed rows
  geocode.py         the lookup loop, the cache entries, the points on filings and offices
  loader.py          input checks, connection, one transaction, totals, grants
  shared/
    paths.py         every file and folder
    runs.py          log, settings of .env, input checks
    files.py         reading and writing CSV and JSON
    text_tools.py    small text helpers
    word_lists.py    the lists of words.csv, legal forms, states
    filing_columns.py  the columns of the cleaned files
    committee_list.py  the committees of committees.csv
    rules.py         the six rule files: their columns, their actions, reading them
    receipts.py      the campaign an earmarked gift is for
    gates.py         the quality gates of the cleaned filings
  cleaning/
    names.py         a filing's name, name boxes and entity type
    addresses.py     standard form, reviewed fixes, one house spelling per donor
    companies.py     reviewed company names, and each company's one office
    work.py          the two work boxes, occupations, status, previous employer
    reports.py       the five reports of clean.py
  matching/
    committees.py    verified payer IDs, reported and resolved destinations, receipt evidence
    filed_names.py   a name as matching reads it: parts, generation suffix, nicknames
    proof.py         profiles, and what proves one person
    joins.py         candidate pairs, joins on proof, one key per donor
    keys.py          identity rules, donor keys, holds, separations
    donor_names.py   the one shown name of a donor
  geocoding/
    map_points.py    the geocode cache, address key, accepted point, distance
    services.py      Census batch and Nominatim: requests, retries, reading answers
    review.py        the addresses a person must read, the distance between proposed donors
  database/
    tables.py        each table's rows, and inserting them
    display_case.py  names in normal capitals
    schema.sql       tables, views and indexes
```

In a file: constants, then `main` if it has one, then the functions in the order the run calls them, each helper below
its first caller. A name only its own file uses starts with `_`, a constant and a class too (`tests/test_names.py`).

## The commands

| Command | Reads | Writes |
| --- | --- | --- |
| `pull.py` | the FEC API, `committees.csv` | `data/raw/contributions.csv`, new campaigns in `earmarked_committees.csv`; with `--full` also `replaced_filings.csv`, and the new sub_id in `data/rules` and `donor_keys.csv` |
| `clean.py` | the raw file, `data/rules`, `data/config`, `data/reference`, `donor_keys.csv` | `contributions_cleaned.csv`, `employer_offices_cleaned.csv`, `donor_keys.csv`, and the reports `new_occupations.csv`, `employer_spellings.csv`, `identity_proposals.csv`, `name_forms.csv`, `committee_review.csv` |
| `categorize.py` | `new_occupations.csv`, `occupations.csv`, the Claude API | rows of `occupations.csv` |
| `geocode.py` | the two cleaned files, `identity_proposals.csv`, the geocode cache, `address_rules.csv`, `identity_rules.csv`, the map services (none with `--cache-only`) | the map points in the two cleaned files, the geocode cache, `address_review.csv`, the distances of `identity_proposals.csv` |
| `loader.py --reset` | the two cleaned files, `data/reference` | PostgreSQL, rebuilt in one transaction |

## Working columns

They live in memory and are never saved.

| Column | Written by | Read by |
| --- | --- | --- |
| `contributor_name` | `names.read_names`, then `donor_names` | matching, the reports |
| `_generational_suffix` | `clean._read_filings` | `proof.build_profiles`, `keys.check_donors` |
| `_company` | `work.read_work`: the company a filing names, whatever its status | `proof.build_profiles`, `companies.apply_donor_rows`, the identity proposals |
| `_work_status` | `work.read_work` | `work.resolve_employers` |
| `_employer_text` | `work.read_work` | `companies.apply_donor_rows`, `reports.list_new_occupations` |
| `_occupation_text` | `work.read_work` | `reports.list_new_occupations` |
| `identity_status` | `joins.identify_donors`: `held` or `confirmed` | the steps by donor, the reports |
| `_first_name_forms`, `_name_reviewed` | `donor_names.name_donors` | `reports.list_name_forms` |
| `_address_key` | `geocode.main` | the lookups, `review.py` |

## Where a usual change goes

| To | Change |
| --- | --- |
| Fix a reading of one text, address, name or person | A row of `data/rules/` with its `source`, never code |
| Add a word to a word list | A row of `data/config/words.csv` |
| Refresh one registry cycle | `python pull.py <id> --period <year> --history-only` updates only `committee_history.csv` |
| Add a committee to pull | A row of `data/reference/committees.csv`, then `python pull.py <id> --period <year>` |
| Add a two-year period | Nothing in code: `--period` takes it |
| Add a column to the cleaned file and the database | `filing_columns.CLEANED_COLUMNS`, the cleaning step that fills it, the table and views of `schema.sql`, the column list in `tables.py` (`_EMPLOYMENT_COLUMNS`, `_CONTRIBUTION_COLUMNS` or its `_build_` function), then `python tests/fixtures/build_golden.py --expected` |
| Add a kind of reviewed row | Its action in `rules.RULE_FILES`, and the step that applies it |
| Add a report | Its path in `paths.py`, and one entry in `reports.write_reports` |
| Add a quality gate | One entry of `gates.CHECKS` |
| Change a threshold | The constant at the top of its file. Pull: `pull.PER_PAGE`, `pull._MAX_TOTAL_WAIT`. Map: `geocode._CENSUS_BATCH_SIZE`. Model: `categorize._TEXTS_PER_REQUEST`. Gates: `gates._MOST_DAYS_DATED_AHEAD`. Matching: `keys._KEY_LENGTH`. Work boxes: `work._LONGEST_EMPTY_TEXT`. Shown names: `donor_names._SHORTEST_FULL_NAME`. Addresses: `addresses._MIN_STREET_WORDS`, `addresses._SHORTEST_ZIP_START`, `addresses._SHORTEST_STREET_NAME`. Reports: `reports._FEC_EMPLOYER_LENGTH`, `reports._SHORTEST_INITIALS`, `reports._SHORTEST_NAME_WITH_A_SLIP`, `reports._SHORTEST_NAME_WITH_TWO_SLIPS` |

## What stops a run

A step raises what is wrong; `main` runs the steps under `runs.stop_on(...)`, which logs it and exits with 1. Two things
stop by themselves: a bad `words.csv`, read at import, and a file another program holds open.

| Command | Stops on |
| --- | --- |
| all | a missing column, setting or word list, a word filed twice in one list, a file another program holds open |
| `pull.py` | an unknown committee, an API error, a raw file cut by an interrupted run |
| `clean.py` | a missing raw file, a bad rule row or office row, a rule row naming a sub_id that is not filed, a broken check, a failed quality gate (the old files stay) |
| `categorize.py` | a missing `new_occupations.csv`, a bad rule row, an API error |
| `geocode.py` | a missing cleaned file, a bad rule row; a map service that is down only leaves addresses for the next run |
| `loader.py` | input that is missing or breaks a gate, a failed connection; an error inside the transaction rolls everything back |
