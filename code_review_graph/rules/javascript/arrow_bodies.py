"""Remove the Function crg makes from an arrow that returns a bare name.

crg names an unnamed arrow after its first identifier child. With the parameters in parentheses
that child is the body, so ``run(() => Name)`` gives a Function ``Name`` and ``(x) => x`` a
Function ``x``. An assignment does the same inside a function or to a plain name:
``query.clone = () => query`` gives a Function ``query``. Written ``() => (Name)``, the same arrow
gives no Function. This rule makes the bare body give that same graph.
"""

from __future__ import annotations

import dataclasses
import functools
import re
from collections import defaultdict
from typing import TYPE_CHECKING, NamedTuple

from tree_sitter import Query, QueryCursor

from ._edges import given_to_owner, spans, unresolved, unresolved_targets
from ._syntax import Lines, by_lines, enclosing_scopes, lines, owner, text

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "arrow-body-names"

_ARROW_BODY_QUERY = """
(arrow_function
  parameters: (formal_parameters) @parameters
  body: (identifier) @body) @arrow
"""
# Parents whose name crg always gives the arrow: `const f = () => x` is a real Function `f`. An
# assignment is not one: crg names `a.b = () => x` after `a.b` only at the top of a file, and
# names the arrow after its body inside a function or when the left side is a plain name; in
# both cases its twin `() => (x)` gets no Function.
_PARENTS_THAT_NAME_THE_ARROW = frozenset({"variable_declarator", "public_field_definition"})
# A cheap test on the bytes: most files have no `=> name` ending an expression, so they skip the
# second parse. A comment right after the name hides it from this.
_MAYBE_ARROW_BODY = re.compile(rb"=>\s*[\w$]+\s*(?:[,;)\]}]|$)", re.MULTILINE)


class _ArrowKey(NamedTuple):
    """The name, lines and parameters crg gives the Function it names after an arrow's body."""

    name: str
    lines: Lines
    params: str | None


@dataclasses.dataclass(frozen=True)
class _Phantom:
    """A Function crg made from an arrow's body, and the node its edges go to."""

    node: NodeInfo
    qualified_name: str
    owner: NodeInfo | None  # None when the arrow is not inside any function


def drop_arrow_body_functions(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Remove each arrow-body Function and give its edges to the function it is in."""
    if not _MAYBE_ARROW_BODY.search(source):
        return nodes, edges
    pairs = _pair_with_nodes(_bare_body_arrows(parser, language, source), nodes)
    if not pairs:
        return nodes, edges

    removed = {id(node) for node, _ in pairs}
    kept = [node for node in nodes if id(node) not in removed]
    kept_by_lines = by_lines(kept)
    phantoms = [
        _Phantom(node, parser._node_qualified(node), owner(enclosing_scopes(arrow), kept_by_lines))
        for node, arrow in pairs
    ]
    targets = unresolved_targets(parser, [node for node, _ in pairs], kept)
    return kept, _move_edges(parser, edges, phantoms, targets)


def _bare_body_arrows(
    parser: CodeParser, language: str, source: bytes
) -> defaultdict[_ArrowKey, list[Node]]:
    """Every arrow returning a bare name that no parent names, by the Function crg makes of it."""
    ts_parser = parser._get_parser(language)
    root = ts_parser.parse(source).root_node
    arrows: defaultdict[_ArrowKey, list[Node]] = defaultdict(list)
    for _, captures in QueryCursor(_arrow_body_query(ts_parser.language)).matches(root):
        arrow = captures["arrow"][0]
        if arrow.parent.type in _PARENTS_THAT_NAME_THE_ARROW:
            continue
        key = _ArrowKey(text(captures["body"][0]), lines(arrow), text(captures["parameters"][0]))
        arrows[key].append(arrow)
    return arrows


@functools.lru_cache(maxsize=None)
def _arrow_body_query(grammar: Language) -> Query:
    """The compiled query for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, _ARROW_BODY_QUERY)


def _pair_with_nodes(
    arrows: defaultdict[_ArrowKey, list[Node]], nodes: list[NodeInfo]
) -> list[tuple[NodeInfo, Node]]:
    """Match each Function crg named after an arrow's body with that arrow."""
    pairs = []
    for node in nodes:
        key = _ArrowKey(node.name, Lines(node.line_start, node.line_end), node.params)
        candidates = arrows.get(key)
        if node.kind in ("Function", "Test") and candidates:
            pairs.append((node, candidates.pop()))
    return pairs


def _move_edges(
    parser: CodeParser,
    edges: list[EdgeInfo],
    phantoms: list[_Phantom],
    targets: dict[str, str],
) -> list[EdgeInfo]:
    """The file's edges as crg makes them when the phantoms are not Functions."""
    by_name: defaultdict[str, list[_Phantom]] = defaultdict(list)
    for phantom in phantoms:
        by_name[phantom.qualified_name].append(phantom)
    moved = []
    for edge in edges:
        holders = [phantom for phantom in by_name[edge.target] if spans(phantom.node, edge.line)]
        if edge.kind in ("CONTAINS", "TESTED_BY") and holders:
            continue  # holds the phantom, or comes from a call it made: made again for the owner
        edge = unresolved(edge, targets, RULE_NAME)
        source = next((p for p in by_name[edge.source] if spans(p.node, edge.line)), None)
        moved.extend(given_to_owner(parser, edge, source.owner, RULE_NAME) if source else [edge])
    return moved
