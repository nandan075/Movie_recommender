"""Test acceptance checks without requiring a running database or any model files."""

import pytest
from loadtest import VERSION, check_result
from resources import fields


def test_proc_fields(tmp_path):
    path = tmp_path / "meminfo"
    path.write_text("MemTotal:       7712416 kB\nMemAvailable:   430000 kB\n")
    assert fields(path) == {"MemTotal:": 7712416, "MemAvailable:": 430000}
    path.write_text("anon 4321\ninactive_file 456\n")
    assert fields(path)["inactive_file"] == 456


@pytest.mark.parametrize(
    "field,value",
    [
        ("score", float("nan")),
        ("score", float("inf")),
        ("score", 0.31),
        ("rank", 2),
        ("strategy", "invalid"),
        ("title", "wrong"),
        ("canonicalId", 12),
    ],
)
def test_loadtest_rejects_drift(field, value):
    ref = {"movie_id": 0, "rank": 1, "strategy": "popular", "score": 0.3}
    item = {
        "canonicalId": 0,
        "rank": 1,
        "strategy": "popular",
        "score": 0.3000001,
        "title": "Example",
    }
    prediction = dict(version=VERSION, items=[ref])
    result = dict(version=VERSION, items=[item])
    titles = {0: "Example"}
    check_result(result, prediction, titles)
    item[field] = value
    with pytest.raises(ValueError):
        check_result(result, prediction, titles)
