-- External Agent Chat Bridge: conversations and messages for webhook-backed
-- Grok Bot agents (starting with TELM / תלם). Same tenancy pattern as the rest
-- of the control center — organization_id on every row; ownership enforced in
-- the API. Agent-only users are scoped to one agent_slug via users.data.

create table if not exists agent_chat_conversations (
  id               text primary key,
  organization_id  text not null,
  agent_slug       text not null,
  user_id          text not null references users(id) on delete cascade,
  title            text not null default '',
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  data             jsonb not null default '{}'::jsonb
);

create table if not exists agent_chat_messages (
  id               text primary key,
  organization_id  text not null,
  conversation_id  text not null references agent_chat_conversations(id) on delete cascade,
  role             text not null,                          -- user | assistant
  content          text not null,
  delivery_status  text not null default 'pending',        -- pending | delivered | failed
  created_at       timestamptz not null default now(),
  data             jsonb not null default '{}'::jsonb       -- delivery_error, reply_to_message_id
);

create index if not exists idx_agent_chat_conv_user
  on agent_chat_conversations (organization_id, user_id, agent_slug, updated_at desc);
create index if not exists idx_agent_chat_msg_conv
  on agent_chat_messages (conversation_id, created_at);
create index if not exists idx_agent_chat_msg_org
  on agent_chat_messages (organization_id, conversation_id);

alter table agent_chat_conversations enable row level security;
alter table agent_chat_messages enable row level security;
