"""
Pattern 1 — Classic / job clusters: ABFS driver with OAuth.

Run this in a Databricks notebook or job attached to a STANDARD or JOB cluster
(NOT serverless — serverless rejects the spark.conf lines below with
CONFIG_NOT_AVAILABLE; use serverless_msal_deltalake.py instead).

Prerequisites:
  - Microsoft Entra service principal with at least Contributor on the Fabric workspace.
  - Secrets stored in a Databricks secret scope (ideally backed by Azure Key Vault).
"""

# --- Configuration -----------------------------------------------------------
WORKSPACE_ID = "<workspace-id-or-name>"   # Fabric workspace GUID or display name
LAKEHOUSE_ID = "<lakehouse-id-or-name>"   # Fabric lakehouse GUID or display name
TABLE = "my_table"
SECRET_SCOPE = "onelake"

tenant_id = dbutils.secrets.get(scope=SECRET_SCOPE, key="tenant-id")          # noqa: F821
client_id = dbutils.secrets.get(scope=SECRET_SCOPE, key="sp-client-id")       # noqa: F821
client_secret = dbutils.secrets.get(scope=SECRET_SCOPE, key="sp-client-secret")  # noqa: F821

# --- Configure the ABFS driver for the OneLake host --------------------------
# Scope the config to the OneLake account so other storage accounts are untouched.
account = "onelake.dfs.fabric.microsoft.com"

spark.conf.set(f"fs.azure.account.auth.type.{account}", "OAuth")  # noqa: F821
spark.conf.set(  # noqa: F821
    f"fs.azure.account.oauth.provider.type.{account}",
    "org.apache.hadoop.fs.azurebfs.oauth2.ClientCredsTokenProvider",
)
spark.conf.set(f"fs.azure.account.oauth2.client.id.{account}", client_id)        # noqa: F821
spark.conf.set(f"fs.azure.account.oauth2.client.secret.{account}", client_secret)  # noqa: F821
spark.conf.set(  # noqa: F821
    f"fs.azure.account.oauth2.client.endpoint.{account}",
    f"https://login.microsoftonline.com/{tenant_id}/oauth2/token",
)

# --- Read / write Delta with ordinary Spark ----------------------------------
path = (
    f"abfss://{WORKSPACE_ID}@onelake.dfs.fabric.microsoft.com/"
    f"{LAKEHOUSE_ID}.lakehouse/Tables/{TABLE}"
)

# read
df = spark.read.format("delta").load(path)  # noqa: F821
df.show()

# write (service principal needs Contributor on the workspace)
# df.write.format("delta").mode("overwrite").save(path)
