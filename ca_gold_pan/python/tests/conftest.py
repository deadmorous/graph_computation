"""pytest options of the ca_gold_pan suite."""


def pytest_addoption(parser):
    parser.addoption("--update-golden", action="store_true",
                     help="rewrite tests/golden/records.jsonl from the current code (do this "
                          "only for an intended change of metric values; see test_golden.py)")
