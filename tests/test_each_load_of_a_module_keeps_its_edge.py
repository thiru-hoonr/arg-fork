"""Each ``require('./m')`` and ``import('./m')`` of a module keeps its own IMPORTS_FROM edge.

Origin: fork rule ``repeated-module-loads`` (crg-fork, finding SYN-F-596). crg keeps one edge per
module for ``require`` and ``import()`` calls: a second load of a module the file already loads
adds nothing, and a stronger one moves the first edge to its own line, so an ``import type`` on
line 1 loses its edge to a ``require`` on line 2. Two ``import`` statements of one module keep two
edges. The twin of each load is the file with that load alone, every other load of the same module
written as ``require(0)`` or left out, with the rule switched off: crg's edge for that load alone
is the edge the load must keep.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from code_review_graph.parser import CodeParser, EdgeInfo, NodeInfo
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript import repeated_loads
from code_review_graph.rules.javascript.repeated_loads import add_repeated_module_loads

RULE_NAME = "repeated-module-loads"

# The modules every case loads.
REPO_FILES = {"src/m.js": "export const a = 1;\n", "src/n.js": "export const b = 1;\n"}


def parse(directory: Path, name: str, source: str) -> tuple[list[NodeInfo], list[EdgeInfo]]:
    for relative, text in REPO_FILES.items():
        (directory / relative).parent.mkdir(parents=True, exist_ok=True)
        (directory / relative).write_text(text)
    path = directory / "src" / name
    path.write_text(source)
    return CodeParser(directory).parse_file(path)


def edge_rows(directory: Path, name: str, source: str) -> list[tuple]:
    _, edges = parse(directory, name, source)
    root = f"{directory.as_posix()}/"
    return sorted(
        (
            e.kind, e.source.replace(root, ""), e.target.replace(root, ""), e.line,
            repr(sorted((k, v) for k, v in e.extra.items() if k != "fork_rule")),
        )
        for e in edges
    )


def node_rows(directory: Path, name: str, source: str) -> list[tuple]:
    nodes, _ = parse(directory, name, source)
    root = f"{directory.as_posix()}/"
    return sorted(
        (n.kind, n.name.replace(root, ""), n.line_start, n.line_end, n.parent_name, n.is_test)
        for n in nodes
    )


def imports(rows: list[tuple]) -> list[tuple]:
    return [row for row in rows if row[0] == "IMPORTS_FROM"]


def others(rows: list[tuple]) -> list[tuple]:
    return [row for row in rows if row[0] != "IMPORTS_FROM"]


def without_this_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """Switch this rule off and leave the fork's other rules on."""
    rules = tuple(rule for rule in javascript.RULES if rule is not add_repeated_module_loads)
    monkeypatch.setattr(javascript, "RULES", rules)


# Each case: the file, then one twin per load of the repeated module, with that load alone.
TWIN_CASES = {
    "require_twice.js": (
        "const x = require('./m');\nconst y = require('./m');\n",
        [
            "const x = require('./m');\nconst y = require(0);\n",
            "const x = require(0);\nconst y = require('./m');\n",
        ],
    ),
    "require_at_load_then_in_a_function.js": (
        "const x = require('./m');\nfunction f() {\n  return require('./m');\n}\n",
        [
            "const x = require('./m');\nfunction f() {\n  return require(0);\n}\n",
            "const x = require(0);\nfunction f() {\n  return require('./m');\n}\n",
        ],
    ),
    # A load that runs beats a deferred one: crg moves the edge from line 2 to line 4.
    "require_in_a_function_then_at_load.js": (
        "function f() {\n  return require('./m');\n}\nconst x = require('./m');\n",
        [
            "function f() {\n  return require('./m');\n}\nconst x = require(0);\n",
            "function f() {\n  return require(0);\n}\nconst x = require('./m');\n",
        ],
    ),
    "dynamic_import_twice.ts": (
        "export async function f() {\n  await import('./m');\n  await import('./m');\n}\n",
        [
            "export async function f() {\n  await import('./m');\n  await import(0);\n}\n",
            "export async function f() {\n  await import(0);\n  await import('./m');\n}\n",
        ],
    ),
    # crg moves the type-only import's edge from line 1 to the require on line 2.
    "type_import_then_require.ts": (
        "import type { a } from './m';\nconst y = require('./m');\n",
        ["import type { a } from './m';\nconst y = require(0);\n", "\nconst y = require('./m');\n"],
    ),
    "value_import_then_require.ts": (
        "import { a } from './m';\nconst y = require('./m');\n",
        ["import { a } from './m';\nconst y = require(0);\n", "\nconst y = require('./m');\n"],
    ),
    "type_import_then_dynamic_import.ts": (
        "import type { a } from './m';\nexport const f = () => import('./m');\n",
        [
            "import type { a } from './m';\nexport const f = () => import(0);\n",
            "\nexport const f = () => import('./m');\n",
        ],
    ),
    # A blanked statement keeps its line breaks, so every later line keeps its number.
    "multi_line_type_import_then_require.ts": (
        "import type {\n  a,\n} from './m';\nconst y = require('./m');\n",
        [
            "import type {\n  a,\n} from './m';\nconst y = require(0);\n",
            "\n\n\nconst y = require('./m');\n",
        ],
    ),
    # Two specifiers that resolve to one file are one module.
    "two_spellings.js": (
        "const x = require('./m');\nconst y = require('./m.js');\n",
        [
            "const x = require('./m');\nconst y = require(0);\n",
            "const x = require(0);\nconst y = require('./m.js');\n",
        ],
    ),
    "unresolved_package_twice.js": (
        "const x = require('lodash');\nconst y = require('lodash');\n",
        [
            "const x = require('lodash');\nconst y = require(0);\n",
            "const x = require(0);\nconst y = require('lodash');\n",
        ],
    ),
    "three_loads.js": (
        "const x = require('./m');\nconst y = require('./m');\nconst z = require('./m');\n",
        [
            "const x = require('./m');\nconst y = require(0);\nconst z = require(0);\n",
            "const x = require(0);\nconst y = require('./m');\nconst z = require(0);\n",
            "const x = require(0);\nconst y = require(0);\nconst z = require('./m');\n",
        ],
    ),
    # Only the repeated module gains edges; `./n` keeps crg's one edge.
    "beside_another_module.js": (
        "const n = require('./n');\nconst x = require('./m');\nconst y = require('./m');\n",
        [
            "const n = require('./n');\nconst x = require('./m');\nconst y = require(0);\n",
            "const n = require('./n');\nconst x = require(0);\nconst y = require('./m');\n",
        ],
    ),
    "template_specifier.js": (
        "const x = require(`./m`);\nconst y = require('./m');\n",
        [
            "const x = require(`./m`);\nconst y = require(0);\n",
            "const x = require(0);\nconst y = require('./m');\n",
        ],
    ),
    "in_a_test.test.ts": (
        "it('loads', async () => {\n  await import('./m');\n  await import('./m');\n});\n",
        [
            "it('loads', async () => {\n  await import('./m');\n  await import(0);\n});\n",
            "it('loads', async () => {\n  await import(0);\n  await import('./m');\n});\n",
        ],
    ),
}


@pytest.mark.parametrize("name", sorted(TWIN_CASES))
def test_each_load_gets_the_edge_crg_gives_it_alone(tmp_path, monkeypatch, name):
    source, alone = TWIN_CASES[name]

    with_rule = edge_rows(tmp_path / "with_rule", name, source)
    without_this_rule(monkeypatch)
    twins = [edge_rows(tmp_path / f"twin{i}", name, twin) for i, twin in enumerate(alone)]
    expected_imports = sorted({row for rows in twins for row in imports(rows)})
    without_rule = edge_rows(tmp_path / "without_rule", name, source)

    assert imports(with_rule) == expected_imports
    assert others(with_rule) == others(without_rule)


def test_the_rule_adds_no_node(tmp_path, monkeypatch):
    source = "const x = require('./m');\nconst y = require('./m');\n"

    with_rule = node_rows(tmp_path / "with_rule", "a.js", source)
    without_this_rule(monkeypatch)
    without_rule = node_rows(tmp_path / "without_rule", "a.js", source)

    assert with_rule == without_rule


# Shapes the rule must leave exactly as crg makes them.
UNCHANGED_CASES = {
    # crg already keeps one edge per import statement.
    "import_twice.ts": "import { a } from './m';\nimport { a as b } from './m';\n",
    "one_require_each.js": "const x = require('./m');\nconst y = require('./n');\n",
    # crg's store merges edges on one line; a twin per load gives the same single edge there.
    "twice_on_one_line.js": "const x = [require('./m'), require('./m')];\n",
    "no_loads.js": "export const x = 1;\n",
    # Around a parse error the twin can parse to something else; the file is left as crg read it.
    "parse_error.js": "const x = require('./m');\nconst y = require('./m');\nconst z = (;\n",
}

# Shapes that look like a repeated load but are not.
FALSE_POSITIVE_CASES = {
    "computed_require.js": "const x = require('./m');\nconst p = './m';\nconst y = require(p);\n",
    "method_named_require.js": "const x = require('./m');\nconst y = loader.require('./m');\n",
    "in_a_comment.js": "const x = require('./m');\n// const y = require('./m');\n",
    "in_a_string.js": "const x = require('./m');\nconst s = \"require('./m')\";\n",
}


@pytest.mark.parametrize("name", sorted(UNCHANGED_CASES | FALSE_POSITIVE_CASES))
def test_shapes_with_no_repeated_load_are_unchanged(tmp_path, monkeypatch, name):
    source = (UNCHANGED_CASES | FALSE_POSITIVE_CASES)[name]

    with_rule = edge_rows(tmp_path / "with_rule", name, source)
    without_this_rule(monkeypatch)
    without_rule = edge_rows(tmp_path / "without_rule", name, source)

    assert with_rule == without_rule


# Files where crg already gives every load its edge: the rule must not read a twin for them.
NO_TWIN_CASES = {
    "one_require.js": "const x = require('./m');\n",
    "import_type_and_value.ts": "import type { a } from './m';\nimport { a as b } from './m';\n",
}


@pytest.mark.parametrize("name", sorted(NO_TWIN_CASES))
def test_a_file_with_no_merged_load_reads_no_twin(tmp_path, monkeypatch, name):
    twins_read = []
    monkeypatch.setattr(
        repeated_loads, "twin_edges", lambda *args: twins_read.append(args) or []
    )

    parse(tmp_path, name, NO_TWIN_CASES[name])

    assert twins_read == []


def test_edges_the_rule_adds_name_the_rule(tmp_path):
    source = "const n = require('./n');\nconst x = require('./m');\nconst y = require('./m');\n"

    _, edges = parse(tmp_path, "a.js", source)

    tagged = {
        (e.kind, e.line, e.target.replace(f"{tmp_path.as_posix()}/", ""))
        for e in edges
        if e.extra.get("fork_rule") == RULE_NAME
    }
    assert tagged == {("IMPORTS_FROM", 3, "src/m.js")}
