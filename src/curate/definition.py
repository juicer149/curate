"""
What a producer can say about a named thing, beyond where it is.

A module of its own so that `chain` and `outline`, which an editor starts
on every keypress, do not load it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True, slots=True)
class Excerpt:
    """
    A piece of source text and exactly where it is.

    start, end:
        (line, column). Lines are 1-based, as in Span. Columns are 0-based
        and count Unicode code points, not bytes. `end` is exclusive, so a
        one-line excerpt is `lines[line - 1][start_column:end_column]`.

    text:
        What the producer read there. A declaration is verbatim source; a
        docstring is its value, without quotes and common indentation.
    """

    start: Tuple[int, int]
    end: Tuple[int, int]
    text: str

    @property
    def summary(self) -> str:
        """The first paragraph of `text`, line breaks kept."""
        lines: list[str] = []
        for line in self.text.strip().split("\n"):
            if not line.strip():
                break
            lines.append(line)
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class Definition:
    """
    What a producer saw of a named thing. The core carries it unread.

    name:
        As written in the source; None if the source gives none.

    declaration:
        From the first decorator to the end of the header (a Python
        definition's colon, a Markdown heading), never the body.

    doc:
        Documentation in the language's formal sense. None means there is
        none; nearby comments or strings are never offered instead.
    """

    name: Optional[str] = None
    declaration: Optional[Excerpt] = None
    doc: Optional[Excerpt] = None
