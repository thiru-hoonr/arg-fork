"""An arrow that returns a bare name (``() => Name``, ``(x) => x``) is not a Function ``Name``.

Origin: fork rule ``arrow-body-names`` (crg-fork, branch ``fork/rules``). crg names an unnamed
arrow after its first identifier child, which is the body when the parameters are in parentheses.
The twin of every case here is the same arrow with its body in parentheses, which crg leaves
unnamed.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript.arrow_bodies import drop_arrow_body_functions

RULE_NAME = "arrow-body-names"


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    directory.mkdir(exist_ok=True)
    path = directory / name
    path.write_text(dedent(source))
    return CodeParser(directory).parse_file(path)


def graph_rows(directory: Path, name: str, source: str) -> tuple[list[tuple], list[tuple]]:
    nodes, edges = parse(directory, name, source)
    root = f"{directory.as_posix()}/"
    node_rows = sorted(
        (
            n.kind, n.name.replace(root, ""), n.line_start, n.line_end,
            n.parent_name, n.params, n.return_type, n.is_test, repr(sorted(n.extra.items())),
        )
        for n in nodes
    )
    edge_rows = sorted(
        (e.kind, e.source.replace(root, ""), e.target.replace(root, ""), e.line) for e in edges
    )
    return node_rows, edge_rows


# Each case: the arrow returning a bare name, then its twin with that name in parentheses.
TWIN_CASES = {
    "call_argument.js": (
        "function f() {\n  return run(() => Name);\n}\n",
        "function f() {\n  return run(() => (Name));\n}\n",
    ),
    "returns_its_parameter.js": (
        "function f() {\n  return xs.map((x) => x);\n}\n",
        "function f() {\n  return xs.map((x) => (x));\n}\n",
    ),
    "typed.ts": (
        "function f() {\n  return xs.map((x: number) => x);\n}\n",
        "function f() {\n  return xs.map((x: number) => (x));\n}\n",
    ),
    "generic.ts": (
        "function f() {\n  return run(<T,>() => Name);\n}\n",
        "function f() {\n  return run(<T,>() => (Name));\n}\n",
    ),
    "async.js": (
        "function f() {\n  return run(async () => Name);\n}\n",
        "function f() {\n  return run(async () => (Name));\n}\n",
    ),
    "multiline.js": (
        "function f() {\n  return run(() =>\n    Name\n  );\n}\n",
        "function f() {\n  return run(() =>\n    (Name)\n  );\n}\n",
    ),
    "decorator.ts": (
        "class A {\n  @Field((type) => Comment)\n  c: Comment;\n}\n",
        "class A {\n  @Field((type) => (Comment))\n  c: Comment;\n}\n",
    ),
    "object_property.js": (
        "const o = {\n  toJSON: () => revisions,\n};\n",
        "const o = {\n  toJSON: () => (revisions),\n};\n",
    ),
    "object_property_named_like_its_body.js": (
        "const o = {\n  storage: () => storage,\n};\n",
        "const o = {\n  storage: () => (storage),\n};\n",
    ),
    "export_default.js": (
        "export default () => Name;\n",
        "export default () => (Name);\n",
    ),
    "top_level_call_argument.js": (
        "run(() => Name);\n",
        "run(() => (Name));\n",
    ),
    "inside_a_test_block.test.js": (
        "it('x', () => {\n  run(() => Name);\n});\n",
        "it('x', () => {\n  run(() => (Name));\n});\n",
    ),
    "named_like_a_test.js": (
        "function f() {\n  return run(() => TestBed);\n}\n",
        "function f() {\n  return run(() => (TestBed));\n}\n",
    ),
    "two_on_one_line.js": (
        "function f() {\n  return [run(() => A), run(() => B)];\n}\n",
        "function f() {\n  return [run(() => (A)), run(() => (B))];\n}\n",
    ),
    "same_name_twice_on_one_line.js": (
        "function f() {\n  return [run(() => A), run(() => A)];\n}\n",
        "function f() {\n  return [run(() => (A)), run(() => (A))];\n}\n",
    ),
    # crg gives the phantom the calls and type names in its parameter list.
    "call_in_a_default_parameter.js": (
        "function f() {\n  return run((x = g()) => Name);\n}\n",
        "function f() {\n  return run((x = g()) => (Name));\n}\n",
    ),
    "call_in_a_default_parameter_in_a_test.js": (
        "function test_a() {\n  run((x = g()) => Name);\n}\n",
        "function test_a() {\n  run((x = g()) => (Name));\n}\n",
    ),
    "type_in_a_parameter.ts": (
        "class Job {}\nfunction f() {\n  return run((job: Job) => job);\n}\n",
        "class Job {}\nfunction f() {\n  return run((job: Job) => (job));\n}\n",
    ),
    "top_level_call_in_a_default_parameter.js": (
        "run((x = g()) => Name);\n",
        "run((x = g()) => (Name));\n",
    ),
    "named_like_a_test_with_a_call_in_a_parameter.js": (
        "function f() {\n  return run((x = g()) => test_data);\n}\n",
        "function f() {\n  return run((x = g()) => (test_data));\n}\n",
    ),
    # crg resolves a call to the name to the phantom; with no such Function it stays bare.
    "name_called_elsewhere.js": (
        "function f() {\n  run(() => helper);\n}\nfunction g() {\n  return helper();\n}\n",
        "function f() {\n  run(() => (helper));\n}\nfunction g() {\n  return helper();\n}\n",
    ),
    "name_called_by_a_test.js": (
        "function f() {\n  run(() => helper);\n}\nfunction test_a() {\n  helper();\n}\n",
        "function f() {\n  run(() => (helper));\n}\nfunction test_a() {\n  helper();\n}\n",
    ),
    "name_of_a_real_function.js": (
        "function Name() {}\nfunction f() {\n  run(() => Name);\n  return Name();\n}\n",
        "function Name() {}\nfunction f() {\n  run(() => (Name));\n  return Name();\n}\n",
    ),
    # crg gives both arrows one qualified name; each call in a default value has its own owner.
    "same_name_in_two_functions.js": (
        "function f() {\n  run((x = g()) => Name);\n}\n"
        "function h() {\n  run((y = k()) => Name);\n}\n",
        "function f() {\n  run((x = g()) => (Name));\n}\n"
        "function h() {\n  run((y = k()) => (Name));\n}\n",
    ),
    "name_of_a_real_function_that_calls.js": (
        "function Name() {\n  return g();\n}\n"
        "function f() {\n  return run((x = k()) => Name);\n}\n",
        "function Name() {\n  return g();\n}\n"
        "function f() {\n  return run((x = k()) => (Name));\n}\n",
    ),
    # An assignment names its arrow only when the left side is a member at the top of a file;
    # elsewhere crg names the arrow after its body, and its twin gets no Function.
    "assignment_to_a_member_in_a_function.js": (
        "function f(query) {\n  query.clone = () => query;\n}\n",
        "function f(query) {\n  query.clone = () => (query);\n}\n",
    ),
    "async_assignment_to_a_member_in_a_function.js": (
        "function f(digest) {\n  digest.getClient = async () => baseFetch;\n}\n",
        "function f(digest) {\n  digest.getClient = async () => (baseFetch);\n}\n",
    ),
    "assignment_to_a_member_in_a_test_block.test.js": (
        "it('x', () => {\n  query.clone = () => query;\n  query.clone();\n});\n",
        "it('x', () => {\n  query.clone = () => (query);\n  query.clone();\n});\n",
    ),
    "assignment_to_a_variable.js": (
        "runAgent = () => DEFAULT_RESULT;\n",
        "runAgent = () => (DEFAULT_RESULT);\n",
    ),
    "assignment_to_a_variable_in_a_function.js": (
        "function f() {\n  runAgent = () => DEFAULT_RESULT;\n}\n",
        "function f() {\n  runAgent = () => (DEFAULT_RESULT);\n}\n",
    ),
    "assignment_to_a_variable_named_like_its_body.js": (
        "b = () => b;\n",
        "b = () => (b);\n",
    ),
    # The phantom took the name, so crg gave the real Constant a suffix; the twin has none.
    "assignment_returning_a_constant.js": (
        "const RESULT = 1;\nfunction f(agent) {\n  agent.run = () => RESULT;\n}\n",
        "const RESULT = 1;\nfunction f(agent) {\n  agent.run = () => (RESULT);\n}\n",
    ),
    "assignment_with_a_call_in_a_default_parameter.js": (
        "function f(query) {\n  query.clone = (x = g()) => query;\n}\n",
        "function f(query) {\n  query.clone = (x = g()) => (query);\n}\n",
    ),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_arrow_returning_a_name_gives_the_same_graph_as_its_parenthesised_twin(tmp_path, name):
    bare, parenthesised = TWIN_CASES[name]

    assert graph_rows(tmp_path / "bare", name, bare) == graph_rows(
        tmp_path / "parenthesised", name, parenthesised
    )


def graphs_with_and_without_the_rule(tmp_path, monkeypatch, name, source):
    """The rows of *source* with every rule on, then with every rule but this one."""
    with_rule = graph_rows(tmp_path / "with_rule", name, source)
    monkeypatch.setattr(
        javascript,
        "RULES",
        tuple(rule for rule in javascript.RULES if rule is not drop_arrow_body_functions),
    )
    return with_rule, graph_rows(tmp_path / "without_rule", name, source)


# Shapes the rule must leave exactly as crg makes them: arrows whose body is not a bare name.
UNCHANGED_CASES = {
    "member_body.js": "function f() {\n  return run(() => a.b);\n}\n",
    "this_body.js": "function f() {\n  return run(() => this);\n}\n",
    "call_body.js": "function f() {\n  return run(() => g());\n}\n",
    "block_body.js": "function f() {\n  return run(() => { return Name; });\n}\n",
    "parenthesised_body.js": "function f() {\n  return run(() => (Name));\n}\n",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES))
def test_shapes_that_are_not_arrows_returning_a_name_are_unchanged(tmp_path, monkeypatch, name):
    with_rule, without_rule = graphs_with_and_without_the_rule(
        tmp_path, monkeypatch, name, UNCHANGED_CASES[name]
    )

    assert with_rule == without_rule


# Arrows returning a bare name that a parent names: crg's Function for them is real, and has the
# name, lines and parameters a phantom would have when the name matches the body.
FALSE_POSITIVE_CASES = {
    "variable.js": "const a = () => b;\n",
    "variable_named_like_its_body.js": "const b = () => b;\n",
    "class_field_named_like_its_body.ts": "class A {\n  b = () => b;\n}\n",
    "typed_variable.ts": "const a: Fn = (x) => x;\n",
    "class_field.ts": "class A {\n  a = () => b;\n}\n",
    "assignment.js": "module.exports.a = () => b;\n",
    "assignment_to_a_member_returning_its_object.js": "query.clone = () => query;\n",
    "assignment_to_a_member_named_like_its_body.js": "query.query = () => query;\n",
}


@pytest.mark.parametrize("name", sorted(FALSE_POSITIVE_CASES))
def test_arrows_a_parent_names_keep_their_function(tmp_path, monkeypatch, name):
    with_rule, without_rule = graphs_with_and_without_the_rule(
        tmp_path, monkeypatch, name, FALSE_POSITIVE_CASES[name]
    )

    assert with_rule == without_rule


def test_edges_the_rule_changes_name_the_rule(tmp_path):
    _, edges = parse(tmp_path, "f.js", """\
        function f() {
          run((x = g()) => Name);
        }
        function h() {
          return Name();
        }
    """)

    changed = {
        (e.kind, Path(e.source.rsplit("::", 1)[-1]).name, e.target.rsplit("::", 1)[-1])
        for e in edges
        if e.extra.get("fork_rule") == RULE_NAME
    }
    assert changed == {("CALLS", "f", "g"), ("CALLS", "h", "Name")}


def test_edges_the_rule_changes_in_an_assignment_name_the_rule(tmp_path):
    _, edges = parse(tmp_path, "f.js", """\
        function f(query) {
          query.clone = (x = g()) => query;
        }
    """)

    changed = {
        (e.kind, Path(e.source.rsplit("::", 1)[-1]).name, e.target.rsplit("::", 1)[-1])
        for e in edges
        if e.extra.get("fork_rule") == RULE_NAME
    }
    assert changed == {("CALLS", "f", "g")}
