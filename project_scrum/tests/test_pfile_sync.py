# -*- coding: utf-8 -*-
# Copyright (C) 2026 Vertel Sverige AB (<https://vertel.se>).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Repository-level guard: p-file sources must match their generated files.

This is the belt to the pre-commit hook's braces. The hook only compares the
expansion of what is STAGED, so it cannot catch the opposite defect: someone
edits the generated `.py` and leaves the `.p.py` behind. That happened in
odoo-hr 96b6b1c, where a test was added to `tests/__init__.py` but not to
`tests/__init__.p.py` — the next regeneration would have dropped it from the
suite without a single error.

The check itself lives in scripts/check_pfile_sync.py so it can also be run
standalone:

    python3 scripts/check_pfile_sync.py
"""

import importlib.util
import os

from odoo.tests.common import BaseCase


def _load_checker(module_root):
    """Load scripts/check_pfile_sync.py by path.

    It is not a package module and must not be imported through Odoo's addon
    loader, so it is loaded directly from its file.
    """
    path = os.path.join(module_root, '..', 'scripts', 'check_pfile_sync.py')
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location('check_pfile_sync', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestPfileSync(BaseCase):
    """A p-file and its generated branch file must not drift apart."""

    def setUp(self):
        super().setUp()
        # .../<module>/tests/ -> repo root is two levels up from tests
        self.module_root = os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))
        self.checker = _load_checker(self.module_root)

    def test_checker_is_present(self):
        """The gate script must exist; without it the rule is unenforced."""
        self.assertIsNotNone(
            self.checker,
            "scripts/check_pfile_sync.py is missing — the p-file sync gate "
            "cannot run. Do not remove it.",
        )

    def test_repository_root_is_a_git_repo(self):
        """The checker needs git to enumerate tracked files."""
        root = self.checker.find_repo_root(self.module_root)
        self.assertIsNotNone(
            root,
            "Could not find a git repository above %s. The p-file check "
            "cannot enumerate tracked files." % self.module_root,
        )

    def test_no_divergence(self):
        """Fail when a version-neutral p-file differs from its branch file.

        A p-file with preprocessor directives is expected to differ (each
        branch holds that version's evaluated result) and is not a failure.
        A p-file without directives preprocesses to itself, so any difference
        means one side was edited alone and the next regeneration will revert
        it.
        """
        root = self.checker.find_repo_root(self.module_root)
        if root is None:
            self.skipTest('not a git repository')

        pairs, divergences, orphans, version_specific = self.checker.check_repo(
            root, quiet=True)

        if divergences or orphans:
            lines = []
            for pfile, branch, _diff in divergences:
                lines.append(
                    '  %s has diverged from %s\n'
                    '    apply the change to BOTH files in the same commit'
                    % (pfile, branch))
            for pfile, branch in orphans:
                lines.append(
                    '  %s has no tracked generated file %s\n'
                    '    the generated file must be committed alongside it'
                    % (pfile, branch))
            self.fail(
                'p-file sync: %d divergence(s), %d orphan(s) in %s\n%s\n'
                'Run: python3 scripts/check_pfile_sync.py'
                % (len(divergences), len(orphans), root, '\n'.join(lines)))

        # `check_repo` returns COUNTS here, not lists.
        self.assertGreaterEqual(pairs, 0)
        self.assertGreaterEqual(version_specific, 0)
