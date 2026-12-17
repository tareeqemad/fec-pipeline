# Delivery checks

This review covers the snapshot on `fix/fec-identity-and-amounts`. Check out the review branch
before following the [setup and offline checks](../README.md). Use `git status --short --branch`
to verify the branch. Do not run the reset command against a shared application database.

## Release decisions

The baseline for this review is `d8f7ab9` on the review branch. The cleaned CSV
is unchanged. Compared with main `2e81779`, all 228,031 original receipts retained
their transaction ID, date, committee, period and signed amount. The branch
already included 69 additional receipts worth $54,043. All 228,100 local
receipts matched the archived OpenFEC amounts individually. Of the projected
text fields, 72 differed only in escaped apostrophes. No new pull was applied.

| Scope | Disposition |
| --- | --- |
| [Identity and recipient pairs](release/pairs.csv) | 1,869 distinct pairs reviewed. Keep separate. The signal columns describe the pre-review diagnostics. |
| [ZIP-only candidates](release/postal.csv) | 1,963 additional pairs. A postal match does not establish identity. |
| [Declined proposals](release/declined.csv) | 43 inactive proposals covered 42 pairs already in the first row. 24 pairs had separation rules. The remaining 18 now have filing-specific guards. |
| [Other held receipts](release/held.csv) | 25 individual and 19 organization receipts totaling $681,950. Keep the full amount held. Each row includes a reason and an FEC image. |
| Joint receipts | 62 receipts totaling $53,119 remain unallocated. See the rebuilt `joint_review.csv`. |
| [Quality diagnostics](release/quality.csv) | 120 address flags, 85 employer pairs, 110 name variants, six namesakes and three occupation labels. Retain current values within their reviewed scope. |

The checks cover the candidate reports for this snapshot. They do not prove
that no other namesakes or missed links exist. Missing geocodes and uncertain
occupation labels remain unknown. Retain the original files for audit.
The Paulson review used FEC images [202101299417695977](https://docquery.fec.gov/cgi-bin/fecimg/?202101299417695977)
and [202101299414323822](https://docquery.fec.gov/cgi-bin/fecimg/?202101299414323822)
to corroborate the same apartment under the full given name.

After the offline rebuild and `python changes.py --base origin/main`, run
`python -m fec.release` from the repository root. It verifies the reviewed
snapshot, ownership of pair anchors, regenerated quality rows, unresolved
receipt decisions and the relevant [previously reviewed splits](review_283.csv).
The main comparison found 272 splits without shared proof. Their old key,
resulting keys, count and signed dollars match those decisions. Signals can
reappear on reprocessing. They are retained for inspection. A decision to
keep records separate is a precaution, not evidence of distinct legal identities.

If a postal report is present, the command checks its pair coverage. Without
the external ZIP reference, a clean checkout verifies the archived ZIP pair
anchors only. The quality ledger uses one-based data rows and hashes of
sorted-key JSON objects so reordered output can be checked by content.
The [snapshot hashes](release/snapshot.json) identify this release only.
When inputs, rules or outputs change, review changed evidence and refresh
the corresponding records before signing off a new snapshot. Never refresh
hashes simply to make a failed comparison pass.

The cleaner now checks explicit joint separators before parsing names.
A replacement carrying changed evidence for an identity rule stops the pull
before publishing that period. Inspect the original and replacement filings
before updating the rule. The loader reconciles profile counts, signed totals,
status, type, joint flags and held name masking before committing.

## What was tested

A fresh checkout and Python 3.12 environment installed the pinned dependencies, ran the tests
and rebuilt the snapshot from the committed raw CSV using the geocode cache. The load used
a new PostgreSQL 17 database. No live pull, occupation classification or new geocoding
is needed to reproduce the committed figures.

Run the following as the read-only `fec_app` role after loading. Each receipt belongs in
the total once. The profile view summarizes the same receipts, so adding the two totals
would double count them.

```sql
SELECT count(*) AS receipts, count(DISTINCT receipt_id) AS unique_receipts,
       sum(amount) AS dollars,
       count(*) FILTER (WHERE identity_status = 'held') AS held_receipts,
       sum(amount) FILTER (WHERE identity_status = 'held') AS held_dollars
FROM giving;

SELECT count(*) AS profiles, sum(donation_count) AS receipts,
       sum(total_amount) AS dollars
FROM mv_donor_profile;

SELECT count(DISTINCT donor_key) AS individual_keys
FROM giving
WHERE entity_type = 'INDIVIDUAL' AND identity_status = 'confirmed';

SELECT count(*) AS individual_keys_at_least_500
FROM (
    SELECT donor_key
    FROM giving
    WHERE entity_type = 'INDIVIDUAL' AND identity_status = 'confirmed'
    GROUP BY donor_key
    HAVING sum(amount) >= 500
) AS eligible;
```

| Check | Expected for this snapshot |
| --- | ---: |
| Receipts and unique receipt IDs | 228,100 |
| Total in either view | $396,137,171.81 |
| Held receipts included in total | 106 |
| Held amount | $735,069.00 |
| Profiles including organizations and held groups | 21,761 |
| Confirmed individual keys | 20,989 |
| Confirmed individual keys totaling at least $500 | 13,691 |
| Confirmed individual keys totaling at least $100,000 | 522 |
| Confirmed organization keys | 143 |
| Confirmed organization keys totaling at least $500 | 142 |
| Confirmed organization keys totaling at least $100,000 | 50 |

### Unallocated joint receipts against 57d74e9

The 17 multi-name review groups contain 62 receipts totaling $53,119.
Each now has a separate held key. This adds 45 technical rows to the
profile view. No confirmed donor count or dollar amount changed.
The remaining 25 held individual receipts total $25,500 across seven
review groups. The 19 held organization receipts total $656,450.

```sql
SELECT count(*), count(DISTINCT donor_key), sum(amount),
       count(*) FILTER (WHERE identity_status <> 'held' OR donor_name IS NOT NULL)
FROM giving WHERE joint_unallocated;
```

Expected values are 62 receipts, 62 keys, $53,119 and zero attributed rows.
Reconciliation against the previous snapshot should flag only the 62
intentional key differences. An exact rebuild must pass without differences.

### Partial organization approvals against 00193da

All 37 held organization receipts matched OpenFEC Schedule A. The
[approval list](../data/reference/organization_receipts.csv) identifies
18 receipts totaling $949,600 and their filing images. Only the donor
key and status changed on those rows. The remaining 19 receipts total
$656,450, each with a separate held key. Confirmed organizations now
account for $76,509,757.64 across 280 receipts.

| Reviewed group | Receipts | Confirmed USD | Excluded evidence |
| --- | ---: | ---: | --- |
| SF Properties LLC | 3 | 345,000 | Incomplete suite number |
| Miller Barondess LLP | 2 | 195,000 | Missing legal suffix |
| Fanny Grunberg and Associates | 2 | 100,000 | Different state or street form |
| Galion LLC | 2 | 100,000 | Different street and floor |
| YCF Group LLC | 2 | 100,000 | Florida address outside the Virginia group |
| Curfin Property | 4 | 100,000 | Additional street direction |
| Solow and Co Inc | 3 | 9,600 | Different committee and address |

Running totals and shared sites cannot link Galion to JL Holdings 2002 LLC
or Curfin Property to Curfin Holding Co. White Capital remains held for
conflicting entity types. Its recipient's [Schedule B refund](https://docquery.fec.gov/cgi-bin/fecimg/?202510159791524869)
is a separate transaction outside this source ledger.

### Review of 283 split groups from b430713

[Case ledger](review_283.csv) lists each original main key, its branch keys
before and after review, signed total, decision, rationale and approved
receipt pairs. Case numbers follow descending group totals. The first 27
totaled at least $100,000 each before splitting ($8,902,601 across 1,054
receipts). A group can contain several people.

We fetched OpenFEC Schedule A records by committee, period and name.
All 4,476 source IDs ($12,744,337.89) matched every field projected by
`fec.pull.build_raw_row`. This verifies the source data, not personal
identity. Recipient filings and same-committee running totals supplement
the filed names, units, occupations and postal evidence. Recipient coverage
is partial. See the 15 dated links in `data/rules/identity_rules.csv`
for the filing images and case-specific evidence.

Ten groups resolved to one key. Four retained other separate keys (26,
29, 182 and 229). The other 269 groups stayed unchanged. This reduced
655 keys to 640 with no new splits. No separation was overridden.
The $500 count fell by 12 and the $100,000 count stayed at 522.
47 receipts changed key. Existing display rules also filled three streets
and their coordinates, updated 15 previous employers and displayed Rick
as Richard on one Cornfeld filing. The raw file and signed amounts did
not change. The remaining splits indicate uncertainty, not proof of
different people.

### Earlier review at b430713 against main 2e81779

All 228,031 existing receipt IDs retained their signed amount, transaction
ID, date, period and source committee. The branch already contained 69
more receipts totaling $54,043 before this review. No raw data changed in
this pass. These totals measure the signed source ledger. Recipient filings
are evidence only. In particular, Jason Hersh source IDs 4032320261425016217
through 4032320261425016220 are four separate $1,000 filings. The available
recipient records do not establish four distinct downstream payments.

The [242 candidate decisions](recipient_decisions.csv) use keys from
1e40eb3. The first 14 compare cumulative totals. Fresh OpenFEC responses
confirmed their 28 recipient filings. Eight pairs have prior separation
rules and six remain inconclusive. No cumulative match authorized a join.
A different case had five transfers over five dates, corroborated in both
directions by five recipients. Only Eva Yomtobian's two suite 374 keys
were joined. Two $500 receipts now use key 599ed8baa84c. The suite label
on those two display rows changed from STE 374 to # 374. The two other
keys stayed separate. The 241 remaining pairs can still be inspected in
`recipient_review.csv`. Evidence coverage is partial.

The comparison against main identified 111 splits requiring decisions.
Their 2,789 source records matched saved OpenFEC responses. We compared
all resulting pairs sharing proof against the prior 78-case review, names,
units, generations and recipient evidence. The rules retain 364 new
pair-specific separation guards pending stronger evidence. Ten previously
blocked cross-key links are now proposals. One other blocked link already
had the same resulting key on both sides. A split is a precaution and
does not establish that the people are distinct.

At b430713, 1,040 older keys split, 757 with reviewed
separations and 283 with at least one pair lacking shared proof. The
subsequent review of these 283 appears above. Forty previously confirmed receipts moved
to held. Do not add the various review queues together. They overlap.

Before release run the checks in `.github/workflows/checks.yml`.
The exact rebuild check compares against the committed snapshot and
rejects even a reviewed identity change. The comparison against main
separately requires reviewed links for joins and separations when proof
is shared. The intentional change against 1e40eb3 still triggers strict
identity review when that older snapshot is used as the baseline.

### Historical organization review

Compared with `98f8b00`, 133 organization groups stayed unchanged and three regained
their filed legal suffixes on eight receipts. The other 16 groups account for 37 held
receipts totaling $1,606,050.00. Of those receipts, 25 have conflicting locations,
five have conflicting legal forms and seven have a source type conflict. Count these
as unresolved receipts. The confirmed organizations account for $75,560,157.64 across
262 receipts. All figures include signed receipts across reporting periods.

For a later pull, reconcile changes against that pull's raw snapshot. Do not enforce these
historical counts on new data. A complete load checks dates, amounts, filing IDs, transaction IDs,
committees, cycles and donor keys. A reviewed pair of separated filings cannot share one key.

## Identity review boundaries

The independent check sampled 300 of 10,395 confirmed individual keys with at least two
receipts outside the earlier 551 groups. It sampled sorted keys at commit `0b0cff1` with
Python 3.12 and `random.Random(20261217).sample(keys, 300)`. The 2,658 sampled receipts
totaled $6,164,882.50. All sampled amounts matched the archived FEC comparison.
The review examined raw names, generation suffixes, addresses, employment and previous decisions.
It found a missed generation suffix between commas. The filings with JR and those without
it now remain separate pending proof. This does not establish kinship.

The sample excludes single-receipt keys. It cannot establish a population error rate.
Identical names in one ZIP can still share a profile. Keep unproven matches separate,
use the [review guide](review_guide.md) for exceptions, and never describe a key count
as an exact count of people. Addresses without coordinates can use a ZIP centroid in
the profile view. That point approximates the ZIP, not the donor's home.

## Review after isolating pending rules

At `e5625a8`, all 199 proposed display names and 111 address corrections were inactive.
Compared with `90f9a06`, 720 receipts changed display or location fields. Sixteen lost direct
coordinates. The cache lacks 13 distinct addresses. No donor keys, identity statuses or amounts
changed. The [eight flagged keys](namesake_review.md) remain visible for review.
Two consecutive loads into a dedicated PostgreSQL 17 database reproduced the totals above.
Run updates one at a time. Live occupation model quality remains unmeasured.

## Approved address corrections

Relative to `e5625a8`, exactly 14 receipts changed. Twelve ZIP codes and two street
spacing corrections updated the corresponding coordinates using the cache. Two receipts
gained coordinates, leaving 12 distinct addresses outside the cache. All 228,100 receipt
IDs retained their donor keys, names, identity statuses and amounts. The 97 remaining
address proposals and all 199 display name proposals are inactive.


## Matching review at `beda548`

Relative to `b9d827b`, 485 groups split into 1,096 groups covering 8,152 receipts
and $19,421,006.64. No previously separate keys joined. Of the 6,177 groups split in
`88d9cef`, 5,692 returned to a single key. All 1,030 reviewed filing separations
still hold. Run `python changes.py --base b9d827b` to inspect the differences.

Relative to `44439d2`, only cases 18, 35 and 183 of the 210-case review joined.
Seven receipts changed keys. Regrouping populated previous_employer on five of
those receipts. All amounts stayed unchanged. The other 207 cases have 389 explicit
filing-pair protections in identity_rules.csv. Separation preserves uncertainty.

The [278 remaining cases](review_278.csv) use independent case numbers. Each row
lists a baseline key, one source Schedule A sub_id per current key and the count
of key pairs checked. All 4,168 source receipts matched OpenFEC by sub_id,
including $10,945,987.89 in amounts. All 606 keys were separate at that point. The table
records the review without adding active rules for these 278 cases.

For 64 cases we also checked one shared recipient committee per case. A unique
name, date and amount match within that search yielded 93 candidate receipts in
50 cases. These are supporting records only. Eleven cases had a matching recipient
address across keys. Ten span different election cycles. In case 16, committee
C00795211 reported $1,000 in [July](https://docquery.fec.gov/cgi-bin/fecimg/?202410159685333670)
and another $1,000 in [October](https://docquery.fec.gov/cgi-bin/fecimg/?202412059739709979)
with a $2,000 cumulative amount for G2024. The later review below approved this pair.

The full runs with and without display address rules produced identical receipt
IDs, keys, names, identity statuses and amounts. At that stage 18 addresses lacked cached coordinates.
145,913 receipts had coordinates. PostgreSQL distinguishes address records by both
address text and coordinates so an office cannot supply a receipt's missing point.

## Address parsing and approved links after `beda548`

Across all 228,100 receipts, 13 had a populated first filed line and only a unit
after cleaning. Seven now display the numbered street as filed. Four belong to
Julie Shen. The other three kept their existing keys. Six ambiguous or unit-only
results remain unchanged. The parser defers this recovery until after matching.
It preserves explicit unit identifiers and does not infer missing street types.
The cache now lacks coordinates for 22 distinct addresses. The number of
receipts with coordinates remains 145,913.

The 779-name review approved five filing links across three groups. See the
`Review 779` rows in [identity rules](../data/rules/identity_rules.csv) for
source and recipient filings. Only the two listed keys joined for Jacob
Kupietzky. His other keys remain separate. These decisions supersede the
earlier review snapshot only for the approved links.

| Group | Keys before | Retained key | Receipts | Dollars |
| --- | ---: | --- | ---: | ---: |
| Julie Shen | 4 | `459ffc80b73d` | 4 | $2,500 |
| Jacob Kupietzky | 2 | `c588f00d0718` | 44 | $94,650 |
| Jacqueline Muss | 2 | `d20bb8e16444` | 26 | $162,800 |

At the end of the 779-name review, 21 receipts had changed donor key relative to `beda548`.
All 1,030 filing separations held at that stage. No receipt changed amount, name or
identity status. The $500 threshold counted 11,957 keys above it and 1,602
exactly at it, across all committees and periods in the snapshot.

## McCannell decision after `661fac3`

The 988-group review used `2e81779` as its baseline. Of 74 pairs with
possible alternate names in recipient filings, only group 173 was approved.
Three recipient committees reported Christopher for receipts filed under Chris.
The dates, amounts, street, unit, city, state, full ZIP and employer matched.
The filing pairs and document links are in the McCannell row of
`data/rules/identity_rules.csv`. This replaces one provisional separation.

Run `python changes.py --base 661fac3` for the isolated change. The 36 Chris
receipts ($30,000) joined 135 Christopher receipts ($104,750) under
`9a741428fb3f`. Only the donor key and displayed first name changed on those
36 rows. The 171 receipts total $134,750. All 1,029 remaining separation
rules held at that stage. The individual count at $500 or more fell by one.

The remaining 73 pairs cover 2,287 source receipts ($7,625,564).
Of these pairs, 63 had one possible recipient match and ten had multiple
matches. The 88 recipient records are corroborating evidence only. Their
amounts are excluded from the source totals. At that stage all 73 pairs remained separate
pending stronger evidence. This does not establish distinct legal identities.

## Reviewed aliases after `e3632df`

The comparison used `main` at `2e81779` as the baseline. Five of the ten pairs
with multiple recipient matches regained their original keys. Each decision
uses two filing IDs and references the source and recipient documents in
`data/rules/identity_rules.csv`. The retained keys include 286 receipts totaling
$399,478.00. Only 77 receipts changed key. The display first name changed on 162 receipts,
and 21 Goldberg receipts inherited the previously reviewed former employer.
Run `python changes.py --base e3632df`.

| Review number | Filed names | Original key | Receipts | Amount |
| ---: | --- | --- | ---: | ---: |
| 51 | Robert / Bob Wolfberg | `26db3710a90f` | 41 | $64,028 |
| 101 | Matthew / Matt Engel | `60bd2d16a908` | 94 | $165,950 |
| 157 | Ken / Kenneth Goldberg | `8c7b76b0c8a6` | 94 | $103,000 |
| 168 | Anthony / Tony Lampert | `971a690716ab` | 30 | $36,000 |
| 267 | Ronald / Ron Nessim | `ef53e1274138` | 27 | $30,500 |

At that stage cases 54, 281, 292, 387 and 587 remained separate, as did the 63 pairs
with one recipient match. In particular, case 292 has two matches on
one date with a missing generation suffix. There were 1,024 separation rules at that stage. The threshold uses signed receipts over all periods.

## Independent recipient evidence after e81cb41

The pilot covered 153 pairs (303 keys). It used previously collected OpenFEC
Schedule A records and 322 additional distinct source receipt lookups by
recipient committee, period, date and amount. These were targeted checks,
not an exhaustive pull of all recipient filings. Screening all 121,394
confirmed individual receipts against that evidence produced the same
two matches. The other 151 pairs remain separate.

| Filed first names | Retained key | Before | Combined |
| --- | --- | ---: | ---: |
| Steve / Steven Wertheim | `da6ad0a564e3` | $19,000 + $62,300 | $81,300 |
| Charles / Chuck Goldberg | `bd411d3bc6ee` | $4,910 + $23,340 | $28,250 |

Run `python changes.py --base e81cb41`. Check all 1,022 outstanding
separation rules and reconcile all signed receipts. The four recipient
records are supporting evidence only. Never append them to the raw ledger.

Across the 83 receipts in these pairs, 21 changed donor key and 37
changed display first name. Receipt 4062320251206917640 reports retirement.
Its derived previous employer changed from BNK SALES to ADVANTAGE WAYPOINT
based on the September 2024 filings after the July 2024 filings.

## Recovering a repeated contact after 274d0df

Run `python changes.py --base 274d0df`. Expect one algorithmic join
without a manual merge rule. The 14 Paul Sterbcow receipts span four dates
and total $3,700 (2 × $100, 10 × $250 and 2 × $500). The same mailbox
appears only on these receipts in this snapshot. The two $500 receipts
previously counted separately. The new combined key qualifies once.

Of the 19,685 individual keys on main (2e81779), 18,684 mapped to one
confirmed key each in 274d0df, 980 mapped to multiple confirmed keys and
21 had only held receipts. Compare on the same receipt IDs. After the
contact check 979 of those 980 groups still map to multiple keys. Keep
held receipts out of the confirmed counts.

## Recipient review after cc79869

The cohort contains 180 main groups with overlapping filed addresses and
employment. The 4,117 source receipts include one held receipt of $7,000.
All source amounts matched saved OpenFEC Schedule A records by sub_id.
26 names needed the standard doubled-apostrophe comparison. No source
values changed. Targeted and archived recipient records yielded 594 unique
transfer matches across 165 groups. The recipient search was not exhaustive.

Nine pairs passed repeated transfer checks on 23 source and recipient pairs.
The original IDs and FEC image links are in identity_rules.csv. Recheck
the transfers offline using alias_receipts.csv. Run
`python changes.py --base cc79869` to inspect changes to 390 receipts
totaling $1,155,355. Both keys in each accepted pair previously qualified
at $500. The 1,013 remaining separation rules still apply.

| Filed first names and surname | Matched transfers | Combined dollars |
| --- | ---: | ---: |
| Doug / Douglas Gessner | 5 | 388,855 |
| Brad / Bradley Birnberg (one pair only) | 2 | 32,500 |
| Phil / Philip Roberts | 2 | 57,680 |
| Sam / Samuel Jacob | 4 | 39,000 |
| Sam / Samuel Menaged | 2 | 30,400 |
| Steve / Steven Korol | 2 | 37,920 |
| Jimmy / James Lustig | 2 | 3,750 |
| Dan / Daniel Kully | 2 | 8,250 |
| Joe / Joseph Weinberg | 2 | 557,000 |

Jeff and Jeffrey Wellek remain separate. One transfer met the strict
criteria. Both names also appear on March 16, 2022 for $500 each. Keep
both receipts. John and Jack Benvent had two alternate-name transfers,
but neither source transfer carried the full address and employment
combination shared by the keys.

## Review of 25 groups at the $100,000 threshold

Compared with e200e3f, 14 groups each had multiple qualifying keys and
11 groups had no qualifying key despite combined totals at or above
$100,000. The 68 keys spanned 1,532 confirmed receipts for $13,068,337.33.
All source amounts were checked against OpenFEC by sub_id. Comparisons
of 76 pairs used targeted recipient reports as corroboration.

| Pair | Before | After | Change in qualifying keys |
| --- | ---: | ---: | ---: |
| Yehuda Neuberger | $181,850 + $113,850 | $295,700 | −1 |
| Ron / Ronald Lieberman | $81,708 + $38,242 | $119,950 | +1 |
| Rick / Richard Cornfeld | $41,800 + $40,250 | $82,050 | 0 |

The Neuberger decision is a manual filing-specific merge. Fourteen
same-name transfers link two addresses in both directions across
different dates and committees. The filed occupation agrees and the
two keys have no shared filing dates. Keep the other four keys separate.
The two nickname decisions recheck five and four transfers respectively.
Three other Cornfeld keys remain separate. Do not infer identity across
all addresses in a group. The overlapping Friedkin evidence includes
a postal extension conflict and does not establish the third key.

Run `python changes.py --base e200e3f`. Check the 1,011 remaining
separations. Receipt amounts are counted once from the source ledger.

Across the three pairs, 104 receipts changed donor key and 44 changed
display first name. City alignment changed 17 Cornfeld display values
from SAINT LOUIS to CREVE COEUR. Filed data is unchanged. The 525
qualifying keys now sum to $197,023,101.57.
