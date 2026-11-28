"""Store a function written as an object property, as crg stores the same shorthand method.

crg stores ``{ size(state) { … } }`` as a Function ``size`` that owns the calls in its body.
Written ``{ size: (state) => … }`` or ``{ size: function (state) { … } }``, the same function
gives no node and its calls belong to the enclosing function or file. This rule makes the
property form give the shorthand's graph.
"""

from __future__ import annotations

import dataclasses
import functools
import re
from collections import Counter, defaultdict
from typing import TYPE_CHECKING, NamedTuple

from tree_sitter import Query, QueryCursor

from ... import parser as crg_parser  # parser.py imports this package: use it at call time only
from ._edges import changed
from ._syntax import (
    Lines,
    by_lines,
    call_site,
    enclosing_scopes,
    last_part,
    lines,
    owner,
    text,
)

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "object-property-functions"

_PROPERTY_FUNCTION_QUERY = """
(pair
  key: (property_identifier) @key
  value: [(arrow_function) (function_expression) (generator_function)] @value) @pair
"""
# A cheap test on the bytes: most files have no `key: (…) =>`, `key: x =>` or `key: function`, so
# they skip the second parse. A comment between the colon and the function hides it from this.
_MAYBE_PROPERTY_FUNCTION = re.compile(
    rb"[\w$]\s*:\s*(?:async\b\s*)?(?:function\b|\(|[\w$]+\s*=>|<)"
)
# crg stores each of these as a Class and names the methods in it after it.
_CLASS_SYNTAX = frozenset({"abstract_class_declaration", "class", "class_declaration"})
# crg makes a REFERENCES edge for a name used as a value or a type; the name is one of these.
_REFERENCE_SYNTAX = frozenset({"identifier", "shorthand_property_identifier", "type_identifier"})
# crg names a test block such as `describe('x', …)` on line 3 `describe:x@L3`, or `C.describe:x@L3`
# inside class C, and says the function it is written in contains it.
_TEST_BLOCK_NAME = re.compile(r"(?:[\w$]+\.)*(?P<runner>[\w$]+)(?::.*)?@L\d+", re.DOTALL)


class _Site(NamedTuple):
    """Where an edge comes from in the source: its kind, line, and the name it is about."""

    kind: str
    line: int
    name: str


@dataclasses.dataclass
class _PropertyFunction:
    """An object-property function, its new node, and the edges of its body not yet moved to it."""

    node: NodeInfo
    qualified_name: str
    crg_owner: str  # the node crg gave this function's edges: the enclosing function, or the file
    unclaimed_sites: Counter[_Site]


def add_object_property_functions(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Add a Function for each object-property function and give it the edges of its body."""
    file_node = next((node for node in nodes if node.kind == "File"), None)
    if file_node is None or not _MAYBE_PROPERTY_FUNCTION.search(source):
        return nodes, edges
    pairs = _property_pairs(parser, language, source)
    if not pairs:
        return nodes, edges

    functions = _property_functions(parser, language, source, file_node, pairs, nodes)
    all_nodes = nodes + [function.node for function in functions]
    moved = _move_edges(edges, functions) + [_contains_edge(parser, f) for f in functions]
    # crg resolves call targets against the file's nodes, then makes TESTED_BY from the resolved
    # calls; both ran before these nodes existed, so both run again.
    calls = [edge for edge in moved if edge.kind != "TESTED_BY"]
    resolved = _resolved(parser, all_nodes, calls, file_node.file_path)
    return all_nodes, resolved + _tested_by(parser, all_nodes, resolved)


def _property_pairs(parser: CodeParser, language: str, source: bytes) -> list[Node]:
    """Every ``key: function`` pair in *source* whose key is a plain name."""
    ts_parser = parser._get_parser(language)
    root = ts_parser.parse(source).root_node
    return [
        captures["pair"][0]
        for _, captures in QueryCursor(_property_function_query(ts_parser.language)).matches(root)
    ]


@functools.lru_cache(maxsize=None)
def _property_function_query(grammar: Language) -> Query:
    """The compiled query for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, _PROPERTY_FUNCTION_QUERY)


def _property_functions(
    parser: CodeParser,
    language: str,
    source: bytes,
    file_node: NodeInfo,
    pairs: list[Node],
    nodes: list[NodeInfo],
) -> list[_PropertyFunction]:
    """A new Function for each pair, with the owner crg gave its edges and the sites of its body."""
    pair_ids = {pair.id for pair in pairs}
    nodes_by_lines = by_lines(nodes)
    functions = []
    for pair in pairs:
        node = _function_node(parser, language, source, file_node, pair, nodes_by_lines)
        crg_owner = owner(enclosing_scopes(pair), nodes_by_lines)
        functions.append(_PropertyFunction(
            node=node,
            qualified_name=parser._node_qualified(node),
            crg_owner=parser._node_qualified(crg_owner) if crg_owner else file_node.file_path,
            unclaimed_sites=Counter(_own_sites(pair, pair_ids)),
        ))
    return functions


def _function_node(
    parser: CodeParser,
    language: str,
    source: bytes,
    file_node: NodeInfo,
    pair: Node,
    nodes_by_lines: defaultdict[Lines, list[NodeInfo]],
) -> NodeInfo:
    """The node crg makes for the shorthand method ``key(…) {…}`` written in place of *pair*."""
    name = text(pair.child_by_field_name("key"))
    value = pair.child_by_field_name("value")
    bare_parameter = value.child_by_field_name("parameter")
    if bare_parameter is not None:
        params = f"({text(bare_parameter)})"
    else:
        params = parser._get_params(value, language, source)
    is_test = crg_parser._is_test_function(
        name, file_node.file_path, (), repo_root=parser._repo_root
    )
    docstring = parser._get_docstring_summary(pair, language)
    pair_lines = lines(pair)
    return crg_parser.NodeInfo(
        kind="Test" if is_test else "Function",
        name=name,
        file_path=file_node.file_path,
        line_start=pair_lines.first,
        line_end=pair_lines.last,
        language=language,
        parent_name=_enclosing_class(pair, nodes_by_lines),
        params=params,
        return_type=parser._get_return_type(value, language, source),
        is_test=is_test,
        extra={"fork_rule": RULE_NAME, **({"docstring": docstring} if docstring else {})},
        identity_name=name,
    )


def _enclosing_class(pair: Node, nodes_by_lines: defaultdict[Lines, list[NodeInfo]]) -> str | None:
    """The qualified name of the innermost class crg stores around *pair*."""
    ancestor = pair.parent
    while ancestor is not None:
        if ancestor.type in _CLASS_SYNTAX:
            for node in nodes_by_lines[lines(ancestor)]:
                if node.kind == "Class":
                    return f"{node.parent_name}.{node.name}" if node.parent_name else node.name
        ancestor = ancestor.parent
    return None


def _own_sites(pair: Node, pair_ids: set[int]) -> list[_Site]:
    """The calls and names in *pair*'s function, except those of a property function in it."""
    sites = []
    pending = list(pair.child_by_field_name("value").children)
    while pending:
        node = pending.pop()
        if node.id in pair_ids:
            continue
        call = call_site(node)
        if call is not None:
            sites.append(_Site("CALLS", call.line, call.callee))
        if node.type == "call_expression":  # crg may make it a test block
            sites.append(_Site("CONTAINS", lines(node).first, _runner(node)))
        if node.type in _REFERENCE_SYNTAX:
            sites.append(_Site("REFERENCES", lines(node).first, text(node)))
        pending.extend(node.children)
    return sites


def _runner(call: Node) -> str:
    """The name a call starts with: ``describe`` for ``describe.only('x', …)``."""
    callee = call.child_by_field_name("function")
    while callee.type == "member_expression":
        callee = callee.child_by_field_name("object")
    return text(callee)


def _move_edges(edges: list[EdgeInfo], functions: list[_PropertyFunction]) -> list[EdgeInfo]:
    """Give each function the edges of its body that crg gave its owner."""
    by_owner: defaultdict[str, list[_PropertyFunction]] = defaultdict(list)
    for function in functions:
        by_owner[function.crg_owner].append(function)

    moved = []
    for edge in edges:
        function = _claimant(edge, by_owner[edge.source])
        if function is not None:
            edge = changed(edge, RULE_NAME, source=function.qualified_name)
        moved.append(edge)
    return moved


def _claimant(edge: EdgeInfo, candidates: list[_PropertyFunction]) -> _PropertyFunction | None:
    """The function whose body *edge* comes from and that has not been given that edge yet."""
    site = _site_of(edge)
    if site is None:
        return None
    for function in candidates:
        if function.unclaimed_sites[site] > 0:
            function.unclaimed_sites[site] -= 1
            return function
    return None


def _site_of(edge: EdgeInfo) -> _Site | None:
    """Where in the source *edge* comes from; None for a CONTAINS edge of a non-test-block."""
    if edge.kind != "CONTAINS":
        return _Site(edge.kind, edge.line, last_part(edge.target))
    name = edge.target.removeprefix(f"{edge.file_path}::")
    block = _TEST_BLOCK_NAME.fullmatch(name)
    if block is None:
        return None
    return _Site(edge.kind, edge.line, block["runner"])


def _contains_edge(parser: CodeParser, function: _PropertyFunction) -> EdgeInfo:
    """The CONTAINS edge crg gives a method: from its class, or from the file."""
    node = function.node
    if node.parent_name:
        container = parser._qualify(node.parent_name, node.file_path, None)
    else:
        container = node.file_path
    return crg_parser.EdgeInfo(
        kind="CONTAINS",
        source=container,
        target=function.qualified_name,
        file_path=node.file_path,
        line=node.line_start,
        extra={"fork_rule": RULE_NAME},
    )


def _resolved(
    parser: CodeParser, nodes: list[NodeInfo], edges: list[EdgeInfo], file_path: str
) -> list[EdgeInfo]:
    """*edges* with call targets resolved as crg does, each one that now resolves tagged."""
    resolved = parser._resolve_call_targets(nodes, edges, file_path)
    # crg's resolver gives back one edge per edge, in order.
    return [
        changed(after, RULE_NAME) if after.target != before.target else after
        for before, after in zip(edges, resolved, strict=True)
    ]


def _tested_by(parser: CodeParser, nodes: list[NodeInfo], edges: list[EdgeInfo]) -> list[EdgeInfo]:
    """The TESTED_BY edges crg makes: one back from each call a test makes."""
    tests = {parser._node_qualified(node) for node in nodes if node.is_test}
    return [
        crg_parser.EdgeInfo(
            kind="TESTED_BY",
            source=edge.target,
            target=edge.source,
            file_path=edge.file_path,
            line=edge.line,
            extra=edge.extra.copy(),
        )
        for edge in edges
        if edge.kind == "CALLS" and edge.source in tests
    ]
