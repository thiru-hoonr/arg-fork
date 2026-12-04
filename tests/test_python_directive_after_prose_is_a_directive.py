"""A Python comment with a tool directive after its prose is a directive, and stands alone.

crg 2.4.0's comment pass matched a directive only at the start of a comment, so
``x = f(price)  # money field not supported by mypy # noqa: E501`` was a doc comment. Now a
directive after any ``#`` of the comment makes it a directive, which never merges with the
comments around it.
"""

from __future__ import annotations

from textwrap import dedent

from code_review_graph.parser import CodeParser


def test_a_directive_after_prose_on_the_same_line_or_inside_a_block_is_a_directive(tmp_path):
    path = tmp_path / "leads.py"
    path.write_bytes(dedent("""\
        x = f(price)  # money field not supported by mypy # noqa: E501
        # one
        # two  # type: ignore
        # three
    """).encode())

    nodes, _ = CodeParser(tmp_path).parse_file(path)

    comments = [n for n in nodes if n.kind == "Comment"]
    assert sorted((n.line_start, n.line_end, n.extra["role"]) for n in comments) == [
        (1, 1, "directive"), (2, 2, "doc"), (3, 3, "directive"), (4, 4, "doc"),
    ]
