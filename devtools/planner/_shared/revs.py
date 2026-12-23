"""The prelude of the planner oracles' dump programs.

The oracles (``menu_canon``, ``menu_diff``, ``plan_fingerprints``) run the
same dump against the working tree and a ``git archive`` of an older rev, so
each dump must import ``endury`` from its own directory.
"""

from __future__ import annotations

#: Prelude for the oracles' ``python -c`` dump programs: asserts ``endury``
#: resolved from the current directory, not from an installed copy.
PACKAGE_PRELUDE = """
import os
import endury
assert os.path.abspath(endury.__file__).startswith(os.getcwd()), (
    "endury resolved outside the dump directory: " + endury.__file__
)
"""
