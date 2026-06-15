# Databricks ↔ OneLake: Integration & Authentication

A two-part technical series on how Azure Databricks connects to Microsoft Fabric's **OneLake**, with runnable reference code for every authentication pattern.

> **TL;DR** — "Does Databricks work with OneLake?" is four integrations, not one. Your **compute model dictates your auth model**, and a storage firewall will hand you a 403 that blames the wrong identity. This repo maps the paths and gives you working code for each.

## The four paths at a glance

![Databricks and OneLake integration paths](diagrams/integration-paths.svg)

```mermaid
flowchart LR
    subgraph DBX["Azure Databricks"]
        UC["Unity Catalog"]
        CC["Classic / job cluster"]
        SL["Serverless compute"]
    end
    subgraph FAB["Microsoft Fabric"]
        OL["OneLake"]
    end
    OL -- "1 · Catalog federation — read in place<br/>auth: Access Connector managed identity" --> UC
    CC -- "2a · Write Delta (ABFS OAuth)<br/>auth: service principal" --> OL
    SL -- "2b · Write Delta (MSAL + deltalake)<br/>auth: service principal" --> OL
    UC -- "3 · UC mirroring — read-only sync into Fabric<br/>auth: delegated SP / user identity" --> OL
    OL <-. "4 · Shortcuts / zero-copy" .-> UC
```

## The series

| Part | Audience | What it covers |
|------|----------|----------------|
| [Part 1 — Architecture](posts/part-1-architecture.md) | Architects / decision-makers | The four integration paths, three identity types, a decision matrix, and the nuances that cause incidents |
| [Part 2 — Implementation](posts/part-2-implementation.md) | Data engineers | Working code for all three auth patterns + the firewall/403 fix |

## Authentication patterns (with code)

| Pattern | Compute | Code |
|---------|---------|------|
| Service principal + ABFS OAuth | Classic / job clusters | [`code/classic_cluster_abfs_oauth.py`](code/classic_cluster_abfs_oauth.py) |
| Service principal + MSAL token + `deltalake` | Serverless | [`code/serverless_msal_deltalake.py`](code/serverless_msal_deltalake.py) |
| Access Connector managed identity | Unity Catalog governed access | [`code/access_connector_external_location.sql`](code/access_connector_external_location.sql) |

See [`code/README.md`](code/README.md) for setup and how to run each sample.

## Repository layout

```
databricks-onelake-auth/
├── README.md                  # you are here
├── LICENSE                    # MIT
├── .gitignore
├── requirements.txt           # msal, deltalake, pandas (for the serverless path)
├── posts/
│   ├── part-1-architecture.md
│   └── part-2-implementation.md
├── code/
│   ├── README.md
│   ├── classic_cluster_abfs_oauth.py
│   ├── serverless_msal_deltalake.py
│   └── access_connector_external_location.sql
└── diagrams/
    ├── integration-paths.svg  # portable, renders anywhere
    └── integration-paths.mmd  # Mermaid source (renders inline on GitHub)
```

## The 30-second decision tree

1. **Which direction?** Fabric owns the data, Databricks reads it → catalog federation. Databricks owns it, Fabric reads it → mirroring. Databricks must persist into a Fabric lakehouse → you're writing.
2. **If writing, which compute?** Classic/job cluster → ABFS OAuth. Serverless → MSAL + `deltalake` (the ABFS config is blocked on serverless).
3. **Storage firewall in play?** Allow the **Workspace Identity** through it — even when you authenticate with a service principal, Fabric uses the workspace identity to cross the firewall.

## Status note

Native **write** support for OneLake from Databricks was still evolving as of mid-2026 (Microsoft tied timelines to FabCon, March 2026). Verify current support state for your region before designing around the write path. Sources are linked at the bottom of each post.

## License

[MIT](LICENSE) — code samples are illustrative; review before production use.
