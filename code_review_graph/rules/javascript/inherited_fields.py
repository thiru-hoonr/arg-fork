"""Bind a call on a field a parent class types to the field's class.

crg reads a field's type only from the calling class itself. A field a parent class declares in
another file has no type in the subclass, so a call on it is bound by name alone: unbound, or
bound to another class crg can see that has a method of that name::

    // base.ts
    import { CommandLogger } from './logger';
    export class Runner { protected logger: CommandLogger; }

    // cmd.ts
    import { Runner } from './base';
    class Cmd extends Runner {
      run() { this.logger.log(); }   // crg: CALLS log, UNRESOLVED
    }                                // fork: CALLS logger.ts::CommandLogger.log

The twin declares the field in the subclass, ``declare logger: CommandLogger;`` right after the
class's ``{``, and imports the type at the end of the file's last import, so no line moves. This
rule follows the ``extends`` chain through the files crg resolves imports to, finds the field's
declared type, reads that twin, and takes crg's binding from it for each call it binds. Only call
edges: the declaration and the import also give the twin REFERENCES and IMPORTS_FROM edges the
file does not have.
"""

from __future__ import annotations

import functools
import logging
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, NamedTuple

from tree_sitter import Query, QueryCursor

from ._edges import Edit, file_path, rewritten, twin_through_earlier_rules, with_twin_call_bindings

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

logger = logging.getLogger(__name__)

RULE_NAME = "inherited-field-types"

# `this.field.method(…)`: a call on a field of `this`.
_FIELD_CALL_QUERY = """
(call_expression
  function: (member_expression
    object: (member_expression object: (this) property: (property_identifier) @field)))
"""

_CLASS_TYPES = frozenset({"class_declaration", "abstract_class_declaration", "class"})
_TYPE_DECLARATIONS = _CLASS_TYPES | {"interface_declaration", "type_alias_declaration"}

# How far up an `extends` chain the rule looks; real chains in the repos are at most 4 deep.
_MAX_ANCESTORS = 10


class SourceFile(NamedTuple):
    """A parsed TypeScript file: its path, its language and its syntax tree's root."""

    path: Path
    language: str
    root: Node


class FieldType(NamedTuple):
    """A field's type as written where it is declared, the type names it uses, and that file."""

    type_text: str
    type_names: tuple[str, ...]
    file: SourceFile


class Declaration(NamedTuple):
    """A field declared in a subclass's twin: the class body's start, the field and its type."""

    body_start: int
    field: str
    type_text: str


def type_inherited_fields(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Give each call on an inherited typed field the binding crg makes for the twin."""
    ts_parser = parser._get_parser(language)
    grammar = ts_parser.language
    caller = SourceFile(file_path(nodes), language, ts_parser.parse(source).root_node)
    declarations: list[Declaration] = []
    imports: list[str] = []
    for subclass in _subclasses(caller.root):
        for field in sorted(_inherited_fields_called(grammar, subclass)):
            typed = _ancestor_field_type(parser, caller, subclass, field)
            statements = _imports_for_caller(parser, caller, typed) if typed else None
            if typed is None or statements is None:
                continue
            body = subclass.child_by_field_name("body")
            assert body is not None  # every class the grammar parses has a body
            declarations.append(Declaration(body.start_byte + 1, field, typed.type_text))
            imports.extend(statements)
    if not declarations:
        return nodes, edges
    twin_source = rewritten(source, _edits(caller.root, declarations, imports))
    twin = twin_through_earlier_rules(parser, language, nodes, twin_source, type_inherited_fields)
    if twin is None:
        return nodes, edges
    return nodes, with_twin_call_bindings(edges, twin, RULE_NAME)


def _subclasses(root: Node) -> list[Node]:
    """Every class in the file that extends another; none in JavaScript, whose grammar writes
    `extends` without the clause TypeScript's has (and whose twin could not declare a type)."""
    return [node for node in _walk(root) if node.type in _CLASS_TYPES and _parent_name(node)]


def _walk(node: Node) -> list[Node]:
    """*node* and every node under it."""
    found, stack = [], [node]
    while stack:
        current = stack.pop()
        found.append(current)
        stack.extend(current.children)
    return found


def _parent_name(class_node: Node) -> str | None:
    """The class *class_node* extends, as written."""
    heritage = next((c for c in class_node.children if c.type == "class_heritage"), None)
    clauses = heritage.children if heritage else []
    extends = next((c for c in clauses if c.type == "extends_clause"), None)
    # A parent written any other way (`ns.Base`, `mixin(Base)`) names no class the rule finds.
    value = extends.child_by_field_name("value") if extends else None
    return _text(value) if value is not None else None


def _inherited_fields_called(grammar: Language, subclass: Node) -> set[str]:
    """The fields of `this` the subclass calls methods on and does not declare itself."""
    body = subclass.child_by_field_name("body")
    assert body is not None  # every class the grammar parses has a body
    captures = QueryCursor(_query(grammar, _FIELD_CALL_QUERY)).captures(body)
    called = {
        _text(field) for field in captures.get("field", [])
        if _enclosing_class(field) == subclass
    }
    return called - _declared_fields(subclass)


def _enclosing_class(node: Node) -> Node | None:
    """The nearest class around *node*: `this` there is that class's instance."""
    current = node.parent
    while current is not None and current.type not in _CLASS_TYPES:
        current = current.parent
    return current


def _declared_fields(class_node: Node) -> set[str]:
    """Every field *class_node* declares, typed or not, in its body or as a parameter property."""
    return {name for name, _ in _field_declarations(class_node)}


def _field_declarations(class_node: Node) -> list[tuple[str, Node | None]]:
    """Each field *class_node* declares, with its type node (None when no type is written)."""
    body = class_node.child_by_field_name("body")
    found: list[tuple[str, Node | None]] = []
    for member in body.named_children if body else []:
        if member.type == "public_field_definition":
            found.append((_text(member.child_by_field_name("name")), _written_type(member)))
        elif member.type == "method_definition" and _is_constructor(member):
            found.extend(_parameter_properties(member))
    return found


def _is_constructor(method: Node) -> bool:
    """Whether *method* is the class's constructor."""
    return _text(method.child_by_field_name("name")) == "constructor"


def _parameter_properties(constructor: Node) -> list[tuple[str, Node | None]]:
    """The constructor's parameters that declare fields (`private readonly x: T`)."""
    parameters = constructor.child_by_field_name("parameters")
    return [
        (_text(parameter.child_by_field_name("pattern")), _written_type(parameter))
        for parameter in (parameters.named_children if parameters else [])
        if parameter.type in ("required_parameter", "optional_parameter")
        and any(c.type in ("accessibility_modifier", "readonly", "override_modifier")
                for c in parameter.children)
    ]


def _written_type(declaration: Node) -> Node | None:
    """The type written in *declaration*'s annotation, if any."""
    annotation = declaration.child_by_field_name("type")
    return annotation.named_children[0] if annotation and annotation.named_children else None


def _ancestor_field_type(
    parser: CodeParser, file: SourceFile, subclass: Node, field: str
) -> FieldType | None:
    """The type the nearest ancestor of *subclass* that declares *field* writes for it."""
    current: tuple[SourceFile, Node] | None = (file, subclass)
    for _ in range(_MAX_ANCESTORS):
        parent_name = _parent_name(current[1]) if current else None
        found = current and parent_name and _class_named(parser, current[0], parent_name)
        current = found or None
        if current is None:
            return None
        declared = dict(_field_declarations(current[1]))
        if field in declared:
            # The nearest declaration decides, typed or not: it is the one TypeScript uses.
            written = declared[field]
            names = _type_names(written) if written is not None else ()
            return FieldType(_text(written), names, current[0]) if names else None
    return None


def _type_names(written: Node) -> tuple[str, ...]:
    """The type names a written type uses (`CommandLogger | null` uses `CommandLogger`)."""
    return tuple(_text(node) for node in _walk(written) if node.type == "type_identifier")


def _class_named(
    parser: CodeParser, file: SourceFile, name: str
) -> tuple[SourceFile, Node] | None:
    """The class *name* means in *file*: declared there, or brought in by a named import."""
    declared = _top_level_class(file.root, name)
    if declared is not None:
        return file, declared
    imported = _named_import(file.root, name)
    if imported is None:
        return None
    original, module = imported
    other = _imported_file(parser, file, module)
    found = _top_level_class(other.root, original) if other else None
    return (other, found) if other and found else None


def _top_level_class(root: Node, name: str) -> Node | None:
    """The class *name* declared at the top of the file, exported or not."""
    for statement in root.named_children:
        declared = statement
        if statement.type == "export_statement":
            declared = statement.child_by_field_name("declaration") or statement
        if declared.type in _CLASS_TYPES and _text(declared.child_by_field_name("name")) == name:
            return declared
    return None


def _named_import(root: Node, local_name: str) -> tuple[str, str] | None:
    """The name *local_name* has in its module, and the module, if a named import brings it in."""
    for specifier in _import_specifiers(root):
        if _local_name(specifier) == local_name:
            return _text(specifier.child_by_field_name("name")), _import_module(specifier)
    return None


def _import_specifiers(root: Node) -> list[Node]:
    """Every `{ a }` and `{ a as b }` the file's import statements hold."""
    return [node for node in _walk(root) if node.type == "import_specifier"
            and _import_statement(node) is not None]


def _import_statement(node: Node) -> Node | None:
    """The import statement *node* is part of."""
    current = node.parent
    while current is not None and current.type != "import_statement":
        current = current.parent
    return current


def _local_name(specifier: Node) -> str:
    """The name an import specifier gives in the importing file."""
    alias = specifier.child_by_field_name("alias")
    return _text(alias if alias is not None else specifier.child_by_field_name("name"))


def _import_module(specifier: Node) -> str:
    """The module the specifier's import statement names, without its quotes."""
    statement = _import_statement(specifier)
    module = statement.child_by_field_name("source") if statement else None
    return _text(module).strip("'\"") if module is not None else ""


def _imported_file(parser: CodeParser, file: SourceFile, module: str) -> SourceFile | None:
    """The TypeScript file crg resolves *module* to from *file*, parsed."""
    resolved = parser._resolve_module_to_file(module, str(file.path), file.language)
    path = Path(resolved) if resolved else None
    if path is None or path.suffix not in (".ts", ".tsx"):
        return None
    return _parsed(parser, path)


def _parsed(parser: CodeParser, path: Path) -> SourceFile | None:
    """*path* parsed as crg would; None when it cannot be read."""
    language = "tsx" if path.suffix == ".tsx" else "typescript"
    try:
        source = path.read_bytes()
    except OSError:
        logger.debug("fork rule %s could not read %s", RULE_NAME, path)
        return None
    return SourceFile(path, language, parser._get_parser(language).parse(source).root_node)


def _imports_for_caller(
    parser: CodeParser, caller: SourceFile, typed: FieldType
) -> list[str] | None:
    """The imports the caller needs for the type's names; None when one cannot be had."""
    statements = []
    for name in typed.type_names:
        statement = _import_for_caller(parser, caller, typed.file, name)
        if statement is None:
            return None
        if statement:
            statements.append(statement)
    return statements


def _import_for_caller(
    parser: CodeParser, caller: SourceFile, file: SourceFile, name: str
) -> str | None:
    """The import that gives the caller *name* as *file* means it: "" when the caller has it,
    None when it cannot have it."""
    wanted = _type_origin(parser, file, name)
    if wanted is None:
        return None
    if name in _caller_names(caller):
        # The caller's name must mean the same type, or the twin would type the field wrongly.
        return "" if _type_origin(parser, caller, name) == wanted else None
    path, original = wanted
    specifier = original if original == name else f"{original} as {name}"
    return f"import {{ {specifier} }} from '{_relative_module(caller.path, path)}';"


def _type_origin(parser: CodeParser, file: SourceFile, name: str) -> tuple[Path, str] | None:
    """The file that declares the type *name* means in *file*, and its name there."""
    if _top_level_type(file.root, name):
        return file.path, name
    imported = _named_import(file.root, name)
    if imported is None:
        return None
    original, module = imported
    resolved = parser._resolve_module_to_file(module, str(file.path), file.language)
    return (Path(resolved), original) if resolved else None


def _top_level_type(root: Node, name: str) -> bool:
    """Whether the file declares a class, interface or type alias *name* at its top."""
    return any(
        declared.type in _TYPE_DECLARATIONS and _text(declared.child_by_field_name("name")) == name
        for declared in _top_level_declarations(root)
    )


def _caller_names(caller: SourceFile) -> set[str]:
    """Every name the caller's imports and top-level declarations take."""
    names = {_local_name(specifier) for specifier in _import_specifiers(caller.root)}
    for declared in _top_level_declarations(caller.root):
        name = declared.child_by_field_name("name")
        if name is not None:
            names.add(_text(name))
    return names


def _top_level_declarations(root: Node) -> list[Node]:
    """Each statement at the top of the file, the declaration inside it when it is exported."""
    return [
        (statement.child_by_field_name("declaration") or statement)
        if statement.type == "export_statement" else statement
        for statement in root.named_children
    ]


def _relative_module(caller: Path, target: Path) -> str:
    """*target* as a relative module from *caller*'s directory; crg resolves it with its
    extension."""
    relative = PurePosixPath(Path(_relpath(target, caller.parent)).as_posix())
    text = str(relative)
    return text if text.startswith(".") else f"./{text}"


def _relpath(target: Path, start: Path) -> str:
    """*target* relative to *start*."""
    import os  # only here: os.path.relpath walks up with `..`, which Path.relative_to cannot

    return os.path.relpath(target, start)


def _edits(root: Node, declarations: list[Declaration], imports: list[str]) -> list[Edit]:
    """The twin's edits: each declaration after its class's `{`, each import after the last."""
    edits = [Edit(d.body_start, d.body_start, f" declare {d.field}: {d.type_text};".encode())
             for d in declarations]
    if imports:
        # After the last import, not at the start: a first line can be a `#!` line.
        last = [s for s in root.named_children if s.type == "import_statement"]
        at = last[-1].end_byte if last else 0
        text = " ".join(imports)
        edits.append(Edit(at, at, (f" {text}" if last else f"{text} ").encode()))
    return edits


@functools.lru_cache(maxsize=None)
def _query(grammar: Language, text: str) -> Query:
    """*text* compiled for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, text)


def _text(node: Node | None) -> str:
    """*node*'s source text; empty for no node."""
    return node.text.decode() if node is not None and node.text else ""
