# curate/__init__.py
from typing import TYPE_CHECKING

from .compile import compile_scopes
from .facts import Scope, ScopeSet, RawFact
from .geometry import Span
from .address import Address
from .validate import validate_scope_set
from .outline import outline_folds, outline_levels
from .producers.registry import UnsupportedLanguage

__all__ = [
    "compile_scopes",
    "Scope",
    "ScopeSet",
    "RawFact",
    "Span",
    "Address",
    "validate_scope_set",
    "outline_folds",
    "outline_levels",
    "file_entries",
    "FileEntries",
    "Entry",
    "Definition",
    "Excerpt",
    "UnsupportedLanguage",
]

if TYPE_CHECKING:
    from .definition import Definition, Excerpt
    from .entries import Entry, FileEntries, file_entries

# Loaded on first use: `curate chain` runs on every keypress in an editor
# and should not pay for what only entries need.
_LAZY = {
    "Definition": "definition",
    "Excerpt": "definition",
    "Entry": "entries",
    "FileEntries": "entries",
    "file_entries": "entries",
}


def __getattr__(name: str) -> object:
    if name not in _LAZY:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from importlib import import_module

    return getattr(import_module(f".{_LAZY[name]}", __name__), name)
