# Coverage and gaps

This is a working local development release, not a complete enterprise production release or an independent security assessment.

| Part | Working locally | Still missing or unverified |
|---|---|---|
| Executive command center | Time selection, KPI cards, monthly comparisons, chart, alerts and source trace | Formal management commentary approval and quarter/year chart buckets beyond date range |
| Financial imports | General CSV/XLSX staging, column/account mapping, sign handling, trial-balance and GL balance validation, workflow, checksum, audit and source rows; separate workbook pack | Cross-statement reconciliation, original byte retention, specialized feeds into each operational subledger, replacement/supersession flow, general ERP integrations |
| Budget and controls | Draft, version clone, submitted/approved/rejected states, lock, budget comparison, open commitments and available budget controls | Configurable approval limits/escalation, PO automation and full top-down/driver-based budget tooling |
| Forecast and variance | 1/3/12/18/24-month model, selected assumptions with reasons, versions, plan variance and follow-up | Full forecast statements, seasonality/headcount/FX and automated forecast overrides/incorporation of approved management adjustments |
| Profitability | Actual dimension groups and product contribution; tested standalone allocation and break-even formulas | Allocation posting, standard costing, complete cost accounting UI |
| Treasury and working capital | Direct monthly pack forecast, 13-week cash from dated inputs, indirect calculation when complete, aging and working-capital formulas | Live banking, invoice matching and payment tracking, forecasts of insufficiently sourced balances |
| Scenario lab | Default scenarios and adjustable revenue, cost, expense and collection assumptions; calculations isolated from actuals | Saved assumptions recalculate against the active baseline; expansion workflow and sensitivity grid are still missing |
| Reporting | 17 report selections with CSV, Excel and PDF export, bilingual headings | Final reporting templates, report approval, completed terminology review and fully bilingual free text |
| Financial analyst | Deterministic source-linked variance, cash and aging flags; works without any AI provider | External AI integration and factual quality review for model-written commentary |
| Permissions and audit | Company RLS, role gates, separate reviewer, audit writes, previous/new states, no runtime audit updates | Live auth, organization admin UI, delegated scope below company, notifications, multi-level approvals, assessor review, production load and backup recovery verification |

General import validation does not establish that historical data are complete. Users must verify the quality and completeness of the submitted source and account mapping. The NOVA workbook lacks D&A, tax/interest detail, and the inputs needed for full balance-sheet or collection-day formulas. Values the model cannot support stay unavailable. Its EBITDA result is a proxy, not evidence of final reported EBITDA.
