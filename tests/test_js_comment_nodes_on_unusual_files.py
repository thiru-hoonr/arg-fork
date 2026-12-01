"""Unusual or broken JavaScript files still parse, and their comments are found (SYN-F-616).

Each case names the comments a reader sees, by first and last line, and how many of them
document the code below. A broken file keeps whatever comments tree-sitter can still see.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

import pytest

from code_review_graph.parser import CodeParser


class Case(NamedTuple):
    source: bytes
    comment_lines: list[tuple[int, int]]
    documents: int
    file_name: str = "leads.js"


CASES = {
    "empty": Case(b"", [], 0),
    "only-a-comment": Case(b"// just a comment", [(1, 1)], 0),
    "no-final-newline": Case(b"// a\nconst f = () => {}", [(1, 1)], 1),
    "windows-line-endings": Case(b"// a\r\n// b\r\nconst f = () => {};\r\n", [(1, 2)], 1),
    "byte-order-mark": Case(b"\xef\xbb\xbf// a\nconst f = () => {};\n", [(1, 1)], 1),
    "shebang": Case(b"#!/usr/bin/env node\n// a\nconst f = () => {};\n", [(2, 2)], 1),
    "invalid-utf8": Case(b"// caf\xe9 \xff\xfe\nconst f = () => {};\n", [(1, 1)], 1),
    "syntax-error": Case(b"// a\nconst f = (( => {;\n// b\nfunction g() {}\n", [(1, 1), (3, 3)], 1),
    "unclosed-block-comment": Case(b"/* never closed\nconst f = () => {};\n", [], 0),
    "comment-inside-template": Case(b"const s = `// not ${/* yes */ 1}`;\n", [(1, 1)], 0),
    "slashes-inside-regex": Case(
        b"const r = /\\/\\/ not/;\n// yes\nfunction f() {}\n", [(2, 2)], 1,
    ),
    # One arrow per line: 2,000 functions starting on one line would make it a minified bundle.
    "deep-nesting": Case(
        b"const f = () => {\n" * 2000 + b"// deep\nconst g = 1;\n" + b"};" * 2000,
        [(2001, 2001)], 0,
    ),
    "five-megabyte-comment": Case(b"/*" + b"x" * 5_000_000 + b"*/\nfunction f() {}\n", [(1, 1)], 1),
    "decorator-at-end-of-file": Case(b"// a\n@Dec()\n", [(1, 1)], 0, file_name="leads.ts"),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_unusual_file_keeps_its_comments(tmp_path: Path, name: str) -> None:
    case = CASES[name]
    path = tmp_path / case.file_name
    path.write_bytes(case.source)

    nodes, edges = CodeParser(tmp_path).parse_file(path)
    comment_lines = sorted((n.line_start, n.line_end) for n in nodes if n.kind == "Comment")
    documents = sum(edge.kind == "DOCUMENTS" for edge in edges)

    assert (comment_lines, documents) == (case.comment_lines, case.documents)
