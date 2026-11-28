"""A Ruby call reaches a method that only the runtime dump knows: one the source never spells out,
so crg has no node for it.

Origin: crg-fork change to ``graph.py`` / ``inheritance.py`` (branch ``fork/ruby-runtime-nodes``).
Ruby makes methods from strings and loops, where no ``def`` names them::

    def self.config(mod, *accessors)
      accessors.each { |accessor| mod.class_eval "def #{accessor}; end" }   # devise models.rb:37
    end

crg 2.4.0 with changes 1-12 has no node at that line, so the dump's answer
(``Confirmable::ClassMethods#reconfirmable`` at ``models.rb:37``) had nothing to link to. Finding
SYN-F-654.

No twin: crg has no run-time input; the expected nodes and links follow the dump, written by hand.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from code_review_graph.graph import GraphStore
from code_review_graph.incremental import full_build

from .test_ruby_call_follows_the_runtime_dump import with_dump
from .test_ruby_call_reaches_the_method_its_class_inherits import linked_target

# `work` is made at line 3 from a string; crg sees no `def work`
CONFIG = 'module Config\n  [:work].each do |name|\n    class_eval "def #{name}; end"\n  end\nend\n'
HOST = "class Host < Base\n  include Config\n\n  def go\n    work\n  end\nend\n"
DUMP = {
    "Config": {"kind": "module", "ancestors": ["Config"], "methods": {"work": "config.rb:3"}},
    "Host": {"kind": "class", "ancestors": ["Host", "Config"], "methods": {"work": "config.rb:3"}},
}


def runtime_nodes(repo: Path, files: dict[str, str]) -> list[tuple[str, str, int, str]]:
    """(name, parent, line, extra) of every node crg made from the dump once it built *files*."""
    linked_target(repo, files)
    with sqlite3.connect(repo / ".code-review-graph" / "graph.db") as db:
        return db.execute(
            "SELECT name, parent_name, line_start, extra FROM nodes "
            "WHERE extra LIKE '%ruby_runtime%' ORDER BY name"
        ).fetchall()


def test_call_reaches_a_method_made_from_a_string(tmp_path):
    files = {"config.rb": CONFIG, "host.rb": HOST}

    assert linked_target(with_dump(tmp_path, DUMP, files), files) == "config.rb::Config.work"


def test_the_node_names_its_change(tmp_path):
    files = {"config.rb": CONFIG, "host.rb": HOST}

    nodes = runtime_nodes(with_dump(tmp_path, DUMP, files), files)

    assert [(name, parent, line) for name, parent, line, _ in nodes] == [("work", "Config", 3)]
    assert '"fork_rule": "runtime-methods"' in nodes[0][3]


def test_without_a_dump_no_node_is_made(tmp_path):
    files = {"config.rb": CONFIG, "host.rb": HOST}

    assert runtime_nodes(tmp_path, files) == []
    assert linked_target(tmp_path, files) == "work"


def test_a_method_the_graph_has_gets_no_second_node(tmp_path):
    files = {"config.rb": "module Config\n  def work; end\nend\n", "host.rb": HOST}
    dump = {"Host": {"kind": "class", "ancestors": ["Host"], "methods": {"work": "config.rb:2"}}}

    assert runtime_nodes(with_dump(tmp_path, dump, files), files) == []


def test_unrelated_classes_listing_one_place_make_no_node(tmp_path):
    # neither has the other among its ancestors, so neither is known to define it
    files = {"config.rb": CONFIG, "host.rb": HOST}
    dump = {
        "A": {"kind": "class", "ancestors": ["A"], "methods": {"work": "config.rb:3"}},
        "B": {"kind": "class", "ancestors": ["B"], "methods": {"work": "config.rb:3"}},
    }

    assert runtime_nodes(with_dump(tmp_path, dump, files), files) == []


def test_a_dump_node_is_not_reached_by_its_name_alone(tmp_path):
    # `Other` is not in the dump: its bare `work` must not take Config's node from the same file
    config = CONFIG + "\nclass Other\n  def go\n    work\n  end\nend\n"
    files = {"config.rb": config}

    assert linked_target(with_dump(tmp_path, DUMP, files), files) == "work"


def test_in_a_module_the_including_class_s_override_comes_first(tmp_path):
    # `done` is an alias, which Ruby places at `finish`'s line; Host overrides it
    files = {
        "steps.rb": (
            "module Steps\n  def finish; end\n  alias done finish\n\n"
            "  def go\n    done\n  end\nend\n"
        ),
        "host.rb": "class Host\n  include Steps\n\n  def done; end\nend\n",
    }
    dump = {
        "Steps": {"kind": "module", "ancestors": ["Steps"],
                  "methods": {"finish": "steps.rb:2", "done": "steps.rb:2", "go": "steps.rb:5"}},
        "Host": {"kind": "class", "ancestors": ["Host", "Steps"],
                 "methods": {"finish": "steps.rb:2", "done": "host.rb:4", "go": "steps.rb:5"}},
    }

    assert linked_target(with_dump(tmp_path, dump, files), files) == "host.rb::Host.done"


def test_a_rebuild_keeps_one_node(tmp_path):
    files = {"config.rb": CONFIG, "host.rb": HOST}
    with_dump(tmp_path, DUMP, files)
    linked_target(tmp_path, files)

    with GraphStore(tmp_path / ".code-review-graph" / "graph.db") as store:
        full_build(tmp_path, store)
        store.resolve_bare_call_targets()

    with sqlite3.connect(tmp_path / ".code-review-graph" / "graph.db") as db:
        count = db.execute(
            "SELECT COUNT(*) FROM nodes WHERE extra LIKE '%ruby_runtime%'"
        ).fetchone()
    assert count == (1,)


def test_a_node_the_dump_no_longer_lists_is_removed(tmp_path):
    files = {"config.rb": CONFIG, "host.rb": HOST}
    assert len(runtime_nodes(with_dump(tmp_path, DUMP, files), files)) == 1

    (tmp_path / ".code-review-graph" / "ruby-runtime.json").unlink()
    with GraphStore(tmp_path / ".code-review-graph" / "graph.db") as store:
        store.resolve_bare_call_targets()

    with sqlite3.connect(tmp_path / ".code-review-graph" / "graph.db") as db:
        count = db.execute(
            "SELECT COUNT(*) FROM nodes WHERE extra LIKE '%ruby_runtime%'"
        ).fetchone()
    assert count == (0,)


def test_nodes_are_saved_when_no_call_needs_resolving(tmp_path):
    # no call anywhere, so crg's call resolver has nothing to do and commits nothing itself
    files = {"config.rb": CONFIG}
    with_dump(tmp_path, DUMP, files)
    (tmp_path / "config.rb").write_text(CONFIG)
    graph_dir = tmp_path / ".code-review-graph"
    with GraphStore(graph_dir / "graph.db") as store:
        full_build(tmp_path, store)
        store.resolve_bare_call_targets()

    with sqlite3.connect(graph_dir / "graph.db") as db:
        names = db.execute("SELECT name FROM nodes WHERE extra LIKE '%ruby_runtime%'").fetchall()
    assert names == [("work",)]
