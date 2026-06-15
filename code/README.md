# Code samples

Runnable reference implementations for the three OneLake authentication patterns.
Full explanation lives in [Part 2 — Implementation](../posts/part-2-implementation.md).

## Files

| File | Pattern | Compute |
|------|---------|---------|
| `classic_cluster_abfs_oauth.py` | Service principal + ABFS OAuth | Classic / job clusters |
| `serverless_msal_deltalake.py` | Service principal + MSAL token + `deltalake` | Serverless |
| `access_connector_external_location.sql` | Access Connector managed identity | Unity Catalog governed access |

## Setup

All paths target the OneLake ABFS endpoint:

```
abfss://<workspace-id>@onelake.dfs.fabric.microsoft.com/<lakehouse-id>.lakehouse/Tables/<table>
```

`<workspace-id>` and `<lakehouse-id>` accept the GUIDs or the display names.

**Service principal (Patterns 1 & 2):** create a Microsoft Entra app, grant it at
least **Contributor** on the target Fabric workspace, and store its `tenant-id`,
`sp-client-id`, and `sp-client-secret` in a Databricks secret scope (ideally backed
by Azure Key Vault). Never hard-code secrets — see the repo `.gitignore`.

**Access Connector (Pattern 3):** create the connector in Azure, grant its managed
identity the Fabric workspace role, then register it as a UC storage credential +
external location. No secrets to store or rotate.

## Running

- **`classic_cluster_abfs_oauth.py`** — paste into a Databricks notebook on a
  standard/job cluster. Uses the runtime's `spark` and `dbutils`; no pip install needed.
- **`serverless_msal_deltalake.py`** — runs on serverless. Install
  `pip install -r ../requirements.txt` (msal, deltalake, pandas).
- **`access_connector_external_location.sql`** — run in a Databricks SQL editor /
  notebook with permission to create UC storage credentials and external locations.

## Gotcha: the phantom 403

If OneLake (or the backing ADLS Gen2) is behind a storage firewall, you can have a
perfectly-permissioned service principal and still get a 403 — because Fabric uses
the **Workspace Identity** to cross the firewall, not your SP. Fix it on the storage
side: allow the Databricks workspace identity (and VNet subnets, if VNet-injected)
through the firewall. Details in Part 2.
