"""Entries with the real grammars: names, positions, declarations, docs."""
from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

pytest.importorskip("tree_sitter_python")
pytest.importorskip("tree_sitter_markdown")

from curate import UnsupportedLanguage, compile_scopes, file_entries  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
pytestmark = pytest.mark.treesitter


def py(source):
    return file_entries(source=source, language="python")


def md(source):
    return file_entries(source=source, language="markdown")


def only(found):
    (entry,) = found.entries
    return entry


def at(source, excerpt):
    """The source between an excerpt's positions, sliced as documented."""
    lines = source.split("\n")
    (l1, c1), (l2, c2) = excerpt.start, excerpt.end
    if l1 == l2:
        return lines[l1 - 1][c1:c2]
    return "\n".join([lines[l1 - 1][c1:], *lines[l1:l2 - 1], lines[l2 - 1][:c2]])


def test_python_fixture():
    found = py((FIXTURES / "python_minimal.py").read_text())
    assert [(e.kind, e.qualname, e.span.start, e.span.end) for e in found.entries] == [
        ("function", ("top",), 7, 19),
        ("function", ("top", "inner"), 11, 13),
        ("class", ("C",), 22, 24),
        ("function", ("C", "m"), 23, 24),
    ]
    assert found.entries[0].doc.text == "doc"
    assert found.can_have_doc and found.doc is None and not found.incomplete


def test_decorators_are_in_the_span_and_the_declaration():
    source = (ROOT / "examples" / "orders.py").read_text()
    entries = {e.qualname: e for e in py(source).entries}
    order, total = entries[("Order",)], entries[("Order", "total")]
    assert (order.span.start, order.span.end, order.head) == (13, 41, 14)
    assert (total.span.start, total.span.end, total.head) == (30, 33, 31)
    assert total.declaration.text == "@property\n    def total(self) -> float:"


@pytest.mark.parametrize("header", [
    "def enabled(user: User) -> bool:",
    "def räknare(å: 'Ö😀' = {'é': 1}['é']) -> dict[str, int]:",
    "async def f[T: int](x: T, *a: T, k: slice = s[1:2]) -> T:",
    "class C(Base, metaclass=M):",
    "def f(a=lambda x: x):",
])
@pytest.mark.parametrize("indent", ["", "    "])
def test_a_one_line_body_is_not_in_the_declaration(header, indent):
    line = f"{indent}{header} return_ = 'é'"
    source = f"if x:\n{line}\n" if indent else f"{line}\n"
    entry = only(py(source))
    assert entry.declaration.text == header
    assert entry.declaration.end[1] == len(indent + header)
    assert at(source, entry.declaration) == header


def test_a_declaration_over_many_lines_is_whole():
    header = '@dec(\n    "é"\n)\n# why\n@other\ndef f(\n    a: int,  # note: colon\n    b: str = "x:y",\n) -> dict[\n    str, int\n]:'
    source = f"{header}  # trailing\n    pass\n"
    entry = only(py(source))
    assert entry.declaration.text == header == at(source, entry.declaration)
    assert (entry.span.start, entry.head, entry.span.end) == (1, 6, 12)


def test_form_feed_and_line_separator_do_not_shift_lines():
    source = 's = "a\u2028b"\n\x0c\ndef f(): pass\n'
    entry = only(py(source))
    assert entry.span.start == 3
    assert at(source, entry.declaration) == "def f():"


def test_overloads_and_property_setters_are_separate_entries():
    source = (
        "class A:\n"
        "    @property\n    def x(self): ...\n"
        "    @x.setter\n    def x(self, v): ...\n"
    )
    assert [(e.qualname, e.span.start) for e in py(source).entries] == [
        (("A",), 1), (("A", "x"), 2), (("A", "x"), 4),
    ]


DOCSTRING_CASES = [
    '"""Doc."""\n',
    '# comment\n\n"Doc."\n',
    'from __future__ import annotations\n"""Not one."""\n',
    'import os\n"""Not one."""\n',
    '# only a comment\n',
    '',
    '""\n',
    '"a" "b"\n',
    '("a"\n "b")\n',
    '("a")  # c\n',
    '"a"; x = 1\n',
    '"a",\n',
    '("a",)\n',
    'f"a"\n',
    'b"a"\n',
    '"a" + "b"\n',
    '"a".strip()\n',
    'r"\\d"\n',
    '"\\d \\x41 \\N{BULLET}"\n',
    'x = "a"\n',
    '"""\n    First\n    paragraph.\n\n      Indented.\n    """\n',
]


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("body", DOCSTRING_CASES)
def test_docstrings_are_what_python_says(body):
    def text(excerpt):
        return excerpt.text if excerpt else None

    assert text(py(body).doc) == ast.get_docstring(ast.parse(body))

    if "__future__" not in body:
        inner = "".join(f"    {line}" for line in body.splitlines(True)) + "\n    pass\n"
        for header in ("def f():\n", "class C:  # c\n"):
            node = ast.parse(header + inner).body[0]
            assert text(only(py(header + inner)).doc) == ast.get_docstring(node)


def test_docstring_on_the_header_line():
    source = 'def é(): "dö"; x = 1\n'
    entry = only(py(source))
    assert entry.declaration.text == "def é():"
    assert (entry.doc.text, at(source, entry.doc)) == ("dö", '"dö"')


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("path", sorted(ROOT.glob("src/**/*.py")), ids=lambda p: str(p.relative_to(ROOT)))
def test_own_sources_agree_with_ast(path):
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    found = py(source)
    assert not found.incomplete
    assert (found.doc.text if found.doc else None) == ast.get_docstring(tree)

    want = sorted(
        (min([n.lineno, *(d.lineno for d in n.decorator_list)]), n.end_lineno, n.lineno, n.name, ast.get_docstring(n))
        for n in ast.walk(tree)
        if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    )
    assert want == [
        (e.span.start, e.span.end, e.head, e.name, e.doc.text if e.doc else None) for e in found.entries
    ]
    for e in found.entries:  # the declaration is a complete header
        ast.parse(inspect.cleandoc(" " * e.declaration.start[1] + e.declaration.text) + " pass")


@pytest.mark.parametrize("source", ["def f(x)\n    return 1\n", "def g(:\n    pass\n", "class\n"])
def test_syntax_errors_are_reported(source):
    assert py(source).incomplete


def test_what_still_parses_next_to_an_error_is_listed():
    found = py("def ok():\n    pass\n\ndef broken(\n")
    assert found.incomplete
    assert found.entries[0].qualname == ("ok",)


def test_markdown_fixture_agrees_with_chain():
    source = (FIXTURES / "markdown_minimal.md").read_text()
    found = md(source)
    assert [(e.kind, e.qualname, e.span.start, e.span.end) for e in found.entries] == [
        ("h1", ("Title",), 1, 16),
        ("h2", ("Title", "Install"), 5, 12),
        ("h3", ("Title", "Install", "From source"), 9, 12),
        ("h2", ("Title", "Usage"), 13, 16),
        ("h1", ("Appendix",), 17, 19),
    ]
    assert not found.can_have_doc and all(e.doc is None for e in found.entries)


@pytest.mark.parametrize("name", ["README.md", "docs/VISION.md", "docs/DESIGN.md", "docs/PITFALLS.md", "examples/orders.md"])
def test_markdown_sections_are_the_scopes_chain_uses(name):
    source = (ROOT / name).read_text(encoding="utf-8")
    scopes = compile_scopes(source=source, language="markdown", producer="treesitter").scopes
    assert [(e.kind, e.span) for e in md(source).entries] == [
        (s.label, s.span) for s in scopes if s.label not in ("root", "section")
    ]


def test_underlined_headings_get_their_sections():
    source = "intro\n\nTitle\n=====\n\ntext\n\nSub\n---\n\ntext\n\n### Deep\n\nNext\n====\n"
    assert [(e.kind, e.qualname, e.span.start, e.span.end, e.declaration.text) for e in md(source).entries] == [
        ("h1", ("Title",), 3, 14, "Title\n====="),
        ("h2", ("Title", "Sub"), 8, 14, "Sub\n---"),
        ("h3", ("Title", "Sub", "Deep"), 13, 14, "### Deep"),
        ("h1", ("Next",), 15, 16, "Next\n===="),
    ]


@pytest.mark.parametrize("heading, name", [
    ("# A `b` [c](d)", "A `b` [c](d)"),
    ("## Closed ##", "Closed"),
    ("# C#", "C#"),
    ("# å 😀", "å 😀"),
    ("#", None),
    ("two\nlines\n===", "two lines"),
])
def test_heading_names(heading, name):
    entry = only(md(f"{heading}\n\ntext\n"))
    assert (entry.name, entry.declaration.text) == (name, heading)


def test_what_is_not_a_section_heading():
    assert md("```\n# code\n```\n\n- # item\n\n> # quote\n").entries == ()
    assert only(md("---\ntitle: x\n---\n\n# A\n")).span.start == 5


def test_unknown_language_is_not_an_empty_file():
    with pytest.raises(UnsupportedLanguage, match="cobol"):
        file_entries(source="", language="cobol")


@pytest.mark.parametrize("source", ["# A", "# A ##", "A\n===", "# A\n\nB\n---", "# A\n#", "text\n\n## End", "# A\n\ntext", "# A\r\n\r\nB\r\n---"])
def test_a_missing_final_newline_changes_nothing(source):
    found = md(source)
    assert found == md(source + "\n")
    assert found.entries and not found.incomplete
    assert found.entries[-1].span.end == found.lines
    assert not any(e.declaration.text.endswith("\r") for e in found.entries)


def test_python_without_a_final_newline():
    assert py("def f(): 'd'") == py("def f(): 'd'\n")


def test_a_broken_header_does_not_borrow_another_ones_colon():
    found = py("class A\n  def f(self): pass\n")
    assert found.incomplete
    assert all("def f" not in e.declaration.text for e in found.entries if e.declaration)
