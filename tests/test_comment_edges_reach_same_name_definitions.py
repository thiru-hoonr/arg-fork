"""A comment's DOCUMENTS edge and ``extra["enclosing"]`` reach the right same-name definition.

The graph store keeps same-file definitions that share a name apart by suffixing all but the first
(``cli``, ``cli:S…``). The parser names a documented or enclosing definition by its plain name, so
without help both would land on the first ``cli``, wherever the comment is.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from textwrap import dedent

from code_review_graph.graph import GraphStore
from code_review_graph.parser import CodeParser


def _stored(tmp_path: Path, name: str, source: str) -> sqlite3.Connection:
    """Parse one file and store it the way a build does; return the graph."""
    path = tmp_path / name
    path.write_bytes(dedent(source).lstrip("\n").encode())
    nodes, edges = CodeParser(tmp_path).parse_file(path)
    db = tmp_path / "graph.db"
    with GraphStore(db) as store:
        store.store_file_nodes_edges(str(path), nodes, edges)
    return sqlite3.connect(db)


def _documented_lines(graph: sqlite3.Connection) -> dict[int, int]:
    """Return {comment or docstring line: line of the node its DOCUMENTS edge reaches}."""
    rows = graph.execute("""
        SELECT source.line_start, target.line_start FROM edges
        JOIN nodes AS source ON source.qualified_name = edges.source_qualified
        JOIN nodes AS target ON target.qualified_name = edges.target_qualified
        WHERE edges.kind = 'DOCUMENTS' AND target.kind != 'File'""")
    return dict(rows.fetchall())


def _enclosing_lines(graph: sqlite3.Connection) -> dict[int, int]:
    """Return {comment line: line of the node its extra["enclosing"] names}."""
    lines = dict(graph.execute("SELECT qualified_name, line_start FROM nodes"))
    return {
        line: lines.get(json.loads(extra)["enclosing"])
        for line, extra in graph.execute(
            "SELECT line_start, extra FROM nodes WHERE kind = 'Comment'")
        if "enclosing" in json.loads(extra)
    }


PYTHON = """
    def test_first():
        def cli():
            return 1

    def test_second():
        # the second cli
        @command
        def cli():
            # inside the second cli
            return 2
"""


def test_python_comment_documents_the_same_name_def_below_it(tmp_path):
    graph = _stored(tmp_path, "test_cli.py", PYTHON)

    assert _documented_lines(graph)[6] == 8


def test_python_comment_is_enclosed_by_the_same_name_def_holding_it(tmp_path):
    graph = _stored(tmp_path, "test_cli.py", PYTHON)

    assert _enclosing_lines(graph) == {6: 5, 9: 8}


def test_python_comment_in_a_same_name_def_nested_in_another_is_enclosed_by_the_inner_one(tmp_path):
    graph = _stored(tmp_path, "test_cli.py", """
        def cli():
            def cli():
                # inside the inner cli
                return 1
            # back in the outer cli
            return cli
    """)

    assert _enclosing_lines(graph) == {3: 2, 5: 1}


def test_python_docstring_documents_its_own_same_name_def(tmp_path):
    graph = _stored(tmp_path, "views.py", '''
        def first():
            def render():
                """The first render."""

        def second():
            def render():
                """The second render."""
    ''')

    assert _documented_lines(graph) == {3: 2, 7: 6}


def test_javascript_comment_documents_the_same_name_function_below_it(tmp_path):
    graph = _stored(tmp_path, "cli.js", """
        function first() {
          function cli() {}
        }

        function second() {
          // the second cli
          function cli() {
            // inside the second cli
            return 2;
          }
        }
    """)

    assert _documented_lines(graph) == {6: 7}
    assert _enclosing_lines(graph)[8] == 7


def test_a_name_used_once_is_left_as_crg_names_it(tmp_path):
    graph = _stored(tmp_path, "leads.py", """
        # Loads a lead.
        def load():
            # fetch it
            return 1
    """)
    stored = dict(graph.execute(
        "SELECT line_start, qualified_name FROM nodes WHERE kind != 'File'"))

    assert stored[2].endswith("leads.py::load")
    assert _documented_lines(graph) == {1: 2}
    assert _enclosing_lines(graph) == {3: 2}
