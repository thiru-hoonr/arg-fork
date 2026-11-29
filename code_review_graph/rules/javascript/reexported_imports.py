"""Bind a call on a name a barrel imports and exports again as a direct import of it would.

A barrel file can pass on a name it imports with a plain export. crg follows ``export * from``
and ``export { X } from``, but not this, so the name binds to nothing::

    // utils/e2e.ts
    import { MockedApi } from '../mocked-api';
    export { MockedApi };

    // actions.test.ts
    import { MockedApi } from '../utils/e2e';
    const api = new MockedApi();   // crg: CALLS MockedApi, UNRESOLVED
                                   // fork: CALLS mocked-api.ts::MockedApi
    api.addComment();              // crg: CALLS addComment, UNRESOLVED
                                   // fork: CALLS mocked-api.ts::MockedApi.addComment

The twin imports the name from the file the barrel imports it from, in an import added on the
last import line, and takes it out of the barrel's import, so no line moves. This rule reads that
twin and takes crg's binding from it for each call it binds. Only call edges: the file imports
the barrel, so its IMPORTS_FROM edge stays.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from ._edges import (
    Edit,
    file_path,
    relative_module,
    rewritten,
    twin_through_earlier_rules,
    with_twin_call_bindings,
)
from ._syntax import (
    import_module,
    import_specifiers,
    local_name,
    named_import,
    text,
)

if TYPE_CHECKING:
    from tree_sitter import Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

logger = logging.getLogger(__name__)

RULE_NAME = "reexported-imports"

_JAVASCRIPT_SUFFIXES = frozenset({".js", ".jsx", ".mjs", ".cjs"})


class Origin(NamedTuple):
    """Where a barrel imports a name from: that file, and the name's name there."""

    path: Path
    name: str


class Move(NamedTuple):
    """A name the twin imports from its origin instead of the barrel."""

    specifier: Node
    statement: str


def bind_reexported_imports(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Give each call on a name a barrel imports and exports the binding the twin gets."""
    caller = file_path(nodes)
    root = parser._get_parser(language).parse(source).root_node
    moves = [move for specifier in import_specifiers(root)
             if (move := _move(parser, caller, language, specifier)) is not None]
    if not moves:
        return nodes, edges
    twin_source = rewritten(source, _edits(root, moves))
    twin = twin_through_earlier_rules(parser, language, nodes, twin_source, bind_reexported_imports)
    if twin is None:
        return nodes, edges
    return nodes, with_twin_call_bindings(edges, twin, RULE_NAME)


def _move(parser: CodeParser, caller: Path, language: str, specifier: Node) -> Move | None:
    """The import that gives *specifier*'s name from its origin, if a barrel passes it on."""
    exported = _text_of(specifier.child_by_field_name("name"))
    origin = _origin(parser, caller, language, import_module(specifier), exported)
    if origin is None:
        return None
    local = local_name(specifier)
    named = origin.name if origin.name == local else f"{origin.name} as {local}"
    return Move(specifier, f"import {{ {named} }} from '{relative_module(caller, origin.path)}';")


def _origin(
    parser: CodeParser, caller: Path, language: str, module: str, exported: str
) -> Origin | None:
    """Where the barrel *module* imports the name it exports as *exported*, if it does."""
    barrel = parser._resolve_module_to_file(module, str(caller), language)
    root = _parsed(parser, Path(barrel)) if barrel else None
    local = _plain_export(root, exported) if root is not None else None
    imported = named_import(root, local) if root is not None and local else None
    if barrel is None or imported is None:
        return None
    name, source_module = imported
    resolved = parser._resolve_module_to_file(source_module, barrel, _language(Path(barrel)))
    origin_root = _parsed(parser, Path(resolved)) if resolved else None
    # crg names a target in the file it imports from even when that file is another barrel,
    # where no such node exists: only a file that declares the name is an origin.
    if resolved is None or origin_root is None or not _declares(origin_root, name):
        return None
    return Origin(Path(resolved), name)


def _parsed(parser: CodeParser, path: Path) -> Node | None:
    """*path*'s syntax tree, as crg would parse it; None when it cannot be read."""
    try:
        source = path.read_bytes()
    except OSError:
        logger.debug("fork rule %s could not read %s", RULE_NAME, path)
        return None
    return parser._get_parser(_language(path)).parse(source).root_node


def _language(path: Path) -> str:
    """crg's language for a file crg resolves an import to."""
    if path.suffix == ".tsx":
        return "tsx"
    return "javascript" if path.suffix in _JAVASCRIPT_SUFFIXES else "typescript"


def _declares(root: Node, name: str) -> bool:
    """Whether the file declares *name* at its top: a class, function or variable."""
    for statement in root.named_children:
        exported = statement.type == "export_statement"
        declared = statement.child_by_field_name("declaration") if exported else statement
        if declared is None:
            continue
        if _text_of(declared.child_by_field_name("name")) == name:
            return True
        if any(_text_of(d.child_by_field_name("name")) == name
               for d in declared.named_children if d.type == "variable_declarator"):
            return True
    return False


def _text_of(node: Node | None) -> str:
    """*node*'s text; empty for no node."""
    return text(node) if node is not None else ""


def _plain_export(root: Node, exported: str) -> str | None:
    """The file's own name it exports as *exported* with `export { … }` (no `from`)."""
    for statement in root.named_children:
        # `export { X } from …` has no clause naming an import of the file's own: crg follows it.
        if statement.type != "export_statement":
            continue
        for clause in statement.named_children:
            for specifier in clause.named_children if clause.type == "export_clause" else []:
                name = specifier.child_by_field_name("name")
                alias = specifier.child_by_field_name("alias")
                if text(alias if alias is not None else name) == exported and name is not None:
                    return text(name)
    return None


def _edits(root: Node, moves: list[Move]) -> list[Edit]:
    """The twin's edits: each moved name out of its import, and its new imports after the last
    import, on that line (not at the top: a first line can be a `#!` line)."""
    last = [s for s in root.named_children if s.type == "import_statement"][-1]
    added = " " + " ".join(move.statement for move in moves)
    return [*(_removal(move.specifier) for move in moves), Edit(last.end_byte, last.end_byte,
                                                                added.encode())]


def _removal(specifier: Node) -> Edit:
    """The edit that takes *specifier* out of its `{ … }`, with the comma after it: a comma
    left last (`{ a, }`) is allowed."""
    after = specifier.next_sibling
    end = after.end_byte if after is not None and after.type == "," else specifier.end_byte
    return Edit(specifier.start_byte, end, b"")
