"""Give a re-export (``export … from 'm'``) the IMPORTS_FROM edge crg gives an import of ``m``.

crg reads imports only from ``import`` statements, so a re-export names a module and gets no edge,
and a barrel file made of re-exports looks as if it depends on nothing::

    export { A } from './b';   // crg: no edge   fork: IMPORTS_FROM b.ts, line 1
    import './b';              // crg: IMPORTS_FROM b.ts, line 1 (the twin)

This rule gives each re-export the edge crg gives an import of the same module on the same line:
crg's own reader makes it, so the target is resolved as crg resolves an import, and it is
``type_only`` when only types are re-exported (``export type { A } from``,
``export { type A } from``), as for ``import type``.
"""

from __future__ import annotations

import dataclasses
import functools
from typing import TYPE_CHECKING

from tree_sitter import Query, QueryCursor

from ...constants import IMPORT_CONTEXT_KEY, IMPORT_CONTEXT_TYPE_ONLY
from ._edges import changed

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "reexport-imports"

# Only an export with a `source` names a module: `export default './b'` is a value, not a source.
_REEXPORT_QUERY = """
(export_statement source: (string)) @statement
"""


def add_reexport_imports(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Add the IMPORTS_FROM edge crg gives an import of the module each re-export names."""
    file_path = _file_path(nodes)
    added = [
        edge
        for statement in _reexport_statements(parser, language, source)
        for edge in _import_edges(parser, statement, language, source, file_path)
    ]
    return nodes, edges + added


def _file_path(nodes: list[NodeInfo]) -> str:
    """The path crg writes as the source of the file's own edges: its File node's."""
    return next(node.file_path for node in nodes if node.kind == "File")


def _reexport_statements(parser: CodeParser, language: str, source: bytes) -> list[Node]:
    """Every ``export … from`` statement in the file that tree-sitter parses without error."""
    ts_parser = parser._get_parser(language)
    root = ts_parser.parse(source).root_node
    statements = [
        captures["statement"][0]
        for _, captures in QueryCursor(_reexport_query(ts_parser.language)).matches(root)
    ]
    # tree-sitter cannot parse `export type * from './b'`: the `type` lands in an ERROR node, so
    # crg's reader would call a type-only re-export a value import. Such a statement is left out.
    return [statement for statement in statements if not statement.has_error]


@functools.lru_cache(maxsize=None)
def _reexport_query(grammar: Language) -> Query:
    """The compiled query for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, _REEXPORT_QUERY)


def _import_edges(
    parser: CodeParser, statement: Node, language: str, source: bytes, file_path: str
) -> list[EdgeInfo]:
    """The edges crg's import reader makes for *statement*, as for an import of its module."""
    edges: list[EdgeInfo] = []
    # crg's reader takes the module from the statement's string child, resolves it as it
    # resolves an import, and reads a `type` keyword after `export` as it reads `import type`.
    parser._extract_imports(statement, language, source, file_path, edges)
    type_only = _exports_only_type_names(parser, statement, file_path)
    return [_tagged(edge, type_only) for edge in edges]


def _exports_only_type_names(parser: CodeParser, statement: Node, file_path: str) -> bool:
    """Whether every name re-exported is a ``type`` one, as crg reads ``import { type A }``."""
    # crg looks for such names only in an import clause, so the export clause is read here.
    clause = next(
        (child for child in statement.named_children if child.type == "export_clause"), None
    )
    if clause is None:
        return False
    specifiers = [child for child in clause.named_children if child.type == "export_specifier"]
    return (
        bool(specifiers)
        and all(any(part.type == "type" for part in spec.children) for spec in specifiers)
        # crg's exception: under `verbatimModuleSyntax` tsc keeps the statement, which loads it.
        and not parser._tsconfig_resolver.keeps_empty_imports(file_path)
    )


def _tagged(edge: EdgeInfo, type_only: bool) -> EdgeInfo:
    """*edge* tagged with this rule, and marked ``type_only`` when only types are re-exported."""
    if type_only:
        context = {IMPORT_CONTEXT_KEY: IMPORT_CONTEXT_TYPE_ONLY}
        edge = dataclasses.replace(edge, extra={**edge.extra, **context})
    return changed(edge, RULE_NAME)
