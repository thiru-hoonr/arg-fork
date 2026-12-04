"""A comment's ``extra["text"]`` uses \\n line breaks and no \\r, whatever the line endings.

A Windows checkout (``core.autocrlf=true``) gives every line a \\r\\n ending. tree-sitter's Python
comment keeps the \\r, and a multi-line comment or docstring spans the \\r\\n between its lines.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from code_review_graph.parser import CodeParser


def _texts(tmp_path: Path, name: str, source: str, newline: str) -> dict[int, str]:
    """Parse a file with the given line ending; return {line: text} of comments and docstrings."""
    path = tmp_path / name
    path.write_bytes(source.replace("\n", newline).encode())
    nodes, _ = CodeParser(tmp_path).parse_file(path)
    return {
        node.line_start: node.extra["text"]
        for node in nodes if node.kind in ("Comment", "Docstring")
    }


PYTHON = '''class Lead:
    # Loads a lead.
    #   Raises if missing.
    def load(self):
        """Load it.

        More."""
        return 1  # one
'''

JAVASCRIPT = """/**
 * Loads a lead.
 */
function load() {
  return 1; // one
}
"""


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_python_comment_and_docstring_text_has_newline_breaks_only(tmp_path, newline):
    texts = _texts(tmp_path, "leads.py", PYTHON, newline)

    assert texts == {
        2: "# Loads a lead.\n    #   Raises if missing.",
        5: '"""Load it.\n\n        More."""',
        8: "# one",
    }


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_javascript_comment_text_has_newline_breaks_only(tmp_path, newline):
    texts = _texts(tmp_path, "leads.js", JAVASCRIPT, newline)

    assert texts == {1: "/**\n * Loads a lead.\n */", 5: "// one"}
