"""``Date.now()`` is not bound to a repo function named ``now``.

Origin: fork rule ``global-builtin-receivers`` (crg-fork, findings SYN-F-671 and SYN-F-666
category E). The parser writes ``Date.now()`` as a CALLS edge to the plain name ``now``; after the
build crg's ``bare_call_target`` resolver binds that name to a function ``now`` in the same file or
in one file the caller imports, without looking at the receiver. ``Date`` is the global built-in
there, so the call reaches no function in the repository. The rule marks such a call with crg's own
``unresolved_targets`` marker, which the resolver skips, when the receiver's first name is a
JavaScript global and nothing in the file declares that name.

No other way of writing the call makes crg leave it unbound, so there is no twin: the expected edge
is written by hand. It is the edge crg makes for a call whose name has no candidate: the plain name,
UNRESOLVED. Each test runs a full build and crg's post-build resolver passes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from code_review_graph.graph import GraphStore
from code_review_graph.incremental import full_build
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript import global_receivers
from code_review_graph.rules.javascript.global_receivers import leave_global_builtin_calls_unbound

RULE_NAME = "global-builtin-receivers"

# A repo function for every name the cases call on a global.
HELPERS = {
    "helpers.ts": (
        "export function now() { return 0; }\n"
        "export function parse() {}\n"
        "export function resolve() {}\n"
        "export function getItem() {}\n"
        "export function log() {}\n"
        "export function connect() {}\n"
    ),
}

IMPORT_HELPERS = "import { now, parse, resolve, getItem, log, connect } from './helpers';\n"


class StoredEdge:
    """An edge as the graph stores it after the build: short names, tier, and its extra."""

    def __init__(self, row: tuple, repo: Path) -> None:
        kind, source, target, line, tier, extra = row
        self.kind, self.line, self.tier = kind, line, tier
        self.source, self.target = short(source), short(target)
        # Paths in extra (crg's `claimed_endpoint`) are made relative, like the ends.
        self.extra = json.loads((extra or "{}").replace(f"{repo.as_posix()}/", ""))

    def row(self) -> tuple:
        return (self.kind, self.source, self.target, self.line, self.tier)


def short(qualified_name: str) -> str:
    return qualified_name.rpartition("/")[2]


def build(repo: Path, name: str, source: str) -> list[StoredEdge]:
    """The CALLS and TESTED_BY edges of *name* after a full build and crg's resolver passes."""
    repo.mkdir(parents=True, exist_ok=True)
    for relative, text in {**HELPERS, name: source}.items():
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


def rule_failures(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The warnings the rule runner logged for a rule that raised."""
    return [record.getMessage() for record in caplog.records if "fork rule" in record.getMessage()]


def rows_and_extra(edges: list[StoredEdge]) -> list[tuple]:
    return [(edge.row(), sorted(edge.extra.items())) for edge in edges]


def without_this_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """Switch this rule off and leave the fork's other rules on."""
    others = tuple(
        rule for rule in javascript.RULES if rule is not leave_global_builtin_calls_unbound
    )
    monkeypatch.setattr(javascript, "RULES", others)


# Each case: the file, its source, and the call edges it must end with (written by hand).
UNBOUND_CASES = {
    "date_now_with_a_same_file_now": (
        "a.ts",
        "export function now() { return 1; }\nexport function f() {\n  return Date.now();\n}\n",
        [("CALLS", "a.ts::f", "now", 3, "UNRESOLVED")],
    ),
    "json_parse_with_an_imported_parse": (
        "b.ts",
        IMPORT_HELPERS + "export function f(t: string) {\n  return JSON.parse(t);\n}\n",
        [("CALLS", "b.ts::f", "parse", 3, "UNRESOLVED")],
    ),
    # The receiver's first name decides: `window.localStorage` is the global window's.
    "chained_receiver": (
        "c.ts",
        IMPORT_HELPERS + "export function f() {\n  return window.localStorage.getItem('k');\n}\n",
        [("CALLS", "c.ts::f", "getItem", 3, "UNRESOLVED")],
    ),
    "console_log": (
        "d.ts",
        IMPORT_HELPERS + "export function f() {\n  console.log('x');\n}\n",
        [("CALLS", "d.ts::f", "log", 3, "UNRESOLVED")],
    ),
    # A test's call is also written as TESTED_BY from the called name: it stays unbound too.
    # `import { Date as D }` declares D; `Date` is still the global.
    "imported_under_another_name": (
        "f.ts",
        "import { Date as Day } from './helpers';\n" + IMPORT_HELPERS +
        "export function f() {\n  return Date.now();\n}\n",
        [("CALLS", "f.ts::f", "now", 4, "UNRESOLVED")],
    ),
    "javascript": (
        "g.js",
        "function now() {}\nfunction f() {\n  return Date.now();\n}\nmodule.exports = f;\n",
        [("CALLS", "g.js::f", "now", 3, "UNRESOLVED")],
    ),
    # The parser binds a call to an imported name at once; the test's TESTED_BY follows it.
    "in_a_test_bound_by_the_parser": (
        "h.test.ts",
        IMPORT_HELPERS + "it('reads', () => {\n  window.localStorage.getItem('k');\n});\n",
        [
            ("CALLS", "h.test.ts::it:reads@L2", "getItem", 3, "UNRESOLVED"),
            ("TESTED_BY", "getItem", "h.test.ts::it:reads@L2", 3, "UNRESOLVED"),
        ],
    ),
    "in_a_test": (
        "e.test.ts",
        IMPORT_HELPERS + "it('waits', async () => {\n  await Promise.resolve();\n});\n",
        [
            ("CALLS", "e.test.ts::it:waits@L2", "resolve", 3, "UNRESOLVED"),
            ("TESTED_BY", "resolve", "e.test.ts::it:waits@L2", 3, "UNRESOLVED"),
        ],
    ),
}


@pytest.mark.parametrize("case", sorted(UNBOUND_CASES))
def test_call_on_a_global_builtin_is_not_bound_to_a_repo_function(tmp_path, caplog, case):
    name, source, expected = UNBOUND_CASES[case]

    edges = build(tmp_path, name, source)

    assert rows(edges) == expected
    assert rule_failures(caplog) == []


# Shapes the rule must leave exactly as crg makes them: the receiver is not the global.
UNCHANGED_CASES = {
    "local_variable": "const document = { connect() {} };\nexport const r = document.connect();\n",
    "function_parameter": (
        "export function f(Date: { now(): number }) {\n  return Date.now();\n}\n"
    ),
    "arrow_parameter": "export const f = (JSON: { parse(): void }) => JSON.parse();\n",
    "destructured": (
        "const { console } = { console: { log() {} } };\nexport const r = console.log();\n"
    ),
    "named_import": "import { now as Date } from './helpers';\nexport const r = Date.now();\n",
    "default_import": "import Promise from './helpers';\nexport const r = Promise.resolve();\n",
    "namespace_import": "import * as JSON from './helpers';\nexport const r = JSON.parse();\n",
    "function_name": "function Math() {}\nexport const r = Math.now();\n",
    "class_name": "class Date { static now() { return 1; } }\nexport const r = Date.now();\n",
    "catch_parameter": "try {} catch (console) {\n  console.log();\n}\n",
    "optional_parameter": (
        "export function f(Date?: { now(): number }) {\n  return Date?.now();\n}\n"
    ),
    "default_parameter": "export function f(JSON = { parse() {} }) {\n  return JSON.parse();\n}\n",
    "rest_parameter": "export function f(...Math: any) {\n  return Math.now();\n}\n",
    "untyped_arrow_parameter": "export const f = (JSON) => JSON.parse();\n",
    "single_arrow_parameter": "export const f = JSON => JSON.parse();\n",
    "renamed_in_destructuring": (
        "const { a: Math } = { a: { now() {} } };\nexport const r = Math.now();\n"
    ),
    "array_destructuring": "const [Date] = [{ now() {} }];\nexport const r = Date.now();\n",
    "imported_by_its_own_name": "import { Date } from './helpers';\nexport const r = Date.now();\n",
    "for_of_variable": "for (const console of [{ log() {} }]) {\n  console.log();\n}\n",
    "receiver_is_not_a_global": IMPORT_HELPERS + "export const r = clock.now();\n",
    "plain_call": IMPORT_HELPERS + "export const r = now();\n",
}

# The same in JavaScript, whose parameters have no type.
JAVASCRIPT_CASES = {
    "javascript_parameter": "function f(Date) {\n  return Date.now();\n}\nmodule.exports = f;\n",
    "javascript_destructured": (
        "const { console } = { console: { log() {} } };\nmodule.exports = console.log();\n"
    ),
}

# Shapes that look like a call on a global but are not.
FALSE_POSITIVE_CASES = {
    "property_named_like_a_global": IMPORT_HELPERS + "export const r = config.JSON.parse();\n",
    "this_property": (
        IMPORT_HELPERS + "export class A {\n  f() {\n    return this.Date.now();\n  }\n}\n"
    ),
}


ALL_UNCHANGED = UNCHANGED_CASES | FALSE_POSITIVE_CASES | JAVASCRIPT_CASES


@pytest.mark.parametrize("case", sorted(ALL_UNCHANGED))
def test_call_on_a_name_the_file_declares_or_on_another_receiver_is_unchanged(
    tmp_path, monkeypatch, caplog, case
):
    source = ALL_UNCHANGED[case]
    name = "x.js" if case in JAVASCRIPT_CASES else "x.ts"

    # Their extra too: a call crg leaves unbound anyway looks the same marked or not.
    with_rule = rows_and_extra(build(tmp_path / "with_rule", name, source))
    without_this_rule(monkeypatch)
    without_rule = rows_and_extra(build(tmp_path / "without_rule", name, source))

    # A rule that fails also leaves the file unchanged; the log tells the two apart.
    assert with_rule == without_rule
    assert rule_failures(caplog) == []


def test_a_file_with_no_call_on_a_global_is_not_read_for_declarations(tmp_path, monkeypatch):
    read = []
    monkeypatch.setattr(
        global_receivers, "_declared_names", lambda *args: read.append(args) or set()
    )

    build(tmp_path, "n.ts", IMPORT_HELPERS + "export const r = clock.now();\n")

    assert read == []


def test_edges_the_rule_marks_name_the_rule(tmp_path):
    source = IMPORT_HELPERS + "it('t', () => {\n  Date.now();\n  now();\n});\n"

    edges = build(tmp_path, "t.test.ts", source)

    tagged = {(edge.kind, edge.target, edge.line) for edge in edges
              if edge.extra.get("fork_rule") == RULE_NAME}
    assert tagged == {("CALLS", "now", 3), ("TESTED_BY", "t.test.ts::it:t@L2", 3)}
