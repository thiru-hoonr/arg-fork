"""Point an import of a module that exists only as a declaration file at that file.

crg resolves a JavaScript or TypeScript module by trying the source extensions (``.ts``, ``.tsx``,
``.js`` …), never ``.d.ts``, so when only the declaration file is on disk the import keeps the
raw specifier as its target, and so does every use of a name it imports::

    import type { Card } from './types.js';    // crg: IMPORTS_FROM './types.js'
    const c: Card = {};                         //      REFERENCES Card
    import type { Card } from './types.d.ts';  // the twin: IMPORTS_FROM src/types.d.ts
    const c: Card = {};                         //      REFERENCES src/types.d.ts::Card

The compiler loads ``types.d.ts`` for both. This rule tries the twin's specifiers in the order the
compiler does (``./types.js`` → ``./types.d.ts``; ``./types`` → ``./types.d.ts``, then
``./types/index.d.ts``) and asks crg's own resolver for each, so a path alias resolves as crg
resolves any alias. It then reads the twin (each such specifier written as its declaration file)
and gives every edge the target crg gives it there. An import crg already resolved is left alone:
crg then found the source file beside the declaration, which is the file that runs.
"""

from __future__ import annotations

import functools
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, NamedTuple

from tree_sitter import Query, QueryCursor

from ._edges import Edit, changed, file_path, rewritten, twin_edges

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "declaration-file-imports"

# The compiler swaps a runtime suffix for its declaration suffix: `./a.mjs` is typed by `a.d.mts`.
_DECLARATION_SUFFIX = {".js": ".d.ts", ".jsx": ".d.ts", ".mjs": ".d.mts", ".cjs": ".d.cts"}

# The text of every string in the file: a specifier is one of them.
_STRING_QUERY = "(string (string_fragment) @text)"


class Declaration(NamedTuple):
    """The specifier that names a module's declaration file, and the file crg resolves it to."""

    specifier: str
    path: str


class EdgeAt(NamedTuple):
    """An edge's kind, line and target: what finds an edge crg made for the file in the twin."""

    kind: str
    line: int
    target: str


def resolve_declaration_file_imports(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Give each edge the target crg gives it when the file names its declaration files."""
    declarations = _declarations(parser, language, edges)
    if not declarations:
        return nodes, edges
    twin_targets = _twin_targets(parser, language, source, nodes, declarations)
    if twin_targets is None:
        return nodes, edges
    return nodes, [_retargeted(edge, twin_targets, declarations) for edge in edges]


def _declarations(
    parser: CodeParser, language: str, edges: list[EdgeInfo]
) -> dict[str, Declaration]:
    """For each specifier crg left unresolved, the declaration file crg resolves for its twin."""
    found = {}
    for edge in edges:
        # crg writes a resolved module as an absolute path, an unresolved one as written.
        if edge.kind != "IMPORTS_FROM" or Path(edge.target).is_absolute():
            continue
        declaration = _declaration(parser, language, edge.target, edge.file_path)
        if declaration is not None:
            found[edge.target] = declaration
    return found


def _declaration(
    parser: CodeParser, language: str, specifier: str, file_path: str
) -> Declaration | None:
    """The first of *specifier*'s declaration specifiers that crg resolves, with its file."""
    for twin_specifier in _declaration_specifiers(specifier):
        path = parser._resolve_module_to_file(twin_specifier, file_path, language)
        if path is not None:
            return Declaration(twin_specifier, path)
    return None


def _declaration_specifiers(specifier: str) -> list[str]:
    """The specifiers naming the declaration files the compiler tries for *specifier*, in order."""
    suffix = PurePosixPath(specifier).suffix
    if suffix in _DECLARATION_SUFFIX:
        return [specifier.removesuffix(suffix) + _DECLARATION_SUFFIX[suffix]]
    return [f"{specifier}.d.ts", f"{specifier}/index.d.ts"]


def _twin_targets(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    declarations: dict[str, Declaration],
) -> dict[EdgeAt, str] | None:
    """Each edge of crg's whose target the twin changes, by kind, line and old target; None if
    the twin does not parse cleanly."""
    edits = [
        Edit(text.start_byte, text.end_byte, declarations[text.text.decode()].specifier.encode())
        for text in _strings(parser, language, source)
        if text.text.decode() in declarations
    ]
    twin = twin_edges(parser, language, nodes, rewritten(source, edits), RULE_NAME)
    if twin is None:
        return None
    _, file_edges = parser._extract_bytes(file_path(nodes), source)
    # Only specifiers differ, so crg makes the twin's edges in the same order as the file's; if it
    # ever does not, zip raises and the rule runner leaves the file as crg parsed it.
    return {
        EdgeAt(edge.kind, edge.line, edge.target): twin_edge.target
        for edge, twin_edge in zip(file_edges, twin, strict=True)
        if edge.target != twin_edge.target
    }


def _strings(parser: CodeParser, language: str, source: bytes) -> list[Node]:
    """The text inside every quoted string in the file."""
    ts_parser = parser._get_parser(language)
    root = ts_parser.parse(source).root_node
    return QueryCursor(_string_query(ts_parser.language)).captures(root).get("text", [])


@functools.lru_cache(maxsize=None)
def _string_query(grammar: Language) -> Query:
    """The compiled query for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, _STRING_QUERY)


def _retargeted(
    edge: EdgeInfo, twin_targets: dict[EdgeAt, str], declarations: dict[str, Declaration]
) -> EdgeInfo:
    """*edge* with the twin's target; an import a rule added gets its declaration file."""
    twin_target = twin_targets.get(EdgeAt(edge.kind, edge.line, edge.target))
    if twin_target is not None:
        return changed(edge, RULE_NAME, target=twin_target)
    if edge.kind == "IMPORTS_FROM" and edge.target in declarations:
        # `export … from` and `import x = require()` get their edges from fork rules, not crg.
        return changed(edge, RULE_NAME, target=declarations[edge.target].path)
    return edge
