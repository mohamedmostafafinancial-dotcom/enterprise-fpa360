# Financial model fpa-1.0

## Amounts and sourcing

- Company reports use a single base currency. A source row in a different currency is rejected, not summed. The NOVA workbook format uses SAR. Currency conversion and consolidated multi-currency reporting are not implemented.
- The generic signed import multiplies raw debit-positive amounts by the account's normal sign; the original row and amount are stored separately. Workbook amounts are already in report presentation signs and are not converted. Source trace: input filename or workbook sheet, row number, reference, tenant, period, and batch checksum. Formats are CSV UTF-8 and values-only XLSX. The maximum upload is 4 MB. Trial balance and general ledger require net debits and credits of zero by entity and period. Keep consolidated, branch, and entity rows separate to prevent duplication.
- Only approved company actuals feed the ledger view. The NOVA-style workbook is a separate dataset, not an overwrite of company accounts, actuals, or budgets. Its named budget sheet is approved together with the pack and is not a live company budget version. Imported AR/AP and other specialized generic flat sources are staged, but the aging schedules currently use the pack or the dedicated open-item workflow.
- Period dates use Gregorian calendar months. For executive reports, snapshot values are period-end, not a sum across months. A missing actual, zero denominator, or incomplete calculation prerequisite is unavailable. Cash forecasts retain the opening amounts submitted and flag roll-forward differences.

## Equations

| KPI | Calculation | Source/prerequisite |
|---|---|---|
| Revenue | Sum mapped revenue accounts | Selected approved actual row amounts |
| Revenue growth | (Current - same period prior year) / prior-year revenue × 100 | Both actual periods and positive denominator |
| Gross profit and margin | Revenue - COGS; gross profit / revenue × 100 | Mapped revenue and COGS |
| Operating expenses | Operating expense accounts plus separate payroll accounts | Map each row once |
| EBITDA / margin | Gross profit - OpEx excluding separately mapped D&A; divided by revenue for margin | When D&A are missing, an EBITDA proxy from supplied expense lines, not proof of EBITDA on final accounts |
| Operating profit | EBITDA - depreciation - amortization | Both D&A inputs, including explicit zeros where appropriate |
| Net profit / margin | Operating profit - interest - tax; divided by revenue for margin | Interest and tax must be supplied expressly; no invented zeros |
| Actual cash, AR and AP | Selected closing-period mapped balance amounts | Not cash forecast or invoice aging totals |
| Forecast cash | Closing value of latest supplied direct forecast period, else last 13-week closing value | Approved dataset with required inputs |
| Net working capital | Cash + AR + inventory + other current assets - AP - other current liabilities | Closing mapped balances; explicit zeros where applicable |
| DSO | Average of opening and closing AR / credit sales × selected calendar days | Explicit credit sales; revenue is not substituted |
| DPO | Average AP / credit purchases × calendar days | Explicit credit purchases; COGS is not substituted |
| DIO | Average inventory / COGS × calendar days | Both inventory balances and positive COGS |
| Cash conversion cycle | DSO + DIO - DPO | All days measures |
| Budget availability | Approved budget - approved actual expenditure - open commitments | Account, month, department, project |
| Budget utilization | Actual expenditure / approved budget × 100 | Positive approved expense budget |
| Plan variance | Actual - approved plan; divide by absolute plan for percent | Both measures; expenses invert favorability |
| Forecast accuracy | 100 - absolute revenue forecast error / positive actual revenue × 100 | Revenue only. Not clipped at zero |
| Product contribution | Units × (selling price - per-unit cost) | Workbook product rows; not fully allocated profit |
| Direct cash | Opening + receipts - supplier payments - payroll - CAPEX + other net flows | Explicit monthly cash inputs or signed dated weekly flows |
| Indirect operating cash | Net income + D&A - increase in AR - increase in inventory + increase in AP + other adjustments | All components, with other adjustments configured |
| Scenario cash sensitivity | Negative scenario revenue × added delay days / baseline calendar days | Proxy, not a forecast receivable ledger; changes never post to actuals |
| Funding gap | max(0, configured floor - forecast closing cash) | Forecast balance and policy |

Financial calculations run on Decimal. Base data and plan lines retain up to four decimals; percentage and calculated forecast amounts round half up to two decimal places. The display rounds localized amounts to at most two decimals. Monthly driver growth compounds from the last actual period. The preview's AR/AP drivers use 30-day sales and COGS proxies; the proxies are not approved balances and are not used for DSO/DPO.
