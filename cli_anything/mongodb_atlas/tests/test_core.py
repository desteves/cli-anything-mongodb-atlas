import json
import subprocess

import pytest
from click.testing import CliRunner

from cli_anything.mongodb_atlas import cli as mod


@pytest.fixture
def fake_atlas(monkeypatch):
    calls = []
    monkeypatch.setattr(mod.shutil, "which", lambda _: "/fake/atlas")

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout='{"results": []}\n', stderr="")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    return calls


def test_clusters_json_adds_output_and_project(fake_atlas):
    r = CliRunner().invoke(mod.cli, ["--json", "clusters", "--project-id", "abc"])
    assert r.exit_code == 0
    assert json.loads(r.output) == {"results": []}
    assert fake_atlas[0] == ["/fake/atlas", "clusters", "list", "--projectId", "abc", "--output", "json"]


def test_projects_no_project_flag(fake_atlas):
    CliRunner().invoke(mod.cli, ["projects"])
    assert fake_atlas[0] == ["/fake/atlas", "projects", "list"]


def test_run_passthrough(fake_atlas):
    r = CliRunner().invoke(mod.cli, ["--json", "run", "clusters", "describe", "C0"])
    assert r.exit_code == 0
    assert fake_atlas[0][1:4] == ["clusters", "describe", "C0"]


def test_missing_binary(monkeypatch):
    monkeypatch.setattr(mod.shutil, "which", lambda _: None)
    r = CliRunner().invoke(mod.cli, ["projects"])
    assert r.exit_code != 0 and "atlas" in r.output


def test_error_json(monkeypatch):
    monkeypatch.setattr(mod.shutil, "which", lambda _: "/fake/atlas")
    monkeypatch.setattr(mod.subprocess, "run",
                        lambda c, **k: subprocess.CompletedProcess(c, 1, stdout="", stderr="not logged in"))
    r = CliRunner().invoke(mod.cli, ["--json", "orgs"])
    assert r.exit_code == 1
    assert json.loads(r.output)["error"] == "not logged in"


def test_local_setup_args(fake_atlas):
    r = CliRunner().invoke(mod.cli, ["--json", "local", "setup", "dev1", "--port", "27099"])
    assert r.exit_code == 0
    assert fake_atlas[0][1:] == ["local", "setup", "dev1", "--force", "--connectWith", "connectionString",
                                 "--loadSampleData", "false", "--port", "27099", "--output", "json"]


def test_local_delete_requires_yes(fake_atlas):
    r = CliRunner().invoke(mod.cli, ["local", "delete", "dev1"])
    assert r.exit_code != 0 and not fake_atlas
    r = CliRunner().invoke(mod.cli, ["local", "delete", "dev1", "--yes"])
    assert r.exit_code == 0 and fake_atlas[0][1:4] == ["local", "delete", "dev1"]


def test_vector_definition():
    d = mod.vector_index_definition("v", "db", "c", "emb", 1536, "cosine", ("genre",))
    assert d["type"] == "vectorSearch"
    assert d["fields"][0] == {"type": "vector", "path": "emb", "numDimensions": 1536, "similarity": "cosine"}
    assert d["fields"][1] == {"type": "filter", "path": "genre"}


def test_create_vector_local(fake_atlas):
    r = CliRunner().invoke(mod.cli, ["--json", "search-index", "create-vector", "v1", "--deployment", "dev1",
                                     "--db", "app", "--collection", "docs", "--path", "emb", "--dimensions", "8",
                                     "--no-create-collection"])
    assert r.exit_code == 0, r.output
    c = fake_atlas[0]
    assert c[1:6] == ["local", "search", "indexes", "create", "--deploymentName"]
    assert "--file" in c and "--db" not in c and "--collection" not in c  # atlas rejects them with --file
    assert json.load(open(c[c.index("--file") + 1]))["database"] == "app"


def test_search_index_needs_one_target(fake_atlas):
    r = CliRunner().invoke(mod.cli, ["search-index", "list"])
    assert r.exit_code != 0 and not fake_atlas
    r = CliRunner().invoke(mod.cli, ["search-index", "delete", "ID", "--deployment", "d"])
    assert r.exit_code != 0 and not fake_atlas


@pytest.fixture
def eph(monkeypatch, tmp_path):
    monkeypatch.setenv("CLI_ANYTHING_MONGODB_ATLAS_HOME", str(tmp_path))
    monkeypatch.setattr(mod.shutil, "which", lambda _: "/fake/atlas")
    calls = []
    body = {"clusterId": "c1", "claimUrl": "https://x/claim", "expiresAt": "2030-01-03T00:00:00Z",
            "connectionString": "mongodb+srv://u:p@h", "status": "ACTIVE"}
    monkeypatch.setattr(mod.subprocess, "run", lambda cmd, **k: (calls.append(cmd),
                        subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(body), stderr=""))[1])
    return calls, tmp_path


def test_ephemeral_create_saves_claim_without_secret(eph):
    calls, home = eph
    r = CliRunner().invoke(mod.cli, ["--json", "ephemeral", "create", "--name", "demo-1"])
    assert r.exit_code == 0, r.output
    c = calls[0]
    assert c[1:4] == ["api", "ephemeralClusters", "createEphemeralCluster"]
    assert json.load(open(c[c.index("--file") + 1])) == {"clusterName": "demo-1"}
    saved = json.loads((home / "ephemeral.json").read_text())["c1"]
    assert saved["claimUrl"] == "https://x/claim" and "connectionString" not in saved
    assert oct((home / "ephemeral.json").stat().st_mode & 0o777) == "0o600"
    assert CliRunner().invoke(mod.cli, ["ephemeral", "claim-url", "c1"]).output.strip() == "https://x/claim"


def test_save_connection_string_opt_in(eph):
    _, home = eph
    CliRunner().invoke(mod.cli, ["ephemeral", "create", "--save-connection-string"])
    assert json.loads((home / "ephemeral.json").read_text())["c1"]["connectionString"]


def test_window_states():
    from datetime import datetime, timezone
    rec = {"createdAt": "2030-01-01T00:00:00+00:00", "expiresAt": "2030-01-03T00:00:00Z"}
    d = lambda day: datetime(2030, 1, day, 1, tzinfo=timezone.utc)
    assert mod.describe_window(rec, d(2))["lifecycle"] == "ACTIVE"
    assert mod.describe_window(rec, d(4))["lifecycle"] == "PAUSED"
    w = mod.describe_window(rec, d(9))
    assert w["lifecycle"] == "EXPIRED" and w["claimWindowRemainingHours"] == 0
    assert mod.describe_window(rec, d(2))["deleteAt"].startswith("2030-01-08")


def test_claim_url_expired_and_unknown(eph):
    _, home = eph
    mod.save_state({"old": {"clusterId": "old", "claimUrl": "u", "createdAt": "2020-01-01T00:00:00+00:00"}})
    assert CliRunner().invoke(mod.cli, ["ephemeral", "claim-url", "old"]).exit_code != 0
    assert CliRunner().invoke(mod.cli, ["ephemeral", "claim-url", "nope"]).exit_code != 0


def test_ephemeral_bad_name(fake_atlas):
    r = CliRunner().invoke(mod.cli, ["ephemeral", "create", "--name", "-bad"])
    assert r.exit_code != 0 and not fake_atlas


def test_ephemeral_get(fake_atlas):
    CliRunner().invoke(mod.cli, ["--json", "ephemeral", "get", "abc123"])
    assert fake_atlas[0][1:6] == ["api", "ephemeralClusters", "getEphemeralCluster", "--clusterId", "abc123"]


def test_json_flag_on_local_commands(eph, monkeypatch):
    _, home = eph
    mod.save_state({"c1": {"clusterId": "c1", "claimUrl": "u", "createdAt": "2999-01-01T00:00:00+00:00"}})
    r = CliRunner().invoke(mod.cli, ["--json", "ephemeral", "list"])
    assert json.loads(r.output)[0]["lifecycle"] == "ACTIVE"
    r = CliRunner().invoke(mod.cli, ["--json", "ephemeral", "claim-url", "c1"])
    assert json.loads(r.output)["claimUrl"] == "u"
    r = CliRunner().invoke(mod.cli, ["--json", "ephemeral", "forget", "c1"])
    assert json.loads(r.output)["forgotten"] is True


def test_run_forwards_help_flag(fake_atlas):
    r = CliRunner().invoke(mod.cli, ["run", "clusters", "list", "--help"])
    assert r.exit_code == 0
    assert fake_atlas[0][1:] == ["clusters", "list", "--help"]


def test_create_vector_creates_missing_local_collection(monkeypatch):
    calls = []
    monkeypatch.setattr(mod.shutil, "which", lambda n: f"/fake/{n}")

    def fake_run(cmd, **kw):
        calls.append(cmd)
        out = '{"connection_string": "mongodb://127.0.0.1:27099/?directConnection=true"}' if "connect" in cmd else "{}"
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    r = CliRunner().invoke(mod.cli, ["--json", "search-index", "create-vector", "v1", "--deployment", "dev1",
                                     "--db", "app", "--collection", "docs", "--path", "emb", "--dimensions", "8"])
    assert r.exit_code == 0, r.output
    assert calls[0][1:3] == ["local", "connect"]
    assert calls[1][0] == "/fake/mongosh" and "createCollection" in calls[1][-1]
    assert calls[2][1:5] == ["local", "search", "indexes", "create"]


def test_create_vector_without_mongosh_fails_clearly(monkeypatch):
    monkeypatch.setattr(mod.shutil, "which", lambda n: "/fake/atlas" if n == "atlas" else None)
    r = CliRunner().invoke(mod.cli, ["search-index", "create-vector", "v1", "--deployment", "d",
                                     "--db", "a", "--collection", "c", "--path", "e", "--dimensions", "8"])
    assert r.exit_code != 0 and "mongosh" in r.output
