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
and gives every edge the twin records differently the twin's version (``_edges.retarget_imports``).
An import crg already resolved is left alone:
crg then found the source file beside the declaration, which is the file that runs.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from ._edges import retarget_imports

if TYPE_CHECKING:
    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "declaration-file-imports"

# The compiler swaps a runtime suffix for its declaration suffix: `./a.mjs` is typed by `a.d.mts`.
_DECLARATION_SUFFIX = {".js": ".d.ts", ".jsx": ".d.ts", ".mjs": ".d.mts", ".cjs": ".d.cts"}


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
    return nodes, retarget_imports(
        parser,
        language,
        source,
        nodes,
        edges,
        declarations,
        resolve_declaration_file_imports,
        RULE_NAME,
    )


def _declarations(
    parser: CodeParser, language: str, edges: list[EdgeInfo]
) -> dict[str, str]:
    """For each specifier crg left unresolved, the first declaration specifier crg resolves."""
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
) -> str | None:
    """The first of *specifier*'s declaration specifiers that crg resolves."""
    for twin_specifier in _declaration_specifiers(specifier):
        if parser._resolve_module_to_file(twin_specifier, file_path, language) is not None:
            return twin_specifier
    return None


def _declaration_specifiers(specifier: str) -> list[str]:
    """The specifiers naming the declaration files the compiler tries for *specifier*, in order."""
    suffix = PurePosixPath(specifier).suffix
    if suffix in _DECLARATION_SUFFIX:
        return [specifier.removesuffix(suffix) + _DECLARATION_SUFFIX[suffix]]
    return [f"{specifier}.d.ts", f"{specifier}/index.d.ts"]
