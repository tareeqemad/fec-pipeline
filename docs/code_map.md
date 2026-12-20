# Code map

Each root command calls `main` of one module. A file starts with its constants, then `main` (if it has one), then its
functions in the order the run calls them, each private helper (`_name`) below its first caller. Every path is a
constant of `fec/paths.py`; the project's own code is imported as modules (`from fec.clean import work`, then
`work.read_work(...)`), so each use names the file it comes from.

## Shared

| File | What it holds |
| --- | --- |
| `fec/paths.py` | Every file and folder: `RAW_FILINGS`, `CLEANED_FILINGS`, `CLEANED_OFFICES`, `DONOR_KEYS_CACHE`, `GEOCODE_CACHE`, one constant per rule file (`IDENTITY_RULES`, `ADDRESS_RULES`, `EMPLOYER_RULES`, `FILING_CORRECTIONS`, `OCCUPATIONS`) and the five together (`RULE_FILE_PATHS`, which `pull.py` reads to move rule rows), the reference files, one `*_REPORT` per report |
| `fec/common.py` | Constants and column lists at the top (`CLEANED_COLUMNS`, `ADDRESS_COLUMNS`, `POINT_COLUMNS`, `LOADED_COLUMNS`: the cleaned columns with the map point after `previous_employer`, `ADDRESS_TABLE_COLUMNS`, `OFFICE_COLUMNS`), log (`set_up_logging`, called by each `main`; `get_elapsed_text` for the closing line), settings (`read_env_file`, `get_env`), the two CSV readers (`read_text_csv`: every cell text; `read_pipeline_csv`: IDs text, blanks missing, numbers parsed), atomic writing (`write_csv_atomic`, `write_rows_atomic`, `write_json_atomic`), text helpers, the word lists of `data/config/words.csv` (`get_words`, `get_ordered_words`, `get_word_map`, `get_word_rows`), `select_action_rows`, `show_names` (LAST, FIRST from the two name boxes), the committees (`read_committees`, `read_committee_short_names`, `map_committee_names`), the states, a filing abroad (`is_abroad`, `ABROAD_STATE_CODE`), the ordinal pattern of a street number (`ORDINAL_ENDING`), `UnionFind`, `check_input` (logs and stops a stage on a missing column) |
| `fec/rules.py` | The five files of `data/rules`: `RULE_FILES` (each file's columns and actions, as tuples, the one list), `read_rule_files` (every file's rows, by file name, each file read once), `read_rule_rows` (one file, by its path constant; stops on a bad row), `find_named_filings` (every rule row naming a sub_id, for `gates.find_unmatched_rules`) |
| `fec/gates.py` | The quality gates: `run_quality_gates` and the list `CHECKS` (what must hold, the function that finds the breaking rows), read by `clean.py` and by the loader's input check; `find_unmatched_rules` (a rule row naming a filing that is not in the raw file stops `clean.py` before it cleans) |
| `fec/map_points.py` | The geocode cache as the other stages read it: `read_geocode_cache`, `get_accepted_coordinates` (a cached point a map may give), `can_have_point`; the cache key (`make_address_keys`, `split_address_key`) and `measure_distance_km`. `geocode.py` writes the cache; `clean.py` reads it here for the distance between two homes in the identity proposals |

## 1. `pull.py` (`fec/pull.py`): FEC API to `data/raw/contributions.csv`

`main` checks the committee against `data/reference/committees.csv` and rounds the period; `pull_committee` reads the
saved filings of that committee and period (`read_saved_dates`), asks the pages newest first (`iter_pages`, `fetch_page`, waiting
`MAX_TOTAL_WAIT` at most) and appends the new filings (`build_raw_row`, `read_amount`). It stops past the last saved date
(`_stop_before`) and compares the counts (`_compare_counts`); with `--full` it reads every page, then `drop_replaced` drops the
filings the FEC re-issued and moves the rule rows and key cache to the new sub_id (`common.write_rows_atomic`). Every
new filing carries the FEC's entity type, contributor ID and image number (`SOURCE_FIELDS`). A deep step raises
`PullError` (a bad amount included); `main` logs it and stops.

## 2. `clean.py` (`fec/clean/pipeline.py`): raw file to cleaned file, offices, key cache and reports

| Step | Function | What it does |
| --- | --- | --- |
| | `pipeline.main` | Reads the raw file and the rules, runs `clean`, the gates, saves, writes the reports |
| | `pipeline.clean` | The steps below, in order |
| read | `pipeline._read_filings` | The generation suffix, the date and the committee's short name (the sub_id is read as text by `common.read_pipeline_csv`; a repeated sub_id stops the run at a gate) |
| corrections | `work.apply_filing_corrections` | The reviewed work boxes of `filing_corrections.csv`, first, as filed text (log step 1/6) |
| names | `names.read_names` (`fec/clean/names.py`) | Name, name boxes and entity type: a reviewed row, else the FEC code of the filing; a filing with neither stops at a gate |
| addresses | `addresses.clean_addresses` (`fec/clean/addresses.py`) | Each filing alone, in this order: `mark_abroad` (filings abroad are left out of the rest), `clear_non_street`, `standardize_addresses` (USPS form, ZIP5, state and ZIP: `standardize_address`, `standardize_street`, `standardize_city`), `apply_address_rules` (rows of `address_rules.csv`) |
| work | `work.read_work` (`fec/clean/work.py`) | Each box looked up in `occupations.csv` and `employer_rules.csv` (`read_filing_work`, `read_box`) |
| match | `phases.identify_donors` (`fec/match/phases.py`) | Holds (`keys.find_held_groups`), profiles (`proof.build_profiles`), candidate pairs (`find_candidate_pairs`), joins on proof (`proof.rank_proof`, strongest first), reviewed merges, earlier keys (`keys.keep_earlier_keys`), checks (`keys.check_donors`) |
| by donor | `pipeline._align_donors` | `donor_names.name_donors` (the shown name, `choose_donor_name`), `donor_names.name_hold_groups` (a hold group shows its latest filing's name), `addresses.align_donor_addresses` (one spelling per house). Here a held filing becomes a donor of its own: the pass groups by `donor_key` for a confirmed filing and by `donor_key|sub_id` for a held one, because the filings of one hold group (one joint name) are not proven to be one person's, so no name, company or address of one may be written on another |
| employers | `work.resolve_employers` | A donor's own company rows, the donor rows (`_apply_donor_rows`), `employer_status` (what the filing states: retired, not_employed, self_employed, else empty), a retired filing's company to `previous_employer` (`find_previous_employers`) |
| gates | `gates.run_quality_gates` (`fec/gates.py`) | The list `CHECKS`; a failed gate stops the run and keeps the old file |
| save | `common.write_csv_atomic` | `paths.CLEANED_FILINGS` (columns `common.CLEANED_COLUMNS` only: `identity_status`, `contributor_name` and the other working columns stay in memory), `paths.CLEANED_OFFICES` (`offices.clean_employer_offices`), `paths.DONOR_KEYS_CACHE` |
| reports | `reports.write_reports` (`fec/clean/reports.py`) | `list_new_occupations`, `list_employer_spellings`, `list_identity_proposals`, `list_name_forms`. The identity proposals give the distance between two homes from the map points of the geocode cache: `write_reports` reads the cache (`map_points.read_geocode_cache`) and `list_identity_proposals` keeps only the points a map may give (`map_points.get_accepted_coordinates`); `clean.py` does not import `geocode.py` |

Working columns: they live in memory inside `clean.py` and are never saved.

| Column | Written by | Read by |
| --- | --- | --- |
| `contributor_name` | `names.read_names`, then the by-donor pass | matching, the reports |
| `_generational_suffix` | `pipeline._read_filings` | `proof.build_profiles`, `keys.check_donors` |
| `_company` | `work.read_work`: the company a filing names, whatever its status | matching (proof), `work.resolve_employers`, the identity proposals |
| `_work_status`, `_employer_text`, `_occupation_text` | `work.read_work` | `work.resolve_employers`, `reports.list_new_occupations` |
| `identity_status` | `phases.identify_donors`: `held` or `confirmed` | the by-donor pass, `work.resolve_employers`, the reports |
| `_first_name_forms`, `_name_reviewed` | `donor_names.name_donors` | `reports.list_name_forms` |

Matching files: `fec/match/proof.py` (the name reader `read_name_parts`, profiles, `share_street`, `share_zip5`,
`rank_proof`, which holds the rule that an employer proves only with a shared state, `share_proof` (`rank_proof` on
two sides of cleaned filings, for `changes.py`),
`share_a_full_name`, the identity proposals, `collect_proof` for `changes.py`), `fec/match/phases.py` (the name
phases and the joins; `identify_donors` gives a held filing the status `held` and its hold key),
`fec/match/keys.py` (`IdentityRules`, held filings and their keys (`find_held_groups`; `find_held_keys`, the keys
the `hold` and `hold_address` rows give, and `find_held_filings`, which `geocode.py` and `changes.py`
read without building the other identity rules), keys, `separate` rows (`build_name_places`), `check_donors`), `fec/match/donor_names.py` (one shown
name per donor; `choose_donor_name` also notes the first names no row links, `list_unlinked_first_names`, which
`reports.list_name_forms` writes to `name_forms.csv`).

## 2b. `categorize.py` (`fec/categorize.py`): new occupations to proposed rows

`main` reads `new_occupations.csv` (`read_new_occupations`, leaving out the texts the report marks `read_otherwise`;
`--try` asks for the texts given and writes nothing),
builds the request from the reviewed rows (`read_job_categories`, `build_request`, `read_reviewed_examples`), asks
once per batch (`ask_claude`) and appends the answers to `occupations.csv` (`append_table_rows`, LF, the columns of
`rules.RULE_FILES`), marked as not read by the owner, after each batch. An API error stops it; a batch the model
answers in another format, or does not finish, is logged as a warning and gets no row.

## 3. `geocode.py` (`fec/geocode.py`): map points

`main` reads the cleaned file as text (`common.read_text_csv`), the cache (`map_points.read_geocode_cache`), the `left_as_filed`
rows of `address_rules.csv` and the held keys, makes each filing's address key once (`map_points.make_address_keys`),
then `geocode_addresses` (with `--cache-only` it asks no map service; else Census batch `ask_census`,
then `ask_nominatim`, which keeps the Nominatim pace of `read_nominatim_settings`), `set_coordinates` (only points
`map_points.get_accepted_coordinates` passes), `write_address_review` (`address_review.csv`; a held key,
`keys.find_held_keys`, is no donor's house; the house number is `addresses.get_house_number`), then writes the cleaned file in place with
the columns `common.LOADED_COLUMNS` (the cleaned columns as read, and `latitude`, `longitude`).

## 3b. `changes.py` (`fec/changes.py`): what changed against main

`main` reads both files (`read_cleaned`: today's, and the base's from git, `--base`, default `main`, or from disk,
`--base-file`) today's identity rules, and the held keys of each side (today's, and those of the base's own
`identity_rules.csv`, `read_held_keys_at`), adds each side's status and name, then `build_report` (`add_status_and_name`: a filing is held when
its key is a held key of its own side's `hold` rows, and its name is written from the two name boxes; the key maps,
the reviewed joins and each side's filings by donor key are built once, then `list_joins`, `list_splits`, `list_renames`, `list_status_changes`,
`list_removed_filings`, `list_new_places`, `list_changed_cells`, `sum_new_filings`; proof is `proof.collect_proof`,
which reads a retired filing's `previous_employer` as its employer), writes `changes.csv` and `changes_summary.csv`,
then `stop_on_unreviewed` exits 1 on a join or split with no reviewed row.

## 4. `loader.py` (`fec/database/load.py`): cleaned file to PostgreSQL

`main` stops unless given `--reset`, reads and checks the input (`read_load_input`: the
same `gates.run_quality_gates`, `check_leadership`; no rule file), connects (`get_db_config`; the roles `DATABASE_OWNER` and
`DATABASE_READER` are constants of `load.py`), checks the roles and extensions (`check_reader_role`,
`check_extensions`), then in one transaction (`_reload_tables`): `reset_schema`, `create_schema`
(`fec/database/schema.sql`), the tables (`fec/database/tables.py`: `load_categories_and_committees`, `load_donors`, `load_addresses`,
`load_employers`, `load_donor_links`, `load_contributions`, `load_reference_tables`, `load_leadership`; the first five `load_` steps also write their table's IDs on the filings, which the
later steps match; the column
lists `EMPLOYMENT_COLUMNS`, cleaned column to `donor_employments` column, and `CONTRIBUTION_COLUMNS`, the IDs of a
`contributions` row),
`check_loaded_totals` (rolls back on a mismatch), `tables.set_id_sequences`, `refresh_donor_profiles`, `grant_read_access`. Every row goes in through
`tables.insert_rows`, which writes names in normal capitals (`display_case.get_display_case`). A table's ID is its row
number after sorting by its natural key (`tables.number_rows`); foreign keys are matched by `tables.find_ids`.

## Where a usual change goes

| To | Change |
| --- | --- |
| Add a committee to pull | A row of `data/reference/committees.csv`, then `python pull.py <id> --period <year>` |
| Add a two-year period | Nothing in code: `--period` takes it; the FEC links of a rule's `source` name their periods |
| Add a column to the cleaned file and the database | `common.CLEANED_COLUMNS` (anywhere: `common.LOADED_COLUMNS` follows it and puts the map point after `previous_employer`), the clean step that fills it, the table in `fec/database/schema.sql` and its column list in `fec/database/tables.py` (`EMPLOYMENT_COLUMNS`, `CONTRIBUTION_COLUMNS` or its `load_` function), the views of `schema.sql` that should show it (`v_donor_current_employment`, `v_donor_profile`, `mv_donor_profile`, `giving`), then the golden file (`python tests/fixtures/build_golden.py --expected`) |
| Add a kind of reviewed row | Its action in `rules.RULE_FILES` (columns it fills, columns naming its case) and the step that applies it |
| Add a word to a word list | A row of `data/config/words.csv` |
| Add a report | Its path in `fec/paths.py` and one entry of the list in `reports.write_reports` |
| Add a quality gate | One entry of `gates.CHECKS` (what must hold, the function that finds the breaking rows) |
| Change a threshold | The constant at the top of its file. Pull: `pull.PER_PAGE`, `pull.MAX_TOTAL_WAIT`. Map: `geocode.CENSUS_BATCH_SIZE`. Model: `categorize.TEXTS_PER_REQUEST`. Gates: `gates.MOST_DAYS_DATED_AHEAD`. Reports: `reports.FEC_EMPLOYER_LENGTH`. Matching: `keys.KEY_LENGTH`. Words and names: `reports._SHORTEST_INITIALS`. Work boxes: `work._SHORTEST_NAME_WITH_A_SLIP`, `work._SHORTEST_NAME_WITH_TWO_SLIPS`, `work._LONGEST_EMPTY_TEXT`. Addresses: `addresses.LONGEST_SHORT_FORM`, `addresses.MIN_STREET_WORDS`, `addresses.SHORTEST_ZIP_START`, `addresses.SHORTEST_STREET_NAME` |
| Fix a reading of one text, address, name or person | A row of `data/rules/` with its `source`, never code |

## Where to find

| Question | File and function |
| --- | --- |
| Where is a donor's shown name chosen | `fec/match/donor_names.py`: `name_donors`, `choose_donor_name` |
| Where is proof defined | `fec/match/proof.py`: `rank_proof` (`share_street`, `share_zip5`); `share_proof` asks it of two sides of cleaned filings |
| How does a reviewed address row apply | `fec/clean/addresses.py`: `apply_address_rules`, on the filings in standard form before any rule |
| How is a held filing kept apart | `fec/match/keys.py`: `find_held_groups`; `fec/match/phases.py`: `identify_donors` (status `held`, the hold key `keys.build_hold_key`) |
| How does a new occupation get a category | `fec/clean/work.py`: `read_work` looks it up in `occupations.csv`; a text with no row goes to `new_occupations.csv` and `fec/categorize.py` proposes a row |
| Where are company offices built | `fec/clean/offices.py`: `clean_employer_offices` (written by `clean.py`, loaded by `tables.load_employers`) |
| What stops a run | `logger.error` then `raise SystemExit(1)`, nothing else: each `main` catches the `ValueError` of a bad rule row (`rules.read_rule_rows`) and of a broken check, `pull.main` its `PullError`, `categorize.main` an API error (an answer in another format only skips its batch, with a warning), `loader.main` a failed connection; `common` logs and stops itself on a missing column (`check_input`), a missing word list or a word filed twice in one list (`get_word_rows`, `get_word_map`), a missing required setting (`get_env`) and a file another program holds open (`_replace_file`); `clean.py` on a missing raw file and on a failed gate (`gates.run_quality_gates`) |
