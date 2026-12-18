-- The office ("המשרד"): Liron's scheduled AI agents shown as a building with
-- floors, live status, a status log and knowledge sources for chat. Moved here
-- from the standalone liron-office app (Neon) so the control center manages it.
-- Same tenancy as the rest: organization_id + workspace_id on every row.

create table if not exists office_floors (
  id               text primary key,
  organization_id  text not null,
  workspace_id     text not null references workspaces(id) on delete cascade,
  name             text not null,
  kind             text not null default 'floor',           -- personal | freelance | comax | management | floor
  ord              integer not null default 0,
  legacy_id        text,
  created_at       timestamptz not null default now(),
  data             jsonb not null default '{}'::jsonb
);

create table if not exists office_agents (
  id               text primary key,
  organization_id  text not null,
  workspace_id     text not null references workspaces(id) on delete cascade,
  floor_id         text references office_floors(id) on delete set null,
  slug             text not null,                            -- the id a scheduled task reports with
  name             text not null,
  is_manager       boolean not null default false,
  status           text not null default 'idle',             -- idle | running | done | error
  updated_at       timestamptz,
  created_at       timestamptz not null default now(),
  data             jsonb not null default '{}'::jsonb,       -- role, color, ord, trigger_id, schedule, summary, task
  unique (organization_id, slug)
);

create table if not exists office_events (
  id               text primary key,
  organization_id  text not null,
  workspace_id     text not null references workspaces(id) on delete cascade,
  agent_id         text not null references office_agents(id) on delete cascade,
  status           text not null,
  at               timestamptz not null default now(),
  created_at       timestamptz not null default now(),
  data             jsonb not null default '{}'::jsonb        -- task
);

create table if not exists office_docs (
  id               text primary key,
  organization_id  text not null,
  workspace_id     text not null references workspaces(id) on delete cascade,
  agent_id         text not null references office_agents(id) on delete cascade,
  kind             text not null default 'file',             -- file | link
  title            text not null,
  created_at       timestamptz not null default now(),
  data             jsonb not null default '{}'::jsonb        -- url, content (text, capped), chars
);

create index if not exists idx_office_agents_ws on office_agents (organization_id, workspace_id);
create index if not exists idx_office_events_agent on office_events (agent_id, at desc);
create index if not exists idx_office_events_ws on office_events (organization_id, workspace_id, at desc);
create index if not exists idx_office_docs_agent on office_docs (agent_id);

alter table office_floors enable row level security;
alter table office_agents enable row level security;
alter table office_events enable row level security;
alter table office_docs enable row level security;
