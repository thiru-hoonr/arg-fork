"""A class a barrel imports and exports again binds like a direct import of it.

Origin: fork rule ``reexported-imports`` (crg-fork, finding SYN-F-674 part a, category B1 of
SYN-F-666). A barrel file can pass on a name it imports with a plain export::

    // utils/e2e.ts
    import { MockedApi } from '../mocked-api';
    export { MockedApi };

crg follows ``export * from`` and ``export { X } from``, but not this, so a file that imports
``MockedApi`` from the barrel gets no binding for ``new MockedApi()``, for calls on a variable of
that type, or for a re-exported function.

The twin is the calling file with the name imported from the file the barrel imports it from,
in an import added on the last import line, and taken out of the barrel's import, so no line
moves. The expected call edges are crg's (with the fork's rules) for that twin, written by hand;
``test_the_twin_binds_as_expected`` checks them. The twin's import also gives it an IMPORTS_FROM
edge the file does not have: the file imports the barrel, so only call edges are taken. Each test
runs a full build and crg's post-build resolver passes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from code_review_graph.graph import GraphStore
from code_review_graph.incremental import full_build
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript import reexported_imports
from code_review_graph.rules.javascript._edges import file_path
from code_review_graph.rules.javascript.reexported_imports import bind_reexported_imports

RULE_NAME = "reexported-imports"

LIBRARY = {
    "mocked-api.ts": (
        "export class MockedApi {\n  addComment() {}\n}\nexport function helper() {}\n"
        "export const makeApi = () => new MockedApi();\n"
    ),
    "other.ts": "export class Other {\n  addComment() {}\n}\nexport function helper() {}\n",
    "utils/e2e.ts": (
        "import { MockedApi } from '../mocked-api';\n"
        "import { helper, makeApi } from '../mocked-api';\n"
        "export { MockedApi, helper, makeApi };\nexport { MockedApi as Api };\n"
        "export function initialize() {}\n"
    ),
    "utils/star.ts": "export * from '../mocked-api';\n",
    # Each barrel is read with its own grammar: JSX, or a `<T>x` cast, misleads the other ones.
    "utils/react.tsx": (
        "import { helper } from '../mocked-api';\n"
        "export const El = () => <div>{1}</div>;\nexport { helper };\n"
    ),
    "utils/legacy.js": (
        "import { helper } from '../mocked-api';\n"
        "export const El = () => <div>{1}</div>;\nexport { helper };\n"
    ),
    "utils/cast.ts": (
        "import { helper } from '../mocked-api';\n"
        "const v = <any>globalThis;\nexport { helper };\n"
    ),
    "utils/deep.ts": "import { MockedApi } from './e2e';\nexport { MockedApi };\n",
    "utils/package.ts": "import { Thing } from 'some-package';\nexport { Thing };\n",
    "utils/wrapped.ts": (
        "import { MockedApi } from '../mocked-api';\nconst Wrapped = MockedApi;\n"
        "export { Wrapped };\n"
    ),
}

# Both files are imported, so a call by name alone is ambiguous between them.
OTHER = "import { Other } from './other';\n"


@pytest.fixture(autouse=True)
def parse_in_this_process(monkeypatch: pytest.MonkeyPatch) -> None:
    """Parse in the test's own process: crg parses 8 files or more in worker processes, which
    neither the monkeypatched rule list nor the captured log reaches."""
    monkeypatch.setenv("CRG_SERIAL_PARSE", "1")


class StoredEdge:
    """A call edge as the graph stores it after the build: short ends, tier, and its extra."""

    def __init__(self, row: tuple, repo: Path) -> None:
        kind, source, target, line, tier, extra = row
        self.kind, self.line, self.tier = kind, line, tier
        self.source, self.target = short(source, repo), short(target, repo)
        # Paths in extra (crg's `claimed_endpoint`) are made relative, like the ends.
        self.extra = json.loads((extra or "{}").replace(f"{repo.as_posix()}/", ""))

    def row(self) -> tuple:
        return (self.kind, self.source, self.target, self.line, self.tier)


def short(qualified_name: str, repo: Path) -> str:
    return qualified_name.replace(f"{repo.as_posix()}/", "")


def build(repo: Path, name: str, source: str) -> list[StoredEdge]:
    """The CALLS and TESTED_BY edges of *name* after a full build and crg's resolver passes."""
    for relative, text in {**LIBRARY, name: source}.items():
        (repo / relative).parent.mkdir(parents=True, exist_ok=True)
        (repo / relative).write_text(text)
    graph_dir = repo / ".code-review-graph"
    graph_dir.mkdir(exist_ok=True)
    with GraphStore(graph_dir / "graph.db") as store:
        full_build(repo, store)
        store.resolve_bare_call_targets()
        store.resolve_bare_tested_by_sources()
        store.refresh_target_resolution()
        rows = store._conn.execute(
            "SELECT kind, source_qualified, target_qualified, line, confidence_tier, extra "
            "FROM edges WHERE kind IN ('CALLS', 'TESTED_BY') AND file_path = ? "
            "ORDER BY kind, line, source_qualified, target_qualified",
            ((repo / name).as_posix(),),
        ).fetchall()
    return [StoredEdge(tuple(row), repo) for row in rows]


def rows(edges: list[StoredEdge]) -> list[tuple]:
    return [edge.row() for edge in edges]


def rows_and_extra(edges: list[StoredEdge]) -> list[tuple]:
    return [(edge.row(), sorted(edge.extra.items())) for edge in edges]


def rule_failures(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The warnings the rule runner logged for a rule that raised."""
    return [record.getMessage() for record in caplog.records if "fork rule" in record.getMessage()]


def without_this_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """Switch this rule off and leave the fork's other rules on."""
    others = tuple(rule for rule in javascript.RULES if rule is not bind_reexported_imports)
    monkeypatch.setattr(javascript, "RULES", others)


BODY = "export function f() {\n  const m = new MockedApi();\n  m.addComment();\n}\n"
BOUND = [
    ("CALLS", "a.ts::f", "mocked-api.ts::MockedApi", 4, "EXTRACTED"),
    ("CALLS", "a.ts::f", "mocked-api.ts::MockedApi.addComment", 5, "EXTRACTED"),
]

# Each case: the calling file, its source, its twin, and the call edges it must end with.
CASES = {
    "class": (
        "a.ts",
        "import { MockedApi } from './utils/e2e';\n" + OTHER + BODY,
        "import {  } from './utils/e2e';\nimport { Other } from './other';"
        " import { MockedApi } from './mocked-api';\n" + BODY,
        BOUND,
    ),
    "function": (
        "a.ts",
        "import { helper } from './utils/e2e';\n" + OTHER
        + "export function f() {\n  helper();\n}\n",
        "import {  } from './utils/e2e';\nimport { Other } from './other';"
        " import { helper } from './mocked-api';\n"
        "export function f() {\n  helper();\n}\n",
        [("CALLS", "a.ts::f", "mocked-api.ts::helper", 4, "EXTRACTED")],
    ),
    # A name the barrel declares itself stays imported from the barrel.
    "next_to_a_name_the_barrel_declares": (
        "a.ts",
        "import { MockedApi, initialize } from './utils/e2e';\n" + OTHER
        + "export function f() {\n  const m = new MockedApi();\n  m.addComment();\n"
        "  initialize();\n}\n",
        "import {  initialize } from './utils/e2e';\nimport { Other } from './other';"
        " import { MockedApi } from './mocked-api';\n"
        "export function f() {\n  const m = new MockedApi();\n  m.addComment();\n"
        "  initialize();\n}\n",
        [*BOUND, ("CALLS", "a.ts::f", "utils/e2e.ts::initialize", 6, "EXTRACTED")],
    ),
    "after_a_name_the_barrel_declares": (
        "a.ts",
        "import { initialize, MockedApi } from './utils/e2e';\n" + OTHER
        + "export function f() {\n  const m = new MockedApi();\n  m.addComment();\n"
        "  initialize();\n}\n",
        "import { initialize,  } from './utils/e2e';\nimport { Other } from './other';"
        " import { MockedApi } from './mocked-api';\n"
        "export function f() {\n  const m = new MockedApi();\n  m.addComment();\n"
        "  initialize();\n}\n",
        [*BOUND, ("CALLS", "a.ts::f", "utils/e2e.ts::initialize", 6, "EXTRACTED")],
    ),
    # The barrel exports it under another name.
    "exported_under_another_name": (
        "a.ts",
        "import { Api } from './utils/e2e';\n" + OTHER
        + "export function f() {\n  const m = new Api();\n  m.addComment();\n}\n",
        "import {  } from './utils/e2e';\nimport { Other } from './other';"
        " import { MockedApi as Api } from './mocked-api';\n"
        "export function f() {\n  const m = new Api();\n  m.addComment();\n}\n",
        BOUND,
    ),
    "imported_under_another_name": (
        "a.ts",
        "import { MockedApi as Api } from './utils/e2e';\n" + OTHER
        + "export function f() {\n  const m = new Api();\n  m.addComment();\n}\n",
        "import {  } from './utils/e2e';\nimport { Other } from './other';"
        " import { MockedApi as Api } from './mocked-api';\n"
        "export function f() {\n  const m = new Api();\n  m.addComment();\n}\n",
        BOUND,
    ),
    "typed_variable": (
        "a.ts",
        "import { MockedApi } from './utils/e2e';\n" + OTHER
        + "export function f(m: MockedApi) {\n  m.addComment();\n}\n",
        "import {  } from './utils/e2e';\nimport { Other } from './other';"
        " import { MockedApi } from './mocked-api';\n"
        "export function f(m: MockedApi) {\n  m.addComment();\n}\n",
        [("CALLS", "a.ts::f", "mocked-api.ts::MockedApi.addComment", 4, "EXTRACTED")],
    ),
    # The origin declares the name as a variable.
    "variable": (
        "a.ts",
        "import { makeApi } from './utils/e2e';\n" + OTHER
        + "export function f() {\n  makeApi();\n}\n",
        "import {  } from './utils/e2e';\nimport { Other } from './other';"
        " import { makeApi } from './mocked-api';\n"
        "export function f() {\n  makeApi();\n}\n",
        [("CALLS", "a.ts::f", "mocked-api.ts::makeApi", 4, "EXTRACTED")],
    ),
    # The new import goes after the last import: a `#!` line must stay the first line.
    "file_starting_with_a_shebang": (
        "a.ts",
        "#!/usr/bin/env node\nimport { helper } from './utils/e2e';\n"
        "export function f() {\n  helper();\n}\n",
        "#!/usr/bin/env node\nimport {  } from './utils/e2e';"
        " import { helper } from './mocked-api';\n"
        "export function f() {\n  helper();\n}\n",
        [("CALLS", "a.ts::f", "mocked-api.ts::helper", 4, "EXTRACTED")],
    ),
    "tsx_barrel": (
        "a.ts",
        "import { helper } from './utils/react';\n" + OTHER
        + "export function f() {\n  helper();\n}\n",
        "import {  } from './utils/react';\nimport { Other } from './other';"
        " import { helper } from './mocked-api';\n"
        "export function f() {\n  helper();\n}\n",
        [("CALLS", "a.ts::f", "mocked-api.ts::helper", 4, "EXTRACTED")],
    ),
    "javascript_barrel": (
        "a.ts",
        "import { helper } from './utils/legacy';\n" + OTHER
        + "export function f() {\n  helper();\n}\n",
        "import {  } from './utils/legacy';\nimport { Other } from './other';"
        " import { helper } from './mocked-api';\n"
        "export function f() {\n  helper();\n}\n",
        [("CALLS", "a.ts::f", "mocked-api.ts::helper", 4, "EXTRACTED")],
    ),
    "typescript_barrel_with_a_cast": (
        "a.ts",
        "import { helper } from './utils/cast';\n" + OTHER
        + "export function f() {\n  helper();\n}\n",
        "import {  } from './utils/cast';\nimport { Other } from './other';"
        " import { helper } from './mocked-api';\n"
        "export function f() {\n  helper();\n}\n",
        [("CALLS", "a.ts::f", "mocked-api.ts::helper", 4, "EXTRACTED")],
    ),
    "caller_in_another_directory": (
        "sub/a.ts",
        "import { helper } from '../utils/e2e';\nimport { Other } from '../other';\n"
        "export function f() {\n  helper();\n}\n",
        "import {  } from '../utils/e2e';\nimport { Other } from '../other';"
        " import { helper } from '../mocked-api';\n"
        "export function f() {\n  helper();\n}\n",
        [("CALLS", "sub/a.ts::f", "mocked-api.ts::helper", 4, "EXTRACTED")],
    ),
    "import_over_several_lines": (
        "a.ts",
        "import {\n  MockedApi,\n  initialize,\n} from './utils/e2e';\n" + OTHER
        + "export function f() {\n  const m = new MockedApi();\n  m.addComment();\n"
        "  initialize();\n}\n",
        "import {\n  \n  initialize,\n} from './utils/e2e';\nimport { Other } from './other';"
        " import { MockedApi } from './mocked-api';\n"
        "export function f() {\n  const m = new MockedApi();\n  m.addComment();\n"
        "  initialize();\n}\n",
        [
            ("CALLS", "a.ts::f", "mocked-api.ts::MockedApi", 7, "EXTRACTED"),
            ("CALLS", "a.ts::f", "mocked-api.ts::MockedApi.addComment", 8, "EXTRACTED"),
            ("CALLS", "a.ts::f", "utils/e2e.ts::initialize", 9, "EXTRACTED"),
        ],
    ),
    # A test's call is also written as TESTED_BY from the called name: it follows the call.
    "in_a_test": (
        "a.test.ts",
        "import { helper } from './utils/e2e';\n" + OTHER
        + "it('helps', () => {\n  helper();\n});\n",
        "import {  } from './utils/e2e';\nimport { Other } from './other';"
        " import { helper } from './mocked-api';\n"
        "it('helps', () => {\n  helper();\n});\n",
        [
            ("CALLS", "a.test.ts::it:helps@L3", "mocked-api.ts::helper", 4, "EXTRACTED"),
            ("TESTED_BY", "mocked-api.ts::helper", "a.test.ts::it:helps@L3", 4, "EXTRACTED"),
        ],
    ),
    "javascript": (
        "a.js",
        "import { helper } from './utils/e2e';\n" + OTHER
        + "export function f() {\n  helper();\n}\n",
        "import {  } from './utils/e2e';\nimport { Other } from './other';"
        " import { helper } from './mocked-api';\n"
        "export function f() {\n  helper();\n}\n",
        [("CALLS", "a.js::f", "mocked-api.ts::helper", 4, "EXTRACTED")],
    ),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_call_on_a_reexported_import_binds_like_a_direct_import(tmp_path, caplog, case):
    name, source, _, expected = CASES[case]

    edges = build(tmp_path, name, source)

    assert rows(edges) == expected
    assert rule_failures(caplog) == []


@pytest.mark.parametrize("case", sorted(CASES))
def test_the_twin_binds_as_expected(tmp_path, monkeypatch, case):
    # The expected edges are crg's for the twin, read without this rule.
    name, _, twin, expected = CASES[case]
    without_this_rule(monkeypatch)

    edges = build(tmp_path, name, twin)

    assert rows(edges) == expected


# Shapes the rule must leave exactly as crg makes them.
UNCHANGED_CASES = {
    # crg follows these barrels itself.
    "export_star_barrel": "import { MockedApi } from './utils/star';\n" + OTHER + BODY,
    "imported_from_the_declaring_file": (
        "import { MockedApi } from './mocked-api';\n" + OTHER + BODY
    ),
    "name_the_barrel_declares": (
        "import { initialize } from './utils/e2e';\n" + OTHER
        + "export function f() {\n  initialize();\n}\n"
    ),
    # Two barrels in a row: the twin imports from the first barrel's source, itself a barrel.
    "barrel_of_a_barrel": "import { MockedApi } from './utils/deep';\n" + OTHER + BODY,
    "barrel_passing_on_a_package": (
        "import { Thing } from './utils/package';\n" + OTHER
        + "export function f() {\n  const t = new Thing();\n  t.addComment();\n}\n"
    ),
    "barrel_from_a_package": "import { MockedApi } from 'some-package';\n" + OTHER + BODY,
    "file_with_a_parse_error": (
        "import { MockedApi } from './utils/e2e';\n" + OTHER + BODY + "export const broken = ;\n"
    ),
}

# Shapes that look like the target but are not: the barrel exports a name it does not import.
FALSE_POSITIVE_CASES = {
    "barrel_exports_a_local_alias_of_an_import": (
        "import { Wrapped } from './utils/wrapped';\n" + OTHER
        + "export function f() {\n  const m = new Wrapped();\n  m.addComment();\n}\n"
    ),
}

ALL_UNCHANGED = UNCHANGED_CASES | FALSE_POSITIVE_CASES


@pytest.mark.parametrize("case", sorted(ALL_UNCHANGED))
def test_shape_the_rule_does_not_target_is_unchanged(tmp_path, monkeypatch, caplog, case):
    source = ALL_UNCHANGED[case]

    with_rule = rows_and_extra(build(tmp_path / "with_rule", "a.ts", source))
    without_this_rule(monkeypatch)
    without_rule = rows_and_extra(build(tmp_path / "without_rule", "a.ts", source))

    # A rule that fails also leaves the file unchanged; the log tells the two apart.
    assert with_rule == without_rule
    assert rule_failures(caplog) == []


def test_a_file_with_no_reexported_import_gets_no_twin(tmp_path, monkeypatch):
    read: list = []
    # Library files such as utils/deep.ts get twins of their own; only a.ts's are counted.
    monkeypatch.setattr(reexported_imports, "twin_through_earlier_rules",
                        lambda parser, language, nodes, *rest: read.append(str(file_path(nodes))))

    build(tmp_path, "a.ts", UNCHANGED_CASES["export_star_barrel"])

    assert [path for path in read if path.endswith("/a.ts")] == []


def test_edges_the_rule_changes_name_the_rule(tmp_path):
    source = "import { MockedApi, initialize } from './utils/e2e';\n" + OTHER + (
        "export function f() {\n  const m = new MockedApi();\n  m.addComment();\n"
        "  initialize();\n}\n"
    )

    edges = build(tmp_path, "a.ts", source)

    tagged = {(edge.kind, edge.target) for edge in edges
              if edge.extra.get("fork_rule") == RULE_NAME}
    assert tagged == {
        ("CALLS", "mocked-api.ts::MockedApi"),
        ("CALLS", "mocked-api.ts::MockedApi.addComment"),
    }
