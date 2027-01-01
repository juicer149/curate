# curate/producers/registry.py
from __future__ import annotations

from typing import Callable, Dict, Protocol

from ..facts import RawFactSet


class Producer(Protocol):
    def __call__(self, *, source: str, language: str) -> RawFactSet:
        ...


class UnsupportedLanguage(ValueError):
    """The producer has nothing that can read this language."""


Factory = Callable[[], Producer]

PRODUCERS: Dict[str, Factory] = {}


def register(name: str, factory: Factory) -> None:
    """
    Register a producer factory under a name.

    Notes:
        - This is a convenience API for adapters living in other packages.
        - Registration is global within the process.
        - Curate core remains stateless; this is merely a name -> factory map.
    """
    if not name:
        raise ValueError("producer name must be non-empty")
    PRODUCERS[name] = factory


def _noop() -> Producer:
    from .noop import build_raw_facts

    return build_raw_facts


def _treesitter() -> Producer:
    from .treesitter import build_raw_facts

    return build_raw_facts


def _treesitter_definitions() -> Producer:
    from .treesitter import build_definitions

    return build_definitions


PRODUCERS.setdefault("noop", _noop)
PRODUCERS.setdefault("treesitter", _treesitter)
PRODUCERS.setdefault("treesitter-definitions", _treesitter_definitions)
