// Compliance Copilot on Azure Container Apps (consumption plan, scale to zero).
// Resources: Log Analytics (daily cap) + Application Insights, Storage account + Azure Files share
// (shared /data volume), Container Apps environment, the API (Container App) and the scheduled
// refresh (Container Apps Job). Designed to stay inside the Azure for Students free grants.
//
// Deploy: see docs/03-deployment.md.

@description('Azure region; must be allowed by the subscription policy (student subscriptions restrict regions).')
param location string = resourceGroup().location

@description('Short prefix for resource names.')
@maxLength(12)
param prefix string = 'copilot'

@description('Container image, e.g. ghcr.io/<owner>/eu-compliance-copilot:<tag>.')
param image string

@description('LLM provider and pinned model for answers.')
param llmProvider string = 'azure'
param llmModel string = 'gpt-5-mini'

@description('Azure OpenAI resource endpoint, e.g. https://<resource>.openai.azure.com/, with deployments named after llmModel and embedModel.')
param azureOpenAiEndpoint string
@secure()
param azureOpenAiApiKey string
@description('Azure OpenAI deployment of text-embedding-3-small (hybrid retrieval).')
param embedModel string = 'embed-small-eu'

@secure()
@description('Optional; only needed if llmProvider is groq.')
param groqApiKey string = ''

@secure()
@description('Optional; only needed if llmProvider is openai (paid: capped per day).')
param openaiApiKey string = ''

@description('Daily token cap for a paid answer model (0 = no cap). Past it, answers fall back to the verbatim extracts.')
param llmDailyTokens int = 100000

@description('Refresh schedule (cron, UTC). Default: Mondays 03:00.')
param refreshCron string = '0 3 * * 1'

@description('Private registry credentials; leave empty for a public GHCR image.')
param registryServer string = 'ghcr.io'
param registryUsername string = ''
@secure()
param registryPassword string = ''

var suffix = uniqueString(resourceGroup().id)
var shareName = 'copilot-data'
var useRegistryCreds = !empty(registryPassword)

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${prefix}-logs-${suffix}'
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: json('0.1') } // protects the student credit
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: '${prefix}-ai-${suffix}'
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logs.id
  }
}

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: take(toLower('${prefix}st${suffix}'), 24)
  location: location
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  properties: {
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    supportsHttpsTrafficOnly: true
  }
}

resource fileService 'Microsoft.Storage/storageAccounts/fileServices@2023-05-01' = {
  parent: storage
  name: 'default'
}

resource share 'Microsoft.Storage/storageAccounts/fileServices/shares@2023-05-01' = {
  parent: fileService
  name: shareName
  properties: { shareQuota: 5 }
}

// Explicit mode: left unset, this subscription gets an "express" environment, which rejects
// Azure Files storage and Container Apps jobs (environmentMode needs API 2026-07-01+).
resource env 'Microsoft.App/managedEnvironments@2026-07-01' = {
  name: '${prefix}-cae-${suffix}'
  location: location
  properties: {
    environmentMode: 'WorkloadProfiles'
    workloadProfiles: [
      { name: 'Consumption', workloadProfileType: 'Consumption' }
    ]
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

resource envStorage 'Microsoft.App/managedEnvironments/storages@2026-07-01' = {
  parent: env
  name: 'copilotdata'
  properties: {
    azureFile: {
      accountName: storage.name
      accountKey: storage.listKeys().keys[0].value
      shareName: shareName
      accessMode: 'ReadWrite'
    }
  }
  dependsOn: [ share ]
}

var secrets = concat(
  [
    { name: 'azure-openai-key', value: azureOpenAiApiKey }
    { name: 'appinsights-connection', value: appInsights.properties.ConnectionString }
  ],
  empty(groqApiKey) ? [] : [ { name: 'groq-api-key', value: groqApiKey } ],
  empty(openaiApiKey) ? [] : [ { name: 'openai-api-key', value: openaiApiKey } ],
  useRegistryCreds ? [ { name: 'registry-password', value: registryPassword } ] : []
)

var registries = useRegistryCreds ? [
  { server: registryServer, username: registryUsername, passwordSecretRef: 'registry-password' }
] : []

var envVars = concat(
  [
    { name: 'LLM_PROVIDER', value: llmProvider }
    { name: 'LLM_MODEL', value: llmModel }
    { name: 'AZURE_OPENAI_ENDPOINT', value: azureOpenAiEndpoint }
    { name: 'AZURE_OPENAI_API_KEY', secretRef: 'azure-openai-key' }
    { name: 'EMBED_MODEL', value: embedModel }
    { name: 'LLM_DAILY_TOKENS', value: string(llmDailyTokens) } // shared daily cap, counter on the persistent share
    { name: 'COPILOT_BUDGET_DB', value: '/data/budget.sqlite' }
    { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', secretRef: 'appinsights-connection' }
    { name: 'COPILOT_DATA_DIR', value: '/data' }
    { name: 'COPILOT_CACHE_DIR', value: '/tmp/copilot-cache' }
  ],
  empty(groqApiKey) ? [] : [ { name: 'GROQ_API_KEY', secretRef: 'groq-api-key' } ],
  empty(openaiApiKey) ? [] : [ { name: 'OPENAI_API_KEY', secretRef: 'openai-api-key' } ]
)

var dataVolume = [ { name: 'data', storageType: 'AzureFile', storageName: envStorage.name } ]
var dataMount = [ { volumeName: 'data', mountPath: '/data' } ]

resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-api'
  location: location
  properties: {
    managedEnvironmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
      secrets: secrets
      registries: registries
    }
    template: {
      containers: [
        {
          name: 'api'
          image: image
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: envVars
          volumeMounts: dataMount
          probes: [
            {
              type: 'Readiness'
              httpGet: { path: '/api/health', port: 8000 }
              initialDelaySeconds: 5
              periodSeconds: 30
            }
          ]
        }
      ]
      scale: {
        minReplicas: 0 // scale to zero: pay (from the free grant) only while serving
        // Keep 1: the per-client rate limiter, the daily token budget and the response cache live in one
        // process (budget persisted on /data). Scaling out needs a shared store (e.g. Redis) first.
        maxReplicas: 1
      }
      volumes: dataVolume
    }
  }
}

resource refresh 'Microsoft.App/jobs@2024-03-01' = {
  name: '${prefix}-refresh'
  location: location
  properties: {
    environmentId: env.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 1800
      replicaRetryLimit: 1
      scheduleTriggerConfig: {
        cronExpression: refreshCron
        parallelism: 1
        replicaCompletionCount: 1
      }
      secrets: secrets
      registries: registries
    }
    template: {
      containers: [
        {
          name: 'refresh'
          image: image
          command: [ 'python', '-m', 'copilot.refresh' ]
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: envVars
          volumeMounts: dataMount
        }
      ]
      volumes: dataVolume
    }
  }
}

output apiUrl string = 'https://${api.properties.configuration.ingress.fqdn}'
output refreshJobName string = refresh.name
output appInsightsName string = appInsights.name
