-- Pattern 3 — Access Connector managed identity (no secrets to rotate).
--
-- For governed catalog access, let Unity Catalog authenticate through a managed
-- identity instead of a service principal secret. Azure manages the credential
-- lifecycle; UC enforces table-level policy on top.
--
-- Setup (infrastructure, done once, outside this script):
--   1. Create a Databricks Access Connector in Azure (provisions a managed identity).
--   2. Grant that managed identity the appropriate Fabric workspace role
--      (Contributor to write) on the OneLake workspace.
--   3. Register the Access Connector as a UC storage credential (below), then an
--      external location over the OneLake path.

-- Storage credential referencing the Access Connector's managed identity.
-- (Create via UI or with the connector's resource ID; shown here for reference.)
-- CREATE STORAGE CREDENTIAL my_access_connector_cred
--   WITH (AZURE_MANAGED_IDENTITY '<access-connector-resource-id>');

-- External location over the OneLake lakehouse Tables path.
CREATE EXTERNAL LOCATION onelake_my_lakehouse
  URL 'abfss://<workspace-id>@onelake.dfs.fabric.microsoft.com/<lakehouse-id>.lakehouse/Tables'
  WITH (STORAGE CREDENTIAL my_access_connector_cred);

-- After this, query with no secret anywhere:
--   SELECT * FROM delta.`abfss://<workspace-id>@onelake.dfs.fabric.microsoft.com/<lakehouse-id>.lakehouse/Tables/my_table`;
