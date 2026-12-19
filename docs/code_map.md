# Code map

Each root command calls `main` of one module. A file starts with its constants, then `main` (if it has one), then its
functions in the order the run calls them, each private helper (`_name`) below its first caller. Every path is a
constant of `fec/paths.py`; the project's own code is imported as modules (`from fec.clean import work`, then
`work.read_work(...)`), so each use names the file it comes from.

## Shared

| File | What it holds |
| --- | --- |
| `fec/paths.py` | Every file and folder: `RAW_FILINGS`, `CLEANED_FILINGS`, `CLEANED_OFFICES`, `DONOR_KEYS_CACHE`, `GEOCODE_CACHE`, one constant per rule file (`IDENTITY_RULES`, `ADDRESS_RULES`, `EMPLOYER_RULES`, `FILING_CORRECTIONS`, `OCCUPATIONS`), the reference files, one `*_REPORT` per report |
| `fec/common.py` | Constants and column lists at the top (`CLEANED_COLUMNS`, `ADDRESS_COLUMNS`, `POINT_COLUMNS`, `LOADED_COLUMNS`: the cleaned columns with the map point after `previous_employer`, `ADDRESS_TABLE_COLUMNS`, `OFFICE_COLUMNS`), log (`get_logger`), settings (`load_env`, `get_env`), the two CSV readers (`read_text_csv`: every cell text; `read_pipeline_csv`: IDs text, blanks missing, numbers parsed), atomic writing (`write_csv_atomic`, `write_rows_atomic`, `write_json_atomic`), text helpers, the word lists of `data/config/words.csv` (`get_words`, `get_ordered_words`, `get_word_map`, `get_word_rows`), `select_action_rows`, `show_names` (LAST, FIRST from the two name boxes), the committees, the states, the geocode cache key (`make_address_keys`), `UnionFind`, `check_input` (logs and stops a stage on a missing column) |
| `fec/rules.py` | The six files of `data/rules`: `RULE_FILES` (each file's columns and actions, the one list), `read_rules` (every file, checked, as one `Rules`), `read_rule_rows` (one file, by its path constant; stops on a bad row), `apply_filing_corrections` |

## 1. `pull.py` (`fec/pull.py`): FEC API to `data/raw/contributions.csv`

`main` checks the committee against `data/reference/committees.csv` and rounds the period; `pull_committee` reads the
saved IDs of that committee and period (`read_saved_ids`), asks every page (`iter_pages`, `fetch_page`, waiting
`MAX_TOTAL_WAIT` at most), appends the new filings (`build_raw_row`, `read_amount`), then `drop_replaced` drops the
filings the FEC re-issued and moves the rule rows and key cache to the new sub_id (`common.write_rows_atomic`). Every
new filing carries the FEC's entity type, contributor ID and image number (`SOURCE_FIELDS`). A deep step raises
`PullError` (a bad amount included); `main` logs it and stops.

## 2. `clean.py` (`fec/clean/pipeline.py`): raw file to cleaned file, offices, key cache and reports

| Step | Function | What it does |
| --- | --- | --- |
| | `pipeline.main` | Reads the raw file and the rules, runs `clean`, the gates, saves, writes the reports |
| | `pipeline.clean` | The steps below, in order |
| read | `pipeline._read_filings` | Read sub_id as text, the generation suffix, date and committee. The quality gates reject duplicate sub_ids |
| corrections | `rules.apply_filing_corrections` | The reviewed work boxes of `filing_corrections.csv`, first, as filed text (log step 1/6) |
| names | `names.read_names` (`fec/clean/names.py`) | Name, name boxes and entity type: a reviewed row, else the FEC code of the filing; a filing with neither stops at a gate |
| addresses | `addresses.clean_addresses` (`fec/clean/addresses.py`) | Each filing alone, in this order: `mark_foreign` (filings abroad are left out of the rest), `clear_non_street`, `standardize_addresses` (USPS form, ZIP5, state and ZIP: `standardize_address`, `standardize_street`, `standardize_city`), `apply_address_rules` (rows of `address_rules.csv`) |
| work | `work.read_work` (`fec/clean/work.py`) | Each box looked up in `occupations.csv` and `employer_rules.csv` (`read_filing_work`, `read_box`, `read_status_word`) |
| match | `phases.identify_donors` (`fec/match/phases.py`) | Resolve holds, run `match_donors` for the remaining individuals, reuse earlier keys, then validate groups |
| by donor | `pipeline._align_donors` | `donor_names.name_donors` (the shown name, `choose_donor_name`), `addresses.align_donor_addresses` (one spelling per house). Here a held filing becomes a donor of its own: the pass groups by `donor_key` for a confirmed filing and by `donor_key|sub_id` for a held one, because the filings of one hold group (one joint name) are not proven to be one person's, so no name, company or address of one may be written on another |
| employers | `work.resolve_employers` | A donor's own company rows (`_apply_donor_company_rows`), `employer_status` (what the filing states: retired, not_employed, self_employed, else empty), a retired filing's company to `previous_employer` (`find_previous_employers`) |
| gates | `pipeline.run_quality_gates` | `_find_broken_checks` pairs each requirement with the rows that fail it. A failed gate stops the run and keeps the old file |
| save | `common.write_csv_atomic` | `paths.CLEANED_FILINGS` (columns `common.CLEANED_COLUMNS` only: `identity_status`, `contributor_name` and the other working columns stay in memory), `paths.CLEANED_OFFICES` (`work.clean_employer_offices`), `paths.DONOR_KEYS_CACHE` |
| reports | `pipeline.write_reports` | `list_new_occupations`, `list_employer_spellings`, `proof.list_identity_proposals`, `list_name_forms`. Two modules import `geocode`, for one thing: the identity proposals give the distance between two homes from the map points of the geocode cache. `pipeline` reads the cache (`geocode.read_geocode_cache`) and `proof` keeps only the points it would accept (`geocode.get_accepted_coordinates`) |

### Trace two receipts through matching

Start in [match_donors](../fec/match/phases.py#L43). Its caller has already set aside held filings and
organizations. To follow just one example, run this test in your debugger with a breakpoint on
`unproven = matcher.join_on_proof(candidates)`. The test uses synthetic data and runs in both row orders.

```sh
python -m pytest -q tests/test_hard_rules.py -k missing_middle
```

The first case has three receipts at one street. Receipt 1 has middle initial A, receipt 2 has no
middle name and receipt 3 has initial S. These are the values to inspect on the first call.

| Stop | What to inspect | What happens in this case |
| --- | --- | --- |
| `build_profiles` returns | `dict(zip(individuals["sub_id"], profile_ids))` | Three distinct profiles. Equal IDs would already be one profile. |
| `find_candidate_pairs` returns | `candidates` | All three pairs qualify by surname and first name. |
| `join_on_proof` builds `ranks` | Keys missing from `ranks` versus values of `None` | The direct A/S conflict removes 1 and 3 as a pair. The other two pairs have street rank 0. A value of `None` would mean insufficient proof. |
| `_check_batch` | `trial.members`, then `reasons` | Both street links together would connect A and S. Each gets the same conflict reason. |
| `join_on_proof` returns | `unproven` | Two links have kind `proof_not_joined`. All three profiles remain separate. |
| `apply_reviewed_merges` returns | `matcher.groups.find(pid)` for each profile | The test repeats with zero, one and two reviewed links. Three groups become two, then one across those runs. |

For a production case, follow the same steps using the two receipt IDs. A direct pair may be absent
even when a chain of other pairs puts both receipts in one group. Inspect the group before and after
reviewed merges. The proposal report skips links that share a final key.

#### Which names become candidates?

[find_candidate_pairs](../fec/match/phases.py#L55) collects all qualifying paths. Any one is enough.
Each pair is ordered once at the end. Candidate selection alone never joins two profiles.

| Name relationship | Additional evidence needed to enter the candidate list |
| --- | --- |
| Same name key or compatible first names under one surname | None |
| Similar surnames with one first name | Shared street, or both ZIP5 and employer |
| Short and compound surname | Shared street |
| Alternative word order or name format | Shared street or ZIP5 |

#### What allows the join?

[rank_proof](../fec/match/proof.py#L196) tries street, ZIP5, then employer with a shared state.
A ZIP5 can qualify a pair for consideration yet fail to prove a match when first names differ
and both profiles have street data for that ZIP5.

At each rank, `may_join` checks existing groups, suffixes and reviewed separations. A suffix on only
one side requires street evidence. `_check_batch` tests all eligible links together before changing any
group. `_find_conflict` checks generation suffixes, reviewed separations and middle names across each
connected group. A conflict blocks that group's links at this rank. Stronger joins and unrelated groups survive.

#### Why did a key stay the same?

[keep_earlier_keys](../fec/match/keys.py#L117) assigns earlier keys in descending order of shared receipt
count. Ties use the old key then the new key in ascending order. Each key can be claimed once.
Only after matching does the pipeline align displayed names. `confirmed` means outside a hold.

For a split, `changes.is_split_reviewed` checks every pair of resulting keys. A `separate` rule uses
the filed names and optionally city, state and ZIP5. Its optional `sub_id_a` and `sub_id_b` identify
the sides in the report when display names have changed.

## 2b. `categorize.py` (`fec/categorize.py`): new occupations to proposed rows

`main` reads `new_occupations.csv` (`read_new_occupations`, leaving out the texts the report marks `read_otherwise`),
builds the request from the reviewed rows (`read_person_categories`, `build_request`, `read_reviewed_examples`), asks
once per batch (`ask_claude`) and appends the answers to `occupations.csv` (`append_table_rows`, LF, the columns of
`rules.RULE_FILES`), marked as not read by the owner. An API error or an answer not in the asked format stops it.

## 3. `geocode.py` (`fec/geocode.py`): map points

`main` reads the cleaned file as text (`common.read_text_csv`) and the cache (`read_geocode_cache`), makes each
filing's address key once (`common.make_address_keys`), then `geocode_addresses` (Census batch `check_with_census`,
then `ask_nominatim`, which keeps the Nominatim pace of `read_nominatim_settings`), `apply_coordinates` (only points
`get_accepted_coordinates` passes), `write_address_review` (`address_review.csv`; a held key, `keys.find_held_keys`,
is no donor's house; the house number is `addresses.get_house_number`), then writes the cleaned file in place with
the columns `common.LOADED_COLUMNS` (the cleaned columns as read, and `latitude`, `longitude`).

## 3b. `changes.py` (`fec/changes.py`): what changed against main

`main` reads both files with `read_cleaned` and the identity rules of each side (today's, and the base's own
`identity_rules.csv`, `read_identity_rules_from_git`), `build_report` (`add_status_and_name`: a filing is held when
its key is a held key of its own side's `hold` rows, and its name is written from the two name boxes; the key maps
and the reviewed joins are built once, then `list_joins`, `list_splits`, `list_renames`, `list_status_changes`,
`list_removed_filings`, `list_new_places`, `list_changed_cells`, `sum_new_filings`; proof is `proof.collect_proof`,
which reads a retired filing's `previous_employer` as its employer), writes `changes.csv` and `changes_summary.csv`,
then `stop_on_unreviewed` exits 1 on a join or split with no reviewed row.

## 4. `loader.py` (`fec/database/load.py`): cleaned file to PostgreSQL

`main` reads and checks the input (`read_load_input`: the same `run_quality_gates`, `check_leadership`), connects
(`get_db_config`; the roles `DATABASE_OWNER` and `DATABASE_READER` are constants of `load.py`), checks the roles and
extensions, then in one transaction (`_reload_tables`): `reset_schema`, `create_schema`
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
| Add a column to the cleaned file and the database | `common.CLEANED_COLUMNS` (anywhere: `common.LOADED_COLUMNS` follows it and puts the map point after `previous_employer`), the clean step that fills it, the table in `fec/database/schema.sql` and its column list in `fec/database/tables.py` (`EMPLOYMENT_COLUMNS`, `CONTRIBUTION_COLUMNS` or its `load_` function), the views of `schema.sql` that should show it (`v_donor_current_employment`, `v_donor_profile`, `mv_donor_profile`, `giving`), then the golden file (`python tests/fixtures/build_golden.py --expected`) |
| Add a kind of reviewed row | Its action in `rules.RULE_FILES` (columns it fills, columns naming its case) and the step that applies it |
| Add a word to a word list | A row of `data/config/words.csv` |
| Add a report | Its path in `fec/paths.py` and one entry of the list in `pipeline.write_reports` |
| Add a quality gate | In `pipeline._find_broken_checks`, yield the requirement and the mask of failing rows |
| Change a threshold | The constant at the top of its file. Pull: `pull.PER_PAGE`, `pull.MAX_TOTAL_WAIT`. Map: `geocode.CENSUS_BATCH_SIZE`. Model: `categorize.TEXTS_PER_REQUEST`. Gates: `pipeline.MOST_DAYS_DATED_AHEAD`, `pipeline.FEC_EMPLOYER_LENGTH`. Matching: `proof.SURNAME_EDITS_ALLOWED`, `proof.SHORTEST_FIRST_NAME_COMPARED`, `proof.SHORT_FORM_LETTERS_LESS`, `proof.SHORTEST_SURNAME_COMPARED`, `phases.SHORTEST_NAME_WORD`, `phases.MOST_EXTRA_SURNAME_WORDS`, `keys.KEY_LENGTH`. Words and names: `common.SHORTEST_WORD_WITH_TWO_SLIPS`, `common.SHORTEST_INITIALS`. Work boxes: `work._SHORTEST_NAME_WITH_A_SLIP`, `work._SHORTEST_NAME_WITH_TWO_SLIPS`, `work._SHORTEST_STATUS_TEXT`, `work._MIN_PREFIX`, `work._LONGEST_TEXT_NAMING_NOTHING`. Addresses: `addresses.LONGEST_SHORT_FORM_DROPPING_CONSONANTS`, `addresses.SHORTEST_CITY_WITH_A_SLIP`, `addresses.FEWEST_LETTERS_OF_A_PLACE`, `addresses.SHORTEST_PLACE_TEXT`, `addresses.STREET_WORDS_BEFORE_THE_PLACE`, `addresses.SHORTEST_ZIP_START`, `addresses.SHORTEST_NAME_IN_A_STREET_BOX` |
| Fix a reading of one text, address, name or person | A row of `data/rules/` with its `source`, never code |

## Where to find

| Question | File and function |
| --- | --- |
| Where is a donor's shown name chosen | `fec/match/donor_names.py`: `name_donors`, `choose_donor_name` |
| Where is proof defined | `fec/match/proof.py`: `share_proof` (`share_street`, `share_zip5`) |
| How does a reviewed address row apply | `fec/clean/addresses.py`: `apply_address_rules`, on the filings in standard form before any rule |
| How is a held filing kept apart | `fec/match/keys.py`: `find_held_groups`; `fec/match/phases.py`: `identify_donors` (status `held`, the hold key `keys.build_hold_key`) |
| How does a new occupation get a category | `fec/clean/work.py`: `read_work` looks it up in `occupations.csv`; a text with no row goes to `new_occupations.csv` and `fec/categorize.py` proposes a row |
| Where are company types checked | `work.classify_employers` after matching, then `load.read_load_input` before connecting. See [delivery](employer_evidence/delivery.md). |
| Where are company offices built | `fec/clean/work.py`: `clean_employer_offices` (written by `clean.py`, loaded by `tables.load_employers`) |
| What stops a run | `logger.error` then `raise SystemExit(1)`, nothing else: each `main` catches the `ValueError` of a bad rule row (`rules.read_rule_rows`) and of a broken check, `pull.main` its `PullError`, `categorize.main` an API error or a malformed answer, `loader.main` a failed connection; `common` logs and stops itself on a missing column (`check_input`), a missing word list or a word filed twice in one list (`get_word_rows`, `get_word_map`), a missing required setting (`get_env`) and a file another program holds open (`replace_file`); `clean.py` on a missing raw file and on a failed gate (`pipeline.run_quality_gates`) |
