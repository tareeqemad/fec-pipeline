# Decisions

What holds today in each part of the pipeline, why, and what was measured, with the date of each decision. Read
the part you are about to change before changing it. Each part links to the dated sections of
[decisions_archive.md](decisions_archive.md) it rests on: the full record of every review until 2026-12-16 (branch
31), kept word for word, with what was read, the figures of the day, the cases and what was left open. Figures
below are dated; the archive has the rest. A source of `data/rules/` that cites `docs/decisions.md` and a review by
its date or title points to the archive.

To add a review: write a dated section under "Reviews since the archive" at the end, and change the part above
that it changes, so this file keeps saying what holds.

Parts: [The rules every part follows](#the-rules-every-part-follows), [Pull](#pull), [Names](#names),
[Work and occupations](#work-and-occupations), [Addresses](#addresses),
[Matching and identity](#matching-and-identity), [Companies](#companies), [Loader](#loader),
[Style and checks](#style-and-checks), [Measured and not done](#measured-and-not-done),
[Reviews since the archive](#reviews-since-the-archive).

## The rules every part follows

- **Each fact is decided once** (the clean-up plan, 2026-12-15): at the first point where everything it needs is
  known, and nothing later writes over it. A filing's own facts come from that filing, the reference tables and
  reviewed rows, never from a count over the whole file or the order of the rows. A step that repairs an earlier
  step is a patch: the earlier step is fixed instead. Why: every patch found in the reviews of 2026-12-14 and
  2026-12-15 hid a wrong first step (the city of a street, the status in the employer box, the foreign address
  cleaned and restored). [The clean-up plan from the start](decisions_archive.md#the-clean-up-plan-from-the-start-2026-12-15),
  [The patches left after the review](decisions_archive.md#the-patches-left-after-the-review-removed-or-kept-2026-12-15).
- **Code tidies, looks up and joins on proof; a person decides the rest.** Every reviewed decision is a row of
  `data/rules/` with its source; a row nobody read says so in its source (and a `merge_keys` row in its
  `review_status`). Code never guesses a job, an employer, a company name or an owner for a filing.
- **The same input gives the same output.** `clean.py`, `geocode.py` and `loader.py` read files only, with no
  model and no online service inside; the result does not depend on the row order, the key cache or a stranger
  of the same name (`tests/test_invariance.py`, no xfail left since 2026-12-16).
  [Branch 3: the tools that judge a change can fail](decisions_archive.md#branch-3-the-tools-that-judge-a-change-can-fail-2026-12-15).
- **A model proposes, a person decides** (2026-12-13, 2026-12-16): a model may write rows of `data/rules/`
  outside the commands, each marked as not read by the owner; it never merges or separates donors. The reviews by
  readers and a supervisor (2026-12-14 to 2026-12-16) are rows of that kind.
  [Review files decided by the reviewer](decisions_archive.md#review-files-decided-by-the-reviewer-2026-12-16),
  [The owner's reading of the reviewer's review](decisions_archive.md#the-owners-reading-of-the-reviewers-review-2026-12-16).

## Committee accounting

The [committee audit](committee-audit/results.md) separates payer identity, beneficiary and financial purpose.
A payer ID is eligible only with a matching registration, spelling and filing period. The payer label is
stable across renames. Candidate links use the committee office and cycle. Ambiguous links stay empty.
The FEC filing dates serve as a conservative review trigger. They cannot prove a different identity.
A counterpart filing may resolve one role of one receipt. Every review records the source and original facts.
The original receipt and the counterparty remain auditable without adding that counterparty to the ledger.
The legacy campaign list remains readable by older consumers. The cycle registry supplies the metadata in `giving`.
For confirmed committees only non-memo 11C enters donor profiles. All movements are available in
`v_committee_receipts`. Holding a beneficiary leaves payer identity and receipt amounts intact.

## Pull

What holds:

- `pull.py` reads on from the last date saved, oldest first, appends the filings not saved yet and compares the count with the
  FEC's (2026-12-19, 2026-12-23): a pull cut half way goes on where it stopped. With `--full` it reads the whole period and, after a scan that saw every filing the FEC counts, drops the
  saved filings the FEC no longer lists, as the FEC does when an amended report re-issues filings under new
  sub_ids. The dropped ones are recorded in `data/raw/replaced_filings.csv` first, the rule columns that name a
  filing (`sub_id`, `anchor_sub_id`, `match_sub_id`, the original five rule files, excluding receipt-specific committee reviews) move to the successor,
  and the raw file is replaced last, through a temporary file, so a stop half way leaves it as it was
  (2026-12-15). A source keeps the filing that was read. Every writer writes LF line endings through the csv
  module (2026-12-15): CR LF rows once stopped the drop after the append.
  [Branch 1: the pull cannot break the raw file](decisions_archive.md#branch-1-the-pull-cannot-break-the-raw-file-2026-12-15).
- One retry rule (2026-12-16): no answer, 429, 500, 502, 503 or 504 waits the server's `Retry-After` (at least 1
  second), else 1, 2, 4 ... up to 120 seconds, and the pull stops once the waits for one page pass 65 minutes. The
  pull runs unattended, and the FEC's hourly limit needs that long; a server that answers `Retry-After: 0` is no
  longer asked for ever. [Branch 16: pull.py, compact](decisions_archive.md#branch-16-pullpy-compact-2026-12-16).
- The raw file carries the FEC's entity type, contributor ID and image number for every filing: 203,931 older
  filings were filled by a one-time `pull.py --fill-source-fields` on 2026-12-16, no other cell written
  ([Branch 30](decisions_archive.md#branch-30-the-entity-type-is-the-fecs-code-2026-12-16)); the option went
  with branch 34 (no filing lacks its entity type; each new filing is written with all three). `is_individual`, read
  by no code, went with branch 38 (2026-12-16); the raw file was rewritten once without it.
- A link to the FEC's individual-contributions page names its periods: with none the page searches every year and
  timed out on 2 of 23 links tried (2026-12-06). All 539 such links of `data/rules/` were given their periods
  that day, and a test checks every link.
  [Pull and identity check of 2026-12-06](decisions_archive.md#pull-and-identity-check-of-2026-12-06).
- The FEC's name search is full text: RICH, MARTIN returns MARTINSON, RICHARD. Check the name and the street of a
  filing before it is taken as the donor's (2026-12-07).
  [The rule gaps closed on 2026-12-07](decisions_archive.md#the-rule-gaps-closed-on-2026-12-07).

Open: no real pull has run since the retry rule.

## Names

What holds:

- A name and its entity type are read once (`read_names`): a reviewed `name_fix` or `entity_type` row wins, else
  the FEC's code of that filing (2026-12-16, branch 30). The name classifier, the spread of one filing's code to
  its namesakes and five word lists (119 rows) went: the classifier and the FEC disagreed on 3 of 228,031 filings,
  and the FEC was right or a reviewed row decided. A filing with neither stops `clean.py` at a gate that names it.
  [Branch 30](decisions_archive.md#branch-30-the-entity-type-is-the-fecs-code-2026-12-16),
  [Reviewed entity types before matching](decisions_archive.md#reviewed-entity-types-before-matching-2026-12-15).
- A person's name holds no period, in the name and in its two boxes (2026-12-14, the owner): the file held
  `PHILIP H.` and `PHILIP H` for one spelling. A reviewed name is written the same way, and a reviewed committee
  name has no legal form. [One form for a name](decisions_archive.md#one-form-for-a-name-2026-12-14).
- A committee the FEC registers under two names is one `name_fix` row per older name, read before matching
  (2026-12-15): the spellings share a display label. The registered payer ID now determines the committee key.
  [Branch 6: one file for one kind of decision](decisions_archive.md#branch-6-one-file-for-one-kind-of-decision-2026-12-15).
- One donor, one shown name (2026-12-14, 2026-12-16, `fec/matching/donor_names.py`): a reviewed `donor_name` row
  wins; else the first name the donor files most, a short form counted for the full name a `nicknames` row links
  it to (a tie: the longer, then alphabetical; an initial only when nothing longer is filed). Nothing is counted
  over other donors, so a stranger cannot change a name; the whole-file counts went on 2026-12-16 after they were
  measured to decide 163 filings of 16 donors. STEPHEN and STEVEN, PHILLIP and PHILIP, FREDRIC and FREDERICK are
  spellings of one name (`first_name_spellings`), not short forms: read as short forms they would have shown
  STEVEN for a donor filing STEPHEN 93 times. Until 2026-12-20 a middle or maiden name joined when filed three times or more in
  one form with no initial against it: a fuller form filed once named a second person (CARLOS DAVID renamed 19
  filings of MICHAN, CARLOS). Forms the code does not join no longer stay two: a donor has one name, the form
  filed most (2026-12-16, branch 35, below), and a quality gate stops on a donor with two. A donor filing
  two first names no row links is listed in `name_forms.csv`.
  [One form for a name](decisions_archive.md#one-form-for-a-name-2026-12-14),
  [What the cleaned file contradicts itself on](decisions_archive.md#what-the-cleaned-file-contradicts-itself-on-2026-12-14),
  [Branch 22](decisions_archive.md#branch-22-one-style-2026-12-16),
  [Branch 23](decisions_archive.md#branch-23-the-shown-first-name-from-the-donors-own-filings-2026-12-16).
- The name each filing filed stays in `data/raw/contributions.csv` by `sub_id`; the cleaned file has no
  `contributor_name_filed` and no `contributor_name` since branch 34 (2026-12-16): the database has no table of
  name forms since schema v1.3, and the full name is the two name boxes (`common.show_names`).
- No row corrects the spelling of a person's name without a source (KOSINSKI, JUDI DEOBRAH stays as filed).
- The earmark record settles a name: the committee that receives an earmarked gift reports it under the name it
  holds, same day and amount, with an earmark memo (DENNIS and ISHOFSKY, 2026-12-14).

Open: 199 `donor_name` rows written from the reviewer's reading (2026-12-16) carry a verified status though a model read
them; the owner's word is pending (the project rules says a model never reads a name).

## Work and occupations

What holds:

- What a work text means is one reviewed table, `data/rules/occupations.csv` (text, occupation, status, category,
  source), read for both boxes (2026-12-15). It replaced four files, a last-word table and the style code; 198
  readings only the style code made became rows. Which texts name a company is `employer_rules.csv`.
  [Redesign, branch 4](decisions_archive.md#redesign-branch-4-one-table-for-what-an-occupation-text-means-2026-12-15).
- Each filing's two boxes are read alone, by lookup (`read_work`, 2026-12-16): an employer text with a row of
  `occupations.csv` is a job, a status or nothing unless `employer_rules.csv` names it a company; a text with no
  row is a company in the employer box and a job, as filed, in the occupation box; one or two characters, no
  letter or an email name nothing; the filer's own name says self-employed; a status slip is read by
  `read_status_word`. The status is the first the boxes state of retired, not employed, self-employed, else none
  (branch 34; it was active with a company, else missing). Why: the evidence levels and counts over the file let other filers decide what one
  filing says, and `read_work` on the whole file must equal `read_work` per donor. 215 filings changed, each read
  against its two raw boxes.
  [Redesign, branch 5](decisions_archive.md#redesign-branch-5-the-two-work-boxes-read-by-lookup-2026-12-16).
- **Never a job the filing does not name** (the owner, 2026-11-29; 2026-12-14; 2026-12-15): LAW and MED stay as
  filed, `fill_occupation_from_donor` and `categorize_from_donor` went (they wrote 164 and 165 filings' jobs from
  other filings), and a text with no row has no category and is listed in `new_occupations.csv`.
  [The audit of the cleaned file](decisions_archive.md#the-audit-of-the-cleaned-file-2026-11-29),
  [Simplification, step 1](decisions_archive.md#simplification-step-1-repeated-rows-and-jobs-not-filed-2026-12-14).
- An empty occupation has the category of the status the filing states, else NO OCCUPATION, never OTHER
  (2026-12-14, 2026-12-16): OTHER is a job that fits no category (908 filings had it for an empty box).
- The reviewed filing corrections are written first, on the filed boxes (2026-12-16), so matching reads a
  corrected employer as proof and no later step writes over it.
- The employer box holds a company only (2026-12-15): a status lives in `_work_status`, then `employer_status`,
  which holds only what the filing states (branch 34). `resolve_employers` keeps no company on a retired or
  not-employed filing and moves a retired filing's
  company to `previous_employer`. A retired filing's company stays in the box through matching because matching
  reads it as proof (run before matching, the step split one donor).
  [The employer box holds a company only](decisions_archive.md#the-employer-box-holds-a-company-only-2026-12-15),
  [The work status out of the employer box](decisions_archive.md#the-work-status-out-of-the-employer-box-inside-the-cleaning-too-2026-12-15).
- The previous employer is a fact as of each retired filing (2026-12-14): the donor's reviewed row, else the
  company the filing names, else the company of the donor's most recent earlier filing, never a later one. The
  last company, not the one filed most: read one by one, a count rule was wrong for about 14 donors to be right
  for one. [The previous employer as of each filing](decisions_archive.md#the-previous-employer-as-of-each-filing-2026-12-14),
  [Second look at the retired donors](decisions_archive.md#second-look-at-the-retired-donors-2026-12-14).
- A previous employer with no source that nothing proves is cleared (SNYDER, SORBARO, STIER, WEINER: 2026-12-07
  and 2026-12-14). [The rule gaps closed on 2026-12-07](decisions_archive.md#the-rule-gaps-closed-on-2026-12-07).
- A one- or two-letter employer names nothing unless a reviewed row of that donor says what it is: the same two
  letters are two firms for two donors (AN) (the owner, 2026-11-29).
- `categorize.py` asks Sonnet once per batch for texts the table lacks (2026-12-16) and writes a category only,
  marked not read; unsure means no row. It offers no status category and does not ask a text a row would read
  otherwise than `clean.py` did: the first build split BANAFSHE, PAYUM and made ACMIO retired. How often the one
  call gives the reviewed category is not measured yet.
  [Branch 10: categorize.py asks once](decisions_archive.md#branch-10-categorizepy-asks-once-2026-12-16).
- A court receiver is OTHER (the owner, 2026-12-15): a court receiver need not be a lawyer.

Open: four readings of one table for both boxes, each a row to read (HOME beside a job reads not employed; OWNER,
BUSINESS OWNER and CONTRACTOR in the employer box are a job; NON reads NONPROFIT; DR, RD, RE beside RETIRED);
SEMI RETIRED reads retired. [Redesign, branch 5](decisions_archive.md#redesign-branch-5-the-two-work-boxes-read-by-lookup-2026-12-16).

Also in the archive: [The category fallback written once](decisions_archive.md#the-category-fallback-written-once-and-the-order-of-the-retired-step-said-2026-12-15), [Occupation spellings read once more](decisions_archive.md#occupation-spellings-read-once-more-after-the-style-step-2026-12-15), [One fact in one place](decisions_archive.md#one-fact-in-one-place-in-the-config-and-the-reference-files-2026-12-15).

## Addresses

What holds:

- Before matching each filing's address is read alone (`clean_addresses`, 2026-12-16): USPS standard form, ZIP5,
  the address rules, a ZIP of another state settled by the USPS table (inside the standard form, before the rules,
  since branch 35, so a rule has the last word). Nothing there compares two filings, so an
  address spelling never decides who a donor is. Why: the by-name alignment before matching made address steps
  move donors (the trial of 2026-12-12 changed six donors' groups).
  [Redesign, branch 8](decisions_archive.md#redesign-branch-8-one-address-pass-by-donor-after-matching-2026-12-16).
- After matching, one pass by donor key (`align_donor_addresses`): the ZIP by city, the street spelling, the street
  type, a house number filed alone, the unit, the city. Every key starts with the donor key, so the pass cannot
  change a donor. One donor's house in one ZIP under spellings that read alike (`get_street_reading`: a direction
  moved, a number as a word, W78 for W 78TH, SAINT for ST) takes the spelling filed most, the longer at a tie,
  then alphabetical; the house number is read apart from the street (200 E 83RD ST and 2008 E 3RD ST are two
  houses: a first version glued them, caught in review). The city is the one filed most at the house, a USPS city
  of the ZIP first. On 2026-12-16 this changed 254 cells; all 206 cities became a USPS city of their ZIP.
  [One house, one spelling](decisions_archive.md#one-house-one-spelling-2026-12-14),
  [The city of each street](decisions_archive.md#the-city-of-each-street-2026-12-15).
- Two streets that do not read alike (E and W, another type, another name) are never joined in code:
  `geocode.py` lists them in `address_review.csv` (`two_streets`) with the distance of their map points, and a
  reviewed row decides. 100 m does not prove one house (35 E 67TH and 35 E 68TH are 95 m apart).
- Two fills from the donor's own filings, agreed by the owner on 2026-12-15: a blank ZIP or one USPS does not give
  the filed city takes the donor's one ZIP of that city at the same house, when filed as often or more (21
  filings of 14 donors, KHODARI 90310 to 90210); a house number filed alone takes the donor's one street at that
  number in that ZIP (46 filings of 20 donors). A house number filed alone is no proof and gets no map point.
  [Two fills from the donor's own filings](decisions_archive.md#two-fills-from-the-donors-own-filings-agreed-by-the-owner-2026-12-15),
  [Root fixes designed by three engineers](decisions_archive.md#root-fixes-designed-by-three-engineers-and-decided-with-a-reviewer-2026-12-15).
- An address rule reads the filings as they stand in standard form before any rule (2026-12-15): order does not
  matter, `match_sub_id` names one filing, two rows writing one cell stop the run, a row that matches nothing is
  logged. A second street line is a unit when it starts with a unit word (FL 4 is a floor, in Florida too: 28
  floors came back); a line repeating the place, naming who receives the mail (C/O, ATTN) or a placeholder is
  emptied; anything else stays as filed until a row clears it.
  [Branch 8: the address reader loses and invents no part of a filed address](decisions_archive.md#branch-8-the-address-reader-loses-and-invents-no-part-of-a-filed-address-2026-12-15).
- An address is decided from the same donor's own filings, never by looking up a private home (2026-12-12). A
  different house number is a slip only when both forms are filed in the same months; forms filed at different
  times may be a move (FAIRWAY DR, MANDARIN RD, E 63RD ST, 2243 SUNRISE FLATS ST were left as filed). A Census
  suggestion is never applied by itself: applied in code it dropped units and would make a run depend on an online
  answer. [Simplification and the address review of 2026-12-12](decisions_archive.md#simplification-and-the-address-review-of-2026-12-12).
- A filing is abroad when filed with the state ZZ or named by a `foreign` row, and by nothing else (2026-12-16): it
  takes ZZ and no ZIP, no later step reads it, `geocode.py` gives it no point. The city and country lists guessed
  (Toronto, OH is a town). [Redesign, branch 6](decisions_archive.md#redesign-branch-6-a-foreign-address-is-marked-once-2026-12-16),
  [Addresses the owner found suspect](decisions_archive.md#addresses-the-owner-found-suspect-2026-12-15).
- Geocoding (2026-12-16): the cache, then the Census batch, then Nominatim one by one, for the filings and the
  company offices without a point (2026-12-23); an address no map can place
  (a PO box, a number alone) is not sent. In the cache `source` names who placed a point and `lookup_status` how
  the last lookup ended. The cache holds paid lookups and is never deleted.
  [Branch 14: geocoding, compact](decisions_archive.md#branch-14-geocoding-compact-2026-12-16),
  [Branch 7: each stage after clean](decisions_archive.md#branch-7-each-stage-after-clean-answers-its-own-question-once-2026-12-15).
- Counties: each ZIP area takes the county holding most of its land (Census 2020 relationship file); ZIPs of one
  building or a post office take theirs from GeoNames. A filing near a county line can be named for its neighbour.
  [The county of each ZIP](decisions_archive.md#the-county-of-each-zip-2026-12-15),
  [The county of a ZIP outside the ZIP areas](decisions_archive.md#the-county-of-a-zip-outside-the-zip-areas-2026-12-15).

Open: 110 address `fix` rows from the reviewer's reading wait for the owner's word.
[Review files decided by the reviewer](decisions_archive.md#review-files-decided-by-the-reviewer-2026-12-16).

Also in the archive: [Reports a reader can close](decisions_archive.md#reports-a-reader-can-close-2026-12-15), [The address lists read by reviewers](decisions_archive.md#the-address-lists-read-by-reviewers-under-a-supervisor-2026-12-15), [Root causes the supervisors named](decisions_archive.md#root-causes-the-supervisors-named-2026-12-15-not-yet-done), [A unit typed after the street](decisions_archive.md#a-unit-typed-after-the-street-2026-12-15).

## Matching and identity

What holds:

- **No join without proof** (the owner, 2026-12-14: "whoever is not certain to be the same person, do not merge
  them"). A pair of profiles joins only when it shares a street, a ZIP5 or an employer; the same name in one state,
  however rare, never joins. Rarity within this file is not rarity among people: a namesake arriving in a pull
  split a donor (FRIEDMAN, HOWARD). That rule split 262 donors (666 filings, $7.29M).
  [No join without proof](decisions_archive.md#no-join-without-proof-2026-12-14),
  [How rare a name is](decisions_archive.md#how-rare-a-name-is-the-census-not-this-file-2026-12-15).
- **Proof proves one person** (`rank_proof`, 2026-12-16, branch 19, the one definition matching and the proposals
  read): a street is proof when the sides share a state or an employer (2026-12-26; read by `get_street_reading`; a street without its type is the street
  with it; a house number alone is not); a ZIP5 is proof unless the sides file two different first names and each
  files a street in that ZIP5 the other does not; an employer is proof only when the sides also share a state (a
  large bank or a short name is many people). That split 180 donors (2,833 filings, $14.05M), 173 of them joined
  on an employer alone across states. A refused pair is listed as `proof_refused`.
  [Branch 19: proof that proves](decisions_archive.md#branch-19-proof-that-proves-2026-12-16),
  [One definition of proof](decisions_archive.md#one-definition-of-proof-2026-12-15).
- A profile is one name in one ZIP5 with its generation suffix (2026-12-16): the ZIP is the proof that joins its
  filings, so one name in two ZIPs of a city is two donors until proof links them (183 donors split, 2,521
  filings, $15.25M; every pair listed). A filing with no ZIP5 is its name at its city, state and street.
  [Redesign, branch 7](decisions_archive.md#redesign-branch-7-a-profile-is-one-name-in-one-zip5-2026-12-16).
- Proof alone, no score (2026-12-16): a candidate pair of the name phases joins on proof unless two different
  middle names, a JR beside a SR, or a `separate` row stops it. The score, the Census name rarity and the
  occupation category went: the score had only kept proven pairs apart (22 groups joined). A first name is read
  alone: a `nicknames` or `first_name_spellings` row, and since 2026-12-19 nothing else (no letter distance, no
  shared start); never a count of the surname's other first names. [Redesign, branch 9: proof alone](decisions_archive.md#redesign-branch-9-proof-alone-2026-12-16).
- Joins wait until every pair is found and go strongest proof first (street, ZIP5, employer), so no join depends on
  the row order; a profile linked to both sides of a `separate` row goes with the stronger proof (WEINBERG,
  BARBARA ANNE). Measured: reversed and shuffled rows give 0 differences.
- A row about one donor names a filing of theirs, never a donor key or a name prefix (2026-12-15): a key is a name
  the run gives, and a row naming one stopped reaching its donor when it changed. `merge_keys` rows join their two
  filings before keys are named; the key cache only names groups.
  [Branch 9: per-donor rows name filings](decisions_archive.md#branch-9-per-donor-rows-name-filings-not-keys-or-name-prefixes-2026-12-15).
- A `merge_keys` row nobody read is `proposed` and joins nobody (2026-12-15); only a `merge_keys` row may be
  proposed. A join needs a link to what proves it (the owner, 2026-12-16): of the reviewer's 192 "one person" verdicts the
  77 with a page joined, the rest wait; its 58 "two people" verdicts are `separate` rows.
  [Proposed identity rows join nobody](decisions_archive.md#proposed-identity-rows-join-nobody-2026-12-15),
  [The owner's reading of the reviewer's review](decisions_archive.md#the-owners-reading-of-the-reviewers-review-2026-12-16).
- A filing whose owner is in doubt is held and counts toward nobody: joint names of two people, the open cases of
  the project rules (84 held on 2026-12-16). An earlier "first-named person" rule was withdrawn by the owner.
  [The rule gaps closed on 2026-12-07](decisions_archive.md#the-rule-gaps-closed-on-2026-12-07),
  [SEATTLE held](decisions_archive.md#seattle-held-a-court-receiver-is-other-the-owner-2026-12-15).
- Two people of one name are told apart by the FEC's filings to every committee: two addresses filing in the same
  years, each with its own work, are two people; one ending as the other begins is a move (2026-12-06).
  [Pull and identity check of 2026-12-06](decisions_archive.md#pull-and-identity-check-of-2026-12-06).

What the error rate is: not measured. The reviews read the hardest slices (2026-12-12: 15 of 135 same-name pairs
were one person, 1 of 214 groups two people): the matcher leans to keeping people apart. A random sample read by
hand would give the figure.

Open: the `proposed_merge`, `no_shared_proof` and `proof_refused` pairs of `identity_proposals.csv` (56, 92 and 3
on 2026-12-20). SUNPAC, SUNPAC is the committee by a reviewed `name_fix` row (2026-12-16).

Also in the archive: [The split pairs, read twice](decisions_archive.md#the-split-pairs-read-twice-2026-12-14), [The other 175 split pairs](decisions_archive.md#the-other-175-split-pairs-read-twice-2026-12-14), [The 44 pairs the score caps hid](decisions_archive.md#the-44-pairs-the-score-caps-hid-read-twice-2026-12-15), [Branch 11: the matcher, compact](decisions_archive.md#branch-11-the-matcher-compact-2026-12-16), [Review of the reviewed rows, branch 27](decisions_archive.md#review-of-the-reviewed-rows-branch-27-2026-12-16).

## Companies

What holds:

- Code never decides that two names are one company, across donors or within one (2026-12-14): it tidies
  punctuation and writes `&` as AND, and lists the pairs a person should read in `employer_spellings.csv`. Why:
  of 594 shorter and longer pairs read, "the longer wins" was wrong 60 times and "the one filed more" 205 times;
  17 of the 73 joins of the count rule of 2026-11-29 were decided by one filing. Its decisions became rows.
  [Employer names, from the root](decisions_archive.md#employer-names-from-the-root-2026-12-14).
- `employer_rules.csv` has three actions: `rename` (the text is a company, under that name), `spelling` (one firm,
  another spelling: no evidence that a text names a company) and `apart` (read, two organisations). A row with
  `anchor_sub_id` holds for that donor in all their filings; an `apart` row may be one donor's (2026-12-15), so a
  parent and its unit read apart for one donor do not collide with a join for another. A row that leads to another
  row, or joins what an `apart` row keeps apart, stops the run.
  [The company lists read by reviewers](decisions_archive.md#the-company-lists-read-by-reviewers-under-a-supervisor-and-apart-for-one-donor-2026-12-15).
- Generic names that different organisations share stay apart (LEGAL AID SOCIETY, COMPASS, BAIN); names one
  letter apart that can be two organisations stay apart (AES and ARES). Read who files each spelling before a row.
  [The audit of the cleaned file](decisions_archive.md#the-audit-of-the-cleaned-file-2026-11-29).
- The report shows one pair per row with each side's filings and reviewed name, the initials kind, a second name
  after a separator, short words (`company_short_words`) and a text cut at the FEC's 38 characters (2026-12-15).
  [The company report, one row per pair](decisions_archive.md#the-company-report-one-row-per-pair-2026-12-15).
- A donor's own company row applies after matching and is no proof for it (11 split donors show one employer on
  both sides). [Redesign, branch 7](decisions_archive.md#redesign-branch-7-a-profile-is-one-name-in-one-zip5-2026-12-16).
- Offices follow the reviewed names in `clean.py` (`clean_employer_offices`, 2026-12-16): spellings that join share
  their office rows, the reviewed name's primary stays primary, and only the publishable primary office is written,
  in the standard form of the filings.
  [Branch 26: the loader does not clean](decisions_archive.md#branch-26-the-loader-does-not-clean-2026-12-16).
- the reviewer judged the 163 pairs of 2026-12-16 at the owner's request; nothing in doubt was joined (96 spelling, 17
  apart, 49 unsure). [Company-name pairs judged by the reviewer](decisions_archive.md#company-name-pairs-judged-by-the-reviewer-2026-12-16).

Open: about 94 names visibly cut at 38 characters have no reviewed full name; code cannot restore a cut word.

Also in the archive: [Rule files written as the output reads them](decisions_archive.md#rule-files-written-as-the-output-reads-them-2026-12-15).

## Loader

What holds:

- The loader does not clean (the owner, 2026-12-16): the cleaned files are the last stage of cleaning. It reads
  them, checks its input (the quality gates, the columns, `leadership.csv`), numbers the IDs, matches keys,
  inserts, checks the totals and commits. A loader step that changes a value means the cleaning is not finished.
  The one exception is the display capitals (`display_case.get_display_case` at insert): four stages read the cleaned file's uppercase
  text, and the geocode cache is keyed by it (3 of 19,308 keys would still be found cased).
  [Branch 26: the loader does not clean](decisions_archive.md#branch-26-the-loader-does-not-clean-2026-12-16).
- One transaction, no staging table, `insert_rows` for every table; each ID is the row number after sorting by the
  natural key, so the same file gives the same IDs; before COMMIT every filing read back must
  equal the cleaned file (2026-12-26; counts and sums until then; the owner: a night load of under 3 minutes needs nothing more).
  [Branch 25: a simpler load](decisions_archive.md#branch-25-a-simpler-load-2026-12-16),
  [Branch 15: the loader, one insert](decisions_archive.md#branch-15-the-loader-one-insert-2026-12-16).
- The schema is the owner's v1.3 (2026-12-16) apart from `zcta_county_rel`: no `donor_name_forms`, no
  `previous_self_employed`, no `identity_status` (and none in the cleaned file since branch 34). The 84 held
  filings load under keys of their own, none shared with a confirmed donor, so they add to no one else's total.
  `employer_status` holds `retired`, `self_employed`, `not_employed` or NULL (branch 34).
  [Schema v1.3](decisions_archive.md#schema-v13-2026-12-16).
- `leadership` is one table and one file, one row per person and committee, not linked to donors (the owner,
  2026-12-16); people with no filing are no donor rows.
  [Branch 21: one leadership table](decisions_archive.md#branch-21-one-leadership-table-2026-12-16),
  [Leadership not linked to donors](decisions_archive.md#leadership-not-linked-to-donors-2026-12-16).
- A word is shown in capitals only when `name_acronyms` lists it; `display_names` changes capitals only
  (2026-12-15). [Branch 7: each stage after clean](decisions_archive.md#branch-7-each-stage-after-clean-answers-its-own-question-once-2026-12-15).
- Compare two loads by what each row names (donor key, address, company), not by IDs.

Open: the website and the chatbot show held filings like any donor's, since the database no longer says which are
held; 828 `name_acronyms` words were taken from the old rule, not read one by one.

## Style and checks

What holds:

- The style is what `pyproject.toml` checks, each rule with its source (PEP 8, PEP 257, PEP 618, Ruff's rule
  pages; `PD008`, `FBT`, `PLW0603` left out on purpose): see the project rules. Short comments (2026-12-16): a docstring of
  at most ten words per file and function, no comment inside a function; the longer docstrings and comments that
  went are kept in [Short comments](decisions_archive.md#short-comments-2026-12-16).
- One style (2026-12-16, branch 22): a step that changes the frame returns nothing, one that builds a frame
  returns it; a command stops with `logger.error` and `SystemExit(1)`; settings through `get_env`; every rule row
  carries `where`. Function names start with a verb, the project's modules are imported as modules, every path is
  a constant of `fec/paths.py` (branch 29). `docs/code_map.md` lists every file and where a usual change goes.
  [Branch 22: one style](decisions_archive.md#branch-22-one-style-2026-12-16),
  [Branch 29: clear names and structure](decisions_archive.md#branch-29-clear-names-and-structure-2026-12-16),
  [Branch 28: no needless arguments](decisions_archive.md#branch-28-no-needless-arguments-2026-12-16).
- Word lists live in `data/config/words.csv` (list, word, means, note), read by one reader; a list name the file
  lacks stops the run (it used to switch a rule off without a word). Lists that look alike stay apart for a
  measured reason: merged, `roles` made a company named MANAGEMENT a committee, and a list of title heads made
  GARTNER no employer. A word of `missing_values` is in no other list.
  [How the word lists are kept](decisions_archive.md#how-the-word-lists-are-kept-2026-11-29),
  [Redesign, branch 1: one vocabulary file](decisions_archive.md#redesign-branch-1-one-vocabulary-file-2026-12-15).
- Five rule files, one reader with one check per row (header, action, needed cells, source, known values, no case
  decided twice; the error names file and line); the commands read them, never an import (2026-12-15), so a test
  gives a step its own rows. [Redesign, branch 2](decisions_archive.md#redesign-branch-2-five-rule-files-one-reader-2026-12-15),
  [Branch 2: the rules are read by the command](decisions_archive.md#branch-2-the-rules-are-read-by-the-command-not-at-import-2026-12-15).
- The quality gates hold only what a new filing, a reviewed row or a reference table can break (2026-12-16: 23 to
  10, then the entity-type gate); a value a step sets by construction is not checked again.
  [Branch 12: the clean pipeline and its gates](decisions_archive.md#branch-12-the-clean-pipeline-and-its-gates-2026-12-16).
- The checks of a change: ruff, pytest, the golden sample (10,166 filings of 1,125 whole donors on 2026-12-19, copied line for
  line), the invariance tests, the full run compared with `changes.py`, every changed cell read against the raw
  file. The same output proves nothing changed, not that it is right (the owner, 2026-11-29). Tests: about 800
  lines since branch 36 (2026-12-16): the golden sample, the invariance tests, the rule files, the style checks and
  one test per hard rule the sample may not hold; what the cut left unguarded is listed there.
  [Branch 31: each test once](decisions_archive.md#branch-31-each-test-once-2026-12-16).
- Line count: about 3,600 lines in `fec/` wanted (the plan's rulings); 5,215 on 2026-12-16, 5,148 on 2026-12-19. Every branch reports
  its count, and no feature is cut to reach a number.
  [Branch 18: one module per stage](decisions_archive.md#branch-18-one-module-per-stage-2026-12-16).

Also in the archive, the clean-ups that changed no output: [State on 2026-11-30](decisions_archive.md#state-on-2026-11-30), [Simplification of 2026-12-07](decisions_archive.md#simplification-of-2026-12-07), [What was not needed](decisions_archive.md#what-was-not-needed-2026-12-14), [Word lists out of the code](decisions_archive.md#word-lists-out-of-the-code-2026-12-15), [One copy of each small thing](decisions_archive.md#one-copy-of-each-small-thing-2026-12-15), [Unneeded CSV files and repeated code](decisions_archive.md#unneeded-csv-files-and-repeated-code-checked-2026-12-15), [More code cleanup](decisions_archive.md#more-code-cleanup-2026-12-15), [Rule sources that pointed at deleted files](decisions_archive.md#rule-sources-that-pointed-at-deleted-files-2026-12-15), [Branch 5: what changes nothing goes](decisions_archive.md#branch-5-what-changes-nothing-goes-the-lists-left-in-code-move-out-2026-12-15).

## Measured and not done

Each was measured on the whole file and left; the reason is in the linked section. Do not try again without a new
reason.

| Idea | Why not | Section |
| --- | --- | --- |
| Clean addresses the usual campaign-finance way (scourgify, no per-donor alignment) | 19,627 filings change, the Census reads ours better (1,539 against 25), a reviewed separation joins | [2026-12-12](decisions_archive.md#simplification-and-the-address-review-of-2026-12-12) |
| Splink or another matching library | what the matcher lacks is a measured error rate, not a model | [2026-12-12](decisions_archive.md#simplification-and-the-address-review-of-2026-12-12) |
| Geocodio | an account and the addresses sent to another company, for addresses already 99.6% USPS cities | [2026-12-12](decisions_archive.md#simplification-and-the-address-review-of-2026-12-12) |
| A filing correction for the whole donor | keyed on the text as it reads, it wrote jobs not filed; the owner kept one row per filing | [2026-12-15](decisions_archive.md#a-correction-for-the-donor-not-the-filing-measured-not-done-2026-12-15) |
| A street tied to its ZIP5 in the proof | splits 6 donors, 5 of them one house under two ZIPs | [2026-12-15](decisions_archive.md#one-street-rule-for-matching-and-the-proof-2026-12-15) |
| A rare USPS street type left unshortened | 171 filings, one donor split, 168 map points | [2026-12-15](decisions_archive.md#address-root-fixes-from-the-supervisors-review-2026-12-15) |
| Strip every legal form from company names | 16,382 filings and 12 pairs kept apart on purpose; a matter of appearance for the owner | [2026-12-14](decisions_archive.md#employer-names-from-the-root-2026-12-14) |
| The Census reading applied in code | drops filed units, and a run would depend on an online answer | [2026-12-15](decisions_archive.md#root-fixes-designed-by-three-engineers-and-decided-with-a-reviewer-2026-12-15) |
| Display capitals written by `clean.py` | the geocode cache and three stages read the uppercase text | [2026-12-16](decisions_archive.md#branch-26-the-loader-does-not-clean-2026-12-16) |

## Reviews since the archive

### Branch 32: a short decisions file (2026-12-16)

`docs/decisions.md` (5,376 lines, 142 headings) was the first thing a person changing the code read. It is now
the parts above, each saying what holds, why, and the dated figures, with a link to each archived section it rests
on. Every dated section moved word for word to `docs/decisions_archive.md`, the 1,567 lines of the docstrings and
comments kept by "Short comments" included (they stay in the archive only). `docs/project_rules.md` points to the parts and the
archived sections by their names. No code and no data changed.

Measured by the reviewer on 2026-12-16, against b97c545 (the commit before this branch) with its key cache:

| What | Result |
| --- | --- |
| The archive against the old file | the 5,371 lines from the first section on are the same, line for line; 96 sections and 45 sub-sections |
| Links | all 127 links of this file resolve; each of the 96 archived sections is linked from a part; the 14 section names the project rules quotes and its table exist |
| Figures of the parts | 45 read against the archive (the splits of 262, 183 and 180 donors, the 594 company pairs, the 254 address cells, the 163 company pairs and others): each is the archive's figure with its date |
| Output | `clean.py`, `geocode.py --cache-only`: the cleaned file, the reports and the key cache are the same bytes; `changes.py --base b97c545` says "No change."; no map point lost |
| Checks | ruff passes, 310 tests pass |
| Lines | `fec/` 5,215 before and after; `docs/decisions.md` 5,376 to about 430; `docs/decisions_archive.md` 5,380 |

Not done, and why: about 15 sources of `address_rules.csv` and `employer_rules.csv` name `docs/decisions.md` with a
review's date or title. They were left as written (a rule file is not edited for a move of documents); the head of
both files says such a source points to the archive.

Left for the owner: the "Open" line of each part is the list of what waits for him (the proposed pairs, the 199
`donor_name` and 111 address rows a model read, SUNPAC, the names cut at 38 characters, held filings in the
database). Nothing new was opened by this branch.

### Branch 33: one reader of a filed name (2026-12-16)

Matching read a filed name four ways (`extract_generational_suffix`, `get_filed_name_words`, `build_name_key`,
`extract_middle`, each splitting the name again). One reader, `read_filed_name` (`fec/match/proof.py`), now gives
the key (LAST|FIRST), the surname, the first and middle name, the generation suffix and the words, each by the rule
its old reader had: the key and the middle split on spaces and drop the name suffixes, the suffix and the words read
the letter and digit words. A name with no comma is its own key, with no first name: the variant and
compound-surname phases skip it, as before. A profile holds the reading (`filed`).

The generation suffix is still read from the name as filed, in `_read_filings`, before `read_name` drops a JR from
the surname (LEVY JR, EDWARD is filed; LEVY, EDWARD is matched): read from the matched name, 48 filings of 16
donors lost their suffix and the JR/SR guard with it, though no join changed. The same reader reads both names.
A profile holds one suffix, the one of the name as filed, inside its reading (`filed.suffix`); the review took out
a second `suffix` field beside it, which could have differed from it for those 48 filings.

Measured against cbcf60c (the commit before this branch) with its key cache: on the 21,653 distinct names filed or
matched, the reader gives the old four readers' values for every name; `clean.py`, `geocode.py --cache-only`: the
cleaned file, the reports and the key cache are the same bytes; `changes.py --base cbcf60c` says "No change.";
no map point lost. The review ran all of it again, and counted the 48 filings of 16 donors, with the same
result. `fec/` 5,215 lines to 5,202 (13 fewer): the four readers were short, so the 40 lines planned were not
there. Nothing waits for the owner from this branch.

- **Identity proved from the FEC's filings to every committee (2026-12-16).** With the owner's FEC key the filings of
  every name in the 307 open pairs were read to all committees: 171 pairs proved one person (one gift under both
  addresses, one employer at both, or one record that moves), 17 two people, 119 stay open. 161 earlier donors
  joined (2,071 filings, $4.44M). Verdicts and links: in the git history (commit ace12d2, `docs/fec_proof_2026-12-16.csv`); details in the archive.

### Branch 34: what a newcomer found unclear (2026-12-16)

A reader who knew only the code and `docs/code_map.md` answered 12 questions; what confused them was fixed.

- **Three columns out of the cleaned file.** Every column left maps to a column of schema v1.3. `identity_status`
  and the full name `contributor_name` stay working columns inside `clean.py` (held filings are held there as
  before, each with its own key); `contributor_name_filed` went (the filed name is in the raw file, by `sub_id`).
  A report or `changes.py` writes a name from the two name boxes (`common.show_names`): measured on the whole
  file, it gives the old `contributor_name` for all 228,031 filings. `geocode.py` and `changes.py` know a held
  filing by its key (`keys.find_held_keys`, from the `hold` and `hold_address` rows): the 84 filings the old column
  held, no more, no fewer. In `changes.py` the status of both files comes from today's rules, so "held to
  confirmed" still shows a filing that left a hold group that stays; a filing whose whole hold group left the
  rules now shows as a `joined` row, which asks for the same `merge_keys` row.
- **`employer_status` says only what the filing states**: `retired`, `not_employed` or `self_employed`, else
  empty, and empty for a committee or an organization. `active` (a company filed) and `missing` (neither) were the
  employer column again; `committee` and `organization` were `entity_type` again. Committees and organizations
  carry no occupation category either: POLITICAL COMMITTEE and ORGANIZATION left `category_names` and
  `categories_not_for_a_job` of `words.csv`. The schema CHECK allows the three values or NULL, and the rule that a
  previous employer needs a retired filing reads NULL as not retired (`IS NOT DISTINCT FROM`).
- `LOADED_COLUMNS` names the coordinates' place (after `previous_employer`) instead of slicing off the last column.
- One way to stop: `ContractError` went; `check_input` and `geocode.py` log and exit 1, and each `main` catches
  the `ValueError` of a bad rule row. `PullError` stays: a deep step of the pull raises it and `pull.main` stops on
  it.
- No parameter is named like a module (`work_rules`, `address_rules`, `identity_rules`, `donor_rules`; the
  `Rules` field `work` is `work_rules`); the log numbers clean's six steps in their real order (the corrections
  are step 1); `share_zip5` sits beside `share_street`.

Measured against f405279 (the commit before this branch) with main's key cache: `clean.py` and
`geocode.py --cache-only` change only `employer_status` (171,001 filings: 62,678 active, 1,738 missing, 106,286
committee, 299 organization to empty) and `occupation_category` (106,585 filings of committees and organizations
to empty); every other cell, the key cache, the offices file and every report are the same bytes, and no map point
was lost. `changes.py --base f405279` and `--base main` exit 0. Loaded into PostgreSQL 16 beside the base, the two
databases are equal by what each row names apart from `employer_status` (the employments of 64,416 filings, 62,678 active and
1,738 missing filings to NULL) and the two category names gone; committees and organizations had no employment
row before either. `fec/` 5,202 lines to 5,191 (11 fewer). The newcomer test was not run again in this session.

Review (2026-12-16). The whole run was repeated by the reviewer, and the base commit was run beside it in a second
checkout: the same figures, cell by cell. Read against the raw file, by kind: an `active` filing names a company in
its employer box (MELAND BUDWICK, P.A.; TOWNSQUARE), a `missing` one names none (NONE, NA, an empty box), a
`committee` or `organization` one is filed by the FEC as CCM, PAC or ORG. The three statuses left: 31,980 retired,
14,735 self_employed, 10,315 not_employed; no previous employer sits on a filing that is not retired. The `giving`
view of the two databases, read by receipt, is the same on every column but `employer_status` (62,678 active and
1,738 missing to NULL); 28,294 employment rows on both sides, so no two rows fell into one. Two things the review
changed, with no effect on the output: the locals named `keys` in `geocode.py` became `address_keys` (the file now
imports the module `keys`, so they shadowed it), and the key of a hold group is written once (`keys.build_hold_key`,
read by `hold_unproven_filings` and `find_held_keys`).

Left for the owner: the website and the chatbot must read an empty `employer_status` as "no status stated" (the
company column says whether the donor works somewhere) and no longer find the categories Political Committee and
Organization; the header of `schema.sql` still says v1.3 although the CHECK of `employer_status` changed; the
newcomer test waits for a fresh reader; the comparison with `main` shows no identity change.

### Branch 35: each column written once (2026-12-16)

An audit of fd6d1bc found 14 places where a later step repaired, rewrote or re-read what an earlier one decided.
Each was fixed at its root:

- Names: `read_names` reads every name once by its FEC type (a person through `read_name`, a committee shortened,
  an organization tidied, one tidy function for all), takes the reviewed row else that reading, names businesses,
  and writes the name, the two boxes and the entity type once; a non-person gets its name as last name and no first
  name there, so the wipe at the end of `_align_donors` went. Not done, with its reason: a reviewed person name is
  still split at its comma in `read_names`. `read_name` takes the first name from the filed box, never from the
  name, so it cannot split a reviewed name (tried on the 46 reviewed person names: all 46 lose their first name).
  A reviewed name is written LAST, FIRST, so its comma is the split.
- Addresses: a street box holding the filer's name or a placeholder is cleared before it is parsed;
  `standardize_address` returns the ZIP5 (empty when unassigned) and settles the state against the ZIP before the
  rules; `_clean_zips` and `settle_state_and_zip` went, and so did the cuts to five in `proof.py`, `keys.py`,
  `changes.py`, `geocode.py` and `schema.sql` (a new gate: every ZIP is five digits or empty). A filing has no state
  branch: one with no state or a code that is not a US state (AE) still takes its ZIP5, and a non-empty state the
  ZIP contradicts is settled as before; abroad is only ZZ or a `foreign` row. An office abroad keeps its postal code
  through its own path, `standardize_office_address` (CORUS ORTHODONTISTS, KIFO, SHOPPERAI; STANHOPE is not
  published).
- Rules the new order changed, each with its reason in its source: three rows match the settled state or ZIP
  (LIDAWER IL, GLASER VT, SIEGEL no ZIP), two write the state they meant (BARG VA, BODZY TX), and the FL row of
  11112 VALLEY HEIGHTS RD went (the MD row now covers its filing). With them the output is the same as before.
- Work: `read_work` writes `_company` (read by matching), `_employer_text`, `_occupation_text` and the status;
  `resolve_employers` alone writes the employer, its status and the previous employer, the previous employer in
  one choice by priority. A donor's own company row still reads `_employer_text` when `_company` is empty: a text
  that names no company for anyone else (SCULPTOR, NM) is a company only for that donor, and the donor key exists
  only after matching, so `read_work` cannot decide it. `categorize.py` reads `read_otherwise` from `new_occupations.csv` instead of replaying
  clean on the raw file (the same two texts asked on the current data).
- Matching: the donor key is built per kind (person, organization, held) and written once, with
  `identity_status`; `join_on_proof` returns each pair it left apart with its reason, which the proposals read (the
  donor-level proof check and `proof_not_joined` as a catch went; the kind stays for a pair that shares proof and
  that the guards refused when its group joined: none today). The proposals list the companies matching compared (`_company`), without a donor's own rows.
- `_read_filings` drops no duplicate sub_id (the gate stops the run); `apply_coordinates` places only an address
  `can_have_point` accepts, which no longer re-tidies the key; `_strip_asides` drops no period `read_name` removed.
- One name per donor: the 12 confirmed donors shown under two forms were read against their filings to every
  committee (FEC schedule A, 2020 to 2026). None shows a second person (no parallel jobs, no two gifts the same
  day to one committee, no JR/SR or other middle name, no later filing from another address). Proof of one:
  the earmark record of one gift under both forms (RACHLIN, JOHN KALB: AIPAC and Ken Calvert, 2025-06-08, $2,000;
  DANIELPOUR, JASMINE JOSEPH: AIPAC and Elaine for Congress, 2022-05-20; SHAMIE, JOSEPH LOUIS: AIPAC and Hudson
  for Congress, 2024-10-02, $3,300; LIBER, JEFFREY ROBERT: AIPAC 2023-05-15 and Menendez 2023-05-16, $500), the
  short form filed with the initial at the house (SAKA, CHARLES S., 2021), the same unit and profession or
  employer (CHRYSTAL: 424 Fisher Park Cir Apt F, radiation oncology MD; MICHAN: Strata Equity Group chairman,
  also CARLOS D.; ENGLAND: Northeastern University AVP HR Operations; DIAZ, JOSE FELIX: Ballard Partners lawyer,
  filed at both of the donor's streets), and for three only the house and status with nothing against
  (NEWMAN, ROBERT ALAN: 357 Eagle Dr, retired; SIMKOVITZ, MARC DANIEL: 281 Mason Ter #1, retired; AMIR,
  ANGELICA LEA: 4004 Payne Ave, investor in 2024 and engineer in 2026). Each shows the form it files most (a
  tie, CHRYSTAL, AMIR, ENGLAND: the longer); no row was written and nothing was held (84 held, as before).
  Links: https://www.fec.gov/data/receipts/individual-contributions/?contributor_name=RACHLIN%2C+JOHN&two_year_transaction_period=2020&two_year_transaction_period=2022&two_year_transaction_period=2024&two_year_transaction_period=2026
  and the same page for each name. A hold group is still loaded under its latest filing's name: its filings keep
  what they say, and one donor row stands for the group.

Measured against 27b567c (the commit before this branch) with main's key cache: `clean.py` and
`geocode.py --cache-only` change 15 cells, all `contributor_first_name` of the 12 donors above; every other cell,
the key cache, the offices file and the address review are the same bytes, and no map point was lost.
`identity_proposals.csv`: WEINBERG, BARBARA ANN reads `no_shared_proof` beside a shared ZIP 90024 in its own
columns. The kind is now the matcher's reason at profile level (the pair it left apart shared no proof; a
`merge_keys` row later joined the ZIP-sharing side); keeping it true at donor level would compute proof a third
time, the repeat this branch removed. the project rules says so where it defines the kind and 10 company cells show what matching compared
(MIT for TANNENBAUM instead of his own row's MASSACHUSETTS INSTITUTE OF TECHNOLOGY). `new_occupations.csv` gains
the column `read_otherwise`. `changes.py --base 27b567c` and `--base main` exit 0 (against `main` the same 15 cells
beside branch 34's `occupation_category` and `employer_status`). `fec/` 5,191 lines to 5,136: 55 fewer, where the
plan hoped for 80; the office path and the plain steps of the name choice took 10 back, and no feature was cut.

The reviewer's run (2026-12-16), from the base commit in a second checkout: the same 15 cells and nothing else in
the cleaned file; the offices file, the key cache, `address_review.csv`, `employer_spellings.csv` and
`name_forms.csv` the same bytes; the two report differences above and no other. Both outputs loaded into two
empty PostgreSQL 16 databases: donors, addresses, employers, employments, leadership and the `giving` view are
equal by what each row names, apart from four donors' shown names (SAKA, NEWMAN, ENGLAND, DIAZ: 22 rows of
`giving`; the base loader showed the latest filing's form). The loader's new check stops on the base output (12
donors under two names) and passes on this one. `can_have_point` gives the same answer as before on every address
key of the file and of the cache. The FEC's schedule A was read again for NEWMAN, SIMKOVITZ, AMIR and MICHAN: as
written above. The reviewer moved the order of the proposal kinds to the top of `proof.py` and noted in the MD row
of 11112 VALLEY HEIGHTS RD that it now reads the filing its FL row read.

Left for the owner:

- Three of the 12 are one person on the house alone (NEWMAN, SIMKOVITZ, AMIR): the fuller form gives only to
  AIPAC, from the same house, so the FEC's other committees add nothing. A shared street is this project's proof;
  to hold the fuller form's 4 filings instead ($6,150) takes `hold` rows.
- WEINBERG, BARBARA ANN (1094 WILSHIRE BLVD, 90017 and 90024) and WEINBERG, BARBARA ANNE (10940 WILSHIRE BLVD,
  90024) are kept apart by the `separate` row of 2026-10-28 and still listed in `identity_proposals.csv`, now as
  `no_shared_proof`. The two streets differ by one digit in one ZIP: the row is worth reading again.
- Of the 5 address rows this branch rewrote (a sixth went), two (BARG, BODZY) are rows proposed on 2026-12-15
  that the owner has not read yet.
- `check_one_name_per_donor` in the loader has no test of its own; branch 36 rewrites the tests.

### Branch 36: tests to about 800 lines (2026-12-16)

The owner: the code is stable, so the tests should be about 800 lines (3,695 before). Kept whole: `test_golden.py`
(every cell of the 10,166-filing sample), `test_invariance.py` (row order, key cache, strangers, `read_work` alone),
`test_rule_files.py` (each rule file reads, its columns, actions, needed cells, no case decided twice, FEC links
name their period), `test_short_comments.py`, `test_imports.py` (the project rules names it) and
`tests/fixtures/build_golden.py`. New, `test_hard_rules.py`, one short test per hard rule the sample may not hold:
one name in one state without proof stays two donors and is listed; a shared street, ZIP5 or employer joins; an
employer with no state in common is refused proof until a reviewed `merge_keys` row joins it, and a proposed row
joins nobody; one ZIP5 with two first names at two streets is no proof; two different middle initials stay apart;
a `separate` row holds in either row order; a held filing has its own key and the status `held`; `changes.py`
stops on a join or split of earlier donors until reviewed rows say why; the loader stops when its totals differ
from the cleaned file and when a donor is shown under two names (`check_one_name_per_donor`, untested until now);
`pull.py` replaces an amended filing and moves the rule and key-cache anchors. `tests/rule_rows.py` keeps only the
two readers these use. Lines: 3,695 to 805; tests: 313 to 35, in about 20 seconds instead of 47.

Dropped, and what catches each now (each checked by an early `return` put in the code it covered, the golden and
hard-rule tests run against it):

| Dropped | Covered | Caught now by |
| --- | --- | --- |
| `test_addresses.py` | USPS form, the city of a ZIP, the pass by donor, address rules, abroad | golden (`is_city_in_zip`, `_align_streets`, `_settle_zip_by_city` each fail it); the two-streets and two-ZIPs lines of `address_review.csv`: nothing |
| `test_cleaning.py` | work boxes, statuses, previous employers, names, reviewed cells, word lists | golden (`read_status_word`, `_names_the_filer`, `_find_company_named_earlier`, `_drop_periods` each fail it); `employer_spellings.csv` (`_is_slip`): nothing |
| `test_matching.py` | proof, guards, separations, holds, shown names | `test_hard_rules.py` for the hard rules; golden for keys kept from the cache, the compound surname, the shown first name; `name_forms.csv`: nothing |
| `test_changes.py` | every kind of row of `changes.csv` | the stop on joins and splits (`test_hard_rules.py`); the other kinds (removed, renamed, new filings): nothing |
| `test_quality_gates.py` | each gate fails on the filing that breaks it | nothing: a gate that never fires passes every test and the CI `load` job |
| `test_common.py` | a stage refuses a file missing a column | the CI jobs run the stages on the real files; a check that refuses nothing: nothing |
| `test_database.py` | employments, offices, leadership checks, capitals of names | the CI `load` job loads the whole output (a crash or a failed check stops it); a wrong value: nothing (`case_name`) |
| `test_geocoding.py` | which addresses are asked, accepting a point, the Census batch, Nominatim | the CI `full-run` (`--cache-only`) for points of cached addresses; lookups and the wait between requests: nothing |
| `test_pull.py` | retries, paging, the raw row, new filings | the amended filing (`test_hard_rules.py`); retries, paging and `build_raw_row`: nothing |
| `test_categorize.py` | answers read by number, refusals, rows appended, no status offered | nothing |

Coverage of `fec/` (coverage.py, statements run by `pytest tests`): 91% before, 71% after. By file, before and
after: `categorize.py` 91% to 0%, `pull.py` 99% to 75%, `geocode.py` 92% to 21%, `changes.py` 94% to 71%,
`clean/pipeline.py` 65% to 34%, `clean/work.py` 97% to 79%, `common.py` 90% to 76%, `database/tables.py` 74% to
26%, `database/display_names.py` 100% to 36%, `database/load.py` 28% to 27%, `rules.py` 98% to 97%,
`match/proof.py` 100% to 99%; `clean/addresses.py` 97%, `clean/names.py` 94%, `match/phases.py` 97%,
`match/keys.py` 94%, `match/donor_names.py` 95% stay near where they were. The cost is mostly the commands
outside `clean.py` (`pull.py`, `categorize.py`, `geocode.py`, the loader) and the reports, which no whole-output
test reads. No code changed: the cleaned file, the key cache and every report are the same bytes, `changes.py
--base b4e5583` says no change.

The review (2026-12-16) ran it all again: ruff and 35 tests pass, 805 lines of tests, `fec/` 5,136 lines before
and after, coverage 71% (3,157 statements), and the full run (`clean.py`, `geocode.py --cache-only`) leaves every
file under `data/` the same bytes, so no cell changed and no address lost a map point. 18 more early returns were
put in the code of the hard rules. The hard-rule tests fail for `name_refused_proof`, `has_middle_name_conflict`,
`_move_anchors`, `drop_replaced`, `check_loaded_totals`, `check_one_name_per_donor` and `stop_on_unreviewed`; they
and the golden test both fail for `share_zip5`, `rank_proof`, `_is_kept_apart`, `are_places_kept_apart`,
`find_held_groups` and `_collect_separations`.

Found by the review, not caused by this branch: the JR beside SR guard has no test. With `_get_suffixes` returning
nothing, or `validate_donors` doing nothing, the 35 tests pass, and so did the 313 tests before the cut.

Left for the owner:

- One short test for the JR beside SR guard (a father and a son at one street stay two donors), the one guard
  against a wrong merge that no test holds. Branch 37 can add it.
- The table above is the cost of the cut: the quality gates, `categorize.py`, the lookups of `geocode.py`, the
  loader's values and the reports other than `identity_proposals.csv` are read by no test. Say which, if any,
  should get a test back.
- The checks of GitHub were not seen before this commit; a red check on `tests-800` means it is not ready.


## Final quality pass (2026-12-16)

Branch 37, the last pass before delivery. Measured against the commit before it (dce9a38) and against `main`;
`changes.py` exits 0 on both.

Reviewed company names (`employer_rules.csv`), each source `reviewed: <reason> <link>`: five spellings for every
filer (FULCRUM PROPERTY GROUP is FULCRUM PROPERTY, the name on its own site, in place of the proposed row that
sent FRIEDMAN, MARK the other way; GARSON AND ASSOCIATES LPA; ROBINSON FINANCIAL; STANBERY DEVELOPMENT, whose
proposed row for one donor now holds for both MEYERs; UROLOGY CENTER WINTER PARK), three for one donor (CORPAC,
CROMWELL, OPPENHEIMER) and nine pairs kept apart (ADLER, COLUMBIA, EAR NOSE THROAT CENTER, FORBES, GELLER AND
COMPANY, METROPOLITAN REALTY, REGENT, SLS, STONY BROOK). Left unsure, with no page that settles them: HEALTH
QUALITY MANAGEMENT, BAIN for LANCRY, GREYSTONE, HAWK. Effect: 18 `contributor_employer` cells of 9 donors
($29,800), each the filed text under its reviewed name; 7 employer names leave the database; the offices of
ROBINSON FINANCIAL and STANBERY DEVELOPMENT follow their reviewed names.

66 company offices were added to `data/reference/employer_locations.csv` (primary, trust as read). 10 points come
from the geocode cache and 49 from the Census one-line lookup of those addresses alone; 7 have no point: no Census
match (ENCOMPASS HEALTH, GIBBONS PC, DELL TECHNOLOGIES, UCSD, OPTUM HEALTHCARE) or a match on another street
(JLL: 200 E RANDOLPH ST for DR; MONTLICK AND ASSOCIATES: EXECUTIVE PARK W for DR). The file has no source column,
so the sources are here:

- CEDARS-SINAI: https://hcai.ca.gov/facility/cedars-sinai-medical-center/
- STIFEL: https://www.stifel.com/careers/map-to-headquarters
- HERZL-NER TAMID CONSERVATIVE CONGREGATION: https://www.guidestar.org/profile/91-0254210
- JEWISH CHILDREN AND FAMILY SERVICES: https://jweekly.com/resource/jewish-family-and-childrens-services-of-san-francisco-the-peninsula-marin-and-sonoma-counties-3-2/
- EQUITABLE ADVISORS: https://www.sec.gov/Archives/edgar/data/1333986/0001333986-24-000009-index.htm
- HOGAN LOVELLS US LLP: https://www.hlc.com/en/locations/new-york
- MULTNOMAH COUNTY: https://multco.us/info/visiting-and-parking-multnomah-building
- CHILDRENS HOSPITAL LA: https://chla.org/locations-and-directions
- WESTPAC WEALTH PARTNERS: https://superpages.com/san-diego-ca/bpp/westpac-wealth-partners-564933253
- MESIROW: https://www.mesirow.com/locations
- BROWN AND BROWN: https://www.sec.gov/Archives/edgar/data/79282/0001193125-23-076803-index.htm
- ENCOMPASS HEALTH: https://investor.encompasshealth.com/resources/investor-contacts/default.aspx
- OCHSNER HEALTH SYSTEM: https://www.ochsner.org/locations/ochsner-medical-center/
- NYU LANGONE: https://nyulangone.org/contact-us
- GIBBONS PC: https://fbtgibbons.com/about/locations/
- LAPIN AND LANDA LLP: https://lawyers.findlaw.com/profile/view/2601900_1
- MWE: https://www.legal500.com/firms/50652-mcdermott-will-schulte/c-united-states/contact
- EVERSHEDS-SUTHELRAND LLP (US): https://chambers.com/law-firm/eversheds-sutherland-usa-5:3664
- PERGAMENT PROPERTIES: https://www.pei-privaterealestate.com/institution-profiles/pergament-properties.html
- DELL TECHNOLOGIES: https://www.sec.gov/Archives/edgar/data/1571996/0001959173-24-001988-index.htm
- MORGAN STANLEY INVESTMENT MANAGEMENT: https://www.morganstanley.com/im/en-us/financial-advisor/contact-us.html
- DENTONS US LLP: https://chambers.com/law-firm/dentons-us-llp-usa-5:111
- MEDSTAR: https://www.medstarhealth.org/contact-us
- BARUCH COLLEGE: https://baruch.cuny.edu/contact
- AMERICAN CENTURY INVESTMENTS: https://www.sec.gov/Archives/edgar/data/908186/000090818617000261/accppwp3012018485a.htm
- HSF KRAMER: https://www.hsfkramer.com/locations/united-states
- WEIL: https://chambers.com/office/weil-gotshal-manges-llp-new-york-usa-5:3667
- UNIVERSITY OF KANSAS HEALTH SYSTEM: https://www.kansashealthsystem.com/locations/The-University-of-Kansas-Hospital-Kansas-City-KS
- UNIVERSITY OF KANSAS HOSPITAL: https://www.kansashealthsystem.com/locations/The-University-of-Kansas-Hospital-Kansas-City-KS
- CLEVELAND CLINIC FLORIDA: https://my.clevelandclinic.org/florida/locations/weston-hospital/about
- MARSH: https://www.marsh.com/content/mmc-web/mmc-v2/en/contact.html
- UCSD: https://ucsd.edu/about/contact.html
- DEPT OF STATE: https://www.state.gov/contact-us/
- DAVIS + GILBERT LLP: https://www.dglaw.com/office/directions
- NYU LANGONE HUNTINGTON MEDICAL GROUP: https://nyulangone.org/locations/nyu-langone-huntington-medical-group
- CBIZ MARKS PANETH: https://cbiz.com/locations/company-details/cbiz-marks-paneth---new-york
- JEFFERIES: https://www.sec.gov/Archives/edgar/data/96223/0001140361-23-059911-index.htm
- LURIE LLP: https://eisneramper.com/about-us/locations/minneapolis-mn
- NYU GROSSMAN SCHOOL OF MEDICINE: https://nyulangone.org/contact-us
- IOWA STATE UNIVERSITY: https://www.iastate.edu/contact
- OPTUM HEALTHCARE: https://www.optum.com/business/federal-government/about-optum-serve/locations.
- JLL: https://www.jll.com/en-us/about-jll
- OAKTREE CAPITAL MANAGEMENT: https://www.oaktreecapital.com/contact-us
- MOUNT SINAI: https://www.mountsinai.org/nondiscrimination-notice
- BOFA: https://www.bankofamerica.com/help/facts/
- US STATE DEPARTMENT: https://www.stateoig.gov/node/79413
- NMRK: https://en.wikipedia.org/wiki/Newmark_Group
- BODMAN PLC: https://www.bodmanlaw.com/offices/
- WEILL MEDICAL COLLEGE: https://weill.cornell.edu/our-story/maps-and-directions
- MONTLICK AND ASSOCIATES: https://www.montlick.com/locations/atlanta-ga-office
- SCHOOL OF LAW OF BOSTON UNIVERSITY: https://www.bu.edu/law/
- INTERFAITH MINISTRIES FOR GREATER HOUS: https://imgh.org/contact-us
- INC VLG OF LAKE GROVE: https://lakegroveny.gov/contact/
- MCGUIREWOODS CONSULTING: https://www.mcguirewoods.com/locations/raleigh/
- JPMORGAN: https://www.jpmorganchase.com/newsroom/press-releases/2025/grand-opening-270-park
- DENTONS SIROTE: https://www.lawyers.com/birmingham/alabama/dentons-sirote-pc-25505-f/
- NYU SCHOOL OF MEDICINE: https://nyulangone.org/contact-us
- PWC US TAX LLP: https://pwc.com/gx/en/about/office-locations.html
- MONTEFIORE MEDICAL CENTER: https://montefioreeinstein.org/moses-campus
- SCOR GLOBAL LIFE AMERICAS REINSURANCE: https://insurance.mo.gov/insurance-company/scor-global-life-americas-reinsurance-company
- ALPHA EPSILON PI: https://aepi.org/?p=5506
- ADAT ARI EL: https://www.jewishla.org/jeceli-la/jeceli-la-participating-institutions/
- AKIN GUMP: https://www.akingump.com/en/locations/los-angeles-century-city.html
- ST PETERS UNIVERSITY HOSPITAL: https://saintpetershcs.com/Locations/Saint-Peter-s-University-Hospital
- KANE AND KOLTUN: https://www.floridabar.org/mybarprofile/866751
- WARNER NORCROSS + JUDD LLP: https://www.wnj.com/offices/grand-rapids/

Found and fixed:

- The JR beside SR guard had no test. `test_a_father_and_son_of_one_name_at_one_house_stay_two_donors` holds it
  both ways: the matcher keeps them apart, and a `merge_keys` row joining them stops the run. It fails when
  `_get_suffixes` returns nothing and when `validate_donors` does nothing.
- `_name_businesses` (`fec/clean/names.py`) wrote a business name three times, each layer over the last (the
  organization's spelling, the committee without its legal form, then the reviewed name over both). One function
  now chooses once, in order: the reviewed name, the organization's spelling, the committee's name, the filed name.
- `choose_donor_name` computed the shown first name, then replaced it when the donor files two groups of names. It
  now computes it once, for one group or for several.
- `_map_anchor_donors` ran twice for one step (`fec/clean/work.py`); the anchors are read once and passed on.
- The committee name is read with the other filed values (`_read_filings`), not between the address and work
  steps.
- `load_reference_tables` read its CSV its own way; it now uses `common.read_text_csv`, the one reader of a text
  CSV. A long wrapped line of `clean_employer_offices` is two clear ones.

The code changes leave the cleaned file, the offices and every report the same bytes (run with and without
them). The load of both commits into PostgreSQL 16, compared by content: 18 `giving` rows and 7 donor profiles
take the reviewed employer, 2 employment rows join (GARSON, FLEISCH), 66 offices and 30 addresses are added;
`zip_centroids` differs only by its load time.

Left, with the reason:

- `mark_foreign` turns the ZIP column into plain text (`astype("str")`): read as pandas `string`, a missing ZIP is
  `pd.NA`, which the later steps cannot test as true or false. Removing the conversion stops `clean.py`.
- `read_names` writes a reviewed name's two boxes over those read from the filing, and `read_work` writes a
  reviewed category over the one read: a reviewed row wins over the reading. That is the order of the rules, not a
  repair of an earlier step.
- Checks that repeat what a step sets: the loader checks one name per donor and runs the quality gates on its
  input, and `geocode.py` checks it changed no column `clean.py` wrote. They guard a file edited between commands;
  kept.
- `fec/` holds 5,149 lines (5,136 before: the shorter code was offset by the one-function business name). The
  3,600 the owner aims at is not reached by this pass, which removed no feature.

## Review of the final quality pass (2026-12-16)

The reviewer of branch 37 read the whole diff and ran every check again, from the commit before it (dce9a38).

What changed: 17 reviewed rows of `employer_rules.csv` (8 spellings, 9 `apart`) and the FULCRUM and STANBERY rows
rewritten; 66 offices in `employer_locations.csv`; one test of the JR beside SR guard; five small code fixes that
write a value once (`_name_business`, `choose_donor_name`, the anchors of `_get_scoped_employer_rules`, the
committee name in `_read_filings`, the one text CSV reader in `load_reference_tables`).

What was measured:

- `ruff check`, `ruff format --check`, 36 tests pass. The new test fails when `_get_suffixes` returns nothing.
- The code alone changes nothing: the commit before, run with the new rows, writes the same bytes as this branch
  (the cleaned file, the offices file, every report, the key cache, which equals `main`'s).
- `changes.py --base dce9a38` and `--base main` exit 0. 18 `contributor_employer` cells of 9 donors ($29,800)
  changed and no other column; no key changed. Each cell was read beside `data/raw/contributions.csv`: MEYER, JON
  6 (STANBERY DEVELOPMENT, the name PAUL MEYER files in full), FRIEDMAN, MARK 4 (3 of them go back to FULCRUM
  PROPERTY as he filed it), KLAIMAN 2, the two ROBINSONs 1 each, WOLDENBERG, JONATHAN 1, FLEISCH 1, ROSIN 1,
  GARSON 1 (filed GARSON & ASSOCIATES LPA). The nine `apart` pairs are each filed by two different donors in two
  places, as their sources say.
- The 66 offices are the 66 of the decided list, each an employer of the cleaned file, none a second primary
  office; 56 of the 59 map points lie within 3.2 miles of the centre of their ZIP (3 ZIPs have no centre in
  `zip_centroids.csv`). `employer_spellings.csv` holds 49
  pairs.
- `load_reference_tables` reads the three reference tables into the same frames as before.

Not measured by the reviewer: the load into PostgreSQL (no password for the local database in this session); the
engineer's comparison by content stands above, and GitHub's job `load` runs it on the push.

Left for the owner:

- The 17 rows carry the source `reviewed:` as the plan asked; a model read them, the owner has not. HEALTH QUALITY
  MANAGEMENT, BAIN for LANCRY, GREYSTONE and HAWK stay undecided.
- 7 new offices have no map point (ENCOMPASS HEALTH, GIBBONS PC, DELL TECHNOLOGIES, UCSD, OPTUM HEALTHCARE, JLL,
  MONTLICK AND ASSOCIATES): a lookup on his machine, or a point by hand. GIBBONS PC is written ONE GATEWAY CENTER
  beside the older 1 GATEWAY CTR rows.
- No second reader ran the newcomer test, and `pull.py`, `categorize.py`, most of `common.py` and the ends of
  `geocode.py` and `changes.py` were scanned (repeated column writes, readers, exits, settings: none found), not
  read line by line.
- `fec/` is 5,149 lines, not the 3,600 aimed at; reaching it would take cutting a feature, which he decides.

## Branch 38: five files read line by line (2026-12-16)

The last pass scanned `pull.py`, `categorize.py`, `common.py`, `geocode.py` and `changes.py`; this one read them line
by line and fixed what it found at its root. The output is the same bytes: the cleaned file, the offices file, the
key cache and every report of `clean.py` and `geocode.py --cache-only`; the database load is the same rows by content
(only the load time of `zip_centroids` differs).

- `pull.py`: an amount that is no number stops the pull with `PullError` (no NaN on the way); a raw row is built in
  one expression; only a filing with a sub_id is counted as listed by the FEC, so nothing is taken out afterwards;
  the saved IDs and the replaced filings use one filter of a committee's period; the retry wait asks whether there
  was an answer before reading its header; files are rewritten through `common.write_rows_atomic`. The column
  `is_individual` went: it was asked of the API, stored and never read. The raw file and the golden sample were
  rewritten once without it, no other byte changed.
- `categorize.py`: no server-side fallback is asked for (the code dropped any answer from another model); rows are
  appended with LF under the columns of `rules.RULE_FILES`; an API error or an answer not in the asked format logs
  and stops; an UNSURE answer writes no row. The key is read with `get_env`, so a missing `ANTHROPIC_API_KEY` stops
  with its own message.
- Rule files are read by their path constant of `fec/paths.py` (`IDENTITY_RULES`, `ADDRESS_RULES`,
  `EMPLOYER_RULES`, `FILING_CORRECTIONS`, `OCCUPATIONS`), the one way `rules.read_rule_rows` takes.
- `common.py`: constants and column lists at the top, one name and one type (a tuple) per list (`POINT_COLUMNS`,
  `ADDRESS_TABLE_COLUMNS`); the legal-suffix pattern is built by a function with its threshold named; the database
  roles and settings moved to `fec/database/load.py`; `UnionFind` moved here from `phases.py`, as `changes.py` uses
  it too. A missing word list, a word filed twice, a missing required setting and a file another program holds
  open now log and stop (`logger.error`, `SystemExit(1)`) where they are found, like `check_input`; `clean.py`
  stops the same way on a missing raw file, `loader.py` on a failed connection.
- `geocode.py`: reads the cleaned file as text and writes it back with the two columns, so the columns `clean.py`
  wrote are written as read: the check that serialised them twice went. The address key is made once; the
  Nominatim pace lives in `ask_nominatim` and its settings are read once; the house number is
  `addresses.get_house_number`, the one reader. That changes `_is_same_house` only in a new lookup: a cache-only
  run, and `address_review.csv`, are unchanged. Measured over the 19,676 addresses of the cache, the two readers
  differ on 15: 12 half numbers (39 1/2 CROSBY ST is now read 39, so an answer at 39 is taken), 2 numbers with a
  letter after a hyphen (10026-A S MINGO RD is now read 10026-A, so an answer at 10026 is refused) and one with no
  effect. Points already in the cache stay. The wait is counted from the last request sent, a retry included, so
  the public server never gets two requests within its 15 seconds.
- `changes.py`: a filing of the earlier file is held by the `hold` rows of that revision's own
  `identity_rules.csv`, so a filing held then and confirmed now shows as `held to confirmed` (against 982cc21, the
  two GOOD HEALTH INC filings, $3,750, read before as a key rename). `--base-file` reads the earlier file with
  today's rules. The key maps and the reviewed joins are built once; kinds and verdicts are constants.
- Proof in `changes.py` (`proof.collect_proof`) reads a retired filing's `previous_employer` as its employer, as
  matching read that company before `resolve_employers` moved it. The limit: the cleaned file holds the company
  after a donor's own company rows and the reviewed spellings, not the text matching compared, so an employer that
  proved a join can read otherwise here; `changes.py` then says `no` and a person reads the pair. Against 6cfef0f
  and 982cc21 no verdict changed.
- `fec/` went from 5,149 to 5,200 lines, not down: the earlier rules of `changes.py`, the stops that now log, the
  amount check and the named constants added more than the cuts removed. No feature was cut.

Measured by the reviewer: `ruff` and the 36 tests pass; `clean.py` and `geocode.py --cache-only` run with the old
and the new code give the same bytes in `data/output`, the key cache, the geocode cache and the six reports; the
raw file and the golden sample differ from the earlier ones by the dropped column alone (228,031 and 10,166 rows
rebuilt from the earlier bytes and compared); `changes.py --base main` says "No change"; the reports of the old and
the new `changes.py` against 6cfef0f are the same bytes, and against 982cc21 and 64ab8f7 differ by the GOOD HEALTH
INC row alone; the load into PostgreSQL 16 gives the same 19 tables and views by content.

Left for the owner:

- `categorize.py` and a real pull were not run here (no key): the request now goes without the beta header, and
  the first run on his machine is the test of that.
- `changes.py --base` reads the earlier `identity_rules.csv` with today's columns: a base older than the last
  change of that file's columns stops with the column error, and `--base-file` is the way then.
- `fec/` is 5,200 lines, not the 3,600 aimed at.

## Leftovers removed (2026-12-17)

An audit of main (d2e499b) listed what has no function; the rows were removed in a scratch copy first and the
cleaned files, the key cache and every report stayed byte-identical. Removed: 56 identity rows (proposed joins whose
filings already share a donor key, `separate` rows with a side no filing has, the SUNPAC name row the sub_id row
replaces, the five `entity_type` rows the FEC's ORG code already gives, with that action, and `donor_name` rows that
give the name shown anyway), 36 filing corrections that change no cell, 24 employer rows (variants nobody files,
donor rows repeating a global row), 600 office rows that are not a publishable primary office, 842 cache entries no
map can place (PO boxes, no street), `quality_gates.json` with its writer, unused parameters and guards, and stale
`.gitignore` lines. Kept on purpose: occupation rows for texts not filed today, `separate`, verified `merge_keys` and
`apart` rows (each guards a later pull), primary offices of companies not filed today, every other cache entry, the
FEC's contributor ID and image number, `replaced_filings.csv`, and the research files rule sources cite.
`changes.py` reads only the `hold` rows of the earlier file, so an action that went since does not stop it.
Measured: `changes.py --base main` says no change; a local load gives 228,031 contributions, 20,377 donors and
8,235 employers with an office, as before.

## Two Raul Ruiz committees (2026-12-17)

The owner pointed out that RAUL RUIZ is two candidates for Congress in California. A `name_fix` row of 2026-09-28
wrote RAUL RUIZ FOR CONGRESS as DR RAUL RUIZ FOR CONGRESS, so the two committees were one donor (86 filings,
$3,527.13). The FEC registers two committees: C00502575, DR. RAUL RUIZ FOR CONGRESS, Indio, Democrat, candidate
H2CA36439 (CA-25, 2012 to 2026), https://www.fec.gov/data/committee/C00502575/ ; and C00718387, RAUL RUIZ FOR
CONGRESS, Perris, Republican, candidate H0CA36177 (CA-36, 2020), https://www.fec.gov/data/committee/C00718387/ .
The row went; each committee keeps its own name and key (45 filings, $1,419.63, and 41 filings, $2,107.50).
Checked: no other donor key holds two FEC committee IDs with more than one filing each; eight keys hold one filing
whose FEC contributor ID names another committee than its name (CITYPAC, HEARTLAND PAC), read as filed by name.

## A first line the parser reads as a unit (2026-12-17)

Comparing main with the branch `stable-donor-cleaning` showed 3 PEBBLESTONE, Irvine, written as an empty street and
the unit `# 3 # PEBBLESTONE`: the address parser labels a number and a name with no street type as a unit. A first
line holding no unit word (`_has_unit_word` in `fec/clean/addresses.py`) is now kept as filed when the parser finds
no street in it. 9 filings changed: 3 PEBBLESTONE (4), 2 ELM ST, 33 E 70TH ST, 11650NW71PLACE and a committee ID
filed as the street (2) now stand in the street box; 2 of them took a map point from the cache. A wider change, to
keep any unknown unit text as filed (`# STU # 430`), was measured and left out: it also changed 199 filings of 225
MARKET PL CONNECTOR and other read units.

## Review by four reviewers (2026-12-17)

Four read-only reviewers audited main (7ba3b62): matching, the cleaning of each filing, pull/load/changes, and the
rules and documents. Each finding was checked against the filings before a change. Fixed at the root:

- Rows that guessed a job (the rule "no row guesses a job the filing does not name"). PM, RD, NON and BIS now stay
  as filed with no category: each names different jobs for different donors (PM is a portfolio, product or project
  manager). HOME names no job and no company (`[CLEAR]`): filed as the employer beside CEO it said NOT EMPLOYED.
  MARKET VP stays as filed (at Cox it runs a market). MD stays MEDICAL DOCTOR, true of most of its 657 filings; the
  five donors who write it out as MANAGING DIRECTOR have one `filing_corrections.csv` row per filing, as do
  TIPERMAS (PORTFOLIO MANAGER), KAHAN (PRODUCT MANAGER), ZUCKERBROT (DIETITIAN) and COPELAND (NON PROFIT), each
  with the donor's own wording and an FEC link. Two filing corrections that wrote a job the filing does not name
  (RITCH: TAG / FRAGILEPAK; AUERBACH: BOE) now clear the occupation, and LITT's two TRUSTEE filings keep TRUSTEE.
- Five occupation rows whose text says self-employed had no status (17 filings now `self_employed`).
- The employer row SCHECHTER to SAMANJO INC went: Schechter is his own firm (the `merge_keys` row says so).
- BARZA, HAROLD: the source said "from memory"; it now cites his Martindale and Avvo pages (Quinn Emanuel, 90017).
  The RUB `separate` note said Marta files alone at 21110 Biscayne; all those filings are BENY's.
- BARRY, BARRY lost his given name: a first name equal to the surname now stays when it is the whole first name.
- Code: `write_csv_atomic` writes LF line endings on every system (a Windows run wrote CRLF and turned CI red);
  the loader stops in one line on a database error too; `categorize.py` keeps the answers of the other batches
  when one answer is malformed; the README pulls the current period by default and says to take the closed period
  in January; the schema says PostgreSQL 15 or later.

Measured: 62 filings change (`changes.py --base main`), no donor joined or split. Left to the owner: about 96
reviewed `merge_keys` rows that join on a rare name and a move in time with no shared fact; an employer with many
donors (AMAZON) counted as proof within one state; 632 employer and 154 address rows applied while their source says
the owner has not read them; FEC line 15 processing-fee offsets.

## The company and address rows nobody had read (2026-12-18)

632 rows of `employer_rules.csv` and 154 of `address_rules.csv` were applied while their source said the owner had
not read them. Four reviewers read each against the filings of the donor it names (who files each text, in which
city, with which job; for an address, the forms the donor files at that number and ZIP), as the owner asked the reviewer
to decide for him: what the filings prove stays, with `reviewed: <reason> <link>` added to its source; what is in
doubt goes, and the filing stays as filed. Kept: 626 company rows and 152 address rows. Removed, in doubt: BNB REAL
ESTATE into BNB REALTY PARTNERS, DELTA CHILDREN into DELTA ENTERPRISE, HARTFORD HEALTHCARE into its medical group
(a system and its unit), JB CONSULTING ADVISORY into JB CONSULTING STRATEGIES, BURLINGTON into BURLINGTON STORES
(one filing each, two jobs), RELATIVITY into RELATIVITY ODA LLC; the house number 76 on GOLDSTEIN, CHAVA's three
CALLE ACE filings (one filing against three), and GOODSNYDER's Chicago filing moved to Deerfield (one filing). Six
rows the reviewers first read as matching no filing do act, through the occupation box or another row (MARC BERN AND
PARTNERS, SKY MANAGEMENT, ROCHESTER, EYE PHYSICIANS OF ORANGE COUNTY, two CEDARS-SINAI): they were read again and
kept. Measured: 20 filings change (16 employers, 4 addresses), no donor joined or split.

## Joins that rested on a rare name (2026-12-18)

The four-reviewer review found reviewed `merge_keys` rows that joined one name filed from two places sharing no street,
ZIP or employer, on the rarity of the name and one place ending as the other began. 99 such rows were read again
against the filings, the FEC record of the same people's gifts to other committees, and professional or official
pages. Proof, kept with its reason and link (45): the same gift reported under both addresses, by the conduit at one
and the receiving committee at the other with an earmark memo; the same company filed at both places; a specific
job at both (ART ADVISOR, GROUP FITNESS INSTRUCTOR); one recurring gift that continues from one place to the other;
an NPI or firm page that ties the person to both. Not proof, so the row is `proposed` again and the two places stand
as two donors until proof comes (54): the name and the timing alone, a common job (LAWYER, PHYSICIAN), a same-day
same-amount gift with no earmark memo (BARZA, REINES), a page that ties only one side, two places filing at the same
time. Measured: 50 donor keys split, 625 filings and $1,116,471 take a second key; nothing joins. The 54 rows wait in
`identity_proposals.csv` as `proposed_merge`.

## What was taken from refactor-cleanup (2026-12-19)

Another session's branch `refactor-cleanup` (13 commits on a2ced9c) was read by five engineers and judged by the reviewer.
Taken: its simpler code for cleaning and matching, ported without the parts that break the rules of this project
(local `cache()` wrappers, nested one-liners, `@cache` on the log set-up, the quality gates as one generator). The
output stays byte-identical and `clean.py` takes 33 s instead of 74 s. With it come the check that a middle name
does not join through a third form (MARC I, MARC, MARC L; the two FELGOISE rows join them by review), `changes.py`
reading every pair of a split, and tests for the loader's empty values, the Nominatim house check and the source
link of a `merge_keys` row. Not taken: the employer types (`employer_decisions.csv`, 92% unknown, the type following
whichever register matched), schema v1.4, the `companies` view and 26 MB of research files; the separations of
SELATI and RADIN, which the filings show to be one man each (same firm, title and committee; both names a dentist at
one house). Taken as rows: STERN, L apart from STERN, LYA (an initial at her house can be another person) and
SASSOON, LILY in New York apart from San Francisco (one street in two states). A rule that a street proves only
within one state was measured and left out: it also split NANCY EPSTEIN and SHERI FISCH, whose filings carry a
wrong state. Its research led to two reviews: four readers read all 9,895 employer names, and 36 texts that name no
employer (a job, a status, the filer's own name, a refusal) became rows of `occupations.csv`, so 9,895 employers
become 9,859; one reader checked 213 offices, and 25 that read as homes or loose mailboxes are no longer published,
while BMO CAPITAL MARKETS, WILLIAMS AND CONNOLLY and PRINCE CHEMICAL take the office their own record gives.
Measured against main: 5 filings take a new key (STERN, SASSOON), 50 lose a company that was no company, nothing joins.

## An office is the one of the gift's time (2026-12-19)

The owner: a firm that has closed since still had its office when the gift was made, so its office is shown. Of the
25 offices withheld on 2026-12-19, LUMINA INVESTMENT ADVISORS was withheld only because it moved in 2024 and
dissolved in December 2024; its 21 filings run from 2022-03 to 2024-03, when Suite 310 at 20900 NE 30th Ave,
Aventura, was its office (Florida register: https://search.sunbiz.org/Inquiry/CorporationSearch/SearchResultDetail?aggregateId=flal-l12000048583-65b0f139-e462-4717-9ec5-dab626487b80&directionType=CurrentList&inquirytype=EntityName&listNameOrder=LUMINAINTERNATIONAL+P070001316630&searchNameOrder=LUMINAINVESTMENTADVISORS+L120000485830).
It is published again. Two others stay withheld for another reason: CB COMMERCIAL became CBRE in 1998, so it had no
office when its five filings of 2023 and 2024 were made, and RSS CAPITAL (dissolved 2025) gives a house on a
residential street.

## Code, a model or the Census for one house under two spellings (2026-12-19)

The owner asked whether a model or the postal service could replace the address code. Measured on 175 pairs of one
donor's two spellings at one number (140 the code joins, 35 it keeps apart: same number in one ZIP, and the 23
`two_streets` pairs of `address_review.csv`), against the Census geocoder: the Census matched both sides of 146
pairs and none of 29 (PO boxes, a typo, a house number filed alone). On the 146 the code agreed 134 times, and 3
more of its joins the Census wrote with another spelling at the same point (SAINT JAMES and ST JAMES, BLUE BIRD and
BLUEBIRD, 148A and 148 A): 137 of 146. A model reading the text alone agreed 129 times, was unsure 9 times and joined
5 pairs the Census places apart. So neither can replace the code: the Census leaves one pair in six unread and writes
one street two ways, and the model is less right than the code. The Census found one wrong reviewed row: 40 COVE RD
was written as 40 COVE WOODS RD (COOPER, VICKI, Oyster Bay), but the Census finds both roads, 680 m apart; the row
went and the filing stays as filed. It also places 7 of the `two_streets` pairs at one point (a ZIP slip), which a
reader can now confirm row by row. The USPS address API needs a token that expires every eight hours, so it was not
tried; it would read PO boxes and slips the Census misses.

## A random sample of 300 joined donors (2026-12-19)

The owner: the most important thing is that no two people are joined. Of 19,719 individual donors, 2,185 are joined
from more than one filed name or ZIP, the ones a wrong join can hide in; 300 of them were drawn at random (seed
20261219). Each half of 150 was read by two readers who did not see each other's answers, against the filings, the
FEC record of the same people's gifts to other committees and professional pages, and a disagreement went to the reviewer.
Both readers found 299 of the 300 to be one person each. The one doubt was the same for both: TUCHIN, MICHAEL,
$10,000 to UDP on 2023-01-24 from Hackman Capital's address, joined to the KTBS Law attorney by a `merge_keys` row
whose evidence (his office street) is not on this filing, and cleared of its employer and address as a slip of
UDP. the reviewer read the FEC record: the same name files with Hackman Capital at three other committees in 2021, never
with KTBS, so the slip is not shown and neither is the person. The join, the filing correction and the address row
went; the filing is held as filed (a `hold` row), so it counts toward nobody: 85 held filings under 22 keys.
What the sample says: no wrong join was found in 300 drawn at random from the 2,185 joined donors, one join out of
300 rested on evidence that did not prove it. That bounds the rate of wrong joins in that group at about one in 100
at most (95% confidence), not zero; the 17,534 donors filed under one name in one ZIP carry no join to check.

## Every joined donor of $50,000 or more (2026-12-19)

The owner asked to focus on the donors of $50,000 and more: 1,096 keys, $312.2M (978 people, 84 organizations, 34
committees). Of the 978 people, 434 ($120.6M) are joined from more than one filed name or ZIP; all 434 were read, each
by two readers who did not see each other's answers, against the filings, the FEC record and the reviewed rows'
evidence, and the doubts went to the reviewer. No donor joins two people. One reader was unsure of FAIN, RICHARD's three
Boone filings ($4,300): the reviewer found AIPAC's record of a $1,000 gift from Boone earmarked for Carlos Gimenez, which
that committee reports the same day from the Miami Royal Caribbean executive, so the join holds. HOROWITZ, DAVID's
two houses are tied the same way and now have their own row. Six reviewed joins held but their written evidence was
wrong or empty (GRANADER, MARTUS, HERTOG, MESSER, VICKAR, RUBIN, MARK): each now says what the FEC shows. MARTUS,
JAY's two Alexandria filings ($1,500) rest on the name and a timeline only, so that row is proposed again and they
stand apart. The network-name filings follow one rule (the project rules, "Decisions worth knowing"), checked on the
receiving committees' own records: LA VALLEY to COMANOR and DE TOLEDO, SEATTLE held. Of the 15 open pairs of $50,000 or
more, WEILHEIMER, MICHAEL joins (one Eaton Vance portfolio manager files from Newton 02459, Boston and Mashpee, and the
new Newton filer appears in 02459 the month Mashpee stops), HELLER, JONATHAN and HELLER, JON get a `separate` row (two
homes, two jobs in the same months), and ASHKENAZIE, JACK stays apart: one employer filed word for word in two states
is the only tie, which the reviewer called the weakest, and the owner's first rule is that no wrong join is made. Measured:
WEILHEIMER joins (44 filings, $53,284), MARTUS's Alexandria filings split (2), nothing else changes.

## Conversions that change nothing (2026-12-19)

The owner asked that no value be converted and turned back, or converted to what it already is. Removed: the hold
rows of an earlier `identity_rules.csv` written to a temporary file and read again (`fec/changes.py`), copies of a
geocode cache entry put back in the same place, a column chosen and then dropped (`make_address_keys`), and casts to
the type a value already had. Each was checked on the whole file: the output, the reports and the caches are the same
byte for byte. Kept after a trial: `.astype("str")` in `mark_foreign` (without it `clean.py` stops on a missing
value), and `.astype(object)` in `apply_address_rules`, which protects a file where no filing has a unit.

## 27 employer names that name no company (2026-12-19)

The owner asked whether every name in `employers` is a company. 3,934 of the 9,862 names were read (the rest carry a
company word, a legal form or a reviewed row): 16 read as a person, 10 as no clear employer, one as a title and a company. The filings of
all 27 were read. Eight got a row: ARIE VROWN is a slip of ARIE CROWN (the school in Skokie), MANASSEH GILL, OPEN,
MASS and LOUISIANA are cut short (the last three for their one donor only, `anchor_sub_id`), PAYUM RYAN BANAFSHE is the
attorney's own firm, PRESIDENT HSO US is a title before HSO, and SMTD - SELF a company and a status. NUNYA (none of your
business) names nothing. The other 18 stay as filed: a donor who names a person works for that person or their practice,
and nothing proves what DOG, DEM, GUARD, MY GOODS, PRO ISRAEL or RACHELLE REINSTEIN should read. An `anchor_sub_id` row does not
move an office, so the three offices took the full name in `employer_locations.csv`. Measured: 46 filings take another
employer, no donor key changes.

## City and state of leadership, as before (2026-12-19)

The two roster files held a place for each person; the merge into one file on 2026-12-16 (branch 21) dropped it. The
owner asked for the same data back: `leadership.csv` and the `leadership` table have `city` and `state_code` again, taken
for every person from the old files (`250a853^`), nothing looked up. The old street addresses stay out: for at least 66 of
the 165 people rows of the two files the street came from the person's own filings and is no office on file, so most
likely a home, beside a name and a photograph. The table stays without a link to donors.

## The kind of employer, from the earlier review (2026-12-19)

`data/reference/employer_types.csv` holds the employer names of `refactor-cleanup` (`employer_decisions.csv`) whose source
was opened again and shows the name: 519 of the 829 with a link. 310 were left out: a page that refused or timed out, a PDF
or a data file too large to read this way, and 23 pages where the exact name was not found. `other` means the source
supports the organization but its legal form was not settled. The check says the name is on the page, not that a donor
works there.

The 500 names with the most money that were still without a source were then read: every link the earlier review
kept for them was opened again (1,180 links). 334 have a source now ($106.0M of the $134.8M those 500 hold): 237 pages show the name and the office
address on file, 75 show the name and fit where the donors live or work, and 22 rest on a web search whose page was not opened (`reason` says which).
166 stay out: the page refused to open (Harvard, McDermott: well known, not verified here), or the only record is of a company of the same name
elsewhere (HOUSING INC in Pennsylvania, filed by a developer in Los Angeles). The file holds 853 names.

The file is internal (the owner, 2026-12-19): no code reads it and the database does not change.

## Five reviewers read the work (2026-12-19)

The owner asked for reviewers in his place. Five reviewers, none seeing another's answer, read the code, the occupation
texts, the 166 employers still without a source, and a sample of `employer_types.csv`. Each finding was checked again
before it was applied. None of the code faults below touched today's data.

| Fault | What holds now |
| --- | --- |
| Filings with no name in one ZIP became one donor | a quality gate: every filing has a last name (branch 28 had left the gate to the owner; the join breaks his first rule) |
| A reviewed row was written over a filing the FEC had amended, without a word | `pull.py` warns for each rule row whose filing changed its text: read it again |
| `changes.py` asked for a row for every donor whose filings were all re-issued (83 on a trial) | a new place is also compared with the donor's earlier filings |
| Two filings with no `transaction_id` were read as one re-issued | an empty one matches nothing |
| A pull killed while writing left a half row later pulls kept | `pull.py` stops and says which row to delete |
| An API error threw away the answers of the batches before it | `categorize.py` writes each batch as it comes |
| An empty `sub_id`, or a Census match with no point, crashed | the gate names it; the point is left empty |

Nine pairs (PAUL and PAULA, ERIC and ERICA) are rows of `different_first_names`: one letter apart, two people. No donor
held both. Two conversions that changed nothing went. Left to the owner: an address can take the point of another street
with its number, state and ZIP (45 RIVER CAMP RD, Bozeman at 45 RIVER RD, 7 filings; 70 MANNETTO HILL RD; 6205 TUCKER LNDG),
and a date typed in the year 22 is read as a date.

Occupations: ACMIO is MEDICAL / HEALTHCARE, REMD REAL ESTATE; BIS is BUSINESS on one filing and RD is cleared from the
employer box of one that says RETIRED. PM and NON stay with no category. Eight filings change, no donor key does.

Employers: 101 of the 166 came back with a source, 81 were kept (the page opened, and it fits the filer); one that only
a search showed, that names two organizations, or that only a doubtful office ties to the filer was not. The audit read 80 rows: one wrong
(BED BATH AND BEYOND pointed at the company that bought the name), one unclear (JFS, taken out). The file holds 933 names.
The offices of LPC REAL ESTATE CORP, HERCULES and KLINE PROPERTIES in `employer_locations.csv` look like a namesake's and wait for a check.

## Three offices and four map points (2026-12-19)

Three offices marked `verified` belonged to another company of the same name. LPC REAL ESTATE CORP is the Libitzky
companies' in Emeryville (1475 Powell St, the address of 13 of their entities in the California register), not Lincoln Property in Dallas.
KLINE PROPERTIES is at 2417 Leon St, Austin (Texas Department of Licensing and Regulation), not Indianapolis. HERCULES is cut short for
HERCULES REAL ESTATE SERVICES INC: the one filer also files RST DEVELOPMENT LLC, its sister company in Virginia Beach.

Every point the Census gave on a street that reads otherwise was read. Four were on another street: their point was
taken out of `geocode_cache.json` and looked up again. 70 MANNETTO HILL RD has its own point now; 45 RIVER CAMP RD (7 filings), 40 W 7TH ST
(2) and 6205 TUCKER LNDG (1) have none and wait in `address_review.csv`: no point is better than a wrong one. The rest
are one street written two ways (a direction, a type, a slip). The check itself (number, state, ZIP) is as it was.

The three left without a point were read again the same day (the owner asked the reviewer; the street data was checked again).
6205 TUCKER LNDG is right and so was its Census point: TUCKER LN and Tucker Landing are one road (OpenStreetMap way 379458473), so the
point came back; taking it out was a mistake. 45 RIVER CAMP RD is right: the road (way 1378158028) is in Four Corners, which is why a
search in Bozeman missed it. It takes the middle of that road of about 100 m, `manual_verified`. 40 W 7TH ST is a slip, Manhattan has no
West 7th Street, but nothing says for which street: a `left_as_filed` row, no point. The block of its ZIP+4 (10011-6608) at USPS would settle it.

## The next 500 employers by money (2026-12-19)

The 500 names after the first 500 hold $18.9M. Every source the earlier review kept for them was opened again (984 links)
and each name read beside its donors' work and city. 333 have a source now ($12.9M): 169 pages show the name and the office on
file in a state the donors file from, 132 the name and a fit with their work or place, 20 are well known (Wikipedia), 12 come from a search (five of those pages did not open or show the name; `reason` says which). An office on file was no longer proof alone: three were a namesake's.
167 stay out: no page opened, a registry of another state for a common name (MILLENNIUM, AXIOM, KCM LLC), or a page that names
something else (PWC is only a speakers' club there, so its source is its own article). The file holds 1,267 names, 77.2% of the money filed with an employer (71.4% before).

## A quick pull, and a full one when it is needed (2026-12-19)

The owner asked why a pull reads 796 pages when nothing is newer than the last date saved. A pull now stops at the first page that ends
before that date, and reads the whole of that day again. The last date alone misses two things: a filing added late with an older date, or a
pull cut half way (the counts differ, and the log asks for `--full`), and filings re-issued under new sub_ids with the count unchanged (14,752
AIPAC filings on 2026-11-14): only `--full` sees those, so it stays, for once a month and after an amended report. A
quick pull drops nothing. If it appends the new copy of a filing whose old one is still saved, the gate "transaction_id is unique within a committee" stops `clean.py` and says to run `pull.py --full`.

## Six faults five engineers found, fixed at the root (2026-12-19)

Five engineers read the code of 2c3b4d8 for logic, repetition, complexity, names and the flow of the data. Six
faults were fixed; the cleaned file stays byte-identical:

- Matching read a man's and a woman's name one or two letters apart as one first name at one house (FRANCIS and
  FRANCES, LOUIS and LOUISE, DANIEL and DANIELLE), and a donor with a `donor_name` row never showed another first
  name again, so a spouse filing later at the house would have joined unseen. 30 such pairs are now rows of
  `different_first_names`, and `name_forms.csv` lists a reviewed donor too, marked `reviewed`. Three donors the pairs
  split are one person each by their filings and have a `merge_keys` row: GROSSMAN, GABRIEL (GABRIELE and GABRIELLE
  inside one monthly $500 series at one house), DUCKER, JESSE and KLEIN, JESSE (JESSIE once, same house, same firm
  and job).
- `changes.py` counted a donor's new place as reviewed when any `merge_keys` row named any filing of theirs (777
  donors, 12,371 filings); now only a row naming a filing at that new place does.
- `changes.py` compared a file that had lost its map points and said "No change."; it now checks its columns first.
- Ten rows of `occupations.csv` named a text no filed box keeps once tidied (C.E.O., DR., EMPLOYED, a missing value):
  eight repeated a reachable row, two were missing values, and V.P. and JA. become V.P and JA. `rules.py` now refuses
  such a row, and the line references to that file were moved with it.
- The gate on `transaction_id` read it across all committees; the FEC makes it unique within one. It now reads it by
  committee and names `pull.py --full`, which takes a re-issued filing's place.
- A ZIP with a letter (a Canadian postal code) became a five-digit number and counted as proof; it now gives no ZIP.

## A man's and a woman's form of a name are two people (2026-12-19)

The owner: GROSSMAN, GABRIEL beside GABRIELE and GABRIELLE as one person is not logical. A man's and a woman's form
of a first name (the pairs of `different_first_names`) are two people unless a record proves one; a monthly series at
one house or one firm is no such record. The three `merge_keys` rows of the six fixes went, and so did the three
`donor_name` rows that read the forms as slips; `separate` rows keep GABRIEL, GABRIELE and GABRIELLE GROSSMAN apart,
and JESSE and JESSIE DUCKER, and JESSE and JESSIE KLEIN. Measured: 4 filings ($2,800) take a key of their own.

## Same output, plainer code (2026-12-19)

The repetition, structure, complexity and names the five engineers found, cleaned without changing one byte of
the cleaned files, the reports or the loaded database (each step run on the whole file with main's key cache, then
`changes.py --base main`: "No change."; `changes.csv` against five older commits of main, with joins, splits and
renames, equal to main's `changes.py`; the database dumped after both loads, equal but for the load time).

- One reader of the hold rows (`keys.find_held_keys`, `keys.find_held_filings`): `geocode.py`, `changes.py` and the
  loader no longer build the whole identity rules, and only `clean.py` logs the proposals it skips.
- Imports run one way: the gates are `fec/gates.py`, the five rule paths `paths.RULE_FILE_PATHS`, the geocode cache
  as `clean.py` reads it `fec/map_points.py`.
- No key is joined with "|" and split again inside one step, except the geocode cache key, which is how the cache
  stores an address (`common.split_address_key` beside `join_address_key`). `changes.py` groups each side by donor
  once. The rule files' columns are tuples.
- Names: `read_env_file`, `read_name_parts`, `get_employer_key`, `get_employer_spelling`, "donor rows", abroad not
  foreign, `check_` for every stop on a fault, `display_case.get_display_case`; the columns written to files and the
  SQL schema keep their names.
- Left for the owner: the two lists of name endings, the "filed most" tie-break written four ways, the two slip
  thresholds, the organization key without `&`, and the UnionFind root that names a new group's key (changing it
  renames new keys). Lines in `fec/`: 5,218 before, 5,316 after (the rule columns as tuples take 50).

## A first name joins only by a reviewed row (2026-12-19)

The owner: joining two first names because they are a letter or two apart is not logical (ERIC and ERICA, JESSE and
JESSIE). Matching now joins two first names only when they are equal or a `nicknames` or `first_name_spellings` row
links them; the letter distance, the shared start and the list `different_first_names` that guarded them went.
Measured on the whole file: 88 donors (1,872 filings, $3.63M) rested on the guess alone. Each was read against its
filings to every committee at the FEC; 81 are one person and joined again by a `merge_keys` row with its link (most by
a receiving committee that reports the rare form's gift under the common form, the same day and amount: TARRAF, ANDRA
is ANDRE at Jim Costa's committee). 7 stay apart under a `separate` row: FUTROVSKY MARK and MARC (a retired attorney and
a real estate developer), BERENSON JANNA and JENNA, FRIEDMAN SAMANTHA and SAMANTA (two employers in the same weeks),
ANSTEY JOSE at 19 Roosevelt Rd (a second JOSE ANSTEY files in the ZIP; JOSEY stays JOSEPH by the Cuellar earmark),
BOHRER JAN and JANET, HAYM JOSE and JOSEPH, GITTLER GREG and GREGG. 34 filings ($34,450) take a key of their own.

## A surname joins only by a reviewed row (2026-12-20)

The owner asked what else is not logical after the first names. The same guess read surnames: two surnames at most
two letters apart, with the same first name, joined on a street, or a ZIP and an employer (`_find_surname_pairs`).
It went, with its constants. Measured on the whole file: 110 donors (2,296 filings, $7.68M) rested on it alone. Each
was read against its filings to every committee at the FEC, one query at a time: 108 are one person and join again
by a `merge_keys` row with its link (about half by a receiving committee that reports the rare spelling's gift under
the common one, the same day and amount: ADER and ADLER, HOWARD at Jeffries for Congress; LEVY and LEVI, MIA at Friends
of Lucy McBath). 2 stay apart under a `separate` row: MCFERRAN and MCFERREN, MICHAEL (retired and a managing member
of Amatus, filing in the same weeks of 2024) and ZLETA and ZLETAH, SAL (work that changes within weeks at one house,
and a SALIM there too). One filing, HELLLER, GAYLE of 2024-03-02 ($1,000), is held: Friends of Maria reports it under
the joint name HELLER, GAYLE DAVID, like the household's other held filings (86 held filings now). The compound-surname
phase and the reversed-name phase were read the same day: see the next section.

## The last guesses in matching, and the status slips (2026-12-20)

A read of the whole code for what is still a guess (three readers, 2026-12-20) found four in matching and one in
the work boxes; each went:

- The name-format phase joined two profiles whose names hold the same words (BARRY, HOLLANDER beside HOLLANDER,
  BARRY; EVAN ROSEN, ER). It went. The compound-surname phase compared the surname and the first name as one bag of
  words (KOFFMAN, MARTIN beside MARTIN KOFFMAN, MK); it now compares surnames only, for one first name, at one street
  (a hyphen still reads as a space: HILL-SKURA is HILL SKURA). Measured: 27 donors ($763K) rested on the two; each was
  read against its FEC filings. 26 join again by a `merge_keys` row (most at one house with one work; a conduit's batch
  of 2024-02-01 at Rosen for Nevada swapped first and last names for seven of them; KOFFMAN by a receiving committee's
  record). MARCO, CORNELIA stays apart from the one CORNELIA, MARCO filing (a property manager, where she files as a
  therapist, and another Marco lives there).
- Two middle names one letter apart (GLASSEE, GLASSER) no longer pass the middle-name guard: they are two names until
  a row says otherwise. WESLEY, EILEEN is one person by her row.
- Employer proof compared companies without their legal form and THE (COMPASS INC as COMPASS); it now compares the
  employer as filed and tidied, so a legal-form pair is proof only after a `spelling` row. No donor changed.
- `read_status_word` read a status through a letter distance or a prefix of SELFEMPLOYED (REWIRED, SEPT EMPLOYED). It
  now reads a status only as its own letters (SELF EMPLOYED, (RETIRED)); the 31 slipped texts the data holds are rows
  of `occupations.csv` that give today's reading, so no filing changed. A new slip lands in `new_occupations.csv`.

## Structure: the loader loads no cleaning code, and three small fixes (2026-12-20)

Found by the read of the whole code, each measured as no change to any output file:

- `fec/rules.py` imported the cleaning modules to build `Rules`, so the loader, `geocode.py`, `changes.py` and
  `categorize.py` loaded the whole cleaning code. `Rules` and `read_rules` moved to `fec/clean/pipeline.py`, and the
  check that an occupation row names a text a box keeps moved into `work.build_occupations`. `rules.py` now imports
  only `common` and `paths`; the loader loads `fec.match.keys` and nothing of `fec.clean`.
- `pull.py` wrote `replaced_filings.csv` before it rewrote the raw file, so a run stopped between the two and run again
  wrote the same rows twice. The log is now written after the raw file.
- The work status each filing states (`retired`, `not_employed`, `self_employed`) was a word map inside `work.py`; it is
  the `means` column of `status_words` in `words.csv`.
- A regex dropped digits from a job text (ATTORNEY377281168686005, CEO 41). It went: the 9 such texts are rows of
  `occupations.csv` that give the same job, and `tidy_box_text` treats both boxes alike.

## The city and the place in the street lines, by reviewed rows (2026-12-20)

- The city was read through its ZIP by a slip, by initials or by a shortening (MPLS, PBG, STAMFOTD), always to one
  of the USPS cities of the filed ZIP. It is now read so only when its letters are that city's (SAINT LOUIS, ST.
  LOUIS) or a row of `city_spellings` in `words.csv` writes it: the 81 spellings the data holds are rows, with the ZIPs
  they were filed at. EDINA at ZIP 55340 is MEDINA by its row: the map lookup finds 4765 Willow Dr in Medina, beside
  the donor's other house in Orono. A new spelling stays as filed until a row is written.
- A street line was cleared, or the tail of the first line cut, when it looked like the start or end of the place
  (TEAN NJ, BERL, 1414 NE 176 STREET NORTH MIAMI BEA): the FEC street box is cut at its length and the city runs into
  it. A line is now cleared in code only when it is the filed city or state word for word; the 71 cut places the data
  holds are `fix` rows of `address_rules.csv` (a `fix` row no longer has to write a street it does not change). Two
  lines stay as filed: OAKS at 127 La Fortuna, Newbury Park (no Thousand Oaks cut ends in OAKS), and # PO605 at 1051
  Port Washington Blvd (it may be a post office box). Three older rows written against the cut street moved into the
  new rows. Measured: no other cell of the cleaned file changed.

## One point per address, and the middle initial in a shown name (2026-12-20)

- The loader chose the map point of an address that the filings and the offices gave differently: it sorted the rows
  with a point first and kept the first. 992 addresses are both a filing's and an office's, and 103 office addresses
  had two points from `employer_locations.csv` (two companies in one building, median 57 m apart, at most 1 km).
  `geocode.py` now writes one point per address, unit included, into both cleaned files: the filings' point where a
  filing shares the address (what the loader kept), else the reference point when every office there gives the same
  one, else the map cache's point, else none (67 addresses, logged); a filing with no point at an office address takes
  the office's. The loader only checks that each address has one point and stops otherwise. Measured on the database:
  67 addresses lose a point and 9 take the cache's; every other address is unchanged.
- The shown first name took the spelling with the most letters within one name, so a middle initial filed once won
  (BARRY A once beside BARRY 7 times). A one-letter initial no longer makes a spelling fuller: between spellings with
  the same words the one filed most shows; a fuller word still wins as before (PAMELA KAUFMAN). 77 donors changed their
  shown name, all by dropping or choosing an initial (ROBINSON, AJ: AJ filed more than A J); no key changed.

## The open pairs read by two teams (2026-12-20)

The owner asked for two independent readings of the 169 pairs of `identity_proposals.csv` and the 20 unreviewed names
of `name_forms.csv`: five readers and two that tried to break their verdicts, and a second team on the same files. The
two sides gave the same verdict on 166 of the 189. Every joined pair was then opened again at its source.

- 15 pairs are joined (213 filings of $760,590 in all, 47 took another key), each a `merge_keys` row with its proof: FERENC, DAHAN,
  REINES, SINENSKY, BENAUDIS, SLADKUS, BARZA, WINER and SHARAF were proposed rows; KLEIN (DANIEL, San Jose), GOLDMAN
  (STUART), ROBERTS (BENJAMIN), COLLINS (HANNAH), SILVER (MARK) and JACOBS (BILLY, WILLIAM) are new rows. Three of them
  (BENAUDIS, COLLINS, SHARAF) were found by the second team alone.
- New kind of proof: AIPAC's Schedule B names the donor of each gift it passes on ("EARMARK OF <name>"). With the
  receiving committee's record it can show one gift under two addresses (REINES, BARZA).
- Its limit: a committee may print the address it already holds for a name, so one gift under two addresses can be
  the committee's own guess. COHEN (JEAN), SHOUHED, BLANK, SCHEINMAN, LABOVITZ and KAPLAN (ALAN) rest on such a gift and
  little else; they stay apart.
- MILLER (DAVID) and COHEN (DAVID) are two people each, as their `separate` rows already said. No shown name of the 20
  was found wrong.
- KRAFT, DANIEL: see "KRAFT and AFARI" below.

## Simpler steps (2026-12-20)

The owner asked for plainer code in the order it runs, shorter names, no needless protection, and the description of
each function above it. Four readers (reuse, simplification, speed, place) read the whole package; every output file,
every report and every database table but the load time is the same as before, on all 228,100 filings.

- Each thing sits in the file of its stage: `clean/reports.py` (the reports, out of `pipeline.py` and `proof.py`),
  `clean/offices.py` (out of `work.py`), the filing corrections in `work.py` (out of `rules.py`), the cache key and the
  distances in `map_points.py` (out of `common.py`). Functions stand in the order the run calls them.
- Descriptions are one comment of at most ten words above each function, the owner's choice in place of PEP 257.
- Protections removed, each serving no case in the data or repeating another: the chain of company names (no row leads
  to another; a chain stops as two names for one spelling), the reviewed company name of a committee, a surname read
  from a name with an empty box, the second reading of the rule files in the loader, its check of table owners
  (PostgreSQL refuses to drop another's table). A rule naming a filing that is not in the raw file now stops
  `clean.py` before it cleans, not after. Kept: the checks of hand-written rows, of the network and of a cut file.
- Speed, measured on one machine: `clean.py` 105 to 46 seconds, `geocode.py --cache-only` 59 to 10. The ZIP table is
  indexed once, a text is read once (`@cache`), and whole addresses are joined by column, not by row.
- A hold group's name is written by `clean.py` (`name_hold_groups`; the owner, 2026-12-20): the name of its latest
  filing, the choice the loader made until then. 19 filings of 4 groups changed their name cells (MEYERS, MORRIS,
  HELLER, HABER); every database table is the same. "Every donor is shown under one name" is now a quality gate, so the
  loader reads no rule file. The display capitals are the one thing left to the database stage.
- Parameters (2026-12-20): of 655 none was unused; those a function can work out itself went (the address key is a column
  of the frame in `geocode.py`, a lookup takes the key and not its four parts, the pass by donor needs no mark of the
  filings at home, whose ZIP says it). The reports of `clean.py` are now written by a test on the sample.

## The second reader's review of the joins (2026-12-20)

- The row of DAHAN, OMRI named the wrong committee: the $1,500 gift went to C00446815, not C00557652. Corrected; the
  other filings cited in the 15 rows of the day were read again against the records and match.
- Two proposed rows can name one pair of donors (KRAFT, WENDY; NUNLEY, DANYA). `identity_proposals.csv` lists a
  pair once, with the evidence and the source of every row.
- A street is proof with no state in common: three candidate pairs rest on it. EPSTEIN, NANCY (NJ, FL; also one employer)
  and FISCH, SHERI (NY, VT) are one person with a slip in the state or ZIP, SASSOON, LILY (NY, CA) is kept apart.
  Asking for a state in common would split the first two, so the rule stays.
- A reviewed `merge_keys` row may join two middle names; code alone may not. Four donors have such a pair (FELGOISE,
  DENNIS, NEWMAN, WESLEY), each a slip or a reordered name a person read. Left so on purpose.
- Open for the owner: of 1,093 reviewed joins whose filings both enter matching, 685 join sides that share no street,
  ZIP5 or employer in one state. By their wording, about 124 cite one gift under both addresses and 177 a page outside
  the FEC; the other 384 cite an employer, a move or a rare name, and some (SCHNEIDER, RHODA; AFARI, AZADEH) do not meet
  the standard of today's review. Not one of them is shown to be wrong.

## An outside reading of the code (2026-12-20)

- An interrupted `pull.py --full` was cut at each of its five writes and run again: the rule files, the key cache and
  the raw file end the same every time, because the new filings are saved before any row is moved to them. Only the
  record `replaced_filings.csv` could be lost; it is now written before the raw file, each filing once.
- Matching costs 8 seconds of `clean.py`: 22,292 profiles, 4,465 candidate pairs, at most 11 profiles under one name
  (COHEN, DAVID). Pairs are made within one name, so more filings of the same donors add none. Nothing to change.
- The quick pull misses an old filing the FEC replaces without changing the count. Known; `--full` finds it.
- `docs/code_map.md` lists the working columns, who writes and who reads each.
- Two reviewed rules of one donor that differ stop the run (`common.map_rules_to_donors`): until now a second
  `donor_name` row or previous employer took the place of the first without a word once two donors were joined. Today
  213 and 350 rows hold no such pair. The three places that gave a donor its rule's value share this one function.
- What the choice of a shown name serves, measured on 19,804 donors: 18,738 file one spelling. The surname root decides
  7 names, folding abbreviated groups 9, the root's recursion none (removed). Showing the spelling filed most, short
  forms counted for the full name, in place of the groups and the fuller form, would change 25 names.
- Those 16 names are reviewed `donor_name` rows now (the owner, 2026-12-20: by hand is better), and the code that
  found them is gone (the surname root, the folding of abbreviated groups, the fuller form filed often; 46 lines). No
  shown name changed. A new donor of the kind shows the form filed most until a row says otherwise.

## work.py, addresses.py and common.py, plainer (2026-12-20)

Each function was changed alone and kept only when every result stayed the same on all 228,100 filings: the five address
columns, the donor keys, the groups without the key cache, the map points, the offices and the reports.

- The order of the rows still decided one name (BEGOUN: HANNA-ESTHER and HANNA ESTHER, filed once each): a tie kept the
  first filed, against the rule "the longer, then the first in alphabetical order". It follows the rule now; that name
  is the one difference, and the whole file read backwards gives the same output.
- What each special condition of `addresses.py` serves, by switching it off on the 25,453 distinct filed addresses: 25 of
  26 serve between 1 and 195 of them. The ones serving one or two (HIGHWAY 101, C/O, BOX 137, a unit before the number)
  are ordinary ways to write a US address, so a new filing can need them: kept. One served none and went: a ZIP city
  read as the initials of another.
- `common.py`: one function opens every file that is written (`_open_atomic`), with the process number in the temporary
  name so two runs cannot share it, and removes it when a write fails. The address columns are written once. Importing
  the module no longer sets up the log or the console; each command's `main` does. The word lists and the states are
  still read at import: nearly every module builds its own lists from them at once.
- Not done: a `files.py`, or a split of `work.py` (no reader asked the code a question they would answer).

## The 685 reviewed joins read again (2026-12-20)

The owner asked for every older join that the code cannot see a fact for to be read by the standard of today, and for
what is weak to stay apart: one person left as two is far better than two people joined. He also said most are right.

- 685 `merge_keys` rows joined two sides sharing no street, ZIP5 or employer in one state. 188 are settled by the
  filings themselves (179 file one specific employer in two states). For the other 497 the FEC's whole record of the name
  was read: 236 show one gift, or one specific employer, at both addresses; seven readers read the rest, and two
  sceptics tried to split the 120 kept without a proof.
- 20 are apart again (226 filings of $303,565; the smaller sides come to about $68,000): CARROLL, DEUTSCH, JAKOBOVITS,
  FREED (SHARON; JEFFREY H), SCHNEIDER (RHODA), ABRAHAMS, KAYNE, GERSHON, HOFFMAN (STEVEN), ADLER, GROSSMAN
  (RICHARD), GOLDBERG (NANCY), TURK, GORDON, KIRSCH, MINAS, HAINES, WEISS (ANDREW), REICH. Nothing proves any of them
  two people; each row is `proposed` with its reason, so `identity_proposals.csv` shows it until a proof comes.
- The kept rows carry what the filings show in place of the older text, which was wrong in some thirty rows (dates,
  "never in the same month", a committee). A join that rests on a rare name and one story says that no filing or page
  names both addresses. Two links to people-search sites, one to a property site and one to a document showing a
  person's number are gone.
- KOUM, JAN stays joined by the owner's own knowledge.
- A split moves the reviewed rows that name a filing of the donor to one side: the previous employer of ADLER, ILENE was
  on the wrong one and names a filing of the right address now. Look for such rows after every split.

## KRAFT and AFARI (2026-12-20)

- KRAFT, DANIEL of Newton and of Foxboro is one man. The `separate` row of 2026-09-24 had read the one Newton filing in
  our own file (not employed); the FEC's record of all committees has Newton as THE KRAFT GROUP, PRESIDENT -
  INTERNATIONAL and as IFP, CEO, the employer and the rank of 1 Patriot Pl. The row became a `merge_keys` row.
- KRAFT, WENDY (Newton, Boston, Foxboro) is one woman: a joint filing with Daniel from Newton, and the same gift as his
  on the same day, he from Newton and she from Foxboro (2016-06-08).
- AFARI, AZADEH rests on proof, not on a rare name: one $250 gift of 2024-05-19 stands at her office and at Lindbrook Dr.
  Her rows say so now. The second reader had asked about it twice; the gift was in the file under AZIE.
- `_settle_zip_by_city` reads the state from the ZIP it chose, in place of cutting both out of one text.

## Plain wording, a short README, nothing unused (2026-12-20)

- A `source` says what was read and when, and whether the owner read it; it names no tool. The rules of the project are
  in `docs/project_rules.md`. The rows, their reasons and their links are the same.
- The README is written for a person who downloads the project: install, database, password, load, quick and full run.
  PostgreSQL 18 is the version the project uses and GitHub checks.
- Looked for what nothing uses: every function, constant, word list and library is used. Gone: one field of `FiledName`
  and two finished review files (`employer_pairs`, `fec_proof`; in the git history). Kept though no code reads it:
  `data/reference/employer_types.csv`, an internal list the owner asked for, and the three review files that rows of
  `data/rules/` cite as their source.
- The reports of the last run are kept in git (the owner, 2026-12-20), so a reader sees what waits for a decision
  without running anything. No command but `categorize.py` reads one back, so an old one can do no harm.

## The progress bar of the pull counts filings (2026-12-20)

- A quick pull reads only the newest pages, but its bar was measured against every page of the period: it stopped at
  7% (55 of 796 pages) on a pull that was complete, and the owner read it as a pull that had failed.
- The bar counts filings now: those saved out of those the FEC lists (a full scan: those read), so a complete pull ends
  at 100% and the time left is the real one. The `[DONE]` line says its counts in words. What is saved did not change.

## Only contributions are cleaned, and each names its campaign (2026-12-23)

**The first half was undone the same day** (last section): every receipt is loaded again. The campaign stays.

The raw file holds every receipt of Schedule A, and until today each one was cleaned, matched and loaded as a gift.
The pull did not keep the fields that say what a receipt is. It now keeps four more: the line of Form 3X, the memo
code, the purpose text (`receipt_type_full`) and the memo text. The 228,100 saved rows were filled from the FEC API on
2026-12-22; every sub_id, transaction_id and amount agreed, and no earlier cell changed.

What a receipt is (`fec/shared/receipts.py`), and what is left out of the cleaned file and the database. The raw file
keeps all of it:

| Kind | How it is known | AIPAC | DMFI | UDP |
| --- | --- | --- | --- | --- |
| Offset or fee | line 15 | 104,638 ($5,626,142.38) | 4 ($51,960.96) | 6 ($139,664.37) |
| Memo entry | memo code X: the FEC does not add it to a total | 3 ($3,600.00) | 1,333 ($1,749,464.18) | |
| Refund | line 16 | 34 (-$97,100.00) | 3 (-$6,000.00) | 2 (-$570,835.47) |
| Other income | line 17, except the gifts below | 3 ($5,658.30) | 15 ($379,485.90) | 35 ($4,895,170.57) |

- Nearly all of line 15 is OFFSET TO PROCESSING FEE: a campaign pays AIPAC back for the fee of the gifts passed on to it.
  It made Bell for Missouri the donor with the most donations; it is the campaign that received the most.
- DMFI reports gifts to its second account on line 17 with the memo NON-CONTRIBUTION ACCOUNT. They stay ($27.4
  million), unless the memo says refund or investment gain.
- Of DMFI's memo entries 1,320 are ActBlue's side of a gift the donor's own row reports. Of the 16 memo entries of
  people, 14 name the person behind a company's or a trust's gift, which its own row reports; two are gifts of shares not yet sold (HOLDSTEIN $5,008.00, KESTON $10,263.68).
- A line the table does not know stops `clean.py`: a person reads what it is.

**The campaign.** "EARMARKED FOR BELL FOR MISSOURI (C00842336)" is read into `earmarked_committee_id`: 114.7 of AIPAC's
125.3 million dollars. The FEC's own `contributor_id` box is not used: where both are filled, 965 rows disagree and
the box holds the slip (C00459245 for C00459255). `earmarked_committees.csv` gives the campaign's name as its newest
gift writes it, not today's name: LIZ CHENEY FOR WYOMING is now THE GREAT TASK. Its candidate comes from the FEC.
Seven gifts write no ID (five name nobody, two MULLIN FOR AMERICA) and stay without a campaign.

Measured: 228,100 filings to 122,024; 19,923 donors, 19,753 of them people (5 fewer: they had memo entries only); no
donor joined or split. RATNER, ALBERT loses the previous employer RMS INVESTMENT GROUP on 7 filings: only his memo
entry named it. Nine rule rows that served only receipts left out are gone.

Left to the owner: eight gifts ($523.22) say JASON MINNICOZZI FOR CONGRESS with the ID of ANDREA SALINAS FOR OREGON
(C00793703); the pipeline follows the ID, and his committee is C00783480.

## `changes.py` is gone (2026-12-23)

The owner took out the comparison with `main`: `changes.py`, its two reports, its tests and its step in GitHub's
`full-run`. Nothing stops a run on a join or split with no reviewed row any more; `clean.py` still warns with the
number of earlier donor keys no longer used. The sections above that name `changes.py` are history.

## `common.py` split by subject (2026-12-23)

`fec/shared/common.py` held six subjects in 385 lines. It is now `runs.py`, `files.py`, `text_tools.py`,
`word_lists.py`, `filing_columns.py` and `committee_list.py`; what reads rule rows went to `rules.py`. Only tests used
`show_names`, so it moved there. The output, key cache and reports are the same bytes. The sections above that name
`common.py` are history.

## Every receipt counts as a contribution (the owner, 2026-12-23)

The owner counts all that is pulled as contributions: all 228,100 receipts are cleaned and loaded, the fees, refunds,
memo entries and other income of the section "Only contributions are cleaned" included. `select_contributions` and
`name_kinds` are gone, and the nine rule rows are back. The raw file keeps the four FEC columns, and
`earmarked_committee_id` and `earmarked_committees` stay.

Measured: against 80728df every earlier column of the cleaned file, the key cache, the offices and the reports are the
same bytes; the campaign is the only addition. 20,451 donors, 19,758 of them people; 110,183 receipts name a campaign.
The amounts are not the committees' gift totals: they hold $12,177,211.19 net of other receipts.

## The cleaned file read for errors (2026-12-23)

Names, addresses, companies and jobs were read against the raw file: rare words against common ones, each donor's
near-alike addresses and companies, the map's rejects, and the FEC's and the Census's own answers. Only proven slips
got a row; each says why.

- Addresses, 70 rules: a house number is corrected only when the donor files the other number too and the Census
  finds that one and not this one (31115 LAFAYETTE ST, 121 filings); a ZIP or town only when the Census places the
  street elsewhere. Both numbers found stays as filed, as before: it may be a move.
- Eight donors were joined only by a wrong ZIP (their home's ZIP on another address). Correcting it would have split
  them, so each has a `merge_keys` row. ROBERT, NEWMAN joins NEWMAN, ROBERT.
- Companies, 55 rows; jobs, 18 rows; names, 4; one work status (SAME beside RETIRED).

Measured: 418 receipts change a name, address, company or job; 1 changes its donor (20,450 donors, 19,757 of them
people); no amount or date changes; 30 receipts gain map points and none loses one.

Open, not proven: GAZ^N, GENNADY (the letter behind ^ is lost, and no other committee has the name); KOOLAU or KOOLANU
LIVING; CSSS or CSMS LLC (the donor files both to other committees too); 12016 N 147TH ST, SCOTTSDALE 86259 (no such
ZIP). ANDMARK MANAGEMENT is right as filed: the donor files ANDMARK nine times elsewhere.

## All the code taken apart (2026-12-23)

The owner asked for every file to be read for what makes no sense, and for the two warnings of `geocode.py` to be settled.

- A quick pull read the newest page first and stopped at the last saved date. A pull cut after its first page left a
  gap that the next one never filled: with 100 of 348 filings saved, the next run added none. It now asks for the
  filings from the last saved date on, oldest first, so it goes on where it stopped; the same test gave back all 348,
  equal to the raw file row for row. The count is one small request of its own.
- `clean.py` wrote the cleaned file before it read the office rows, so a bad office row stopped the run after the old
  file was gone. It checks everything first.
- `clean.py` read the geocode cache for one report column, the distance between two proposed donors: step 2 needed the
  result of step 3. `geocode.py` fills the column now, and nothing before it reads the cache. The 170 distances are the same.
- An office address lost its map point when two companies in one building gave slightly different points (67
  addresses, median 50 m apart), and no office was ever looked up. This changes "One point per address" (2026-12-20):
  the filings' point, else the one reference point, else the map's, else the first reference point. Offices with no
  sure point are sent to the maps like any address. 257 offices gain a point (7,594 of
  8,206 have one), none loses one or moves.
- The Census writes the house numbers of Queens with a hyphen (86-90 PALERMO ST) and the donors do not (8690), so nine
  exact answers were refused. The hyphen is no longer compared.

The addresses for review, 31 on this branch, were read against the donors' filings to every other committee. A house
number filed in two streets was left as filed when the Census finds both, since it may be a move. The other filings
settle that: the usual address is filed before and after the odd one, or in the same days. 17 of the 31 are slips and
are corrected (40 COVE RD again, dropped on 2026-12-19: the couple file it and 40 COVE WOODS RD in the same years to
dozens of committees), nine are right as filed or beyond proof and say so, and five are the Queens addresses. 11855 TURTLE BEACH RD, 10940 WILSHIRE BLVD
and BROOKLYN for LEVY, STEVEN close three cases of the section above. The list is empty.

Every source written on this branch was opened and counted again: the links answer and are narrowed to
the donor's state or town, the filings named read as said, and each count is what the linked page or the raw file shows. Two rows were wrong
and were turned round: 20 ISLAND DR is a slip (BAUM, RACHEL gives 20 ISLAND AVE to another committee on the same day), and
26 ASH ST stays as filed (two committees on one day, before 26 ASH PL is ever filed: it may be a move).

Measured: 68 receipts change address, 7 more only gain a point; no donor, name, company, job, amount or date changes.

## Every step switched off once (2026-12-24)

The owner asked again for the code to be taken apart for what makes no sense or is too complicated. Reading alone does
not show that, so each of 111 small steps of `clean.py` was switched off alone, and all 228,100 receipts were cleaned
again each time. A step that changes nothing went; a step that changes much stayed, however odd it looks.

- Gone, no receipt needed them: six repairs of name punctuation, an ending between two commas, IV and V after a comma, L
  before a vowel, credentials and equal words in the comparison of middle names, a street without its type as proof
  (each filing's own street already has it), FLOOR and BUILDING in a unit's id, the reading of shortened USPS town
  names (the `city_spellings` rows say it), and a donor's company row looked up under the reviewed name too.
- Three branches for six receipts are four `name_fix` rows (YONATY, ORLEY, KROST, MOND, MRS).
- A donor's shown name was chosen by groups, asides and four ranks. It is now the first name filed most, then the middle
  names filed most, in the spelling filed most. 11 donors of 19,757 read otherwise: HILARY SMITH KAPNER is HILARY KAPNER,
  as filed most, and a nickname in brackets is not shown.
- A map point went through four steps and two orders for homes and offices. One rule now: the maps' point, else the first
  point of the company file. This replaces the order of the section above. 764 of 8,206 offices change their point: 5
  gain one, 759 move (median 46 m, most 3.4 km), none loses one. No home moves.
- An OpenStreetMap answer is taken only with the house number asked. The five lists that judged an answer without one
  had placed no filing.
- A blank cell was NaN in one step and `''` in the next, with some 80 conversions. It is `''` everywhere.
- `pull.py` passed the session, the pause and the time limit through every function; one session holds the key now. A
  pull of 1,361 filings with the last 150 taken out gave back all 150, equal cell for cell.
- `words.csv` lost 20 lists (93 rows): 13 that nothing reads now, and 7 that held one word or repeated another list.

Kept, though they look like clutter: short forms of first names (2,981 receipts), HIGHWAY 101 is no unit (300), a care-of
line before a street (234), a lone unit word (145), the numbers and letters that name no employer (270). The guards that
only refuse a join (a JR beside a name with no suffix, one ZIP5 with two first names) stay too, and the ZIP filed as
often or more, which the owner agreed on 2026-12-15.

Measured: 174 receipts change a first name; no donor key, address, company, job, amount or date changes, and every report
of `clean.py` is the same bytes. The old and the new code were each loaded into an empty PostgreSQL 16: apart from those
first names and the office points, all 228,100 receipts and every other table hold the same.

## The progress of a pull says what is true (2026-12-24)

The owner reported that the progress of `pull.py` misleads. Watched on the real FEC, a full scan of 1,361 filings:

- The first time left was 8 seconds for a scan of 56: the first request does not wait its turn, the others wait 4 seconds
  each. The time left is counted from the end of the first page now; it said 40 seconds with 48 to go.
- The bar counted filings read under the word "filings", also when none was new. It says `400 of 1361 read, 0 new`, and
  whether it reads the whole period or from the last saved date on.
- It stood at 100% while one more request asked for a page after the last. That request goes when the last page is
  short and every filing the FEC lists was read; the counts are still compared at the end.
- A warning was written into the bar, and its waiting time left out the time the FEC took to fail. It is written above the
  bar, and counts from the first try.

Measured on copies: 350 filings taken out of the raw file came back, and the count equals the FEC's. What is saved does
not change.

## The proposed pairs checked once more (2026-12-24)

The owner asked for the 75 proposed pairs to be checked logically, against every FEC filing of each name to any committee.

- New proof: the running total AIPAC reports for a donor (`contributor_aggregate_ytd`, filled for direct gifts only).
  For 22 of 22 donors known to be one person at two addresses it goes on from one address to the other to the dollar;
  for 17 of 17 names known to be different people each keeps a total of its own, so AIPAC does not add up by name.
  MINAS, GENIS, NUNLEY and TEIFELD (a `no_shared_proof` pair) are joined on it.
- The total of another committee was not tested that way and proves nothing alone. EPEL is joined on it and the household
  (BETSY at both addresses), though Hickenlooper for Colorado starts a new total at the new address. JEFFER is joined on
  the total of Pro-Israel America PAC and the largest gift to Ted Lieu, given each period from one address or the other;
  that PAC starts a new total later in 2021.
- SHOUHED, SCHEINMAN and LABOVITZ stay apart: one gift under two addresses can be the committee's own guess (see "The open
  pairs read by two teams"). SHOUHED shows it: Pete Aguilar for Congress prints the old address in 2026 with the same
  slip, REAL ESTAE, it printed in 2023. SCHEINMAN keeps two ActBlue accounts, used in turn in the same months.
- Leads for 18 more, not joined: the owner reads them first. A relative at both addresses: KASSOFF, SOKOLOVE, NOVENSTEIN,
  LOEWENTHAL, GOLDSEKER, PANITCH. One person of the name in the state's bar or in the NPI registry, with that job at both:
  HAINES, DEUTSCH, RICKEL, GROSSMAN, KADISH, LACIN, REICH, DOMINIK. The same job or company: RICHTER, KIMMELMAN,
  HOLZ LEWIS. The same $25,000 each spring: CARROLL.

Measured: six donors fewer, 9 filings take another key; no name, address, company, job, amount or date changes.

## The code written one way (2026-12-25)

The owner asked for the whole code to be taken apart again and written one way. Every file was read anew; the same thing
was written in several ways:

- 124 functions, classes and constants that only their own file uses had no `_`, and 4 with a `_` were used by the tests.
  Now the name says it, and `tests/test_names.py` keeps it so. `paths.py` is a list of names and is left out.
- A command stopped in 15 places, in three ways. A step raises now, and `main` catches with `runs.stop_on`. A missing file
  had four texts and has one (`runs.check_file`); a wrong `PG_PORT` or `FEC_RPM` ends in one line, not in a traceback.
- The log had `[START]`, `[1/6]`, leading spaces and three endings. It reads the same for the five commands, and prints a
  path from the project folder.
- Type hints said `tuple` or `dict` beside `tuple[str, str]`; `from __future__ import annotations` stood in six files and
  served one class, which now stands above its first use. The writers of `files.py` took the path first or last.

Measured: the cleaned files, the caches and the reports are the same bytes.

## The whole cleaned file read once more (2026-12-25)

The owner asked for the whole cleaned file to be read again for anything that makes no sense. Every distinct company, job,
name and address was read beside the raw filing and the donor's other filings. Slips are corrected by rows; what is only
likely stays as filed.

- Companies: 243 rows more, one spelling for one company. Two rows the owner had approved were wrong and are
  corrected: WILLIAMS AND CONNOLLY LLC is LLP, SINGLETON AND SCHREIBER is SINGLETON SCHREIBER LLP.
- Jobs: short forms are written out (VP, SVP, MGR, HR) and one job has one spelling. `&` reads AND in the occupation box
  too, as it did for companies; R&D, FP&A and M&A keep their form by a row. A short form that can mean two things
  (CRO, CAO, MC, CSSS) stays. HC, PA, SE, CIO and CMO are written out for single filings whose company or licence says which.
- `JO DOE M.D.` was read as the filer (self-employed) and `JO DOE MD` as a practice. Both are the practice now (2 filings),
  and the pattern for `P.C.` went with it.
- Addresses: a direction glued to a street number (201 W70TH ST) is split in code, 177 filings; the reading that
  compared streets no longer needs to know the form. The rest are 221 rows: units the FEC box cut at 34 characters and the
  donor files whole elsewhere, a unit typed twice, a ZIP, a house number or the end of a street typed as a unit, ZIPs,
  streets filed in part. NYC and MANHATTAN read NEW YORK.
- A house number is now also corrected when the donor files the other number at the same street before and after, or on
  the same days, though the Census finds both (until now only when it found one). Where two donors file the number, the
  row names the filing.
- Rows that wrote the wrong address: 24 RICHMOND D (D is the building, not DR), 212 S ISLAND RD (not DR),
  3349 INDEPENDENCE DR (35209), 172 AVE NE (12519 172ND AVE NE), 8687 MELROSE AVE (STE G320).
- The texts of a cut second line (NEW, PRIM AR, FALS, WIFE, DRFI), open in the archive, are emptied where the same donor
  files the house without them. FALS and OLAC stay where no other filing shows the house.
- Names: 30 slips (MYERE is MYERS, DHAW is SHAW, KADIIS is KADIS), each with the filing of the right name from the
  same house, or a slip no name can be. Six joint names (EDELSON, CAROL STEVEN) are held like the others.
- 22 `nicknames` rows (LARRY for LAURENCE, JAKE for JACOB, AVI for ABRAHAM) and 4 `merge_keys` rows. They join 38 pairs,
  every one at one house, and split none. A first name or initial left out (`J TASHOF` beside `TASHOF`) and a Hebrew
  name beside an English one (MOSHE and MORRIS) have no rule: 39 `proposed` rows, 35 at one house and 4 at one
  employer, join nobody and wait for the owner in `identity_proposals.csv`.
- Campaigns: MENENDEZ FOR CONGRESS named the father; it is the son, ROBERT J. RISCH had no party; two names were
  written wrong by the FEC (GUTHRIE, LALOTA). `earmarked_committees.csv` is only added to, so the four rows stay.

Left as found, for the owner:

- The FEC lists 2,580 refunds of about $1.6M from the three committees to donors; this file holds receipts only.
  SCHLEIFER, HARRIET shows 1,101 gifts of 2023-10-15, $550,500, all refunded the next day.
- `leadership.csv` called Howard Kohr the CEO of AIPAC and Elliot Brandt its president. The owner decided on 2026-12-25:
  Kohr is the former CEO (1996 to 2024) and Brandt the CEO (https://aipac.org/press-release/ceo-elliot-brandt).

Measured: 3,089 receipts change a name, an address, a company or a job; no amount or date. 19,713 individual donors, 38
fewer. 146,023 filings have a map point, 8 more.

## The 39 pairs are one person each (2026-12-25)

The owner read the 39 pairs proposed above (`J TASHOF` beside `TASHOF`, MOSHE beside MORRIS) and decided that each is one
person. The rows are `verified_fec` now and say so in `source`. BERNTON stands in two of them, so 38 people came of it.

Measured: 19,674 individual donors, 39 fewer; none split; no amount or date changes.

## Refunds wait for a second phase (2026-12-25)

A gift a committee gives back is no receipt: the FEC lists it in Schedule B, line 28A, which `pull.py` does not read. So a
donor's total here is what came in, not what stayed. The owner put the refunds off to a second phase; nothing is built.

- Size: 2,580 refunds of about $1.6M from the three committees. SCHLEIFER, HARRIET shows 1,119 gifts, $684,800; 1,101 of
  them, $550,500, went back on 2023-10-16.
- The FEC's columns: `disbursement_amount`, `disbursement_date`, `recipient_name`, `disbursement_description` (the
  campaign of an earmarked gift) and `committee_id`.
- Proposed: a file and a table of refunds of their own, one row per refund with the `donor_key`, and for each donor what
  was given, what was refunded and what is left. `contribution_receipt_amount` does not change.
- Its 858 negative amounts are voided fees but for a few, not these refunds.

## Seventeen findings of another session (2026-12-26)

The owner sent the findings of a second session's review. Each was checked against the code and the whole file. None is an
error in today's data. Five changed the code; the output stays byte for byte the same.

- **The loader reads every filing back** (`check_loaded_filings`, for the count and sum per committee and cycle). A gift
  given to another donor of the same committee passed the old check; so did an address of another donor, and a filing
  without an address, which the view `giving` would drop. Tried on the real database: each stops the load now. All 228,100
  filings read back equal, and the load takes 20 s instead of 18.
- **A street in two states is proof only with one employer.** Three candidate pairs share a street and no state: EPSTEIN,
  NANCY (one employer) and FISCH, SHERI (VT typed for NY) are one person, SASSOON, LILY is kept apart by a row. A slip and
  a namesake look the same, so code does not decide it: FISCH is a `merge_keys` row, and the next such pair is listed as
  `proof_refused`. The rule of 2026-12-20 stayed only because it had no way to keep the first two.
- **A join waits when the FEC renames its filing.** `pull.py --full` moves a rule row to the amended filing and warns; a
  `merge_keys` row whose filing took another name now becomes `proposed` too.
- **An occupation the model gives two categories gets none**, where the last one won.
- **The log counts held keys apart**: 19,646 individual donors and 28 held, where it said 19,674. The database still holds
  the 28 as donors of their own, without a mark (schema v1.3).

Checked and left:

- A quick pull cannot see an old filing re-issued one for one. That is why the README asks for `--full` once a month.
- Two filings with one `transaction_id`: none in 228,100 within a committee and period.
- Memory and speed: `pull.py` peaks at 523 MB for a second, `clean.py` at 602 MB; copying the groups takes 0.02 s of 16 s.
  All reading of company keys, once or twice, is 0.5 s of 43 s under the profiler, and of first words 0.4 s.
- Map points: the 83 addresses with an inexact Census answer were read. Each has the house number and the ZIP asked, and
  the street under another spelling, type or direction. An OpenStreetMap answer without the house number is refused already.
- The address columns stand in `pull.py` and in `filing_columns.py` because one list is the FEC's and the other is ours.
- The comparison with the last version went on 2026-12-23 and `employer_types.csv` is for reading only: both the owner's
  decisions.
