"""A Python license header is one license comment across blank lines, while blocks name a license.

crg 2.4.0's comment pass made only the file's first comment a license, so a header split by blank
lines left its later blocks as doc comments documenting the file:

    # Copyright (C) 2009 The Libphonenumber Authors      license

    # Licensed under the Apache License, Version 2.0      doc, documents the file

Now each block after the header that names a license (copyright, license, SPDX, GNU, GPL, MIT,
Apache, "all rights reserved") joins it, and the first block that doesn't ends the license and
documents as usual: a module description, or the constant below it.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

from code_review_graph.parser import CodeParser, NodeInfo


def _comments(tmp_path: Path, source: bytes) -> list[NodeInfo]:
    """Parse a file; return its Comment nodes by line."""
    path = tmp_path / "leads.py"
    path.write_bytes(source)
    nodes, _ = CodeParser(tmp_path).parse_file(path)
    comments = [node for node in nodes if node.kind == "Comment"]
    return sorted(comments, key=lambda node: node.line_start)


def _roles(tmp_path: Path, source: str) -> list[tuple[int, int, str]]:
    """Return (first line, last line, role) of each comment."""
    return [(node.line_start, node.line_end, node.extra["role"])
            for node in _comments(tmp_path, dedent(source).lstrip("\n").encode())]


def test_license_header_split_by_blank_lines_is_one_license_with_its_blank_lines(tmp_path):
    source = (
        b"# -*- coding: utf-8 -*-\r\n# Copyright (C) 2009 The Libphonenumber Authors\r\n\r\n"
        b"# Licensed under the Apache License, Version 2.0\r\n"
        b"# you may not use this file except\r\n  \r\n"
        b"# http://www.apache.org/licenses/LICENSE-2.0\r\n\r\n"
        b"# https://github.com/google/libphonenumber\r\n\r\nfrom odoo import tools\r\n"
    )

    comments = _comments(tmp_path, source)

    assert [(c.line_start, c.line_end, c.extra["role"]) for c in comments] == [
        (1, 1, "directive"), (2, 7, "license"), (9, 9, "doc"),
    ]
    assert comments[1].extra["text"] == (
        "# Copyright (C) 2009 The Libphonenumber Authors\n\n"
        "# Licensed under the Apache License, Version 2.0\n# you may not use this file except\n"
        "  \n# http://www.apache.org/licenses/LICENSE-2.0"
    )


def test_a_constant_doc_after_a_license_header_stays_doc(tmp_path):
    roles = _roles(tmp_path, """
        # Part of Odoo. See LICENSE file for full copyright and licensing details.

        # The currencies supported by Xendit, in ISO 4217 format.
        SUPPORTED_CURRENCIES = ["IDR"]
    """)

    assert roles == [(1, 1, "license"), (3, 3, "doc")]


def test_a_directive_inside_a_license_header_stays_apart_and_splits_it(tmp_path):
    roles = _roles(tmp_path, """
        # Copyright 2020 Lead Inc.

        # pylint: disable=missing-docstring

        # Licensed under the MIT License.
        import os
    """)

    assert roles == [(1, 1, "license"), (3, 3, "directive"), (5, 5, "license")]


def test_comments_after_a_header_that_is_not_a_license_are_not_license(tmp_path):
    roles = _roles(tmp_path, """
        # Lead scoring helpers.

        # Copyright 2020 Lead Inc.
        import os
    """)

    assert roles == [(1, 1, "doc"), (3, 3, "doc")]


def test_each_license_word_makes_a_comment_after_the_header_join_it(tmp_path):
    words = [
        "Copyright 2020 Lead Inc.", "Licensed to you", "SPDX: 0BSD", "GNU Affero", "LGPL v3", "MIT",
        "Apache 2.0", "All rights reserved.",
    ]
    for word in words:
        roles = _roles(tmp_path, f"# Copyright 2019 Lead Inc.\n\n# {word}\nimport os\n")

        assert roles == [(1, 3, "license")], word
