# cli-anything-mongodb-atlas

[CLI-Anything](https://github.com/HKUDS/CLI-Anything) harness for the [MongoDB Atlas CLI](https://github.com/mongodb/mongodb-atlas-cli). Thin, JSON-first wrapper around the `atlas` binary for setting up a **database / knowledge base / agent memory / RAG store** with **vector search and full-text search**, in four ways:

| Track | Needs | Notes |
|---|---|---|
| Cloud-hosted database | Atlas account (`atlas auth login`) | 100% free option available (M0), or paid |
| Local offline database | Docker | Free, Vector Search + full-text search, no account |
| Cloud ephemeral cluster | nothing | Free, paused after 48 h, deleted after 7 days unless claimed; the claim URL is saved locally so you can claim it later and keep it free forever |
| Manage existing clusters and more | Atlas API keys or `atlas auth login` | Orgs, projects, clusters, database users, IP access lists, alerts, search indexes; any other `atlas` command via `run` |

```bash
pip install git+https://github.com/desteves/cli-anything-mongodb-atlas.git
cli-anything-mongodb-atlas --json projects
```

Requires `atlas` on PATH (`brew install mongodb-atlas-cli`) and `atlas auth login`. See `cli_anything/mongodb_atlas/skills/SKILL.md`.

Tests: `pip install -e .[dev] && pytest cli_anything/mongodb_atlas/tests -v`

Licensed under Apache-2.0 (same as the upstream Atlas CLI). See `LICENSE`.
