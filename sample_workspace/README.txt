Sales data export (fictional company, for the agent demo)

customers.csv  customer_id, name, segment (smb | mid-market | enterprise), region
orders.csv     order_id, customer_id, order_date (YYYY-MM-DD), amount_usd, status

Notes from the finance team:
- Only orders with status = 'completed' count as revenue. 'refunded' orders were paid back in full.
- Q3 2026 means order_date from 2026-07-01 through 2026-09-30, inclusive.
- Reports go in the reports/ folder as Markdown.
