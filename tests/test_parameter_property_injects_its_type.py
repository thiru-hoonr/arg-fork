"""A TypeScript constructor parameter property is an INJECTS edge from its class to its type.

Origin: fork rule ``constructor-injects`` (crg-fork, branch ``fork/injects``), team decision #1 of
2026-11-27 and Thiru's approval of 2026-11-28 (finding SYN-F-658). The expected graph comes from
two twins crg already makes:

- the edge's shape from crg's Java INJECTS for an ``@Autowired`` constructor parameter: class to
  type, on the parameter's line, ``extra`` with ``injection_type`` and ``field_name``;
- the edge's ends from crg's own TypeScript output for the same file: the source is crg's Class
  node, the target is the target of the REFERENCES edge crg writes for the parameter's type name.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent
from typing import NamedTuple

import pytest

from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules._rule import Rule

RULE_NAME = "constructor-injects"
RULE_ENTRY = "add_constructor_injects"

SERVICES = """\
export class UserService {}
export interface Driver {}
export type Alias = { a: number };
export enum Kind { A }
export abstract class Base {}
"""


class Injects(NamedTuple):
    """What a test checks of one INJECTS edge, with paths relative to its directory."""

    source: str
    target: str
    line: int
    extra: tuple[tuple[str, object], ...]


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    """Write *source* to *directory*/*name* beside a services file, and parse it with crg."""
    (directory / "svc").mkdir(parents=True, exist_ok=True)
    (directory / "svc" / "user.service.ts").write_text(SERVICES)
    path = directory / name
    path.write_text(dedent(source))
    return CodeParser(directory).parse_file(path)


def relative(directory: Path, name: str) -> str:
    """*name* with *directory*'s absolute path taken off."""
    return name.replace(f"{directory.as_posix()}/", "")


def injects(directory: Path, edges: list[EdgeInfo]) -> list[Injects]:
    """The INJECTS edges of *edges*, sorted by line."""
    return sorted(
        Injects(
            relative(directory, e.source), relative(directory, e.target), e.line,
            tuple(sorted(e.extra.items())),
        )
        for e in edges
        if e.kind == "INJECTS"
    )


def class_with(parameters: str, head: str = "@Injectable()\nexport class A") -> str:
    """The imports, a class *head* whose constructor takes *parameters*, and a class ``Local``."""
    return f"{HEADER}{head} {{\n  constructor({parameters}) {{}}\n}}\nclass Local {{}}\n"


def rules_without_this_one() -> tuple[Rule, ...]:
    """Every fork rule but this one, so a test sees only what this rule changes."""
    return tuple(rule for rule in javascript.RULES if rule.__name__ != RULE_ENTRY)


def twin_edge(
    directory: Path, nodes: list[NodeInfo], edges: list[EdgeInfo], class_name: str,
    type_line: int, type_name: str, parameter_line: int, field_name: str,
) -> Injects:
    """The INJECTS edge the twins give: crg's Class node to crg's REFERENCES target for the type."""
    [class_node] = [n for n in nodes if n.kind == "Class" and n.name == class_name]
    [target] = {
        e.target for e in edges
        if e.kind == "REFERENCES" and e.line == type_line
        and (e.target == type_name or e.target.endswith(f"::{type_name}"))
    }
    extra = {"fork_rule": RULE_NAME, "injection_type": "constructor", "field_name": field_name}
    return Injects(
        relative(directory, CodeParser(directory)._node_qualified(class_node)),
        relative(directory, target), parameter_line, tuple(sorted(extra.items())),
    )


# --- positive: the edge the twins give ---

# Each case: a decorated class with one parameter property; the parameter, its type name as crg
# writes the REFERENCES target, and the line of that name. The class is `A` on line 5.
HEADER = """\
import { Injectable } from '@nestjs/common';
import { Repository } from 'typeorm';
import { UserService, Driver, Alias, Kind, Base } from './svc/user.service';
import * as svc from './svc/user.service';
"""
TWIN_CASES = {
    "repo class, relative import": ("private readonly users: UserService", "UserService"),
    "repo class through a namespace import": ("private ns: svc.UserService", "UserService"),
    "repo interface": ("protected driver: Driver", "Driver"),
    "repo type alias": ("public alias: Alias", "Alias"),
    "repo enum": ("readonly kind: Kind", "Kind"),
    "repo abstract class": ("private base: Base", "Base"),
    "package type, bare name": ("private readonly repo: Repository<Local>", "Repository"),
    "class in the same file": ("private local: Local", "Local"),
    "generic class in the repo": ("private users: svc.UserService<Local>", "UserService"),
    "optional parameter": ("private users?: UserService", "UserService"),
    "override modifier only": ("override users: UserService", "UserService"),
}


@pytest.mark.parametrize("case", sorted(TWIN_CASES))
def test_parameter_property_injects_what_crg_references(tmp_path, monkeypatch, case):
    parameter, type_name = TWIN_CASES[case]
    source = class_with(parameter)

    _, edges = parse(tmp_path / "rule", "a.ts", source)
    monkeypatch.setattr(javascript, "RULES", ())
    crg_nodes, crg_edges = parse(tmp_path / "crg", "a.ts", source)

    field_name = parameter.split(":")[0].split()[-1].rstrip("?")
    expected = twin_edge(tmp_path / "crg", crg_nodes, crg_edges, "A", 7, type_name, 7, field_name)
    assert injects(tmp_path / "rule", edges) == [expected]


def test_edge_has_the_shape_of_crgs_java_constructor_injection(tmp_path):
    java = tmp_path / "A.java"
    java.write_text(dedent("""\
        class A {
          @Autowired
          A(
            UserService users) {}
        }
        """))
    _, java_edges = CodeParser(tmp_path).parse_file(java)
    [java_edge] = [e for e in java_edges if e.kind == "INJECTS"]

    _, edges = parse(tmp_path, "a.ts", HEADER + dedent("""\
        @Injectable()
        export class A {
          constructor(
            private users: UserService) {}
        }
        """))
    [edge] = [e for e in edges if e.kind == "INJECTS"]

    assert edge.source.rsplit("::", 1)[-1] == java_edge.source.rsplit("::", 1)[-1] == "A"
    # Each edge is on its parameter's own line, not the constructor's.
    assert (java_edge.line, edge.line) == (4, 8)
    assert {k: v for k, v in edge.extra.items() if k != "fork_rule"} == {
        k: v for k, v in java_edge.extra.items() if k in ("injection_type", "field_name")
    }


def test_edge_line_is_the_parameter_start_with_its_decorator(tmp_path):
    _, edges = parse(tmp_path, "a.ts", HEADER + dedent("""\
        @Injectable()
        export class A {
          constructor(
            @InjectRepository(Local)
            private readonly repo: Repository<Local>,
          ) {}
        }
        class Local {}
        """))

    assert [e.line for e in edges if e.kind == "INJECTS"] == [8]


def test_every_parameter_property_gets_its_own_edge(tmp_path):
    _, edges = parse(tmp_path, "a.ts", HEADER + dedent("""\
        @Injectable()
        export class A {
          constructor(
            private readonly users: UserService,
            protected driver: Driver,
            plain: UserService,
            readonly kind: Kind,
          ) {}
        }
        """))

    assert [(edge.extra["field_name"], edge.line) for edge in edges if edge.kind == "INJECTS"] == [
        ("users", 8), ("driver", 9), ("kind", 11),
    ]


@pytest.mark.parametrize("class_line", [
    "@Injectable()\nclass A",
    "@Injectable()\nexport abstract class A",
    "@Injectable()\nexport default class A",
    "@Controller('x')\n@UseGuards(G)\nexport class A",
])
def test_any_decorated_class_declaration_injects(tmp_path, class_line):
    _, edges = parse(tmp_path, "a.ts", class_with("private users: UserService", class_line))

    injected = [e for e in edges if e.kind == "INJECTS"]
    assert [(relative(tmp_path, e.source), relative(tmp_path, e.target)) for e in injected] == [
        ("a.ts::A", "svc/user.service.ts::UserService"),
    ]


def test_class_inside_a_function_injects_from_its_own_class_node(tmp_path):
    _, edges = parse(tmp_path, "a.ts", HEADER + dedent("""\
        export function make() {
          @Injectable()
          class Inner {
            constructor(private users: UserService) {}
          }
          return Inner;
        }
        """))

    assert [relative(tmp_path, e.source) for e in edges if e.kind == "INJECTS"] == ["a.ts::Inner"]


def test_class_inside_a_method_of_another_class_injects_from_the_inner_class(tmp_path):
    source = HEADER + dedent("""\
        @Injectable()
        export class Outer {
          make() {
            @Injectable()
            class Inner {
              constructor(private users: UserService) {}
            }
            return Inner;
          }
        }
        """)

    nodes, edges = parse(tmp_path, "a.ts", source)

    [inner] = [n for n in nodes if n.kind == "Class" and n.name == "Inner"]
    expected = CodeParser(tmp_path)._node_qualified(inner)
    assert [e.source for e in edges if e.kind == "INJECTS"] == [expected]


def test_renamed_import_injects_the_class_it_names(tmp_path):
    _, edges = parse(tmp_path, "a.ts", dedent("""\
        import { Injectable } from '@nestjs/common';
        import { UserService as Users } from './svc/user.service';
        @Injectable()
        export class A {
          constructor(private users: Users) {}
        }
        """))

    assert [relative(tmp_path, e.target) for e in edges if e.kind == "INJECTS"] == [
        "svc/user.service.ts::UserService",
    ]


def test_tsx_file_injects(tmp_path):
    _, edges = parse(tmp_path, "a.tsx", class_with("private users: UserService"))

    assert [relative(tmp_path, e.target) for e in edges if e.kind == "INJECTS"] == [
        "svc/user.service.ts::UserService",
    ]


# --- positive: the decorator token, recorded in extra ---

@pytest.mark.parametrize(("decorator", "token"), [
    ("@InjectRepository(Local)", {"inject_decorator": "InjectRepository", "inject_token": "Local"}),
    ("@Inject('TOKEN')", {"inject_decorator": "Inject", "inject_token": "'TOKEN'"}),
    ("@InjectQueue(Queue.cron)", {"inject_decorator": "InjectQueue", "inject_token": "Queue.cron"}),
    ("@InjectDataSource()", {"inject_decorator": "InjectDataSource"}),
    ("@Optional()", {}),
    ("@Optional", {}),
    ("@Optional() @Inject(TOKEN)", {"inject_decorator": "Inject", "inject_token": "TOKEN"}),
])
def test_inject_decorator_is_recorded_in_extra(tmp_path, decorator, token):
    _, edges = parse(tmp_path, "a.ts", HEADER + dedent(f"""\
        @Injectable()
        export class A {{
          constructor({decorator} private readonly repo: Repository<Local>) {{}}
        }}
        class Local {{}}
        """))

    [edge] = [e for e in edges if e.kind == "INJECTS"]
    assert edge.target == "Repository"
    assert edge.extra == {
        "fork_rule": RULE_NAME, "injection_type": "constructor", "field_name": "repo", **token,
    }


def test_inject_of_a_class_gives_the_target_when_the_type_names_none(tmp_path, monkeypatch):
    source = HEADER + dedent("""\
        @Injectable()
        export class A {
          constructor(@Inject(UserService) private picked: Pick<UserService, 'x'>) {}
        }
        """)

    _, edges = parse(tmp_path / "rule", "a.ts", source)
    monkeypatch.setattr(javascript, "RULES", ())
    _, crg_edges = parse(tmp_path / "crg", "a.ts", source)

    [crg_target] = {e.target for e in crg_edges if e.kind == "REFERENCES" and e.line == 7}
    injected = [e.target for e in edges if e.kind == "INJECTS"]
    expected = relative(tmp_path / "crg", crg_target)
    assert [relative(tmp_path / "rule", target) for target in injected] == [expected]


# --- unchanged: everything crg makes stays as it is ---

UNCHANGED_SOURCES = {
    "injecting.ts": HEADER + dedent("""\
        @Injectable()
        export class A {
          constructor(
            @InjectRepository(Local) private readonly repo: Repository<Local>,
            private users: UserService,
          ) {}
          run() { return this.users; }
        }
        class Local {}
        """),
    "no_parameter_properties.ts": "export class A {\n  constructor(users: UserService) {}\n}\n",
    "plain.js": "class A {\n  constructor(users) { this.users = users; }\n}\n",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_SOURCES))
def test_rule_changes_nothing_but_adding_injects(tmp_path, monkeypatch, name):
    nodes, edges = parse(tmp_path, name, UNCHANGED_SOURCES[name])
    monkeypatch.setattr(javascript, "RULES", rules_without_this_one())
    nodes_without, edges_without = parse(tmp_path, name, UNCHANGED_SOURCES[name])

    assert nodes == nodes_without
    assert [e for e in edges if e.kind != "INJECTS"] == edges_without


def test_file_without_a_constructor_is_not_parsed_again(tmp_path, monkeypatch):
    nodes, edges = parse(tmp_path, "a.ts", "export class A {}\n")

    def no_second_parse(language):
        raise AssertionError(f"parsed {language} again")

    parser = CodeParser(tmp_path)
    monkeypatch.setattr(parser, "_get_parser", no_second_parse)
    rule = next(rule for rule in javascript.RULES if rule.__name__ == RULE_ENTRY)
    assert rule(parser, "typescript", b"export class A {}\n", nodes, edges) == (nodes, edges)


# --- false positive: shapes that look like an injection but are not one ---

NOT_INJECTED = {
    "class with no decorator": class_with("private users: UserService", "export class A"),
    "parameter with no modifier": class_with("users: UserService"),
    "primitive type": class_with("private name: string"),
    "string token on a primitive": class_with("@Inject('PATH') private path: string"),
    "built-in type": class_with("private users: Partial<UserService>"),
    "union type": class_with("@Optional() private users: UserService | null"),
    "constant token on a union": class_with("@Inject(USERS) private users: UserService | null"),
    "another decorator naming a class": class_with("@Body(UserService) private users: Local[]"),
    "array type": class_with("private users: UserService[]"),
    "function type": class_with("private make: () => UserService"),
    "class type parameter": class_with("private item: T", "@Injectable()\nexport class A<T>"),
    "no type": class_with("private users"),
    "type crg does not know": class_with("private el: HTMLElement"),
    "class expression": (
        HEADER + "const A = class {\n  constructor(private users: UserService) {}\n};\n"
    ),
    "decorated method, not the constructor": HEADER + dedent("""\
        @Injectable()
        export class A {
          run(@Body() users: UserService) {}
        }
        """),
    "decorator on another class": class_with(
        "private users: UserService", "@Injectable()\nexport class B {}\nexport class A",
    ),
}


@pytest.mark.parametrize("case", sorted(NOT_INJECTED))
def test_no_injects_edge(tmp_path, case):
    _, edges = parse(tmp_path, "a.ts", NOT_INJECTED[case])

    assert [e for e in edges if e.kind == "INJECTS"] == []


# --- tag: every edge the rule adds names it ---

def test_every_injects_edge_names_the_rule(tmp_path):
    _, edges = parse(tmp_path, "a.ts", UNCHANGED_SOURCES["injecting.ts"])

    injected = [e for e in edges if e.kind == "INJECTS"]
    assert len(injected) == 2
    assert all(e.extra["fork_rule"] == RULE_NAME for e in injected)
