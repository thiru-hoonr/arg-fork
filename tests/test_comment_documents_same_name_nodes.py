"""A comment DOCUMENTS the node it sits above, even when another node in the file shares its name.

The store renames the second of two same-name nodes (``leads.js::handle:S<hash>``) and moves each
edge to the right one by the edge's line. File CONTAINS edges already land on the right node this
way; a DOCUMENTS edge must too, instead of always landing on the first node (SYN-F-616).
"""

from __future__ import annotations

from pathlib import Path

from code_review_graph.graph import GraphStore
from code_review_graph.parser import CodeParser


def _stored_links(tmp_path: Path, kind: str, *lines: str) -> set[tuple[int, int]]:
    """Parse and store one file; return (source line, target line) of every `kind` edge."""
    path = tmp_path / "leads.js"
    path.write_text("\n".join(lines) + "\n")
    nodes, edges = CodeParser(tmp_path).parse_file(path)
    store = GraphStore(str(tmp_path / "graph.db"))
    try:
        store.store_file_nodes_edges(str(path), nodes, edges, "hash")
        rows = store._conn.execute(
            "SELECT s.line_start, t.line_start FROM edges e "
            "JOIN nodes s ON s.qualified_name = e.source_qualified "
            "JOIN nodes t ON t.qualified_name = e.target_qualified "
            "WHERE e.kind = ? AND t.kind != 'Comment'",
            (kind,),
        ).fetchall()
    finally:
        store.close()
    return {(source_line, target_line) for source_line, target_line in rows}


def test_each_comment_documents_its_own_same_name_function(tmp_path):
    links = _stored_links(
        tmp_path,
        "DOCUMENTS",
        "// First.",
        "function handle() {}",
        "// Second.",
        "function handle() {}",
    )

    assert links == {(1, 2), (3, 4)}


def test_same_name_functions_are_contained_the_same_way(tmp_path):
    # The twin: crg 2.4.0 already sends each File CONTAINS edge to its own same-name node.
    links = _stored_links(
        tmp_path,
        "CONTAINS",
        "// First.",
        "function handle() {}",
        "// Second.",
        "function handle() {}",
    )

    assert links == {(1, 2), (1, 4)}


def test_comment_with_a_gap_documents_its_own_same_name_function(tmp_path):
    links = _stored_links(
        tmp_path,
        "DOCUMENTS",
        "function handle() {}",
        "// Second.",
        "",
        "",
        "function handle() {}",
    )

    assert links == {(2, 5)}


def test_comment_above_a_uniquely_named_function_is_unchanged(tmp_path):
    links = _stored_links(
        tmp_path,
        "DOCUMENTS",
        "// Loads a lead.",
        "function load() {}",
        "// Saves a lead.",
        "function save() {}",
    )

    assert links == {(1, 2), (3, 4)}


def test_same_name_functions_on_one_line_keep_the_first(tmp_path):
    # Nothing tells the two apart by line, so the store keeps its usual choice, the first one.
    links = _stored_links(
        tmp_path,
        "DOCUMENTS",
        "// Both.",
        "function handle() {} function handle() {}",
    )

    assert links == {(1, 2)}


def test_documents_edge_carries_the_line_of_the_code_it_documents(tmp_path):
    path = tmp_path / "leads.js"
    path.write_text("// Loads a lead.\n\nfunction load() {}\n")

    _, edges = CodeParser(tmp_path).parse_file(path)

    assert [edge.line for edge in edges if edge.kind == "DOCUMENTS"] == [3]
