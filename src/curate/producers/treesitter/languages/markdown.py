"""
Markdown: sections by heading.

The block grammar nests a `section` per heading: everything up to the
next heading of the same or a higher level, with deeper headings as
child sections. Each section is labelled by its heading level, h1..h6.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Optional

from ....facts import RawFact, RawFactSet
from ....geometry import Span
from ..spec import LanguageSpec
from ..walk import line_span

if TYPE_CHECKING:
    from ..source_text import SourceText

NAMES = ("markdown", "md")
EXTENSIONS = (".md", ".markdown")

_SETEXT = {"setext_h1_underline": "h1", "setext_h2_underline": "h2"}


def _load() -> Any:
    import tree_sitter_markdown as ts
    from tree_sitter import Language

    return Language(ts.language())


def _heading_level(node: Any, default: str) -> str:
    """h1..h6 from the section's heading marker; `default` if it has none."""
    for child in node.children:
        level = _level_of(child)
        if level is not None:
            return level
    return default


def _level_of(heading: Any) -> Optional[str]:
    """h1..h6 for a heading node; None for any other node."""
    if heading.type == "atx_heading":
        for part in heading.children:
            kind = part.type  # atx_h2_marker -> h2
            if kind.startswith("atx_h") and kind.endswith("_marker"):
                return "h" + kind[len("atx_h"):-len("_marker")]
    elif heading.type == "setext_heading":
        for part in heading.children:
            if part.type in _SETEXT:
                return _SETEXT[part.type]
    return None


_CLOSING_HASHES = re.compile(r"(^|[ \t]+)#+[ \t]*$")


def _heading_name(heading: Any, source: SourceText) -> Optional[str]:
    """The heading's text as written (inline markup kept), on one line."""
    content = heading.child_by_field_name("heading_content")
    if content is None:
        return None
    text = source.excerpt(content).text
    if heading.type == "atx_heading":
        text = _CLOSING_HASHES.sub("", text)
    return " ".join(text.split()) or None


def _definitions(root: Any, source: SourceText) -> RawFactSet:
    """
    One fact per heading, spanning its whole section: to the next heading
    of the same or a higher level, subsections included.

    Sections are derived from the headings, not taken from the grammar's
    `section` nodes: it opens none for an underlined (setext) heading that
    follows other text. Headings inside lists and block quotes divide no
    section and are left out.
    """
    from ....definition import Definition

    headings: list[tuple[Any, int]] = []  # in document order, with level
    stack = [root]
    while stack:
        node = stack.pop()
        level = _level_of(node)
        if level is not None:
            headings.append((node, int(level[1:])))
        elif node.type in ("document", "section"):
            stack.extend(reversed(node.children))

    last_line = line_span(root)[1]
    facts: list[RawFact] = []
    ends_before: list[int] = [last_line + 1] * 7  # per level 1..6: the next section's start
    for node, depth in reversed(headings):
        start = line_span(node)[0]
        facts.append(RawFact(f"h{depth}", Span(start, ends_before[depth] - 1), definition=Definition(
            name=_heading_name(node, source),
            declaration=source.excerpt(node),
        )))
        ends_before[depth:] = [start] * (7 - depth)
    facts.reverse()
    return RawFactSet(tuple(facts), incomplete=root.has_error)


SPEC = LanguageSpec(
    scopes={"section": "section"},
    label=_heading_level,
    # Outline: every heading shows; the text under it folds.
    outline={"section": "open", **{f"h{n}": "open" for n in range(1, 7)}},
    definitions=_definitions,
    load=_load,
)
