"""How crg reads JavaScript syntax: which functions it names, and which node gets a call."""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from pathlib import Path

    from tree_sitter import Node

    from ...parser import CodeParser, NodeInfo

logger = logging.getLogger(__name__)

_JAVASCRIPT_SUFFIXES = frozenset({".js", ".jsx", ".mjs", ".cjs"})

# The syntax crg stores as a Function or Test when it can name it.
FUNCTION_SYNTAX = frozenset({
    "arrow_function",
    "function_declaration",
    "function_expression",
    "generator_function",
    "generator_function_declaration",
    "method_definition",
})
# crg names an unnamed function after these parents, from the field given: `const a = () => …`.
NAME_FIELD_OF_PARENT = {
    "assignment_expression": "left",
    "public_field_definition": "name",
    "variable_declarator": "name",
}
# crg records a call for each of these, with the callee in the field given; JSX counts as a call,
# and so does `new Foo()`, which the fork's new-expression rule gives crg's call edge.
CALL_SYNTAX = {
    "call_expression": "function",
    "jsx_opening_element": "name",
    "jsx_self_closing_element": "name",
    "new_expression": "constructor",
}
# tree-sitter reads `await q<T>(1)` as `(await q)<T>(1)`: these prefix operators can end up in the
# callee of a call with type arguments, ahead of the name the fork's type-argument rule records.
PREFIX_OPERATORS = frozenset({"await_expression", "unary_expression"})


class Lines(NamedTuple):
    """The first and last line of a syntax node or a stored node, counted from 1."""

    first: int
    last: int


class Scope(NamedTuple):
    """A syntax node crg may store as a node: a function, or a call it stores as a Test."""

    lines: Lines
    name: str | None
    is_call: bool


class CallSite(NamedTuple):
    """A call as crg records it: the line it starts on and the callee's last name."""

    line: int
    callee: str


def enclosing_scopes(node: Node) -> tuple[Scope, ...]:
    """The scopes around *node*, innermost first."""
    scopes = []
    ancestor = node.parent
    while ancestor is not None:
        if ancestor.type in FUNCTION_SYNTAX:
            scopes.append(function_scope(ancestor))
        elif ancestor.type == "call_expression":
            scopes.append(Scope(lines(ancestor), None, is_call=True))
        ancestor = ancestor.parent
    return tuple(scopes)


def function_scope(function: Node) -> Scope:
    """The name and lines crg gives *function*: its parent's when the parent names it."""
    name_field = NAME_FIELD_OF_PARENT.get(function.parent.type)
    if name_field is not None:
        name = function.parent.child_by_field_name(name_field)
        return Scope(lines(function.parent), text(name), is_call=False)
    own_name = function.child_by_field_name("name")
    return Scope(lines(function), text(own_name) if own_name else None, is_call=False)


def by_lines(nodes: list[NodeInfo]) -> defaultdict[Lines, list[NodeInfo]]:
    """The stored nodes grouped by the lines they span."""
    index: defaultdict[Lines, list[NodeInfo]] = defaultdict(list)
    for node in nodes:
        index[Lines(node.line_start, node.line_end)].append(node)
    return index


def owner(
    scopes: tuple[Scope, ...], nodes_by_lines: defaultdict[Lines, list[NodeInfo]]
) -> NodeInfo | None:
    """The stored node of the innermost scope: the node crg gives a call made in *scopes*."""
    for scope in scopes:
        kinds = {"Test"} if scope.is_call else {"Function", "Test"}
        for node in nodes_by_lines[scope.lines]:
            if node.kind in kinds and (scope.is_call or node.name == scope.name):
                return node
    return None


def call_site(call: Node) -> CallSite | None:
    """The line and callee crg records for *call*, or None when *call* is not a call."""
    callee_field = CALL_SYNTAX.get(call.type)
    callee = call.child_by_field_name(callee_field) if callee_field else None
    if callee is None:
        return None
    while callee.type in PREFIX_OPERATORS:
        callee = callee.children[-1]
    return CallSite(lines(call).first, text(callee.child_by_field_name("property") or callee))


def lines(node: Node) -> Lines:
    """The lines *node* spans."""
    return Lines(node.start_point[0] + 1, node.end_point[0] + 1)


def last_part(qualified_name: str) -> str:
    """The plain name at the end of a qualified name: ``f`` for ``path::A.f``."""
    return qualified_name.rsplit("::", 1)[-1].rsplit(".", 1)[-1]


def text(node: Node) -> str:
    """The source text of *node*."""
    return node.text.decode("utf-8", errors="replace")


def walk(node: Node) -> list[Node]:
    """*node* and every node under it."""
    found, stack = [], [node]
    while stack:
        current = stack.pop()
        found.append(current)
        stack.extend(current.children)
    return found


def import_specifiers(root: Node) -> list[Node]:
    """Every `{ a }` and `{ a as b }` the file's import statements hold."""
    return [node for node in walk(root)
            if node.type == "import_specifier" and import_statement(node) is not None]


def import_statement(node: Node) -> Node | None:
    """The import statement *node* is part of."""
    current = node.parent
    while current is not None and current.type != "import_statement":
        current = current.parent
    return current


def local_name(specifier: Node) -> str:
    """The name an import specifier gives in the importing file."""
    alias = specifier.child_by_field_name("alias")
    named = alias if alias is not None else specifier.child_by_field_name("name")
    return text(named) if named is not None else ""


def import_module(specifier: Node) -> str:
    """The module the specifier's import statement names, without its quotes."""
    statement = import_statement(specifier)
    module = statement.child_by_field_name("source") if statement else None
    return text(module).strip("'\"") if module is not None else ""


def named_import(root: Node, name: str) -> tuple[str, str] | None:
    """The name *name* has in its module, and the module, if a named import brings it in."""
    for specifier in import_specifiers(root):
        if local_name(specifier) == name:
            imported = specifier.child_by_field_name("name")
            return (text(imported) if imported else ""), import_module(specifier)
    return None


def parse_file(parser: CodeParser, path: Path) -> Node | None:
    """*path*'s syntax tree, read with its own grammar; None when it cannot be read."""
    try:
        source = path.read_bytes()
    except OSError:
        logger.debug("fork rules could not read %s", path)
        return None
    return parser._get_parser(language_of(path)).parse(source).root_node


def language_of(path: Path) -> str:
    """crg's language for a JavaScript-family file; each grammar misreads the others' syntax
    (JSX in `.tsx` and `.js`, `<T>x` casts in `.ts`)."""
    if path.suffix == ".tsx":
        return "tsx"
    return "javascript" if path.suffix in _JAVASCRIPT_SUFFIXES else "typescript"


def declares_at_top(root: Node, name: str) -> bool:
    """Whether the file declares *name* at its top: a class, function or variable."""
    for statement in root.named_children:
        exported = statement.type == "export_statement"
        declared = statement.child_by_field_name("declaration") if exported else statement
        if declared is None:
            continue
        if text_or_empty(declared.child_by_field_name("name")) == name:
            return True
        if any(text_or_empty(d.child_by_field_name("name")) == name
               for d in declared.named_children if d.type == "variable_declarator"):
            return True
    return False


def text_or_empty(node: Node | None) -> str:
    """*node*'s text; empty for no node."""
    return text(node) if node is not None else ""
