"""Characterisation tests for Store memories (bethy/db.py)."""

from bethy.db import Store


def test_remember_returns_increasing_ids(store: Store):
    first = store.remember("the wifi is in the hall")
    second = store.remember("college gate closes at nine")
    assert second > first


def test_recall_without_query_returns_newest_first(store: Store):
    store.remember("first note")
    second = store.remember("second note")
    results = store.recall()
    assert results[0] == (second, "second note")
    assert len(results) == 2


def test_recall_matches_all_terms_case_insensitively(store: Store):
    store.remember("College Library opens early")
    store.remember("college canteen menu")
    results = store.recall("COLLEGE library")
    assert [note for _, note in results] == ["College Library opens early"]


def test_recall_with_no_match_returns_empty(store: Store):
    store.remember("something")
    assert store.recall("absent") == []


def test_forget_existing_memory(store: Store):
    number = store.remember("temporary")
    assert store.forget(number) is True
    assert store.recall("temporary") == []


def test_forget_unknown_id_returns_false(store: Store):
    assert store.forget(9999) is False
