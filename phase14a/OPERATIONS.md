# Phase 14A · deployment and recovery

**Prepared locally. No Azure resources, public data or scheduled jobs have been created.** The [audited private trial and evaluation procedure](TRIAL_AUDIT.md) are separate from the deployment. The main README and all original model artifacts stay as released.

**Phase 14B** adds the [read-only preflight, local inference test, operating checklist and publication gates](PILOT.md). Use that checklist alongside the commands below. The original [trial audit](TRIAL_AUDIT.md) is unchanged.

## Design

Use one [Container Apps Consumption job](https://learn.microsoft.com/en-us/azure/container-apps/jobs) in a region the actual student offer allows. Central India is the pricing assumption. [main.bicep](azure/main.bicep) defaults to a manual, offline smoke command. Explicit manual mode permits an attended run. Scheduled mode uses 15:45 UTC daily (21:15 IST), one replica, 0.5 vCPU, 1 GiB, no platform retry and a 3,600-second limit. The 45-minute wait costs some grant usage but keeps the proven single process, SQLite transaction and issue clock. The job cannot serve requests. There is no VM, app server, database service, paid registry or log workspace in the template.

The [job](job.py) uses a [system-assigned identity](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity) with Blob Data Reader on the release container, Blob Data Contributor on the issue container and Secrets User on a dedicated Standard Key Vault. Use the existing data.gov.in key as secret `ogd-key`. The key is loaded at runtime. Never place it in a CLI argument, build context, template or log. Anonymous blob access and shared keys are disabled on the private account. Endpoints use public HTTPS with Entra authentication. Private networking would add cost. Seven-day blob and container soft delete protect against accidental deletion. The account uses locally redundant storage. It is not a cross-region backup.

The durable store has two private containers.

* `release/` contains exactly the nine files from `data/serving/phase10/phase10a-v1`. The image carries the pinned reference manifest. Phase 10 validates the downloaded release before collection.
* `issues/<target>/` contains a conditional-create lock, individual completed transfers paired atomically with their exact receipt bytes, `inputs/verified.json`, the committed SQLite batch, the original point JSON under `inputs/` and the derived `forecast.v2.json`. The temporary disk can be discarded. Sync occurs after each completed receipt pair, verification, inference and output. An interruption before a pair reaches storage can require a fresh transfer before the deadline. New requests receive new timestamps. No collection is permitted after the issue. The private job has no website role.

## Freshness and publication boundary

[Snapshot projection](snapshot.py) leaves v1 intact. It permits only the reviewed release, delay, station IDs, AQI interval, units and complete 24-value arrays. V2 adds names, coverage and the original file hash. The 16 December example was 6,045 bytes with 25 stations. The new display interval starts at 22:00 IST on the prior day and ends at 00:00 on the day **after** the target. Issuance still requires verification before 22:00 and must finish before the target day begins.

[The static client](site/index.html) uses IST regardless of device zone. Today remains visible throughout the target day. From 22:00 onward it independently requests tomorrow. Midnight relabels tomorrow as today. A missing next issue never replaces today's valid forecast. The city value is the prediction for a 24-hour bulletin ending at 16:00, never a current reading. PM2.5 is indexed by hourly start from 00:00 through 23:00. No warnings, advice or raw source values are presented. The page rechecks dates on hour boundaries and resume and retries missing files once per minute. Keep device clocks accurate. Target-specific files use no-store fetches.

After separate publication approval, use a **different** Standard LRS StorageV2 account for the [static website](https://learn.microsoft.com/en-us/azure/storage/blobs/storage-blob-static-website). The website endpoint is anonymous even when anonymous blob access is disabled. Never enable this feature on the private account. Upload only the four files in `phase14a/site/` and the approved v2 snapshots. Set index document to `index.html`, JS module MIME type to `text/javascript`, CSS to `text/css` and JSON to `application/json`. Store each snapshot as `forecasts/YYYY-MM-DD.json` with `Cache-Control: no-store`. Verify effective response headers, correct station labels, timestamps and attribution. Website files are deliberately absent from the backend template.

Use a separate operator identity with read access to the issue and write access only to the website's `$web` container. Initially promote one file manually only after all [publication gates](PILOT.md) pass, including a **ready** result and approval of source terms. Require create-only upload. Retire expired files from the public account. A guessed URL for an old file remains readable until removed. Never synchronize the private directory to the website. If permissions later allow unattended publication, keep the same checks and permissions in a separate publishing step.

## Estimated cost

USD per month before tax, from [Azure Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices) queries on 16 December 2026 for `centralindia`, Consumption pricing. Check again before approval. The [student offer](https://azure.microsoft.com/en-us/free/students/) advertises $100 credit. Eligibility, actual balance, expiry, quota and allowed regions were not checked.

| Component | Assumption | Monthly estimate |
|---|---|---:|
| [Container Apps](https://azure.microsoft.com/en-us/pricing/details/container-apps/) | 31 runs × 3,000 s including startup and wait. 46,500 vCPU-s and 93,000 GiB-s vs shared grants of 180,000 and 360,000 | $0 with grants left, $1.395 if exhausted at $0.000024 and $0.000003 per second respectively |
| [Hot LRS storage](https://azure.microsoft.com/en-us/pricing/details/storage/blobs/) | Allow 6 MB/day for encoded pairs, batch and outputs. About 186 MB added monthly and 2.2 GB after a year, $0.02/GB-month | Under $0.05/month in year one |
| Blob writes | Around 65 per issue at $0.055 per 10,000, plus small site uploads | About $0.012 |
| Site reads | 1,000 visits/day × 6 reads at $0.0044 per 10,000 | About $0.082 |
| [Key Vault](https://azure.microsoft.com/en-us/pricing/details/key-vault/) | 31 secret reads at $0.03 per 10,000 | Under $0.001 |

Plan for **$0.10–$0.50/month** with free compute and low traffic, or **roughly $1.50–$2/month** with full compute charges. These are planning estimates. Extra retries, missing-file polling, retention beyond one year, image hosting, paid alerts, egress beyond included allowances and heavy traffic can increase costs. A public code-only image is assumed. Never put the release, live data or credentials in that image. Avoid anonymous page analytics and third-party CDNs for this MVP.

## Tests before any deployment

Run from the root using the Phase 13 environment and Node 20+.

```powershell
$py = ".venv-13a/Scripts/python.exe"
& $py -B -m unittest phase13a.test_live.Controls phase13a.test_trial phase14a.test_controls
node --test phase14a/test_time.mjs
& $py -m phase9.integrity --strict
docker build -f phase14a/job.Dockerfile -t delhi-private:smoke .
docker run --rm --network none --read-only --tmpfs /tmp --cpus 0.5 --memory 1g delhi-private:smoke --smoke
bicep build phase14a/azure/main.bicep --outfile data/phase14a/main.json
bicep build phase14a/azure/controls.bicep --outfile data/phase14a/controls.json
```

For the private browser check, first run the audit, then run `python phase14a/browser_check.py` with Playwright and Chrome. Requests are intercepted in process. This tests a narrow screen and a browser outside India. The [full offline replay](PILOT.md) separately exercises both real predictors under the proposed limits. A live Azure run is still needed to verify issuer identity, egress, clock, regional capacity and storage behavior.

## Deployment order after approval

1. Confirm the subscription, remaining credit and [spending limit](https://learn.microsoft.com/en-us/azure/billing/billing-spending-limit), regional availability, provider registrations and permission to create role assignments. Use a dedicated resource group. Keep the spending limit enabled. Confirm the approved location and retention policy for CPCB data. Get explicit owner authorization before provisioning or uploading anything.
2. Build and inspect the image above. Only after authorization, publish the source-only image to an approved registry and use its immutable `@sha256:` reference. Do not pass a mutable tag. Use Azure CLI signed in to the intended subscription. Set `$rg`, `$region` and `$image` to the approved values. Preview the deployment with `az deployment group what-if` after resource group creation. Review every resource and role before creation.

```powershell
az group create --name $rg --location $region
az deployment group what-if -g $rg -f phase14a/azure/main.bicep -p image=$image mode=disabled
az deployment group create -g $rg -n private -f phase14a/azure/main.bicep -p image=$image mode=disabled
az containerapp job start -g $rg -n delhi-forecast
az containerapp job execution list -g $rg -n delhi-forecast -o table
```

3. Deploy [controls.bicep](azure/controls.bicep) with a 50% and 100% [monthly budget](https://learn.microsoft.com/en-us/azure/cost-management-billing/costs/tutorial-acm-create-budgets), operator email, current month's first UTC day and an amount equivalent to about $3 in billing currency. Budgets notify with a delay and do not stop resources. Check that the offer supports budgets. If unavailable use the student credit portal and manual spend checks. Set `alertsEnabled=true` only after checking charges and verifying the [Executions metric](https://learn.microsoft.com/en-us/azure/azure-monitor/reference/supported-metrics/microsoft-app-jobs-metrics) and its failure state in the selected region. Exercise the notification route with authorization. A failed-execution alert cannot detect a job that never starts.
4. After private storage permission, grant the operator scoped data roles. Upload the release directory contents to the release container with Entra authentication and no overwrite. Set `ogd-key` in the dedicated vault through the portal. Keep the original trial backup separate under restricted access if retention is permitted. Allow for RBAC propagation.
5. Obtain [CPCB approval](https://cpcb.gov.in/website-policy) covering automation, request rate, export caching, retention and derived publication. Verify [OGD licence](https://data.gov.in/Godl) applicability and attribution, [NOAA access guidance](https://nomads.ncep.noaa.gov/info.php?page=gribfilter) and [NWS reuse terms](https://www.weather.gov/disclaimer/). Resolve access from Azure IPs and the 2027 Delhi government holiday ledger. Do not extrapolate from one successful laptop issue.
6. With permission for live activity, redeploy the same template with `mode=manual` and start once at 21:15 IST. Validate OGD inventory and every new transfer. Check that a concurrent execution is rejected without changing any data and that an attended retry loads private checkpoints. Inspect the approved release digest, missing input report, issue and exactly 24 values per eligible site. Only after separate recurring approval and an Azure trial, redeploy with `mode=scheduled`. Publication requires the additional website approval and independent release procedure above.

## Monitoring and recovery

At 21:50 IST, investigate an absent verification checkpoint. At 22:05 IST, investigate an absent validated private snapshot. Run the [independent check](PILOT.md) at 21:20, 21:50 and 22:05 IST during the pilot. Before unattended operation obtain approval to schedule that check and test notification delivery. The optional failure alert covers reported failures only. For an Azure read-only check, download just `inputs/verified.json`, `inputs/forecast.v1.json` and `forecast.v2.json` for the target, preserving relative paths under an empty private folder. Run `python -m phase14a.check YYYY-MM-DD <folder>`. A pending or verified state does not authorize publication. The check rejects early, expired, altered and inconsistent files and exits nonzero for missed deadlines. It compares the projection with the original. Keep the full source audit for provenance checks.

* Before 22:00, respect 429 responses. Inspect transport failures and retry the same issue only if time remains. Never change receipts. If killed, first prove no execution remains active. Only then may an authorized operator conditionally delete the stale run lock using its current ETag. Never remove evidence or clear an active lock.
* After 22:00, restore only a previously verified issue. Without a timely checkpoint skip that day. Recovery can resume a committed transaction up to target midnight. A crash before the remote batch commit may require deterministic inference again. Create-only blobs and the issue lock prevent a second conflicting output. After midnight never reissue.
* Roll back by returning to disabled mode, stopping active runs if necessary, retaining evidence and restoring the last tested code image digest. Revoke website write access and remove any invalid public object. Keep today's still-valid independent forecast available. No uncertain outcome should become public-health guidance.
