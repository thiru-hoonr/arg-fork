"""A function passed to ``useCallback`` is a Function named after the variable that holds it.

Origin: fork rule ``use-callback-functions`` (crg-fork, branch ``fork/rules``). crg stores
``const save = memo(() => …, deps)`` as a Function ``save`` that owns the calls in its body, but
gives ``const save = useCallback(() => …, deps)`` no node and hands its calls to the enclosing
function. ``useCallback`` returns the function it is given, as ``memo`` returns a component, so
the twin of every case here is the same source with ``memo`` in place of ``useCallback``.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript.use_callback import add_use_callback_functions

RULE_NAME = "use-callback-functions"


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


def calling_use_callback(rows: tuple[list[tuple], list[tuple]]) -> tuple[list[tuple], list[tuple]]:
    """The twin's rows with its call to ``memo`` written as the call to ``useCallback``."""
    node_rows, edge_rows = rows
    renamed = sorted(
        tuple("useCallback" if field == "memo" else field for field in row) for row in edge_rows
    )
    return node_rows, renamed


# Each case is written once with `{wrapper}`: `useCallback` gives the case, `memo` its twin.
TWIN_CASES = {
    "arrow.tsx": """\
        function Form() {
          const save = {wrapper}((x) => {
            api.post(x);
          }, [api]);
          return save;
        }
        """,
    "async_arrow.tsx": """\
        function Form() {
          const save = {wrapper}(async (x) => {
            await api.post(x);
          }, [api]);
        }
        """,
    "expression_body.tsx": """\
        function Form() {
          const save = {wrapper}((x) => api.post(x), [api]);
        }
        """,
    "function_expression.tsx": """\
        function Form() {
          const save = {wrapper}(function (x) {
            api.post(x);
          }, [api]);
        }
        """,
    "named_function_expression.tsx": """\
        function Form() {
          const save = {wrapper}(function persist(x) {
            api.post(x);
          }, [api]);
        }
        """,
    "react_namespace.tsx": """\
        function Form() {
          const save = React.{wrapper}((x) => {
            api.post(x);
          }, [api]);
        }
        """,
    "type_arguments.tsx": """\
        function Form() {
          const save = {wrapper}<Handler>((x) => {
            api.post(x);
          }, [api]);
        }
        """,
    "typed_variable.tsx": """\
        function Form() {
          const save: Handler = {wrapper}((x: Item): void => {
            api.post(x);
          }, [api]);
        }
        """,
    "no_dependencies.tsx": """\
        function Form() {
          const save = {wrapper}(() => api.post());
        }
        """,
    "dependencies_on_their_own_lines.tsx": """\
        function Form() {
          const save = {wrapper}(
            (x) => {
              api.post(x);
            },
            [api, x],
          );
        }
        """,
    # The arguments start their own line, so the comment's column, which names its Comment node,
    # is the same after `useCallback(` and after `memo(`.
    "comment_before_the_function.tsx": """\
        function Form() {
          const save = {wrapper}(
            /* stable */ (x) => api.post(x),
            [api],
          );
        }
        """,
    "two_in_one_declaration.tsx": """\
        function Form() {
          const save = {wrapper}(() => api.post(), []), load = {wrapper}(() => api.get(), []);
        }
        """,
    "next_to_a_plain_call.tsx": """\
        function Form() {
          const save = {wrapper}(() => api.post(), []), token = nextToken();
        }
        """,
    "two_in_one_function.tsx": """\
        function Form() {
          const save = {wrapper}(() => api.post(), [api]);
          const load = {wrapper}(() => api.get(), [api]);
        }
        """,
    "the_same_call_outside_and_inside.tsx": """\
        function Form() {
          track();
          const save = {wrapper}(() => {
            track();
          }, []);
        }
        """,
    "a_callback_inside.tsx": """\
        function Form() {
          const saveAll = {wrapper}(() => items.map((item) => api.post(item)), [items]);
        }
        """,
    "a_named_function_inside.tsx": """\
        function Form() {
          const save = {wrapper}(() => {
            const send = () => api.post();
            send();
          }, []);
        }
        """,
    "a_use_callback_inside.tsx": """\
        function Form() {
          const save = {wrapper}(() => {
            const retry = {wrapper}(() => api.post(), []);
            retry();
          }, []);
        }
        """,
    # crg takes the function and one more argument at most; with a third, neither is stored.
    "three_arguments.tsx": """\
        function Form() {
          const save = {wrapper}(() => api.post(), [api], extra);
        }
        """,
    # crg names a wrapped function only after a plain variable name.
    "destructured.tsx": """\
        function Form() {
          const { run } = {wrapper}(() => api.post(), []);
        }
        """,
    "calls_a_file_function.tsx": """\
        function validate(x) {}
        function Form() {
          const save = {wrapper}((x) => validate(x), []);
        }
        """,
    # crg makes a REFERENCES edge for a file function passed by name, or a file type used.
    "passes_a_file_function.tsx": """\
        function handler() {}
        function Form() {
          const save = {wrapper}(() => run(handler), []);
        }
        """,
    "passes_a_file_function_by_shorthand.tsx": """\
        function handler() {}
        function Form() {
          const save = {wrapper}(() => run({ handler }), []);
        }
        """,
    "uses_a_file_type.tsx": """\
        class Job {}
        function Form() {
          const save = {wrapper}((job: Job) => run(job), []);
        }
        """,
    "called_and_passed_in_the_component.tsx": """\
        function Form() {
          const save = {wrapper}(() => api.post(), []);
          useEffect(() => save(), [save]);
          return <Button onClick={save} />;
        }
        """,
    "in_a_custom_hook.ts": """\
        export function useSave(api: Api) {
          const save = {wrapper}(() => api.post(), [api]);
          return { save };
        }
        """,
    "in_an_arrow_component.tsx": """\
        export const Form = () => {
          const save = {wrapper}(() => api.post(), []);
          return <Button onClick={save} />;
        };
        """,
    "in_a_class_field_component.tsx": """\
        class Page {
          render = () => {
            const save = {wrapper}(() => api.post(), []);
          };
        }
        """,
    "at_file_level.ts": """\
        export const save = {wrapper}(() => api.post(), []);
        """,
    "test_named.tsx": """\
        function Form() {
          const test_save = {wrapper}(() => api.post(), []);
        }
        """,
    # crg keeps a wrapped function in a test's body as the test's fixture: no node of its own.
    "inside_a_test_block.test.tsx": """\
        it('saves', () => {
          const save = {wrapper}(() => api.post(), []);
          save();
        });
        """,
    "inside_a_function_in_a_test_file.test.tsx": """\
        function Harness() {
          const save = {wrapper}(() => api.post(), []);
        }
        it('saves', () => {
          render(<Harness />);
        });
        """,
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_use_callback_gives_the_same_graph_as_its_memo_twin(tmp_path, name):
    case = TWIN_CASES[name]

    use_callback_graph = graph_rows(
        tmp_path / "use_callback", name, case.replace("{wrapper}", "useCallback")
    )
    memo_graph = graph_rows(tmp_path / "memo", name, case.replace("{wrapper}", "memo"))

    assert use_callback_graph == calling_use_callback(memo_graph)


def test_use_callback_function_owns_the_calls_in_its_body(tmp_path):
    nodes, edges = parse(tmp_path, "form.tsx", TWIN_CASES["arrow.tsx"].replace(
        "{wrapper}", "useCallback"
    ))

    functions = sorted((n.name, n.line_start, n.line_end) for n in nodes if n.kind == "Function")
    calls = sorted(
        (e.source.rsplit("::", 1)[-1], e.target, e.line) for e in edges if e.kind == "CALLS"
    )
    assert functions == [("Form", 1, 6), ("save", 2, 4)]
    assert calls == [("Form", "useCallback", 2), ("save", "post", 3)]


def graphs_with_and_without_the_rule(tmp_path, monkeypatch, name, source):
    """The rows of *source* with every rule on, then with every rule but this one."""
    with_rule = graph_rows(tmp_path / "with_rule", name, source)
    monkeypatch.setattr(
        javascript,
        "RULES",
        tuple(rule for rule in javascript.RULES if rule is not add_use_callback_functions),
    )
    return with_rule, graph_rows(tmp_path / "without_rule", name, source)


# Shapes the rule must leave exactly as crg makes them: other hooks, or functions crg stores.
UNCHANGED_CASES = {
    "other_hooks.tsx": """\
        function Form() {
          useEffect(() => api.post(), []);
          const ref = useRef(() => api.get());
        }
        """,
    # Already stored by crg; the rule must not add a second one.
    "plain_arrow.tsx": """\
        function Form() {
          const save = () => api.post();
        }
        """,
    "memo.tsx": """\
        const Card = memo(() => <div />);
        """,
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES))
def test_shapes_that_are_not_use_callback_functions_are_unchanged(tmp_path, monkeypatch, name):
    with_rule, without_rule = graphs_with_and_without_the_rule(
        tmp_path, monkeypatch, name, UNCHANGED_CASES[name]
    )

    assert with_rule == without_rule


# Look like `const name = useCallback(fn)`, but crg does not unwrap their `memo` twin.
FALSE_POSITIVE_CASES = {
    # `useMemo` stores what the function returns, not the function.
    "use_memo.tsx": """\
        function Form() {
          const total = useMemo(() => sum(items), [items]);
        }
        """,
    # The argument is a call that makes a function, not a function written in place.
    "argument_is_a_call.tsx": """\
        function Form() {
          const save = useCallback(debounce(() => api.post(), 300), []);
        }
        """,
    "argument_is_a_name.tsx": """\
        function Form() {
          const save = useCallback(persist, []);
        }
        """,
    # A method that shares the hook's name, on an object other than React.
    "method_of_another_object.tsx": """\
        function Form() {
          const save = utils.useCallback(() => api.post(), []);
        }
        """,
    # A generator returns an iterator: crg does not store `memo(function* () {})` either.
    "generator.tsx": """\
        function Form() {
          const steps = useCallback(function* () { yield api.post(); }, []);
        }
        """,
    # crg names a wrapped function only after a declared variable: not after these.
    "assigned_to_an_existing_variable.tsx": """\
        function Form() {
          let save;
          save = useCallback(() => api.post(), []);
        }
        """,
    "object_property.tsx": """\
        function Form() {
          const handlers = { onSave: useCallback(() => api.post(), []) };
        }
        """,
    "returned.ts": """\
        function useSave() {
          return useCallback(() => api.post(), []);
        }
        """,
}


@pytest.mark.parametrize("name", sorted(FALSE_POSITIVE_CASES))
def test_look_alikes_of_use_callback_functions_are_unchanged(tmp_path, monkeypatch, name):
    with_rule, without_rule = graphs_with_and_without_the_rule(
        tmp_path, monkeypatch, name, FALSE_POSITIVE_CASES[name]
    )

    assert with_rule == without_rule


def test_nodes_and_edges_the_rule_changes_name_the_rule(tmp_path):
    nodes, edges = parse(tmp_path, "form.tsx", TWIN_CASES["arrow.tsx"].replace(
        "{wrapper}", "useCallback"
    ))

    tagged_nodes = [n.name for n in nodes if n.extra.get("fork_rule") == RULE_NAME]
    tagged_edges = sorted(
        (e.kind, Path(e.source.rsplit("::", 1)[-1]).name, e.target.rsplit("::", 1)[-1])
        for e in edges
        if e.extra.get("fork_rule") == RULE_NAME
    )
    assert tagged_nodes == ["save"]
    assert tagged_edges == [("CALLS", "save", "post"), ("CONTAINS", "form.tsx", "save")]


def test_a_call_the_new_function_now_resolves_names_the_rule(tmp_path):
    source = TWIN_CASES["called_and_passed_in_the_component.tsx"].replace(
        "{wrapper}", "useCallback"
    )

    _, edges = parse(tmp_path, "form.tsx", source)

    calls_to_save = [
        (e.target, e.extra.get("fork_rule"))
        for e in edges
        if e.kind == "CALLS" and e.target.endswith("save")
    ]
    assert calls_to_save == [(f"{tmp_path.as_posix()}/form.tsx::save", RULE_NAME)]
