# Archived production deployment (2026-08-21)

This directory preserves the deployment configuration for the production
environment inherited with the original codebase.

It is historical reference only. Nothing under this directory is an active
deployment target, and the GitHub Actions workflows stored here cannot run from
their archived location.

Archived material includes:

- GitHub Actions workflows for the old direct VPS deployment;
- VPS, systemd, Nginx, database-operations, and deployment scripts;
- production/VPS environment templates;
- the old VPS deployment and database runbooks;
- the old local-development runbook that connected to the production database;
- production-specific TradingAgents integration notes and scheduled scripts.
- SSI backfill/audit output captured from production operations, including SSH
  diagnostic logs.
- the superseded AI Chat production-readiness runbook;
- historical GPT-5.5 and DeepSeek production smoke/matrix artifacts formerly
  stored under the active `output/ai_chat_eval` tree.

Old environment identity:

- domain: `trading.panvnstock.com`;
- VPS: `23.142.84.61`;
- application directory: `/opt/tradingweb`.

Do not copy these files back into active paths without reviewing every host,
domain, credential reference, database role, service name, and data-mutation
step for the new environment.
