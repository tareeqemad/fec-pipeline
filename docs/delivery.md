# Delivery checks

This review covers the snapshot on `fix/fec-identity-and-amounts`. Check out the review branch
before following the [setup and offline checks](../README.md). Use `git status --short --branch`
to verify the branch. Do not run the reset command against a shared application database.

## What was tested

A fresh checkout and Python 3.12 environment installed the pinned dependencies, ran the tests
and rebuilt the snapshot from the committed raw CSV using the receipt metadata and geocode caches. The load used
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

SELECT count(*) AS profiles, sum(receipt_count) AS receipts, sum(receipt_total) AS dollars,
       sum(donation_count) AS contributions, sum(total_amount) AS contributed
FROM mv_donor_profile;

SELECT count(DISTINCT donor_key) AS individual_keys
FROM giving
WHERE entity_type = 'INDIVIDUAL' AND identity_status = 'confirmed';

SELECT entity_type, count(*) AS eligible_keys
FROM (
    SELECT entity_type, donor_key
    FROM donations
    WHERE identity_status = 'confirmed'
    GROUP BY entity_type, donor_key
    HAVING sum(amount) >= 500
) AS eligible
GROUP BY entity_type;
```

| Check | Expected for this snapshot |
| --- | ---: |
| Receipts and unique receipt IDs | 228,100 |
| All receipt amounts including memo entries | $396,137,171.81 |
| Held receipts included in total | 87 |
| Held amount | $78,619.00 |
| Profiles including organizations and held groups | 21,582 |
| Confirmed individual keys | 20,865 |
| Contribution rows including held | 121,488 |
| Contribution amounts including held | $356,582,860.62 |
| Confirmed individual keys contributing at least $500 | 13,500 |
| Committee/PAC keys contributing at least $500 | 22 |
| Organization keys contributing at least $500 | 124 |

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

Run `python changes.py --base beda548`. Exactly 21 receipts changed donor key.
All 1,030 filing separations still hold. No receipt changed amount, name or
identity status. Using all receipts at `12ef11b`, the $500 threshold counted 11,957 keys above it and 1,602
exactly at it, across all committees and periods in the snapshot.
