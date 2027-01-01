"""Source text addressed by tree-sitter points (row, byte column)."""

from __future__ import annotations

from typing import Any, Optional

from ...definition import Excerpt


class SourceText:
    """
    The source as tree-sitter sees it: UTF-8 bytes, rows split on newline.

    Rows are split on "\\n" only. str.splitlines would also split on form
    feeds and U+2028, and every later line number would be wrong.
    """

    def __init__(self, source: str) -> None:
        self.data = source.encode("utf-8", errors="replace")
        if not self.data.endswith(b"\n"):
            # The Markdown grammar drops a heading that the file ends in.
            self.data += b"\n"
        self._rows = self.data.split(b"\n")

    def excerpt(self, first: Any, last: Optional[Any] = None) -> Excerpt:
        """
        From the start of node `first` to the end of node `last` (default:
        the same node), verbatim. Line breaks after the text are left out:
        a Markdown heading's node ends at the start of the next row.
        """
        (row, column), (end_row, end_column) = first.start_point, (last or first).end_point
        while end_column == 0 and end_row > row:
            end_row -= 1
            end_column = len(self._rows[end_row].removesuffix(b"\r"))

        rows = self._rows[row:end_row + 1]
        if end_row == row:
            text = rows[0][column:end_column]
        else:
            text = b"\n".join([rows[0][column:], *rows[1:-1], rows[-1][:end_column]])
        return Excerpt(
            start=(row + 1, self._characters(row, column)),
            end=(end_row + 1, self._characters(end_row, end_column)),
            text=text.decode("utf-8", errors="replace"),
        )

    def _characters(self, row: int, column: int) -> int:
        """A byte column as a count of code points."""
        return len(self._rows[row][:column].decode("utf-8", errors="replace"))
