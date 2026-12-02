"""Add the behaviour rows of a v3 Code Map to a crg graph as Behaviour nodes.

crg stores ``redirect_to after_confirmation_path_for(resource)`` inside an ``if`` as calls made by
the method: nothing says the line is a redirect, and nothing says under which condition it runs.
The v3 Code Map has both in one row::

    {"file": "app/controllers/devise/confirmations_controller.rb", "line": 28,
     "kind": "redirect", "value": "after_confirmation_path_for(resource_name, resource)",
     "condition": "resource.errors.empty?"}

Each such row becomes one ``Behaviour`` node, held by its file and by the method (or class) whose
lines contain it, and linked to the methods crg already resolved on that line when the row names
them. Everything crg made is left as it was. Finding SYN-F-684.

The command writes a merged copy and leaves the graph it reads untouched::

    python -m code_review_graph.codemap_merge --codemap map.json --graph graph.db --out merged.db
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .graph import GraphEdge, GraphNode, GraphStore, qualified_name_of
from .parser import EdgeInfo, NodeInfo

RULE_NAME = "codemap-behaviours"
SOURCE = "v3_code_map"
BEHAVIOUR_KIND = "Behaviour"

# Rows that restate structure crg already has as File, Class and Function nodes and INHERITS edges.
STRUCTURE_ROW_KINDS = frozenset({"def", "class", "module", "mixin"})

# The crg node kinds whose line range can hold a behaviour.
OWNER_KINDS = frozenset({"Function", "Test", "Class"})

# The fork rule that gives a class-body macro (`delegate :x`, `attr_reader :x`) a Function node.
MACRO_METHODS_RULE = "macro-methods"

FILE_NOT_IN_CHECKOUT = "the file is not in the checkout"
LINE_OUTSIDE_FILE = "line is outside the file crg read"

# A name the value can call: not a symbol (`:new`), not a hash key (`status:`), not the tail of
# a longer word. Letters, digits and _ with a ?, ! or = tail.
_CALLABLE_NAME = re.compile(r"(?<![:\w])[A-Za-z_]\w*[?!=]?(?![\w:])")


@dataclass(frozen=True)
class BehaviourRow:
    """One behaviour row of the Code Map."""

    file: str
    line: int
    kind: str
    value: str
    condition: Optional[str]
    grade: Optional[str]


@dataclass(frozen=True)
class AddedRow:
    """What one row added to the graph."""

    node_id: int
    signature: str
    has_owner: bool
    references: int


@dataclass(frozen=True)
class SkippedRow:
    """A behaviour row that was not merged, and why."""

    row: BehaviourRow
    reason: str


@dataclass(frozen=True)
class MergeReport:
    """What one merge read, added and left out; each added node also has one edge from its file."""

    rows_read: int
    nodes_added: int
    owner_edges: int
    reference_edges: int
    files_added: tuple[str, ...]
    skipped: tuple[SkippedRow, ...]


def merge_behaviours(codemap_path: Path, graph_path: Path) -> MergeReport:
    """Add a Behaviour node and its edges to *graph_path* for each behaviour row of the Code Map."""
    rows = read_behaviour_rows(json.loads(codemap_path.read_text()))
    store = GraphStore(graph_path)
    try:
        # No commit: crg's store writes each statement straight to the database.
        return merge_rows(store, rows)
    finally:
        store.close()


def read_behaviour_rows(codemap: dict) -> list[BehaviourRow]:
    """The Code Map's fact rows that say what the code does, in the order the map lists them."""
    return [
        BehaviourRow(
            file=item["file"], line=item["line"], kind=item["kind"], value=item["value"],
            condition=item.get("condition"), grade=item.get("grade"),
        )
        for block in codemap.get("blocks", [])
        for item in block.get("items", [])
        if item.get("t") == "fact" and item["kind"] not in STRUCTURE_ROW_KINDS
    ]


def merge_rows(store: GraphStore, rows: list[BehaviourRow]) -> MergeReport:
    """Add each row to the open *store*, skipping rows crg has no place for."""
    repo_root = repo_root_of(store)
    # One read per file and per method, however many rows they hold.
    nodes_by_file = {
        file: store.get_nodes_by_file(str(repo_root / file))
        for file in {row.file for row in rows}
    }
    edges_by_parent: dict[str, list[GraphEdge]] = {}
    # File nodes this merge made, so the second fact in a file reuses the first one's node.
    added_files: dict[str, GraphNode] = {}
    added: list[AddedRow] = []
    skipped: list[SkippedRow] = []
    rows_on_line: Counter[tuple[str, int, str]] = Counter()
    for row in rows:
        rows_on_line[(row.file, row.line, row.kind)] += 1
        file_nodes = nodes_by_file[row.file]
        file_node = added_files.get(row.file) or next(
            (node for node in file_nodes if node.kind == "File"), None)
        if file_node is None:
            # crg indexes a file only when it has a language for its extension (.erb, .rake and
            # .builder have none), so a fact there would otherwise be dropped.
            path = repo_root / row.file
            if not path.is_file():
                skipped.append(SkippedRow(row, FILE_NOT_IN_CHECKOUT))
                continue
            store.upsert_node(unparsed_file_node(path))
            file_node = added_files[row.file] = store.get_node(str(path))
        if not file_node.line_start <= row.line <= file_node.line_end:
            skipped.append(SkippedRow(row, LINE_OUTSIDE_FILE))
            continue
        owner = owner_of(file_nodes, row.line)
        parent = owner or file_node
        if parent.qualified_name not in edges_by_parent:
            edges_by_parent[parent.qualified_name] = store.get_edges_by_source(
                parent.qualified_name)
        nth_on_line = rows_on_line[(row.file, row.line, row.kind)]
        added.append(add_row(
            store, row, file_node, owner, nth_on_line, edges_by_parent[parent.qualified_name]))
    store.update_node_signatures([(one.signature, one.node_id) for one in added])
    return MergeReport(
        rows_read=len(rows),
        nodes_added=len(added),
        owner_edges=sum(one.has_owner for one in added),
        reference_edges=sum(one.references for one in added),
        files_added=tuple(added_files),
        skipped=tuple(skipped),
    )


def unparsed_file_node(path: Path) -> NodeInfo:
    """A File node for a file crg has no language for, so its facts have somewhere to live."""
    return NodeInfo(
        kind="File",
        # crg keeps a File node's path in its name as well, and makes that its qualified name.
        name=str(path),
        file_path=str(path),
        line_start=1,
        line_end=line_count(path),
        language="",
        extra={"fork_rule": RULE_NAME, "source": SOURCE, "parsed_by_crg": False},
    )


def line_count(path: Path) -> int:
    """How many lines *path* holds. An empty file gets 0, so a fact in it reads as outside it."""
    return len(path.read_text(errors="replace").splitlines())


def repo_root_of(store: GraphStore) -> Path:
    """The repository root the graph was built from, which the Code Map's paths are relative to."""
    repo_root = store.get_metadata("repo_root")
    if not repo_root:
        raise ValueError("the graph has no repo_root in its metadata: without it the Code "
                         "Map's relative paths cannot be matched to crg's absolute ones")
    return Path(repo_root)


def owner_of(file_nodes: list[GraphNode], line: int) -> Optional[GraphNode]:
    """The smallest method or class of the file whose body contains *line*, if there is one."""
    holders = [
        node for node in file_nodes
        if node.kind in OWNER_KINDS
        and node.line_start <= line <= node.line_end
        and not _is_declared_on(node, line)
    ]
    # On equal size (`class A; def b; ...; end; end` on one line) the method is the inner one.
    return min(
        holders,
        key=lambda node: (node.line_end - node.line_start, node.kind == "Class"),
        default=None,
    )


def add_row(
    store: GraphStore, row: BehaviourRow, file_node: GraphNode, owner: Optional[GraphNode],
    nth_on_line: int, parent_edges: list[GraphEdge],
) -> AddedRow:
    """Write one row's Behaviour node and its edges to the store."""
    parent = owner or file_node
    node = behaviour_node(row, parent, nth_on_line)
    node_id = store.upsert_node(node)
    store.upsert_edge(contains_edge(file_node, node))
    if owner is not None:
        store.upsert_edge(contains_edge(owner, node))
    targets = referenced_methods(parent_edges, row)
    for target in targets:
        store.upsert_edge(reference_edge(node, target))
    return AddedRow(node_id, signature_of(row), owner is not None, len(targets))


def behaviour_node(row: BehaviourRow, parent: GraphNode, nth_on_line: int) -> NodeInfo:
    """The Behaviour node for *row*, named by its kind and line under *parent*."""
    # The line keeps two rows of one kind in one method apart (two `respond` in `create`); `#2`
    # does the same for two on one line (a ternary gives two `raise` rows).
    repeat = f"#{nth_on_line}" if nth_on_line > 1 else ""
    extra = {
        "fork_rule": RULE_NAME, "source": SOURCE, "behaviour": row.kind, "value": row.value,
        # crg's search indexes and embeds a node's docstring: without it a question about a
        # condition or a redirect target could never reach this node.
        "docstring": signature_of(row),
    }
    if row.condition is not None:
        extra["condition"] = row.condition
    if row.grade is not None:
        extra["grade"] = row.grade
    return NodeInfo(
        kind=BEHAVIOUR_KIND,
        name=f"{row.kind}@L{row.line}{repeat}",
        file_path=parent.file_path,
        line_start=row.line,
        line_end=row.line,
        language=parent.language,
        parent_name=_symbol_of(parent),
        extra=extra,
    )


def contains_edge(holder: GraphNode, node: NodeInfo) -> EdgeInfo:
    """The CONTAINS edge from a method, class or file to a behaviour inside it."""
    return EdgeInfo(
        kind="CONTAINS", source=holder.qualified_name, target=qualified_name_of(node),
        file_path=node.file_path, line=node.line_start, extra={"fork_rule": RULE_NAME},
    )


def referenced_methods(parent_edges: list[GraphEdge], row: BehaviourRow) -> list[str]:
    """The methods crg resolved a call to on the row's line and that the row's value calls."""
    named = set(_CALLABLE_NAME.findall(row.value))
    targets: list[str] = []
    for edge in parent_edges:
        # An unresolved call's target is a bare name with no "::": there is no node to point at.
        resolved = "::" in edge.target_qualified
        if edge.kind != "CALLS" or edge.line != row.line or not resolved:
            continue
        method_name = edge.target_qualified.rsplit(".", 1)[-1]
        if method_name in named and edge.target_qualified not in targets:
            targets.append(edge.target_qualified)
    return targets


def reference_edge(node: NodeInfo, target: str) -> EdgeInfo:
    """The REFERENCES edge from a behaviour to a method its value calls."""
    return EdgeInfo(
        kind="REFERENCES", source=qualified_name_of(node), target=target,
        file_path=node.file_path, line=node.line_start, extra={"fork_rule": RULE_NAME},
    )


def signature_of(row: BehaviourRow) -> str:
    """The whole row in one line, the way the Code Map prints it without its line number."""
    condition = f" [when {row.condition}]" if row.condition is not None else ""
    return f"{row.kind}{condition}: {row.value}"


def _is_declared_on(node: GraphNode, line: int) -> bool:
    """Whether *line* is the class-body macro that made *node*, not a line inside a body."""
    # `delegate :cookies, to: :warden` is one line of the class; the Function crg's macro rule
    # adds for `cookies` sits on that same line and has no body the row could be inside.
    return node.extra.get("fork_rule") == MACRO_METHODS_RULE and node.line_start == line


def _symbol_of(parent: GraphNode) -> Optional[str]:
    """The part of *parent*'s qualified name after the file path; None for a File node."""
    if parent.kind == "File":
        return None
    return parent.qualified_name.split("::", 1)[1]


def main() -> None:
    """Copy a graph, merge a Code Map's behaviour rows into the copy, and print the report."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--codemap", type=Path, required=True, help="v3 Code Map JSON")
    parser.add_argument("--graph", type=Path, required=True, help="crg graph.db (not changed)")
    parser.add_argument("--out", type=Path, required=True, help="merged copy to write")
    args = parser.parse_args()
    if args.out.resolve() == args.graph.resolve():
        parser.error("--out is the graph being read: give another path, the graph stays as it is")

    copy_graph(args.graph, args.out)
    report = merge_behaviours(args.codemap, args.out)
    print(f"rows read {report.rows_read} | Behaviour nodes {report.nodes_added} | "
          f"CONTAINS from method/class {report.owner_edges}, from file {report.nodes_added} | "
          f"REFERENCES {report.reference_edges} | "
          f"file nodes added {len(report.files_added)} | skipped {len(report.skipped)}")
    for name in report.files_added:
        print(f"  added a file node for {name}")
    for skipped in report.skipped:
        print(f"  skipped {skipped.row.file}:{skipped.row.line} {skipped.row.kind}: "
              f"{skipped.reason}")


def copy_graph(source: Path, target: Path) -> None:
    """Write a complete copy of the graph at *source* to *target*, leaving *source* untouched."""
    target.parent.mkdir(parents=True, exist_ok=True)
    reader = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    writer = sqlite3.connect(target)
    try:
        # backup() also carries rows still in the write-ahead log, which a file copy would lose.
        reader.backup(writer)
    finally:
        writer.close()
        reader.close()


if __name__ == "__main__":
    main()
