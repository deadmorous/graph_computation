import os
import subprocess

import _ca_gold_pan as core

from ca_gold_pan.cli import main


def test_metric_names():
    names = core.metric_names()
    assert "activity" in names
    assert len(names) == len(set(names))


def test_version(capsys):
    assert main(["version"]) == 0
    assert capsys.readouterr().out.strip() == core.code_version()


def test_launcher():
    launcher = os.environ.get("CA_GOLD_PAN_LAUNCHER")
    if launcher is None:
        return
    out = subprocess.run([launcher, "metrics"], check=True, capture_output=True, text=True)
    assert out.stdout.split() == core.metric_names()
