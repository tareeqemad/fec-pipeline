# Delivery checks

This review covers the snapshot on `fix/fec-identity-and-amounts`. Check out the review branch
before following the [setup and offline checks](../README.md). Use `git status --short --branch`
to verify the branch. Do not run the reset command against a shared application database.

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
```

| Check | Expected for this snapshot |
| --- | ---: |
| Receipts and unique receipt IDs | 228,100 |
| Total in either view | $396,137,171.81 |
| Held receipts included in total | 87 |
| Held amount | $78,619.00 |
| Profiles including organizations and held groups | 33,385 |
| Confirmed individual keys | 32,668 |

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


## Conservative matching

Compared with `b9d827b`, 6,177 previous groups split into 18,586 groups across 81,498
receipts. No new key combined previously separate keys. The split affected 28,254
receipt key assignments. Group-level name, employer and address alignment changed
for some filings. The raw filings and reviewed identity rules remain unchanged.

The comparison command `python changes.py --base b9d827b` exits with status 1.
It flags 6,174 splits without a reviewed rule, lists two without shared proof and
recognizes one reviewed split. Treat this as a review snapshot. The splits do not
establish that the underlying people are different. The previous namesake report
refers to the earlier grouping.

Two full runs with and without display address rules produced identical receipt IDs,
keys, names, identity statuses and amounts. The cache has no entry for 210 addresses.
145,369 receipts have coordinates. PostgreSQL distinguishes address records by both
address text and coordinates so an office cannot supply a receipt's missing point.
