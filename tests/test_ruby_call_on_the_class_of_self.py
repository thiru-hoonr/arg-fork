"""A Ruby call on ``self.class`` reaches the method of the object's class itself, as the runtime
dump resolved it.

Origin: rule ``class-of-self-receivers`` and a lookup in ``graph.py`` / ``inheritance.py``
(crg-fork, branch ``fork/ruby-runtime-nodes``). In an instance method, ``self.class.x`` calls a
method of the class, often one a module adds with ``extend`` or a config macro writes::

    module Confirmable
      def pending_reconfirmation?
        self.class.reconfirmable && unconfirmed_email.present?
      end
    end

crg 2.4.0 with changes 1-13 stored the call with no receiver and left it unlinked. Finding
SYN-F-654.

No twin: crg has no run-time input; the expected links follow the dump, written by hand.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from code_review_graph.graph import GraphStore
from code_review_graph.incremental import full_build
from code_review_graph.parser import CodeParser

from .test_ruby_call_follows_the_runtime_dump import with_dump

LIMITS = "module Limits\n  def limit; end\nend\n"
HOST = "class Host\n  extend Limits\n\n  def go\n    self.class.limit\n  end\nend\n"
HOST_DUMP = {"Host": {"kind": "class", "ancestors": ["Host"], "methods": {},
                      "class_methods": {"limit": "limits.rb:2"}}}


def limit_target(repo: Path, files: dict[str, str]) -> str:
    """What `go`'s call to `limit` is linked to once crg has built *files*."""
    for name, source in files.items():
        (repo / name).write_text(source)
    graph_dir = repo / ".code-review-graph"
    graph_dir.mkdir(exist_ok=True)
    with GraphStore(graph_dir / "graph.db") as store:
        full_build(repo, store)
        store.resolve_bare_call_targets()
    with sqlite3.connect(graph_dir / "graph.db") as db:
        targets = [
            target for (target,) in db.execute(
                "SELECT target_qualified FROM edges WHERE kind = 'CALLS' "
                "AND source_qualified LIKE '%.go' AND target_qualified LIKE '%limit'"
            )
        ]
    assert len(targets) == 1, targets
    return targets[0].replace(f"{repo.as_posix()}/", "")


def limit_call_extra(source: str) -> dict:
    """The `extra` of the parse's call to `limit` in *source*."""
    _, edges = CodeParser().parse_bytes(Path("/repo/a.rb"), source.encode())
    calls = [e for e in edges if e.kind == "CALLS" and e.target.rpartition(".")[2] == "limit"]
    assert len(calls) == 1, calls
    return calls[0].extra


# ---- the rule: which calls are on `self.class` ------------------------------------------------

def test_a_call_on_self_class_names_its_receiver_and_its_rule():
    extra = limit_call_extra(HOST)

    assert extra["receiver"] == "self.class"
    assert extra["fork_rule"] == "class-of-self-receivers"


def test_a_call_on_another_object_s_class_is_not_marked():
    extra = limit_call_extra("class Host\n  def go(item)\n    item.class.limit\n  end\nend\n")

    assert extra.get("receiver") != "self.class"


def test_a_call_on_another_method_of_self_is_not_marked():
    extra = limit_call_extra("class Host\n  def go\n    self.config.limit\n  end\nend\n")

    assert extra.get("receiver") != "self.class"


def test_a_call_on_self_keeps_its_receiver():
    extra = limit_call_extra("class Host\n  def go\n    self.limit\n  end\nend\n")

    assert extra.get("receiver") == "self"


# ---- the lookup ---------------------------------------------------------------------------------

def test_call_reaches_the_class_method_the_dump_names(tmp_path):
    files = {"limits.rb": LIMITS, "host.rb": HOST}

    assert limit_target(with_dump(tmp_path, HOST_DUMP, files), files) == "limits.rb::Limits.limit"


def test_without_a_dump_the_call_stays_unlinked(tmp_path):
    files = {"limits.rb": LIMITS, "host.rb": HOST}

    assert limit_target(tmp_path, files) == "limit"


def test_in_a_module_the_including_classes_answer(tmp_path):
    files = {
        "limits.rb": LIMITS,
        "mixin.rb": "module Mixin\n  def go\n    self.class.limit\n  end\nend\n",
    }
    dump = {
        "Mixin": {"kind": "module", "ancestors": ["Mixin"], "methods": {}, "class_methods": {}},
        "A": {"kind": "class", "ancestors": ["A", "Mixin"], "methods": {},
              "class_methods": {"limit": "limits.rb:2"}},
        "B": {"kind": "class", "ancestors": ["B", "Mixin"], "methods": {},
              "class_methods": {"limit": "limits.rb:2"}},
    }

    assert limit_target(with_dump(tmp_path, dump, files), files) == "limits.rb::Limits.limit"


def test_including_classes_that_disagree_leave_the_call_unlinked(tmp_path):
    files = {
        "limits.rb": LIMITS,
        "other.rb": "module Other\n  def limit; end\nend\n",
        "mixin.rb": "module Mixin\n  def go\n    self.class.limit\n  end\nend\n",
    }
    dump = {
        "Mixin": {"kind": "module", "ancestors": ["Mixin"], "methods": {}, "class_methods": {}},
        "A": {"kind": "class", "ancestors": ["A", "Mixin"], "methods": {},
              "class_methods": {"limit": "limits.rb:2"}},
        "B": {"kind": "class", "ancestors": ["B", "Mixin"], "methods": {},
              "class_methods": {"limit": "other.rb:2"}},
    }

    assert limit_target(with_dump(tmp_path, dump, files), files) == "limit"


def test_a_module_including_the_module_is_not_one_of_its_classes(tmp_path):
    # `self.class` is always a class: a module's own class methods are no answer
    files = {
        "limits.rb": LIMITS,
        "other.rb": "module Other\n  def limit; end\nend\n",
        "mixin.rb": "module Mixin\n  def go\n    self.class.limit\n  end\nend\n",
    }
    dump = {
        "Mixin": {"kind": "module", "ancestors": ["Mixin"], "methods": {}, "class_methods": {}},
        "A": {"kind": "class", "ancestors": ["A", "Mixin"], "methods": {},
              "class_methods": {"limit": "limits.rb:2"}},
        "N": {"kind": "module", "ancestors": ["N", "Mixin"], "methods": {},
              "class_methods": {"limit": "other.rb:2"}},
    }

    assert limit_target(with_dump(tmp_path, dump, files), files) == "limits.rb::Limits.limit"


def test_an_instance_method_is_no_answer(tmp_path):
    # the class's objects answer `limit`, the class itself does not
    files = {"limits.rb": LIMITS, "host.rb": HOST}
    dump = {"Host": {"kind": "class", "ancestors": ["Host"],
                     "methods": {"limit": "limits.rb:2"}, "class_methods": {}}}

    assert limit_target(with_dump(tmp_path, dump, files), files) == "limit"


def test_a_class_method_in_a_changed_file_is_dropped(tmp_path):
    files = {"limits.rb": LIMITS, "host.rb": HOST}
    with_dump(tmp_path, HOST_DUMP, {**files, "limits.rb": "module Limits\nend\n"})

    assert limit_target(tmp_path, files) == "limit"
