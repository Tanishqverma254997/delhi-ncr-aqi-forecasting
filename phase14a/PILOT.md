# Phase 14B · controlled Azure pilot

**Hold deployment.** No subscription, resource creation, automated access, data transfer or publication is assumed approved. Run commands from the repository root in PowerShell. Keep identifiers, credit details and evidence outside Git. The job defaults to disabled collection and has no website rights.

## Local inference gate

Run [the offline tests and Bicep builds](OPERATIONS.md#tests-before-any-deployment) and then the private replay on the authorized machine with Docker Desktop Linux and cgroup v2. The Dockerfile allowlist excludes the release, evidence, audit and replay driver. Use only local bind mounts. Never add private inputs to CI, image layers or artifacts.

```powershell
docker build -f phase14a/job.Dockerfile -t delhi-phase14b:local .
docker run --rm --network none --read-only --tmpfs /tmp --cpus 0.5 --memory 1g --memory-swap 1g `
  --mount "type=bind,src=$PWD/data/phase13a/2026-12-16,dst=/app/data/phase13a/2026-12-16,readonly" `
  --mount "type=bind,src=$PWD/data/serving/phase10/phase10a-v1,dst=/app/data/serving/phase10/phase10a-v1,readonly" `
  --mount "type=bind,src=$PWD/phase14a/audit.py,dst=/app/phase14a/audit.py,readonly" `
  --mount "type=bind,src=$PWD/phase14a/offline_inference.py,dst=/app/phase14a/offline_inference.py,readonly" `
  --entrypoint python delhi-phase14b:local -m phase14a.offline_inference
```

On 16 December 2026 the [driver](offline_inference.py) checked 0.5 CPU, 1 GiB and zero swap inside the container. It revalidated the pinned issue, receipt binding, raw inputs and release, rebuilt features and used an empty temporary SQLite database. It observed actual calls on 600 hourly rows and one daily row. All 25 × 24 hours and the city value matched at two decimals. Reopening the new batch returned the identical report without predicting again. The final local run took 9.47 seconds from driver start through the first batch, excluding imports and restart. Peak RSS was 284,788 KiB and peak cgroup memory was 779,776,000 bytes including restart. This single offline trial excludes Azure startup, transfers and the 45-minute wait. Verify those in the pilot. Replay writes no issued file.

## Read-only subscription checks

1. Have the owner sign in to Azure CLI in the correct public-cloud tenant and supply the exact subscription GUID in `$sub`. Confirm the CLI context with `az account show --subscription $sub` privately. Set `$region` to the approved location code. Run the following without creating a group. For an existing dedicated group add `-ExistingGroup $rg`.

   ```powershell
   ./phase14a/azure/preflight.ps1 -Subscription $sub -Region $region
   ```

   The script uses ARM GET only. It checks [subscription state and spending limit](https://learn.microsoft.com/rest/api/resources/subscriptions/get?view=rest-resources-2022-12-01), provider registration, advertised regions and caller [permissions](https://learn.microsoft.com/en-us/rest/api/authorization/permissions/list-for-resource-group?view=rest-authorization-2022-04-01). Exit 1 flags gaps, 2 means incomplete inventory and 0 still requires the following manual checks. Never treat unreadable results as approval.
2. In [Education Hub](https://learn.microsoft.com/en-us/azure/education-hub/navigate-costs) verify the actual student offer, remaining balance, expiry, billing currency and other grant usage. Check Cost Management for outstanding charges. Reprice the [estimate](OPERATIONS.md#estimated-cost) for the selected region and pilot duration. Require enough credit through teardown. Verify the [spending limit](https://learn.microsoft.com/en-us/azure/billing/billing-spending-limit) is **On**. Stop on unknown, Off or CurrentPeriodOff. Do not upgrade or remove the limit.
3. In Azure Policy inspect inherited allowed locations, denied resource types, SKU, identity, networking and storage restrictions at both subscription and group. Confirm regional support for Consumption jobs, Standard LRS StorageV2 and Standard Key Vault. A listed location alone cannot prove capacity. Check Resource providers for Microsoft.App, Microsoft.Storage, Microsoft.KeyVault and any approved optional controls. Escalate missing registrations to the owner.
4. In My quotas select [Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/quotas) and the region. Require room for one managed environment, one job, one active replica, a storage account and vault. Check regional storage and resource-group limits separately. After authorized creation, before starting, inspect `az containerapp env list-usages -g $rg -n delhi-consumption --subscription $sub` for at least 0.5 unused Consumption cores and confirm the 1 GiB configuration. Record any environment-only check as pending until then.
5. In IAM → Check access review inherited roles, deny assignments, PIM activation and conditions for the operator. Confirm group creation if needed, deployment validation and what-if, resource writes, job start/stop and execution reads, plus role assignment writes at both containers and the vault for the three [template roles](azure/main.bicep). Verify separate permission for any optional budgets and alerts. ARM action matching is an initial screen. Data-plane grants, policy, capacity and role conditions require independent checks.

## One attended private issue after approval

1. Obtain written owner approval for region, cost ceiling, retention and deletion dates, registry, private model transfer and **one** live issue. Resolve [source permissions, attribution, rate limits, calendar and egress](OPERATIONS.md#deployment-order-after-approval) before collecting. Verify the Delhi holiday ledger before 2027 use. Do not copy historical trial evidence to Azure.
2. Use a clean checkout of the reviewed commit with passing CI. Inspect image contents and history. With registry approval only, push the code-only image to the agreed registry and set `$image` to its immutable Linux digest reference. Verify subscription context before each deployment. Follow [disabled deployment and smoke commands](OPERATIONS.md#deployment-order-after-approval), reviewing what-if before create. Stop for unexpected resources or roles. Complete the environment quota check before smoke. Check the smoke execution succeeded. Set up the authorized budget or manual spend checks.
3. Record the deployment outputs privately. Set `$account` to the private storage name. Verify private container access, soft delete, disabled shared keys and website absence. Grant the uploader temporary scoped blob rights and the secret operator rights only on the dedicated vault. Upload exactly the nine validated release files as individual root blobs under `release` with Entra login and overwrite disabled. Verify byte hashes. Enter `ogd-key` only via the vault portal. Remove temporary grants, allow role propagation and confirm the job identity has only its scoped roles.
4. Set `$target` explicitly to tomorrow's IST date as YYYY-MM-DD. Preview then deploy the same template in manual mode. At 21:15 IST start **once**. Use the same subscription, resource group and image throughout.

   ```powershell
   az deployment group what-if --subscription $sub -g $rg -f phase14a/azure/main.bicep -p image=$image mode=manual
   az deployment group create --subscription $sub -g $rg -n private -f phase14a/azure/main.bicep -p image=$image mode=manual
   az containerapp job start --subscription $sub -g $rg -n delhi-forecast
   ```

5. Check the execution and outputs as below. Require committed batch, timely receipts, release digest, correct station coverage, 24 values per eligible site and a matching projection. Review actual costs and peak resource use. Return to `mode=disabled` after the attended window. Test intentional interruptions, concurrent attempts and notifications only in a separately authorized exercise. Keep the previous tested digest for rollback.

## Independent monitoring and recovery

Use an operator machine with Azure CLI, the Phase 13 Python environment plus `azure-identity==1.27.1` and `azure-storage-blob==12.31.1`. Grant job execution read and Blob Data Reader scoped to issues. Run [the one-shot check](monitor.py) independently at **21:20, 21:50 and 22:05 IST** (15:50, 16:20 and 16:35 UTC). Use the same target for retries.

```powershell
& .venv-13a/Scripts/python.exe -B -m phase14a.monitor $target $sub $rg $account
```

The check reads [execution history](https://learn.microsoft.com/en-us/rest/api/resource-manager/containerapps/jobs-executions/list?view=rest-resource-manager-containerapps-2025-01-01), lists the target prefix, downloads only the three small check files into scratch and reads the latest sanitized failure if present. It uses no new Azure service. Exit 0 means on track for this time, 1 means investigate alerts and 2 means monitoring itself failed. Check for a start by 21:20, verification by 21:50 and valid v1 and v2 by 22:05. Earlier pending states grant no release rights. Job failures report stage, exception type, timestamp and HTTP status when available. If identity, storage or the process fails early, diagnostics may exist only on stdout or be absent. Check execution state and platform events. Never forward raw logs or credentials.

* **Interrupted transfer** — each successful transfer and its receipt share one create-only blob. Before 22:00, retry only with operator approval, no active attempt and enough time. Respect 429 and the provider's retry policy. Re-fetch only missing pairs with new times. A missing timely verification after 22:00 means skip the issue.
* **Lock conflict** — never steal a lock based on age. A terminal execution with a remaining lock or a lock at least an hour old warrants inspection. Suspend new starts, list all job executions and verify no active or pending replica. Inspect `$target/run.lock` owner, creation time and current ETag. If uncertain, stop. Only a separately authorized operator may delete that single blob with [If-Match](https://learn.microsoft.com/en-us/cli/azure/storage/blob) using its inspected ETag. Abort on a changed ETag or a new execution. Never delete checkpoints.
* **Interrupted inference** — restore into empty scratch. Revalidate payloads, receipts, release and verification. Before remote batch commit a retry can recompute. After commit reuse the same transaction and generation time. Recover missing v1 then v2 in order, accepting only identical existing bytes. Quarantine conflicting, corrupt or orphaned data. Never reissue after target midnight.

## Clock contract and public release gates

`issue` remains the scheduled 22:00 IST cutoff. New v2 files also label it `scheduled_issue_at`. The SQLite inference callback records `generated_at` after both predictors complete. It survives restart, passes through v1 and appears with the IST offset in v2. Require issue ≤ generation < target midnight. The archived issue has no measured generation or publication clock. Leave those fields absent and the original bytes unchanged. File modification, verification, replay and scheduled times cannot substitute.

1. Obtain separate recurring-collection approval only after a successful pilot, recovery exercise and cost review. Arrange an independent approved scheduler for the monitor with nonzero exits routed to a named operator. Test missing-run, missing-output, monitor-failure and missed-monitor notifications. Then preview and approve `mode=scheduled` at 15:45 UTC. No recurring task is installed here.
2. Obtain separate rights for public derived forecasts, retention, attribution and the public account. Follow [website separation and headers](OPERATIONS.md#freshness-and-publication-boundary). Use a different publisher identity. Grant only read on required private outputs and write on the separate website container. Manually review one issue with successful execution, no unresolved alerts, `ready` from [check.py](check.py), known generation time and matching source and release hashes. Block stale, incomplete or ambiguous results. Upload only the four approved site files and that target's v2, create-only, then fetch the public URL without caching and compare exact bytes.
3. Private v2 has `published_at: null` because publication has yet to happen at generation. Keep the immutable bytes. After confirmed create-only upload, read the public blob's service creation time with offset into `$created`. Save the public response to `$readback` and run the following with the three downloaded private check files in `$folder`. Retain the resulting timestamp and SHA-256 receipt privately. Missing or inconsistent evidence means unknown publication time and operator review.

   ```powershell
   & .venv-13a/Scripts/python.exe -m phase14a.check $target $folder --readback $readback --created-at $created
   ```

4. Automatic publication remains unimplemented pending explicit approval. After manual acceptance, implement and review a separate publisher step with the same gates, scoped identity, create-only date key, read-back receipt, missed-publication alert and expired-file removal. Test failure and rollback privately before enabling. On failure disable the publisher, revoke its write grant and remove only invalid public objects. Preserve independent valid dates. Return the backend to disabled mode and the last reviewed digest if needed.
