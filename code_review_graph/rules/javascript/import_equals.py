"""Give ``import x = require('m')`` the IMPORTS_FROM edge crg gives ``import * as x from 'm'``.

tree-sitter puts the module of TypeScript's ``import =`` one level down, inside an
``import_require_clause``, and crg reads a module only from a string straight under the import
statement, so the import gets no edge::

    import models = require('./models');   // crg: no edge   fork: IMPORTS_FROM models.ts, line 1
    import * as models from './models';    // crg: IMPORTS_FROM models.ts, line 1 (the twin)

Both bind ``models`` to the whole module. This rule gives each ``import =`` the edge crg gives its
``import * as`` twin: crg's own reader makes it, so the target is resolved as crg resolves an
import, and it is ``type_only`` for ``import type x = require('m')``, as for ``import type``.
"""

from __future__ import annotations

import dataclasses
import functools
from typing import TYPE_CHECKING, NamedTuple

from tree_sitter import Query, QueryCursor

from ...constants import IMPORT_CONTEXT_KEY, IMPORT_CONTEXT_TYPE_ONLY
from ._edges import changed

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "import-equals-imports"

# The JavaScript grammar has no `import =` (it is TypeScript only), and a query naming a node type
# a grammar lacks does not compile.
_LANGUAGES = frozenset({"typescript", "tsx"})

_IMPORT_EQUALS_QUERY = """
(import_statement (import_require_clause source: (string)) @clause) @statement
"""


class ImportEquals(NamedTuple):
    """One ``import x = require('m')``: the whole statement, and the clause that holds ``'m'``."""

    statement: Node
    clause: Node


def add_import_equals_imports(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Add the IMPORTS_FROM edge crg gives the ``import * as`` twin of each ``import =``."""
    if language not in _LANGUAGES:
        return nodes, edges
    file_path = _file_path(nodes)
    added = [
        edge
        for found in _import_equals_statements(parser, language, source)
        for edge in _import_edges(parser, found, language, source, file_path)
    ]
    return nodes, edges + added


def _file_path(nodes: list[NodeInfo]) -> str:
    """The path crg writes as the source of the file's own edges: its File node's."""
    return next(node.file_path for node in nodes if node.kind == "File")


def _import_equals_statements(
    parser: CodeParser, language: str, source: bytes
) -> list[ImportEquals]:
    """Every ``import x = require('m')`` in the file that tree-sitter parses without error."""
    ts_parser = parser._get_parser(language)
    root = ts_parser.parse(source).root_node
    found = [
        ImportEquals(statement=captures["statement"][0], clause=captures["clause"][0])
        for _, captures in QueryCursor(_import_equals_query(ts_parser.language)).matches(root)
    ]
    # With an error inside, the string may not be the module: `require('./b' + x)` still parses
    # with './b' as its source.
    return [item for item in found if not item.statement.has_error]


@functools.lru_cache(maxsize=None)
def _import_equals_query(grammar: Language) -> Query:
    """The compiled query for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, _IMPORT_EQUALS_QUERY)


def _import_edges(
    parser: CodeParser, found: ImportEquals, language: str, source: bytes, file_path: str
) -> list[EdgeInfo]:
    """The edges crg's import reader makes for the ``import * as`` twin of *found*."""
    edges: list[EdgeInfo] = []
    # crg's reader takes the module from a string child of the node it is given, which here is
    # the clause; it resolves the module as it resolves any import.
    parser._extract_imports(found.clause, language, source, file_path, edges)
    # The reader also takes the line and the `type` keyword from that node, but both belong to
    # the statement: `import\n  x = require('m')` is an import on line 1.
    line = found.statement.start_point[0] + 1
    type_only = parser._js_import_is_type_only(found.statement, file_path)
    return [_as_statement_edge(edge, line, type_only) for edge in edges]


def _as_statement_edge(edge: EdgeInfo, line: int, type_only: bool) -> EdgeInfo:
    """*edge* on the statement's *line*, ``type_only`` if the statement is, tagged with the rule."""
    if type_only:
        context = {IMPORT_CONTEXT_KEY: IMPORT_CONTEXT_TYPE_ONLY}
        edge = dataclasses.replace(edge, extra={**edge.extra, **context})
    return changed(edge, RULE_NAME, line=line)
