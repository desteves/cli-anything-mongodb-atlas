"""E2E tests; require the real `atlas` binary (read-only, no auth needed)."""
import shutil

import pytest
from click.testing import CliRunner

from cli_anything.mongodb_atlas.cli import cli

pytestmark = pytest.mark.skipif(shutil.which("atlas") is None, reason="atlas not installed")


def test_version():
    r = CliRunner().invoke(cli, ["version"])
    assert r.exit_code == 0
    assert "atlascli version" in r.output


def test_run_help():
    r = CliRunner().invoke(cli, ["run", "clusters", "list", "--help"])
    assert r.exit_code == 0
    assert "atlas clusters list" in r.output  # real atlas help, not the wrapper's own usage
