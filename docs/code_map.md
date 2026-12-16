# Code map

Each root command calls `main` of one module. A file starts with its constants, then `main` (if it has one), then its
functions in the order the run calls them, each private helper (`_name`) below its first caller. Every path is a
constant of `fec/paths.py`; the project's own code is imported as modules (`from fec.clean import work`, then
`work.read_work(...)`), so each use names the file it comes from.

## Shared

| File | What it holds |
| --- | --- |
| `fec/paths.py` | Every file and folder: `RAW_FILINGS`, `CLEANED_FILINGS`, `CLEANED_OFFICES`, `DONOR_KEYS_CACHE`, `GEOCODE_CACHE`, the rule and reference files, one `*_REPORT` per report |
| `fec/common.py` | Log (`get_logger`), settings (`load_env`, `get_env`), file reading and atomic writing, text helpers, the word lists of `data/config/words.csv` (`get_words`, `get_ordered_words`, `get_word_map`, `get_word_rows`), the column lists (`CLEANED_COLUMNS`, `LOADED_COLUMNS`: the cleaned columns with the coordinates after `previous_employer`, `OFFICE_COLUMNS`), `show_names` (LAST, FIRST from the two name boxes), the committees, the states, `check_input` (logs and stops a stage on a missing column) |
| `fec/rules.py` | The five files of `data/rules`: `RULE_FILES` (each file's columns and actions, the one list), `read_rules` (every file, checked, as one `Rules`), `read_rule_rows` (one file; stops on a bad row), `apply_filing_corrections` |

## 1. `pull.py` (`fec/pull.py`): FEC API to `data/raw/contributions.csv`

`main` checks the committee against `data/reference/committees.csv` and rounds the period; `pull_committee` asks
every page (`iter_pages`, `fetch_page`, waiting `MAX_TOTAL_WAIT` at most), appends the new filings (`build_raw_row`), then
`drop_replaced` drops the filings the FEC re-issued and moves the rule rows and key cache to the new sub_id. Every
new filing carries the FEC's entity type, contributor ID and image number (`SOURCE_FIELDS`). A deep step raises
`PullError`; `main` logs it and stops.

## 2. `clean.py` (`fec/clean/pipeline.py`): raw file to cleaned file, offices, key cache and reports

| Step | Function | What it does |
| --- | --- | --- |
| | `pipeline.main` | Reads the raw file and the rules, runs `clean`, the gates, saves, writes the reports |
| | `pipeline.clean` | The steps below, in order |
| read | `pipeline._read_filings` | The sub_id as text, the generation suffix, the date; a repeated sub_id is dropped |
| corrections | `rules.apply_filing_corrections` | The reviewed work boxes of `filing_corrections.csv`, first, as filed text (log step 1/6) |
| names | `names.read_names` (`fec/clean/names.py`) | Name, name boxes and entity type: a reviewed row, else the FEC code of the filing; a filing with neither stops at a gate |
| addresses | `addresses.clean_addresses` (`fec/clean/addresses.py`) | Each filing alone: `mark_foreign`, `standardize_addresses` (USPS form, `standardize_street`, `standardize_city`), `clear_non_street`, the ZIP5, `apply_address_rules` (rows of `address_rules.csv`), `settle_state_and_zip` |
| work | `work.read_work` (`fec/clean/work.py`) | Each box looked up in `occupations.csv` and `employer_rules.csv` (`read_filing_work`, `read_box`, `read_status_word`) |
| match | `phases.identify_donors` (`fec/match/phases.py`) | Holds (`keys.find_held_groups`), profiles (`proof.build_profiles`), candidate pairs (`find_candidate_pairs`), joins on proof (`proof.share_proof`), reviewed merges, earlier keys (`keys.keep_earlier_keys`), checks (`keys.validate_donors`) |
| by donor | `pipeline._align_donors` | `donor_names.name_donors` (the shown name, `choose_donor_name`), `work.apply_donor_company_rows`, `addresses.align_donor_addresses` (one spelling per house). Here a held filing becomes a donor of its own: the pass groups by `donor_key` for a confirmed filing and by `donor_key|sub_id` for a held one, because the filings of one hold group (one joint name) are not proven to be one person's, so no name, company or address of one may be written on another |
| employers | `work.resolve_employers` | `employer_status` (what the filing states: retired, not_employed, self_employed, else empty), a retired filing's company to `previous_employer` |
| gates | `pipeline.run_quality_gates` | The list `CHECKS`; a failed gate stops the run and keeps the old file |
| save | `common.write_csv_atomic` | `paths.CLEANED_FILINGS` (columns `common.CLEANED_COLUMNS` only: `identity_status`, `contributor_name` and the other working columns stay in memory), `paths.CLEANED_OFFICES` (`work.clean_employer_offices`), `paths.DONOR_KEYS_CACHE` |
| reports | `pipeline.write_reports` | `list_new_occupations`, `list_employer_spellings`, `proof.list_identity_proposals`, `list_name_forms`. `pipeline` imports `geocode` for one thing: the identity proposals give the distance between two homes from the map points of the geocode cache (`geocode.read_geocode_cache`, `get_accepted_coordinates`) |

Matching files: `fec/match/proof.py` (the name reader `read_filed_name`, profiles, `share_street`, `share_zip5`, `share_proof`, `rank_proof`, `may_first_names_match`, the
identity proposals), `fec/match/phases.py` (the name phases and the joins), `fec/match/keys.py` (`IdentityRules`,
held filings and their keys (`find_held_keys`, which `geocode.py` and `changes.py` read), keys, `separate` rows, `validate_donors`), `fec/match/donor_names.py` (one shown name per donor).

## 2b. `categorize.py` (`fec/categorize.py`): new occupations to proposed rows

`main` reads `new_occupations.csv` (`read_new_occupations`, leaving out `find_texts_read_otherwise`), builds the request
from the reviewed rows (`build_request`, `read_reviewed_examples`), asks once per batch (`ask_claude`) and appends
the answers to `occupations.csv` (`append_table_rows`), marked as not read by the owner.

## 3. `geocode.py` (`fec/geocode.py`): map points

`main` reads the cleaned file and the cache (`read_geocode_cache`), `geocode_addresses` (Census batch
`check_with_census`, then `ask_nominatim`), `apply_coordinates` (only points `get_accepted_coordinates` passes),
`write_address_review` (`address_review.csv`; a held key, `keys.find_held_keys`, is no donor's house), then rewrites
the cleaned file in place with the columns `common.LOADED_COLUMNS` (the cleaned columns and `latitude`, `longitude`),
after checking that no column `clean.py` wrote changed.

## 3b. `changes.py` (`fec/changes.py`): what changed against main

`main` reads both files (`read_cleaned_from_git`), `build_report` (`add_status_and_name`: a filing is held when its
key is a held key of the `hold` rows, and its name is written from the two name boxes; then `list_joins`, `list_splits`, `list_renames`,
`list_status_changes`, `list_removed_filings`, `list_new_places`, `list_changed_cells`, `sum_new_filings`), writes
`changes.csv` and `changes_summary.csv`, then `stop_on_unreviewed` exits 1 on a join or split with no reviewed row.

## 4. `loader.py` (`fec/database/load.py`): cleaned file to PostgreSQL

`main` reads and checks the input (`read_load_input`: the same `run_quality_gates`, `check_leadership`), checks the
roles and extensions, then in one transaction (`_reload_tables`): `reset_schema`, `create_schema`
(`fec/database/schema.sql`), the tables (`fec/database/tables.py`: `load_lookups`, `load_donors`, `load_addresses`,
`load_employers`, `load_donor_links`, `load_contributions`, `load_reference_tables`, `load_leadership`; the column
lists `EMPLOYMENT_COLUMNS`, cleaned column to `donor_employments` column, and `CONTRIBUTION_COLUMNS`, the IDs of a
`contributions` row),
`check_loaded_totals` (rolls back on a mismatch), `set_id_sequences`, `refresh_donor_profiles`, `grant_read_access`. Every row goes in through
`tables.insert_rows`, which writes names in normal capitals (`display_names.case_name`). A table's ID is its row
number after sorting by its natural key (`tables.number_rows`); foreign keys are matched by `tables.find_ids`.

## Where a usual change goes

| To | Change |
| --- | --- |
| Add a committee to pull | A row of `data/reference/committees.csv`, then `python pull.py <id> --period <year>` |
| Add a two-year period | Nothing in code: `--period` takes it; the FEC links of a rule's `source` name their periods |
| Add a column to the cleaned file and the database | `common.CLEANED_COLUMNS` (anywhere: `common.LOADED_COLUMNS` follows it and puts the coordinates after `previous_employer`), the clean step that fills it, the table in `fec/database/schema.sql` and its column list in `fec/database/tables.py` (`EMPLOYMENT_COLUMNS`, `CONTRIBUTION_COLUMNS` or its `load_` function) (four places: the file, the step, the table and the load) |
| Add a kind of reviewed row | Its action in `rules.RULE_FILES` (columns it fills, columns naming its case) and the step that applies it |
| Add a word to a word list | A row of `data/config/words.csv` |
| Add a report | Its path in `fec/paths.py` and one entry of the list in `pipeline.write_reports` |
| Add a quality gate | One entry of `pipeline.CHECKS` (what must hold, the function that finds the breaking rows) |
| Change a threshold | The constant at the top of its file. Pull: `pull.PER_PAGE`, `pull.MAX_TOTAL_WAIT`. Map: `geocode.CENSUS_BATCH_SIZE`. Model: `categorize.TEXTS_PER_REQUEST`. Gates: `pipeline.MOST_DAYS_DATED_AHEAD`, `pipeline.FEC_EMPLOYER_LENGTH`. Matching: `proof.SURNAME_EDITS_ALLOWED`, `proof.SHORTEST_FIRST_NAME_COMPARED`, `proof.SHORT_FORM_LETTERS_LESS`, `proof.SHORTEST_SURNAME_COMPARED`, `phases.SHORTEST_NAME_WORD`, `phases.MOST_EXTRA_SURNAME_WORDS`, `keys.KEY_LENGTH`. Words and names: `common.SHORTEST_WORD_WITH_TWO_SLIPS`, `common.SHORTEST_INITIALS`, `names._FEWEST_LETTERS_OF_A_FILED_EMPLOYER`. Work boxes: `work._SHORTEST_NAME_WITH_A_SLIP`, `work._SHORTEST_NAME_WITH_TWO_SLIPS`, `work._SHORTEST_STATUS_TEXT`, `work._MIN_PREFIX`, `work._LONGEST_TEXT_NAMING_NOTHING`. Addresses: `addresses.LONGEST_SHORT_FORM_DROPPING_CONSONANTS`, `addresses.SHORTEST_CITY_WITH_A_SLIP`, `addresses.FEWEST_LETTERS_OF_A_PLACE`, `addresses.SHORTEST_PLACE_TEXT`, `addresses.STREET_WORDS_BEFORE_THE_PLACE`, `addresses.SHORTEST_ZIP_START`, `addresses.SHORTEST_NAME_IN_A_STREET_BOX` |
| Fix a reading of one text, address, name or person | A row of `data/rules/` with its `source`, never code |

## Where to find

| Question | File and function |
| --- | --- |
| Where is a donor's shown name chosen | `fec/match/donor_names.py`: `name_donors`, `choose_donor_name` |
| Where is proof defined | `fec/match/proof.py`: `share_proof` (`share_street`, `share_zip5`) |
| How does a reviewed address row apply | `fec/clean/addresses.py`: `apply_address_rules`, on the filings in standard form before any rule |
| How is a held filing kept apart | `fec/match/keys.py`: `find_held_groups`, `hold_unproven_filings` (status `held`, its own key) |
| How does a new occupation get a category | `fec/clean/work.py`: `read_work` looks it up in `occupations.csv`; a text with no row goes to `new_occupations.csv` and `fec/categorize.py` proposes a row |
| Where are company offices built | `fec/clean/work.py`: `clean_employer_offices` (written by `clean.py`, loaded by `tables.load_employers`) |
| What stops a run | `logger.error` then `raise SystemExit(1)`, nothing else: each `main` catches the `ValueError` of a bad rule row (`rules.read_rule_rows`) and of a broken check, `pull.main` its `PullError`; `common.check_input` logs and stops itself; `pipeline.run_quality_gates` |
