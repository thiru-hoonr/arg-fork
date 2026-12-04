"""Every Python comment is a ``Comment`` node and every docstring a ``Docstring`` node.

The same shape as the JavaScript comments (``test_js_comment_nodes.py``): each is contained by its
file, and an own-line comment ``DOCUMENTS`` the def or class below it. Python adds:
- own-line ``#`` lines merge only at one indentation;
- directives, license headers and commented-out code document nothing (``extra["role"]``);
- a module-level comment that documents no code documents the file;
- a comment above an UPPER_CASE constant documents the constant, which has no node yet;
- a docstring documents the module (the file), class or def it opens.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

from code_review_graph.graph import qualified_name_of
from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo

FILE = "<file>"


def _parse(tmp_path: Path, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    path = tmp_path / "leads.py"
    path.write_bytes(dedent(source).lstrip("\n").encode())  # bytes: no \r\n on Windows
    return CodeParser(tmp_path).parse_file(path)


def _of_kind(nodes: list[NodeInfo], kind: str) -> list[NodeInfo]:
    return sorted((node for node in nodes if node.kind == kind), key=lambda node: node.line_start)


def _comment_lines(nodes: list[NodeInfo]) -> list[tuple[int, int]]:
    return [(node.line_start, node.line_end) for node in _of_kind(nodes, "Comment")]


def _comment_on(nodes: list[NodeInfo], line: int) -> NodeInfo:
    starting_on_line = [node for node in _of_kind(nodes, "Comment") if node.line_start == line]
    assert len(starting_on_line) == 1, (
        f"expected one comment starting on line {line}, comments found: {_comment_lines(nodes)}"
    )
    return starting_on_line[0]


def _documented(nodes: list[NodeInfo], edges: list[EdgeInfo]) -> set[tuple[int, str]]:
    """Return (comment or docstring line, name of what it documents); the file is <file>."""
    names = {qualified_name_of(node): FILE if node.kind == "File" else node.name for node in nodes}
    lines = {
        qualified_name_of(node): node.line_start
        for node in nodes if node.kind in ("Comment", "Docstring")
    }
    return {(lines[edge.source], names[edge.target]) for edge in edges if edge.kind == "DOCUMENTS"}


def _roles(nodes: list[NodeInfo]) -> list[tuple[int, str]]:
    return [(node.line_start, node.extra["role"]) for node in _of_kind(nodes, "Comment")]


# Comment nodes


def test_each_hash_comment_is_a_comment_node_and_hashes_in_strings_are_not(tmp_path):
    nodes, _ = _parse(tmp_path, """
        url = "http://x.com/#top"
        msg = f"{url} # still a string"  # a real comment
    """)

    assert _comment_lines(nodes) == [(2, 2)]
    assert _comment_on(nodes, 2).name == "comment@2:34"


def test_consecutive_own_line_comments_are_one_comment_node(tmp_path):
    nodes, _ = _parse(tmp_path, """
        # Retry settings.
        # Values are in seconds.
        TIMEOUT = 30
    """)

    assert _comment_lines(nodes) == [(1, 2)]


def test_blank_line_splits_comments_into_two_nodes(tmp_path):
    nodes, _ = _parse(tmp_path, """
        # First part.

        # Second part.
        x = 1
    """)

    assert _comment_lines(nodes) == [(1, 1), (3, 3)]


def test_end_of_line_comment_is_not_merged_with_the_comment_below(tmp_path):
    nodes, _ = _parse(tmp_path, """
        x = 1  # end-of-line
        # next line
        y = 2
    """)

    assert _comment_lines(nodes) == [(1, 1), (2, 2)]


def test_comments_at_different_indentation_are_not_merged(tmp_path):
    nodes, _ = _parse(tmp_path, """
        def f():
            return 1
            # end of f
        # about g
        def g():
            pass
    """)

    assert _comment_lines(nodes) == [(3, 3), (4, 4)]


def test_comment_text_is_kept_whole(tmp_path):
    nodes, _ = _parse(tmp_path, """
        # Loads a lead.
        # Raises if it is missing.
        def load():
            pass
    """)

    assert _comment_on(nodes, 1).extra["text"] == "# Loads a lead.\n# Raises if it is missing."


def test_file_contains_every_comment_and_docstring(tmp_path):
    nodes, edges = _parse(tmp_path, '''
        """Lead helpers."""
        # About load.
        def load():
            """Load a lead."""
            return 1  # one
    ''')
    [file_node] = _of_kind(nodes, "File")

    contained = {
        edge.target for edge in edges
        if edge.kind == "CONTAINS" and edge.source == qualified_name_of(file_node)
    }
    documentation = _of_kind(nodes, "Comment") + _of_kind(nodes, "Docstring")
    assert len(documentation) == 4
    assert {qualified_name_of(node) for node in documentation} <= contained


# Roles


def test_directives_stand_alone_and_document_nothing(tmp_path):
    nodes, edges = _parse(tmp_path, """
        #!/usr/bin/env python3
        # -*- coding: utf-8 -*-
        # pylint: disable=invalid-name
        # Loads a lead.
        def load():
            import os  # noqa: F401
            x = f()  # type: ignore
            # fmt: off
    """)

    assert _roles(nodes) == [
        (1, "directive"), (2, "directive"), (3, "directive"), (4, "doc"),
        (6, "directive"), (7, "directive"), (8, "directive"),
    ]
    assert _documented(nodes, edges) == {(4, "load")}


def test_license_header_documents_nothing_and_a_comment_after_it_documents_as_usual(tmp_path):
    nodes, edges = _parse(tmp_path, """
        # Part of Odoo. See LICENSE file for full copyright and licensing details.

        # The checks below.
        def check():
            pass
    """)

    assert _roles(nodes) == [(1, "license"), (3, "doc")]
    assert _documented(nodes, edges) == {(3, "check")}


def test_commented_out_code_documents_nothing_but_prose_that_parses_does(tmp_path):
    nodes, edges = _parse(tmp_path, """
        from leads import load
        # if retry:
        #     load(lead)

        # Wallis-et-Futuna, GMT+12, moved in 2.0, R (receiver)

        # OIN: 20-digit

        # Returns the lead.
        def g():
            pass
    """)

    assert _roles(nodes) == [(2, "commented-out code"), (5, "doc"), (7, "doc"), (9, "doc")]
    assert _documented(nodes, edges) == {(5, "g"), (7, "g"), (9, "g")}


# What a comment documents


def test_comment_documents_the_def_or_class_below_across_blank_lines(tmp_path):
    nodes, edges = _parse(tmp_path, """
        # Loads a lead.


        def load():
            pass

        # A sales lead.
        class Lead:
            # The lead's display name.
            def name(self):
                pass
    """)

    assert _documented(nodes, edges) == {(1, "load"), (7, "Lead"), (9, "name")}


def test_comment_above_and_between_decorators_documents_the_decorated_code(tmp_path):
    nodes, edges = _parse(tmp_path, """
        # Cached view.
        @cache
        # Route for the home page.
        @route("/")
        def home():
            pass

        @cache  # end-of-line on a decorator
        def other():
            pass
    """)

    assert _documented(nodes, edges) == {(1, "home"), (3, "home")}


def test_comment_inside_a_body_documents_the_nested_def_below_it(tmp_path):
    nodes, edges = _parse(tmp_path, """
        def outer():
            # The inner helper: on the body's first line, outside the body's block.
            def inner():
                pass
            x = 1
            # The second helper.
            def second():
                pass
            return inner
    """)

    assert _documented(nodes, edges) == {(2, "inner"), (6, "second")}


def test_comment_documents_nothing_when_code_below_is_not_a_def_or_is_missing(tmp_path):
    nodes, edges = _parse(tmp_path, """
        def load():
            # Fetch it.
            value = fetch()
            return value
            # Last in the body.
    """)

    assert _documented(nodes, edges) == set()


def test_end_of_line_comment_documents_nothing(tmp_path):
    nodes, edges = _parse(tmp_path, """
        x = 1  # about x
        def f():
            pass
    """)

    assert _documented(nodes, edges) == set()


def test_trailing_comment_indented_inside_a_def_does_not_document_the_next_def(tmp_path):
    nodes, edges = _parse(tmp_path, """
        def g():
            return 1
            # trailing note inside g
        def h():
            pass
    """)

    assert _documented(nodes, edges) == set()


def test_module_level_comment_that_documents_no_code_documents_the_file(tmp_path):
    nodes, edges = _parse(tmp_path, """
        # Lead helpers.

        import os

        if ready:
            start()
        # about the else branch
        else:
            def wait():
                pass

        class A:
            x = 1
            # nothing below in A
    """)

    assert _documented(nodes, edges) == {(1, FILE), (7, FILE)}


def test_comments_inside_an_expression_document_nothing(tmp_path):
    nodes, edges = _parse(tmp_path, """
        @pytest.mark.parametrize("x", [
            # the first case
            1,
        ])
        # between decorators
        @slow
        def test_x(x):
            pass

        CONFIG = {
            # the host
            "host": "x",
        }
    """)

    assert _documented(nodes, edges) == {(5, "test_x")}


def test_comment_above_a_constant_documents_neither_code_nor_the_file(tmp_path):
    nodes, edges = _parse(tmp_path, """
        # Seconds before a retry.
        TIMEOUT: int = 30
        # Both upper case.
        X = Y = 0
        # Lower case: not a constant.
        timeout = 30
        # Unpacked: not a constant.
        A, B = 1, 2
    """)

    # the constants have no node yet; the other two are module-level comments above no code
    assert _documented(nodes, edges) == {(5, FILE), (7, FILE)}


# Enclosing


def test_comment_records_the_innermost_def_or_class_it_sits_in(tmp_path):
    nodes, _ = _parse(tmp_path, """
        # module level
        class A:
            def m(self):
                # in m
                return 1
                # trailing, still in m

            # back in A
    """)

    enclosing = {
        node.line_start: node.extra.get("enclosing", "").rsplit("::", 1)[-1]
        for node in _of_kind(nodes, "Comment")
    }
    assert enclosing == {1: "", 4: "A.m", 6: "A.m", 8: "A"}


# Docstrings


def test_docstrings_are_nodes_that_document_their_module_class_or_def(tmp_path):
    nodes, edges = _parse(tmp_path, '''
        """Lead utilities."""

        class Lead:
            """A sales lead."""

            def load(self):
                # comments do not stop a docstring
                """Load the lead."""
                """Just a string, not a docstring."""
    ''')

    docstrings = _of_kind(nodes, "Docstring")
    assert [(node.name, node.extra["text"]) for node in docstrings] == [
        ("docstring@1:1", '"""Lead utilities."""'),
        ("docstring@4:5", '"""A sales lead."""'),
        ("docstring@8:9", '"""Load the lead."""'),
    ]
    assert {(line, name) for line, name in _documented(nodes, edges) if line in (1, 4, 8)} == {
        (1, FILE), (4, "Lead"), (8, "load"),
    }


def test_f_strings_and_bytes_are_not_docstrings(tmp_path):
    nodes, _ = _parse(tmp_path, '''
        def greet(name):
            f"""Hello {name}."""

        def raw():
            b"""bytes"""
    ''')

    assert _of_kind(nodes, "Docstring") == []


# crg's own output is unchanged, and a failing pass costs nothing


def test_the_pass_adds_nodes_and_edges_and_changes_nothing_else(tmp_path, monkeypatch):
    source = '''
        """Lead utilities."""
        import os  # noqa: F401

        # A sales lead.
        class Lead:
            def load(self):
                return os.getcwd()
    '''
    nodes, edges = _parse(tmp_path, source)
    monkeypatch.setattr(CodeParser, "_python_comments", lambda *args: ([], []))
    plain_nodes, plain_edges = _parse(tmp_path, source)

    added = {qualified_name_of(node) for node in nodes if node.kind in ("Comment", "Docstring")}
    assert [n for n in nodes if qualified_name_of(n) not in added] == plain_nodes
    assert [e for e in edges if e.source not in added and e.target not in added] == plain_edges


def test_failing_comment_pass_leaves_the_file_as_crg_parsed_it(tmp_path, monkeypatch, caplog):
    def fail(*args):
        raise RuntimeError("boom")

    source = "# Loads a lead.\ndef load():\n    pass\n"
    monkeypatch.setattr(CodeParser, "_python_comments", lambda *args: ([], []))
    plain = _parse(tmp_path, source)
    monkeypatch.setattr(CodeParser, "_python_comments", fail)

    assert _parse(tmp_path, source) == plain
    assert "comment pass failed on" in caplog.text and "leads.py" in caplog.text
