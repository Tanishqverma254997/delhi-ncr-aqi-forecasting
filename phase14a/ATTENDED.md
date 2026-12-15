# Phase 14C · first attended private issue

Use the existing Central India pilot and the checked-in [backend template](azure/main.bicep). Phase 14B recorded one successful 56-second disabled smoke execution. The live pilot is a separate operation. The job remains disabled until its attended window is separately authorized. Never use scheduled mode for this run.

## Gates before the attended run

1. Confirm the target date, named operator, release and source retention, and cost ceiling. Keep the student spending limit on. Sign in to the existing Azure for Students subscription and set `$sub` to its subscription ID locally. Recheck Education Hub credit and expiry, group costs, and the existing group's [read-only preflight](azure/preflight.ps1). Leave the existing Consumption environment and no-log-destination configuration in place. At 0.5 vCPU and 1 GiB, 50 minutes of active compute costs about ₹4.20 before grants at ₹0.0022 per vCPU-second and ₹0.0003 per GiB-second. The 60-minute replica timeout corresponds to about ₹5.04 in compute before grants. Use ₹6 before tax as the proposed total incremental review threshold for the one issue, including small Blob and Key Vault operations. Require operator review before spending beyond it. Azure cost data can lag. Keep account figures in private operator records.
2. Obtain the CPCB competent authority's confirmation for one attended Central India cloud batch, automated downloads, the planned volume and spacing, retry policy, and Azure-only storage and retention of the raw responses and receipts. Allow separate review for derived publication. The [CPCB website policy](https://cpcb.gov.in/website-policy) permits downloading and printing and requires prior approval for other proposed uses. No provider-confirmed cloud access, numeric CPCB rate limit or written approval is recorded. Credit CPCB by dataset and bulletin date and retain the source URLs in the private evidence. A successful historical laptop trial grants no permission for cloud collection.
3. Confirm that the CPCB real-time station inventory API resource `3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69` is covered by the [Government Open Data License](https://data.gov.in/Godl) and verify the API key's account-specific limits. The licence calls for provider, dataset, source URL or identifier, release date or version, and licence attribution, with no implication of endorsement. Track that citation privately even if nothing is publicly released. The request's `limit=500` is a result limit. A numerical API rate limit is unconfirmed.
4. Use NOAA/NCEP GFS 06 UTC with 13 leads from +3h through +39h at three-hour intervals. The collector spaces requests to NOMADS by at least 10 seconds after each response. Use only the existing variable and regional subset. Credit NOAA/NCEP and retain cycle, leads and URLs. Check the current [NOMADS guidance](https://nomads.ncep.noaa.gov/info.php?page=gribfilter) and [NWS terms](https://www.weather.gov/disclaimer). Honor throttling and skip the issue if the required cycle or source is unavailable.
5. Confirm the target calendar. The collector expects one issue dated 22:00 IST on the evening before the target day. Verify the applicable Delhi government holiday calendar before any 2027 target. Begin at 21:15 IST only after the 19:00 IST observation cutoff. The source plan is two national bulletins (issue date minus one and six days), a station directory, up to 39 station XLSX exports, one OGD inventory and 13 GFS subsets. CPCB/OGD code uses a two-second per-host gap for its default transfers and bounded retries for transport errors. Treat a 401, 403, 429, stale OGD inventory, incomplete response or reduced provider capacity as a stop and review condition. No automated rerun or alternate source is in scope.

## Stage the approved model release and secret

Perform each cloud write below only after explicit approval for that specific data and scope. Use the existing account, containers and vault returned from deployment `phase14b-private` in group `rg-delhi-aqi-pilot`. The job's identity already has Blob Data Reader on `release`, Blob Data Contributor on `issues`, and Key Vault Secrets User on the dedicated vault. Use a separate operator identity with a temporary Blob Data Contributor grant scoped to the `release` container and a temporary Key Vault Secrets Officer grant scoped to this dedicated vault. Retain an independent monitor identity with job execution read and Blob Data Reader scoped to `issues`. Confirm role propagation. Remove temporary write grants once each transfer is verified.

From the repository root, set `$py = '.venv-13a/Scripts/python.exe'`, `$rg = 'rg-delhi-aqi-pilot'` and `$region = 'centralindia'`. Obtain `$account`, `$vault` and `$image` from deployed resources. Use the actual immutable `ghcr.io/…@sha256:…` reference. Keep subscription and operator identifiers private.

Before transfer, verify the exact local release inventory and all eight model hashes against the pinned manifest. The same loader verifies model structure, features, categories, runtime versions and frozen training provenance.

```powershell
@'
from pathlib import Path
from phase10.artifacts import load_release
from phase13a.features import schemas

bundle = Path("data/serving/phase10/phase10a-v1")
models, digest = schemas()
expected = {"manifest.json", *(name + (".json" if name.startswith("daily_warning_") else ".ubj") for name in models)}
assert {item.name for item in bundle.iterdir()} == expected
load_release(bundle, digest)
print(f"{len(expected)} validated release files, manifest SHA-256 {digest}")
'@ | & $py -B -
if ($LASTEXITCODE) { throw 'Release verification failed' }
```

The pinned manifest SHA-256 is `c3a08ce4be9c58c64cee611a209fbd2036dcc334cbb32dd8ce5744b2f0f436c8`. After approval and successful verification above, upload the nine files at the root of `release` using Entra authentication. Stop on an unexpected existing object. On an interrupted upload, compare existing objects byte for byte and resume only missing files.

```powershell
$bundle = 'data/serving/phase10/phase10a-v1'
$files = @(Get-ChildItem -LiteralPath $bundle -File)
if ($files.Count -ne 9) { throw 'Unexpected release inventory' }
foreach ($file in $files) {
    az storage blob upload --subscription $sub --account-name $account --container-name release --auth-mode login --name $file.Name --file $file.FullName --overwrite false --if-none-match '*' --only-show-errors -o none
    if ($LASTEXITCODE) { throw "Upload stopped at $($file.Name)" }
}
```

List the private container and require exactly the nine names. Download each blob with `az storage blob download --subscription $sub --account-name $account --container-name release --auth-mode login --name <name> --file <new-private-path> --overwrite false --only-show-errors -o none` into an empty restricted folder. Compare SHA-256 for all nine with their local originals, then remove the temporary role and copy under the approved retention procedure. Never include trial evidence or upstream data in this transfer.

For the separately approved key setup, use Azure Portal → the existing dedicated Key Vault → Secrets → Generate/Import. Choose Manual, name the secret `ogd-key`, paste the existing key directly into the secret value field, save, and confirm the new version is enabled using metadata only. Remove the temporary operator secret role. Keep the value out of terminal commands, browser automation, screenshots, clipboard tools, issue logs and Git. The job reads it at runtime through its existing managed identity. Do not test it by running a live request or printing the secret.

## One attended run after approval

1. Confirm the nine verified blob hashes, enabled secret version, source approvals, dates, credit, spending limit, no active execution, and the monitoring identity. Set `$target` to the next IST civil day in YYYY-MM-DD format. Preview the same template at the same digest and location in manual mode. The disabled baseline preview reported differences in the two service URL expressions, role principal references, and Azure-generated storage encryption and permanent-delete defaults. Compare those properties with live resource values and allow only the verified baseline differences and the forecast job's switch from disabled smoke to manual collection. Stop on structural changes, unexpected permission changes or any proposed create/delete.

   ```powershell
   az deployment group what-if --subscription $sub -g $rg -f phase14a/azure/main.bicep -p location=$region image=$image mode=manual
   az deployment group create --subscription $sub -g $rg -n phase14c-attended -f phase14a/azure/main.bicep -p location=$region image=$image mode=manual
   ```

2. Read back the image digest, manual trigger, empty smoke arguments, `ENABLE_COLLECTION=approved`, one replica, zero platform retries, 0.5 vCPU, 1 GiB and 3,600-second timeout. After separate approval to start this issue, invoke the manual start once at **21:15 IST**. Record the execution name and start timestamp. If the start response is ambiguous, inspect history before taking another action.

   ```powershell
   az containerapp job start --subscription $sub -g $rg -n delhi-forecast
   az containerapp job execution list --subscription $sub -g $rg -n delhi-forecast -o table
   ```

3. From an independent operator session run the existing [monitor](monitor.py) at **21:20**, **21:50** and **22:05 IST**. Treat exit 1 as an alert and exit 2 as a monitoring failure. Exit 0 before the deadline can mean pending. Collect only the latest sanitized failure stage/code, execution metadata, output hashes and counts for reporting. Keep source bytes and forecast values in private storage.

   ```powershell
   & $py -B -m phase14a.monitor $target $sub $rg $account
   ```

4. Save execution-scoped one-minute maximum memory samples from the existing Azure Monitor metrics once they appear. Set `$jobId` from `az containerapp job show --subscription $sub -g $rg -n delhi-forecast --query id -o tsv`. Set `$execution` to this run's name and `$fromUtc` and `$toUtc` to the UTC bounds enclosing its start and finish.

   ```powershell
   az monitor metrics list --subscription $sub --resource $jobId --metrics UsageBytes RestartCount --aggregation Maximum --interval PT1M --filter "executionName eq '$execution'" --start-time $fromUtc --end-time $toUtc -o json
   ```

5. After the execution reaches a terminal state, return the backend to disabled mode with the same digest through the approved rollback and confirm the job again has `--smoke` and collection disabled. Never schedule or publish. If it failed, preserve checkpoints and follow the attended [recovery procedure](PILOT.md#independent-monitoring-and-recovery). A retry requires explicit review with no active execution and enough time in the current issue window.

   ```powershell
   az deployment group what-if --subscription $sub -g $rg -f phase14a/azure/main.bicep -p location=$region image=$image mode=disabled
   az deployment group create --subscription $sub -g $rg -n phase14c-disabled -f phase14a/azure/main.bicep -p location=$region image=$image mode=disabled
   ```

## Pilot acceptance

| Gate | Pass condition |
|---|---|
| Start and data availability | One execution by 21:20 IST. All 56 expected receipt/payload pairs pass integrity, source-time and feature validation. Use the same-day complete OGD inventory and the exact approved GFS cycle. At least five city stations contribute to the required city aggregates, and the eligible station set is nonempty. Record counts and reasons for exclusion. |
| Verification and clock | Verification is present by 21:50. Any missed signal requires review. The hard cutoff for receipts and verification is before 22:00. Scheduled issue is 22:00 IST. The actual generation time is at or after that time and before the 22:05 acceptance checkpoint. |
| Prediction completeness and integrity | A single completed batch, one finite Delhi AQI in range 0–500 and exactly 24 aligned finite nonnegative values per eligible station. Station IDs match verification. `phase14a.monitor` reports `ready` by 22:05. V1 and canonical V2 agree, with pinned model hash, V1 SHA-256 and valid window. `published_at` is null and both outputs stay private. |
| Runtime and memory | One successful execution under 50 minutes from the 21:15 start as the target and no more than the configured 60-minute timeout. No retries, restarts or OOM. Require maximum reported `UsageBytes` below 900 MiB as the pilot headroom target against the 1 GiB limit. A missing metric leaves memory headroom unverified. A one-minute sample is not a measurement of the instantaneous peak. |
| Cost | No unexpected service or metered activity, spend stays within the approved one-run ceiling, and the spending limit remains on. Capture actual incremental charges after billing data posts. Do not treat a zero-row query as a finalized bill. |

The offline replay and successful smoke test exercise separate parts of the system. This acceptance procedure also tests live data availability, cloud egress, credential access, integrity checks and Azure timing.
