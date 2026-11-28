"""Store a table-driven test, ``it.each(table)('name', fn)``, as the outer call crg would store.

crg stores the inner call ``it.each(table)`` as a test block ``it@L4`` that spans only the
table, and gives the calls in ``fn`` to the block around it. Written ``it([table], 'name', fn)``,
the same test is one block ``it:name@L4`` spanning the whole call and owning the calls in ``fn``.
This rule makes the each form give that same graph.
"""

from __future__ import annotations

import dataclasses
import functools
import re
from collections import Counter, defaultdict
from typing import TYPE_CHECKING, NamedTuple

from tree_sitter import Query, QueryCursor

from ... import parser as crg_parser  # parser.py imports this package: use it at call time only
from ._edges import changed, given_to_owner
from ._syntax import Lines, by_lines, call_site, enclosing_scopes, last_part, lines, owner, text

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "each-table-tests"

_EACH_CALL_QUERY = """
(call_expression
  function: (call_expression
    function: (member_expression property: (property_identifier) @modifier)) @inner
  arguments: (arguments) @arguments
  (#eq? @modifier "each")) @outer
"""
# A cheap test on the bytes: most files have no `.each`, so they skip the second parse.
_MAYBE_EACH = re.compile(rb"\.each\b")
# crg names a test block such as `it('x', …)` on line 3 `it:x@L3`, or `C.it:x@L3` inside class C.
_TEST_BLOCK_NAME = re.compile(r"(?:[\w$]+\.)*(?P<runner>[\w$]+)(?::.*)?@L\d+", re.DOTALL)
# crg makes a REFERENCES edge for a name used as a value or a type; the name is one of these.
_REFERENCE_SYNTAX = frozenset({"identifier", "shorthand_property_identifier", "type_identifier"})


class _Site(NamedTuple):
    """Where an edge comes from in the source: its kind, line, and the name it is about."""

    kind: str
    line: int
    name: str


class _EachCall(NamedTuple):
    """An ``x.each(table)(…)`` call: the outer call, and the inner one crg stores."""

    outer: Node
    inner: Node


class _TestKey(NamedTuple):
    """The name and lines of the test block crg stores for an inner ``x.each(table)`` call."""

    name: str
    lines: Lines


@dataclasses.dataclass
class _EachTable:
    """One each-table test: crg's block for it, the block that replaces it, and its sites.

    ``unclaimed`` holds, for each node crg gave this test's edges to, the sites of the edges not
    yet moved: the table's edges went to crg's block, the edges of the rest to the block around.
    """

    crg_name: str
    node: NodeInfo
    name: str
    unclaimed: dict[str, Counter[_Site]]
    size: int  # the outer call's length in bytes: of two nested tests, the inner is smaller


def store_each_tables_as_the_outer_call(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Replace crg's block for each inner ``x.each(table)`` call by the outer call's block."""
    if not _MAYBE_EACH.search(source):
        return nodes, edges
    pairs = _pair_with_nodes(_each_calls(parser, language, source), nodes)
    if not pairs:
        return nodes, edges

    replaced = {id(node) for node, _ in pairs}
    others_by_lines = by_lines([node for node in nodes if id(node) not in replaced])
    tables = {
        id(node): _each_table(parser, source, node, call, others_by_lines)
        for node, call in pairs
    }
    new_nodes = [tables[id(node)].node if id(node) in tables else node for node in nodes]
    return new_nodes, _move_edges(parser, edges, list(tables.values()))


def _each_calls(parser: CodeParser, language: str, source: bytes) -> list[_EachCall]:
    """Every ``x.each(table)(…)`` call in *source*, in source order."""
    ts_parser = parser._get_parser(language)
    root = ts_parser.parse(source).root_node
    calls = [
        _EachCall(captures["outer"][0], captures["inner"][0])
        for _, captures in QueryCursor(_each_call_query(ts_parser.language)).matches(root)
    ]
    return sorted(calls, key=lambda call: call.inner.start_byte)


@functools.lru_cache(maxsize=None)
def _each_call_query(grammar: Language) -> Query:
    """The compiled query for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, _EACH_CALL_QUERY)


def _pair_with_nodes(
    calls: list[_EachCall], nodes: list[NodeInfo]
) -> list[tuple[NodeInfo, _EachCall]]:
    """Match each test block crg made from an inner ``x.each(table)`` call with that call.

    crg makes a block only for a runner's call in a test file, so ``cases.each(t)(…)`` and every
    call outside a test file find no block. Two calls on one line give two blocks of one name.
    """
    unmatched: defaultdict[_TestKey, list[_EachCall]] = defaultdict(list)
    for call in calls:
        first, last = lines(call.inner)
        runner = _block_runner(call.inner)
        unmatched[_TestKey(f"{runner}@L{first}", Lines(first, last))].append(call)

    pairs = []
    for node in nodes:
        candidates = unmatched[_TestKey(node.name, Lines(node.line_start, node.line_end))]
        if candidates:
            pairs.append((node, candidates.pop(0)))
    return pairs


def _each_table(
    parser: CodeParser,
    source: bytes,
    crg_node: NodeInfo,
    call: _EachCall,
    others_by_lines: defaultdict[Lines, list[NodeInfo]],
) -> _EachTable:
    """The block crg makes for the twin ``runner([table], …)``, and where its edges are now."""
    description = parser._get_test_description(call.outer, source)
    runner = _TEST_BLOCK_NAME.fullmatch(crg_node.name)["runner"]
    synthetic = f"{runner}:{description}" if description else runner
    node = dataclasses.replace(
        crg_node,
        name=f"{synthetic}@L{crg_node.line_start}",
        line_end=lines(call.outer).last,
        extra={**crg_node.extra, "fork_rule": RULE_NAME},
    )
    # crg gives the rest of the call to the node of the innermost scope around it; that is never
    # one of the blocks being replaced, which span only their table.
    around = owner(enclosing_scopes(call.outer), others_by_lines)
    crg_name = parser._node_qualified(crg_node)
    return _EachTable(
        crg_name=crg_name,
        node=node,
        name=parser._node_qualified(node),
        unclaimed={
            crg_name: Counter(_sites(call.inner)),  # crg's block: the table and its type
            parser._node_qualified(around) if around else crg_node.file_path: Counter(
                _sites(call.outer.child_by_field_name("arguments"))
            ),
        },
        size=call.outer.end_byte - call.outer.start_byte,
    )


def _block_runner(call: Node) -> str:
    """The runner crg names a block of *call* after: ``test`` for ``re.test(s)``, ``it`` for
    ``it.only.each(t)``."""
    callee = call.child_by_field_name("function")
    last = callee.child_by_field_name("property") if callee.type == "member_expression" else callee
    if text(last) in crg_parser._TEST_RUNNER_NAMES:
        return text(last)
    return _first_name(callee)


def _first_name(callee: Node) -> str:
    """The name a callee starts with: ``it`` for ``it.only.each``."""
    while callee.type == "member_expression":
        callee = callee.child_by_field_name("object")
    return text(callee)


def _sites(syntax: Node) -> list[_Site]:
    """The sites of the edges crg makes for the calls, blocks and names in *syntax*."""
    sites = []
    pending = [syntax]
    while pending:
        node = pending.pop()
        call = call_site(node)
        if call is not None:
            sites.append(_Site("CALLS", call.line, call.callee))
        if node.type == "call_expression":  # crg may make it a test block
            sites.append(_Site("CONTAINS", lines(node).first, _block_runner(node)))
        if node.type in _REFERENCE_SYNTAX:
            sites.append(_Site("REFERENCES", lines(node).first, text(node)))
        pending.extend(node.children)
    return sites


def _move_edges(
    parser: CodeParser, edges: list[EdgeInfo], tables: list[_EachTable]
) -> list[EdgeInfo]:
    """The file's edges as crg makes them for the twins: each test owns the edges of its call."""
    holding = _holding_edges(edges, tables)
    by_source: defaultdict[str, list[_EachTable]] = defaultdict(list)
    for table in sorted(tables, key=lambda table: table.size):  # an inner test claims first
        for source in table.unclaimed:
            by_source[source].append(table)

    moved: list[list[EdgeInfo]] = []
    tested_by_moved: Counter[tuple[str, str, int]] = Counter()
    for index, edge in enumerate(edges):
        if index in holding:
            edge = changed(edge, RULE_NAME, target=holding[index].name)
        claimant = _claim(edge, by_source[edge.source])
        if claimant is None:
            moved.append([edge])
            continue
        if edge.kind == "CALLS":
            tested_by_moved[(edge.target, edge.source, edge.line)] += 1
        moved.append(given_to_owner(parser, edge, claimant.node, RULE_NAME))
    return [
        edge
        for group in _without_old_tested_by(edges, moved, tested_by_moved)
        for edge in group
    ]


def _holding_edges(edges: list[EdgeInfo], tables: list[_EachTable]) -> dict[int, _EachTable]:
    """The CONTAINS edge that holds crg's block for each test, by its index in *edges*."""
    contains: defaultdict[tuple[str, int], list[int]] = defaultdict(list)
    for index, edge in enumerate(edges):
        if edge.kind == "CONTAINS":
            contains[(edge.target, edge.line)].append(index)

    holding = {}
    for table in tables:
        indexes = contains[(table.crg_name, table.node.line_start)]
        if indexes:
            holding[indexes.pop(0)] = table
    return holding


def _claim(edge: EdgeInfo, candidates: list[_EachTable]) -> _EachTable | None:
    """Take *edge*'s site from the innermost test still holding it, and return that test."""
    site = _site_of(edge)
    if site is None:
        return None
    for table in candidates:
        sites = table.unclaimed[edge.source]
        if sites[site] > 0:
            sites[site] -= 1
            return table
    return None


def _site_of(edge: EdgeInfo) -> _Site | None:
    """Where in the source *edge* comes from; None for an edge no call's syntax makes."""
    if edge.kind in ("CALLS", "REFERENCES"):
        return _Site(edge.kind, edge.line, last_part(edge.target))
    if edge.kind != "CONTAINS":
        return None
    block = _TEST_BLOCK_NAME.fullmatch(edge.target.removeprefix(f"{edge.file_path}::"))
    return _Site(edge.kind, edge.line, block["runner"]) if block else None


def _without_old_tested_by(
    edges: list[EdgeInfo],
    moved: list[list[EdgeInfo]],
    tested_by_moved: Counter[tuple[str, str, int]],
) -> list[list[EdgeInfo]]:
    """*moved* without crg's TESTED_BY for each call a test was given: it named the old owner."""
    kept = []
    for edge, group in zip(edges, moved):
        key = (edge.source, edge.target, edge.line)
        if edge.kind == "TESTED_BY" and tested_by_moved[key] > 0:
            tested_by_moved[key] -= 1
            continue
        kept.append(group)
    return kept
