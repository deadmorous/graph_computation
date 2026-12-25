"""pytest options of the ca_gold_pan suite."""


def pytest_addoption(parser):
    parser.addoption("--update-golden", action="store_true",
                     help="rewrite tests/golden/records.jsonl from the current code (do this "
                          "only for an intended change of metric values; see test_golden.py)")


import pytest

import _ca_gold_pan as core

from ca_gold_pan import revision


@pytest.fixture(autouse=True)
def clean_revision(monkeypatch):
    """Scans in tests run from whatever the working tree is: the revision check (see
    test_revision.py, which tests the real one) reports a clean revision."""
    monkeypatch.setattr(revision, "check",
                        lambda repo=None, code_version=None: revision.Revision(
                            core.code_version(), "test", []))
