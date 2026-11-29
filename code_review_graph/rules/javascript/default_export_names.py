"""Bind a call on a module's default export taken under another name to the export.

A file can take a module's default export under any local name. crg names the target by that
local name, which is no node, so the call binds to nothing::

    // users-service.js
    class UsersService { static create() {} }
    module.exports = UsersService;

    // a.js
    const Users = require('./users-service');
    new Users();       // crg: CALLS Users, UNRESOLVED
                       // fork: CALLS users-service.js::UsersService
    Users.create();    // crg: CALLS create, UNRESOLVED
                       // fork: CALLS users-service.js::UsersService.create

The twin is the file with the local renamed, everywhere, to the name the module declares the
export under: words change, no line moves. This rule reads that twin and takes crg's binding from
it for each call it binds, matching the file's calls to the twin's through the rename.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from ._edges import Edit, file_path, rewritten, twin_through_earlier_rules, with_twin_call_bindings
from ._syntax import parse_file, text, text_or_empty, walk

if TYPE_CHECKING:
    from tree_sitter import Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "default-export-names"

# The nodes a name is written with: a variable or a type.
_NAME_NODES = frozenset({"identifier", "type_identifier"})

# `{ Users }` is a key and a value at once: renaming it would change the key, so a local written
# this way is left alone.
_SHORTHAND_NODES = frozenset({
    "shorthand_property_identifier", "shorthand_property_identifier_pattern",
})


_CALLABLE_DECLARATIONS = frozenset({
    "class_declaration", "abstract_class_declaration", "function_declaration",
})
_CALLABLE_VALUES = frozenset({"arrow_function", "function_expression", "function", "class"})


class DefaultBinding(NamedTuple):
    """A local name a file gives a module's default export, and the module."""

    name: str
    module: str


def bind_default_export_names(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Give each call on a renamed default export the binding the renamed twin gets."""
    caller = file_path(nodes)
    root = parser._get_parser(language).parse(source).root_node
    renames = _renames(parser, caller, language, root)
    if not renames:
        return nodes, edges
    twin_source = rewritten(source, [
        Edit(node.start_byte, node.end_byte, renames[text(node)].encode())
        for node in walk(root) if node.type in _NAME_NODES and text(node) in renames
    ])
    twin = twin_through_earlier_rules(parser, language, nodes, twin_source,
                                      bind_default_export_names)
    if twin is None:
        return nodes, edges
    return nodes, with_twin_call_bindings(edges, twin, RULE_NAME, renames)


def _renames(parser: CodeParser, caller: Path, language: str, root: Node) -> dict[str, str]:
    """Each local name of a default export that differs from its export's name, to that name,
    where renaming it everywhere keeps the file's meaning."""
    taken = {text(node) for node in walk(root) if node.type.endswith("identifier")}
    shorthand = {text(node) for node in walk(root) if node.type in _SHORTHAND_NODES}
    renames = {}
    for binding in _default_bindings(root):
        exported = _export_name(parser, caller, language, binding.module)
        # The export's name must be free in the file, or the rename would change what it means;
        # a local already named like the export takes that name too.
        if exported and exported not in taken and binding.name not in shorthand:
            renames[binding.name] = exported
    return renames


def _default_bindings(root: Node) -> list[DefaultBinding]:
    """Every `import X from 'm'` and `const X = require('m')` in the file."""
    found = []
    for node in walk(root):
        if node.type == "import_clause":
            default = next((c for c in node.named_children if c.type == "identifier"), None)
            statement = node.parent
            source = statement.child_by_field_name("source") if statement else None
            if default is not None and source is not None:
                found.append(DefaultBinding(text(default), _unquoted(source)))
        elif node.type == "variable_declarator":
            name, value = node.child_by_field_name("name"), node.child_by_field_name("value")
            required = _required_module(value) if value is not None else None
            if name is not None and name.type == "identifier" and required:
                found.append(DefaultBinding(text(name), required))
    return found


def _required_module(value: Node) -> str | None:
    """The module a call names by its first string argument, as in `require('m')`."""
    # Not only `require`: in the twin crg links a call to nothing unless it imports the module,
    # so a call to any other loader leaves the file as it was.
    arguments = value.child_by_field_name("arguments") if value.type == "call_expression" else None
    strings = [a for a in arguments.named_children if a.type == "string"] if arguments else []
    return _unquoted(strings[0]) if strings else None


def _unquoted(string: Node) -> str:
    """A string literal's text without its quotes."""
    return text(string).strip("'\"`")


def _export_name(parser: CodeParser, caller: Path, language: str, module: str) -> str | None:
    """The name the module declares its default export under, if it is a named declaration."""
    resolved = parser._resolve_module_to_file(module, str(caller), language)
    root = parse_file(parser, Path(resolved)) if resolved else None
    if root is None:
        return None
    for statement in root.named_children:
        name = _es_default_name(statement) or _commonjs_default_name(statement)
        if name and (_declares_callable(root, name) or _names_itself(statement, name)):
            return name
    return None


def _declares_callable(root: Node, name: str) -> bool:
    """Whether the file declares *name* at its top as a class or function crg makes a node of:
    `class X`, `function x`, or `const x = () => …`, not `const X = require('m')`."""
    for statement in root.named_children:
        exported = statement.type == "export_statement"
        declared = statement.child_by_field_name("declaration") if exported else statement
        if declared is None:
            continue
        if declared.type in _CALLABLE_DECLARATIONS \
                and text_or_empty(declared.child_by_field_name("name")) == name:
            return True
        if any(text_or_empty(d.child_by_field_name("name")) == name
               and _value_type(d) in _CALLABLE_VALUES
               for d in declared.named_children if d.type == "variable_declarator"):
            return True
    return False


def _value_type(declarator: Node) -> str:
    """The syntax type of the value a declarator gives its name."""
    value = declarator.child_by_field_name("value")
    return value.type if value is not None else ""


def _es_default_name(statement: Node) -> str | None:
    """The name in `export default class X {}`, `export default function x() {}` or
    `export default X;`."""
    if statement.type != "export_statement" or not any(
        child.type == "default" for child in statement.children
    ):
        return None
    declared = statement.child_by_field_name("declaration")
    if declared is not None:
        return text_or_empty(declared.child_by_field_name("name")) or None
    value = statement.child_by_field_name("value")
    return text(value) if value is not None and value.type == "identifier" else None


def _commonjs_default_name(statement: Node) -> str | None:
    """The name in `module.exports = X;` or `module.exports = class X {};`."""
    assignment = statement.named_children[0] if statement.type == "expression_statement" \
        and statement.named_children else None
    if assignment is None or assignment.type != "assignment_expression":
        return None
    if text_or_empty(assignment.child_by_field_name("left")) != "module.exports":
        return None
    right = assignment.child_by_field_name("right")
    if right is None:
        return None
    if right.type == "identifier":
        return text(right)
    return text_or_empty(right.child_by_field_name("name")) or None


def _names_itself(statement: Node, name: str) -> bool:
    """Whether *statement* declares *name* itself: `export default class X`, `= class X`."""
    return any(node.type in ("class", "class_declaration", "function_declaration",
                             "function_expression", "function")
               and text_or_empty(node.child_by_field_name("name")) == name
               for node in walk(statement))
