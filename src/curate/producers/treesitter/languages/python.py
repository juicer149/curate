"""Python: definitions and compound statements."""

from __future__ import annotations

import ast
import inspect
import warnings
from typing import TYPE_CHECKING, Any, Optional

from ....definition import Definition, Excerpt
from ....facts import RawFact, RawFactSet
from ....geometry import Span
from ..spec import LanguageSpec
from ..walk import line_span

if TYPE_CHECKING:
    from ..source_text import SourceText

NAMES = ("python", "py")
EXTENSIONS = (".py", ".pyi")


def _load() -> Any:
    import tree_sitter_python as ts
    from tree_sitter import Language

    return Language(ts.language())


_DEFINITIONS = {"class_definition": "class", "function_definition": "function"}
_STRINGS = {"string", "concatenated_string", "parenthesized_expression"}


def _docstring(block: Any, source: SourceText) -> Optional[Excerpt]:
    """
    The docstring of a module or a definition's body, as Python defines it:
    the first statement, if it is nothing but a string literal. Same answer
    as ast.get_docstring, also in files that do not parse as a whole.
    """
    first = next((c for c in block.children if c.type != "comment"), None)
    if first is None or first.type != "expression_statement" or len(first.children) != 1:
        return None
    literal = first.children[0]
    if literal.type not in _STRINGS:
        return None

    found = source.excerpt(literal)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # "\d" in the file read is not our concern
            value = ast.literal_eval(f"({found.text}\n)")
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return None  # an f-string, an expression in parentheses, a broken literal
    if not isinstance(value, str):
        return None
    return Excerpt(found.start, found.end, inspect.cleandoc(value))


def _header_colon(definition: Any) -> Optional[Any]:
    """
    The colon that ends the header; those in annotations sit deeper. None
    if the header is broken: a colon after an error may be another one's.
    """
    for child in definition.children:
        if child.type == "ERROR":
            return None
        if child.type == ":" and not child.is_missing:
            return child
    return None


def _definitions(root: Any, source: SourceText) -> RawFactSet:
    """One fact per class and function, however nested."""
    facts: list[RawFact] = []
    stack: list[tuple[Any, Any]] = [(root, None)]  # (node, its decorated_definition)
    while stack:
        node, wrapper = stack.pop()
        if node.type in _DEFINITIONS:
            outer = wrapper or node
            start, head = line_span(outer)[0], line_span(node)[0]
            name = node.child_by_field_name("name")
            body = node.child_by_field_name("body")
            colon = _header_colon(node)
            facts.append(RawFact(
                _DEFINITIONS[node.type],
                Span(start, line_span(node)[1]),
                head if head != start else None,
                Definition(
                    name=source.excerpt(name).text or None if name else None,
                    declaration=source.excerpt(outer, colon) if colon else None,
                    doc=_docstring(body, source) if body else None,
                ),
            ))
        inner = node if node.type == "decorated_definition" else None
        stack.extend([(child, inner) for child in reversed(node.children)])

    return RawFactSet(
        tuple(facts),
        file=Definition(doc=_docstring(root, source)),
        incomplete=root.has_error,
    )


SPEC = LanguageSpec(
    scopes={
        "class_definition": "class",
        "function_definition": "function",
        "if_statement": "if",
        "elif_clause": "elif",
        "else_clause": "else",
        "for_statement": "for",
        "while_statement": "while",
        "with_statement": "with",
        "try_statement": "try",
        "except_clause": "except",
        "finally_clause": "finally",
        "match_statement": "match",
        "case_clause": "case",
    },
    wrappers=frozenset({"decorated_definition"}),
    # Outline: classes show their methods, functions fold whole.
    outline={"class": "open", "function": "closed"},
    definitions=_definitions,
    load=_load,
)
