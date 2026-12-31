# HybridHPC Autopilot dashboard

React/Vite frontend for the academic hybrid compute cluster. The dashboard displays node health and telemetry age, workload summaries, incidents, AI diagnosis, administrator approval, execution and verification history.

See the [project overview](../README.md), [setup guide](../docs/SETUP.md) and [architecture](../docs/ARCHITECTURE.md).

## Build

Use a compatible Node.js installation and the existing lockfile.

```sh
npm ci
npm run build
```

The built assets require the configured backend, private authentication and deployment-specific data sources. This is not a standalone mock dashboard. Offline timestamp/freshness tests can be run from the repository root:

```sh
node --test tests/freshness.test.mjs
```

Do not add public login keys or bypass session checks for demonstration. Actual screenshots are pending.
