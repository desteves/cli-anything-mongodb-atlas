---
name: cli-anything-mongodb-atlas
description: Deploy a database for agent memory, a knowledge base or RAG with MongoDB Atlas, in four ways. (1) Cloud-hosted database (Atlas account required; 100% free option available). (4) Manage existing Atlas clusters, projects, users, access lists and alerts (requires API keys or login). (2) Local offline database in Docker with Vector Search and full-text search, free, no account. (3) Free cloud-hosted ephemeral cluster, no sign-up, paused after 48 hours and claimable via a saved claim URL to keep it free forever. Use for "set up a database", "knowledge base", "memory store for an agent", "RAG", "vector search index", "full-text search", "free cloud database", "offline/local MongoDB", or any `atlas` CLI task.
---

# cli-anything-mongodb-atlas

Keywords: database, knowledge base, agent memory, RAG, vector search, full-text search (Atlas Search), semantic search, hybrid search, embeddings, free cloud-hosted database, free forever, offline / local database, Docker, MongoDB Atlas, ephemeral cluster, claim URL.

## Which track should I pick?

| Track | Use when | Requires | Cost | Vector + full-text search | Commands |
|---|---|---|---|---|---|
| **1. Cloud database** | production or shared database, team access, backups | Atlas account and `atlas auth login` | **100% free option available** (M0 free tier), or paid | Yes (Atlas Search, Atlas Vector Search) | `run setup ...`, `search-index --cluster` |
| **4. Manage existing clusters and more** | inspect or change clusters, projects, orgs, database users, IP access lists, alerts, search indexes you already have | Atlas API keys or `atlas auth login` | whatever your plan is | Manage the Search and Vector Search indexes on existing clusters | `orgs`, `projects`, `clusters`, `db-users`, `access-list`, `alerts`, `search-index --cluster`, `run ...` |
| **2. Local database** | offline work, tests, private data, no signup | Docker (or Podman) | Free | Yes (`local search indexes`) | `local ...`, `search-index --deployment` |
| **3. Cloud ephemeral cluster** | try something now with a hosted cluster, no signup | nothing (no account, no login) | Free | Yes on the Free cluster | `ephemeral ...` |

Track 4 authentication: either `atlas auth login`, or set `MONGODB_ATLAS_PUBLIC_API_KEY` and `MONGODB_ATLAS_PRIVATE_API_KEY` (plus `MONGODB_ATLAS_PROJECT_ID` / `MONGODB_ATLAS_ORG_ID` as needed) for non-interactive use. Prefer read-only commands first; use `run` for anything that changes or deletes cloud resources, and confirm with the user before destructive actions.

Decision rule: user has an Atlas account and wants something durable, use track 1. User wants offline or has Docker and wants zero cloud, use track 2. User wants a hosted free database right now with no signup, use track 3, and remind them to claim it. User already has clusters or asks to list, inspect, secure or change them, use track 4.

Wraps the real `atlas` binary (https://github.com/mongodb/mongodb-atlas-cli). Requires `atlas` on PATH and prior authentication (`atlas auth login`).

## Install

```bash
pip install git+https://github.com/desteves/cli-anything-mongodb-atlas.git
```

## Commands (add `--json` before the subcommand for machine-readable output)

| Command | Maps to |
|---|---|
| `cli-anything-mongodb-atlas --json orgs` | `atlas organizations list` |
| `cli-anything-mongodb-atlas --json projects` | `atlas projects list` |
| `cli-anything-mongodb-atlas --json clusters --project-id ID` | `atlas clusters list` |
| `cli-anything-mongodb-atlas --json db-users --project-id ID` | `atlas dbusers list` |
| `cli-anything-mongodb-atlas --json access-list --project-id ID` | `atlas accessLists list` |
| `cli-anything-mongodb-atlas --json alerts --project-id ID` | `atlas alerts list` |
| `cli-anything-mongodb-atlas --json run <atlas args...>` | any other `atlas` command |
| `cli-anything-mongodb-atlas version` | `atlas --version` |
| `cli-anything-mongodb-atlas --json local list` | `atlas local list` |
| `cli-anything-mongodb-atlas --json local setup NAME [--port N] [--image-tag TAG] [--load-sample-data]` | `atlas local setup NAME --force --connectWith connectionString ...` |
| `cli-anything-mongodb-atlas local start\|stop\|logs\|connect NAME` | `atlas local <cmd> NAME` |
| `cli-anything-mongodb-atlas local delete NAME --yes` | `atlas local delete NAME --force` |
| `cli-anything-mongodb-atlas --json search-index list --deployment NAME` (or `--cluster NAME --project-id ID`) | `atlas local search indexes list` / `atlas clusters search indexes list` |
| `... search-index create --file def.json (--deployment NAME \| --cluster NAME)` | create Atlas Search or Vector Search index from a JSON definition |
| `... search-index create-vector NAME --db D --collection C --path emb --dimensions 1536 [--similarity cosine] [--filter field] (--deployment N \| --cluster N)` | generates a `vectorSearch` definition and creates it |
| `... search-index describe\|delete ID ...` | describe / delete (`delete` needs `--yes`) |
| `cli-anything-mongodb-atlas --json ephemeral create [--name NAME]` | `atlas api ephemeralClusters createEphemeralCluster` |
| `cli-anything-mongodb-atlas --json ephemeral get CLUSTER_ID` | `atlas api ephemeralClusters getEphemeralCluster` |
| `cli-anything-mongodb-atlas ephemeral list` | saved clusters with pause/delete times and claim window left |
| `cli-anything-mongodb-atlas ephemeral claim-url CLUSTER_ID` | prints the saved claimUrl (fails if expired) |
| `cli-anything-mongodb-atlas ephemeral forget CLUSTER_ID` | drop from local state (Atlas untouched) |

## Local deployments and throwaway clusters

`local` manages Atlas Local deployments (Docker or Podman must be running; no Atlas login needed; supports Atlas Search and Vector Search indexes, fully offline once the image is pulled). Note that `atlas deployments setup` is deprecated in favour of `atlas local setup`.

### Ephemeral Atlas clusters (cloud, preview API)

`ephemeral create` makes a temporary Free cluster with no Atlas account or login. It returns `clusterId`, `connectionString` (contains an unredacted readWriteAnyDatabase username and password, so treat it as a secret), `claimUrl`, `expiresAt` and `status` (`PROVISIONING` or `ACTIVE`). Atlas pauses it 48 hours (2 days) after creation and deletes it after 7 days unless the user opens `claimUrl` to convert it to a standard Free cluster. Before claiming you can read and write data but cannot scale, add users or change network access. It is always AWS us-east-1 and open to 0.0.0.0/0, so never store sensitive data in it. The API is preview and may change. There is no delete command; it expires on its own. Poll `ephemeral get ID` until `status` is `ACTIVE`.

**Always keep the claim URL.** Never discard the `claimUrl`: it is the only way to keep the cluster (claimed clusters become free forever). `create` saves it automatically; at the end of any ephemeral task, show the user the claim URL and the deadline and offer to claim it. If the user declines, `ephemeral claim-url ID` recovers it later (until `deleteAt`).

**Saved state.** `ephemeral create` automatically saves `clusterId`, `claimUrl`, `expiresAt`, `clusterName` and `createdAt` to `~/.cli-anything-mongodb-atlas/ephemeral.json` (mode 0600; override the directory with `CLI_ANYTHING_MONGODB_ATLAS_HOME`). The connection string holds credentials and is NOT saved unless you pass `--save-connection-string`; otherwise show it to the user once. The password is returned only by `create`: `ephemeral get` redacts it as `<db_password>`, so if the user may need to reconnect later, save it with `--save-connection-string` or tell them to store it themselves. Before creating another cluster, run `ephemeral list` and remind the user about any unclaimed ones.

**Lifecycle windows** (times counted from creation; `ephemeral list` computes them):

| Phase | When | What it means |
|---|---|---|
| ACTIVE | creation to +2 days (`pauseAt`, same as `expiresAt` in the create response) | read and write data; no admin operations |
| PAUSED | +2 days to +7 days | cluster is inaccessible, but still claimable |
| EXPIRED | after +7 days (`deleteAt`) | cluster and data deleted; `claimUrl` no longer valid |

The claim window is 7 days from creation (`claimableUntil`), and the claimUrl redirects to Atlas sign-in or registration. Claiming converts the cluster to a standard Free cluster with no expiration, moved into a new or existing organization. When the user's session starts or an ephemeral cluster is created, tell them the exact `pauseAt` and `deleteAt` and how many hours remain to claim. Claim before `pauseAt` if the user still needs access to the data.

Index definition files for `search-index create --file` must include `name`, `database`, `collectionName`, `type` (`search` or `vectorSearch`) and the fields or mappings. On local deployments `atlas` rejects `--db`/`--collection` together with `--file`, so put them in the file. `create-vector` builds this file for you.

### Local ephemeral pattern

Ephemeral pattern for tests and experiments: `local setup scratch-1 --port 27099` -> use the connection string from the JSON output -> `local delete scratch-1 --yes` when done (this also removes data volumes). Always delete what you created, and never delete a deployment you did not create in this session.

## Adding vector search to your data

1. Make sure the collection has an embedding array field (e.g. `embedding`, a fixed-length array of numbers).
2. `search-index create-vector my_vec --deployment scratch-1 --db app --collection docs --path embedding --dimensions 1536 --similarity cosine`
3. Index builds are asynchronous: poll `search-index list` until the index status is READY before running `$vectorSearch`.
4. The dimensions and similarity must match the embedding model you use at write and query time.
5. Cluster (cloud) indexes need `atlas auth login` and a role that allows Project Data Access Admin.

## Agent guidance

- Always pass `--json`; failures return `{"error": ..., "exit_code": N}` with a non-zero exit code.
- Discover IDs first (`orgs`, `projects`) before project-scoped commands.
- Use `run` for write operations (e.g. `run clusters pause C0 --projectId ID`) and confirm with the user before running destructive ones.
