# ADR 0003: Entra ID scopes for the Copilot agent

Status: proposed (not deployed), 2026-12-08

## Context
Through Microsoft 365 Copilot, any licensed user could otherwise trigger an irreversible CRM write.

## Decision
- **One app registration** for the Lead Desk API, exposing three delegated scopes:
  - `Runs.Read`: read run records.
  - `Runs.ReadWrite`: start runs. This qualifies and drafts but never writes to the CRM.
  - `Approvals.Decide`: approve or reject. The API also requires the **Approver** app role, so a consented scope alone is not enough.
- **Authentication:** the plugin authenticates with `OAuthPluginVault`, which uses the Teams Developer Portal OAuth registration. No secrets go in the package.
- **Downstream access:** the API calls the CRM with an on-behalf-of token or a managed identity, never with the user's Copilot token.
- **Conditional Access:** require a compliant device for `Approvals.Decide`.
- **Defence in depth:** the Copilot `confirmation` card is a UX safeguard, not an access control. The API enforces the scope and role on every call.

## Consequences
- Revoking the Approver role stops approvals without touching the agent.
- Audit: every decision is a `RunRecord` event (`approval_granted` or `approval_denied`), with the caller's object ID to be logged by the API.
