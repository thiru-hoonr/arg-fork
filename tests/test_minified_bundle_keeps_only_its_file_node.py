"""A minified bundle keeps only its File node: no functions, classes or edges from inside it.

Origin: fork rule ``minified-bundles`` (crg-fork, branch ``fork/rules``). crg skips a bundle saved
as ``*.min.js`` before parsing it (``DEFAULT_IGNORE_PATTERNS``), but parses the same bytes saved as
``.cjs`` or ``index.mjs`` and fills the graph with the bundle's internals. The twin is the
``.min.js`` copy, which gives nothing; the rule keeps the File node because crg stores the file's
hash on it.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from code_review_graph.graph import GraphStore
from code_review_graph.incremental import full_build
from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript.minified_bundles import drop_minified_bundle_contents

RULE_NAME = "minified-bundles"
# The reason the run report gives for a file whose contents a rule left out of the graph.
SKIPPED_REASON = "minified_bundle"
FUNCTIONS_THAT_MAKE_A_BUNDLE = 100


def minified_line(function_count: int) -> str:
    """One line of *function_count* named functions, each calling the next, as a minifier writes."""
    functions = ",".join(f"f{i}=function(){{return f{i + 1}()}}" for i in range(function_count))
    return f"var {functions};"


def bundle(function_count: int = FUNCTIONS_THAT_MAKE_A_BUNDLE) -> str:
    """A small bundle: an import, a class, an object of functions, then the minified line.

    The object of functions is there because another fork rule (object-property-functions) adds
    Functions for it from the source, after crg's parse.
    """
    return (
        'import x from "x";\n'
        "class Store { save() { return x(); } }\n"
        "var api={load:function(){return x()},save:()=>x()};\n"
        f"{minified_line(function_count)}\n"
    )


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    directory.mkdir(exist_ok=True)
    path = directory / name
    path.write_text(source)
    return CodeParser(directory).parse_file(path)


def graph_rows(directory: Path, name: str, source: str) -> tuple[list[tuple], list[tuple]]:
    nodes, edges = parse(directory, name, source)
    root = f"{directory.as_posix()}/"
    node_rows = sorted(
        (n.kind, n.name.replace(root, ""), n.line_start, n.line_end, n.is_test) for n in nodes
    )
    edge_rows = sorted(
        (e.kind, e.source.replace(root, ""), e.target.replace(root, ""), e.line) for e in edges
    )
    return node_rows, edge_rows


def stored_rows(repo: Path, name: str) -> tuple[list[tuple], list[tuple]]:
    """The nodes and edges a full build stores for one file of *repo*."""
    graph_db = repo / ".code-review-graph" / "graph.db"
    graph_db.parent.mkdir(exist_ok=True)
    with GraphStore(graph_db) as store:
        full_build(repo, store)
    path = (repo / name).as_posix()
    with closing(sqlite3.connect(graph_db)) as graph:
        nodes = graph.execute(
            "SELECT kind, line_start, line_end FROM nodes WHERE file_path = ? ORDER BY 1, 2",
            (path,),
        ).fetchall()
        edges = graph.execute(
            "SELECT kind, target_qualified FROM edges WHERE file_path = ? ORDER BY 1, 2", (path,)
        ).fetchall()
    return nodes, edges


# --- positive: the bundle gives the graph of its .min.js twin, plus its File node --------------


@pytest.mark.parametrize("name", ["vendor.js", "yarn.cjs", "index.mjs", "bundle.ts"])
def test_a_bundle_stores_only_its_file_node_as_its_min_js_twin_stores_nothing(tmp_path, name):
    (tmp_path / name).write_text(bundle())
    (tmp_path / "vendor.min.js").write_text(bundle())

    assert stored_rows(tmp_path, "vendor.min.js") == ([], [])
    assert stored_rows(tmp_path, name) == ([("File", 1, 5)], [])


def test_a_bundle_parses_to_its_file_node_alone(tmp_path):
    nodes, edges = graph_rows(tmp_path, "vendor.js", bundle())

    assert nodes == [("File", "vendor.js", 1, 5, False)]
    assert edges == []


def test_a_bundle_in_a_test_folder_keeps_the_file_node_crg_marks_as_test(tmp_path):
    path = tmp_path / "test" / "vendor.js"
    path.parent.mkdir()
    path.write_text(bundle())

    nodes, _ = CodeParser(tmp_path).parse_file(path)

    assert [(node.kind, node.is_test) for node in nodes] == [("File", True)]


# --- unchanged: rules on equals rules off for files that are not bundles ------------------------

UNCHANGED_CASES = {
    "one_function_short_of_a_bundle.js": bundle(FUNCTIONS_THAT_MAKE_A_BUNDLE - 1),
    "the_same_functions_one_per_line.js": minified_line(FUNCTIONS_THAT_MAKE_A_BUNDLE).replace(
        ",f", ",\nf"
    ),
    "ordinary_source.ts": (
        'import x from "x";\n'
        "export class Store {\n  save() {\n    return x();\n  }\n}\n"
        "export const load = (id: string) => x(id);\n"
    ),
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES))
def test_files_that_are_not_bundles_are_unchanged(tmp_path, monkeypatch, name):
    source = UNCHANGED_CASES[name]

    with_rule = graph_rows(tmp_path / "with_rule", name, source)
    monkeypatch.setattr(
        javascript,
        "RULES",
        tuple(rule for rule in javascript.RULES if rule is not drop_minified_bundle_contents),
    )
    without_rule = graph_rows(tmp_path / "without_rule", name, source)

    assert with_rule == without_rule
    assert any(kind == "Function" for kind, *_ in with_rule[0])


# --- false positive: long lines that are not minified code --------------------------------------

FALSE_POSITIVE_CASES = {
    # A locale table: one line of strings, as twenty's `locales/generated/*.ts` are.
    "locale_table.ts": (
        "export const messages = {"
        + ",".join(f'"key{i}": "a translated sentence number {i}"' for i in range(500))
        + "};\nexport function t(key: string) { return messages[key]; }\n"
    ),
    # Function text inside a string is not a function: the rule counts syntax, not text.
    "functions_in_a_string.js": (
        f"const source = {minified_line(FUNCTIONS_THAT_MAKE_A_BUNDLE)!r};\n"
        "function run() { return eval(source); }\n"
    ),
    # An SVG path: a long line inside JSX, as twenty's and ghost's icon components are.
    "icon.tsx": (
        "export const Icon = () => (\n"
        f'  <svg><path d="{"M0 0L1 1" * 400}" /></svg>\n'
        ");\n"
    ),
}


@pytest.mark.parametrize("name", sorted(FALSE_POSITIVE_CASES))
def test_long_lines_that_are_not_minified_code_are_unchanged(tmp_path, monkeypatch, name):
    source = FALSE_POSITIVE_CASES[name]

    with_rule = graph_rows(tmp_path / "with_rule", name, source)
    monkeypatch.setattr(
        javascript,
        "RULES",
        tuple(rule for rule in javascript.RULES if rule is not drop_minified_bundle_contents),
    )
    without_rule = graph_rows(tmp_path / "without_rule", name, source)

    assert with_rule == without_rule
    assert any(kind == "Function" for kind, *_ in with_rule[0])


# --- tag: the File node the rule keeps names the rule -------------------------------------------


def test_the_file_node_of_a_bundle_names_the_rule(tmp_path):
    nodes, _ = parse(tmp_path, "vendor.js", bundle())

    assert [(node.kind, node.extra.get("fork_rule")) for node in nodes] == [("File", RULE_NAME)]


def test_the_file_node_of_ordinary_source_is_not_tagged(tmp_path):
    nodes, _ = parse(tmp_path, "store.js", "function save() { return 1; }\n")

    assert all("fork_rule" not in node.extra for node in nodes)


# --- skipped reason: the run report counts a bundle as skipped, like a .min.js -------------------


def test_the_file_node_of_a_bundle_says_why_its_contents_were_skipped(tmp_path):
    nodes, _ = parse(tmp_path, "vendor.js", bundle())

    assert [(node.kind, node.extra.get("skipped_reason")) for node in nodes] == [
        ("File", SKIPPED_REASON)
    ]


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES))
def test_the_file_node_of_a_file_that_is_not_a_bundle_gives_no_skipped_reason(tmp_path, name):
    nodes, _ = parse(tmp_path, name, UNCHANGED_CASES[name])

    assert all("skipped_reason" not in node.extra for node in nodes)
