"""Regression checks for committee identities and transaction amounts."""

import pandas as pd

from fec.match import keys


def test_candidate_committee_ids_survive_renames_and_name_collisions():
    filings = pd.DataFrame(
        {
            "contributor_name": ["SAME", "SAME", "RENAMED", "SAME", "SAME"],
            "fec_entity_type": ["CCM", "CCM", "CCM", "PAC", "PAC"],
            "fec_contributor_id": ["C00502575", "C00718387", "C00718387", "C00718387", None],
        }
    )
    dem, rep, renamed, pac, missing = keys.build_organization_keys(filings)
    assert dem == "9bc76ad46b4f"
    assert rep == renamed
    assert pac == missing
    assert len({dem, rep, pac}) == 3
