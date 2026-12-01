"""CLI-Anything harness for the MongoDB Atlas CLI (`atlas`).

Wraps the real `atlas` binary. Every command emits JSON when --json is set
(maps to `atlas ... --output json`).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import click

INSTALL_HINT = (
    "The `atlas` binary was not found on PATH. Install it from "
    "https://github.com/mongodb/mongodb-atlas-cli (e.g. `brew install mongodb-atlas-cli`)."
)


def atlas_bin() -> str:
    path = shutil.which("atlas")
    if not path:
        raise click.ClickException(INSTALL_HINT)
    return path


def build_args(args: list[str], json_out: bool, project_id: str | None = None) -> list[str]:
    cmd = [atlas_bin(), *args]
    if project_id:
        cmd += ["--projectId", project_id]
    if json_out and "--output" not in args and "-o" not in args:
        cmd += ["--output", "json"]
    return cmd


def run_atlas(args: list[str], json_out: bool, project_id: str | None = None) -> int:
    proc = subprocess.run(build_args(args, json_out, project_id), capture_output=True, text=True)
    if proc.returncode != 0:
        if json_out:
            click.echo(json.dumps({"error": (proc.stderr or proc.stdout).strip(),
                                   "exit_code": proc.returncode}))
        else:
            click.echo((proc.stderr or proc.stdout).rstrip(), err=True)
        return proc.returncode
    click.echo(proc.stdout.rstrip())
    return 0


@click.group()
@click.option("--json", "json_out", is_flag=True, help="Machine-readable JSON output.")
@click.pass_context
def cli(ctx: click.Context, json_out: bool) -> None:
    """Agent-friendly wrapper around the MongoDB Atlas CLI."""
    ctx.obj = {"json": json_out}


@cli.command()
@click.pass_context
def version(ctx: click.Context) -> None:
    """Show the installed atlas CLI version."""
    proc = subprocess.run([atlas_bin(), "--version"], capture_output=True, text=True)
    out = proc.stdout.strip()
    if ctx.obj["json"]:
        first = out.splitlines()[0] if out else ""
        click.echo(json.dumps({"version": first.split(":", 1)[-1].strip(), "raw": out,
                               "exit_code": proc.returncode}))
    else:
        click.echo(out or proc.stderr.strip())
    sys.exit(proc.returncode)


def _list_cmd(name: str, atlas_args: list[str], needs_project: bool, doc: str) -> None:
    @cli.command(name, help=doc)
    @click.option("--project-id", default=None, help="Atlas project ID.")
    @click.pass_context
    def _cmd(ctx: click.Context, project_id: str | None) -> None:
        sys.exit(run_atlas(atlas_args, ctx.obj["json"], project_id if needs_project else None))


_list_cmd("orgs", ["organizations", "list"], False, "List organizations.")
_list_cmd("projects", ["projects", "list"], False, "List projects.")
_list_cmd("clusters", ["clusters", "list"], True, "List clusters in a project.")
_list_cmd("db-users", ["dbusers", "list"], True, "List database users in a project.")
_list_cmd("access-list", ["accessLists", "list"], True, "List IP access list entries.")
_list_cmd("alerts", ["alerts", "list"], True, "List alerts in a project.")


@cli.group()
def local() -> None:
    """Manage local (Docker) Atlas deployments via `atlas local`. Requires Docker/Podman."""


@local.command("list")
@click.pass_context
def local_list(ctx: click.Context) -> None:
    """List local deployments."""
    sys.exit(run_atlas(["local", "list"], ctx.obj["json"]))


@local.command("setup")
@click.argument("name")
@click.option("--port", type=int, default=None, help="Port for client connections.")
@click.option("--image-tag", default=None, help="Image tag, e.g. latest, 8.2.")
@click.option("--load-sample-data/--no-load-sample-data", default=False)
@click.pass_context
def local_setup(ctx: click.Context, name: str, port: int | None, image_tag: str | None,
                load_sample_data: bool) -> None:
    """Create a local deployment non-interactively (--force, connectionString)."""
    args = ["local", "setup", name, "--force", "--connectWith", "connectionString",
            "--loadSampleData", "true" if load_sample_data else "false"]
    if port:
        args += ["--port", str(port)]
    if image_tag:
        args += ["--imageTag", image_tag]
    sys.exit(run_atlas(args, ctx.obj["json"]))


for _name, _doc in (("start", "Start a local deployment."), ("stop", "Stop (pause) a local deployment."),
                    ("logs", "Get local deployment logs."), ("connect", "Connect to a local deployment.")):
    def _make(n: str, d: str) -> None:
        @local.command(n, help=d)
        @click.argument("name")
        @click.pass_context
        def _c(ctx: click.Context, name: str) -> None:
            sys.exit(run_atlas(["local", n, name], ctx.obj["json"]))
    _make(_name, _doc)


@local.command("delete")
@click.argument("name")
@click.option("--yes", is_flag=True, help="Required: skip confirmation (also deletes local data volumes).")
@click.pass_context
def local_delete(ctx: click.Context, name: str, yes: bool) -> None:
    """Delete a local deployment and its data volumes."""
    if not yes:
        raise click.ClickException("Refusing to delete without --yes.")
    sys.exit(run_atlas(["local", "delete", name, "--force"], ctx.obj["json"]))


def vector_index_definition(name: str, database: str, collection: str, path: str,
                            dimensions: int, similarity: str, filters: tuple[str, ...] = ()) -> dict:
    fields = [{"type": "vector", "path": path, "numDimensions": dimensions, "similarity": similarity}]
    fields += [{"type": "filter", "path": f} for f in filters]
    return {"name": name, "database": database, "collectionName": collection,
            "type": "vectorSearch", "fields": fields}


def local_connection_string(deployment: str) -> str:
    proc = subprocess.run([atlas_bin(), "local", "connect", deployment, "--connectWith",
                           "connectionString", "--output", "json"], capture_output=True, text=True)
    try:
        return json.loads(proc.stdout)["connection_string"]
    except (ValueError, KeyError, TypeError):
        raise click.ClickException(f"Could not get connection string for {deployment}: "
                                   f"{(proc.stderr or proc.stdout).strip()}")


def ensure_local_collection(deployment: str, db: str, collection: str) -> None:
    """Atlas requires the collection to exist before creating a search index; create it if missing."""
    mongosh = shutil.which("mongosh")
    if not mongosh:
        raise click.ClickException(
            f"Collection {db}.{collection} must exist before indexing and `mongosh` was not found to create it. "
            "Install mongosh or create the collection yourself, or pass --no-create-collection.")
    script = (f"const d=db.getSiblingDB({json.dumps(db)});"
              f"if(!d.getCollectionNames().includes({json.dumps(collection)})) d.createCollection({json.dumps(collection)});")
    proc = subprocess.run([mongosh, local_connection_string(deployment), "--quiet", "--eval", script],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise click.ClickException(f"Failed to create {db}.{collection}: {(proc.stderr or proc.stdout).strip()}")


def _target(deployment: str | None, cluster: str | None, sub: list[str], project_id: str | None):
    """Build args for a local deployment (--deployment) or cloud cluster (--cluster)."""
    if bool(deployment) == bool(cluster):
        raise click.UsageError("Pass exactly one of --deployment (local) or --cluster (Atlas).")
    if deployment:
        return ["local", "search", "indexes", *sub, "--deploymentName", deployment], None
    return ["clusters", "search", "indexes", *sub, "--clusterName", cluster], project_id


@cli.group("search-index")
def search_index() -> None:
    """Atlas Search / Vector Search indexes on a local deployment or Atlas cluster."""


_target_opts = [
    click.option("--deployment", default=None, help="Local deployment name."),
    click.option("--cluster", default=None, help="Atlas cluster name."),
    click.option("--project-id", default=None, help="Atlas project ID (cluster only)."),
]


def _with_target(f):
    for o in reversed(_target_opts):
        f = o(f)
    return f


@search_index.command("list")
@_with_target
@click.option("--db", default=None)
@click.option("--collection", default=None)
@click.pass_context
def si_list(ctx, deployment, cluster, project_id, db, collection) -> None:
    """List search indexes (cluster listing requires --db and --collection)."""
    args, pid = _target(deployment, cluster, ["list"], project_id)
    if db:
        args += ["--db", db]
    if collection:
        args += ["--collection", collection]
    sys.exit(run_atlas(args, ctx.obj["json"], pid))


@search_index.command("create")
@_with_target
@click.option("--file", "file_", required=True, type=click.Path(exists=True, dir_okay=False),
              help="JSON index definition file.")
@click.option("--name", default=None, help="Index name (if not in the file).")
@click.pass_context
def si_create(ctx, deployment, cluster, project_id, file_, name) -> None:
    """Create a search or vector search index from a JSON definition file."""
    sub = ["create"] + ([name] if name else [])
    args, pid = _target(deployment, cluster, sub, project_id)
    args += ["--file", file_]  # file must include database and collectionName; atlas rejects --db/--collection with --file
    sys.exit(run_atlas(args, ctx.obj["json"], pid))


@search_index.command("create-vector")
@_with_target
@click.argument("name")
@click.option("--db", required=True)
@click.option("--collection", required=True)
@click.option("--path", required=True, help="Document field holding the embedding array.")
@click.option("--dimensions", required=True, type=int, help="Embedding length (e.g. 1536).")
@click.option("--similarity", type=click.Choice(["cosine", "euclidean", "dotProduct"]), default="cosine")
@click.option("--filter", "filters", multiple=True, help="Extra filter field path (repeatable).")
@click.option("--create-collection/--no-create-collection", default=True,
              help="Local only: create the collection first if missing (needs mongosh). Default on.")
@click.pass_context
def si_create_vector(ctx, deployment, cluster, project_id, name, db, collection, path,
                     dimensions, similarity, filters, create_collection) -> None:
    """Create a vector search index without hand-writing the JSON."""
    import tempfile
    definition = vector_index_definition(name, db, collection, path, dimensions, similarity, filters)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(definition, fh)
    args, pid = _target(deployment, cluster, ["create"], project_id)
    if deployment and create_collection:
        ensure_local_collection(deployment, db, collection)
    args += ["--file", fh.name]  # the definition already holds database + collection
    sys.exit(run_atlas(args, ctx.obj["json"], pid))


@search_index.command("describe")
@_with_target
@click.argument("index_id")
@click.pass_context
def si_describe(ctx, deployment, cluster, project_id, index_id) -> None:
    """Describe a search index by ID."""
    args, pid = _target(deployment, cluster, ["describe", index_id], project_id)
    sys.exit(run_atlas(args, ctx.obj["json"], pid))


@search_index.command("delete")
@_with_target
@click.argument("index_id")
@click.option("--yes", is_flag=True, help="Required to confirm deletion.")
@click.pass_context
def si_delete(ctx, deployment, cluster, project_id, index_id, yes) -> None:
    """Delete a search index by ID."""
    if not yes:
        raise click.ClickException("Refusing to delete without --yes.")
    args, pid = _target(deployment, cluster, ["delete", index_id, "--force"], project_id)
    sys.exit(run_atlas(args, ctx.obj["json"], pid))


@cli.group()
def ephemeral() -> None:
    """Atlas Ephemeral clusters (preview): temporary Free clusters, no account needed.

    Paused after 2 days, deleted after 7 unless claimed via the returned claimUrl.
    """


PAUSE_AFTER = timedelta(days=2)
DELETE_AFTER = timedelta(days=7)


def state_path() -> Path:
    base = os.environ.get("CLI_ANYTHING_MONGODB_ATLAS_HOME") or str(Path.home() / ".cli-anything-mongodb-atlas")
    return Path(base) / "ephemeral.json"


def load_state() -> dict:
    p = state_path()
    return json.loads(p.read_text()) if p.exists() else {}


def save_state(state: dict) -> None:
    p = state_path()
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    p.write_text(json.dumps(state, indent=2))
    p.chmod(0o600)


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def describe_window(rec: dict, now: datetime | None = None) -> dict:
    """Compute lifecycle info: paused after 2 days, deleted/unclaimable after 7 days."""
    now = now or datetime.now(timezone.utc)
    created = _parse(rec["createdAt"])
    pause_at = _parse(rec["expiresAt"]) if rec.get("expiresAt") else created + PAUSE_AFTER
    delete_at = created + DELETE_AFTER
    if now >= delete_at:
        status = "EXPIRED"
    elif now >= pause_at:
        status = "PAUSED"
    else:
        status = "ACTIVE"
    return {**rec, "pauseAt": pause_at.isoformat(), "deleteAt": delete_at.isoformat(),
            "claimableUntil": delete_at.isoformat(), "lifecycle": status,
            "claimWindowRemainingHours": max(0, round((delete_at - now).total_seconds() / 3600, 1))}


@ephemeral.command("create")
@click.option("--name", default=None, help="Cluster label (letters, digits, hyphens; default Cluster0).")
@click.option("--save-connection-string", is_flag=True,
              help="Also store the connection string (contains credentials) in the local state file.")
@click.pass_context
def ephemeral_create(ctx: click.Context, name: str | None, save_connection_string: bool) -> None:
    """Create an ephemeral cluster and save its clusterId/claimUrl locally for later claiming.

    Lifecycle: paused 2 days after creation, deleted 7 days after creation unless claimed.
    """
    import re
    import tempfile
    if name and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]*", name):
        raise click.BadParameter("must match ^[a-zA-Z0-9][a-zA-Z0-9-]*$", param_hint="--name")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump({"clusterName": name} if name else {}, fh)
    proc = subprocess.run(build_args(["api", "ephemeralClusters", "createEphemeralCluster", "--file", fh.name],
                                     True), capture_output=True, text=True)
    if proc.returncode != 0:
        click.echo(json.dumps({"error": (proc.stderr or proc.stdout).strip(), "exit_code": proc.returncode}))
        sys.exit(proc.returncode)
    resp = json.loads(proc.stdout)
    rec = {k: resp.get(k) for k in ("clusterId", "claimUrl", "expiresAt")}
    rec["clusterName"] = name or "Cluster0"
    rec["createdAt"] = datetime.now(timezone.utc).isoformat()
    if save_connection_string:
        rec["connectionString"] = resp.get("connectionString")
    state = load_state()
    state[rec["clusterId"]] = rec
    save_state(state)
    out = {**resp, "saved": True, "stateFile": str(state_path()), **{
        k: v for k, v in describe_window(rec).items()
        if k in ("pauseAt", "deleteAt", "claimableUntil", "claimWindowRemainingHours")}}
    click.echo(json.dumps(out, indent=2))


@ephemeral.command("list")
@click.pass_context
def ephemeral_list(ctx: click.Context) -> None:
    """List saved ephemeral clusters with pause/delete times and claim window remaining."""
    items = [describe_window(r) for r in load_state().values()]
    if ctx.obj["json"]:
        click.echo(json.dumps(items, indent=2))
        return
    if not items:
        click.echo("No saved ephemeral clusters.")
    for i in items:
        click.echo(f"{i['clusterId']}  {i['lifecycle']}  pause {i['pauseAt']}  delete {i['deleteAt']}  "
                   f"claim window left {i['claimWindowRemainingHours']}h")


@ephemeral.command("claim-url")
@click.argument("cluster_id")
@click.pass_context
def ephemeral_claim_url(ctx: click.Context, cluster_id: str) -> None:
    """Print the saved claimUrl (errors if expired or unknown)."""
    rec = load_state().get(cluster_id)
    if not rec:
        raise click.ClickException(f"No saved ephemeral cluster {cluster_id}. Run `ephemeral list`.")
    info = describe_window(rec)
    if info["lifecycle"] == "EXPIRED":
        raise click.ClickException(f"Cluster {cluster_id} was deleted at {info['deleteAt']}; claim window closed.")
    if ctx.obj["json"]:
        click.echo(json.dumps({"clusterId": cluster_id, "claimUrl": rec["claimUrl"],
                               "claimableUntil": info["claimableUntil"], "lifecycle": info["lifecycle"]}))
    else:
        click.echo(rec["claimUrl"])


@ephemeral.command("forget")
@click.argument("cluster_id")
@click.pass_context
def ephemeral_forget(ctx: click.Context, cluster_id: str) -> None:
    """Remove a cluster from the local state file (does not touch Atlas)."""
    state = load_state()
    removed = state.pop(cluster_id, None) is not None
    save_state(state)
    click.echo(json.dumps({"clusterId": cluster_id, "forgotten": removed}) if ctx.obj["json"]
               else ("Forgot " if removed else "Not found: ") + cluster_id)


@ephemeral.command("get")
@click.argument("cluster_id")
@click.pass_context
def ephemeral_get(ctx: click.Context, cluster_id: str) -> None:
    """Get status/details of an ephemeral cluster."""
    sys.exit(run_atlas(["api", "ephemeralClusters", "getEphemeralCluster", "--clusterId", cluster_id],
                       ctx.obj["json"]))


@cli.command(context_settings={"ignore_unknown_options": True, "help_option_names": []})
@click.argument("atlas_args", nargs=-1, type=click.UNPROCESSED, required=True)
@click.pass_context
def run(ctx: click.Context, atlas_args: tuple[str, ...]) -> None:
    """Pass any arguments straight to `atlas` (e.g. run clusters describe MyCluster)."""
    sys.exit(run_atlas(list(atlas_args), ctx.obj["json"]))


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
