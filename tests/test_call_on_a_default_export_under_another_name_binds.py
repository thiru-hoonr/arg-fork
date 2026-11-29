"""``new Users()`` binds to ``UsersService`` when a module's default export is named differently.

Origin: fork rule ``default-export-names`` (crg-fork, finding SYN-F-675). A file can take a
module's default export under any local name::

    const Users = require('./users-service');   // module.exports = UsersService
    new Users();                                // crg: CALLS Users, UNRESOLVED

crg names the target by the local name, ``users-service.js::Users``, which is no node.

The twin is the calling file with the local renamed, everywhere, to the name the module declares
the export under (``UsersService``): words change, no line moves. The expected call edges are
crg's (with the fork's rules) for that twin, written by hand; ``test_the_twin_binds_as_expected``
checks them. Each test runs a full build and crg's post-build resolver passes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from code_review_graph.graph import GraphStore
from code_review_graph.incremental import full_build
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript import default_export_names
from code_review_graph.rules.javascript._edges import file_path
from code_review_graph.rules.javascript.default_export_names import bind_default_export_names

RULE_NAME = "default-export-names"

LIBRARY = {
    "users-service.js": (
        "class UsersService {\n  add() {}\n  static create() {}\n}\n"
        "module.exports = UsersService;\n"
    ),
    "other.js": "class Other {\n  add() {}\n}\nmodule.exports = Other;\n",
    "maker.js": "function makeThing() {}\nmodule.exports = makeThing;\n",
    "inline.js": "module.exports = class Inline {\n  run() {}\n};\n",
    "same.js": "class Same {}\nmodule.exports = Same;\n",
    "object.js": "function a() {}\nmodule.exports = { a };\n",
    "cache.ts": "export default class AdapterCacheRedis {\n  get() {}\n}\n",
    "named.ts": "export class Named {\n  get() {}\n}\n",
    "exported.ts": "export class Exported {\n  get() {}\n}\nexport default Exported;\n",
    "global.js": "class Thing {}\nglobalThis.app = Thing;\n",
    "passthrough.js": "const Inner = require('./users-service');\nmodule.exports = Inner;\n",
    "store.ts": "class Store {\n  get() {}\n}\nexport default Store;\n",
}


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
        # Paths in extra (crg's `claimed_endpoint`, `ambiguous_targets`) are made relative.
        self.extra = json.loads((extra or "{}").replace(f"{repo.as_posix()}/", ""))

    def row(self) -> tuple:
        return (self.kind, self.source, self.target, self.line, self.tier)


def short(qualified_name: str, repo: Path) -> str:
    return qualified_name.replace(f"{repo.as_posix()}/", "")


def build(repo: Path, name: str, source: str) -> list[StoredEdge]:
    """The CALLS and TESTED_BY edges of *name* after a full build and crg's resolver passes,
    `require` calls aside."""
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
            "AND target_qualified != 'require' "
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
    others = tuple(rule for rule in javascript.RULES if rule is not bind_default_export_names)
    monkeypatch.setattr(javascript, "RULES", others)


OTHER = "const Other = require('./other');\n"

# Each case: the calling file, its source, its twin, and the call edges it must end with.
CASES = {
    "required_class": (
        "a.js",
        "const Users = require('./users-service');\n" + OTHER
        + "function f() {\n  const u = new Users();\n  u.add();\n}\n",
        "const UsersService = require('./users-service');\n" + OTHER
        + "function f() {\n  const u = new UsersService();\n  u.add();\n}\n",
        [
            ("CALLS", "a.js::f", "users-service.js::UsersService", 4, "EXTRACTED"),
            # JavaScript has no types: the call on the variable stays as the twin has it.
            ("CALLS", "a.js::f", "add", 5, "AMBIGUOUS"),
        ],
    ),
    "static_call": (
        "a.js",
        "const Users = require('./users-service');\n" + OTHER
        + "function f() {\n  Users.create();\n}\n",
        "const UsersService = require('./users-service');\n" + OTHER
        + "function f() {\n  UsersService.create();\n}\n",
        [("CALLS", "a.js::f", "users-service.js::UsersService.create", 4, "EXTRACTED")],
    ),
    "required_function": (
        "a.js",
        "const make = require('./maker');\nfunction f() {\n  make();\n}\n",
        "const makeThing = require('./maker');\nfunction f() {\n  makeThing();\n}\n",
        [("CALLS", "a.js::f", "maker.js::makeThing", 3, "EXTRACTED")],
    ),
    "class_expression_exported": (
        "a.js",
        "const I = require('./inline');\nfunction f() {\n  new I();\n}\n",
        "const Inline = require('./inline');\nfunction f() {\n  new Inline();\n}\n",
        [("CALLS", "a.js::f", "inline.js::Inline", 3, "EXTRACTED")],
    ),
    "default_import": (
        "a.ts",
        "import RedisCache from './cache';\n"
        "export function f() {\n  const c = new RedisCache();\n  c.get();\n}\n",
        "import AdapterCacheRedis from './cache';\n"
        "export function f() {\n  const c = new AdapterCacheRedis();\n  c.get();\n}\n",
        [
            ("CALLS", "a.ts::f", "cache.ts::AdapterCacheRedis", 3, "EXTRACTED"),
            ("CALLS", "a.ts::f", "cache.ts::AdapterCacheRedis.get", 4, "INFERRED"),
        ],
    ),
    "default_export_of_a_name": (
        "a.ts",
        "import S from './store';\nexport function f() {\n  const s = new S();\n}\n",
        "import Store from './store';\nexport function f() {\n  const s = new Store();\n}\n",
        [("CALLS", "a.ts::f", "store.ts::Store", 3, "EXTRACTED")],
    ),
    "default_export_of_an_exported_class": (
        "a.ts",
        "import E from './exported';\nexport function f() {\n  const e = new E();\n}\n",
        "import Exported from './exported';\n"
        "export function f() {\n  const e = new Exported();\n}\n",
        [("CALLS", "a.ts::f", "exported.ts::Exported", 3, "EXTRACTED")],
    ),
    # A type written with the local name is renamed too.
    "used_as_a_type": (
        "a.ts",
        "import RedisCache from './cache';\n"
        "export function f(c: RedisCache) {\n  c.get();\n}\n",
        "import AdapterCacheRedis from './cache';\n"
        "export function f(c: AdapterCacheRedis) {\n  c.get();\n}\n",
        [("CALLS", "a.ts::f", "cache.ts::AdapterCacheRedis.get", 3, "EXTRACTED")],
    ),
    # A property that happens to share the local's name is not the local.
    "property_with_the_same_name": (
        "a.js",
        "const Users = require('./users-service');\n"
        "function f(config) {\n  new Users();\n  config.Users();\n}\n",
        "const UsersService = require('./users-service');\n"
        "function f(config) {\n  new UsersService();\n  config.Users();\n}\n",
        [
            ("CALLS", "a.js::f", "Users", 4, "UNRESOLVED"),
            ("CALLS", "a.js::f", "users-service.js::UsersService", 3, "EXTRACTED"),
        ],
    ),
    # A test's call is also written as TESTED_BY from the called name: it follows the call.
    "in_a_test": (
        "a.test.js",
        "const make = require('./maker');\nit('makes', () => {\n  make();\n});\n",
        "const makeThing = require('./maker');\nit('makes', () => {\n  makeThing();\n});\n",
        [
            ("CALLS", "a.test.js::it:makes@L2", "maker.js::makeThing", 3, "EXTRACTED"),
            ("TESTED_BY", "maker.js::makeThing", "a.test.js::it:makes@L2", 3, "EXTRACTED"),
        ],
    ),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_call_on_a_default_export_binds_like_its_twin(tmp_path, caplog, case):
    name, source, _, expected = CASES[case]

    edges = build(tmp_path, name, source)

    assert sorted(rows(edges)) == sorted(expected)
    assert rule_failures(caplog) == []


@pytest.mark.parametrize("case", sorted(CASES))
def test_the_twin_binds_as_expected(tmp_path, monkeypatch, case):
    # The expected edges are crg's for the twin, read without this rule.
    name, _, twin, expected = CASES[case]
    without_this_rule(monkeypatch)

    edges = build(tmp_path, name, twin)

    assert sorted(rows(edges)) == sorted(expected)


# Shapes the rule must leave exactly as crg makes them.
UNCHANGED_CASES = {
    "local_named_like_the_export": (
        "a.js", "const Same = require('./same');\nfunction f() {\n  new Same();\n}\n"
    ),
    "module_exports_an_object": (
        "a.js", "const lib = require('./object');\nfunction f() {\n  lib.a();\n}\n"
    ),
    "package": (
        "a.js", "const _ = require('lodash');\nfunction f() {\n  _.map();\n}\n"
    ),
    # The export's name is taken in the caller: renaming would change what it means.
    "export_name_taken_in_the_caller": (
        "a.js",
        "const Users = require('./users-service');\nconst UsersService = 1;\n"
        "function f() {\n  new Users();\n}\n",
    ),
    # `{ Users }` would need its key kept: the twin would not be a plain rename.
    "shorthand_property": (
        "a.js",
        "const Users = require('./users-service');\nmodule.exports = { Users };\n"
        "function f() {\n  new Users();\n}\n",
    ),
    # Only a default export counts: `export class Named` is not one.
    "module_with_no_default_export": (
        "a.ts", "import N from './named';\nexport function f() {\n  new N();\n}\n"
    ),
    "module_assigns_something_else": (
        "a.js", "const T = require('./global');\nfunction f() {\n  new T();\n}\n"
    ),
    # The module passes on a name it takes from elsewhere: no node of that name is in it.
    "module_passes_on_a_require": (
        "a.js", "const P = require('./passthrough');\nfunction f() {\n  new P();\n}\n"
    ),
    "file_with_a_parse_error": (
        "a.ts",
        "import RedisCache from './cache';\n"
        "export function f() {\n  const c = new RedisCache();\n}\nexport const broken = ;\n",
    ),
}

# Shapes that look like the target but are not: no module's default export is renamed.
FALSE_POSITIVE_CASES = {
    "require_inside_an_expression": (
        "a.js",
        "const Users = wrap(require('./users-service'));\nfunction f() {\n  new Users();\n}\n",
    ),
    "call_to_another_loader": (
        "a.js", "const Users = load('./users-service');\nfunction f() {\n  new Users();\n}\n"
    ),
    "named_import": (
        "a.ts",
        "import { RedisCache } from './cache';\nexport function f() {\n  new RedisCache();\n}\n",
    ),
}

ALL_UNCHANGED = UNCHANGED_CASES | FALSE_POSITIVE_CASES


@pytest.mark.parametrize("case", sorted(ALL_UNCHANGED))
def test_shape_the_rule_does_not_target_is_unchanged(tmp_path, monkeypatch, caplog, case):
    name, source = ALL_UNCHANGED[case]

    with_rule = rows_and_extra(build(tmp_path / "with_rule", name, source))
    without_this_rule(monkeypatch)
    without_rule = rows_and_extra(build(tmp_path / "without_rule", name, source))

    # A rule that fails also leaves the file unchanged; the log tells the two apart.
    assert with_rule == without_rule
    assert rule_failures(caplog) == []


def test_a_file_whose_locals_match_their_exports_gets_no_twin(tmp_path, monkeypatch):
    read: list = []
    monkeypatch.setattr(default_export_names, "twin_through_earlier_rules",
                        lambda parser, language, nodes, *rest: read.append(str(file_path(nodes))))

    build(tmp_path, "a.js", UNCHANGED_CASES["local_named_like_the_export"][1])

    assert [path for path in read if path.endswith("/a.js")] == []


def test_edges_the_rule_changes_name_the_rule(tmp_path):
    source = (
        "const Users = require('./users-service');\nconst make = require('./maker');\n"
        "function f() {\n  new Users();\n  helper();\n}\nfunction helper() {}\n"
    )

    edges = build(tmp_path, "a.js", source)

    tagged = {(edge.kind, edge.target) for edge in edges
              if edge.extra.get("fork_rule") == RULE_NAME}
    assert tagged == {("CALLS", "users-service.js::UsersService")}
