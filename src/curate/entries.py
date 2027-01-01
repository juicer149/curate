"""
Entries: what a file defines, as data.

One Entry per named thing a producer observed (a Python class or function,
a Markdown heading), outermost first in source order. This is the one
source for every view: text, JSON or an editor list. No consumer needs to
read a name or a position out of displayed text.

Four ranges that are easy to mix up:

    span          the whole definition, decorators and body (lines)
    declaration   decorators and header, never the body (line and column)
    doc           the docstring (line and column)
    a fold        what an editor hides; see curate.outline, not here

Language-free: names, declarations and docs come from the producer's
Definition; owners and qualified names are derived from nesting.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional, Tuple

from .address import Address
from .curation import curate
from .definition import Definition, Excerpt
from .geometry import Span
from .producers import PRODUCERS


@dataclass(frozen=True, slots=True)
class Entry:
    """
    One definition or heading.

    kind:      the producer's label: "class", "function", "h1".."h6"
    name:      as written, or None if the source gives none
    qualname:  names from the outermost entry to this one, ("Order", "total").
               Nesting in this file, not Python's __qualname__ (no <locals>),
               and not unique: a file may define a name twice. None if a name
               on the way is missing.
    parent:    index of the owner in FileEntries.entries, or None
    depth:     0 for a top-level entry
    span:      the lines of the whole definition
    head:      the line that names it (the `def` under its decorators)
    """

    kind: str
    name: Optional[str]
    qualname: Optional[Tuple[str, ...]]
    parent: Optional[int]
    depth: int
    span: Span
    head: int
    declaration: Optional[Excerpt] = None
    doc: Optional[Excerpt] = None


@dataclass(frozen=True, slots=True)
class FileEntries:
    """
    The entries of one source text.

    lines:         how many lines the text has
    doc:           the file's own documentation (a module docstring)
    can_have_doc:  False when the language has no such thing, so a missing
                   doc says nothing about the file
    incomplete:    the parser reported errors, or observations contradicted
                   each other: entries may be missing or wrong. False is no
                   proof that the file is valid.
    """

    entries: Tuple[Entry, ...]
    lines: int
    doc: Optional[Excerpt] = None
    can_have_doc: bool = False
    incomplete: bool = False

    def to_depth(self, levels: int) -> "FileEntries":
        """Only the outermost `levels` nesting levels; 0 keeps no entries."""
        kept = [i for i, e in enumerate(self.entries) if e.depth < levels]
        at = {old: new for new, old in enumerate(kept)}
        return replace(self, entries=tuple(
            replace(e, parent=None if e.parent is None else at[e.parent])
            for e in (self.entries[i] for i in kept)
        ))


def file_entries(
    *, source: str, language: str, producer: str = "treesitter-definitions"
) -> FileEntries:
    """
    The entries of a source text.

    Errors are raised, not turned into an empty result as compile_scopes
    does: UnsupportedLanguage for a language without entries, KeyError for
    an unknown producer, and whatever the producer raises.
    """
    raw = PRODUCERS[producer]()(source=source, language=language)
    facts = [f for f in raw.items if f.definition is not None]
    scopes = curate(facts).scopes[1:]  # without the synthetic root

    entries: list[Entry] = []
    at: dict[Address, int] = {}
    for s in scopes:
        seen = s.definition or Definition()
        above = s.address.parent
        parent = at.get(above) if above is not None else None
        owner = entries[parent] if parent is not None else None
        outer = owner.qualname if owner else ()
        at[s.address] = len(entries)
        entries.append(Entry(
            kind=s.label,
            name=seen.name,
            qualname=(*outer, seen.name) if seen.name and outer is not None else None,
            parent=parent,
            depth=s.address.depth - 1,
            span=s.span,
            head=s.head_line,
            declaration=seen.declaration,
            doc=seen.doc,
        ))

    return FileEntries(
        entries=tuple(entries),
        lines=source.count("\n") + (source != "" and not source.endswith("\n")),
        doc=raw.file.doc if raw.file else None,
        can_have_doc=raw.file is not None,
        # Curation keeps one of two facts that collide; never lose one silently.
        incomplete=raw.incomplete or len(entries) < len(facts),
    )
