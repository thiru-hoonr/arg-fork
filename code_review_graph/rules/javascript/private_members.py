"""Store a private class member, as crg stores the same member without its ``#``.

crg reads a method's name from a list of name types that has no ``private_property_identifier``,
so ``class Store { #load() { return fetchIt(); } }`` gives no node and the call to ``fetchIt`` goes
to the file. Written ``load() {…}``, the same method is a Function ``load`` of ``Store`` that owns
the call. This rule makes the private member give that graph, named ``#load`` as the TypeScript
compiler names it. It covers methods (static, async, generator, getter and setter) and, in
TypeScript, fields whose value is a function (``#cache = (k) => read(k)``); crg stores no field
function in a ``.js`` file, private or not, so the rule leaves those.
"""

from __future__ import annotations

import dataclasses
from collections import Counter, defaultdict
from typing import TYPE_CHECKING, NamedTuple

from ... import parser as crg_parser  # parser.py imports this package: use it at call time only
from ._edges import changed
from ._syntax import (
    Lines,
    by_lines,
    call_site,
    last_part,
    lines,
    text,
)

if TYPE_CHECKING:
    from tree_sitter import Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "private-class-members"

# Most files have no private member, so they skip the second parse.
_MAYBE_PRIVATE = b"#"
_PRIVATE_NAME = "private_property_identifier"
# A TypeScript class field; crg stores one whose value is a function (`cache = () => …`).
_FIELD_SYNTAX = "public_field_definition"
# The field values crg stores as a Function, as it does for `const cache = () => …`.
_FIELD_FUNCTION_SYNTAX = frozenset({"arrow_function", "function_expression"})
# crg stores each of these as a Class and names the methods in it after it.
_CLASS_SYNTAX = frozenset({"abstract_class_declaration", "class", "class_declaration"})
# crg makes a REFERENCES edge for a name used as a value or a type; the name is one of these.
_REFERENCE_SYNTAX = frozenset({"identifier", "shorthand_property_identifier", "type_identifier"})


class _Member(NamedTuple):
    """A private class member that is a function: its declaration, name and function syntax."""

    declaration: Node  # the method, or the field
    name: str
    function: Node  # the method itself, or the field's value


class _Site(NamedTuple):
    """Where an edge comes from in the source: its kind, line, and the name it is about."""

    kind: str
    line: int
    name: str


@dataclasses.dataclass
class _MemberFunction:
    """A member's new node, and the edges of its body crg gave its owner, not yet moved."""

    node: NodeInfo
    qualified_name: str
    # The nodes crg gave the member's edges: the file for its body, wherever the class is, and the
    # class for the types of its parameters.
    crg_owners: tuple[str, ...]
    unclaimed_sites: Counter[_Site]


def add_private_class_members(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Add a Function for each private method or field function and give it its body's edges."""
    file_node = next((node for node in nodes if node.kind == "File"), None)
    if file_node is None or _MAYBE_PRIVATE not in source:
        return nodes, edges
    members = _private_members(parser, language, source)
    if not members:
        return nodes, edges

    functions = _member_functions(parser, language, source, file_node, members, nodes)
    all_nodes = nodes + [function.node for function in functions]
    moved = _move_edges(edges, functions) + [_contains_edge(parser, f) for f in functions]
    # crg makes TESTED_BY from a test's calls before these nodes existed: a member named like a
    # test (`#test_load`) needs its own. crg already resolved every target, `this.#load()` too.
    calls = [edge for edge in moved if edge.kind != "TESTED_BY"]
    return all_nodes, calls + _tested_by(parser, all_nodes, calls)


def _private_members(parser: CodeParser, language: str, source: bytes) -> list[_Member]:
    """Every private method, and every private TypeScript field whose value is a function."""
    root = parser._get_parser(language).parse(source).root_node
    members = []
    pending = [root]
    while pending:
        node = pending.pop()
        member = _member(node)
        if member is not None:
            members.append(member)
        pending.extend(node.children)
    return members


def _member(node: Node) -> _Member | None:
    """The private function *node* declares, or None when it declares none."""
    name = node.child_by_field_name("name")
    if name is None or name.type != _PRIVATE_NAME:
        return None
    if node.type == "method_definition":
        return _Member(node, text(name), node)
    value = node.child_by_field_name("value")
    if node.type == _FIELD_SYNTAX and value is not None and value.type in _FIELD_FUNCTION_SYNTAX:
        return _Member(node, text(name), value)
    return None


def _member_functions(
    parser: CodeParser,
    language: str,
    source: bytes,
    file_node: NodeInfo,
    members: list[_Member],
    nodes: list[NodeInfo],
) -> list[_MemberFunction]:
    """A new Function for each member, with the owner crg gave its edges and its body's sites."""
    member_ids = {member.declaration.id for member in members}
    nodes_by_lines = by_lines(nodes)
    functions = []
    for member in members:
        node = _function_node(parser, language, source, file_node, member, nodes_by_lines)
        crg_owners = [file_node.file_path]
        if node.parent_name:
            crg_owners.append(parser._qualify(node.parent_name, file_node.file_path, None))
        functions.append(_MemberFunction(
            node=node,
            qualified_name=parser._node_qualified(node),
            crg_owners=tuple(crg_owners),
            unclaimed_sites=Counter(_own_sites(member.function, member_ids)),
        ))
    return functions


def _function_node(
    parser: CodeParser,
    language: str,
    source: bytes,
    file_node: NodeInfo,
    member: _Member,
    nodes_by_lines: defaultdict[Lines, list[NodeInfo]],
) -> NodeInfo:
    """The node crg makes for the same member written without its ``#``."""
    # crg judges the twin by its name, `test_load`; the `#` is not part of that name.
    is_test = crg_parser._is_test_function(
        member.name.removeprefix("#"), file_node.file_path, repo_root=parser._repo_root
    )
    member_lines = lines(member.declaration)
    docstring = parser._get_docstring_summary(member.declaration, language)
    return crg_parser.NodeInfo(
        kind="Test" if is_test else "Function",
        name=member.name,
        file_path=file_node.file_path,
        line_start=member_lines.first,
        line_end=member_lines.last,
        language=language,
        parent_name=_enclosing_class(member.declaration, nodes_by_lines),
        params=parser._get_params(member.function, language, source),
        return_type=parser._get_return_type(member.function, language, source),
        is_test=is_test,
        extra={"fork_rule": RULE_NAME, **({"docstring": docstring} if docstring else {})},
    )


def _enclosing_class(
    declaration: Node, nodes_by_lines: defaultdict[Lines, list[NodeInfo]]
) -> str | None:
    """The qualified name of the innermost class crg stores around *declaration*."""
    ancestor = declaration.parent
    while ancestor is not None:
        if ancestor.type in _CLASS_SYNTAX:
            for node in nodes_by_lines[lines(ancestor)]:
                if node.kind == "Class":
                    return f"{node.parent_name}.{node.name}" if node.parent_name else node.name
        ancestor = ancestor.parent
    return None


def _own_sites(function: Node, member_ids: set[int]) -> list[_Site]:
    """The calls and names in *function*'s body, except those of another private member in it."""
    sites = []
    pending = list(function.children)
    while pending:
        node = pending.pop()
        if node.id in member_ids:
            continue
        call = call_site(node)
        if call is not None:
            sites.append(_Site("CALLS", call.line, call.callee))
        if node.type in _REFERENCE_SYNTAX:
            sites.append(_Site("REFERENCES", lines(node).first, text(node)))
        pending.extend(node.children)
    return sites


def _move_edges(edges: list[EdgeInfo], functions: list[_MemberFunction]) -> list[EdgeInfo]:
    """Give each function the edges of its body that crg gave its owner."""
    by_owner: defaultdict[str, list[_MemberFunction]] = defaultdict(list)
    for function in functions:
        for crg_owner in function.crg_owners:
            by_owner[crg_owner].append(function)

    moved = []
    for edge in edges:
        function = _claimant(edge, by_owner[edge.source])
        if function is not None:
            edge = changed(edge, RULE_NAME, source=function.qualified_name)
        moved.append(edge)
    return moved


def _claimant(edge: EdgeInfo, candidates: list[_MemberFunction]) -> _MemberFunction | None:
    """The function whose body *edge* comes from and that has not been given that edge yet."""
    site = _Site(edge.kind, edge.line, last_part(edge.target))
    for function in candidates:
        if function.unclaimed_sites[site] > 0:
            function.unclaimed_sites[site] -= 1
            return function
    return None


def _contains_edge(parser: CodeParser, function: _MemberFunction) -> EdgeInfo:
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
