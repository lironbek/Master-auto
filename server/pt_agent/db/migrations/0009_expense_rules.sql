-- Expense knowledge: what an expense is for, which customer it is re-billed to,
-- and rules that teach the module to classify similar expenses automatically
-- (vendor + name pattern → customer / category / re-bill / explanation).
-- The per-expense fields (customer_id, rebill, explanation, rule_id) live in
-- bl_expenses.data, so no change to that table is needed.

create table if not exists bl_expense_rules (
  id               text primary key,
  organization_id  text not null,
  workspace_id     text not null references workspaces(id) on delete cascade,
  vendor           text not null default '',               -- '' = any vendor
  match            text not null default '',               -- case-insensitive substring of the expense name; '' = any
  customer_id      text references bl_customers(id) on delete set null,
  category         text,                                   -- null = keep the expense's category
  rebill           boolean not null default false,         -- re-billed to the customer every month
  explanation      text not null default '',
  created_at       timestamptz not null default now(),
  data             jsonb not null default '{}'::jsonb
);

create index if not exists idx_bl_expense_rules_ws on bl_expense_rules (organization_id, workspace_id, created_at);
alter table bl_expense_rules enable row level security;
