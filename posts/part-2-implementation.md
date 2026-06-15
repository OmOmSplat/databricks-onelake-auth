# Databricks and OneLake, Part 2: A Practitioner's Guide to Authentication

*The working code for every way Azure Databricks authenticates to Microsoft Fabric's OneLake — classic clusters, serverless, and managed identity — plus the firewall fix for the 403 that lies to you.*

---

Part 1 mapped the four integration paths and argued that your compute model dictates your auth model. This part is the implementation. Everything below targets the OneLake ABFS endpoint:

```
abfss://<workspace-id>@onelake.dfs.fabric.microsoft.com/<lakehouse-id>.lakehouse/Tables/<table>
```

`workspace-id` and `lakehouse-id` can be the GUIDs or the display names. Three auth patterns follow, in the order you'll most likely need them.

## Prerequisites

A Fabric workspace and lakehouse; a premium Azure Databricks workspace; a Microsoft Entra **service principal** with at least the **Contributor** role on the Fabric workspace (Contributor is what lets it write, not just read); and somewhere to keep secrets. Use a Databricks secret scope backed by Azure Key Vault rather than inline strings — the examples assume `dbutils.secrets`.

```python
tenant_id     = dbutils.secrets.get(scope="onelake", key="tenant-id")
client_id     = dbutils.secrets.get(scope="onelake", key="sp-client-id")
client_secret = dbutils.secrets.get(scope="onelake", key="sp-client-secret")
```

## Pattern 1 — Classic / job clusters: ABFS driver with OAuth

On a standard or job cluster you have full Spark configuration, so you let the ABFS driver handle OAuth and then read and write Delta with ordinary Spark. Set the configuration scoped to the OneLake host so you don't disturb other storage accounts:

```python
account = "onelake.dfs.fabric.microsoft.com"

spark.conf.set(f"fs.azure.account.auth.type.{account}", "OAuth")
spark.conf.set(f"fs.azure.account.oauth.provider.type.{account}",
               "org.apache.hadoop.fs.azurebfs.oauth2.ClientCredsTokenProvider")
spark.conf.set(f"fs.azure.account.oauth2.client.id.{account}", client_id)
spark.conf.set(f"fs.azure.account.oauth2.client.secret.{account}", client_secret)
spark.conf.set(f"fs.azure.account.oauth2.client.endpoint.{account}",
               f"https://login.microsoftonline.com/{tenant_id}/oauth2/token")
```

Now reads and writes are just Spark:

```python
path = ("abfss://<workspace-id>@onelake.dfs.fabric.microsoft.com/"
        "<lakehouse-id>.lakehouse/Tables/my_table")

# read
df = spark.read.format("delta").load(path)

# write
(result_df.write
    .format("delta")
    .mode("overwrite")
    .save(path))
```

You can also `dbutils.fs.mount` the OneLake path under `/mnt` using the same OAuth `extra_configs` if you prefer a mount-based workflow, but direct ABFS paths age better and avoid mount-lifecycle headaches.

**This is the pattern that does not survive a move to serverless.** If you set any of the `spark.conf` lines above on serverless compute you get `CONFIG_NOT_AVAILABLE`. That's by design — and it's why Pattern 2 exists.

## Pattern 2 — Serverless compute: MSAL token + the `deltalake` library

Serverless forbids custom Spark properties, so the ABFS-driver route is unavailable. Instead, acquire a bearer token yourself with the Microsoft Authentication Library and hand it to the Python `deltalake` library, which talks to the OneLake endpoint directly — no Spark config involved.

```python
from msal import ConfidentialClientApplication
from deltalake import DeltaTable, write_deltalake

# 1. Acquire a token for the OneLake resource
authority = f"https://login.microsoftonline.com/{tenant_id}"
app = ConfidentialClientApplication(
    client_id,
    authority=authority,
    client_credential=client_secret,
)
result = app.acquire_token_for_client(
    scopes=["https://onelake.fabric.microsoft.com/.default"]
)
if "access_token" not in result:
    raise RuntimeError(f"Token acquisition failed: {result.get('error_description')}")
token = result["access_token"]

# 2. Point deltalake at the OneLake table
workspace_id = "<workspace-id>"
lakehouse_id = "<lakehouse-id>"
table = "my_table"
onelake_uri = (f"abfss://{workspace_id}@onelake.dfs.fabric.microsoft.com/"
               f"{lakehouse_id}.lakehouse/Tables/{table}")

storage_options = {"bearer_token": token, "use_fabric_endpoint": "true"}

# read
dt = DeltaTable(onelake_uri, storage_options=storage_options)
pdf = dt.to_pandas()
print(pdf.head())

# write (SP needs Contributor on the workspace)
write_deltalake(onelake_uri, pdf, mode="overwrite", storage_options=storage_options)
```

Two things to watch. The token scope must be `https://onelake.fabric.microsoft.com/.default`, not a generic storage scope — OneLake validates the audience. And `use_fabric_endpoint: "true"` is what tells `deltalake` to speak Fabric's dialect of the ABFS protocol; omit it and you'll get opaque connection errors. Tokens from `acquire_token_for_client` are short-lived, so for long-running jobs re-acquire rather than caching across hours.

If your workload spans pandas-scale and Spark-scale, note that this path returns Arrow/pandas; for very large tables you'll want classic clusters (Pattern 1) or to chunk the work.

## Pattern 3 — Access Connector managed identity (no secrets to rotate)

For governed catalog access, skip the SP secret entirely and let Unity Catalog authenticate through a managed identity. The setup is infrastructure, not notebook code:

1. Create a **Databricks Access Connector** in Azure (it provisions a system- or user-assigned managed identity for the workspace).
2. Grant that managed identity access to the OneLake workspace — assign it the appropriate Fabric workspace role (Contributor to write).
3. In Unity Catalog, create a **storage credential** that references the Access Connector, then an **external location** over the OneLake path.
4. Query through UC — no client secret anywhere:

```sql
CREATE EXTERNAL LOCATION onelake_my_lakehouse
  URL 'abfss://<workspace-id>@onelake.dfs.fabric.microsoft.com/<lakehouse-id>.lakehouse/Tables'
  WITH (STORAGE CREDENTIAL my_access_connector_cred);
```

```python
df = spark.read.format("delta").load(
    "abfss://<workspace-id>@onelake.dfs.fabric.microsoft.com/"
    "<lakehouse-id>.lakehouse/Tables/my_table")
```

The win is operational: Azure manages the credential lifecycle, so there's nothing to store and nothing to rotate, and UC enforces table-level policy on top. The trade-off is that this is oriented to UC storage access, so it's the right tool for federated reads and governed tables rather than arbitrary one-off write scripts.

## The phantom 403, and how to actually fix it

The most expensive hour you can lose here: OneLake (or the backing ADLS Gen2 account) is behind a storage firewall, your service principal has every permission you can think of, and you still get `403 This request is not authorized to perform this operation`.

The cause is that **even when you authenticate with a service principal, Fabric uses the Workspace Identity to traverse the storage firewall.** Your SP grants are fine; the request never gets past the network boundary because the *workspace identity* isn't allowed through.

The fix is on the storage side, not the identity side:

- Allow the Databricks **Workspace Identity** in the Azure Storage account / OneLake firewall (resource-instance rule or trusted-workspace access), and
- if the workspace is VNet-injected, add its subnets to the storage firewall and enable the relevant service endpoints.

Diagnose it by toggling the firewall to "allow all networks" momentarily in a non-production workspace — if the 403 vanishes, it was always the network path, never your SP.

## Quick reference

| Compute | Auth mechanism | Read/write API | Secret rotation |
|---|---|---|---|
| Classic / job cluster | SP + ABFS OAuth (`spark.conf`) | Spark Delta | You own it |
| Serverless | SP + MSAL bearer token | Python `deltalake` | You own it |
| UC governed access | Access Connector managed identity | Spark / UC | Azure-managed |

Decide compute first, then pick the row. And whatever you choose, if there's a storage firewall in the picture, sort out the workspace identity before you blame your service principal.

---

### Sources

- [Integrate OneLake with Azure Databricks (serverless, MSAL + deltalake) — Microsoft Learn](https://learn.microsoft.com/en-us/fabric/onelake/onelake-azure-databricks)
- [Databricks and Fabric — writing to OneLake and ADLS Gen2 (Aitor Murguzur)](https://murggu.medium.com/databricks-and-fabric-writing-to-onelake-and-adls-gen2-671dcf24cf33)
- [Use Azure managed identities in Unity Catalog to access storage — Microsoft Learn](https://learn.microsoft.com/en-us/azure/databricks/connect/unity-catalog/cloud-storage/azure-managed-identities)
- [Connect to OneLake using Service Principal, Unity Catalog and Databricks Access Connector — Databricks Community](https://community.databricks.com/t5/get-started-discussions/connect-to-onelake-using-service-principal-unity-catalog-and/td-p/110503)
- [Connecting Databricks to Microsoft Fabric OneLake Using Service Principal and Unity Catalog — Fabric Community](https://community.fabric.microsoft.com/t5/Fabric-platform-Community-Blog/Connecting-Databricks-to-Microsoft-Fabric-OneLake-Using-Service/ba-p/4808603)
- [Serverless compute limitations — Databricks docs](https://docs.databricks.com/aws/en/compute/serverless/limitations)
