"""
Pattern 2 — Serverless compute: MSAL token + the deltalake library.

Serverless forbids custom Spark properties, so the ABFS-driver OAuth route
(classic_cluster_abfs_oauth.py) is unavailable and returns CONFIG_NOT_AVAILABLE.
Instead, acquire a bearer token with MSAL and hand it to the Python `deltalake`
library, which talks to the OneLake endpoint directly.

Install (see requirements.txt): msal, deltalake, pandas

Prerequisites:
  - Microsoft Entra service principal with at least Contributor on the Fabric workspace.
  - Secrets in a Databricks secret scope (ideally backed by Azure Key Vault).
"""

from msal import ConfidentialClientApplication
from deltalake import DeltaTable, write_deltalake

# --- Configuration -----------------------------------------------------------
WORKSPACE_ID = "<workspace-id-or-name>"
LAKEHOUSE_ID = "<lakehouse-id-or-name>"
TABLE = "my_table"
SECRET_SCOPE = "onelake"

tenant_id = dbutils.secrets.get(scope=SECRET_SCOPE, key="tenant-id")          # noqa: F821
client_id = dbutils.secrets.get(scope=SECRET_SCOPE, key="sp-client-id")       # noqa: F821
client_secret = dbutils.secrets.get(scope=SECRET_SCOPE, key="sp-client-secret")  # noqa: F821

# --- 1. Acquire a token for the OneLake resource -----------------------------
# The scope MUST target OneLake specifically — OneLake validates the audience.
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

# --- 2. Point deltalake at the OneLake table ---------------------------------
onelake_uri = (
    f"abfss://{WORKSPACE_ID}@onelake.dfs.fabric.microsoft.com/"
    f"{LAKEHOUSE_ID}.lakehouse/Tables/{TABLE}"
)

# `use_fabric_endpoint` tells deltalake to speak Fabric's ABFS dialect.
storage_options = {"bearer_token": token, "use_fabric_endpoint": "true"}

# read
dt = DeltaTable(onelake_uri, storage_options=storage_options)
pdf = dt.to_pandas()
print(pdf.head())

# write (service principal needs Contributor on the workspace)
# write_deltalake(onelake_uri, pdf, mode="overwrite", storage_options=storage_options)

# NOTE: tokens from acquire_token_for_client are short-lived. For long-running
# jobs, re-acquire rather than caching the token across hours.
