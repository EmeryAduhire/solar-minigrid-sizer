-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- Creates the two tables the Solar Mini-Grid Sizer uses.

create table if not exists app_users (
  email       text primary key,
  salt        text not null,
  hash        text not null,
  role        text not null default 'user',
  approved    boolean not null default false,
  created_at  text
);

create table if not exists app_projects (
  id          text primary key,
  name        text not null,
  owner       text not null,
  shared_with jsonb not null default '[]'::jsonb,
  data        jsonb not null default '{}'::jsonb,
  updated_at  text
);

-- Lock the tables: only the server key used by the app (service_role) can read/write.
alter table app_users enable row level security;
alter table app_projects enable row level security;
