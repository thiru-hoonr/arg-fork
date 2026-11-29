"""``this.logger.log()`` on a field a parent class types binds to the field's class.

Origin: fork rule ``inherited-field-types`` (crg-fork, finding SYN-F-673, category C1 of
SYN-F-666). crg reads a field's type only from the calling class itself. A field a parent class
declares in another file, ``protected logger: CommandLogger``, has no type in the subclass, so a
call on it is bound by name alone: unbound, or bound to another class that has a method of that
name.

The twin is the calling file with the field declared in the subclass, ``declare protected
logger: CommandLogger;``, and the type imported, both on lines the file already has. The expected
call edges are crg's (with the fork's rules) for that twin, written by hand here. The added
declaration and import also give the twin REFERENCES and IMPORTS_FROM edges the file does not
have; the rule takes only call edges, so only CALLS and TESTED_BY are compared. Each test runs a
full build and crg's post-build resolver passes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from code_review_graph.graph import GraphStore
from code_review_graph.incremental import full_build
from code_review_graph.rules import javascript
from code_review_graph.rules.javascript import inherited_fields
from code_review_graph.rules.javascript.inherited_fields import type_inherited_fields

RULE_NAME = "inherited-field-types"

# Parent classes in other files, and two classes with a `log` method.
LIBRARY = {
    "logger.ts": "export class CommandLogger {\n  log() {}\n  warn() {}\n}\n",
    "other.ts": "export class Other {\n  log() {}\n}\n",
    "base.ts": (
        "import { CommandLogger } from './logger';\n"
        "export class Runner {\n  protected logger: CommandLogger;\n  name: string;\n"
        "  plain;\n  maybe: CommandLogger | null;\n  many: Array<CommandLogger>;\n}\n"
        "export class Mid extends Runner {}\n"
    ),
    "params.ts": (
        "import { CommandLogger } from './logger';\n"
        "export class WithParam {\n  constructor(protected readonly logger: CommandLogger) {}\n}\n"
    ),
    "plain-param.ts": (
        "import { CommandLogger } from './logger';\n"
        "export class PlainParam {\n  constructor(logger: CommandLogger) {}\n}\n"
    ),
    "shadow.ts": (
        "import { Runner } from './base';\nexport class Shadow extends Runner {\n  logger;\n}\n"
    ),
    "types.d.ts": (
        "import { CommandLogger } from './logger';\n"
        "export declare class Declared {\n  logger: CommandLogger;\n}\n"
    ),
    "own-type.ts": (
        "export class Helper {\n  log() {}\n}\n"
        "export class Owner {\n  helper: Helper;\n}\n"
    ),
    "dir/deep.ts": (
        "import { CommandLogger as Log } from '../logger';\n"
        "export class Deep {\n  logger: Log;\n}\n"
    ),
    "default-type.ts": (
        "import Logger from './logger';\n"
        "export class DefaultTyped {\n  logger: Logger;\n}\n"
    ),
    "default-base.ts": (
        "import { CommandLogger } from './logger';\n"
        "export default class DefaultBase {\n  logger: CommandLogger;\n}\n"
    ),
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
        # Paths in extra (crg's `ambiguous_targets`) are made relative, like the ends.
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
    others = tuple(rule for rule in javascript.RULES if rule is not type_inherited_fields)
    monkeypatch.setattr(javascript, "RULES", others)


# Each case: the calling file, its source, and the call edges it must end with, which are crg's
# for the twin (the field declared in the subclass); `the_twin_binds_as_expected` checks that.
CASES = {
    # The field is declared two classes up: Cmd extends Mid extends Runner.
    "grandparent": (
        "cmd.ts",
        "import { Mid } from './base';\nimport { Other } from './other';\n"
        "export class Cmd extends Mid {\n  run() {\n    this.logger.log();\n  }\n}\n",
        "import { Mid } from './base';\nimport { Other } from './other';"
        " import { CommandLogger } from './logger';\n"
        "export class Cmd extends Mid { declare logger: CommandLogger;\n  run() {\n"
        "    this.logger.log();\n  }\n}\n",
        [("CALLS", "cmd.ts::Cmd.run", "logger.ts::CommandLogger.log", 5, "EXTRACTED")],
    ),
    "parent": (
        "cmd.ts",
        "import { Runner } from './base';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.logger.warn();\n  }\n}\n",
        "import { Runner } from './base'; import { CommandLogger } from './logger';\n"
        "export class Cmd extends Runner { declare logger: CommandLogger;\n  run() {\n"
        "    this.logger.warn();\n  }\n}\n",
        [("CALLS", "cmd.ts::Cmd.run", "logger.ts::CommandLogger.warn", 4, "EXTRACTED")],
    ),
    "constructor_parameter_property": (
        "cmd.ts",
        "import { WithParam } from './params';\n"
        "export class Cmd extends WithParam {\n  run() {\n    this.logger.log();\n  }\n}\n",
        "import { WithParam } from './params'; import { CommandLogger } from './logger';\n"
        "export class Cmd extends WithParam { declare logger: CommandLogger;\n  run() {\n"
        "    this.logger.log();\n  }\n}\n",
        [("CALLS", "cmd.ts::Cmd.run", "logger.ts::CommandLogger.log", 4, "EXTRACTED")],
    ),
    # The type is a class of the parent's own file: it is imported from that file.
    "type_declared_in_the_parents_file": (
        "cmd.ts",
        "import { Owner } from './own-type';\nimport { Other } from './other';\n"
        "export class Cmd extends Owner {\n  run() {\n    this.helper.log();\n  }\n}\n",
        "import { Owner } from './own-type';\nimport { Other } from './other';"
        " import { Helper } from './own-type';\n"
        "export class Cmd extends Owner { declare helper: Helper;\n  run() {\n"
        "    this.helper.log();\n  }\n}\n",
        [("CALLS", "cmd.ts::Cmd.run", "own-type.ts::Helper.log", 5, "EXTRACTED")],
    ),
    # The parent's import is relative to its own directory and renames the type.
    "parent_in_another_directory": (
        "cmd.ts",
        "import { Deep } from './dir/deep';\n"
        "export class Cmd extends Deep {\n  run() {\n    this.logger.log();\n  }\n}\n",
        "import { Deep } from './dir/deep'; import { CommandLogger as Log } from './logger';\n"
        "export class Cmd extends Deep { declare logger: Log;\n  run() {\n"
        "    this.logger.log();\n  }\n}\n",
        [("CALLS", "cmd.ts::Cmd.run", "logger.ts::CommandLogger.log", 4, "EXTRACTED")],
    ),
    "caller_in_another_directory": (
        "sub/cmd.ts",
        "import { Runner } from '../base';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.logger.log();\n  }\n}\n",
        "import { Runner } from '../base'; import { CommandLogger } from '../logger';\n"
        "export class Cmd extends Runner { declare logger: CommandLogger;\n  run() {\n"
        "    this.logger.log();\n  }\n}\n",
        [("CALLS", "sub/cmd.ts::Cmd.run", "logger.ts::CommandLogger.log", 4, "EXTRACTED")],
    ),
    # The caller imports the type from the same file already: only the field is declared.
    "type_already_imported": (
        "cmd.ts",
        "import { Runner } from './base';\nimport { CommandLogger } from './logger';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.logger.log();\n  }\n}\n",
        "import { Runner } from './base';\nimport { CommandLogger } from './logger';\n"
        "export class Cmd extends Runner { declare logger: CommandLogger;\n  run() {\n"
        "    this.logger.log();\n  }\n}\n",
        [("CALLS", "cmd.ts::Cmd.run", "logger.ts::CommandLogger.log", 5, "EXTRACTED")],
    ),
    "parent_in_the_same_file": (
        "cmd.ts",
        "import { CommandLogger } from './logger';\n"
        "class Base {\n  logger: CommandLogger;\n}\n"
        "export class Cmd extends Base {\n  run() {\n    this.logger.log();\n  }\n}\n",
        "import { CommandLogger } from './logger';\n"
        "class Base {\n  logger: CommandLogger;\n}\n"
        "export class Cmd extends Base { declare logger: CommandLogger;\n  run() {\n"
        "    this.logger.log();\n  }\n}\n",
        [("CALLS", "cmd.ts::Cmd.run", "logger.ts::CommandLogger.log", 7, "EXTRACTED")],
    ),
    "two_subclasses": (
        "cmd.ts",
        "import { Runner } from './base';\nimport { Owner } from './own-type';\n"
        "export class A extends Runner {\n  run() {\n    this.logger.log();\n  }\n}\n"
        "export class B extends Owner {\n  run() {\n    this.helper.log();\n  }\n}\n",
        "import { Runner } from './base';\nimport { Owner } from './own-type';"
        " import { CommandLogger } from './logger'; import { Helper } from './own-type';\n"
        "export class A extends Runner { declare logger: CommandLogger;\n  run() {\n"
        "    this.logger.log();\n  }\n}\n"
        "export class B extends Owner { declare helper: Helper;\n  run() {\n"
        "    this.helper.log();\n  }\n}\n",
        [
            ("CALLS", "cmd.ts::A.run", "logger.ts::CommandLogger.log", 5, "EXTRACTED"),
            ("CALLS", "cmd.ts::B.run", "own-type.ts::Helper.log", 10, "EXTRACTED"),
        ],
    ),
    # The call's method is on the next line: crg records no `member_call` for it.
    "method_on_the_next_line": (
        "cmd.ts",
        "import { Runner } from './base';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.logger\n      .log();\n  }\n}\n",
        "import { Runner } from './base'; import { CommandLogger } from './logger';\n"
        "export class Cmd extends Runner { declare logger: CommandLogger;\n  run() {\n"
        "    this.logger\n      .log();\n  }\n}\n",
        [("CALLS", "cmd.ts::Cmd.run", "logger.ts::CommandLogger.log", 4, "EXTRACTED")],
    ),
    # crg reads `CommandLogger | null` as `CommandLogger`: the type is written as the parent has it.
    "union_with_null": (
        "cmd.ts",
        "import { Runner } from './base';\nimport { Other } from './other';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.maybe.log();\n  }\n}\n",
        "import { Runner } from './base';\nimport { Other } from './other';"
        " import { CommandLogger } from './logger';\n"
        "export class Cmd extends Runner { declare maybe: CommandLogger | null;\n  run() {\n"
        "    this.maybe.log();\n  }\n}\n",
        [("CALLS", "cmd.ts::Cmd.run", "logger.ts::CommandLogger.log", 5, "EXTRACTED")],
    ),
    # The import goes after the last import: a `#!` line must stay the first line.
    "file_starting_with_a_shebang": (
        "cmd.ts",
        "#!/usr/bin/env node\nimport { Runner } from './base';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.logger.log();\n  }\n}\n",
        "#!/usr/bin/env node\nimport { Runner } from './base';"
        " import { CommandLogger } from './logger';\n"
        "export class Cmd extends Runner { declare logger: CommandLogger;\n  run() {\n"
        "    this.logger.log();\n  }\n}\n",
        [("CALLS", "cmd.ts::Cmd.run", "logger.ts::CommandLogger.log", 5, "EXTRACTED")],
    ),
    "tsx": (
        "cmd.tsx",
        "import { Runner } from './base';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.logger.log();\n"
        "    return <div />;\n  }\n}\n",
        "import { Runner } from './base'; import { CommandLogger } from './logger';\n"
        "export class Cmd extends Runner { declare logger: CommandLogger;\n  run() {\n"
        "    this.logger.log();\n    return <div />;\n  }\n}\n",
        [("CALLS", "cmd.tsx::Cmd.run", "logger.ts::CommandLogger.log", 4, "EXTRACTED")],
    ),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_call_on_an_inherited_field_binds_to_the_fields_class(tmp_path, caplog, case):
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
    "field_typed_in_the_class_itself": (
        "import { CommandLogger } from './logger';\n"
        "export class Cmd {\n  logger: CommandLogger;\n  run() {\n    this.logger.log();\n  }\n}\n"
    ),
    "parent_from_a_package": (
        "import { Base } from 'some-package';\nimport { Other } from './other';\n"
        "export class Cmd extends Base {\n  run() {\n    this.logger.log();\n  }\n}\n"
    ),
    "field_not_in_any_parent": (
        "import { Runner } from './base';\nimport { Other } from './other';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.missing.log();\n  }\n}\n"
    ),
    "field_untyped_in_the_parent": (
        "import { Runner } from './base';\nimport { Other } from './other';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.plain.log();\n  }\n}\n"
    ),
    # crg's typed lookup names a default-imported type by its local name: even the twin is wrong.
    "type_from_a_default_import": (
        "import { DefaultTyped } from './default-type';\nimport { Other } from './other';\n"
        "export class Cmd extends DefaultTyped {\n  run() {\n    this.logger.log();\n  }\n}\n"
    ),
    "parent_from_a_default_import": (
        "import DefaultBase from './default-base';\nimport { Other } from './other';\n"
        "export class Cmd extends DefaultBase {\n  run() {\n    this.logger.log();\n  }\n}\n"
    ),
    # The caller has its own `CommandLogger`: importing the parent's would clash with it.
    "type_name_taken_in_the_caller": (
        "import { Runner } from './base';\nimport { Other } from './other';\n"
        "class CommandLogger {\n  log() {}\n}\n"
        "export class Cmd extends Runner {\n  run() {\n    this.logger.log();\n  }\n}\n"
    ),
    "type_name_imported_from_elsewhere": (
        "import { Runner } from './base';\nimport { Other as CommandLogger } from './other';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.logger.log();\n  }\n}\n"
    ),
    # `Array` is a global, not a type the caller can import: the field is left alone.
    "type_with_a_global_name": (
        "import { Runner } from './base';\nimport { Other } from './other';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.many.log();\n  }\n}\n"
    ),
    # A constructor parameter without a modifier declares no field.
    "parent_constructor_parameter_without_modifier": (
        "import { PlainParam } from './plain-param';\nimport { Other } from './other';\n"
        "export class Cmd extends PlainParam {\n  run() {\n    this.logger.log();\n  }\n}\n"
    ),
    # The nearest parent declares `logger` with no type: its declaration hides Runner's.
    "nearer_parent_declares_it_untyped": (
        "import { Shadow } from './shadow';\nimport { Other } from './other';\n"
        "export class Cmd extends Shadow {\n  run() {\n    this.logger.log();\n  }\n}\n"
    ),
    # Around a parse error the twin is not used: the rewrite could change what the rest parses to.
    "file_with_a_parse_error": (
        "import { Runner } from './base';\nimport { Other } from './other';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.logger.log();\n  }\n}\n"
        "export const broken = ;\n"
    ),
    # crg resolves no import to a `.d.ts` file while it parses (declaration-file-imports fixes
    # the edge later), so a parent declared in one is not found.
    "parent_in_a_declaration_file": (
        "import { Declared } from './types';\nimport { Other } from './other';\n"
        "export class Cmd extends Declared {\n  run() {\n    this.logger.log();\n  }\n}\n"
    ),
    "method_on_this": (
        "import { Runner } from './base';\nimport { Other } from './other';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.log();\n  }\n}\n"
    ),
    "class_with_no_parent": (
        "import { Other } from './other';\n"
        "export class Cmd {\n  run() {\n    this.logger.log();\n  }\n}\n"
    ),
}

# JavaScript cannot declare a field's type: there is no twin, even for a TypeScript parent.
JAVASCRIPT_CASES = {
    "javascript": (
        "import { Runner } from './base';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.logger.log();\n  }\n}\n"
    ),
}

# Shapes that look like the target but are not: the subclass declares the field itself, or the
# call is in a function that is not the subclass's.
FALSE_POSITIVE_CASES = {
    "subclass_redeclares_the_field": (
        "import { Runner } from './base';\nimport { Other } from './other';\n"
        "export class Cmd extends Runner {\n  logger = new Other();\n"
        "  run() {\n    this.logger.log();\n  }\n}\n"
    ),
    "subclass_takes_the_field_as_a_parameter_property": (
        "import { Runner } from './base';\nimport { Other } from './other';\n"
        "export class Cmd extends Runner {\n  constructor(public logger: any) {\n"
        "    super();\n  }\n"
        "  run() {\n    this.logger.log();\n  }\n}\n"
    ),
    # `this` inside a class nested in the subclass is the nested class's instance.
    "call_in_a_class_nested_in_the_subclass": (
        "import { Runner } from './base';\nimport { Other } from './other';\n"
        "export class Cmd extends Runner {\n  run() {\n    return class {\n"
        "      go() {\n        this.logger.log();\n      }\n    };\n  }\n}\n"
    ),
    "call_in_another_class": (
        "import { Runner } from './base';\nimport { Other } from './other';\n"
        "export class Cmd extends Runner {}\n"
        "export class Elsewhere {\n  run() {\n    this.logger.log();\n  }\n}\n"
    ),
}

ALL_UNCHANGED = UNCHANGED_CASES | JAVASCRIPT_CASES | FALSE_POSITIVE_CASES


@pytest.mark.parametrize("case", sorted(ALL_UNCHANGED))
def test_shape_the_rule_does_not_target_is_unchanged(tmp_path, monkeypatch, caplog, case):
    source = ALL_UNCHANGED[case]
    name = "cmd.js" if case in JAVASCRIPT_CASES else "cmd.ts"

    with_rule = rows_and_extra(build(tmp_path / "with_rule", name, source))
    without_this_rule(monkeypatch)
    without_rule = rows_and_extra(build(tmp_path / "without_rule", name, source))

    # A rule that fails also leaves the file unchanged; the log tells the two apart.
    assert with_rule == without_rule
    assert rule_failures(caplog) == []


def test_a_file_with_no_class_that_extends_another_gets_no_twin(tmp_path, monkeypatch):
    read = spy_on_twins(monkeypatch)

    build(tmp_path, "cmd.ts", UNCHANGED_CASES["class_with_no_parent"])

    assert read == []


def test_a_javascript_file_gets_no_twin(tmp_path, monkeypatch):
    read = spy_on_twins(monkeypatch)

    build(tmp_path, "cmd.js", JAVASCRIPT_CASES["javascript"])

    assert read == []


def spy_on_twins(monkeypatch: pytest.MonkeyPatch) -> list:
    """Record each twin the rule reads, and read none."""
    read: list = []
    monkeypatch.setattr(inherited_fields, "twin_through_earlier_rules",
                        lambda *args: read.append(args))
    return read


def test_edges_the_rule_changes_name_the_rule(tmp_path):
    source = (
        "import { Runner } from './base';\n"
        "export class Cmd extends Runner {\n  run() {\n    this.logger.log();\n    this.run();\n"
        "  }\n}\n"
    )

    edges = build(tmp_path, "cmd.ts", source)

    tagged = {(edge.kind, edge.target) for edge in edges
              if edge.extra.get("fork_rule") == RULE_NAME}
    assert tagged == {("CALLS", "logger.ts::CommandLogger.log")}
