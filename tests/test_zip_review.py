"""Exercise ZIP review boundaries."""

from collections import Counter

import pytest

from fec import zip_review

PLACE = zip_review.Place("NY", "SAINT EXAMPLE", frozenset({"EXAMPLE"}), False)


def test_labels():
    assert zip_review.classify(PLACE, "NY", "EXAMPLE") == "accepted"
    assert zip_review.classify(PLACE, "NJ", "EXAMPLE") == "state_conflict"
    assert zip_review.classify(PLACE, "NY", "ST. EXAMPLE") == "abbreviation"
    assert zip_review.classify(PLACE, "NY", "OTHER") == "city_review"
    assert zip_review.classify(PLACE._replace(retired=True), "NY", "EXAMPLE") == "retired"
    row = {"contributor_state": "NY", "contributor_city": "Example", "contributor_zip": "00501-5678"}
    assert zip_review.location(row, {"00501": PLACE})[2:] == ("00501", "SAINT EXAMPLE", "accepted")
    row["contributor_zip"] = "00501junk"
    assert zip_review.location(row, {"00501": PLACE})[-1] == "unknown_zip"


def test_reference(tmp_path):
    path = tmp_path / "ref.csv"
    path.write_text('zip,state,primary_city,acceptable_cities,decommissioned\n00501,NY,One,"Two, Three",0\n')
    assert zip_review.reference(path)["00501"].aliases == {"TWO", "THREE"}
    path.write_text(path.read_text() + "00501,NY,Four,,0\n")
    with pytest.raises(ValueError):
        zip_review.reference(path)


def test_filed_evidence(tmp_path):
    path = tmp_path / "data.csv"
    path.write_text(
        "sub_id,contribution_receipt_amount,identity_status,entity_type,donor_key,contributor_name,"
        "contributor_city,contributor_state,contributor_zip,contributor_street_1,contributor_street_2\n"
        '1,100000,confirmed,INDIVIDUAL,a,"DOE, JOHN JR",EXAMPLE,NY,00501,1 MAIN,1\n'
        '2,-1,confirmed,INDIVIDUAL,a,"DOE, JOHN JR",EXAMPLE,NY,00501,1 MAIN,1\n'
        '3,1,confirmed,INDIVIDUAL,b,"DOE, JOHN SR",SAINT EXAMPLE,NY,00501,1 MAIN,2\n'
        '4,100,held,INDIVIDUAL,c,"DOE, JOHN",EXAMPLE,NY,00501,1 MAIN,1\n'
    )
    before = path.read_bytes()
    totals, labels, groups = zip_review.collect(path, path, {"00501": PLACE})
    assert totals == Counter(a=99999, b=1)
    assert len(labels) == 3
    (pair,) = zip_review.candidates(groups, totals)
    assert pair[0] == "crossing"
    assert pair[13:18] == (True, True, False, "JR", "SR")
    assert path.read_bytes() == before
    header, *lines = path.read_text().splitlines()
    path.write_text("\n".join([header, *reversed(lines)]))
    again, reordered, examples = zip_review.collect(path, path, {"00501": PLACE})
    assert labels == reordered
    assert [pair] == zip_review.candidates(examples, again)
    path.write_text("\n".join([header, *lines, lines[0]]))
    with pytest.raises(ValueError, match="repeated receipt"):
        zip_review.collect(path, path, {"00501": PLACE})


def test_equal_evidence_across_zips_has_stable_representative():
    example = {("a", "DOE, JOHN", "EXAMPLE", "primary", ()): "1", ("b", "DOE, JOHN", "EXAMPLE", "primary", ()): "2"}
    groups = {("NY", zipcode, "DOE"): example for zipcode in ["00502", "00501"]}
    totals = Counter(a=100000, b=100)
    ordered = zip_review.candidates(groups, totals)
    assert ordered == zip_review.candidates(dict(reversed(groups.items())), totals)
    assert ordered[0][8] == "00501"
