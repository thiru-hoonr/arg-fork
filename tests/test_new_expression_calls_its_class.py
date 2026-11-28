"""``new Foo()`` calls ``Foo``: it gets the CALLS edge crg gives ``Foo()``.

Origin: fork rule ``new-expression-calls`` (crg-fork, finding SYN-F-662). crg lists tree-sitter's
``new_expression`` among the JavaScript call syntax but stores no edge for it, so on the five
measured repositories it missed 35,541 constructor calls. The twin of every case is the same file
with ``new`` taken out, ``Foo()``, with the rule switched off: crg's edges for the twin are the
edges the ``new`` must get.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from code_review_graph.graph import GraphStore
from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript.new_expressions import add_new_expression_calls
from code_review_graph.tools.build import build_or_update_graph

RULE_NAME = "new-expression-calls"


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source)
    return CodeParser(directory).parse_file(path)


def graph_rows(directory: Path, name: str, source: str) -> tuple[list[tuple], list[tuple]]:
    nodes, edges = parse(directory, name, source)
    root = f"{directory.as_posix()}/"
    node_rows = sorted(
        (n.kind, n.name.replace(root, ""), n.line_start, n.line_end, n.parent_name, n.is_test)
        for n in nodes
    )
    edge_rows = sorted(
        (
            e.kind, e.source.replace(root, ""), e.target.replace(root, ""), e.line,
            repr(sorted((k, v) for k, v in e.extra.items() if k != "fork_rule")),
        )
        for e in edges
    )
    return node_rows, edge_rows


def without_this_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """Switch this rule off and leave the fork's other rules on."""
    others = tuple(rule for rule in javascript.RULES if rule is not add_new_expression_calls)
    monkeypatch.setattr(javascript, "RULES", others)


# Each case: the file with `new`, then its twin with `new` taken out.
TWIN_CASES = {
    "same_file_class.ts": (
        "class Foo {}\nexport function make() {\n  return new Foo();\n}\n",
        "class Foo {}\nexport function make() {\n  return Foo();\n}\n",
    ),
    "built_in.ts": (
        "export function now() {\n  return new Date();\n}\n",
        "export function now() {\n  return Date();\n}\n",
    ),
    "thrown_error.js": (
        "function find(id) {\n  throw new NotFoundError(id);\n}\n",
        "function find(id) {\n  throw NotFoundError(id);\n}\n",
    ),
    "member_of_a_namespace.ts": (
        "export function make() {\n  return new ns.Bar(1);\n}\n",
        "export function make() {\n  return ns.Bar(1);\n}\n",
    ),
    "member_of_this.ts": (
        "class A {\n  make() {\n    return new this.Model();\n  }\n}\n",
        "class A {\n  make() {\n    return this.Model();\n  }\n}\n",
    ),
    "at_file_level.ts": (
        "class Foo {}\nexport const foo = new Foo();\n",
        "class Foo {}\nexport const foo = Foo();\n",
    ),
    "class_field.ts": (
        "class Svc {}\nclass A {\n  svc = new Svc();\n}\n",
        "class Svc {}\nclass A {\n  svc = Svc();\n}\n",
    ),
    "argument_of_a_call.ts": (
        "export function f() {\n  use(new Foo());\n}\n",
        "export function f() {\n  use(Foo());\n}\n",
    ),
    "nested.ts": (
        "export function f() {\n  return new Foo(new Bar());\n}\n",
        "export function f() {\n  return Foo(Bar());\n}\n",
    ),
    "type_arguments.ts": (
        "export function f() {\n  return new Map<string, number>();\n}\n",
        "export function f() {\n  return Map<string, number>();\n}\n",
    ),
    # crg puts a call on the line it starts on.
    "arguments_on_later_lines.ts": (
        "export function f() {\n  return new Foo(\n    1,\n    2,\n  );\n}\n",
        "export function f() {\n  return Foo(\n    1,\n    2,\n  );\n}\n",
    ),
    "method_called_on_the_new_object.ts": (
        "export function f() {\n  return new Foo().run();\n}\n",
        "export function f() {\n  return Foo().run();\n}\n",
    ),
    # crg merges two calls to one callee from one caller on one line; the twin is merged too.
    "twice_on_one_line.ts": (
        "export function f() {\n  return [new Foo(), new Foo()];\n}\n",
        "export function f() {\n  return [Foo(), Foo()];\n}\n",
    ),
    # `new Foo` runs Foo with no arguments, as `new Foo()` does.
    "without_parentheses.ts": (
        "export function f() {\n  return new Foo;\n}\n",
        "export function f() {\n  return Foo();\n}\n",
    ),
    "callee_with_no_name.ts": (
        "export function f() {\n  return new (pick())();\n}\n",
        "export function f() {\n  return (pick())();\n}\n",
    ),
    "inside_jsx_file.tsx": (
        "export const App = () => {\n  const s = new Store();\n  return <div />;\n};\n",
        "export const App = () => {\n  const s = Store();\n  return <div />;\n};\n",
    ),
    # The fork's object-property rule adds `play` and gives it the calls inside it, these too.
    "inside_an_object_property_function.ts": (
        "export const story = {\n  play: async () => {\n    throw new Error('x');\n  },\n};\n",
        "export const story = {\n  play: async () => {\n    throw Error('x');\n  },\n};\n",
    ),
    # crg gives a call made in a test the reverse TESTED_BY edge too.
    "in_a_test.test.ts": (
        "describe('Svc', () => {\n  it('works', () => {\n    new Svc();\n  });\n});\n",
        "describe('Svc', () => {\n  it('works', () => {\n    Svc();\n  });\n});\n",
    ),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_new_gives_the_same_graph_as_its_call_twin(tmp_path, monkeypatch, name):
    with_new, twin = TWIN_CASES[name]

    with_rule = graph_rows(tmp_path / "new", name, with_new)
    without_this_rule(monkeypatch)
    expected = graph_rows(tmp_path / "twin", name, twin)

    assert with_rule == expected


# Shapes the rule must leave exactly as crg makes them.
UNCHANGED_CASES = {
    "no_new.ts": "export function f() {\n  return Foo();\n}\n",
    # `new.target` is a meta property, not a construction.
    "new_target.js": "function F() {\n  if (!new.target) throw Error('x');\n}\n",
    # Around a parse error, taking `new` out can change what the rest of the file parses to.
    "parse_error.ts": "export function f() {\n  return new Foo(;\n}\n",
}

# Shapes that look like a `new` but are not one.
FALSE_POSITIVE_CASES = {
    "name_starting_with_new.ts": "export function f() {\n  return newFoo();\n}\n",
    "name_ending_with_new.ts": "export function f() {\n  return renew();\n}\n",
    "in_a_comment.ts": "// new Foo()\nexport const x = 1;\n",
    "in_a_string.ts": "export const s = 'new Foo()';\n",
    "in_a_template.ts": "export const s = `new Foo()`;\n",
    "class_named_new.ts": "class New {}\nexport const n = New;\n",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES | FALSE_POSITIVE_CASES))
def test_shapes_that_are_not_new_are_unchanged(tmp_path, monkeypatch, name):
    source = (UNCHANGED_CASES | FALSE_POSITIVE_CASES)[name]

    with_rule = graph_rows(tmp_path / "with_rule", name, source)
    without_this_rule(monkeypatch)
    without_rule = graph_rows(tmp_path / "without_rule", name, source)

    assert with_rule == without_rule


def built_edges(repo: Path, importer: str) -> list[tuple]:
    """The CALLS edges a full build stores from ``src/a.ts`` and its Functions, untagged."""
    (repo / "src").mkdir(parents=True)
    (repo / "src/svc.ts").write_text("export class Svc {}\n")
    (repo / "src/a.ts").write_text(importer)
    (repo / ".git").mkdir()
    result = build_or_update_graph(full_rebuild=True, repo_root=str(repo), postprocess="full")
    assert result["status"] == "ok", result
    a_ts = str(repo / "src/a.ts")
    with GraphStore(repo / ".code-review-graph" / "graph.db") as store:
        edges = store.get_edges_by_source(a_ts) + store.get_edges_by_source(f"{a_ts}::make")
    root = f"{repo.as_posix()}/"
    return sorted(
        (
            e.kind, e.source_qualified.replace(root, ""), e.target_qualified.replace(root, ""),
            e.line, repr(sorted((k, v) for k, v in e.extra.items() if k != "fork_rule")),
        )
        for e in edges
        if e.kind == "CALLS"
    )


def test_new_of_an_imported_class_reaches_it_through_a_full_build(tmp_path, monkeypatch):
    # Parse in this process, so that switching the rule off reaches the parser.
    monkeypatch.setenv("CRG_SERIAL_PARSE", "1")
    importer = "import { Svc } from './svc';\nexport function make() {\n  return new Svc();\n}\n"
    twin = "import { Svc } from './svc';\nexport function make() {\n  return Svc();\n}\n"

    with_rule = built_edges(tmp_path / "new", importer)
    without_this_rule(monkeypatch)
    expected = built_edges(tmp_path / "twin", twin)

    assert with_rule == expected
    # Two empty lists would also be equal: the build must have resolved the call to the class.
    assert any(target == "src/svc.ts::Svc" for _, _, target, _, _ in with_rule)


def test_edges_the_rule_adds_name_the_rule(tmp_path):
    source = "export function f() {\n  g();\n  return new Foo();\n}\n"

    _, edges = parse(tmp_path, "a.ts", source)

    tagged = {(e.kind, e.line, e.target) for e in edges if e.extra.get("fork_rule") == RULE_NAME}
    assert tagged == {("CALLS", 3, "Foo")}
