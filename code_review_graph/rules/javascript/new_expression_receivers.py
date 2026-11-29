"""Bind a call on a variable made with ``new`` to its class's method.

crg reads a receiver's class only from a type annotation. A variable made with ``new`` has none,
so a call on it is bound by name alone, and with two classes that both have the method crg can
only call it AMBIGUOUS::

    import { MaxLimit } from './limits';     // MaxLimit has check()
    import { Other } from './other';         // so does Other
    const limit = new MaxLimit();
    limit.check();    // crg: CALLS check, AMBIGUOUS      fork: CALLS limits.ts::MaxLimit.check

TypeScript gives ``limit`` the type ``MaxLimit``. The twin writes that type down,
``const limit: MaxLimit = new MaxLimit();``, and crg binds the call through it. This rule reads the
twin and takes crg's binding from it for each call on such a variable, and for the TESTED_BY a
test writes back from that call. Only those edges: the annotation also gives the twin REFERENCES
edges to the type, which the file does not have. JavaScript has no annotations, so no twin.
"""

from __future__ import annotations

import dataclasses
import functools
from typing import TYPE_CHECKING, NamedTuple

from tree_sitter import Query, QueryCursor

from ._edges import Edit, changed, rewritten, twin_through_earlier_rules

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "new-expression-receiver-types"

# `const x = new X(…)`: a plain name made from a class named by a plain name. Type arguments are
# not written into the twin: crg reads only the class name of an annotation.
_DECLARATION_QUERY = """
(variable_declarator
  name: (identifier) @name
  value: (new_expression constructor: (identifier) @class)) @declarator
"""

# `import RedisCache from './AdapterCacheRedis'`: given this name as a type, crg looks for a class
# `RedisCache` in that file, not its default export, so even the twin binds to no node.
_DEFAULT_IMPORT_QUERY = "(import_clause (identifier) @default)"

# Only TypeScript can write a variable's type.
_LANGUAGES = frozenset({"typescript", "tsx"})


class TypedVariable(NamedTuple):
    """A variable made with ``new``: its name, where its name ends, and its class's name."""

    name: str
    name_end: int
    type_text: str


class CallKey(NamedTuple):
    """A call edge by what the twin leaves alone: kind, the end it does not bind, line, receiver
    and method; crg keys the calls it binds through a type the same way."""

    kind: str
    unbound_end: str
    line: int
    receiver: str
    method: str


def type_new_expression_receivers(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Give each call on a variable made with ``new`` the binding crg makes for the typed twin."""
    if language not in _LANGUAGES:
        return nodes, edges
    variables = _typed_variables(parser, language, source)
    names = {variable.name for variable in variables}
    if not any(_receiver(edge) in names for edge in edges):
        return nodes, edges
    twin = twin_through_earlier_rules(
        parser, language, nodes, _twin_source(source, variables), type_new_expression_receivers
    )
    if twin is None:
        return nodes, edges
    bindings = _twin_bindings(twin)
    return nodes, [_bound(edge, bindings) for edge in edges]


def _typed_variables(parser: CodeParser, language: str, source: bytes) -> list[TypedVariable]:
    """Every variable the file makes with ``new`` and writes no type for."""
    ts_parser = parser._get_parser(language)
    root = ts_parser.parse(source).root_node
    matches = QueryCursor(_query(ts_parser.language, _DECLARATION_QUERY)).matches(root)
    default_imports = _default_imports(ts_parser.language, root)
    return [
        _typed_variable(captures["declarator"][0], captures["name"][0], captures["class"][0])
        for _, captures in matches
        if captures["declarator"][0].child_by_field_name("type") is None
        and _text(captures["class"][0]) not in default_imports
    ]


def _default_imports(grammar: Language, root: Node) -> set[str]:
    """The names the file gives its default imports."""
    names = QueryCursor(_query(grammar, _DEFAULT_IMPORT_QUERY)).captures(root).get("default", [])
    return {_text(name) for name in names}


@functools.lru_cache(maxsize=None)
def _query(grammar: Language, text: str) -> Query:
    """*text* compiled for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, text)


def _typed_variable(declarator: Node, name: Node, made_from: Node) -> TypedVariable:
    """*declarator*'s variable, with the class it is made from as its type."""
    return TypedVariable(_text(name), name.end_byte, _text(made_from))


def _text(node: Node) -> str:
    """*node*'s source text."""
    return node.text.decode() if node.text else ""


def _receiver(edge: EdgeInfo) -> str | None:
    """The receiver crg records for a member call, if the edge is one."""
    receiver = edge.extra.get("receiver")
    return receiver if isinstance(receiver, str) else None


def _twin_source(source: bytes, variables: list[TypedVariable]) -> bytes:
    """*source* with each variable's type written after its name, on the same line."""
    return rewritten(source, [
        Edit(variable.name_end, variable.name_end, f": {variable.type_text}".encode())
        for variable in variables
    ])


def _twin_bindings(twin: list[EdgeInfo]) -> dict[CallKey, EdgeInfo]:
    """The twin's bound call edges, by key."""
    # Every bound edge, not only those on the variables: elsewhere the twin binds as the file did,
    # so taking its binding there changes nothing. crg binds a typed call by its line, receiver
    # and method, so edges with one key are bound one way.
    return {
        key: edge for edge in twin
        if (key := _key(edge)) is not None and _is_bound(edge)
    }


def _key(edge: EdgeInfo) -> CallKey | None:
    """*edge*'s key: a CALLS edge by its caller, a TESTED_BY edge by its test."""
    # Not `member_call`: crg leaves it out of a call whose receiver and method are on two lines.
    receiver = _receiver(edge)
    if receiver is None:
        return None
    if edge.kind == "CALLS":
        return CallKey(edge.kind, edge.source, edge.line, receiver, _method(edge.target))
    if edge.kind == "TESTED_BY":
        return CallKey(edge.kind, edge.target, edge.line, receiver, _method(edge.source))
    return None


def _method(called: str) -> str:
    """The method's name in a called end, bound (`file::Class.method`) or not (`method`)."""
    return called.rsplit("::", 1)[-1].rsplit(".", 1)[-1]


def _is_bound(edge: EdgeInfo) -> bool:
    """Whether crg bound the called end to a node: the twin is used only where it binds."""
    called = edge.target if edge.kind == "CALLS" else edge.source
    return "::" in called


def _bound(edge: EdgeInfo, bindings: dict[CallKey, EdgeInfo]) -> EdgeInfo:
    """*edge* as the twin binds it, tagged; *edge* itself where the twin does not bind it."""
    key = _key(edge)
    twin = bindings.get(key) if key is not None else None
    if twin is None or _same_call(edge, twin):
        return edge
    return changed(_with_twin_extra(edge, twin), RULE_NAME, source=twin.source, target=twin.target)


def _same_call(edge: EdgeInfo, twin: EdgeInfo) -> bool:
    """Whether the twin records *edge* as the file does."""
    # The twin is read through the same earlier rules, so an earlier rule's tag is on both.
    return (edge.source, edge.target, edge.extra) == (twin.source, twin.target, twin.extra)


def _with_twin_extra(edge: EdgeInfo, twin: EdgeInfo) -> EdgeInfo:
    """*edge* with the twin's extra: what crg records once it binds a call through its type."""
    return dataclasses.replace(edge, extra=dict(twin.extra))
