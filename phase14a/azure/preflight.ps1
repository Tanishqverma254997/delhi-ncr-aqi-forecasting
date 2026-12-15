# Read-only Azure public cloud inventory. Never log in, register providers or change defaults.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][guid]$Subscription,
    [ValidatePattern('^[a-z0-9]+$')][string]$Region = 'centralindia',
    [ValidatePattern('^[A-Za-z0-9_.-]+$')][string]$ExistingGroup
)
$ErrorActionPreference = 'Stop'
if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
    Write-Output 'BLOCKED - Azure CLI unavailable. No subscription checks performed.'
    exit 2
}
$root = "https://management.azure.com/subscriptions/$Subscription"
function Read-ArmInventory([string]$Endpoint) {
    $raw = az rest --method get --url "$root$Endpoint" --subscription "$Subscription" --only-show-errors --output json 2>$null
    if ($LASTEXITCODE -ne 0) { throw 'ARM read failed' }
    $doc = $raw | ConvertFrom-Json
    if (-not $doc -or $doc.nextLink) { throw 'Missing or partial ARM response' }
    return $doc
}
function Test-ArmAction($Entries, [string]$Action) {
    foreach ($entry in $Entries) {
        if ($entry.condition) { continue }
        $allow = $entry.actions | Where-Object { $Action -like $_ }
        $except = $entry.notActions | Where-Object { $Action -like $_ }
        if ($allow -and -not $except) { return $true }
    }
    return $false
}
$blocked = $false
$stage = 'subscription'
try {
    $sub = Read-ArmInventory '?api-version=2022-12-01'
    $enabled = $sub.subscriptionId -eq "$Subscription" -and $sub.state -eq 'Enabled'
    $limited = $sub.subscriptionPolicies.spendingLimit -eq 'On'
    Write-Output "Enabled subscription = $enabled. Spending limit on = $limited."
    if (-not ($enabled -and $limited)) { $blocked = $true }

    $stage = 'region'
    $regions = (Read-ArmInventory '/locations?api-version=2022-12-01').value
    $location = $regions | Where-Object name -EQ $Region
    if (-not $location) { throw 'Region unavailable' }
    $types = @{
        'Microsoft.App' = @('jobs','managedEnvironments')
        'Microsoft.Storage' = @('storageAccounts')
        'Microsoft.KeyVault' = @('vaults')
    }
    foreach ($provider in $types.Keys) {
        $stage = $provider
        $info = Read-ArmInventory "/providers/${provider}?api-version=2021-04-01"
        $registered = $info.registrationState -eq 'Registered'
        foreach ($type in $types[$provider]) {
            $resource = $info.resourceTypes | Where-Object resourceType -EQ $type
            $listed = $resource.locations -contains $location.displayName
            Write-Output "$provider/$type registered = $registered. Listed in $Region = $listed."
            if (-not ($registered -and $listed)) { $blocked = $true }
        }
    }
    $stage = 'permissions'
    $scope = if ($ExistingGroup) { "/resourceGroups/$ExistingGroup" } else { '' }
    $permissions = (Read-ArmInventory "$scope/providers/Microsoft.Authorization/permissions?api-version=2022-04-01").value
    $actions = @(
        'Microsoft.Resources/deployments/write','Microsoft.Resources/deployments/whatIf/action',
        'Microsoft.App/managedEnvironments/write','Microsoft.App/managedEnvironments/join/action',
        'Microsoft.App/jobs/write','Microsoft.App/jobs/start/action','Microsoft.App/jobs/executions/read',
        'Microsoft.Storage/storageAccounts/write','Microsoft.Storage/storageAccounts/blobServices/write',
        'Microsoft.Storage/storageAccounts/blobServices/containers/write','Microsoft.KeyVault/vaults/write',
        'Microsoft.Authorization/roleAssignments/write'
    )
    if (-not $ExistingGroup) { $actions += 'Microsoft.Resources/subscriptions/resourceGroups/write' }
    foreach ($action in $actions) {
        if (-not (Test-ArmAction $permissions $action)) {
            Write-Output "UNCONFIRMED - $action"
            $blocked = $true
        }
    }
} catch {
    Write-Output "BLOCKED - incomplete read at $stage. Check sign-in, scope and read permissions."
    exit 2
}
Write-Output 'MANUAL - confirm student offer, credit balance, expiry, policy, quota, capacity, IAM conditions and deny assignments per PILOT.md.'
if ($blocked) { exit 1 }
Write-Output 'Inventory checks passed. Manual gates remain. No deployment authorized.'
