"""The evaluation behind the merchant grouping figures."""

import merchant_key_eval as ev
import pytest

OURS = ev.GROUPINGS[ev.OURS]


def lines(*rows: tuple[str, str, str, int]) -> ev.Lines:
    return [(person, name, mcc) for person, name, mcc, n in rows for _ in range(n)]


def test_history_is_counted_per_person_and_group() -> None:
    data = lines(("a", "Lidl 1", "FOOD", 3), ("a", "Lidl 2", "FOOD", 3), ("b", "Lidl 3", "FOOD", 2))
    assert ev.score(data, ev.by(str.casefold))["share_with_enough_history"] == 0
    assert ev.score(data, OURS)["share_with_enough_history"] == pytest.approx(6 / 8)


def test_pairs_are_judged_on_their_activity_and_counted_once() -> None:
    data = lines(
        ("a", "Lidl 1", "FOOD", 2),
        ("a", "Lidl 2", "FOOD", 1),
        ("b", "Lidl 1", "FOOD", 1),
        ("b", "Lidl 2", "FOOD", 1),
        ("a", "Shop 1", "TOYS", 1),
        ("a", "Shop 2", "BOOKS", 1),
    )
    result = ev.score(data, OURS)
    assert (result["pairs_of_spellings"], result["same_activity"]) == (2, 0.5)


def test_no_pair_has_no_share() -> None:
    assert ev.score(lines(("a", "Lidl", "FOOD", 1)), OURS)["same_activity"] is None


def test_cut_names_join_the_longer_one_only_when_long_enough() -> None:
    groups = ev.cut_names({"Totalenergies", "Totalenergi", "Uber", "Uber Eats"})
    assert groups["Totalenergies"] == groups["Totalenergi"]
    assert groups["Uber"] != groups["Uber Eats"]
