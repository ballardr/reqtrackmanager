"""Handle rules (`app.handle_rules`): accent folding, the generation rule, the fallbacks, numbering and validation."""

import pytest

from app import handle_rules
from app.handle_rules import DEFAULT_RULE, MAX_LENGTH, NameParts


def _parts(given="Jane", family="van Berg", email="jane.vanberg@example.com") -> NameParts:
    return NameParts(given=given, family=family, email=email)


@pytest.mark.parametrize(
    ("rule", "expected"),
    [
        ("{family}{given:1}", "vanbergj"),
        ("{given}.{family}", "jane.vanberg"),
        ("{given:1}{family}", "jvanberg"),
        ("{family:3}-{given:2}", "van-ja"),
        ("{email_name}", "jane.vanberg"),
    ],
)
def test_each_part_of_a_rule_is_rendered(rule, expected):
    assert handle_rules.rule_problem(rule) is None
    assert handle_rules.render_rule(rule, _parts()) == expected


def test_accents_fold_and_punctuation_is_dropped():
    parts = _parts(given="Zoë", family="O'Brien-Müller")
    assert handle_rules.render_rule(DEFAULT_RULE, parts) == "obrienmullerz"
    assert handle_rules.fold("Łukasz Ørsted ß") == "lukaszorstedss"


def test_the_email_name_ignores_a_plus_tag_and_keeps_separators():
    assert handle_rules.render_rule("{email_name}", _parts(email="a.b_c+news@example.com")) == "a.b_c"


@pytest.mark.parametrize(
    "rule",
    ["", "x" * 101, "{family}!", "family", "{unknown}", "{email_name:3}", "{given:0}", "{given:99}", "..", "{family} {given}"],
)
def test_a_rule_that_cannot_work_is_refused(rule):
    assert handle_rules.rule_problem(rule) is not None


def test_a_missing_family_name_falls_back_to_the_given_name_then_the_email_then_a_default():
    assert handle_rules.base_handle(DEFAULT_RULE, _parts(given="Madonna", family="")) == "madonna"
    assert handle_rules.base_handle(DEFAULT_RULE, _parts(given="", family="", email="pat.o@example.com")) == "pat.o"
    assert handle_rules.base_handle(DEFAULT_RULE, _parts(given="", family="", email="@example.com")) == handle_rules.FALLBACK_BASE


def test_a_name_in_another_script_gets_a_numbered_default():
    parts = _parts(given="太郎", family="山田", email="taro@example.com")
    assert handle_rules.base_handle(DEFAULT_RULE, parts) == "taro"
    unusable = _parts(given="太郎", family="山田", email="山田@example.com")
    first = list(zip(range(3), handle_rules.candidates(DEFAULT_RULE, unusable), strict=False))
    assert [c for _, c in first] == ["member", "member2", "member3"]


def test_candidates_number_a_clash_and_shorten_the_base_to_fit():
    parts = _parts(given="J", family="x" * 40)
    seen = [c for _, c in zip(range(12), handle_rules.candidates(DEFAULT_RULE, parts), strict=False)]
    assert seen[0] == "x" * MAX_LENGTH
    assert all(len(c) <= MAX_LENGTH and handle_rules.handle_problem(c) is None for c in seen)
    assert len(set(seen)) == len(seen)
    assert seen[1].endswith("2") and seen[9].endswith("10")


def test_a_reserved_result_is_never_offered():
    parts = _parts(given="Ad", family="min", email="x@example.com")
    assert handle_rules.render_rule("{given}{family}", parts) == "admin"
    assert handle_rules.base_handle("{given}{family}", parts) != "admin"


@pytest.mark.parametrize(
    ("typed", "problem"),
    [("a", True), ("x" * 33, True), ("Has Space", True), ("-lead", True), ("admin", True), ("ok.name_1-x", False), ("@jsmith", False)],
)
def test_typed_handles_are_validated_after_normalising(typed, problem):
    assert (handle_rules.handle_problem(handle_rules.normalise_handle(typed)) is not None) is problem


def test_a_display_name_is_split_into_first_and_last_word():
    assert handle_rules.split_display_name("Jane van Berg") == ("Jane", "Berg")
    assert handle_rules.split_display_name("Cher") == ("Cher", "")
    assert handle_rules.split_display_name("  ") == ("", "")
