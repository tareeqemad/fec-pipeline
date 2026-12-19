# Employer decisions and database delivery

Use [employer_decisions.csv](../../data/rules/employer_decisions.csv) for decisions and
[reference29.csv](reference29.csv) for research history. Look up the exact cleaned name.
An internal reference records a review and does not establish that a business exists.

## What the database serves

After donor matching, `clean.py` writes one row per nonempty current or former employer name
to `employers_cleaned.csv`. New names default to `unknown`. Classifying a name never changes
a donor key, joins two spellings, or removes a filing. Evidence for an organization does
not establish a particular donor's employment.

| Classification | Labels |
| --- | ---: |
| company | 370 |
| nonprofit | 96 |
| education | 64 |
| government | 27 |
| healthcare | 44 |
| other | 228 |
| unknown | 9,061 |
| not_employer | 5 |
| Total | 9,895 |

These are labels accepted under a conservative reading of the evidence. An ambiguous
abbreviation, a plausible sector, or a search result alone cannot identify a company.
Unknown labels can have useful leads. A health or education label describes activity
and does not determine legal form. Counts do not measure distinct legal entities.

Schema v1.4 keeps candidate office links in `employers`. Use the view below for company
listings. It suppresses the address link unless the office has its own evidence.

```sql
SELECT name, source, reason, address_id, address_source
FROM companies
ORDER BY name;
```

296 labels have office evidence, including 270 companies. A null link means the office
is unconfirmed. A source for an office does not certify its coordinates or current occupancy.
Record the exact street lines, city, state and ZIP in `verified_address`, separated by
single spaces with empty fields skipped. A changed office requires another review.
The loader rejects stale classifications before opening the database connection.

## Reconciliation with the previous local database

Compare by `sub_id` against branch snapshot `35b0420`. Both sides contain 228,031 receipts
totaling $396,083,128.81. Every amount, transaction ID, committee, cycle and date agrees.
Of 22 fields projected per receipt, 161,220 receipts match completely and 66,811 differ.
62,246 differ only in employer status. Differences overlap across fields, including
64,629 statuses, 496 current employers, 158 former employers and 379 coordinate pairs.

| Old database groups to branch groups | Receipts with changed donor keys |
| --- | ---: |
| Several to one | 468 |
| Same group, different key | 134 |
| One to several | 90 |
| Several to several | 2 |

These describe historic differences. The old keys match several snapshots including
`ac31016`, so the exact load commit is unknown. Of the 694 differences, 690 already
match the branch at `65f2417`. Three more match at `a75d465` and the last at `2aeceaa`.
Keep the four previously approved splits. The branch has 19,740 individual identities
and 12,617 at or above $500.

The separate comparison against the CSV on `main` also finds 694 changed keys and
no changed amounts. 172,221 receipts differ across the common columns. For example,
106,583 previously empty last names now carry non-individual names and the occupation
category no longer repeats political committee or organization on those rows. The
database projection and the CSV comparison use different representations.

## Isolated load results

The rebuilt filings, donor keys and candidate offices matched `35b0420` byte for byte.
The employer file reproduced exactly. The isolated PostgreSQL check covered all 228,031
receipts, 28,327 employment links, 23,834 donor address links and 9,895 employer labels.
All 22 fields agreed with the expected database representation. On 18 receipts across
three existing held groups the donor table shows the latest name instead of the individual
filing's spelling. Use the cleaned filing for the per-receipt name. No hold was added.

## Acceptance checks

Use a separate checkout or copy with the same raw file and geocoding cache. Run
`python clean.py`, then `python geocode.py --cache-only`. Compare the complete cleaned
filings, offices and donor key cache byte for byte with `35b0420`. Check the employer
output against the rule file with `python -m pytest -q`.

Only run `python loader.py --reset` against an isolated test database for this check.
It replaces the target schema. Reconstruct all 22 fields by receipt ID, accounting for
the database's canonical donor name display, and check all employer links, office
coordinates and the company view. Keep the existing local database until replacement
is approved.
