# Offline source validation

These tests operate on synthetic inputs and the checked-in source. They do not connect to AWS, Slurm, Prometheus, a database, Gemini or a live cluster, and never execute a repair.

From repository root:

```sh
python3 -m unittest discover -s tests -v
node --test tests/freshness.test.mjs
```

Python uses only the standard library. For modules whose normal imports initialize private infrastructure dependencies, the tests extract and execute the actual named policy functions from the checked-in Python source using the parsed AST; the standalone recovery module is loaded directly. The diagnostic adapter uses a mock provider object. This avoids replacing business logic with test copies while excluding infrastructure and service initialization. Browser freshness checks exercise the original exported JavaScript function using Node's built-in test runner.

Coverage includes threshold boundaries, sustained/changed/missing evidence, false stall prevention, wrong worker, stale or duplicate recovery samples, natural recovery, malformed or unsupported AI recommendations and dashboard expiration. Source syntax and documentation file links are checked as well.

The workflow also parses illustrative configuration YAML and builds the frontend from its package lock. These checks are **unit and build checks**, not end-to-end authentication, live scheduling, model accuracy, database restore, Ansible deployment or production verification. Historical evaluations are reported separately in [evaluation notes](../docs/EVALUATION.md).

## Optional backend smoke check

After installing the direct dependencies in a disposable virtual environment, run `python tests/smoke_backend.py` from repository root. This checks that missing private enrollment fails closed, generates temporary synthetic enrollment and imports the actual FastAPI app, verifies the OpenAPI routes, then exercises three rejected unauthenticated requests in-process. It does not run the application lifespan, connect to a database, call an AI provider, issue a repair or prove complete access control. The temporary enrollment is removed automatically. The CI backend-smoke job installs and checks dependencies before this test.
