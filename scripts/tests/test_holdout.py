import hashlib

import pytest

from scripts.check_holdout import check_holdout


def test_holdout_accepts_new_series_and_fingerprints_source(tmp_path):
    history, candidate = tmp_path / "past.csv", tmp_path / "new.csv"
    history.write_text("GameID,MatchID,Date\n1,1,2022-01-01\n")
    candidate.write_text("GameID,MatchID,Date\n2,2,2022-02-01\n3,2,2022-02-01\n")
    result = check_holdout(candidate, [history], 1)
    assert result["holdout"]["series"] == 1
    assert result["holdout"]["games"] == 2
    assert result["holdout"]["sha256"] == hashlib.sha256(candidate.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="series count"):
        check_holdout(candidate, [history], 2)


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ("1,3,2022-02-01", "overlaps"),
        ("3,1,2022-02-01", "overlaps"),
        ("3,3,2021-12-31T19:00:00-05:00", "strictly after"),
        ("3,3,2022-02-01\n3,3,2022-02-01", "duplicate game"),
        ("3,3,2022-02-01\n4,3,2022-02-02", "inconsistent series"),
    ],
)
def test_holdout_rejects_overlap_and_ambiguous_dates(tmp_path, rows, message):
    history, candidate = tmp_path / "past.csv", tmp_path / "new.csv"
    history.write_text("GameID,MatchID,Date\n1,1,2022-01-01\n")
    candidate.write_text(f"GameID,MatchID,Date\n{rows}\n")
    with pytest.raises(ValueError, match=message):
        check_holdout(candidate, [history])
