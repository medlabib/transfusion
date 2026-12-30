"""Tests for query_spec.parse_query_spec (used by blood-anything record)."""
import json

import pytest

from query_spec import parse_query_spec


def test_empty_and_leading_qmark():
    empty = json.loads(parse_query_spec(""))
    assert empty == {"dry_run": False, "filters": [], "limit": 50, "offset": 0, "sorts": []}
    assert parse_query_spec("?") == parse_query_spec("")


def test_filters_sort_pagination_and_dry_run():
    raw = "?status__eq=open&priority__gte=2&title__contains=blood+moon&sort=-priority,created_at&limit=25&offset=10&dry_run=true"
    parsed = json.loads(parse_query_spec(raw))
    assert parsed == {
        "dry_run": True,
        "filters": [
            {"field": "priority", "op": "gte", "value": "2"},
            {"field": "status", "op": "eq", "value": "open"},
            {"field": "title", "op": "contains", "value": "blood moon"},
        ],
        "limit": 25,
        "offset": 10,
        "sorts": [
            {"dir": "desc", "field": "priority"},
            {"dir": "asc", "field": "created_at"},
        ],
    }


def test_default_eq_and_percent_encoding_and_clamp():
    raw = "tag=agent%20first&score__ne=0&score__lt=100&score__lte=99&score__gt=1&limit=999&offset=0&dry_run=0&&"
    parsed = json.loads(parse_query_spec(raw))
    assert parsed["limit"] == 200
    assert parsed["dry_run"] is False
    assert parsed["filters"][0] == {"field": "score", "op": "gt", "value": "1"}
    assert parsed["filters"][-1] == {"field": "tag", "op": "eq", "value": "agent first"}


def test_dry_run_variants():
    assert json.loads(parse_query_spec("dry_run=1"))["dry_run"] is True
    assert json.loads(parse_query_spec("dry_run=FALSE"))["dry_run"] is False


def test_rejects_bad_inputs():
    bad_cases = [
        "status",
        "select=1",
        "drop__eq=users",
        "1bad=x",
        "BadCase=x",
        "a__b__c=1",
        "status__like=foo",
        "sort=-drop",
        "sort=1bad",
        "limit=0",
        "limit=abc",
        "offset=-1",
        "offset=1000001",
        "dry_run=maybe",
        "x=%2",
        "x=%zz",
        "x=%00",
        "x=%ff",
        "sort=a,b,c,d,e",
        "&".join(f"f{i}={i}" for i in range(13)),
    ]
    for case in bad_cases:
        with pytest.raises(ValueError):
            parse_query_spec(case)


def test_json_escaping_value():
    parsed = json.loads(parse_query_spec("title__contains=a%22b%5Cc"))
    assert parsed["filters"] == [{"field": "title", "op": "contains", "value": 'a"b\\c'}]
