"""Leave a call on a JavaScript global built-in unbound.

crg writes ``Date.now()`` as a CALLS edge to the name ``now``. Its ``bare_call_target`` resolver
then binds that name to a function ``now`` in the same file or in one file the caller imports, and
its parser binds it at once when ``now`` is imported, without looking at the receiver::

    import { now } from './helpers';
    const t = Date.now();       // crg: CALLS helpers.ts::now      fork: CALLS now, UNRESOLVED

``Date`` there is the global built-in: the call reaches no function in the repository. This rule
finds the calls whose receiver starts with a global name (``Date``, ``JSON``, ``window`` …) that
nothing in the file declares, points them back at the plain name, and marks them with crg's own
``unresolved_targets`` marker: the resolver skips such an edge, and crg's readers count it as
unbound. A test's call is also written as TESTED_BY from the called name; that edge is changed the
same way.
"""

from __future__ import annotations

import dataclasses
import functools
from typing import TYPE_CHECKING, NamedTuple

from tree_sitter import Query, QueryCursor

from ._edges import changed

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "global-builtin-receivers"

# Globals of the JavaScript language, the browser and Node.js that a call is made on.
GLOBAL_NAMES = frozenset({
    "Array", "Atomics", "BigInt", "Boolean", "Buffer", "Date", "Error", "Intl", "JSON", "Map",
    "Math", "Number", "Object", "Promise", "Proxy", "Reflect", "RegExp", "Set", "String", "Symbol",
    "URL", "WeakMap", "WeakSet", "console", "crypto", "document", "globalThis", "history",
    "localStorage", "location", "navigator", "performance", "process", "sessionStorage", "window",
})

# Every name in the file that could declare a global's name; a TypeScript class name is a
# `type_identifier`, a node the JavaScript grammar does not have.
_NAME_QUERY = {
    "javascript": "[(identifier) (shorthand_property_identifier_pattern)] @name",
    "typescript": "[(identifier) (type_identifier) (shorthand_property_identifier_pattern)] @name",
    "tsx": "[(identifier) (type_identifier) (shorthand_property_identifier_pattern)] @name",
}

# Where a name is declared: the parent's node type, and the field that holds the name (None: the
# name is a child the grammar gives no field).
_DECLARING_PLACES = frozenset({
    ("variable_declarator", "name"),
    ("required_parameter", "pattern"),
    ("optional_parameter", "pattern"),
    ("formal_parameters", None),
    ("arrow_function", "parameter"),
    ("rest_pattern", None),
    ("object_pattern", None),
    ("pair_pattern", "value"),
    ("array_pattern", None),
    ("import_specifier", "alias"),
    ("import_clause", None),
    ("namespace_import", None),
    ("function_declaration", "name"),
    ("class_declaration", "name"),
    ("catch_clause", "parameter"),
    ("for_in_statement", "left"),
})

# crg's marker for an edge that names no node: its resolver passes skip the edge.
_UNRESOLVED = "unresolved_targets"


class CallAt(NamedTuple):
    """A call by where crg writes it: its line and the target the parser gave it."""

    line: int
    target: str


def leave_global_builtin_calls_unbound(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Point each call on an undeclared global at its plain name, marked unresolved."""
    on_globals = [edge for edge in edges if _receiver_global(edge)]
    if not on_globals:
        return nodes, edges
    declared = _declared_names(parser, language, source)
    calls = {
        CallAt(edge.line, edge.target): _called_name(edge)
        for edge in on_globals
        if _receiver_global(edge) not in declared
    }
    return nodes, [_unbound(edge, calls) for edge in edges]


def _receiver_global(edge: EdgeInfo) -> str | None:
    """The global name a CALLS edge's receiver starts with, if it starts with one."""
    # crg records the callee as written in `member_call` (`window.localStorage.getItem`); its
    # `receiver` drops a leading `this.` and is missing when the parser bound the call itself.
    member_call = edge.extra.get("member_call")
    if not isinstance(member_call, str):
        return None
    first = member_call.split(".", 1)[0]
    return first if first in GLOBAL_NAMES else None


def _declared_names(parser: CodeParser, language: str, source: bytes) -> set[str]:
    """Every global's name the file declares anywhere: a variable, parameter, import, function,
    class or catch parameter."""
    ts_parser = parser._get_parser(language)
    root = ts_parser.parse(source).root_node
    query = _name_query(ts_parser.language, language)
    names = QueryCursor(query).captures(root).get("name", [])
    return {name.text.decode() for name in names if _declares(name)}


@functools.lru_cache(maxsize=None)
def _name_query(grammar: Language, language: str) -> Query:
    """The compiled query for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, _NAME_QUERY[language])


def _declares(name: Node) -> bool:
    """Whether *name* is where the file declares it, not a use of it."""
    parent = name.parent
    field = next(
        (parent.field_name_for_child(i) for i in range(parent.child_count)
         if parent.child(i).id == name.id),
        None,
    )
    # `import { Date as D }` declares D: the imported name is declared only without an alias.
    if (parent.type, field) == ("import_specifier", "name"):
        return parent.child_by_field_name("alias") is None
    return (parent.type, field) in _DECLARING_PLACES


def _called_name(edge: EdgeInfo) -> str:
    """The name the call is made with: the last part of what crg records as the member call."""
    return str(edge.extra["member_call"]).rsplit(".", 1)[-1]


def _unbound(edge: EdgeInfo, calls: dict[CallAt, str]) -> EdgeInfo:
    """*edge* pointed at the called name and marked unresolved, if it is one of *calls*."""
    if edge.kind == "CALLS" and CallAt(edge.line, edge.target) in calls:
        name = calls[CallAt(edge.line, edge.target)]
        return changed(_marked(edge), RULE_NAME, target=name)
    if edge.kind == "TESTED_BY" and CallAt(edge.line, edge.source) in calls:
        # The test's call written back from the called name: it follows the call.
        name = calls[CallAt(edge.line, edge.source)]
        return changed(_marked(edge), RULE_NAME, source=name)
    return edge


def _marked(edge: EdgeInfo) -> EdgeInfo:
    """*edge* with crg's marker for an edge that names no node."""
    return dataclasses.replace(edge, extra={**edge.extra, _UNRESOLVED: []})
