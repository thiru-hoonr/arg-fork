"""Store a method that only shares a test runner's name, ``/a/.test(s)``, as the call it is.

In a test file crg stores every call whose callee ends in a runner's name as a test block:
``if (/a/.test(s))`` on line 2 becomes a Test ``test@L2``, which takes the calls in its arguments
and gives no CALLS edge for ``test``. Written ``/a/.exec(s)``, the same call is a plain call: a
CALLS edge from the enclosing block or function, which also owns the calls in its arguments.
This rule makes a runner-named method on anything but a runner give that same graph. A method
on a runner, such as Playwright's ``test.describe`` or ``test.only.describe``, stays a block.
"""

from __future__ import annotations

import functools
import re
from collections import defaultdict
from typing import TYPE_CHECKING, NamedTuple

from tree_sitter import Query, QueryCursor

from ... import parser as crg_parser  # parser.py imports this package: use it at call time only
from ._edges import given_to_owner
from ._syntax import Lines, by_lines, enclosing_scopes, lines, owner, text

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "runner-named-methods"

# `{runners}` is filled with crg's runner names when the query is compiled. crg names blocks only
# after runners, so other methods could never pair with one; the filter only saves reading them.
_RUNNER_NAMED_METHOD_QUERY = """
(call_expression
  function: (member_expression
    object: (_) @object
    property: (property_identifier) @method)
  (#any-of? @method {runners})) @call
"""
# A cheap test on the bytes: most files call no method named like a runner, so they skip the
# second parse. A comment between the dot and the name hides the call from this.
_MAYBE_RUNNER_NAMED_METHOD = re.compile(
    rb"\.\s*(?:describe|it|test|beforeEach|afterEach|beforeAll|afterAll|suite)\b"
)


class _TestKey(NamedTuple):
    """The name and lines of the test block crg stores for a call."""

    name: str
    lines: Lines


class _RunnerNamedMethod(NamedTuple):
    """A runner-named method call, crg's block for it, and the node crg gives a plain call there."""

    call: Node
    block: NodeInfo
    owner: NodeInfo | None  # None: the file


class _FileScope(NamedTuple):
    """What crg reads from the whole file to resolve a call: its imports and its own names."""

    import_map: dict[str, str]
    defined_names: set[str]


def store_runner_named_methods_as_calls(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Replace crg's block for each runner-named method on a non-runner by a plain call."""
    if not _MAYBE_RUNNER_NAMED_METHOD.search(source):
        return nodes, edges
    root = parser._get_parser(language).parse(source).root_node
    calls = _runner_named_method_calls(parser, language, root)
    pairs = _pair_with_blocks(parser, source, calls, nodes)
    if not pairs:
        return nodes, edges

    blocks = {id(block) for block, _ in pairs}
    kept_nodes = [node for node in nodes if id(node) not in blocks]
    kept_by_lines = by_lines(kept_nodes)
    methods = [
        _RunnerNamedMethod(call, block, owner(enclosing_scopes(call), kept_by_lines))
        for block, call in pairs
    ]
    return kept_nodes, (
        _edges_given_to_owners(parser, edges, methods)
        + _call_edges(parser, language, source, root, kept_nodes, methods)
    )


def _runner_named_method_calls(parser: CodeParser, language: str, root: Node) -> list[Node]:
    """Every call of a runner-named method on something that is not a runner, in source order."""
    query = _runner_named_method_query(parser._get_parser(language).language)
    calls = [
        captures["call"][0]
        for _, captures in QueryCursor(query).matches(root)
        if not _is_runner(captures["object"][0])
    ]
    return sorted(calls, key=lambda call: call.start_byte)


@functools.lru_cache(maxsize=None)
def _runner_named_method_query(grammar: Language) -> Query:
    """The compiled query for *grammar*; compiling is slow, so it is done once per grammar."""
    runners = " ".join(f'"{name}"' for name in sorted(crg_parser._TEST_RUNNER_NAMES))
    return Query(grammar, _RUNNER_NAMED_METHOD_QUERY.format(runners=runners))


def _is_runner(syntax: Node) -> bool:
    """Whether *syntax* is a runner, alone or with modifiers: ``test``, ``test.only``."""
    modifiers = crg_parser.CodeParser._TEST_MODIFIER_SUFFIXES
    while (
        syntax.type == "member_expression"
        and text(syntax.child_by_field_name("property")) in modifiers
    ):
        syntax = syntax.child_by_field_name("object")
    return syntax.type == "identifier" and text(syntax) in crg_parser._TEST_RUNNER_NAMES


def _pair_with_blocks(
    parser: CodeParser, source: bytes, calls: list[Node], nodes: list[NodeInfo]
) -> list[tuple[NodeInfo, Node]]:
    """Match each test block crg made from a runner-named method call with that call.

    crg makes a block only in a test file, so outside one no call finds a block. Two calls of one
    name on one line give two blocks of one name.
    """
    unmatched: defaultdict[_TestKey, list[Node]] = defaultdict(list)
    for call in calls:
        unmatched[_TestKey(_block_name(parser, source, call), lines(call))].append(call)

    pairs = []
    for node in nodes:
        candidates = unmatched[_TestKey(node.name, Lines(node.line_start, node.line_end))]
        if candidates:
            pairs.append((node, candidates.pop(0)))
    return pairs


def _block_name(parser: CodeParser, source: bytes, call: Node) -> str:
    """The name crg gives *call*'s block: ``describe:The id@L2`` for ``z.describe('The id')``."""
    method = text(call.child_by_field_name("function").child_by_field_name("property"))
    description = parser._get_test_description(call, source)
    base = f"{method}:{description}" if description else method
    return f"{base}@L{lines(call).first}"


def _edges_given_to_owners(
    parser: CodeParser, edges: list[EdgeInfo], methods: list[_RunnerNamedMethod]
) -> list[EdgeInfo]:
    """*edges* without the blocks: what a block made goes to the node crg gives a plain call."""
    owners = {parser._node_qualified(method.block): method.owner for method in methods}
    kept = []
    for edge in edges:
        if edge.kind in ("CONTAINS", "TESTED_BY") and edge.target in owners:
            continue  # the edge that holds a block, or the reverse of a block's call
        if edge.source in owners:
            kept.extend(given_to_owner(parser, edge, owners[edge.source], RULE_NAME))
        else:
            kept.append(edge)
    return kept


def _call_edges(
    parser: CodeParser,
    language: str,
    source: bytes,
    root: Node,
    nodes: list[NodeInfo],
    methods: list[_RunnerNamedMethod],
) -> list[EdgeInfo]:
    """The CALLS edge crg makes for each method as a plain call, with its TESTED_BY."""
    file_path = methods[0].block.file_path
    scope = _FileScope(*parser._collect_file_scope(root, language, source, file_path))
    owners: dict[str, NodeInfo | None] = {}
    calls = []
    for method in methods:
        owner_name = parser._node_qualified(method.owner) if method.owner else file_path
        owners[owner_name] = method.owner
        calls.append(_plain_call(parser, language, method, owner_name, scope))

    # After its walk crg corrects targets: first from typed receivers, then from the file's nodes.
    typed_targets = parser._collect_typed_call_targets(root, language, file_path, *scope)
    typed = parser._apply_typed_call_targets(calls, typed_targets, language)
    resolved = parser._resolve_call_targets(nodes, typed, file_path)
    return [
        given
        for edge in resolved
        for given in given_to_owner(parser, edge, owners[edge.source], RULE_NAME)
    ]


def _plain_call(
    parser: CodeParser,
    language: str,
    method: _RunnerNamedMethod,
    owner_name: str,
    scope: _FileScope,
) -> EdgeInfo:
    """The CALLS edge crg's walk makes for *method*'s call when it reads it as a member call."""
    name = text(method.call.child_by_field_name("function").child_by_field_name("property"))
    receiver, _ = parser._get_member_call_receiver_method(method.call, language)
    member_call = parser._get_js_member_call_name(method.call)
    extra = {"member_call": member_call} if member_call else {}
    if receiver:
        extra["receiver"] = receiver
    return crg_parser.EdgeInfo(
        kind="CALLS",
        source=owner_name,  # set before resolving: crg resolves a call in its source's class
        target=_call_target(parser, language, name, receiver, method.block, scope),
        file_path=method.block.file_path,
        line=lines(method.call).first,
        extra=extra,  # given_to_owner tags it with this rule
    )


def _call_target(
    parser: CodeParser,
    language: str,
    name: str,
    receiver: str | None,
    block: NodeInfo,
    scope: _FileScope,
) -> str:
    """The target crg's walk writes for a member call named *name*."""
    if receiver == "this" and block.parent_name:
        return parser._qualify(name, block.file_path, block.parent_name)
    if receiver:
        return name  # the method of the receiver's type: crg's typed-receiver pass names it
    return parser._resolve_call_target(
        name, block.file_path, language, scope.import_map, scope.defined_names
    )
