"""Give each load of a module its own IMPORTS_FROM edge, as crg gives each ``import`` statement.

crg keeps one edge per module for ``require`` and ``import()`` calls. A second load of a module
the file already loads adds nothing, and a stronger load moves the earlier edge to its own line::

    import type { a } from './m';   // crg: no edge   fork: IMPORTS_FROM m.js, line 1, type_only
    const y = require('./m');       // crg: IMPORTS_FROM m.js, line 2 (moved here from line 1)

Two ``import`` statements of one module keep two edges, so a file that loads a module twice
reads as loading it once only when a call is one of the loads. The twin of each load is the file
with that load alone (each other load of the module written as ``require(0)``, which loads
nothing, or blanked when it is an ``import`` statement); this rule reads one twin per round, the
n-th load of every repeated module kept, and adds the IMPORTS_FROM edges crg gives the kept loads.
"""

from __future__ import annotations

import functools
from collections import defaultdict
from typing import TYPE_CHECKING, NamedTuple

from tree_sitter import Query, QueryCursor

from ._edges import Edit, changed, file_path, rewritten, twin_edges

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "repeated-module-loads"

# crg's own module reader decides which calls load a module; the query only finds candidates.
_LOAD_QUERY = """
(import_statement source: (string)) @statement
(call_expression) @call
"""


class Load(NamedTuple):
    """One load of a module: the syntax that loads it, the edits that unload it, and its module."""

    node: Node
    unload: Edit
    target: str


class EdgeKey(NamedTuple):
    """What makes two import edges the same edge: all they record, the rule tag aside."""

    source: str
    target: str
    line: int
    extra: str


def add_repeated_module_loads(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Add the IMPORTS_FROM edge crg gives each load of a module when that load is alone."""
    repeated = _repeated_loads(parser, language, source, str(file_path(nodes)))
    if not repeated:
        return nodes, edges
    already_made = {_key(edge) for edge in edges if edge.kind == "IMPORTS_FROM"}
    added: dict[EdgeKey, EdgeInfo] = {}
    for twin in _twins(source, repeated):
        # A twin parses with an error only when the file does: then every twin adds nothing.
        for edge in twin_edges(parser, language, nodes, twin, RULE_NAME) or []:
            key = _key(edge)
            if edge.kind == "IMPORTS_FROM" and key not in already_made:
                added[key] = changed(edge, RULE_NAME)
    return nodes, edges + list(added.values())


def _repeated_loads(
    parser: CodeParser, language: str, source: bytes, path: str
) -> dict[str, list[Load]]:
    """The loads of each module the file loads more than once, at least once by a call."""
    by_target: dict[str, list[Load]] = defaultdict(list)
    for load in _loads(parser, language, source, path):
        by_target[load.target].append(load)
    return {
        target: loads
        for target, loads in by_target.items()
        if len(loads) > 1 and any(load.node.type == "call_expression" for load in loads)
    }


def _loads(parser: CodeParser, language: str, source: bytes, path: str) -> list[Load]:
    """Every ``import`` statement, and every ``require``/``import()`` crg reads a module from."""
    ts_parser = parser._get_parser(language)
    root = ts_parser.parse(source).root_node
    captures = QueryCursor(_load_query(ts_parser.language)).captures(root)
    loads = []
    for statement in captures.get("statement", []):
        module = statement.child_by_field_name("source").text.decode()[1:-1]  # quotes off
        target = _target(parser, module, path, language)
        loads.append(Load(statement, _blanked(statement), target))
    for call in captures.get("call", []):
        module = parser._js_static_module_target(call)
        if module is not None:
            argument = call.child_by_field_name("arguments").named_children[0]
            unload = Edit(argument.start_byte, argument.end_byte, b"0")
            loads.append(Load(call, unload, _target(parser, module, path, language)))
    return loads


@functools.lru_cache(maxsize=None)
def _load_query(grammar: Language) -> Query:
    """The compiled query for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, _LOAD_QUERY)


def _blanked(statement: Node) -> Edit:
    """The edit that turns *statement* into spaces, its line breaks kept so every line stays."""
    text = bytes(b if b == ord("\n") else ord(" ") for b in statement.text)
    return Edit(statement.start_byte, statement.end_byte, text)


def _target(parser: CodeParser, module: str, path: str, language: str) -> str:
    """The target crg writes for *module*: the file it resolves to, or the module as written."""
    return parser._resolve_module_to_file(module, path, language) or module


def _twins(source: bytes, repeated: dict[str, list[Load]]) -> list[bytes]:
    """One twin per round: the n-th load of each repeated module kept, every other load unloaded."""
    rounds = max(len(loads) for loads in repeated.values())
    twins = []
    for kept in range(rounds):
        edits = [
            load.unload
            for loads in repeated.values()
            for index, load in enumerate(loads)
            if index != kept
        ]
        twins.append(rewritten(source, edits))
    return twins


def _key(edge: EdgeInfo) -> EdgeKey:
    """The key two import edges share when they are the same edge."""
    extra = repr(sorted((k, v) for k, v in edge.extra.items() if k != "fork_rule"))
    return EdgeKey(edge.source, edge.target, edge.line, extra)
