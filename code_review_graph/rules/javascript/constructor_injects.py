"""Give a TypeScript constructor parameter property the INJECTS edge crg gives a Spring one.

crg makes INJECTS edges for Java only. A Nest service names its dependencies as constructor
parameter properties, so crg records nothing for them but a REFERENCES edge from the constructor::

    @Injectable()
    export class A {
      constructor(private readonly users: UserService) {}
    }
    // crg:  REFERENCES  A.constructor -> user.service.ts::UserService
    // fork: INJECTS     A -> user.service.ts::UserService, on the parameter's line

    // crg's Java twin: INJECTS A -> UserService
    @Service class A { @Autowired A(UserService users) {} }

The rule gives each parameter property of a decorated class an INJECTS edge with the shape of
crg's Java one: from the class, on the parameter's line, with ``injection_type`` and
``field_name``. The target is the one crg already gives the parameter's type name in that
REFERENCES edge, so it is resolved as crg resolves it: ``file::Name`` for a class, interface,
type alias or enum in the repo, the bare name for a package's type. A type crg writes no
REFERENCES for (``string``, ``Partial<T>``, ``T | null``) gives no edge, unless ``@Inject(X)``
names something crg does. The first ``@Inject…`` decorator is recorded in ``extra``:
``@InjectRepository(User) repo: Repository<User>`` injects ``Repository``, token ``User``.
A class with no decorator is built by hand with ``new``, not injected, so it gets no edge.
"""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING, NamedTuple

from tree_sitter import Query, QueryCursor

from ... import parser as crg_parser  # parser.py imports this package: use it at call time only
from ._edges import changed
from ._syntax import last_part, lines, text

if TYPE_CHECKING:
    from tree_sitter import Language, Node

    from ...parser import CodeParser, EdgeInfo, NodeInfo

RULE_NAME = "constructor-injects"

_CONSTRUCTOR_QUERY = """
(method_definition
  name: (property_identifier) @name
  parameters: (formal_parameters) @parameters
  (#eq? @name "constructor")) @constructor
"""
_RENAMED_IMPORT_QUERY = """
(import_specifier name: (identifier) @imported alias: (identifier) @local)
"""
# A constructor parameter with one of these is a property of the class: `private readonly x: T`.
_PROPERTY_MODIFIERS = frozenset({"accessibility_modifier", "readonly", "override_modifier"})
_CLASS_SYNTAX = frozenset({"class_declaration", "abstract_class_declaration"})
# The decorator Nest reads a token from when the type is not the token: `@Inject(X) x: Pick<X>`.
_INJECT = "Inject"


class Constructor(NamedTuple):
    """A class constructor in the syntax tree, and its parameter list."""

    node: Node
    parameters: Node


class Reference(NamedTuple):
    """Where crg writes a REFERENCES edge: the line, and the plain name its target ends with."""

    line: int
    name: str


class Decorator(NamedTuple):
    """A parameter decorator as Nest reads it: its name and its first argument, if any."""

    name: str
    argument: Node | None


def add_constructor_injects(
    parser: CodeParser,
    language: str,
    source: bytes,
    nodes: list[NodeInfo],
    edges: list[EdgeInfo],
) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Add an INJECTS edge from a decorated class to each constructor parameter property's type."""
    if b"constructor" not in source:
        return nodes, edges  # nothing to inject: skip the second parse, the rule's main cost
    root = parser._get_parser(language).parse(source).root_node
    references = _reference_targets(edges)
    imported_names = _imported_names(parser, language, root)
    file_path = next(node.file_path for node in nodes if node.kind == "File")
    added = []
    for constructor in _constructors(parser, language, root):
        class_node = _decorated_class_node(constructor.node, nodes)
        if class_node is None:
            continue
        for parameter in _parameter_properties(constructor.parameters):
            target = _target(parameter, references, imported_names)
            if target is not None:
                added.append(_injects_edge(parser, class_node, parameter, target, file_path))
    return nodes, edges + added


def _reference_targets(edges: list[EdgeInfo]) -> dict[Reference, str]:
    """crg's REFERENCES targets by line and plain name: what crg resolved each name on a line to."""
    targets: dict[Reference, str] = {}
    for edge in edges:
        if edge.kind == "REFERENCES":
            targets.setdefault(Reference(edge.line, last_part(edge.target)), edge.target)
    return targets


def _imported_names(parser: CodeParser, language: str, root: Node) -> dict[str, str]:
    """The name each ``import { A as B }`` imports, by the local name: ``{"B": "A"}``."""
    grammar = parser._get_parser(language).language
    return {
        text(captures["local"][0]): text(captures["imported"][0])
        for _, captures in QueryCursor(_query(grammar, _RENAMED_IMPORT_QUERY)).matches(root)
    }


def _constructors(parser: CodeParser, language: str, root: Node) -> list[Constructor]:
    """Every constructor in the file, with its parameter list."""
    grammar = parser._get_parser(language).language
    return [
        Constructor(captures["constructor"][0], captures["parameters"][0])
        for _, captures in QueryCursor(_query(grammar, _CONSTRUCTOR_QUERY)).matches(root)
    ]


@functools.lru_cache(maxsize=None)
def _query(grammar: Language, query: str) -> Query:
    """The compiled *query* for *grammar*; compiling is slow, so it is done once per grammar."""
    return Query(grammar, query)


def _decorated_class_node(constructor: Node, nodes: list[NodeInfo]) -> NodeInfo | None:
    """crg's Class node for the class declaring *constructor*, when that class is decorated."""
    declaration = constructor.parent.parent if constructor.parent else None
    if declaration is None or declaration.type not in _CLASS_SYNTAX:
        return None
    # `@A() export class B` puts the decorator on the export statement, `@A() class B` on the class.
    holders = [declaration, declaration.parent] if declaration.parent else [declaration]
    if not any(child.type == "decorator" for holder in holders for child in holder.children):
        return None
    # crg names a class by its own name, without the scopes around it, as the twin shows.
    name = text(declaration.child_by_field_name("name"))
    return next((node for node in nodes if node.kind == "Class" and node.name == name), None)


def _parameter_properties(parameters: Node) -> list[Node]:
    """The parameters that are also properties of the class: ``private x: T``, not ``x: T``."""
    return [
        parameter for parameter in parameters.named_children
        if any(child.type in _PROPERTY_MODIFIERS for child in parameter.children)
    ]


def _target(
    parameter: Node, references: dict[Reference, str], imported_names: dict[str, str]
) -> str | None:
    """What *parameter* injects: crg's REFERENCES target for its type, else for ``@Inject(X)``."""
    type_name = _type_name(parameter)
    if type_name is not None:
        target = _referenced(type_name, references, imported_names)
        if target is not None:
            return target
    inject = next((d for d in _decorators(parameter) if d.name == _INJECT), None)
    if inject is not None and inject.argument is not None:
        return _referenced(inject.argument, references, imported_names)
    return None


def _type_name(parameter: Node) -> Node | None:
    """The outer name of *parameter*'s type: ``Repository`` in ``Repository<User>``, else None."""
    annotation = parameter.child_by_field_name("type")
    node = annotation.named_children[0] if annotation and annotation.named_children else None
    while node is not None and node.type in ("generic_type", "nested_type_identifier"):
        node = node.child_by_field_name("name")
    return node if node is not None and node.type == "type_identifier" else None


def _referenced(
    name: Node, references: dict[Reference, str], imported_names: dict[str, str]
) -> str | None:
    """crg's REFERENCES target for *name*, matched on its line by the name it was imported as."""
    written = text(name)
    return references.get(Reference(lines(name).first, imported_names.get(written, written)))


def _decorators(parameter: Node) -> list[Decorator]:
    """The decorators on *parameter*, in source order."""
    decorators = []
    for child in parameter.children:
        if child.type != "decorator" or not child.named_children:
            continue
        expression = child.named_children[0]
        if expression.type != "call_expression":  # `@Optional` written without a call
            decorators.append(Decorator(text(expression), None))
            continue
        arguments = expression.child_by_field_name("arguments").named_children
        callee = expression.child_by_field_name("function")
        decorators.append(Decorator(text(callee), arguments[0] if arguments else None))
    return decorators


def _injects_edge(
    parser: CodeParser, class_node: NodeInfo, parameter: Node, target: str, file_path: str
) -> EdgeInfo:
    """The INJECTS edge crg's Java twin makes: class to type, on the parameter's line."""
    extra: dict[str, str] = {
        "injection_type": "constructor",
        "field_name": text(parameter.child_by_field_name("pattern")),
    }
    token = next((d for d in _decorators(parameter) if d.name.startswith(_INJECT)), None)
    if token is not None:
        extra["inject_decorator"] = token.name
        if token.argument is not None:
            extra["inject_token"] = text(token.argument)
    edge = crg_parser.EdgeInfo(
        kind="INJECTS",
        source=parser._node_qualified(class_node),
        target=target,
        file_path=file_path,
        line=lines(parameter).first,
        extra=extra,
    )
    return changed(edge, RULE_NAME)
