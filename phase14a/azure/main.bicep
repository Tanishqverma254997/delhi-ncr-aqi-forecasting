// Private backend only. A deployment never publishes or starts a collection.
param location string = resourceGroup().location
@description('Public code-only Linux image pinned by digest. No credentials, evidence or fitted models.')
param image string
@allowed(['disabled', 'manual', 'scheduled'])
param mode string = 'disabled'

var suffix = uniqueString(resourceGroup().id)
var reader = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '2a2b9908-6ea1-4ae2-8e65-a410df84e7d1')
var writer = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')
var readSecrets = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4633458b-17de-408a-b874-0445c86b69e6')

resource store 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: 'aqipriv${suffix}'
  location: location
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  properties: {
    accessTier: 'Hot'
    supportsHttpsTrafficOnly: true
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    defaultToOAuthAuthentication: true
  }
}
resource blobs 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: store
  name: 'default'
  properties: {
    deleteRetentionPolicy: {
      enabled: true
      days: 7
    }
    containerDeleteRetentionPolicy: {
      enabled: true
      days: 7
    }
  }
}
resource release 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobs
  name: 'release'
  properties: { publicAccess: 'None' }
}
resource issues 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobs
  name: 'issues'
  properties: { publicAccess: 'None' }
}
resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: 'aqikv${suffix}'
  location: location
  properties: {
    tenantId: tenant().tenantId
    sku: {
      family: 'A'
      name: 'standard'
    }
    enableRbacAuthorization: true
    enablePurgeProtection: true
    softDeleteRetentionInDays: 7
  }
}
resource environment 'Microsoft.App/managedEnvironments@2026-07-01' = {
  name: 'delhi-consumption'
  location: location
  properties: {
    // Jobs need WorkloadProfiles mode even when Consumption is the only profile.
    environmentMode: 'WorkloadProfiles'
    // Leave the log destination unset. The provider rejects the literal 'none'.
    appLogsConfiguration: {}
    publicNetworkAccess: 'Enabled'
    zoneRedundant: false
    peerAuthentication: { mtls: { enabled: false } }
    peerTrafficConfiguration: { encryption: { enabled: false } }
    workloadProfiles: [
      {
        name: 'Consumption'
        workloadProfileType: 'Consumption'
        // ARM returns this default, but Bicep 0.49.2 omits it from WorkloadProfile.
        // Preserve it so what-if doesn't propose deleting the live value.
        #disable-next-line BCP037
        enableFips: false
      }
    ]
  }
}
resource job 'Microsoft.App/jobs@2024-03-01' = {
  name: 'delhi-forecast'
  location: location
  identity: { type: 'SystemAssigned' }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      replicaTimeout: 3600
      replicaRetryLimit: 0
      triggerType: mode == 'scheduled' ? 'Schedule' : 'Manual'
      manualTriggerConfig: mode == 'scheduled' ? null : {
        parallelism: 1
        replicaCompletionCount: 1
      }
      scheduleTriggerConfig: mode == 'scheduled' ? {
        cronExpression: '45 15 * * *'
        parallelism: 1
        replicaCompletionCount: 1
      } : null
    }
    template: {
      containers: [
        {
          name: 'forecast'
          image: image
          args: mode == 'disabled' ? ['--smoke'] : []
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            {
              name: 'STORAGE_URL'
              value: store.properties.primaryEndpoints.blob
            }
            {
              name: 'VAULT_URL'
              value: vault.properties.vaultUri
            }
            {
              name: 'ENABLE_COLLECTION'
              value: mode == 'disabled' ? 'disabled' : 'approved'
            }
          ]
        }
      ]
    }
  }
}

resource releaseAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(release.id, job.id, reader)
  scope: release
  properties: {
    principalId: job.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: reader
  }
}
resource issueAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(issues.id, job.id, writer)
  scope: issues
  properties: {
    principalId: job.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: writer
  }
}
resource secretAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(vault.id, job.id, readSecrets)
  scope: vault
  properties: {
    principalId: job.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: readSecrets
  }
}
output storageName string = store.name
output vaultName string = vault.name
output jobName string = job.name
