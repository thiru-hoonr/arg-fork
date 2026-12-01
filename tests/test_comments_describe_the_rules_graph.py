"""Comment edges describe the graph the JavaScript rules leave, not the one crg parsed first.

Origin: SYN-F-657 (crg-fork, branch ``fork/comments-rules``). The comment pass first ran at the
end of ``_extract_bytes``, before the rules: a comment above ``id => load(id)`` kept a DOCUMENTS
edge to the Function ``id`` that ``callback-parameters`` removes, and the Functions and Constants
the rules add got no DOCUMENTS edge and were no comment's ``enclosing``. The twin of each case is
the same code in the form crg already stores correctly: ``(id) => …`` for a bare parameter, the
shorthand method ``save(lead) {…}`` for an object property.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript.comments import add_comment_nodes

RULE_NAME = "comments"


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    directory.mkdir(exist_ok=True)
    path = directory / name
    path.write_text(dedent(source).lstrip("\n"))
    return CodeParser(directory).parse_file(path)


def comment_rows(nodes: list[NodeInfo], edges: list[EdgeInfo]) -> list[tuple]:
    """Each comment as (line, text, name of its enclosing node, name of the node it documents)."""
    name_of = {_qualified(node): node.name for node in nodes}
    documented = {edge.source: name_of.get(edge.target, f"<missing {edge.target}>")
                  for edge in edges if edge.kind == "DOCUMENTS"}
    return sorted(
        (
            node.line_start,
            node.extra["text"],
            name_of.get(node.extra.get("enclosing", ""), node.extra.get("enclosing")),
            documented.get(_qualified(node)),
        )
        for node in nodes
        if node.kind == "Comment"
    )


def _qualified(node: NodeInfo) -> str:
    """crg's identity for a node of a file: the file itself, or ``<file>::<name>``."""
    if node.kind == "File":
        return node.file_path
    owner = f"{node.parent_name}." if node.parent_name else ""
    return f"{node.file_path}::{owner}{node.name}"


def missing_targets(nodes: list[NodeInfo], edges: list[EdgeInfo]) -> list[str]:
    """The targets of comment edges that name no node of the file."""
    known = {_qualified(node) for node in nodes}
    return [
        edge.target
        for edge in edges
        if edge.kind in ("CONTAINS", "DOCUMENTS") and edge.target not in known
    ]


# Each case: the form a rule corrects, then its twin; both have the same lines.
TWIN_CASES = {
    "bare-parameter-callback": (
        """
        function loadAll(ids) {
          return ids.map(
            // Loads one lead.
            id => {
              // Asks the server.
              return load(id);
            },
          );
        }
        """,
        """
        function loadAll(ids) {
          return ids.map(
            // Loads one lead.
            (id) => {
              // Asks the server.
              return load(id);
            },
          );
        }
        """,
    ),
    "object-property-function": (
        """
        const api = {
          // Saves a lead.
          save: (lead) => {
            // Writes it.
            return write(lead);
          },
        };
        """,
        """
        const api = {
          // Saves a lead.
          save(lead) {
            // Writes it.
            return write(lead);
          },
        };
        """,
    ),
}


@pytest.mark.parametrize("case", sorted(TWIN_CASES))
def test_comments_give_the_twins_graph(tmp_path: Path, case: str) -> None:
    corrected, twin = TWIN_CASES[case]

    actual = comment_rows(*parse(tmp_path / "corrected", "leads.js", corrected))
    expected = comment_rows(*parse(tmp_path / "twin", "leads.js", twin))

    assert actual == expected


def test_comment_above_a_removed_callback_documents_no_missing_node(tmp_path: Path) -> None:
    source, _ = TWIN_CASES["bare-parameter-callback"]

    nodes, edges = parse(tmp_path, "leads.js", source)

    assert missing_targets(nodes, edges) == []


def test_comment_above_an_added_property_function_documents_it(tmp_path: Path) -> None:
    source, _ = TWIN_CASES["object-property-function"]

    rows = comment_rows(*parse(tmp_path, "leads.js", source))

    # Enclosed by the Constant `api`, as in the twin: the comment sits inside its value.
    assert (2, "// Saves a lead.", "api", "save") in rows


def test_comment_inside_an_added_property_function_is_enclosed_by_it(tmp_path: Path) -> None:
    source, _ = TWIN_CASES["object-property-function"]

    rows = comment_rows(*parse(tmp_path, "leads.js", source))

    assert (4, "// Writes it.", "save", None) in rows


def test_comment_above_an_added_constant_documents_it(tmp_path: Path) -> None:
    # Written by hand: crg has no Constant, so no twin; a Constant is documented like `const f`.
    source = "// The most leads one page shows.\nexport const PAGE_SIZE = 50;\n"

    rows = comment_rows(*parse(tmp_path, "leads.ts", source))

    assert rows == [(1, "// The most leads one page shows.", None, "PAGE_SIZE")]


def minified_bundle() -> str:
    """A comment, then one line of 100 functions each calling the next, as a minifier writes."""
    functions = ",".join(f"f{i}=function(){{return f{i + 1}()}}" for i in range(100))
    return f"/*! bundle v1 */\n// Loads leads.\nvar api={{load:()=>x()}};\nvar {functions};\n"


def test_minified_bundle_keeps_no_comments(tmp_path: Path) -> None:
    nodes, edges = parse(tmp_path, "bundle.cjs", minified_bundle())

    assert ([node.kind for node in nodes], edges) == (["File"], [])


# Unchanged: in code no other rule touches, the other rules change no comment.
UNTOUCHED = """
// Loads a lead.
function load(id) {
  // Asks the server.
  return fetch(id);
}

class Store {
  /** Saves a lead. */
  save(lead) {
    return write(lead); // end of line: documents nothing
  }
}
"""


def test_other_rules_change_no_comment_in_code_they_leave_alone(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(javascript, "RULES", (add_comment_nodes,))
    comments_rule_alone = parse(tmp_path / "alone", "leads.js", UNTOUCHED)
    monkeypatch.undo()

    with_every_rule = parse(tmp_path / "every", "leads.js", UNTOUCHED)

    assert comment_rows(*with_every_rule) == comment_rows(*comments_rule_alone)


# False positive: a crg Function that shares its name with a removed callback keeps its comment.
def test_function_named_like_a_removed_callback_keeps_its_comment(tmp_path: Path) -> None:
    source = """
    // Returns its argument.
    function id(value) {
      return value;
    }
    const ids = rows.map(id => id.key);
    """

    nodes, edges = parse(tmp_path, "leads.js", source)

    assert comment_rows(nodes, edges) == [(1, "// Returns its argument.", None, "id")]
    assert missing_targets(nodes, edges) == []


def test_comment_nodes_and_edges_name_the_rule(tmp_path: Path) -> None:
    nodes, edges = parse(tmp_path, "leads.js", "// Loads a lead.\nfunction load() {}\n")

    comment_kinds = [node.extra.get("fork_rule") for node in nodes if node.kind == "Comment"]
    comment_edges = [
        (edge.kind, edge.extra.get("fork_rule"))
        for edge in edges
        if edge.kind == "DOCUMENTS" or edge.target.endswith("::comment@1:1")
    ]
    assert (comment_kinds, sorted(comment_edges)) == (
        [RULE_NAME], [("CONTAINS", RULE_NAME), ("DOCUMENTS", RULE_NAME)],
    )


def test_comments_rule_runs_before_the_bundle_rule() -> None:
    names = [rule.__name__ for rule in javascript.RULES]

    assert names[-2:] == ["add_comment_nodes", "drop_minified_bundle_contents"]
