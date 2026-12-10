# Architecture

The React interface uses a same-origin API. The Python server owns validation, permissions, workflow transitions, and the Decimal financial model. PostgreSQL is authoritative. Company guards at both the API and row level are mandatory. Account mapping normalizes financial signs before reporting; statement balances distinguish snapshots from flows. Journals and historical approved versions are not edited in place.

Source records enter a staged, traceable batch. Only a different authorized user may approve it. A report reads accepted actuals, an explicit approved budget, a selected forecast, and a separate simulation; it never blends their amounts into one ledger. Unmapped accounts, unclear dates or currency, unbalanced trial balances and malformed source rows block approval. Required inputs that are not supplied appear as unavailable instead of as zero.

A local demonstration is synthetic and separate from live auth. Hosted operation requires Supabase Auth with an asymmetric signing key and a non-owner database role. Never deploy the demo switch against a real dataset. RLS is defense in depth, not a substitute for verifying signed identity and using parameterized queries. A database credential in the server is never sent to browsers.
