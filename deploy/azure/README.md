# Azure reference deployment

`main.bicep` is a reference template for Container Apps, a managed identity and optional Azure OpenAI.
It was not deployed or validated against Azure in this build (no live Azure access).

Before use: replace the image placeholder, add PostgreSQL Flexible Server with Entra authentication,
grant the identity the Azure OpenAI "Cognitive Services OpenAI User" role, and set `ENABLE_FAULT_INJECTION=false`
(already set in the template). Keep AUTH_KEYS in Key Vault, not in the template.

```bash
az deployment group create -g <rg> -f deploy/azure/main.bicep -p chatDeployment=<deployment>
```
