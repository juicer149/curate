"""Entries on hand-made facts: no tree-sitter needed."""
from __future__ import annotations

import pytest

from curate import Definition, Excerpt, RawFact, Span, compile_scopes, file_entries
from curate.facts import RawFactSet
from curate.producers.registry import PRODUCERS


@pytest.fixture
def entries_of(monkeypatch):
    def run(*facts, source="x\n", **file):
        monkeypatch.setitem(
            PRODUCERS, "t_entries",
            lambda: lambda *, source, language: RawFactSet(tuple(facts), **file),
        )
        return file_entries(source=source, language="any", producer="t_entries")
    return run


def fact(label, start, end, name):
    return RawFact(label, Span(start, end), definition=Definition(name=name))


def test_owner_and_qualname_follow_nesting(entries_of):
    found = entries_of(
        fact("function", 12, 20, "m"), fact("class", 10, 30, "C"), fact("function", 14, 16, "inner"),
        fact("function", 22, 24, "n"),
    )
    assert [(e.name, e.qualname, e.parent, e.depth) for e in found.entries] == [
        ("C", ("C",), None, 0),
        ("m", ("C", "m"), 0, 1),
        ("inner", ("C", "m", "inner"), 1, 2),
        ("n", ("C", "n"), 0, 1),
    ]


def test_facts_without_a_definition_are_not_entries_and_own_nothing(entries_of):
    found = entries_of(RawFact("if", Span(1, 9)), fact("function", 2, 5, "f"))
    assert [(e.name, e.parent, e.depth) for e in found.entries] == [("f", None, 0)]
    assert not found.incomplete


def test_same_name_twice_gives_two_entries_with_the_right_owners(entries_of):
    found = entries_of(
        fact("class", 1, 4, "C"), fact("function", 2, 4, "m"),
        fact("class", 6, 9, "C"), fact("function", 7, 9, "m"),
    )
    assert [(e.qualname, e.parent, e.span.start) for e in found.entries] == [
        (("C",), None, 1), (("C", "m"), 0, 2), (("C",), None, 6), (("C", "m"), 2, 7),
    ]


def test_a_missing_name_leaves_the_qualname_below_it_unknown(entries_of):
    found = entries_of(fact("class", 1, 9, None), fact("function", 2, 5, "m"))
    assert [(e.name, e.qualname, e.parent) for e in found.entries] == [
        (None, None, None), ("m", None, 0),
    ]


@pytest.mark.parametrize("second", [(1, 5), (3, 9)])  # same lines; crossing lines
def test_a_definition_dropped_by_curation_is_not_silent(entries_of, second):
    found = entries_of(fact("function", 1, 5, "a"), fact("function", *second, "b"))
    assert [e.name for e in found.entries] == ["a"]
    assert found.incomplete


def test_to_depth_keeps_parents_pointing_right(entries_of):
    found = entries_of(
        fact("class", 1, 9, "A"), fact("function", 2, 5, "f"), fact("function", 3, 4, "g"),
        fact("class", 11, 19, "B"), fact("function", 12, 13, "h"),
    )
    two = found.to_depth(2)
    assert [(e.name, e.parent) for e in two.entries] == [
        ("A", None), ("f", 0), ("B", None), ("h", 2),
    ]
    assert found.to_depth(0).entries == ()
    assert found.to_depth(99) == found


@pytest.mark.parametrize("source, lines", [("", 0), ("a", 1), ("a\n", 1), ("a\nb", 2), ("a\x0cb\u2028c\n", 1)])
def test_line_count(entries_of, source, lines):
    assert entries_of(source=source).lines == lines


def test_summary_is_the_whole_first_paragraph():
    def summary(text):
        return Excerpt((1, 0), (1, 0), text).summary

    assert summary("One\ntwo.\n  \nThree.") == "One\ntwo."
    assert summary("") == ""


def test_producer_errors_are_raised(entries_of):
    with pytest.raises(RuntimeError, match="intentional"):
        file_entries(source="", language="any", producer="t_fail")
    with pytest.raises(KeyError):
        file_entries(source="", language="any", producer="no-such")


def test_definitions_survive_curation_but_do_not_shape_it():
    scopes = compile_scopes(source="x", producer="t_demo")
    assert all(s.definition is None for s in scopes.scopes)


def test_chain_does_not_load_entries():
    import subprocess
    import sys

    code = (
        "import sys; from curate.__main__ import main; main(['chain', sys.argv[1], '--line', '1']);"
        "sys.exit('curate.entries' in sys.modules)"
    )
    done = subprocess.run([sys.executable, "-c", code, __file__], capture_output=True)
    assert done.returncode == 0, done.stderr


def test_type_hints_of_the_data_model_resolve():
    import typing

    from curate import Scope

    for cls in (RawFact, RawFactSet, Scope):
        assert typing.get_type_hints(cls)


def test_every_public_name_resolves():
    import curate

    assert all(getattr(curate, name) is not None for name in curate.__all__)
    with pytest.raises(AttributeError):
        curate.no_such_name
