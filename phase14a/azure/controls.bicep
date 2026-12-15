// Separate, opt-in controls for a dedicated resource group after permission.
@description('Operator address for failure and budget notifications')
param email string
@description('First day of current billing month in UTC ISO 8601, e.g. 2026-12-01T00:00:00Z')
param startDate string
@description('Amount in subscription billing currency, not necessarily USD')
@minValue(1)
param amount int
param alertsEnabled bool = false

resource job 'Microsoft.App/jobs@2024-03-01' existing = {
  name: 'delhi-forecast'
}
resource budget 'Microsoft.Consumption/budgets@2024-08-01' = {
  name: 'delhi-monthly'
  properties: {
    category: 'Cost'
    amount: amount
    timeGrain: 'Monthly'
    timePeriod: {
      startDate: startDate
    }
    notifications: {
      halfway: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 50
        thresholdType: 'Actual'
        contactEmails: [email]
      }
      limit: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 100
        thresholdType: 'Actual'
        contactEmails: [email]
      }
    }
  }
}
resource group 'Microsoft.Insights/actionGroups@2023-01-01' = if (alertsEnabled) {
  name: 'delhi-ops'
  location: 'global'
  properties: {
    groupShortName: 'aqi-ops'
    enabled: true
    emailReceivers: [
      {
        name: 'operator'
        emailAddress: email
        useCommonAlertSchema: true
      }
    ]
  }
}
resource failed 'Microsoft.Insights/metricAlerts@2018-03-01' = if (alertsEnabled) {
  name: 'delhi-job-failure'
  location: 'global'
  properties: {
    description: 'Check private issue checkpoints and execution history before resuming.'
    severity: 2
    enabled: true
    scopes: [job.id]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'failed'
          criterionType: 'StaticThresholdCriterion'
          metricNamespace: 'Microsoft.App/jobs'
          metricName: 'Executions'
          timeAggregation: 'Total'
          operator: 'GreaterThan'
          threshold: 0
          dimensions: [
            {
              name: 'state'
              operator: 'Include'
              values: ['Failed']
            }
          ]
        }
      ]
    }
    actions: [
      { actionGroupId: group.id }
    ]
  }
}
