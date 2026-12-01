"""A private class member (``#load() {}``, ``#cache = () => …``) is a Function named ``#load``.

Origin: fork rule ``private-class-members`` (crg-fork, branch ``fork/rules``). crg reads a method's
name from a list of name types that has no ``private_property_identifier``, so ``#load() {}``
gives no node and the calls in its body go to the file. The twin of every case here is the same
class with the ``#`` removed, which crg stores as a Function ``load``; the expected graph is that
twin's graph with ``load`` named ``#load``, as the TypeScript compiler names it.
"""

from __future__ import annotations

import re
from pathlib import Path
from textwrap import dedent

import pytest

from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript.private_members import add_private_class_members

RULE_NAME = "private-class-members"


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    directory.mkdir(exist_ok=True)
    path = directory / name
    path.write_text(dedent(source))
    return CodeParser(directory).parse_file(path)


def graph_rows(directory: Path, name: str, source: str) -> tuple[list[tuple], list[tuple]]:
    """Every node and edge of *source*, without the rule tags, as comparable rows."""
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


def made_private(
    rows: tuple[list[tuple], list[tuple]], names: set[str]
) -> tuple[list[tuple], list[tuple]]:
    """The twin's rows with each of *names* written ``#name``, wherever it names the member."""
    pattern = re.compile(rf"(^|[.:])({'|'.join(map(re.escape, names))})$")

    def private(field: object) -> object:
        return pattern.sub(r"\1#\2", field) if isinstance(field, str) else field

    node_rows, edge_rows = rows
    return (
        sorted(tuple(private(field) for field in row) for row in node_rows),
        sorted(tuple(private(field) for field in row) for row in edge_rows),
    )


# Each case is written once with `{p}` before each private name: `#` gives the case, nothing its
# twin. The second value lists the names the case makes private.
TWIN_CASES = {
    "method.ts": ("""\
        class Store {
          {p}load(id: string): Promise<Item> {
            return fetchIt(id);
          }
        }
        """, {"load"}),
    "method.js": ("""\
        class Store {
          {p}load(id) {
            return fetchIt(id);
          }
        }
        """, {"load"}),
    "static_method.ts": ("""\
        class Store {
          static {p}make() {
            return build();
          }
        }
        """, {"make"}),
    "async_method.ts": ("""\
        class Store {
          async {p}load() {
            await fetchIt();
          }
        }
        """, {"load"}),
    "generator_method.js": ("""\
        class Store {
          *{p}steps() {
            yield step();
          }
        }
        """, {"steps"}),
    "getter_and_setter.ts": ("""\
        class Store {
          get {p}size() {
            return count();
          }
          set {p}size(value: number) {
            put(value);
          }
        }
        """, {"size"}),
    "called_by_a_public_method.ts": ("""\
        class Store {
          {p}load() {
            return fetchIt();
          }
          save() {
            return this.{p}load();
          }
        }
        """, {"load"}),
    "two_private_methods_calling_each_other.js": ("""\
        class Store {
          {p}first() {
            return this.{p}second();
          }
          {p}second() {
            return fetchIt();
          }
        }
        """, {"first", "second"}),
    "field_arrow.ts": ("""\
        class Store {
          {p}cache = (key: string) => read(key);
        }
        """, {"cache"}),
    "field_function.ts": ("""\
        class Store {
          {p}cache = function (key) {
            return read(key);
          };
        }
        """, {"cache"}),
    "typed_field_arrow.ts": ("""\
        class Store {
          {p}onLoad: EventListener = (event) => {
            handle(event);
          };
        }
        """, {"onLoad"}),
    # The Function spans the field, from its name, not only the function on the next line.
    "field_function_on_the_next_line.ts": ("""\
        class Store {
          {p}cache =
            (key: string) => read(key);
        }
        """, {"cache"}),
    "private_class_inside_a_private_method.ts": ("""\
        class Outer {
          {p}build() {
            prepare();
            return class Inner {
              {p}load() {
                return fetchIt();
              }
            };
          }
        }
        """, {"build", "load"}),
    # crg stores no class field arrow in a .js file, private or not.
    "field_arrow.js": ("""\
        class Store {
          {p}cache = (key) => read(key);
        }
        """, {"cache"}),
    "two_on_one_line.js": ("""\
        class Store { {p}a() { fetchIt(); } {p}b() { fetchIt(); } }
        """, {"a", "b"}),
    "with_a_callback_inside.ts": ("""\
        class Store {
          {p}loadAll(ids: string[]) {
            return ids.map((id) => fetchIt(id));
          }
        }
        """, {"loadAll"}),
    "with_a_named_function_inside.js": ("""\
        class Store {
          {p}load() {
            const send = () => fetchIt();
            return send();
          }
        }
        """, {"load"}),
    "calls_a_file_function.ts": ("""\
        function validate(x: number) {}
        class Store {
          {p}check(x: number) {
            validate(x);
          }
        }
        """, {"check"}),
    "passes_a_file_function.js": ("""\
        function handler() {}
        class Store {
          {p}wire() {
            run(handler);
          }
        }
        """, {"wire"}),
    "uses_a_file_type.ts": ("""\
        class Job {}
        class Store {
          {p}take(job: Job) {
            return run(job);
          }
        }
        """, {"take"}),
    "renders_jsx.tsx": ("""\
        class Page {
          {p}renderRow(item: Item) {
            return <Row item={item} />;
          }
        }
        """, {"renderRow"}),
    "documented.ts": ("""\
        class Store {
          /** Loads one item. */
          {p}load() {
            return fetchIt();
          }
        }
        """, {"load"}),
    "class_inside_a_function.js": ("""\
        function makeStore() {
          return class Store {
            {p}load() {
              return fetchIt();
            }
          };
        }
        """, {"load"}),
    "exported_class.ts": ("""\
        export class Store {
          {p}load() {
            return fetchIt();
          }
        }
        """, {"load"}),
    "nested_class.ts": ("""\
        class Outer {
          make() {
            class Inner {
              {p}load() {
                return fetchIt();
              }
            }
          }
        }
        """, {"load"}),
    "class_expression.js": ("""\
        const Store = class {
          {p}load() {
            return fetchIt();
          }
        };
        """, {"load"}),
    # crg's twin `test_load` is a Test, judged by its name; the `#` does not change that.
    "test_named.ts": ("""\
        class Suite {
          {p}test_load() {
            fetchIt();
          }
        }
        """, {"test_load"}),
    # The object-property rule must see the member as crg's twin node, so this rule runs first.
    "object_of_functions_in_a_private_method.ts": ("""\
        class FetchInit {}
        class Channel {
          {p}create() {
            return {
              fetch: (init: FetchInit) => send(init),
            };
          }
        }
        """, {"create"}),
    "use_callback_in_a_private_method.tsx": ("""\
        class Item {}
        class Panel {
          {p}hook() {
            const save = useCallback((item: Item) => persist(item), []);
            return save;
          }
        }
        """, {"hook"}),
    # crg's own TESTED_BY edges for a test beside the member stay, once each.
    "beside_a_test_method.ts": ("""\
        class Suite {
          test_save() {
            save();
          }
          {p}load() {
            return fetchIt();
          }
        }
        """, {"load"}),
    "class_in_a_test_block.test.ts": ("""\
        it('loads', () => {
          class Fake {
            {p}load() {
              return fetchIt();
            }
          }
        });
        """, {"load"}),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_private_member_gives_the_graph_of_its_public_twin(tmp_path, name):
    case, private_names = TWIN_CASES[name]

    private_graph = graph_rows(tmp_path / "private", name, case.replace("{p}", "#"))
    public_graph = graph_rows(tmp_path / "public", name, case.replace("{p}", ""))

    assert private_graph == made_private(public_graph, private_names)


def test_private_method_is_a_function_that_owns_its_calls(tmp_path):
    nodes, edges = parse(tmp_path, "store.ts", TWIN_CASES["called_by_a_public_method.ts"][0]
                         .replace("{p}", "#"))

    functions = sorted((n.name, n.parent_name, n.line_start) for n in nodes if n.kind == "Function")
    calls = sorted(
        (e.source.rsplit("::", 1)[-1], e.target.rsplit("::", 1)[-1]) for e in edges
        if e.kind == "CALLS"
    )
    assert functions == [("#load", "Store", 2), ("save", "Store", 5)]
    assert calls == [("Store.#load", "fetchIt"), ("Store.save", "Store.#load")]


def graphs_with_and_without_the_rule(tmp_path, monkeypatch, name, source):
    """The rows of *source* with every rule on, then with every rule but this one."""
    with_rule = graph_rows(tmp_path / "with_rule", name, source)
    monkeypatch.setattr(
        javascript,
        "RULES",
        tuple(rule for rule in javascript.RULES if rule is not add_private_class_members),
    )
    return with_rule, graph_rows(tmp_path / "without_rule", name, source)


# Shapes the rule must leave exactly as crg makes them: classes with no private member.
UNCHANGED_CASES = {
    # A `#` that names nothing: in a comment, a string and a regex.
    "hash_signs_only.ts": (
        "// #1: the store\nclass Store {\n  tag = '#main';\n  load() {\n"
        "    return /#\\d+/.test(fetchIt());\n  }\n}\n"
    ),
    "public_method.ts": "class Store {\n  load() {\n    return fetchIt();\n  }\n}\n",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES))
def test_shapes_that_are_not_private_functions_are_unchanged(tmp_path, monkeypatch, name):
    with_rule, without_rule = graphs_with_and_without_the_rule(
        tmp_path, monkeypatch, name, UNCHANGED_CASES[name]
    )

    assert with_rule == without_rule


# Private members that are not functions, and private names that are only used.
FALSE_POSITIVE_CASES = {
    "private_value_field.ts": "class Store {\n  #count = 0;\n}\n",
    "private_field_holding_a_call.ts": "class Store {\n  #items = load(() => fetchIt());\n}\n",
    "private_field_without_a_value.ts": "class Store {\n  #items: Item[];\n}\n",
    "private_access_only.js": (
        "class Store {\n  load() {\n    return this.#items.map(fetchIt);\n  }\n}\n"
    ),
    "brand_check.js": "class Store {\n  static is(x) {\n    return #items in x;\n  }\n}\n",
}


@pytest.mark.parametrize("name", sorted(FALSE_POSITIVE_CASES))
def test_private_members_that_are_not_functions_are_unchanged(tmp_path, monkeypatch, name):
    with_rule, without_rule = graphs_with_and_without_the_rule(
        tmp_path, monkeypatch, name, FALSE_POSITIVE_CASES[name]
    )

    assert with_rule == without_rule


def test_nodes_and_edges_the_rule_changes_name_the_rule(tmp_path):
    nodes, edges = parse(tmp_path, "store.ts", TWIN_CASES["method.ts"][0].replace("{p}", "#"))

    tagged_nodes = [n.name for n in nodes if n.extra.get("fork_rule") == RULE_NAME]
    tagged_edges = sorted(
        (e.kind, e.source.rsplit("::", 1)[-1], e.target.rsplit("::", 1)[-1])
        for e in edges
        if e.extra.get("fork_rule") == RULE_NAME
    )
    assert tagged_nodes == ["#load"]
    assert tagged_edges == [
        ("CALLS", "Store.#load", "fetchIt"),
        ("CONTAINS", "Store", "Store.#load"),
    ]
