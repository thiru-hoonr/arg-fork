"""A Python comment is commented-out code only with a code signal and a name that exists there.

crg 2.4.0's comment pass called any comment whose text parses as Python commented-out code, so
notes that happen to parse lost their documentation role:

    # import shipments         a note above the shipment branch: parses as an import
    # return products          a step heading in a test: parses as a return
    "key": "ab",  # min_length=3    why the value is invalid: parses as an assignment

Now the text must also show a code signal (an assignment, a block keyword with `:`, return, raise,
assert, del, yield, pass, a call written `name(`, or an import of a real module), and use a name
that exists where the comment sits (a parameter, local, enclosing def's or module's name; a builtin
for a name it reads; `self` and `cls` anywhere in a class). With a signal but no name at all, the
role is "maybe code".
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from textwrap import dedent, indent

from code_review_graph.parser import CodeParser


def _roles_by_line(tmp_path: Path, source: str) -> list[tuple[int, str]]:
    """Parse a file; return (line, role) of each comment."""
    path = tmp_path / "leads.py"
    path.write_bytes(dedent(source).encode())
    nodes, _ = CodeParser(tmp_path).parse_file(path)
    return sorted((node.line_start, node.extra["role"]) for node in nodes if node.kind == "Comment")


def _roles_in(tmp_path: Path, body: str) -> dict[str, str]:
    """Return {comment text: role} for comments put in a def with known params, locals, imports."""
    source = dedent("""\
        import os
        from leads import load

        def f(lead, retry):
            total = 0
        {body}
            return total
    """).format(body=indent(dedent(body), "    "))
    path = tmp_path / "leads.py"
    path.write_bytes(source.encode())
    nodes, _ = CodeParser(tmp_path).parse_file(path)
    return {node.extra["text"]: node.extra["role"] for node in nodes if node.kind == "Comment"}


def test_a_comment_that_parses_needs_a_code_signal_to_be_code(tmp_path):
    roles = _roles_in(tmp_path, """\
        # load(lead)

        # total = 2

        # total += 1

        # if retry:

        # lead.name

        # assert lead["count"] == 0

        # return total + 1

        # return total

        # return products

        # total == 0

        # raise ValueError

        # yield total

        # global discount

        # GMT+12

        # Helpers

        # Note: lead
    """)

    assert roles == {
        "# load(lead)": "commented-out code", "# total = 2": "commented-out code",
        "# total += 1": "commented-out code", "# if retry:": "commented-out code",
        "# lead.name": "doc", '# assert lead["count"] == 0': "commented-out code",
        "# return total + 1": "commented-out code", "# return total": "commented-out code",
        "# return products": "doc", "# total == 0": "doc",
        "# raise ValueError": "commented-out code", "# yield total": "commented-out code",
        "# global discount": "doc", "# GMT+12": "doc",
        "# Helpers": "doc", "# Note: lead": "doc",
    }


def test_an_import_is_code_only_when_its_module_is_real(tmp_path):
    (tmp_path / "scoring.py").write_bytes(b"")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "scoring.py"], check=True)

    roles = _roles_in(tmp_path, """\
        # import shipments

        # import json

        # import leads.models

        # from shipments import box

        # import scoring
    """)

    assert roles == {
        "# import shipments": "doc", "# import json": "commented-out code",
        "# import leads.models": "commented-out code",
        "# from shipments import box": "commented-out code",
        "# import scoring": "commented-out code",
    }


def test_code_needs_a_name_that_exists_where_it_sits(tmp_path):
    roles = _roles_in(tmp_path, """\
        # print("debug")

        # unknown(thing)

        # id = 2

        # retry = False
    """)

    # a name it reads may be a builtin; a name it assigns must already be visible there
    assert roles == {
        '# print("debug")': "commented-out code", "# unknown(thing)": "doc", "# id = 2": "doc",
        "# retry = False": "commented-out code",
    }


def test_an_end_of_line_note_that_assigns_an_unknown_name_is_doc(tmp_path):
    roles = _roles_in(tmp_path, """\
        data = {
            "key": "ab",  # min_length=3
        }
    """)

    assert roles == {"# min_length=3": "doc"}


def test_code_with_a_signal_but_no_name_to_check_is_maybe_code(tmp_path):
    roles = _roles_in(tmp_path, """\
        # pass

        # return 1
    """)

    assert roles == {"# pass": "maybe code", "# return 1": "maybe code"}


def test_names_are_looked_up_in_the_scopes_python_would_use(tmp_path):
    roles = _roles_by_line(tmp_path, """\
        class Lead:
            stage = "new"
            # stage = "won"

            def m(self):
                # stage = "won"
                def inner():
                    # value = 2
                    pass
                value = 1
    """)

    # a class body sees its own names, a method does not; a nested def sees the defs around it
    assert roles == [(3, "commented-out code"), (6, "doc"), (8, "commented-out code")]


def test_self_and_cls_exist_anywhere_in_a_class_for_a_method_commented_out_at_class_level(tmp_path):
    roles = _roles_by_line(tmp_path, """\
        class LeadTest:
            def test_one(self):
                pass

            # def test_two(self):
            #     self.check(lead)

            #     self.assertEqual(lead.stage, "won")

        # self.check(lead)
    """)

    assert roles == [(5, "commented-out code"), (8, "commented-out code"), (10, "doc")]


BINDINGS = """\
import leads.models as lm
import scoring.rules
from leads import stage as st, score
def f(a, b: int, c=1, d: int = 2, *rest, e, **options):
    g = h = 0
    (i, *j) = k.items()
    total += 1
    ann: int
    for m, n in pairs: pass
    with open() as fh, g() as (p, q): pass
    try: pass
    except Error as err: pass
    if (wal := 3): pass
    def helper(): pass
    class Box: pass
    lam = lambda hidden: hidden
    comp = [inner for inner in a]
    lam2 = lambda: (inside := 1)
    comp2 = [(seen := x) for x in a]
"""
BOUND = [
    "lm", "scoring", "st", "score", "a", "b", "c", "d", "rest", "e", "options", "g", "h", "i", "j",
    "total", "ann", "m", "n", "fh", "p", "q", "err", "wal", "helper", "Box", "lam", "comp", "lam2",
    "comp2",
]


def test_every_way_of_binding_a_name_makes_it_visible(tmp_path):
    for name in [*BOUND, "hidden", "inner", "inside", "seen", "k"]:
        roles = _roles_by_line(tmp_path, BINDINGS + f"    # {name} = 1\n")

        # names of a lambda or a comprehension are their own; a name only read binds nothing
        expected = "commented-out code" if name in BOUND else "doc"
        assert [role for _, role in roles] == [expected], name
