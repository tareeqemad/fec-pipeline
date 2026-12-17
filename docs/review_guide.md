# Review guide

What each warning of the run means, and where each reviewed decision goes. The short version is in the README.

## Warnings and reports

| Warning | What to do |
| --- | --- |
| `New occupations: N` | Review `new_occupations.csv`. Optionally generate suggestions using `python categorize.py`. Follow the approval procedure below. |
| `Same-name groups for review` | Read `namesake_review.csv` and compare each raw filing with its own source image. The screen does not change keys. |
| `Company names that may be one company: N pairs` | Open `data/reports/employer_spellings.csv`, one row per pair. `kind` says what parts them: THE or a legal form (any donors), or one donor's two names a typing slip apart, one starting with the other (`ARDEA`, `ARDEA PARTNERS`), a second organisation after `/`, `;` or DBA, the initials of the other (`BMA`, `BRAMAN MANAGEMENT ASSOCIATION`), or the same words with some written short (`ROBICO MGMT`, `ROBICO MANAGEMENT`; the short words are the list `company_short_words` of `data/config/words.csv`). Each side has its filings, first and last date, how many donors file it and its reviewed name if a row gives one; `cut_at_38` marks a side filed at the FEC's 38 characters, which may be cut. Code joins none of them. Read who files each name, then add a row to `data/rules/employer_rules.csv`: `spelling` when they are one firm, `apart` when they are not or nothing proves it (with `anchor_sub_id` for that donor only); either row takes the pair off the list |
| `Donors that may be one person, not joined: N` | Open `data/reports/identity_proposals.csv`, most money first. Each pair of donor keys appears once. For `proposed_merge`, one or more rows of `data/rules/identity_rules.csv` propose joining that pair. The report keeps each explanation and source in rule order, separated by vertical bars. Read all matching rules before changing any `review_status` to `verified_web` or `verified_fec`. A proposed rule alone never joins donors. Different pairs may share a donor, so never sum this report to total contributions. `no_shared_proof`: two candidates without sufficient shared evidence; read both sides (and the distance between the homes), and when the filings or the FEC's records prove one person, add a `merge_keys` row to `data/rules/identity_rules.csv` with its source, or a `separate` row with the two ZIP codes to record that they were read as two. `proof_not_joined`: two groups sharing a clue that needs independent review; a `merge_keys` row joins them. The kind is the matcher's reason for the two filings it compared: a side that a `merge_keys` row joined later can show a shared ZIP5 under `no_shared_proof`. `proof_refused`: two donors who share a fact that is not proof, named in `evidence` (one employer filed in two states with no state in common, or one ZIP5 where they file two first-name forms at two streets); code keeps them apart and a `merge_keys` row joins them. A row nobody writes leaves the donors as they are |
| `Donors filing two first names no nickname links: N` | Open `data/reports/name_forms.csv`, most money first: each donor whose filings give two first names that no `nicknames` or `first_name_spellings` row of `data/config/words.csv` links (`forms`: HAL 266; HALLEY 1). The donor is shown under the first name filed most. When that is wrong, add a `donor_name` row to `data/rules/identity_rules.csv` with `anchor_sub_id`; when the two are a short form and its full name, add a `nicknames` row with its note. Either takes the donor off the list |
| `Donor identity rules joined a separation pair` (the run stops) | Usually after a pull: an amended report now names another person on a filing. Read the filing, then change the rule or the hold |
| `address rules matched no filing` | A row in `data/rules/address_rules.csv` is mistyped or no longer needed |
| `donor merge rules name a filing that is not matched` | A `merge_keys` row of `data/rules/identity_rules.csv` names a held filing or one that is gone |
| `Addresses for review: N` (from `geocode.py`) | Open `data/reports/address_review.csv`. Rows marked `pending_lookup` need another lookup. Run `python geocode.py` with network access to process uncached addresses and retry temporary failures. Rows marked `no_map` have a completed lookup with status `not_found` and no accepted point. `census_check` says what the Census answered (`Exact`, `Non_Exact` with the address it found, `Tie`, `No_Match`). Rows of `reason` `two_streets` are one donor's house number in one state filed under two places that the address pass by donor did not join: two streets that do not read alike (2373 BROADWAY and 2373 BRODWAY, E and W MERRILL ST, a move), one street under two ZIPs, a house number split by a space (10 17 and 1017 GREENTREE DR), or a house number filed alone beside two streets; each gives both places, their filings, a filing of each (`sub_id`, `other_sub_id`) and how far apart their map points are (`km_apart`). Read the donor's other filings first (`donor_keys`, `sub_id`). A fix is a row of `data/rules/address_rules.csv` with its source; an address or a house pair read and left as it is is a `left_as_filed` row of `data/rules/address_rules.csv` (for a pair: `anchor_sub_id`, a filing of the donor, `street`, `zip`, `other_street`, and `other_zip` when the ZIPs differ), which takes it off the list |
| `N donor identity changes have no reviewed row` (from `changes.py`, which stops) | Two donors on `main` are now one (`joined`) or one is now two (`split`) and no row says so. Read the evidence it prints (names, places, ZIP codes, employers of each side) and the filings, then add the row it names to `data/rules/identity_rules.csv`: `merge_keys` when they are one person, `separate` when they are two |
| `earlier donor keys no longer used` | A donor was split or merged since the last run; check it |
| `previous employer rules found no filing` | A `sub_id` of a row of `data/rules/filing_corrections.csv` that gives a `previous_employer` is mistyped |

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
| Fix how a name is written, give a committee the name the FEC registers now, or say a name is an organisation | `data/rules/identity_rules.csv`, action `name_fix` (of one filing by `sub_id`, or of a name as it reads by `name_a`, to `canonical_name`) or `entity_type` (`ORGANIZATION` or `COMMITTEE/PAC` when the filing reads otherwise) | see the rows there |
| Fix an address, of every filing at it or of one (`match_sub_id`) | `data/rules/address_rules.csv`, action `fix` | see the rows there |
| Say a text is a work status (NOT EMOLOYED), in either box | `data/rules/occupations.csv`, columns `occupation` and `status` | `NOT EMOLOYED,NOT EMPLOYED,NOT EMPLOYED,NOT EMPLOYED,why` |
| Say an address or a house pair was read and stays as filed | `data/rules/address_rules.csv`, action `left_as_filed` (`street`, `city`, `state`, `zip`; a house pair adds `other_street`, `other_zip` and `anchor_sub_id`) | see the rows there |
| Keep a multi-name filing unallocated | `identity_rules.csv` with `joint_hold` by sub_id or `joint_hold_address` by name_a, street_a and zip_a | Supply group, evidence, review_status, reviewed_at and source. Group labels organize reviews only. |
| Join two donors, keep two apart, or hold a filing | `data/rules/identity_rules.csv`: a `merge_keys` row names one filing of each donor (`sub_id_a`, `sub_id_b`), as `identity_proposals.csv` gives them (`anchor_sub_id_a`, `anchor_sub_id_b`) | see the rows there |
| Name a retired donor's previous employer | `data/rules/filing_corrections.csv`, column `previous_employer` of a row naming one of the donor's filings | see the rows there |
| Give a company its office address | `data/reference/employer_locations.csv`. When a rule joins two spellings, `clean.py` puts their offices under the reviewed name (`data/output/employer_offices_cleaned.csv`): no second edit | see the rows there |
| Add a state or territory, or change its map bounds | `data/reference/us_states.csv`, the one list of states | see the rows there |

How an occupation is read: its text is looked up in `data/rules/occupations.csv`, which gives the wording shown and
the category; a text with no row is shown as filed with no category, and an empty occupation is NO OCCUPATION. The
donor's other filings never give a filing a job or a category: the job a donor filed is never replaced by another.

## The cleaning, step by step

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

## Family and namesake checks

See the [eight reviewed keys](namesake_review.md) for the evidence and one unresolved employment conflict.

An individual donor key groups filings for analysis. It does not certify someone's legal identity.
Never sum the identity proposal rows to calculate receipts. Reconcile the individual filings by `sub_id`.

Initial profiles group a normalized name and generation suffix at a standardized
location, including the unit when present. Employment changes do not split that profile.
A missing street starts a separate profile. Across profiles, shared street evidence
or a common employer in the same state can support a match. A ZIP by itself cannot.
Different first names, generation suffixes, incompatible middle names and reviewed
separations block automatic links. A missing unit cannot bridge two different units
on the same street when the two have no shared employer. Even matching evidence
cannot distinguish relatives who file identical details. Treat counts as analytical groups.

Matching uses standardized filing addresses before display corrections and foreign
overrides. Reviewed `merge_keys` rows can resolve moves and name variants. Inspect
the source filings before recording an override. A split flagged by `changes.py`
needs review. Do not clear it by assuming the people are different.

In `data/rules/identity_rules.csv` use the following actions.

- `review_contact` records a reviewed pair for the change report only. It
  never causes a merge. Document both source images without copying the mailbox.
- `recipient_alias` requires reviewed anchors and corroborating Schedule A
  receipts in `data/reference/alias_receipts.csv`. Screen proposed evidence with
  `fec.match.aliases.find_links` using raw filings indexed by sub_id, confirmed
  owners and recipient records. Check all competing records before retaining
  evidence. Require unique transfers on two dates to two committees, a known
  first-name variant, matching filed address and employer, and shared ZIP+4
  and occupation. Review family conflicts before replacing a provisional
  separation. The cleaner rechecks the saved evidence offline when both
  anchors are present and stops if the match fails.
- `confirm_alias` restores a reviewed nickname match for two filing IDs. Record the
  expected names, evidence, review date and source links. Compare repeated transactions
  across dates with recipient filings by committee, date, amount and location.
  A five-digit ZIP can match ZIP+4 when the street and unit agree. A city label,
  employer spelling or retirement alone cannot establish identity. A nickname rule
  without both anchors has no effect. Conflicting names, locations or family guards
  stop the run. Use a proposed merge for unverified cases.
- `separate_filings` records one pair of filing IDs that must stay apart. The group column
  preserves the former donor key for the audit. Open both source images and read the evidence.
  An overlap describes the raw filings on each side, including generic employer labels.
  It makes no assertion of kinship. The cleaner stops if any rule, even an indirect manual
  join, brings those anchors together. If new evidence supersedes the separation, review
  both anchors before retiring it. Every pair in a multi-way split needs review when it shares proof.
- `confirm_suffix` records a generation suffix in `group` for one `sub_id`. Use the expected
  cleaned name in `name_a` and the recipient's spelling in `name_b`. Confirm the same receipt
  at the receiving committee by date, amount, address and work details, and cite both reports.
  The original filing stays intact. The suffix participates in matching only. A changed name
  or conflicting generation stops the run.
- A `proposed` merge has no effect. Address, employer, job title and common nicknames can
  all be shared within one family. Keep uncertain links pending. For a network filing with
  no identified person use `hold` and keep the dollars in reconciliation.

The December 17 review started from commit `ff9e281`. It inspected 551 former groups and
11,004 receipts. The comparison of name variants is intentionally conservative. Different keys
can still refer to one person. The review only covers those groups.

## Review and recovery

- The 199 donor display names and 97 address corrections in `data/pending/` are inactive.
  Preserve their source notes. For an approved decision, recheck the current filing IDs against
  `data/raw/replaced_filings.csv`, record the approval and move just that row to the corresponding
  active file. Pending copies retain their original IDs. Review any identity changes before loading.
- `namesake_review.csv` flags confirmed individual keys sharing an exact raw name, cleaned ZIP
  and year when house number, employer and occupation each vary among complete rows.
  The same pair of filings need not differ on all three fields. Missing fields and households
  sharing one house number limit this screen. Compare all filings for the key before acting.
- Archive `occupation_proposals.csv` before the next successful run replaces it. Reject
  `UNSURE` or incorrect answers. For accepted category labels use a reviewed row in
  `occupations.csv` with source starting `reviewed: categorize.py`, the review evidence and
  empty occupation and status fields. This label is applied after reading the job and cannot
  turn an employer into a job. Rows whose source starts with `categorize.py` are ignored.
- Evaluate saved suggestions with `python categorize.py --evaluate PATH` after independent
  human review. Use occupations absent from the model examples, include abstentions and
  compare the answered count to reviewed count. Correct divided by answered estimates accuracy
  on that subset only. No live-model accuracy is claimed.
- Execute commands serially. A failed publication can leave a journal in the raw folder.
  Keep the checkout and journal together. Retry the pull and investigate any digest conflict
  before proceeding. The journal supports process interruption and does not lock concurrent writers.

## Repeated contacts in place of streets

When a street is unusable, the matcher initially isolates the filing.
The final contact check considers an exact mailbox in the original first
street field. An embedded occurrence in the first field or any occurrence
in the second field disqualifies that mailbox across the ledger. The local part must correspond to the filed name. Every use
must agree on full name, city, state, employer and specific occupation.
Require two dates, a common ZIP5 and no conflicting postal extensions.
A generation suffix, another person's use, a held filing, an existing
multi-receipt group or a reviewed separation blocks the contact join.
The mailbox stays out of the cleaned address and identity key. Review the
source filings whenever the change report flags such an automatic join.

Contact and recipient matching both use `proof.specific_occupation`.
Employment status descriptions such as SELF EMPLOYED do not count as
occupations, including changes in punctuation, spacing and case. A separate
specific occupation may still support a self-employed donor.

### Postal labels and possible splits

Run `python -m fec.zip_review /path/to/cleaning/data/zip_code_database.csv`
after cleaning. Supply the external reference locally. The reviewed snapshot was
`tareeqemad/donor-etl-pipeline1` at `52a904b`, SHA-256
`ab246c07c31cb412e7cc0db126ca78cc42a5227ac79f347cdb263732b357b67e`.
It requires zip, state, primary_city, acceptable_cities and decommissioned.
Use a five-digit text ZIP and comma-separated aliases. No city-to-ZIP inference.

* `data/reports/postal_labels.csv` compares filed and displayed locations for
  confirmed individual receipts. Sum signed amount once per sub_id. The donor
  total repeats. Abbreviations (ST, FT, MT) are tentative. Retired codes
  require historical review.
* `data/reports/postal_pairs.csv` compares distinct keys with the same filed
  surname, state and ZIP5, eligible city labels and either a shared first
  initial or matching filed street and unit. Each pair has one example,
  favoring different city labels, then matching first names, then sites.
  A matching site may indicate relatives. Check every filing and separation
  rule before considering a change. These overlapping pairs cannot be summed.
  High means either signed donor total reaches $100,000. Crossing means
  neither reaches it alone but the pair would together.
* This diagnostic does not detect all splits across ZIPs, misspelled surnames,
  or invalid postal records. It writes no identity rules or address corrections.

### Same-snapshot reconciliation

Keep an immutable copy of the earlier cleaned CSV. Run the following after the
cache-only geocode step, with all other pipeline commands stopped.

```bash
python -m fec.reconcile --baseline /path/to/earlier.csv
```

For this branch, extract the pre-change reference with
`git show 4475bdf:data/output/contributions_cleaned.csv > /tmp/earlier.csv`
in Bash. Use identical raw receipts and committee mappings. A live pull that
changes the ledger needs a separate amendment review.

The JSON reports integer cents. A nonzero exit requires inspection. A ledger error
identifies missing or changed receipts. When `ledger_matched` is true, compare
`splits`, `joins`, status and type changes, and the separation checks. Even
a key-only rename or a protective split requires review. Threshold entries and
exits track keys, so a rename can create one of each. This check complements
`changes.py`, which also covers display changes. Neither comparison authorizes
new links or writes rules.

Known different units at the same street block a join even at a shared employer.
A missing unit cannot bridge them. Different office suites or floors can also
trigger this conservative rule. Inspect all filings before deciding whether a
move or a spelling change explains the variation. A reviewed link is withheld
when its proposed group has incompatible units, conflicting middle names, or a
generation recorded only on one side. Distinct explicit generations abort that
manual join. The existing rule stays on disk. Check the warning with the exact
receipt pairs and inspect `identity_proposals.csv`. Do not count withheld links
as proof of different people. A withheld group can include compatible edges.

#### Historical candidate b57caed relative to 4475bdf

This branch snapshot is for review. Both comparison commands must still flag
78 unapproved splits (1,851 receipts, 260 resulting keys). No new joins,
type changes, hold changes or separation violations were observed. The 604
changed key assignments also affect display alignment within those groups.
The golden fixture records the candidate's behavior on the same test inputs.
It does not approve any split. No source or identity rule was edited.

| Confirmed individual keys | Before | Candidate |
| --- | ---: | ---: |
| All | 20,832 | 21,014 |
| At least $500 | 13,538 | 13,713 |
| At least $100,000 | 525 | 522 |

Start with the 11 withheld manual links across Mindlin, Edelstein, Newman,
Dennis and Felgoise. Check alternate office descriptions, name order and
receiving-committee evidence before interpreting a split as a second person.
Sixteen of the 78 prior groups were at or above $100,000. Do not promote
this snapshot until each difference is resolved. The previous snapshot
remains available at 4475bdf.

#### Review of the 78 groups from b57caed

[Case decisions](review_78.csv) list the original key at 4475bdf and signed
receipt total for each group, in descending order. A group total can include
multiple people. The first 16 groups reached $100,000 before splitting.

All 1,851 receipts ($6,928,371.06) matched saved OpenFEC responses by sub_id
and raw fields. Fresh lookups covered 1,003 receipts, including all 700 in
the first 16 groups. The other 848 rely on saved responses because the API
rate limit was reached. Matching a filing verifies reported details only.

Eight reviewed links reduce 260 keys to 252. Cases 1, 4, 6 and 27 use
recipient filings with matching name, committee, date and amount that
report the other address. These filings support identity only and never
enter the ledger. The rule rows record the paired receipt IDs. Cases 23
and 40 repeat the same explicit floor or apartment with matching employer,
occupation, name, street and ZIP5. Only a reviewed join can discount
a repeated unit. Automatic matching retains the original unit evidence.

Only case 4 fully rejoins. Five partial groups and 72 unchanged groups
remain separate where uncertain. The 11 older conflicting links remain
blocked. Compared with 4475bdf there are still 77 splits and no joins.
Keep those differences visible for review.

| Confirmed individual keys | b57caed | After review |
| --- | ---: | ---: |
| All | 21,014 | 21,006 |
| At least $500 | 13,713 | 13,705 |
| At least $100,000 | 522 | 522 |

Against b57caed, changes.py reports six reviewed joins. The stricter
fec.reconcile command still requests identity review for those joins.
Exactly 52 receipts change keys. Nine have display address and coordinate
changes after alignment. No receipt, amount, status or entity type changed.
All 1,011 filing separations and 170 name separations remain intact.

#### Recipient and cumulative review after 7ce8113

Each clean run publishes `data/reports/recipient_review.csv` beside the other
review reports. The matching stage reads original, uncorrected filings and
the confirmed individual assignments. Its only output is evidence. A
reviewed `merge_keys` rule is still required to change an assignment.
Keep the normal separation, generation, middle-name and unit checks in place.

The offline reference `data/reference/recipient_receipts.csv` contains 3,538
selected OpenFEC Schedule A individual earmark records. Coverage is partial.
To extend it, query receiving committees for the relevant periods and donor
spellings, keeping the columns named by the header and all competing 15E
records for each signature. Preserve IDs and ZIP codes as text. Resolve
conflicting copies by checking the current FEC filing. The reference is
never appended to raw or counted as income.

A possible counterpart requires a positive amount in exact cents, the same
date, destination committee, period, surname and five-digit ZIP. The
AIPAC source and recipient must each be unique within the available data.
A different explicit conduit is ineligible. Family members can still share
these details. Review both original filings before drawing conclusions.

- `recipient_to_source` compares a recipient's name and site to a single
  other source identity. Only side A has a counterpart here.
- `recipient_site` finds a common recipient name and site across two keys.
- `aggregate` checks adjacent matched receipts with distinct dates, the
  same recipient name, committee, period and nonempty election code. The
  prior reported total plus the later amount must equal the later total.
  Missing history, simultaneous gifts and end-of-report totals can mislead.
  Check for another key at the recipient's address even if the math works.

Count distinct unordered key pairs. The rows are comparisons, so neither
row counts nor summed comparison amounts measure contributions.

The five pilot pairs (Tuchin, Medway, Felgoise, Dennis and Newman) stayed
separate. The first two had matching totals but the recipients used units
2699 and 906 respectively, each associated with a third key. The remaining
three had conflicting names. Scanning 121,394 confirmed individual receipts
found 3,434 possible counterparts covering 1,187 of 21,006 keys. Of 243
candidate pairs, 15 had cumulative evidence and 147 had explicit filing
separations. Only Michael Schuffler had a new reviewed join. The resulting
report contains 242 remaining pairs, including 14 with cumulative evidence.

Schuffler's two P2026 histories are recorded in the identity rule with
recipient IDs and filing links. A third committee used the earlier address
for a later gift. The two addresses have nonoverlapping source dates. The
existing prior-employer correction cites 4081120211325635840, verified on
[the 2021 filing](https://docquery.fec.gov/cgi-bin/fecimg/?202107159451496307).
Ten assignments and 50 previous employer cells change. All other output
cells are unchanged. The signed ledger remains $396,137,171.81.
