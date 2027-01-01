"""
Command-line interface for Curate.

    curate chain FILE --line N [--language NAME] [--producer treesitter]
    curate outline FILE [--level N] [--language NAME] [--producer treesitter]
    curate entries FILE... [--detail names|declarations|docs] [--depth N]
                           [--json] [--language NAME]

`chain` prints the structural path at a line as JSON, innermost first,
and the scopes directly inside the innermost one ("children"; the line
lies between them).
"outline" says how the scope shows in the file's outline ("open",
"closed" or null):

    {"line": 16, "chain": [
        {"address": [0, 1], "label": "if", "start": 15, "end": 17, "outline": null},
        {"address": [0], "label": "function", "start": 7, "end": 19, "outline": "closed"}
    ]}

`outline` prints the line ranges to fold so only the skeleton shows
(see curate.outline); they never overlap:

    {"folds": [{"start": 7, "end": 19}, {"start": 23, "end": 24}],
     "level": 1, "levels": 2, "heads": [7, 11, 22, 23]}

--level N folds further, one nesting level per step (level 2 in Python:
classes whole too); "levels" is how many the file has. "heads" are the
naming lines of every outline entry, for jumping between them.

A scope or fold whose naming line is not its first line also has "head"
(a decorated definition starts at its decorator; "head" is the `def`).

`entries` lists what each file defines: Python classes and functions,
Markdown headings, each with the lines it spans from first decorator to
last line. Text for reading; --json (experimental) for programs, with the
same entries and the same --detail. Nothing is cut short. A file that
cannot be read is reported on stderr and the others are still listed.

Lines are 1-based and inclusive. FILE may be "-" for stdin.
Without --language the language comes from the file suffix (.py, .md);
stdin has no suffix, so it needs --language.
The CLI only reads, compiles and serializes; structure comes from the core.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from typing import TYPE_CHECKING

from .compile import compile_scopes
from .definition import Excerpt
from .facts import Scope, ScopeSet
from .outline import outline_folds, outline_levels
from .producers.registry import UnsupportedLanguage
from .relations import chain, children

if TYPE_CHECKING:
    from .entries import Entry, FileEntries


def _read_source(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _language(args: argparse.Namespace) -> str | None:
    """--language if given, else the file suffix; None if neither tells."""
    if args.language:
        return args.language.lower()
    if args.file == "-":
        return None
    from .producers.treesitter.languages import language_for_path

    return language_for_path(args.file)


class _Fail(Exception):
    """A message for stderr and an exit code."""

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


def _compile(args: argparse.Namespace) -> tuple[ScopeSet, dict[str, str]]:
    """Read, compile and return the scopes with the language's outline kinds."""
    language = _language(args)
    if language is None:
        what = "stdin" if args.file == "-" else f"'{args.file}'"
        raise _Fail(f"cannot tell the language of {what}; pass --language", 2)

    kinds: dict[str, str] = {}
    if args.producer == "treesitter":
        from .producers.treesitter.languages import get_spec

        spec = get_spec(language)
        if spec is None:
            raise _Fail(f"no structure support for language '{language}'", 2)
        kinds = dict(spec.outline)

    errors: list[str] = []
    scopes = compile_scopes(
        source=_read_source(args.file),
        language=language,
        producer=args.producer,
        on_error=lambda e: errors.append(f"{type(e).__name__}: {e}"),
    )
    if errors:
        raise _Fail(f"producer '{args.producer}' failed: {errors[0]}", 1)
    return scopes, kinds


def _head(head: int, start: int) -> dict[str, int]:
    """`{"head": n}` when the line naming a scope is not its first line."""
    return {"head": head} if head != start else {}


def _span_json(s: Scope) -> dict[str, int]:
    return {"start": s.span.start, "end": s.span.end, **_head(s.head_line, s.span.start)}


def _cmd_chain(args: argparse.Namespace) -> int:
    scopes, kinds = _compile(args)
    path = chain(scopes, args.line)
    print(json.dumps({
        "line": args.line,
        # The scopes directly inside the innermost one: the line is between them.
        "children": [_span_json(c) for c in children(scopes, path[0])] if path else [],
        "chain": [
            {
                "address": list(s.address.parts),
                "label": s.label,
                "start": s.span.start,
                "end": s.span.end,
                "outline": kinds.get(s.label),
                **_head(s.head_line, s.span.start),
            }
            for s in path
        ],
    }))
    return 0


def _cmd_outline(args: argparse.Namespace) -> int:
    scopes, kinds = _compile(args)
    levels = outline_levels(scopes, kinds)
    level = max(1, min(args.level, levels))
    # Every outline fold starts where an entry starts.
    heads = {s.span.start: s.head for s in scopes.scopes if s.head is not None}
    entries = [s for s in scopes.scopes if s.label in kinds and s.address.depth > 0]
    print(json.dumps({
        "folds": [
            {"start": f.start, "end": f.end, **_head(heads.get(f.start, f.start), f.start)}
            for f in outline_folds(scopes, kinds, level=level)
        ],
        "level": level,
        "levels": levels,
        "heads": sorted({s.head_line for s in entries}),
    }))
    return 0


# Each level of detail includes the ones before it.
DETAILS = ("names", "declarations", "docs")


def _read_entries(path: str, language: str | None) -> tuple[str, FileEntries]:
    """One file's language and entries, or _Fail with a short message."""
    from .entries import file_entries  # not at the top: chain should not load it

    what = "stdin" if path == "-" else f"'{path}'"
    if language is None:
        raise _Fail(f"cannot tell the language of {what}; pass --language", 2)
    try:
        source = _read_source(path)
    except OSError as e:
        raise _Fail(f"cannot read {what}: {e.strerror or e}", 2) from e
    except UnicodeDecodeError as e:
        raise _Fail(f"cannot read {what}: not UTF-8", 2) from e
    try:
        return language, file_entries(source=source, language=language)
    except UnsupportedLanguage as e:
        raise _Fail(f"{what}: {e}", 2) from e
    except Exception as e:
        raise _Fail(f"{what}: {type(e).__name__}: {e}", 1) from e


def _cmd_entries(args: argparse.Namespace) -> int:
    if args.file.count("-") > 1:
        raise _Fail("stdin (-) can only be read once", 2)
    if isinstance(sys.stdout, io.TextIOWrapper):
        # A terminal that is not UTF-8 gets escapes instead of a traceback.
        sys.stdout.reconfigure(errors="backslashreplace")
    detail = DETAILS.index(args.detail)
    code = 0
    shown: list[dict[str, object]] = []
    for path in args.file:
        try:
            language, found = _read_entries(
                path, _language(argparse.Namespace(file=path, language=args.language))
            )
        except _Fail as e:
            print(f"curate: {e}", file=sys.stderr)
            code = max(code, e.code)
            continue
        if args.depth is not None:
            found = found.to_depth(args.depth)
        if args.json:
            shown.append(_entries_json(path, language, found, detail))
        else:
            print("\n".join(_entries_text(path, found, detail)))
    if args.json:
        print(json.dumps({"experimental": True, "files": shown}))
    return code


def _excerpt_json(e: Excerpt, **text: str) -> dict[str, object]:
    return {"start": list(e.start), "end": list(e.end), **text}


def _entries_json(path: str, language: str, found: FileEntries, detail: int) -> dict[str, object]:
    def one(e: Entry) -> dict[str, object]:
        out: dict[str, object] = {
            "kind": e.kind,
            "name": e.name,
            "qualname": list(e.qualname) if e.qualname else None,
            "parent": e.parent,
            "start": e.span.start,
            "end": e.span.end,
            **_head(e.head, e.span.start),
        }
        if detail >= 1:
            d = e.declaration
            out["declaration"] = _excerpt_json(d, text=d.text) if d else None
        if detail >= 2:
            out["doc"] = _excerpt_json(e.doc, summary=e.doc.summary) if e.doc else None
        return out

    out: dict[str, object] = {
        "file": path,
        "language": language,
        "lines": found.lines,
        "incomplete": found.incomplete,
    }
    if detail >= 2:
        out["doc"] = _excerpt_json(found.doc, summary=found.doc.summary) if found.doc else None
    out["entries"] = [one(e) for e in found.entries]
    return out


def _safe(text: str) -> str:
    """What would break a line or a terminal escaped: control characters, surrogates."""
    import unicodedata

    return "".join(
        c if c == "\t" or unicodedata.category(c) not in ("Cc", "Cs", "Zl", "Zp")
        else c.encode("unicode_escape").decode("ascii")
        for c in text
    )


def _entries_text(path: str, found: FileEntries, detail: int) -> list[str]:
    note = "  (incomplete: parse errors, entries may be missing or wrong)" if found.incomplete else ""
    out = [f"{_safe(path)}  {found.lines} lines{note}"]
    if detail >= 2:
        if found.doc:
            out += [f"| {_safe(line)}" for line in found.doc.summary.split("\n")]
        elif found.can_have_doc:
            out.append("(no docstring)")

    ranges = [f"{e.span.start}-{e.span.end}" for e in found.entries]
    width = max(map(len, ranges), default=0)
    for e, lines in zip(found.entries, ranges):
        pad = "  " * e.depth
        shown = [f"{e.kind} {e.name or '(unnamed)'}"]
        if detail >= 1 and e.declaration:
            shown = _dedent(e.declaration)
        if detail >= 2 and e.doc:
            shown += [f"| {line}" for line in e.doc.summary.split("\n")]
        out += [
            f"{lines if i == 0 else '':<{width}}  {pad}{_safe(line)}"
            for i, line in enumerate(shown)
        ]
    return out


def _dedent(declaration: Excerpt) -> list[str]:
    """The declaration's lines, with the indentation of its first one removed."""
    first, *rest = declaration.text.split("\n")
    column = declaration.start[1]
    return [first] + [
        line[column:] if not line[:column].strip() else line for line in rest
    ]


def _depth(value: str) -> int:
    n = int(value)
    if n < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return n


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="curate")
    sub = parser.add_subparsers(dest="command", required=True)

    p_chain = sub.add_parser("chain", help="structural path at a line, innermost first")
    p_chain.add_argument("file", help='source file, or "-" for stdin')
    p_chain.add_argument("--line", type=int, required=True, help="1-based line")
    p_chain.add_argument("--language", help="e.g. python, markdown (default: from the file suffix)")
    p_chain.add_argument("--producer", default="treesitter")
    p_chain.set_defaults(func=_cmd_chain)

    p_outline = sub.add_parser("outline", help="line ranges to fold for the file's outline")
    p_outline.add_argument("file", help='source file, or "-" for stdin')
    p_outline.add_argument("--language", help="e.g. python, markdown (default: from the file suffix)")
    p_outline.add_argument("--producer", default="treesitter")
    p_outline.add_argument(
        "--level",
        type=int,
        default=1,
        help="1: the outline; each step folds one nesting level more (default: 1)",
    )
    p_outline.set_defaults(func=_cmd_outline)

    p_entries = sub.add_parser("entries", help="what files define: names, line ranges, declarations, docs")
    p_entries.add_argument("file", nargs="+", metavar="FILE", help='source files; "-" for stdin')
    p_entries.add_argument(
        "--detail",
        choices=DETAILS,
        default="declarations",
        help="names; declarations as written (default); docs: also each docstring's first paragraph",
    )
    p_entries.add_argument(
        "--depth",
        type=_depth,
        help="nesting levels to list; 0: only the files, 1: top-level entries (default: all)",
    )
    p_entries.add_argument("--json", action="store_true", help="JSON (experimental: may change)")
    p_entries.add_argument("--language", help="for every FILE (default: from each file suffix)")
    p_entries.set_defaults(func=_cmd_entries)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except _Fail as e:
        print(f"curate: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    raise SystemExit(main())
