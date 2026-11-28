"""Store each ``const`` declared directly in a file as a Constant, a kind crg 2.4.0 does not have.

crg keeps a file-level ``const`` only when its value is a function (a Function node) or a
``require`` (an import binding); every other one leaves no node::

    export const f = () => {};      // crg: Function f, lines 1-1, CONTAINS from the file
    export const MAX = 10;          // crg: nothing

This rule stores ``MAX`` as a Constant with the identity, parent, lines and CONTAINS edge crg gives
``f``: ``<file>::MAX``, no parent, the lines of the whole statement. Each name a statement binds
is one Constant: ``const A = 1, B = 2`` gives two, ``const { a, b: c } = x`` gives ``a`` and ``c``.

Left as crg makes them: values crg already stores (functions, class expressions, ``require`` and
``await import``), ``let`` and ``var``, any ``const`` not directly in the file (in a function,
block, loop or namespace), ``declare const`` and declaration files (``.d.ts``), which hold no value.
The shapes follow the reference parser ``code-graph-rnd/js-ref/constants.mjs`` (TypeScript
compiler); the decisions are in ``lab/notes/2026-11-25-constants-spec.md``.
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING, NamedTuple

from ... import parser as crg_parser  # parser.py imports this package: use it at call time only
from ._syntax import Lines, lines, text

if TYPE_CHECKING:
    from tree_sitter import Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "file-level-constants"

# Values crg already stores as something else: a Function, a Class, or an import binding.
_STORED_BY_CRG = frozenset({"function", "class", "require"})
# Syntax that only wraps a value, as the reference unwraps it: `(v)`, `v!`, `v satisfies T`,
# `<T>v` and `v as T`, but not `v as const`, which is a shape of its own.
_WRAPPER_SYNTAX = frozenset({
    "as_expression",
    "non_null_expression",
    "parenthesized_expression",
    "satisfies_expression",
    "type_assertion",
})
_FUNCTION_VALUE_SYNTAX = frozenset({"arrow_function", "function_expression", "generator_function"})
# Calls whose first argument is the function they name: `const C = memo(() => …)`.
_FUNCTION_WRAPPERS = frozenset({"forwardRef", "memo", "useCallback"})
_LITERAL_SYNTAX = frozenset({"false", "null", "number", "regex", "string", "true"})
# The reference counts `-1`, `+1`, `~1` and `!1` as literals; `void 0` and `typeof 1` are not.
_LITERAL_SIGNS = frozenset({"!", "+", "-", "~"})
_SHAPE_OF_SYNTAX = {
    "array": "array",
    "call_expression": "call",
    "identifier": "reference",
    "member_expression": "reference",
    "new_expression": "new",
    "object": "object",
    "subscript_expression": "reference",
    "template_string": "template",
    "undefined": "reference",
}
# TypeScript's isDeclarationFileName: these, or a `.ts` file whose name holds `.d.` (`x.d.ts`,
# `x.d.css.ts`).
_DECLARATION_SUFFIXES = (".d.mts", ".d.cts")


class _FileConstant(NamedTuple):
    """A name bound by a file-level ``const`` statement, and what its statement says of it."""

    name: str
    statement_lines: Lines
    value_shape: str
    exported: bool


def add_file_level_constants(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Add a Constant and its CONTAINS edge for each name a file-level ``const`` binds."""
    # crg makes a File node for every file it parses, even an empty one.
    file_node = next(node for node in nodes if node.kind == "File")
    if _is_declaration_file(file_node.file_path):
        return nodes, edges
    constants = [
        _constant_node(file_node, language, constant)
        for constant in _file_constants(parser, language, source)
    ]
    contains = [_contains_edge(parser, constant) for constant in constants]
    # Appended after crg's nodes, so that when a Constant shares a name with a node crg made
    # (`export type Status` beside `export const Status`), crg's node keeps the plain qualified
    # name when the file is stored and the Constant gets the store's collision suffix.
    return nodes + constants, edges + contains


def _is_declaration_file(file_path: str) -> bool:
    """Whether TypeScript reads *file_path* as a declaration file, whose consts hold no value."""
    name = PurePosixPath(file_path).name
    return name.endswith(_DECLARATION_SUFFIXES) or (name.endswith(".ts") and ".d." in name)


def _file_constants(parser: CodeParser, language: str, source: bytes) -> list[_FileConstant]:
    """Every name bound by a ``const`` statement directly in the file, except values crg stores."""
    root = parser._get_parser(language).parse(source).root_node
    constants = []
    for statement in root.children:
        declaration = _const_declaration(statement)
        if declaration is None:
            continue
        for declarator in declaration.named_children:
            if declarator.type != "variable_declarator":
                continue
            constants.extend(_declarator_constants(statement, declarator))
    return constants


def _const_declaration(statement: Node) -> Node | None:
    """The ``const`` declaration *statement* is, or exports; None for any other statement."""
    declaration = statement
    if statement.type == "export_statement":
        declaration = statement.child_by_field_name("declaration")
    if declaration is None:
        return None
    # Only a `let` or `const` declaration has a `kind`: `var` and `export function` have none.
    kind = declaration.child_by_field_name("kind")
    return declaration if kind is not None and kind.type == "const" else None


def _declarator_constants(statement: Node, declarator: Node) -> list[_FileConstant]:
    """A constant for each name *declarator* binds, or none when crg stores its value already."""
    pattern = declarator.child_by_field_name("name")
    shape = _value_shape(declarator.child_by_field_name("value"))
    # The reference calls every destructured binding "destructured" but a `require` one: crg keeps
    # `const { a } = require('x')` as an import binding, and `const { a } = () => {}` as nothing.
    if pattern.type != "identifier" and shape != "require":
        shape = "destructured"
    if shape in _STORED_BY_CRG:
        return []
    return [
        _FileConstant(
            name=text(name),
            statement_lines=lines(statement),
            value_shape=shape,
            exported=statement.type == "export_statement",
        )
        for name in _bound_names(pattern)
    ]


def _value_shape(value: Node | None) -> str:
    """What *value* is, by the reference's ``valueKind``; the order of the checks is its order."""
    if value is None:
        return "none"
    if _is_as_const(value):
        return "as_const"
    value = _unwrapped(value)
    if _is_function_value(value):
        return "function"
    if value.type == "class":
        return "class"
    if _is_module_load(value):
        return "require"
    if _is_literal(value):
        return "literal"
    return _SHAPE_OF_SYNTAX.get(value.type, "expression")


def _is_as_const(value: Node) -> bool:
    """Whether *value* is ``v as const``; tree-sitter writes ``const`` as an unnamed child."""
    return value.type == "as_expression" and value.children[-1].type == "const"


def _unwrapped(value: Node) -> Node:
    """*value* without the parentheses, assertions and casts around it."""
    while value.type in _WRAPPER_SYNTAX and not _is_as_const(value):
        value = _inner_expression(value)
    return value


def _inner_expression(wrapper: Node) -> Node:
    """The expression *wrapper* wraps: the last named child of ``<T>v``, the first of the rest."""
    children = _named_children(wrapper)
    return children[-1] if wrapper.type == "type_assertion" else children[0]


def _named_children(node: Node) -> list[Node]:
    """The named children of *node* but comments, which tree-sitter places among them."""
    return [child for child in node.named_children if child.type != "comment"]


def _is_function_value(value: Node) -> bool:
    """Whether *value* is a function, or a call such as ``memo(…)`` around one."""
    if value.type in _FUNCTION_VALUE_SYNTAX:
        return True
    if value.type != "call_expression" or _callee_name(value) not in _FUNCTION_WRAPPERS:
        return False
    first = _first_argument(value)
    return first is not None and _unwrapped(first).type in _FUNCTION_VALUE_SYNTAX


def _callee_name(call: Node) -> str:
    """The name a call is made by: ``memo`` for ``memo(…)`` and ``React.memo(…)``."""
    callee = call.child_by_field_name("function")
    if callee.type == "member_expression":
        callee = callee.child_by_field_name("property")
    return text(callee)


def _first_argument(call: Node) -> Node | None:
    """The first argument of *call*, or None when it has none."""
    values = _named_children(call.child_by_field_name("arguments"))
    return values[0] if values else None


def _is_module_load(value: Node) -> bool:
    """Whether *value* is ``require(…)``, ``require(…).name`` or ``await import(…)``."""
    if value.type == "member_expression":
        return _is_require(_unwrapped(value.child_by_field_name("object")))
    if value.type == "await_expression":
        [awaited] = _named_children(value)
        return (
            awaited.type == "call_expression"
            and awaited.child_by_field_name("function").type == "import"
        )
    return _is_require(value)


def _is_require(value: Node) -> bool:
    """Whether *value* is a call of ``require``, whatever its argument."""
    if value.type != "call_expression":
        return False
    callee = value.child_by_field_name("function")
    return callee.type == "identifier" and text(callee) == "require"


def _is_literal(value: Node) -> bool:
    """Whether *value* is a literal: ``'a'``, ``1``, ``-1``, ``true``, ``null``, ``/a/``."""
    if value.type in _LITERAL_SYNTAX:
        return True
    if value.type == "template_string":  # `plain` is a literal, `a${b}` a template
        return not any(child.type == "template_substitution" for child in value.children)
    if value.type == "unary_expression":
        sign = value.child_by_field_name("operator")
        operand = value.child_by_field_name("argument")
        return sign.type in _LITERAL_SIGNS and operand.type == "number"
    return False


def _bound_names(pattern: Node) -> list[Node]:
    """Each name *pattern* binds: ``a`` and ``c`` in ``{ a, b: c }``, ``d`` in ``[d = 1]``."""
    if pattern.type in ("identifier", "shorthand_property_identifier_pattern"):
        return [pattern]
    if pattern.type == "pair_pattern":
        return _bound_names(pattern.child_by_field_name("value"))
    if pattern.type in ("assignment_pattern", "object_assignment_pattern"):
        return _bound_names(pattern.child_by_field_name("left"))
    if pattern.type in ("array_pattern", "object_pattern", "rest_pattern"):
        return [name for part in pattern.named_children for name in _bound_names(part)]
    return []  # a comment, or a hole in an array pattern


def _constant_node(file_node: NodeInfo, language: str, constant: _FileConstant) -> NodeInfo:
    """The Constant node for *constant*, at file level as crg places a file-level Function."""
    return crg_parser.NodeInfo(
        kind="Constant",
        name=constant.name,
        file_path=file_node.file_path,
        line_start=constant.statement_lines.first,
        line_end=constant.statement_lines.last,
        language=language,
        parent_name=None,
        is_test=False,
        extra={
            "fork_rule": RULE_NAME,
            "value_shape": constant.value_shape,
            "exported": constant.exported,
        },
    )


def _contains_edge(parser: CodeParser, constant: NodeInfo) -> EdgeInfo:
    """The CONTAINS edge crg gives a file-level Function: from the file, on its first line."""
    return crg_parser.EdgeInfo(
        kind="CONTAINS",
        source=constant.file_path,
        target=parser._node_qualified(constant),
        file_path=constant.file_path,
        line=constant.line_start,
        extra={"fork_rule": RULE_NAME},
    )
