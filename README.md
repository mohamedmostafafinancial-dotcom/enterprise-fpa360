# ENTERPRISE FP&A 360

A bilingual finance planning web application with a React/TypeScript client, a Python API and a PostgreSQL database. The local demonstration uses synthetic data and different demo users for submission and approval. It does not require Supabase or a paid service.

## Run the local demonstration

Requires Python 3.11+, Node 22+, and a supported `embedded-postgres` platform (a native PostgreSQL instance can be used instead). Run in separate terminals from the repository root:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
npm ci --prefix web
npm run build --prefix web
node web/db-local.mjs
```

Then, with that virtual environment active:

```sh
export FPA_DEMO=1
export DATABASE_URL=postgresql://fpa_app:local-demo-app@127.0.0.1:55436/postgres
python -m backend.server
```

Open `http://127.0.0.1:8066` in your browser. Do not upload real data into the demo. `web/db-local.mjs` starts a disposable demonstration cluster with fixed, local-only credentials. Use `FPA_TEST_DB_DIR` with a new directory to create a clean demo. Do not reuse an application demo or test database for live data. The role chooser is deliberately restricted to loopback.

1. Sign in as Financial Analyst. Under Financial Data, choose workbook pack or a normalized CSV/XLSX import. Validate and stage it.
2. Sign out and use the CFO reviewer. Enter a review reason, approve the staged batch, and select the approved workbook in the data filter or use the company actuals view for approved ledger imports.
3. Use period and dimension filters, inspect source rows, prepare a budget or forecast draft, and submit it. Only a different approver can approve it. Review versions, spending commitments, profitability, cash and aging, or export management reports. An approved version is immutable; clone it for a revision.
4. The scenario lab runs isolated what-if calculations. The financial analyst page uses rules tied to underlying metrics and never authorizes financial actions.

## Test

```sh
python -m unittest discover -s tests -v
cd web && node smoke.mjs
```

For HTTP tests, start a fresh disposable demo cluster and set the environment shown above. Browser smoke also requires local Chrome and an approved workbook; use `TEST_URL`, `TEST_SCREENSHOTS` and `CHROME_PATH` to override defaults. For workbook acceptance, use `python -m tests.prepare_blind_input /path/to/original.xlsx /path/to/operating_inputs.xlsx` to exclude every non-operational sheet, then `python -m tests.blind /path/to/operating_inputs.xlsx .test-output`, then `python tests/compare_controls.py /path/to/answer_key_workbook.xlsx .test-output/computed-before-control.json`. The comparison happens outside the app. No supplied input workbook or answer key is checked in.

[Architecture](docs/ARCHITECTURE.md) · [Financial model](docs/FINANCIAL_MODEL.md) · [Deployment and recovery](docs/DEPLOYMENT.md) · [Coverage and gaps](docs/KNOWN_LIMITATIONS.md)
