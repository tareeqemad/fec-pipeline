# Review guide

What each warning of the run means, and where each reviewed decision goes. The short version is in the README.

## Warnings and reports

Each command prints its steps; a line that starts with `WARNING:` or `ERROR:` is a warning or a stop. Below, the
lines to act on, in the order of the run (README, section 2). `N` is a count and `...` the first five rows it names.

### `pull.py`

| The log says | What to do |
| --- | --- |
| `WARNING: <failure>; retrying in Xs (waited Y min)` | Nothing: the FEC was busy or refused for a moment. The pull waits and asks again; after 65 minutes of waiting for one page it stops with `ERROR: <failure>: the FEC did not answer after N minutes of waiting`. Run the same line again later |
| `WARNING: The FEC lists N filings and M are saved: run the same command with --full` | The FEC added or re-issued a filing with an older date, or an earlier pull was cut. Run the same line with `--full` |
| `WARNING: <file>: the FEC changed the text of filing <sub_id>; read its row again` | The reviewed row of that filing now stands on an amended one. Read the filing, then keep, change or delete the row |
| `ERROR: ... was cut by an interrupted run: delete ... and pull again` (the run stops) | Delete the row it names at the end of `data/raw/contributions.csv`, then run the same line |
| `WARNING: Scan saw N of M filings; no saved filing was removed` | The scan did not see as many filings as the FEC counts for the period, so the filings it replaced were not dropped this time. The new ones were saved. Run the same line again later |

### `clean.py`

| The log says | What to do |
| --- | --- |
| `Skipped N unreviewed merge proposals. See identity_proposals.csv.` | Nothing now: the `merge_keys` rows still `proposed` join nobody. They are the `proposed_merge` rows of `identity_proposals.csv` (below) |
| `WARNING: N address rules matched no filing: ...` | A row of `data/rules/address_rules.csv` is mistyped, or its filing is gone (an amended report). Correct the row or delete it |
| `WARNING: N address rules name a filing whose street now reads otherwise: ...` | A row with `match_sub_id` names a filing whose street no longer reads as the row's `match_street` (usually an amended report). Read the filing, then correct the row |
| `WARNING: N address rules change no cell: ...` | The filing already reads as the row writes it. Delete the row |
| `WARNING: N earlier donor keys no longer used (split or merged): ...` | A donor of the last run was split or joined to another. `changes.py` lists who; read it there |
| `WARNING: N donor merge rules name a filing that is not matched` | A `merge_keys` row of `data/rules/identity_rules.csv` names a held filing or one that is gone. Correct or delete the row |
| `WARNING: N donor name rules found no filing: ...` | The `anchor_sub_id` of a `donor_name` row of `data/rules/identity_rules.csv` names a filing that is gone or held. Point the row at another filing of the donor |
| `WARNING: N employer rules found no confirmed filing: ...` | The `anchor_sub_id` of a donor's own row of `data/rules/employer_rules.csv` names a filing that is gone or held. Point the row at another filing of the donor |
| `WARNING: N previous employer rules found no filing: ...` | The `sub_id` of a row of `data/rules/filing_corrections.csv` that gives a `previous_employer` is mistyped or gone. Correct the row |
| `New occupations: N (data/reports/new_occupations.csv)` | Run `python categorize.py`, then `python clean.py` again. The report lists the occupations no row of `data/rules/occupations.csv` gives a category, most money first; until a row exists they have no category. A misspelled or shortened occupation is a row there with its wording in `occupation`; a category you disagree with is changed in its row (write your own source) |
| `Company names that may be one company: N (data/reports/employer_spellings.csv)` | Open `data/reports/employer_spellings.csv`, one row per pair. `kind` says what parts them: `legal form or THE` (any donors), or one donor's two names: `slip` (a typing slip apart), `shorter name` (one starting with the other: `ARDEA`, `ARDEA PARTNERS`), `second name after a separator` (a second organisation after `/`, `;` or DBA), `initials` (`BMA`, `BRAMAN MANAGEMENT ASSOCIATION`) or `short word` (the same words with some written short: `ROBICO MGMT`, `ROBICO MANAGEMENT`; the short words are the list `company_short_words` of `data/config/words.csv`). Each side has its filings, first and last date, how many donors file it and its reviewed name if a row gives one; `cut_at_38` marks a side filed at the FEC's 38 characters, which may be cut. Code joins none of them. Read who files each name, then add a row to `data/rules/employer_rules.csv`: `spelling` when they are one firm, `apart` when they are not or nothing proves it (with `anchor_sub_id` for that donor only); either row takes the pair off the list |
| `Donors that may be one person, not joined: N (data/reports/identity_proposals.csv)` | Open `data/reports/identity_proposals.csv`, most money first. `proposed_merge`: a `merge_keys` row of `data/rules/identity_rules.csv` whose `review_status` is `proposed`, which joins nobody until it is read; read its `evidence` and `source`, then write `verified_web` or `verified_fec` in its `review_status` to join the two donors, or delete the row to leave them apart. `no_shared_proof`: two donors of one name (or a nickname of it) in one state with no shared street, ZIP5 or employer, which code never joins (one name in one ZIP5 is one profile, so two ZIPs of one city stand apart without proof); read both sides (and the distance between the homes), and when the filings or the FEC's records prove one person, add a `merge_keys` row to `data/rules/identity_rules.csv` with its source, or a `separate` row with the two ZIP codes to record that they were read as two. `proof_not_joined`: two donors who share proof and whom a guard kept apart when their groups joined; a `merge_keys` row joins them. The kind is the matcher's reason for the two filings it compared: a side that a `merge_keys` row joined later can show a shared ZIP5 under `no_shared_proof`. `proof_refused`: two donors who share a fact that is not proof, named in `evidence` (one employer filed in two states with no state in common, or one ZIP5 where they file two first-name forms at two streets); code keeps them apart and a `merge_keys` row joins them. A row nobody writes leaves the donors as they are |
| `Donors filing two first names no nickname links: N (data/reports/name_forms.csv)` | Open `data/reports/name_forms.csv`, most money first: each donor whose filings give two first names that no `nicknames` or `first_name_spellings` row of `data/config/words.csv` links (`forms`: HAL 266; HALLEY 1). The donor is shown under the first name filed most. When that is wrong, add a `donor_name` row to `data/rules/identity_rules.csv` with `anchor_sub_id`; when the two are a short form and its full name, add a `nicknames` row with its note. Either takes the donor off the list |
| `ERROR: Donor identity rules joined a separation pair under <key>: ...` (the run stops) | Usually after a pull: an amended report now names another person on a filing. Read the filing, then change the rule or the hold |
| `ERROR: JR/SR identity guard rejected donor(s): ...` (the run stops) | One donor key holds a JR and a SR of one name (a `merge_keys` row, or a new filing). Read the filings, then correct the row or add a `separate` row |
| `ERROR: ABORT - quality gates failed, ... kept as it was:` (the run stops) | Each line after it names a check and the first filings that break it. A new filing or a row of `data/rules/` broke it: fix the row, or write one for the filing. The old cleaned file stays |
| `ERROR: ...` naming a file and a line of `data/rules/` (the run stops) | A row is malformed or decides a case twice. Fix that row |

### `categorize.py`

| The log says | What to do |
| --- | --- |
| `WARNING: <model> gave no answer for N texts (<reason>)` | Those texts got no row; they stay in `new_occupations.csv`. Run `categorize.py` again, or write the rows yourself |
| `WARNING: <model> gave an answer that is not the asked format: ...` | The same: that batch wrote no row |

### `geocode.py`

| The log says | What to do |
| --- | --- |
| `WARNING: Census batch check unavailable (...); the rest are looked up one by one` | The Census did not answer. The run goes on with Nominatim; run `geocode.py` again later so the Census checks the rest |
| `Addresses for review: N (address_review.csv)` | Open `data/reports/address_review.csv`. Rows of `reason` `no_map` are the addresses with no map point: no lookup found them (`lookup_status` `not_found`), or the Census did not find them exactly and no other map placed them at the house number. `census_check` says what the Census answered (`Exact`, `Non_Exact` with the address it found, `Tie`, `No_Match`). Rows of `reason` `two_streets` are one donor's house number in one state filed under two places that the address pass by donor did not join: two streets that do not read alike (2373 BROADWAY and 2373 BRODWAY, E and W MERRILL ST, a move), one street under two ZIPs, a house number split by a space (10 17 and 1017 GREENTREE DR), or a house number filed alone beside two streets; each gives both places, their filings, a filing of each (`sub_id`, `other_sub_id`) and how far apart their map points are (`km_apart`). Read the donor's other filings first (`donor_keys`, `sub_id`). A fix is a row of `data/rules/address_rules.csv` with its source; an address or a house pair read and left as it is is a `left_as_filed` row of `data/rules/address_rules.csv` (for a pair: `anchor_sub_id`, a filing of the donor, `street`, `zip`, `other_street`, and `other_zip` when the ZIPs differ), which takes it off the list |

### `changes.py`

| The log says | What to do |
| --- | --- |
| `N donors kept apart for want of proof wait for the owner (identity_proposals.csv)` | Nothing now: these donors were split for want of proof, and each pair waits in `identity_proposals.csv` |
| `ERROR: N donor identity changes have no reviewed row in identity_rules.csv:` (it stops) | Two donors on `main` are now one (`joined`) or one is now two (`split`) and no row says so. Read the evidence it prints (names, places, ZIP codes, employers of each side) and the filings, then add the row it names to `data/rules/identity_rules.csv`: `merge_keys` when they are one person, `separate` when they are two. Each row it prints names its kind (`joined`, `split`, `held to confirmed`, or a new filing with no shared street, ZIP or employer) and the row it needs |

### `loader.py`

| The log says | What to do |
| --- | --- |
| `ERROR: N donors are shown under two names, the first ...` | A confirmed donor has two shown names in the cleaned file. Add a `donor_name` row for each, then run `clean.py` again |
| `ERROR: cleaned data failed quality gates: ...` | The cleaned file was changed by hand or by an older run. Run `clean.py` and `geocode.py` again |
| `ERROR: leadership.csv: ...` | A row of `data/reference/leadership.csv` breaks the check it names (`is_leader` and `is_key_accomplice` true or false, one of them true, a committee of `committees.csv`). Fix the row |

## Where each decision goes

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
| Fix how a name is written, give a committee the name the FEC registers now, or say a name is an organisation | `data/rules/identity_rules.csv`, action `name_fix` (of one filing by `sub_id`, or of a name as it reads by `name_a`, to `canonical_name`), with its `entity_type` column (`ORGANIZATION` or `COMMITTEE/PAC`) when the filing's code reads otherwise | see the rows there |
| Fix an address, of every filing at it or of one (`match_sub_id`) | `data/rules/address_rules.csv`, action `fix` | see the rows there |
| Say a text is a work status (NOT EMOLOYED), in either box | `data/rules/occupations.csv`, columns `occupation` and `status` | `NOT EMOLOYED,NOT EMPLOYED,NOT EMPLOYED,NOT EMPLOYED,why` |
| Say an address or a house pair was read and stays as filed | `data/rules/address_rules.csv`, action `left_as_filed` (`street`, `city`, `state`, `zip`; a house pair adds `other_street`, `other_zip` and `anchor_sub_id`) | see the rows there |
| Join two donors, keep two apart, or hold a filing | `data/rules/identity_rules.csv`: a `merge_keys` row names one filing of each donor (`sub_id_a`, `sub_id_b`), as `identity_proposals.csv` gives them (`anchor_sub_id_a`, `anchor_sub_id_b`); a `separate` row names the two names and their places; a `hold` row names one filing (`sub_id`), a `hold_address` row every filing of a name at a street and ZIP | see the rows there |
| Name a retired donor's previous employer | `data/rules/filing_corrections.csv`, column `previous_employer` of a row naming one of the donor's filings | see the rows there |
| Give a company its office address | `data/reference/employer_locations.csv`. When a rule joins two spellings, `clean.py` puts their offices under the reviewed name (`data/output/employer_offices_cleaned.csv`): no second edit | see the rows there |
| Add a state or territory, or change its map bounds | `data/reference/us_states.csv`, the one list of states | see the rows there |

How an occupation is read: its text is looked up in `data/rules/occupations.csv`, which gives the wording shown and
the category; a text with no row is shown as filed with no category, and an empty occupation is NO OCCUPATION. The
donor's other filings never give a filing a job or a category: the job a donor filed is never replaced by another.

## The cleaning, step by step

`clean.py` reads `data/raw/contributions.csv` and writes `data/output/contributions_cleaned.csv`. In the order of
`fec/clean/pipeline.py` (the log numbers six steps):

1. **Reviewed corrections**: writes the work boxes of `data/rules/filing_corrections.csv` on the filed boxes, first,
   so every later step reads them as filed text.
2. **Names**: reads each name and who files it (a person, an organization or a committee): a reviewed row of
   `identity_rules.csv`, else the FEC's code of the filing. A person's name loses its periods and is split into
   first and last name.
3. **Addresses**: each filing alone: filings abroad set apart, the standard USPS form, ZIP5, state and ZIP settled,
   then the rows of `data/rules/address_rules.csv`.
4. **Work**: reads the employer and the occupation boxes by lookup in `occupations.csv` and `employer_rules.csv`
   (RETIRED, SELF-EMPLOYED, a job written in the employer box, a company written in the occupation box) and gives
   each occupation its category. The job a donor filed is never replaced by another one.
5. **Donors**: gives every filing of the same person the same donor key. Two people are never joined without
   proof; a filing whose owner is not proven is held and counts toward nobody. Then, by donor: one shown name, one
   spelling per house, and the employer columns: `employer_status` is the work status the filing states (retired,
   self-employed, not employed), empty when it states none or the filer is a committee or an organization;
   `contributor_employer` holds a company only; a retired filing's company goes to `previous_employer`.
6. **Checks and saving**: if a check fails, nothing is saved and the old file stays. Then the reports are written.
