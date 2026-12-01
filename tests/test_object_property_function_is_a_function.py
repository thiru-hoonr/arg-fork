"""A function written as an object property (``{ key: () => … }``) is a Function named ``key``.

Origin: SYN-F-559; fork rule ``object-property-functions`` (crg-fork, branch ``fork/rules``).
crg stores the shorthand ``{ key() {…} }`` but not the property form, so the twin of every
case here is its shorthand method.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from code_review_graph.graph import GraphStore
from code_review_graph.incremental import full_build
from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript.object_properties import add_object_property_functions
from code_review_graph.tools.query import query_graph

RULE_NAME = "object-property-functions"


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
            n.kind, n.name.replace(root, ""), n.line_start, n.line_end, n.parent_name,
            n.params, n.return_type, n.is_test,
            # A comment's `enclosing` is a qualified name, so it holds the directory too.
            repr(sorted(_untagged(n.extra).items())).replace(root, ""),
        )
        for n in nodes
    )
    edge_rows = sorted(
        (e.kind, e.source.replace(root, ""), e.target.replace(root, ""), e.line) for e in edges
    )
    return node_rows, edge_rows


def _untagged(extra: dict) -> dict:
    """*extra* without ``fork_rule``: a twin made by crg carries no tag."""
    return {key: value for key, value in extra.items() if key != "fork_rule"}


def functions(nodes: list[NodeInfo]) -> list[tuple[str, int]]:
    return sorted((n.name, n.line_start) for n in nodes if n.kind in ("Function", "Test"))


# Each case: the property form, then its shorthand twin, which crg already stores correctly.
TWIN_CASES = {
    "arrow.js": (
        "const o = {\n  a: (x) => f(x),\n};\n",
        "const o = {\n  a(x) { return f(x); },\n};\n",
    ),
    "bare_parameter_arrow.js": (
        "const o = {\n  a: x => f(x),\n};\n",
        "const o = {\n  a(x) { return f(x); },\n};\n",
    ),
    "function.js": (
        "const o = {\n  a: function (x) { f(x); },\n};\n",
        "const o = {\n  a(x) { f(x); },\n};\n",
    ),
    "named_function.js": (
        "const o = {\n  a: function inner(x) { f(x); },\n};\n",
        "const o = {\n  a(x) { f(x); },\n};\n",
    ),
    "async_arrow.js": (
        "const o = {\n  a: async () => f(),\n};\n",
        "const o = {\n  async a() { return f(); },\n};\n",
    ),
    "generator.js": (
        "const o = {\n  a: function* () { f(); },\n};\n",
        "const o = {\n  *a() { f(); },\n};\n",
    ),
    "typed.ts": (
        "const o = {\n  a: (x: number): string => f(x),\n};\n",
        "const o = {\n  a(x: number): string { return f(x); },\n};\n",
    ),
    "multiline.js": (
        "const o = {\n  a: (x) => {\n    f(x);\n  },\n};\n",
        "const o = {\n  a(x) {\n    f(x);\n  },\n};\n",
    ),
    "two_on_one_line.js": (
        "const o = { a: () => f(), b: () => g() };\n",
        "const o = { a() { return f(); }, b() { return g(); } };\n",
    ),
    "same_call_in_two_on_one_line.js": (
        "const o = { a: () => f(), b: () => f() };\n",
        "const o = { a() { return f(); }, b() { return f(); } };\n",
    ),
    "mixed_with_shorthand.js": (
        "const o = {\n  a() { f(); },\n  b: () => g(),\n};\n",
        "const o = {\n  a() { f(); },\n  b() { return g(); },\n};\n",
    ),
    "nested_object.js": (
        "const o = {\n  outer: {\n    inner: () => f(),\n  },\n};\n",
        "const o = {\n  outer: {\n    inner() { return f(); },\n  },\n};\n",
    ),
    "inside_a_function.js": (
        "function g() {\n  return {\n    a: () => f(),\n  };\n}\n",
        "function g() {\n  return {\n    a() { return f(); },\n  };\n}\n",
    ),
    "inside_a_method.js": (
        "class A {\n  m() {\n    return {\n      a: () => f(),\n    };\n  }\n}\n",
        "class A {\n  m() {\n    return {\n      a() { return f(); },\n    };\n  }\n}\n",
    ),
    "inside_a_bare_parameter_callback.js": (
        "function g() {\n  return xs.map(x => ({\n    a: () => f(x),\n  }));\n}\n",
        "function g() {\n  return xs.map(x => ({\n    a() { return f(x); },\n  }));\n}\n",
    ),
    "with_a_callback_inside.js": (
        "const o = {\n  a: () => xs.map((y) => f(y)),\n};\n",
        "const o = {\n  a() { return xs.map((y) => f(y)); },\n};\n",
    ),
    "call_argument.js": (
        "defineComponent({\n  setup: () => f(),\n});\n",
        "defineComponent({\n  setup() { return f(); },\n});\n",
    ),
    "export_default.js": (
        "export default {\n  a: () => f(),\n};\n",
        "export default {\n  a() { return f(); },\n};\n",
    ),
    "module_exports.js": (
        "module.exports = {\n  a: () => f(),\n};\n",
        "module.exports = {\n  a() { return f(); },\n};\n",
    ),
    "assigned_to_a_member.js": (
        "x.y = {\n  a: () => f(),\n};\n",
        "x.y = {\n  a() { return f(); },\n};\n",
    ),
    "same_key_in_two_objects.js": (
        "const o = {\n  v: () => f(),\n};\nconst p = {\n  v: () => g(),\n};\n",
        "const o = {\n  v() { return f(); },\n};\nconst p = {\n  v() { return g(); },\n};\n",
    ),
    "same_name_as_a_file_function.js": (
        "function a() {}\nconst o = {\n  a: () => f(),\n};\n",
        "function a() {}\nconst o = {\n  a() { return f(); },\n};\n",
    ),
    "calls_a_file_function.js": (
        "function h() {}\nconst o = {\n  a: () => h(),\n};\n",
        "function h() {}\nconst o = {\n  a() { return h(); },\n};\n",
    ),
    "test_named.js": (
        "const o = {\n  test_a: () => f(),\n};\n",
        "const o = {\n  test_a() { return f(); },\n};\n",
    ),
    "lazy_route.js": (
        "const routes = [\n  { path: '/', component: () => import('./x') },\n];\n",
        "const routes = [\n  { path: '/', component() { return import('./x'); } },\n];\n",
    ),
    "decorator_argument.ts": (
        "class E {\n  @Column({ default: () => now() })\n  at: Date;\n}\n",
        "class E {\n  @Column({ default() { return now(); } })\n  at: Date;\n}\n",
    ),
    "inside_a_test_function.js": (
        "function test_x() {\n  return {\n    a: () => f(),\n  };\n}\n",
        "function test_x() {\n  return {\n    a() { return f(); },\n  };\n}\n",
    ),
    "inside_a_test_block.test.js": (
        "it('works', () => {\n  const o = {\n    a: () => f(),\n  };\n});\n",
        "it('works', () => {\n  const o = {\n    a() { return f(); },\n  };\n});\n",
    ),
    "test_block_on_one_line_that_calls_it_too.test.js": (
        "it('x', () => { const o = { a: () => f() }; f(); });\n",
        "it('x', () => { const o = { a() { return f(); } }; f(); });\n",
    ),
    "inside_a_named_class_expression.js": (
        "const X = class Y {\n  m() {\n    return { a: () => f() };\n  }\n};\n",
        "const X = class Y {\n  m() {\n    return { a() { return f(); } };\n  }\n};\n",
    ),
    "documented.js": (
        "const o = {\n  /** Says hello. */\n  a: () => f(),\n};\n",
        "const o = {\n  /** Says hello. */\n  a() { return f(); },\n};\n",
    ),
    # crg makes no REFERENCES edge for a one-letter name, so the function here has a longer one.
    "passes_a_file_function.js": (
        "function handler() {}\nconst o = {\n  a: () => run(handler),\n};\n",
        "function handler() {}\nconst o = {\n  a() { return run(handler); },\n};\n",
    ),
    "passes_a_file_function_by_shorthand.js": (
        "function handler() {}\nconst o = {\n  a: () => run({ handler }),\n};\n",
        "function handler() {}\nconst o = {\n  a() { return run({ handler }); },\n};\n",
    ),
    "passes_a_file_function_in_two_on_one_line.js": (
        "function handler() {}\nconst o = { a: () => run(handler), b: () => [handler] };\n",
        "function handler() {}\n"
        "const o = { a() { return run(handler); }, b() { return [handler]; } };\n",
    ),
    # crg resolves `a()` and `get().a()` to the file's `a`; `o.a()` keeps its receiver, unresolved.
    "called_elsewhere_in_the_file.js": (
        "const o = {\n  a: () => f(),\n};\nfunction g() {\n  return get().a();\n}\n",
        "const o = {\n  a() { return f(); },\n};\nfunction g() {\n  return get().a();\n}\n",
    ),
    "called_by_a_test.js": (
        "const o = {\n  a: () => f(),\n};\nfunction test_a() {\n  a();\n}\n",
        "const o = {\n  a() { return f(); },\n};\nfunction test_a() {\n  a();\n}\n",
    ),
    "test_passes_a_file_function.js": (
        "function handler() {}\nconst o = {\n  a: () => f(),\n};\n"
        "function test_a() {\n  run(handler);\n}\n",
        "function handler() {}\nconst o = {\n  a() { return f(); },\n};\n"
        "function test_a() {\n  run(handler);\n}\n",
    ),
    "typed_parameter.ts": (
        "class Job {}\nconst o = {\n  a: (job: Job) => run(job),\n};\n",
        "class Job {}\nconst o = {\n  a(job: Job) { return run(job); },\n};\n",
    ),
    "property_function_inside_a_property_function.js": (
        "const o = {\n  a: () => ({\n    b: () => f(),\n  }),\n};\n",
        "const o = {\n  a() { return {\n    b() { return f(); },\n  }; },\n};\n",
    ),
    "inside_a_nested_class.js": (
        "class A {\n  m() {\n    class B {\n      n() {\n        return { a: () => f() };\n"
        "      }\n    }\n  }\n}\n",
        "class A {\n  m() {\n    class B {\n      n() {\n        return { a() { return f(); } };\n"
        "      }\n    }\n  }\n}\n",
    ),
    "jsx_attribute_object.tsx": (
        "const C = () => <X opts={{\n  a: () => f(),\n}} />;\n",
        "const C = () => <X opts={{\n  a() { return f(); },\n}} />;\n",
    ),
    # crg says a test block is contained by the function it is written in.
    "test_block_inside.test.js": (
        "const o = {\n  a: () => {\n    describe('x', () => {\n      it('y', () => f());\n"
        "    });\n  },\n};\n",
        "const o = {\n  a() {\n    describe('x', () => {\n      it('y', () => f());\n"
        "    });\n  },\n};\n",
    ),
    "test_block_inside_a_function.test.js": (
        "function outer() {\n  return {\n    a: () => {\n      describe('x', () => {});\n"
        "    },\n  };\n}\n",
        "function outer() {\n  return {\n    a() {\n      describe('x', () => {});\n"
        "    },\n  };\n}\n",
    ),
    "test_block_inside_a_test_block.test.js": (
        "describe('suite', () => {\n  const o = {\n    a: () => {\n      it('y', () => f());\n"
        "    },\n  };\n});\n",
        "describe('suite', () => {\n  const o = {\n    a() {\n      it('y', () => f());\n"
        "    },\n  };\n});\n",
    ),
    "test_block_in_a_property_function_inside_a_property_function.test.js": (
        "const o = {\n  a: () => ({\n    b: () => {\n      describe('x', () => {});\n"
        "    },\n  }),\n};\n",
        "const o = {\n  a() { return {\n    b() {\n      describe('x', () => {});\n"
        "    },\n  }; },\n};\n",
    ),
    "test_blocks_in_two_on_one_line.test.js": (
        "const o = { a: () => describe('x', () => {}), b: () => it('y', () => {}) };\n",
        "const o = { a() { describe('x', () => {}); }, b() { it('y', () => {}); } };\n",
    ),
    "test_block_with_a_dot_in_its_name.test.js": (
        "const o = {\n  a: () => {\n    describe('v1.2 api', () => {});\n  },\n};\n",
        "const o = {\n  a() {\n    describe('v1.2 api', () => {});\n  },\n};\n",
    ),
    "test_block_with_a_modifier.test.js": (
        "const o = {\n  a: () => {\n    describe.only('x', () => {});\n  },\n};\n",
        "const o = {\n  a() {\n    describe.only('x', () => {});\n  },\n};\n",
    ),
    "test_block_inside_a_method.test.js": (
        "class S {\n  m() {\n    return {\n      a: () => {\n        describe('x', () => {});\n"
        "      },\n    };\n  }\n}\n",
        "class S {\n  m() {\n    return {\n      a() {\n        describe('x', () => {});\n"
        "      },\n    };\n  }\n}\n",
    ),
    "test_block_after_a_property_function_on_its_line.test.js": (
        "const o = { a: () => f() }; describe('x', () => {});\n",
        "const o = { a() { return f(); } }; describe('x', () => {});\n",
    ),
    # crg says a nested function is contained by its class or file, not the function it is in.
    "function_declared_on_a_line_with_a_call.test.js": (
        "const o = {\n  a: () => { function h() {} h(); },\n};\n",
        "const o = {\n  a() { function h() {} h(); },\n};\n",
    ),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_object_property_function_gives_the_same_graph_as_its_shorthand_twin(tmp_path, name):
    property_form, shorthand = TWIN_CASES[name]

    property_graph = graph_rows(tmp_path / "property", name, property_form)
    shorthand_graph = graph_rows(tmp_path / "shorthand", name, shorthand)

    assert property_graph == shorthand_graph


def graphs_with_and_without_the_rule(tmp_path, monkeypatch, name, source):
    """The rows of *source* with every rule on, then with every rule but this one."""
    with_rule = graph_rows(tmp_path / "with_rule", name, source)
    monkeypatch.setattr(
        javascript,
        "RULES",
        tuple(rule for rule in javascript.RULES if rule is not add_object_property_functions),
    )
    return with_rule, graph_rows(tmp_path / "without_rule", name, source)


# Shapes the rule must leave exactly as crg makes them: no `key: function` pair, or one crg stores.
UNCHANGED_CASES = {
    "value_is_a_name.js": "function h() {}\nconst o = {\n  a: h,\n};\n",
    "value_is_an_array.js": "const o = {\n  a: [() => f()],\n};\n",
    "value_is_a_ternary.js": "const o = {\n  a: ok ? () => f() : () => g(),\n};\n",
    "jsx_attribute.jsx": "const C = () => <X onClick={() => f()} />;\n",
    # Already stored by crg; the rule must not add a second one.
    "shorthand_method.js": "const o = {\n  a() { f(); },\n};\n",
    "variable_arrow.js": "const a = () => f();\n",
    "class_field.ts": "class A {\n  a = () => f();\n}\n",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES))
def test_shapes_that_are_not_object_property_functions_are_unchanged(tmp_path, monkeypatch, name):
    with_rule, without_rule = graphs_with_and_without_the_rule(
        tmp_path, monkeypatch, name, UNCHANGED_CASES[name]
    )

    assert with_rule == without_rule


# Look like `key: function`, but crg does not store their shorthand twin, or hold no function.
FALSE_POSITIVE_CASES = {
    # crg does not store the shorthand twin of these either ('a-b'() {}, 1() {}, [k]() {}).
    "string_key.js": "const o = {\n  'a-b': () => f(),\n};\n",
    "number_key.js": "const o = {\n  1: () => f(),\n};\n",
    "computed_key.js": "const o = {\n  [k]: () => f(),\n};\n",
    # The value is not itself a function.
    "value_is_a_call.js": "const o = {\n  a: debounce(() => f()),\n};\n",
    # crg does not store `const a = (() => f())` either: a separate category.
    "value_in_parentheses.js": "const o = {\n  a: (() => f()),\n};\n",
    "value_cast.ts": "const o = {\n  a: (() => f()) as Fn,\n};\n",
    # Types and patterns use the key: value shape but hold no function.
    "type_literal.ts": "type T = {\n  a: (x: number) => void;\n};\n",
    "interface.ts": "interface I {\n  a: (x: number) => void;\n  b(x: number): void;\n}\n",
    "destructuring_default.js": "const { a = () => f() } = o;\nconst { b: c = () => g() } = o;\n",
}


@pytest.mark.parametrize("name", sorted(FALSE_POSITIVE_CASES))
def test_look_alikes_of_object_property_functions_are_unchanged(tmp_path, monkeypatch, name):
    with_rule, without_rule = graphs_with_and_without_the_rule(
        tmp_path, monkeypatch, name, FALSE_POSITIVE_CASES[name]
    )

    assert with_rule == without_rule


def test_function_starts_at_its_key_when_the_value_is_on_the_next_line(tmp_path):
    nodes, _ = parse(tmp_path, "split.js", "const o = {\n  a:\n    () => f(),\n};\n")

    assert [(n.name, n.line_start, n.line_end) for n in nodes if n.kind == "Function"] == [
        ("a", 2, 3)
    ]


def test_the_function_the_rule_adds_names_the_rule(tmp_path):
    nodes, _ = parse(tmp_path, "schema.js", "const o = {\n  a: (x) => f(x),\n};\n")

    assert [(n.name, n.extra.get("fork_rule")) for n in nodes if n.kind == "Function"] == [
        ("a", RULE_NAME)
    ]


def test_edges_the_rule_changes_name_the_rule(tmp_path):
    _, edges = parse(tmp_path, "schema.js", "const o = {\n  a: (x) => f(x),\n};\n")

    changed = {
        (e.kind, Path(e.source.rsplit("::", 1)[-1]).name, e.target.rsplit("::", 1)[-1])
        for e in edges
        if e.extra.get("fork_rule") == RULE_NAME
    }
    assert changed == {("CONTAINS", "schema.js", "a"), ("CALLS", "a", "f")}


def test_a_call_the_new_function_now_resolves_names_the_rule(tmp_path):
    property_form, _ = TWIN_CASES["called_elsewhere_in_the_file.js"]

    _, edges = parse(tmp_path, "o.js", property_form)

    calls_to_a = [
        (e.target, e.extra.get("fork_rule"))
        for e in edges
        if e.kind == "CALLS" and e.source.endswith("::g")
    ]
    assert (f"{tmp_path.as_posix()}/o.js::a", RULE_NAME) in calls_to_a


def test_property_function_is_a_caller_in_the_stored_graph(tmp_path):
    (tmp_path / "user.model.js").write_text(dedent("""\
        function isEmail(value) {
          return /@/.test(value);
        }

        const userSchema = new Schema({
          email: {
            validate: { validator: function (value) { return isEmail(value); } },
          },
        });
    """))
    graph_dir = tmp_path / ".code-review-graph"
    graph_dir.mkdir()
    with GraphStore(graph_dir / "graph.db") as store:
        full_build(tmp_path, store)

    result = query_graph(
        "callers_of", f"{(tmp_path / 'user.model.js').as_posix()}::isEmail", repo_root=str(tmp_path)
    )
    assert [node["name"] for node in result["results"]] == ["validator"]
