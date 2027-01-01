from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

pytest.importorskip("tree_sitter_python")
pytest.importorskip("tree_sitter_markdown")

from curate.__main__ import main  # noqa: E402
from curate.producers.registry import PRODUCERS  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
FIXTURE = str(FIXTURES / "python_minimal.py")
MARKDOWN = str(FIXTURES / "markdown_minimal.md")
pytestmark = pytest.mark.treesitter

SOURCE = '''\
"""Module
doc.

More.
"""
class A:
    @dec
    def f(
        self,
    ) -> int: return 1

    def g(self):
        """Gee."""
'''


@pytest.fixture
def run(monkeypatch, capsys):
    def call(*args, stdin=None):
        if stdin is not None:
            monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
        code = main(["entries", *args])
        out = capsys.readouterr()
        return code, out.out, out.err
    return call


def test_text_shows_declarations_by_default(run):
    assert run("-", "--language", "python", stdin=SOURCE) == (0, """\
-  13 lines
6-13   class A:
7-10     @dec
         def f(
             self,
         ) -> int:
12-13    def g(self):
""", "")


def test_text_names(run):
    assert run("-", "--language", "python", "--detail", "names", stdin=SOURCE)[1] == """\
-  13 lines
6-13   class A
7-10     function f
12-13    function g
"""


def test_text_docs(run):
    out = run("-", "--language", "python", "--detail", "docs", stdin=SOURCE)[1]
    assert out.startswith("-  13 lines\n| Module\n| doc.\n6-13   class A:\n")
    assert out.endswith("12-13    def g(self):\n         | Gee.\n")


def test_several_files_and_depth_0_give_an_overview(run):
    code, out, _ = run(FIXTURE, MARKDOWN, "--depth", "0", "--detail", "docs")
    assert code == 0
    assert out == f"{FIXTURE}  24 lines\n(no docstring)\n{MARKDOWN}  19 lines\n"


def test_json_contract(run):
    code, out, _ = run("-", "--json", "--language", "python", "--detail", "docs", stdin=SOURCE)
    assert code == 0
    data = json.loads(out)
    assert data["experimental"] is True
    (file,) = data["files"]
    entries = file.pop("entries")
    assert file == {
        "file": "-", "language": "python", "lines": 13, "incomplete": False,
        "doc": {"start": [1, 0], "end": [5, 3], "summary": "Module\ndoc."},
    }
    assert entries[1] == {
        "kind": "function", "name": "f", "qualname": ["A", "f"], "parent": 0,
        "start": 7, "end": 10, "head": 8,
        "declaration": {
            "start": [7, 4], "end": [10, 13],
            "text": "@dec\n    def f(\n        self,\n    ) -> int:",
        },
        "doc": None,
    }
    assert entries[2]["doc"] == {"start": [13, 8], "end": [13, 18], "summary": "Gee."}


def test_json_follows_detail_and_depth(run):
    file = json.loads(run(FIXTURE, "--json", "--detail", "names", "--depth", "1")[1])["files"][0]
    assert "doc" not in file
    assert file["entries"] == [
        {"kind": "function", "name": "top", "qualname": ["top"], "parent": None, "start": 7, "end": 19},
        {"kind": "class", "name": "C", "qualname": ["C"], "parent": None, "start": 22, "end": 24},
    ]


def test_bad_files_are_reported_and_the_rest_still_listed(run, tmp_path):
    latin = tmp_path / "latin.py"
    latin.write_bytes(b"# \xe5\n")
    unknown = tmp_path / "notes.xyz"
    unknown.write_text("x\n")
    code, out, err = run(str(tmp_path / "gone.py"), str(latin), str(unknown), str(tmp_path), FIXTURE)
    assert code == 2
    assert out.startswith(f"{FIXTURE}  24 lines\n")
    assert len(err.splitlines()) == 4
    assert "gone.py': No such file" in err and "latin.py': not UTF-8" in err
    assert "notes.xyz" in err and "pass --language" in err


def test_unknown_language_and_stdin_twice_are_errors(run):
    assert run("-", "--language", "lua", stdin="")[0] == 2
    assert run("-", stdin="")[0] == 2
    assert run("-", "-", "--language", "python", stdin="")[0] == 2


def test_a_failing_producer_exits_1(run, monkeypatch):
    def fail(*, source, language):
        raise RuntimeError("boom")

    monkeypatch.setitem(PRODUCERS, "treesitter-definitions", lambda: fail)
    code, _, err = run(FIXTURE)
    assert code == 1 and "boom" in err


def test_syntax_errors_are_marked(run):
    source = "def f(:\n    pass\n"
    assert "incomplete" in run("-", "--language", "python", stdin=source)[1]
    assert json.loads(run("-", "--json", "--language", "python", stdin=source)[1])["files"][0]["incomplete"]


def test_control_characters_do_not_reach_the_terminal(run):
    source = 'def f():\n    "a\\x1b[31m \\ud800 é"\n'
    out = run("-", "--language", "python", "--detail", "docs", stdin=source)[1]
    assert "| a\\x1b[31m \\ud800 é\n" in out


def test_negative_depth_is_refused(run):
    with pytest.raises(SystemExit) as e:
        run(FIXTURE, "--depth", "-1")
    assert e.value.code == 2


def test_a_terminal_without_utf8_gets_escapes():
    import os
    import subprocess
    import sys

    done = subprocess.run(
        [sys.executable, "-m", "curate", "entries", "-", "--language", "python"],
        input="def f(x='å\u2028'): pass\n".encode(), capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "utf-8:strict"},
    )
    assert done.stdout.decode().splitlines()[1] == "1-1  def f(x='å\\u2028'):"
    done = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.stdout.reconfigure(encoding='ascii');"
         "from curate.__main__ import main; sys.exit(main(['entries', sys.argv[1]]))",
         str(FIXTURES / "unicode.py")],
        capture_output=True,
    )
    assert (done.returncode, done.stdout.splitlines()[1]) == (0, b"1-2  def r\\xe4kna():")
