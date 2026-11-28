"""Start a decorated, exported class at its first decorator, as crg does for the same class.

tree-sitter puts the decorators of an exported class on the export statement, not on the class::

    @Injectable()          <- line 1: a child of export_statement
    export class A {}      <- line 2: class_declaration starts here

crg starts the Class, its CONTAINS edge and its INHERITS edges at the class node, so ``A`` starts
at line 2. Written ``export @Injectable()\\nclass A {}``, the decorator is a child of the class
and crg starts all three at line 1. This rule makes the first form give that same graph.
"""

from __future__ import annotations

import dataclasses
import functools
from typing import TYPE_CHECKING, NamedTuple

from tree_sitter import Query, QueryCursor

from ._edges import changed
from ._syntax import Lines, lines, text

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "exported-decorated-class-lines"

# Only the first decorator is captured: `.` anchors it as the export statement's first child. Any
# declaration is captured, as the JavaScript grammar has no `abstract_class_declaration` to name;
# only a class declaration can give a stored Class to match.
_EXPORTED_DECORATED_CLASS_QUERY = """
(export_statement
  .
  decorator: (decorator) @first_decorator
  declaration: (_) @class)
"""

# crg writes these edges from the class at the line the class node starts on.
_EDGES_FROM_THE_CLASS = frozenset({"INHERITS", "IMPLEMENTS"})


class _ClassKey(NamedTuple):
    """The name and lines crg gives the Class it makes from a class node."""

    name: str
    lines: Lines


class _Move(NamedTuple):
    """A stored Class, where it sits in the node list, its qualified name and its decorator line."""

    position: int
    node: NodeInfo
    qualified_name: str
    decorator_line: int


def start_exported_decorated_classes_at_their_decorator(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Move each exported decorated Class, and the edges crg starts with it, to its decorator."""
    if b"@" not in source:  # a cheap test on the bytes: no decorator, nothing to move
        return nodes, edges
    decorator_lines = _decorator_lines(parser, language, source)
    if not decorator_lines:
        return nodes, edges

    moves = _moves(parser, nodes, decorator_lines)
    if not moves:
        return nodes, edges
    moved_nodes = list(nodes)
    for move in moves:
        moved_nodes[move.position] = _moved_node(move.node, move.decorator_line)
    return moved_nodes, [_moved_edge(edge, moves) for edge in edges]


def _decorator_lines(parser: CodeParser, language: str, source: bytes) -> dict[_ClassKey, int]:
    """For each named class decorated before ``export``, the line of its first decorator."""
    ts_parser = parser._get_parser(language)
    root = ts_parser.parse(source).root_node
    query = _exported_decorated_class_query(ts_parser.language)
    found: dict[_ClassKey, int] = {}
    for _, captures in QueryCursor(query).matches(root):
        # An anonymous `export default class {}` is the statement's value, not its declaration, so
        # every class matched here has a name.
        class_node: Node = captures["class"][0]
        key = _ClassKey(text(class_node.child_by_field_name("name")), lines(class_node))
        found[key] = lines(captures["first_decorator"][0]).first
    return found


@functools.lru_cache(maxsize=None)
def _exported_decorated_class_query(grammar: Language) -> Query:
    """The compiled query for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, _EXPORTED_DECORATED_CLASS_QUERY)


def _moves(
    parser: CodeParser, nodes: list[NodeInfo], decorator_lines: dict[_ClassKey, int]
) -> list[_Move]:
    """The stored Classes made from those class nodes, matched on name and lines."""
    moves: list[_Move] = []
    for position, node in enumerate(nodes):
        key = _ClassKey(node.name, Lines(node.line_start, node.line_end))
        if key in decorator_lines:  # only a Class has a class node's name and lines
            qualified_name = parser._node_qualified(node)
            moves.append(_Move(position, node, qualified_name, decorator_lines[key]))
    return moves


def _moved_node(node: NodeInfo, decorator_line: int) -> NodeInfo:
    """*node* starting at *decorator_line*, tagged with this rule."""
    return dataclasses.replace(
        node, line_start=decorator_line, extra={**node.extra, "fork_rule": RULE_NAME}
    )


def _moved_edge(edge: EdgeInfo, moves: list[_Move]) -> EdgeInfo:
    """*edge* at the decorator line when crg wrote it at a moved class's start line."""
    # Only these edges are written at the class node's start line. Others of the class on that line,
    # such as REFERENCES to a type in `extends Base<T>`, are at the line of what they name.
    for move in moves:
        at_class_start = edge.line == move.node.line_start
        holds_the_class = edge.kind == "CONTAINS" and edge.target == move.qualified_name
        from_the_class = edge.kind in _EDGES_FROM_THE_CLASS and edge.source == move.qualified_name
        if at_class_start and (holds_the_class or from_the_class):
            return changed(edge, RULE_NAME, line=move.decorator_line)
    return edge
