"""Store a function passed to ``useCallback``, as crg stores the same function passed to ``memo``.

crg looks through the wrappers it knows return a component (``memo``, ``forwardRef``, …) and
stores ``const save = memo((x) => { api.post(x); }, [api])`` as a Function ``save`` that owns
``api.post``. ``useCallback`` is not among them, so ``const save = useCallback((x) => {
api.post(x); }, [api])`` gives no node and ``api.post`` is called by the enclosing component.
``useCallback`` returns the very function it is given, unlike ``useMemo``, which returns what the
function returns. This rule makes ``useCallback`` give the ``memo`` graph: a Function ``save``
that owns the calls and names in its body, while the ``useCallback`` call itself stays with the
component, where it runs.

As crg does for ``memo``, the rule takes only a function written in place, named by a declared
variable, outside a test's body: ``useCallback(debounce(fn))``, ``save = useCallback(fn)`` and
``{ onSave: useCallback(fn) }`` stay as crg makes them.
"""

from __future__ import annotations

import dataclasses
import re
from collections import Counter, defaultdict
from typing import TYPE_CHECKING, NamedTuple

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
    from tree_sitter import Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "use-callback-functions"

_HOOK = "useCallback"
# Most files never call the hook, so they skip the second parse.
_MAYBE_USE_CALLBACK = re.compile(rb"\buseCallback\b")
# crg unwraps a wrapper only when the function is its first argument and written in place; a
# generator returns an iterator, so crg does not take one.
_CALLBACK_SYNTAX = frozenset({"arrow_function", "function_expression"})
# crg takes at most the function and one more argument: memo's comparator, useCallback's deps.
_MOST_ARGUMENTS = 2
# Grammar extras that tree-sitter lists among a call's arguments: `useCallback(/* why */ fn)`.
_COMMENT_SYNTAX = frozenset({"comment", "html_comment"})
# crg stores each of these as a Class and names the functions in it after it.
_CLASS_SYNTAX = frozenset({"abstract_class_declaration", "class", "class_declaration"})
# crg makes a REFERENCES edge for a name used as a value or a type; the name is one of these.
_REFERENCE_SYNTAX = frozenset({"identifier", "shorthand_property_identifier", "type_identifier"})


class _Callback(NamedTuple):
    """A ``const name = useCallback(fn, deps)``: the declaration, its name and the function."""

    declaration: Node
    name: str
    function: Node


class _Site(NamedTuple):
    """Where an edge comes from in the source: its kind, line, and the name it is about."""

    kind: str
    line: int
    name: str


@dataclasses.dataclass
class _CallbackFunction:
    """A callback's new node, and the edges of its body crg gave its owner, not yet moved."""

    node: NodeInfo
    qualified_name: str
    crg_owner: str  # the node crg gave the callback's edges: the enclosing function, or the file
    unclaimed_sites: Counter[_Site]


def add_use_callback_functions(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Add a Function for each ``const name = useCallback(fn, …)`` and give it its body's edges."""
    file_node = next((node for node in nodes if node.kind == "File"), None)
    if file_node is None or not _MAYBE_USE_CALLBACK.search(source):
        return nodes, edges
    callbacks = _callbacks(parser, language, source)
    functions = _callback_functions(parser, language, source, file_node, callbacks, nodes)
    if not functions:
        return nodes, edges

    all_nodes = nodes + [function.node for function in functions]
    moved = _move_edges(edges, functions) + [_contains_edge(parser, f) for f in functions]
    # crg resolves call targets against the file's nodes, then makes TESTED_BY from the resolved
    # calls; both ran before these nodes existed, so both run again.
    calls = [edge for edge in moved if edge.kind != "TESTED_BY"]
    resolved = _resolved(parser, all_nodes, calls, file_node.file_path)
    return all_nodes, resolved + _tested_by(parser, all_nodes, resolved)


def _callbacks(parser: CodeParser, language: str, source: bytes) -> list[_Callback]:
    """Every ``const name = useCallback(fn, …)`` in *source* whose ``fn`` is written in place."""
    root = parser._get_parser(language).parse(source).root_node
    callbacks = []
    pending = [root]
    while pending:
        node = pending.pop()
        if node.type == "variable_declarator":
            callback = _callback(node)
            if callback is not None:
                callbacks.append(callback)
        pending.extend(node.children)
    return callbacks


def _callback(declarator: Node) -> _Callback | None:
    """The callback *declarator* declares, or None when it is not ``name = useCallback(fn, …)``."""
    name = declarator.child_by_field_name("name")
    value = declarator.child_by_field_name("value")
    if name is None or name.type != "identifier" or value is None:
        return None
    if value.type != "call_expression" or not _calls_the_hook(value):
        return None
    arguments = value.child_by_field_name("arguments")
    values = [arg for arg in arguments.named_children if arg.type not in _COMMENT_SYNTAX]
    if not values or len(values) > _MOST_ARGUMENTS or values[0].type not in _CALLBACK_SYNTAX:
        return None
    return _Callback(declarator.parent, text(name), values[0])


def _calls_the_hook(call: Node) -> bool:
    """Whether *call* calls ``useCallback`` or ``React.useCallback``, as crg names a wrapper."""
    callee = call.child_by_field_name("function")
    if callee.type == "identifier":
        return text(callee) == _HOOK
    if callee.type == "member_expression":
        receiver = callee.child_by_field_name("object")
        return (
            receiver.type == "identifier"
            and text(receiver) == "React"
            and text(callee.child_by_field_name("property")) == _HOOK
        )
    return False


def _callback_functions(
    parser: CodeParser,
    language: str,
    source: bytes,
    file_node: NodeInfo,
    callbacks: list[_Callback],
    nodes: list[NodeInfo],
) -> list[_CallbackFunction]:
    """A new Function for each callback outside a test's body, with the sites of its body."""
    callback_ids = {callback.function.id for callback in callbacks}
    nodes_by_lines = by_lines(nodes)
    functions = []
    for callback in callbacks:
        crg_owner = owner(enclosing_scopes(callback.declaration), nodes_by_lines)
        if crg_owner is not None and crg_owner.is_test:
            continue  # crg keeps a wrapped function in a test's body as the test's fixture
        node = _function_node(parser, language, source, file_node, callback, nodes_by_lines)
        functions.append(_CallbackFunction(
            node=node,
            qualified_name=parser._node_qualified(node),
            crg_owner=parser._node_qualified(crg_owner) if crg_owner else file_node.file_path,
            unclaimed_sites=Counter(_own_sites(callback.function, callback_ids)),
        ))
    return functions


def _function_node(
    parser: CodeParser,
    language: str,
    source: bytes,
    file_node: NodeInfo,
    callback: _Callback,
    nodes_by_lines: defaultdict[Lines, list[NodeInfo]],
) -> NodeInfo:
    """The node crg makes for ``const name = memo(fn, …)`` written in place of *callback*."""
    is_test = crg_parser._is_test_function(
        callback.name, file_node.file_path, repo_root=parser._repo_root
    )
    declaration_lines = lines(callback.declaration)
    return crg_parser.NodeInfo(
        kind="Test" if is_test else "Function",
        name=callback.name,
        file_path=file_node.file_path,
        line_start=declaration_lines.first,
        line_end=declaration_lines.last,
        language=language,
        parent_name=_enclosing_class(callback.declaration, nodes_by_lines),
        params=parser._get_params(callback.function, language, source),
        return_type=parser._get_return_type(callback.function, language, source),
        is_test=is_test,
        extra={"fork_rule": RULE_NAME},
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


def _own_sites(function: Node, callback_ids: set[int]) -> list[_Site]:
    """The calls and names in *function*'s body, except those of another callback in it."""
    sites = []
    pending = list(function.children)
    while pending:
        node = pending.pop()
        if node.id in callback_ids:
            continue
        call = call_site(node)
        if call is not None:
            sites.append(_Site("CALLS", call.line, call.callee))
        if node.type in _REFERENCE_SYNTAX:
            sites.append(_Site("REFERENCES", lines(node).first, text(node)))
        pending.extend(node.children)
    return sites


def _move_edges(edges: list[EdgeInfo], functions: list[_CallbackFunction]) -> list[EdgeInfo]:
    """Give each function the edges of its body that crg gave its owner."""
    by_owner: defaultdict[str, list[_CallbackFunction]] = defaultdict(list)
    for function in functions:
        by_owner[function.crg_owner].append(function)

    moved = []
    for edge in edges:
        function = _claimant(edge, by_owner[edge.source])
        if function is not None:
            edge = changed(edge, RULE_NAME, source=function.qualified_name)
        moved.append(edge)
    return moved


def _claimant(edge: EdgeInfo, candidates: list[_CallbackFunction]) -> _CallbackFunction | None:
    """The function whose body *edge* comes from and that has not been given that edge yet."""
    site = _Site(edge.kind, edge.line, last_part(edge.target))
    for function in candidates:
        if function.unclaimed_sites[site] > 0:
            function.unclaimed_sites[site] -= 1
            return function
    return None


def _contains_edge(parser: CodeParser, function: _CallbackFunction) -> EdgeInfo:
    """The CONTAINS edge crg gives a function: from its class, or from the file."""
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
