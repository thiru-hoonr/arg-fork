"""A behaviour row of the v3 Code Map becomes a Behaviour node inside the method that holds it.

Origin: ``code_review_graph/codemap_merge.py`` (crg-fork, branch ``fork/ruby-behaviour-nodes``).
crg stores ``redirect_to post_path(post)`` as two calls and nothing else: not that the line is a
redirect, and not the condition it runs under. The Code Map has both in one row::

    {"file": "posts_controller.rb", "line": 6, "kind": "redirect",
     "value": "post_path(post)", "condition": "post.visible?"}

Finding SYN-F-684.

No twin: crg has no behaviour node of its own; the expected node and edges are written by hand.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from code_review_graph.codemap_merge import (
    FILE_NOT_IN_CHECKOUT,
    MergeReport,
    main,
    merge_behaviours,
)
from code_review_graph.graph import GraphStore
from code_review_graph.incremental import full_build

CONTROLLER = """\
class PostsController
  before_action :load_post

  def show
    if post.visible?
      redirect_to post_path(post)
    else
      render :hidden, status: status_for(post)
    end
  end

  def post_path(post)
  end

  def status_for(post)
  end
end

PostsController.prepend(Auditing)
"""

REDIRECT = {"t": "fact", "file": "posts_controller.rb", "line": 6, "kind": "redirect",
            "value": "post_path(post)", "condition": "post.visible?"}
RENDER = {"t": "fact", "file": "posts_controller.rb", "line": 8, "kind": "render",
          "value": ":hidden", "condition": "NOT(post.visible?)"}
FILTER = {"t": "fact", "file": "posts_controller.rb", "line": 2, "kind": "filter",
          "value": "before_action :load_post"}
STRUCTURE = [
    {"t": "fact", "file": "posts_controller.rb", "line": 1, "kind": "class",
     "value": "PostsController"},
    {"t": "fact", "file": "posts_controller.rb", "line": 4, "kind": "def", "value": "show"},
]
TOP_LEVEL = {"t": "fact", "file": "posts_controller.rb", "line": 19, "kind": "call",
             "value": "PostsController.prepend(Auditing)", "grade": "unresolved"}
ONE_LINE_CLASS = "class Tiny; def go; redirect_to home; end; end\n"
PROXY = """\
class Proxy
  delegate :cookies, to: :warden
end
"""
MAKER = """\
class Maker
  define_method(:go) do
    redirect_to home
  end
end
"""
VIEW = """\
<h2>Edit</h2>
<%= form_for(post) do |f| %>
  <p><%= f.text_field :title %></p>
<% end %>
"""
VIEW_FIELD = {"t": "fact", "file": "show.html.erb", "line": 3, "kind": "field", "value": "title"}
GONE = {"t": "fact", "file": "gone.html.erb", "line": 1, "kind": "field", "value": "title"}


@pytest.fixture
def graph(tmp_path: Path) -> Path:
    """A crg graph of a small repo: the controller and three one-case files."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "posts_controller.rb").write_text(CONTROLLER)
    (repo / "tiny.rb").write_text(ONE_LINE_CLASS)
    (repo / "proxy.rb").write_text(PROXY)
    (repo / "maker.rb").write_text(MAKER)
    # crg has no language for .erb, so it makes no node for this file.
    (repo / "show.html.erb").write_text(VIEW)
    db = tmp_path / "graph.db"
    store = GraphStore(db)
    full_build(repo, store)
    store.close()
    return db


def merge(graph: Path, rows: list[dict]) -> MergeReport:
    """Merge a Code Map holding *rows* into *graph*."""
    codemap = graph.parent / "codemap.json"
    codemap.write_text(json.dumps({"schema": 1, "blocks": [{"t": "block", "items": rows}]}))
    return merge_behaviours(codemap, graph)


def rows_of(graph: Path, sql: str) -> list[sqlite3.Row]:
    """The rows *sql* selects from *graph*."""
    conn = sqlite3.connect(graph)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def symbol(qualified_name: str) -> str:
    """A qualified name without the file path in front of it; a File node's is ``<file>``."""
    return qualified_name.split("::", 1)[1] if "::" in qualified_name else "<file>"


def behaviours(graph: Path) -> list[sqlite3.Row]:
    """Every Behaviour node in *graph*, in line order."""
    return rows_of(graph, "SELECT * FROM nodes WHERE kind = 'Behaviour' ORDER BY line_start")


def edges_touching_behaviours(graph: Path) -> set[tuple[str, str, str]]:
    """(kind, source, target) of each edge that starts or ends at a Behaviour node."""
    rows = rows_of(graph, "SELECT kind, source_qualified, target_qualified FROM edges "
                          "WHERE source_qualified LIKE '%@L%' OR target_qualified LIKE '%@L%'")
    return {(r["kind"], symbol(r["source_qualified"]), symbol(r["target_qualified"]))
            for r in rows}


# --- positive ---------------------------------------------------------------------------------


def test_row_becomes_a_behaviour_node_in_its_method(graph: Path) -> None:
    merge(graph, [REDIRECT])

    [node] = behaviours(graph)

    assert (node["name"], node["parent_name"], node["line_start"], node["line_end"]) == (
        "redirect@L6", "PostsController.show", 6, 6)
    assert node["language"] == "ruby"
    assert symbol(node["qualified_name"]) == "PostsController.show.redirect@L6"


def test_node_keeps_the_value_and_condition_of_the_row(graph: Path) -> None:
    merge(graph, [REDIRECT])

    extra = json.loads(behaviours(graph)[0]["extra"])

    assert extra["behaviour"] == "redirect"
    assert extra["value"] == "post_path(post)"
    assert extra["condition"] == "post.visible?"


def test_search_can_find_a_behaviour_by_its_condition_and_value(graph: Path) -> None:
    # crg's keyword and vector search read a node's name and docstring, nothing else of ours.
    merge(graph, [REDIRECT])

    [node] = behaviours(graph)

    assert node["docstring"] == "redirect [when post.visible?]: post_path(post)"
    assert json.loads(node["extra"])["docstring"] == node["docstring"]


def test_signature_is_the_whole_row_in_one_line(graph: Path) -> None:
    merge(graph, [REDIRECT, FILTER])

    assert [n["signature"] for n in behaviours(graph)] == [
        "filter: before_action :load_post",
        "redirect [when post.visible?]: post_path(post)",
    ]


def test_file_contains_the_behaviour_of_its_method(graph: Path) -> None:
    merge(graph, [REDIRECT])

    [source] = [r["source_qualified"] for r in rows_of(
        graph, "SELECT source_qualified FROM edges WHERE kind = 'CONTAINS' "
               "AND target_qualified LIKE '%@L6' AND source_qualified NOT LIKE '%::%'")]

    assert source.endswith("/posts_controller.rb")


def test_two_rows_of_one_kind_on_one_line_are_two_nodes(graph: Path) -> None:
    # `resource ? fail(:invalid) : fail(:not_found)` gives two raise rows on one line.
    second_on_the_line = {**RENDER, "value": ":other"}

    merge(graph, [RENDER, second_on_the_line])

    assert [(n["name"], json.loads(n["extra"])["value"]) for n in behaviours(graph)] == [
        ("render@L8", ":hidden"), ("render@L8#2", ":other")]


def test_method_contains_its_behaviour(graph: Path) -> None:
    merge(graph, [REDIRECT])

    assert ("CONTAINS", "PostsController.show",
            "PostsController.show.redirect@L6") in edges_touching_behaviours(graph)


def test_behaviour_references_the_method_its_value_calls(graph: Path) -> None:
    merge(graph, [REDIRECT])

    assert ("REFERENCES", "PostsController.show.redirect@L6",
            "PostsController.post_path") in edges_touching_behaviours(graph)


def test_row_outside_any_method_belongs_to_its_class(graph: Path) -> None:
    merge(graph, [FILTER])

    [node] = behaviours(graph)

    assert node["parent_name"] == "PostsController"
    assert ("CONTAINS", "PostsController",
            "PostsController.filter@L2") in edges_touching_behaviours(graph)


def test_row_outside_any_class_belongs_to_its_file(graph: Path) -> None:
    merge(graph, [TOP_LEVEL])

    [node] = behaviours(graph)

    assert node["parent_name"] is None
    assert symbol(node["qualified_name"]) == "call@L19"
    [(kind, source, target)] = [
        tuple(r) for r in rows_of(graph, "SELECT kind, source_qualified, target_qualified "
                                         "FROM edges WHERE target_qualified LIKE '%@L19'")]
    assert (kind, source.endswith("posts_controller.rb"), symbol(target)) == (
        "CONTAINS", True, "call@L19")


def test_node_keeps_the_grade_of_the_row(graph: Path) -> None:
    merge(graph, [TOP_LEVEL])

    assert json.loads(behaviours(graph)[0]["extra"])["grade"] == "unresolved"


def test_method_wins_over_the_class_that_shares_its_line(graph: Path) -> None:
    on_the_one_line = {"t": "fact", "file": "tiny.rb", "line": 1, "kind": "redirect",
                       "value": "home"}

    merge(graph, [on_the_one_line])

    assert behaviours(graph)[0]["parent_name"] == "Tiny.go"


def test_macro_row_belongs_to_the_class_not_the_method_it_makes(graph: Path) -> None:
    # crg's macro-methods rule gives `delegate :cookies` a Function `cookies` on the same line.
    # The row is the declaration in the class body, not something inside that method.
    delegate = {"t": "fact", "file": "proxy.rb", "line": 2, "kind": "macro",
                "value": ":cookies, to: :warden"}

    merge(graph, [delegate])

    assert behaviours(graph)[0]["parent_name"] == "Proxy"


def test_row_in_the_block_of_a_macro_made_method_belongs_to_that_method(graph: Path) -> None:
    in_the_block = {"t": "fact", "file": "maker.rb", "line": 3, "kind": "redirect",
                    "value": "home"}

    merge(graph, [in_the_block])

    assert behaviours(graph)[0]["parent_name"] == "Maker.go"


def test_value_can_call_a_method_after_a_symbol_and_a_hash_key(graph: Path) -> None:
    as_the_code_map_writes_it = {**RENDER, "value": ":hidden, status: status_for(post)"}

    merge(graph, [as_the_code_map_writes_it])

    assert ("REFERENCES", "PostsController.show.render@L8",
            "PostsController.status_for") in edges_touching_behaviours(graph)


def test_each_file_and_each_method_is_read_from_the_graph_once(
    graph: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    reads: list[str] = []
    read_nodes, read_edges = GraphStore.get_nodes_by_file, GraphStore.get_edges_by_source

    def counted_nodes(store: GraphStore, file_path: str) -> list:
        reads.append("get_nodes_by_file")
        return read_nodes(store, file_path)

    def counted_edges(store: GraphStore, qualified_name: str) -> list:
        reads.append("get_edges_by_source")
        return read_edges(store, qualified_name)

    monkeypatch.setattr(GraphStore, "get_nodes_by_file", counted_nodes)
    monkeypatch.setattr(GraphStore, "get_edges_by_source", counted_edges)

    merge(graph, [REDIRECT, RENDER])  # two rows, one file, one method

    assert reads == ["get_nodes_by_file", "get_edges_by_source"]


def test_a_fact_in_a_file_crg_did_not_read_gets_a_file_node_of_its_own(graph: Path) -> None:
    merge(graph, [VIEW_FIELD])

    [node] = behaviours(graph)
    [(source, target)] = [tuple(r) for r in rows_of(
        graph, "SELECT source_qualified, target_qualified FROM edges WHERE kind = 'CONTAINS' "
               "AND target_qualified LIKE '%field@L3'")]

    assert node["parent_name"] is None
    assert source.endswith("/show.html.erb")
    assert symbol(target) == "field@L3"


def test_the_file_node_the_merge_adds_says_crg_did_not_parse_it(graph: Path) -> None:
    merge(graph, [VIEW_FIELD])

    [row] = rows_of(graph, "SELECT extra, language FROM nodes WHERE kind = 'File' "
                           "AND file_path LIKE '%show.html.erb'")
    extra = json.loads(row["extra"])

    assert extra["parsed_by_crg"] is False
    assert extra["fork_rule"] == "codemap-behaviours"
    assert row["language"] == ""


def test_the_file_node_the_merge_adds_spans_the_whole_file(graph: Path) -> None:
    merge(graph, [VIEW_FIELD])

    [row] = rows_of(graph, "SELECT line_start, line_end FROM nodes WHERE kind = 'File' "
                           "AND file_path LIKE '%show.html.erb'")

    assert (row["line_start"], row["line_end"]) == (1, len(VIEW.splitlines()))


def test_the_file_node_is_written_once_however_many_facts_the_file_hold(
    graph: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    written: list[str] = []
    real = GraphStore.upsert_node
    monkeypatch.setattr(GraphStore, "upsert_node", lambda store, node, *a, **k: (
        written.append(node.kind), real(store, node, *a, **k))[1])
    second_fact_in_the_view = {**VIEW_FIELD, "line": 2, "kind": "form"}

    merge(graph, [VIEW_FIELD, second_fact_in_the_view])

    assert written.count("File") == 1


def test_report_names_the_files_the_merge_added(graph: Path) -> None:
    report = merge(graph, [REDIRECT, VIEW_FIELD])

    assert [Path(name).name for name in report.files_added] == ["show.html.erb"]


def test_report_counts_what_was_added(graph: Path) -> None:
    report = merge(graph, [*STRUCTURE, REDIRECT, RENDER, TOP_LEVEL])

    assert (report.rows_read, report.nodes_added, report.owner_edges,
            report.reference_edges) == (3, 3, 2, 1)
    assert report.skipped == ()


def test_command_merges_into_a_copy_and_prints_the_counts(
    graph: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    codemap = graph.parent / "codemap.json"
    codemap.write_text(json.dumps({"blocks": [{"items": [REDIRECT, VIEW_FIELD, GONE]}]}))
    merged = graph.parent / "out" / "merged.db"
    monkeypatch.setattr("sys.argv", [
        "codemap_merge", "--codemap", str(codemap), "--graph", str(graph), "--out", str(merged)])

    main()

    assert [n["name"] for n in behaviours(merged)] == ["field@L3", "redirect@L6"]
    assert behaviours(graph) == []
    assert capsys.readouterr().out.splitlines() == [
        "rows read 3 | Behaviour nodes 2 | CONTAINS from method/class 1, from file 2 | "
        "REFERENCES 1 | file nodes added 1 | skipped 1",
        "  added a file node for show.html.erb",
        "  skipped gone.html.erb:1 field: the file is not in the checkout",
    ]


def test_command_refuses_to_write_over_the_graph_it_reads(
    graph: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    codemap = graph.parent / "codemap.json"
    codemap.write_text(json.dumps({"blocks": [{"items": [REDIRECT]}]}))
    monkeypatch.setattr("sys.argv", [
        "codemap_merge", "--codemap", str(codemap), "--graph", str(graph), "--out", str(graph)])

    with pytest.raises(SystemExit):
        main()

    assert behaviours(graph) == []


def test_copy_has_what_the_graph_holds_only_in_its_write_ahead_log(
    graph: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # crg keeps recent writes in graph.db-wal while a store is open; copying graph.db alone
    # would lose them.
    still_open = GraphStore(graph)
    still_open.set_metadata("written_while_open", "yes")
    codemap = graph.parent / "codemap.json"
    codemap.write_text(json.dumps({"blocks": []}))
    merged = graph.parent / "merged.db"
    monkeypatch.setattr("sys.argv", [
        "codemap_merge", "--codemap", str(codemap), "--graph", str(graph), "--out", str(merged)])

    main()

    still_open.close()
    assert [r["value"] for r in rows_of(
        merged, "SELECT value FROM metadata WHERE key = 'written_while_open'")] == ["yes"]


# --- unchanged --------------------------------------------------------------------------------


def test_everything_crg_made_is_left_as_it_was(graph: Path) -> None:
    nodes = "SELECT kind, qualified_name, line_start, line_end, extra FROM nodes " \
            "WHERE kind != 'Behaviour' ORDER BY qualified_name"
    edges = "SELECT kind, source_qualified, target_qualified, line, extra FROM edges " \
            "WHERE json_extract(extra, '$.fork_rule') IS NOT 'codemap-behaviours' ORDER BY id"
    before = [tuple(r) for r in rows_of(graph, nodes)], [tuple(r) for r in rows_of(graph, edges)]

    merge(graph, [*STRUCTURE, FILTER, REDIRECT, RENDER])

    after = [tuple(r) for r in rows_of(graph, nodes)], [tuple(r) for r in rows_of(graph, edges)]
    assert after == before


def test_a_file_node_crg_made_is_never_replaced(graph: Path) -> None:
    # crg keeps a file_hash on its File nodes to see what changed; replacing one would lose it.
    columns = ("SELECT kind, name, line_start, line_end, language, file_hash, extra FROM nodes "
               "WHERE kind = 'File' AND file_path LIKE '%posts_controller.rb'")
    before = [tuple(r) for r in rows_of(graph, columns)]

    merge(graph, [REDIRECT, FILTER, TOP_LEVEL])

    assert [tuple(r) for r in rows_of(graph, columns)] == before


def test_merging_twice_adds_nothing_the_second_time(graph: Path) -> None:
    merge(graph, [REDIRECT, RENDER])
    first = behaviours(graph), edges_touching_behaviours(graph)

    merge(graph, [REDIRECT, RENDER])

    assert len(behaviours(graph)) == len(first[0])
    assert edges_touching_behaviours(graph) == first[1]


# --- false positive ---------------------------------------------------------------------------


def test_structure_rows_add_no_node(graph: Path) -> None:
    report = merge(graph, STRUCTURE)

    assert behaviours(graph) == []
    assert report.rows_read == 0


def test_call_the_value_does_not_name_gets_no_reference(graph: Path) -> None:
    merge(graph, [RENDER])

    references = {e for e in edges_touching_behaviours(graph) if e[0] == "REFERENCES"}

    assert references == set()


def test_method_called_on_another_line_gets_no_reference(graph: Path) -> None:
    names_line_6_call = {**RENDER, "value": "post_path(post)"}

    merge(graph, [names_line_6_call])

    references = {e for e in edges_touching_behaviours(graph) if e[0] == "REFERENCES"}

    assert references == set()


def test_symbol_or_hash_key_named_like_a_method_gets_no_reference(graph: Path) -> None:
    # Line 8 calls status_for; here the value only mentions that name as a symbol and a key.
    names_it_without_calling_it = {**RENDER, "value": ":status_for, status_for: 404"}

    merge(graph, [names_it_without_calling_it])

    references = {e for e in edges_touching_behaviours(graph) if e[0] == "REFERENCES"}

    assert references == set()


@pytest.mark.parametrize("line", [0, 99])
def test_row_on_a_line_the_file_does_not_have_is_skipped_and_reported(
    graph: Path, line: int,
) -> None:
    report = merge(graph, [{**REDIRECT, "line": line}])

    assert behaviours(graph) == []
    assert [s.reason for s in report.skipped] == ["line is outside the file crg read"]


def test_graph_that_does_not_say_where_its_repository_is_stops_the_merge(graph: Path) -> None:
    conn = sqlite3.connect(graph)
    conn.execute("DELETE FROM metadata WHERE key = 'repo_root'")
    conn.commit()
    conn.close()

    with pytest.raises(ValueError, match="repo_root"):
        merge(graph, [REDIRECT])

    assert behaviours(graph) == []


def test_a_fact_whose_file_is_not_in_the_checkout_is_skipped(graph: Path) -> None:
    report = merge(graph, [GONE])

    assert behaviours(graph) == []
    assert rows_of(graph, "SELECT 1 FROM nodes WHERE file_path LIKE '%gone.html.erb'") == []
    assert [(s.row.file, s.row.line, s.reason) for s in report.skipped] == [
        ("gone.html.erb", 1, FILE_NOT_IN_CHECKOUT)]


# --- tag --------------------------------------------------------------------------------------


def test_node_and_edges_name_where_they_came_from(graph: Path) -> None:
    merge(graph, [REDIRECT])

    node_extra = json.loads(behaviours(graph)[0]["extra"])
    edge_extras = [json.loads(r["extra"]) for r in rows_of(
        graph, "SELECT extra FROM edges WHERE source_qualified LIKE '%@L%' "
               "OR target_qualified LIKE '%@L%'")]

    assert node_extra["fork_rule"] == "codemap-behaviours"
    assert node_extra["source"] == "v3_code_map"
    assert [e["fork_rule"] for e in edge_extras] == ["codemap-behaviours"] * 3
