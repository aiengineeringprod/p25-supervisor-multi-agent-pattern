// Reference template (not deployed or verified in this build). Container Apps for the API and UI,
// PostgreSQL Flexible Server, Azure OpenAI chat deployment and a user-assigned managed identity.
@description('Short name used for resource names.')
param appName string = 'p25-supervisor'
param location string = resourceGroup().location

@description('Azure OpenAI chat deployment name. Leave empty to keep the fixture planner.')
param chatDeployment string = ''

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${appName}-id'
  location: location
}

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${appName}-logs'
  location: location
  properties: { retentionInDays: 30, sku: { name: 'PerGB2018' } }
}

resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${appName}-env'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: { customerId: logs.properties.customerId, sharedKey: logs.listKeys().primarySharedKey }
    }
  }
}

resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${appName}-api'
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identity.id}': {} } }
  properties: {
    managedEnvironmentId: env.id
    configuration: {
      ingress: { external: false, targetPort: 8000 }
      secrets: []
    }
    template: {
      containers: [
        {
          name: 'api'
          image: 'REPLACE_WITH_ACR_IMAGE/p25-api:1.0.0'
          env: [
            { name: 'MODEL_PROVIDER', value: empty(chatDeployment) ? 'fixture' : 'azure' }
            { name: 'AZURE_OPENAI_CHAT_DEPLOYMENT', value: chatDeployment }
            { name: 'ENABLE_FAULT_INJECTION', value: 'false' }
          ]
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 3 }
    }
  }
}

output apiName string = api.name
