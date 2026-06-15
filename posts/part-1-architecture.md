# Databricks and OneLake, Part 1: The Integration Map and How to Authenticate It

*An architect's guide to the four ways Azure Databricks and Microsoft Fabric's OneLake actually connect — and the identity decisions that make or break each one.*

---

## "Does Databricks work with OneLake?" is the wrong question

It works. But "it works" hides the fact that there isn't a single integration — there are four, each with its own direction of data flow, its own governance story, and, most importantly, its own authentication model. Teams that treat OneLake interoperability as one feature tend to design for one path and then discover, in production, that the path they actually need behaves differently.

This post maps the four integration patterns and the identity model behind each. Part 2 is the hands-on implementation with working code. Here, the goal is to give an architect enough to choose correctly before a line of configuration is written.

A quick orientation on the two platforms. OneLake is Fabric's single, tenant-wide data lake — one logical lake per tenant, built on ADLS Gen2 semantics, addressed through an ABFS-compatible endpoint at `onelake.dfs.fabric.microsoft.com`. Unity Catalog is Databricks' governance layer over data and AI assets. Almost every integration question reduces to: *which identity is allowed to cross from one governance domain into the other, and who enforces the policy once it does?*

## The four integration paths

![The four integration paths between Azure Databricks and Microsoft Fabric OneLake, each annotated with its authentication model](../diagrams/integration-paths.svg)

**1. Databricks reads OneLake (catalog federation).** Unity Catalog can federate OneLake so that Fabric lakehouse tables, shortcuts, and views appear natively inside UC. No copy, no scheduled sync, no second pipeline — Databricks queries the data in place with UC governance layered on top. This is the cleanest path for "our analysts live in Databricks but the data landed in Fabric." As of mid-2026 this matured from preview toward general availability, so confirm the current support state for your region before committing.

**2. Databricks writes to OneLake.** Here the surface gets rougher. On classic and job clusters you write Delta directly to the OneLake ABFS endpoint using the Spark ABFS driver with OAuth — effectively treating OneLake like any other ADLS Gen2 target. On serverless compute the same approach quietly fails, because serverless forbids the custom Spark configuration that the ABFS driver relies on. Microsoft has signaled fuller native write support with timelines discussed at FabCon in March 2026, so this is the path most worth re-checking against current docs before you design around it.

**3. Fabric reads Databricks (Unity Catalog mirroring).** Mirroring of Azure Databricks Unity Catalog into Fabric is generally available. Fabric gets a continuously synced, read-only reflection of your UC tables without duplicating the underlying storage — the inverse of path 1, and the right choice when Databricks is the system of record but Power BI and Fabric workloads need governed access.

**4. Shortcuts and zero-copy access.** OneLake shortcuts let Fabric point at external Delta data (including Databricks-managed storage) without moving it, and federated tables flow the other way. This is less a separate product than the connective tissue that makes paths 1 and 3 feel seamless — but it introduces its own identity-delegation wrinkle, covered below.

The decision between these is mostly about *direction* and *system of record*. If Fabric owns the data and Databricks consumes it, federate (path 1). If Databricks owns it and Fabric consumes it, mirror (path 3). If Databricks must persist results into a Fabric lakehouse, you're writing (path 2) and your compute choice immediately dictates your auth approach.

## Authentication: where the real decisions live

Every path above ultimately authenticates as one of three identity types. Choosing among them is the highest-leverage architectural decision in this whole space, because it determines secret-rotation burden, firewall behavior, and blast radius.

**Service principal (SP).** A Microsoft Entra application identity with a client ID and secret (or certificate). It's explicit, portable across compute types, and works everywhere — but you own the credential lifecycle: storage, rotation, and revocation. For OneLake the SP needs at least the **Contributor** role on the target Fabric workspace. This is the most common and most flexible choice, and the one you'll reach for on serverless.

**Managed identity via the Databricks Access Connector.** The Access Connector is an Azure resource that gives a Databricks workspace a managed identity, which Unity Catalog then uses to reach storage. The payoff is no credentials to store and no secrets to rotate — Azure handles the lifecycle. The constraint is that it's bound to UC storage-access scenarios rather than arbitrary code paths, so it shines for governed catalog access and less for ad-hoc write jobs.

**User identity / credential passthrough.** The caller's own Entra identity is used, so access is governed exactly by what that person can see. Clean for interactive, governed analytics; unsuitable for unattended jobs, which have no interactive user.

### The decision matrix

| If you are… | Prefer | Why |
|---|---|---|
| Reading OneLake into UC (path 1) | Access Connector managed identity | No secret rotation; UC enforces policy at query time |
| Writing from a **classic/job cluster** (path 2) | Service principal + ABFS OAuth | Full Spark config available; SP is portable and scriptable |
| Writing from **serverless** (path 2) | Service principal + MSAL token + `deltalake` | Serverless blocks custom Spark config; this is the only supported route |
| Mirroring UC into Fabric (path 3) | Delegated SP or user identity | Fabric connects *as* that identity; access = what it can see in UC |
| Interactive, per-user governed access | User identity / passthrough | Policy follows the human; nothing to rotate |

## Three nuances that cause production incidents

**The serverless trap.** The single most common failure is writing the classic-cluster pattern, validating it, then moving the job to serverless — where it breaks with a `CONFIG_NOT_AVAILABLE` error because serverless rejects the custom Spark properties the ABFS OAuth path sets. The supported alternative is entirely different code: acquire a token with MSAL and read/write Delta through the Python `deltalake` library, pointing at the OneLake endpoint. This isn't an Azure quirk — Databricks serverless on AWS and GCP behave the same way. Architecturally, decide your compute model *before* your auth model, not after.

**The firewall / identity confusion (the phantom 403).** When OneLake or a backing ADLS Gen2 account sits behind a storage firewall, you can authenticate with a service principal and still get a 403 — because even with an SP selected, Fabric uses the **Workspace Identity** to traverse the storage firewall. The fix isn't your SP permissions; it's allowing the workspace identity through the firewall. Two identities, two failure points, and an error message that points at the wrong one. Build this into your network design review, not your debugging session.

**Delegated access in mirroring.** When you set up mirroring (path 3), you supply an identity — user or SP — and *all* downstream access runs as that identity. Data is authorized strictly to what that identity can see in Unity Catalog. Pick a service account with deliberately scoped UC grants; if you wire it to an over-privileged identity, every Fabric consumer inherits that reach.

## What to build, and where this series goes

If you're choosing one thing to build and document for your organization, build the **OneLake authentication decision kit**: a short decision tree (direction of flow → compute type → identity), a reference implementation of each of the three auth patterns, and an explicit callout of the firewall/403 behavior. It's more useful than another "Fabric vs. Databricks" comparison because it solves a problem teams actually hit, and it forces the design conversation to happen up front.

Part 2 turns this map into code: the classic-cluster ABFS OAuth configuration, the serverless MSAL + `deltalake` pattern, the Access Connector managed-identity setup, and secret handling with Key Vault — plus the exact firewall settings that make the phantom 403 disappear.

---

### Sources

- [Expanding support for OneLake in Unity Catalog — Databricks Blog](https://www.databricks.com/blog/expanding-support-onelake-unity-catalog)
- [Microsoft and Databricks: Advancing Openness and Interoperability with OneLake — Microsoft Fabric Blog](https://blog.fabric.microsoft.com/en-us/blog/microsoft-and-databricks-advancing-openness-and-interoperability-with-onelake)
- [Integrate OneLake with Azure Databricks — Microsoft Learn](https://learn.microsoft.com/en-us/fabric/onelake/onelake-azure-databricks)
- [Enable OneLake catalog federation — Azure Databricks (Microsoft Learn)](https://learn.microsoft.com/en-us/azure/databricks/query-federation/onelake)
- [Use Azure managed identities in Unity Catalog to access storage — Microsoft Learn](https://learn.microsoft.com/en-us/azure/databricks/connect/unity-catalog/cloud-storage/azure-managed-identities)
- [Unified by design: mirroring Azure Databricks Unity Catalog to Microsoft OneLake (GA) — Microsoft Fabric Blog](https://blog.fabric.microsoft.com/en-us/blog/unified-by-design-mirroring-azure-databricks-unity-catalog-in-microsoft-fabric-now-generally-available/)
- [Connecting Databricks to Microsoft Fabric OneLake Using Service Principal and Unity Catalog — Fabric Community](https://community.fabric.microsoft.com/t5/Fabric-platform-Community-Blog/Connecting-Databricks-to-Microsoft-Fabric-OneLake-Using-Service/ba-p/4808603)
