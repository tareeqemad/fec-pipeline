"""The filing the tests of several stages build."""

import pandas as pd


# Return one filing of a person, named LAST, FIRST.
def row(sub_id, name, city, state, zip5, street, employer="ACME LLP"):
    last, first = name.split(", ")
    return {
        "sub_id": sub_id,
        "transaction_id": f"T{sub_id}",
        "two_year_transaction_period": 2024,
        "recipient_committee": "AIPAC",
        "entity_type": "INDIVIDUAL",
        "contributor_name": name,
        "contributor_first_name": first,
        "contributor_last_name": last,
        "contributor_street_1": street,
        "contributor_street_2": "",
        "contributor_city": city,
        "contributor_state": state,
        "contributor_zip": zip5,
        "contributor_employer": employer,
        "_company": employer,
        "contributor_occupation": "ATTORNEY",
        "occupation_category": "LEGAL",
        "contribution_receipt_date": pd.Timestamp("2024-03-05"),
        "contribution_receipt_amount": 100.0,
        "earmarked_committee_id": "",
        "reported_committee_id": "",
        "contributor_committee_id": "",
        "fec_line_number": "11AI",
        "fec_memo_code": "",
        "fec_contributor_id": "",
        "payer_evidence_id": "",
        "destination_evidence_id": "",
        "resolution_status": "none",
        "_generational_suffix": "",
    }
