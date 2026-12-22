-- Farm management tables (Stage 1). Run in Supabase: SQL Editor -> New query -> paste all -> Run.
-- Needs supabase_setup.sql first (app_users, app_projects). Safe to run again: it deletes no data.
--
-- How it works: the complete farm stays in app_projects.data (nothing is lost, old farms still open).
-- save_farm() writes that record AND refreshes the tables below in one transaction: all or nothing.
-- The tables are for totals, searches and reports. Do not edit them by hand: the next save replaces them.
-- Money is in the farm's own currency; usd_rate = how many units of it make 1 USD.

do $$
begin
  if to_regclass('public.app_projects') is null then
    raise exception 'Run supabase_setup.sql first: app_projects is missing.';
  end if;
  if exists (select 1 from information_schema.columns where table_schema = 'public' and table_name = 'farms'
             and column_name = 'id' and data_type <> 'text') then
    raise exception 'An older draft of the farms table exists. Nothing was changed. Ask before going on.';
  end if;
end $$;

create table if not exists farms (
  id            text primary key references app_projects(id) on delete cascade,
  owner_email   text not null,
  name          text not null,
  holder_name   text,                            -- person, cooperative or company
  district      text,
  lat           numeric,
  lon           numeric,
  currency      text not null,
  usd_rate      numeric not null check (usd_rate > 0),
  is_demo       boolean not null,                -- example data, never counted in totals
  land_m2       numeric not null,
  planned_cost  numeric not null,
  actual_cost   numeric not null,
  income        numeric not null,
  net_profit    numeric not null,
  planned_kg    numeric not null,
  actual_kg     numeric not null,
  updated_at    text not null
);
create index if not exists farms_owner_idx on farms(owner_email);
create index if not exists farms_district_idx on farms(district);

create table if not exists farm_plots (
  farm_id text not null references farms(id) on delete cascade, id text not null,
  name text, area_m2 numeric, soil text, elevation_m numeric, slope_pct numeric, notes text,
  boundary jsonb,                                -- GeoJSON polygon, WGS84 (PostGIS column comes in Stage 3)
  primary key (farm_id, id)
);
create table if not exists seasonal_plans (
  farm_id text not null references farms(id) on delete cascade, id text not null,
  name text, start_date date, end_date date, notes text,
  primary key (farm_id, id)
);
create table if not exists farm_goals (
  farm_id text not null references farms(id) on delete cascade, id text not null,
  goal text, measure text, target numeric, achieved numeric, due_date date,
  primary key (farm_id, id)
);
create table if not exists crop_plans (
  farm_id text not null references farms(id) on delete cascade, id text not null,
  season text, plot text, crop text, area_m2 numeric, planting_date date, harvest_date date,
  watering text, acid_soil boolean, yield_t_ha numeric, price_per_kg numeric,
  primary key (farm_id, id)
);
create index if not exists crop_plans_crop_idx on crop_plans(crop, planting_date);
create table if not exists farm_performance (    -- planned against actual, one row per crop plan
  farm_id text not null references farms(id) on delete cascade, id text not null,
  crop text, season text, area_m2 numeric, planned_kg numeric, actual_kg numeric,
  planned_cost numeric, actual_cost numeric, planned_income numeric, income numeric, water_m3 numeric,
  primary key (farm_id, id)
);
create table if not exists crop_history (        -- crops grown before the farm used the app
  farm_id text not null references farms(id) on delete cascade, id text not null,
  plot text, season text, crop text,
  primary key (farm_id, id)
);
create table if not exists farm_workers (
  farm_id text not null references farms(id) on delete cascade, id text not null,
  name text, role text, phone text, daily_rate numeric,
  primary key (farm_id, id)
);
create table if not exists farm_tasks (
  farm_id text not null references farms(id) on delete cascade, id text not null,
  crop_plan_id text, task text, category text, due_date date, status text, done_on date,
  worker text, person_days numeric, input_item text, input_qty numeric, notes text,
  primary key (farm_id, id)
);
create index if not exists farm_tasks_due_idx on farm_tasks(status, due_date);
create table if not exists inventory (
  farm_id text not null references farms(id) on delete cascade, id text not null,
  item text, category text, unit text, min_stock numeric,
  primary key (farm_id, id)
);
create table if not exists inventory_transactions (
  farm_id text not null references farms(id) on delete cascade, id text not null,
  tx_date date, item text, tx_type text, qty numeric, cost numeric, crop_plan_id text, task_id text, note text,
  primary key (farm_id, id)
);
create table if not exists farm_expenses (
  farm_id text not null references farms(id) on delete cascade, id text not null,
  crop_plan_id text, spent_on date, category text, item text, amount numeric, note text,
  primary key (farm_id, id)
);
create table if not exists farm_income (
  farm_id text not null references farms(id) on delete cascade, id text not null,
  crop_plan_id text, received_on date, buyer text, qty_kg numeric, amount numeric,
  primary key (farm_id, id)
);
create table if not exists harvest_records (
  farm_id text not null references farms(id) on delete cascade, id text not null,
  crop_plan_id text, harvested_on date, harvested_kg numeric, lost_kg numeric, stored_kg numeric, note text,
  primary key (farm_id, id)
);
create table if not exists plant_health_reports (
  farm_id text not null references farms(id) on delete cascade, id text not null,
  seen_on date, plot text, crop text, method text, problem text, problem_type text, score_pct numeric, status text,
  primary key (farm_id, id)
);
create index if not exists plant_health_idx on plant_health_reports(problem, seen_on);
create table if not exists satellite_readings (
  farm_id text not null references farms(id) on delete cascade, id text not null,
  field text, image_date date, ndvi numeric, ndmi numeric, ndwi numeric, clear_pct numeric, level text, source text,
  primary key (farm_id, id)
);

-- Used from Stage 2 (farmers and cooperatives). Empty for now.
create table if not exists farmer_profiles (
  email       text primary key references app_users(email) on delete cascade,
  full_name   text,
  phone       text,
  language    text check (language in ('en','fr','rw')),
  district    text,
  sector      text,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);

-- ---------- save one farm: record and tables together ----------
create or replace function save_farm(p_project jsonb, p_rows jsonb, p_expected text default null)
returns jsonb
language plpgsql
set search_path = public, pg_temp
as $fn$
declare
  v_id   text := p_project->>'id';
  v_now  text;
  v_out  app_projects;
  t      text;
begin
  if v_id is null or p_project->'data'->>'kind' is distinct from 'farm_book' then
    raise exception 'not_a_farm';
  end if;
  select updated_at into v_now from app_projects where id = v_id for update;
  if found and p_expected is not null and v_now is distinct from p_expected then
    raise exception 'farm_changed';              -- somebody else saved this farm meanwhile
  end if;

  insert into app_projects as a (id, name, owner, shared_with, data, updated_at)
  values (v_id, p_project->>'name', p_project->>'owner', coalesce(p_project->'shared_with', '[]'::jsonb),
          p_project->'data', p_project->>'updated_at')
  on conflict (id) do update                     -- the owner of a farm never changes here
    set name = excluded.name, shared_with = excluded.shared_with, data = excluded.data, updated_at = excluded.updated_at
    where a.data->>'kind' = 'farm_book'
  returning * into v_out;
  if v_out.id is null then
    raise exception 'not_a_farm';                -- that id is a solar project
  end if;

  delete from farms where id = v_id;             -- takes this farm's rows in every table below with it
  insert into farms
    select r.* from jsonb_populate_record(null::farms, (p_rows->'farms'->0)
      || jsonb_build_object('id', v_id, 'owner_email', v_out.owner, 'updated_at', v_out.updated_at)) r;
  foreach t in array array['farm_plots','seasonal_plans','farm_goals','crop_plans','farm_performance','crop_history',
    'farm_workers','farm_tasks','inventory','inventory_transactions','farm_expenses','farm_income','harvest_records',
    'plant_health_reports','satellite_readings']
  loop
    execute format('insert into %1$I select r.* from jsonb_array_elements($1) x,
      lateral jsonb_populate_record(null::%1$I, x || jsonb_build_object(''farm_id'', $2)) r', t)
      using coalesce(p_rows->t, '[]'::jsonb), v_id;
  end loop;
  return to_jsonb(v_out);
end $fn$;

-- ---------- access: only the app's server key ----------
do $$
declare t text; r text;
begin
  foreach t in array array['farms','farm_plots','seasonal_plans','farm_goals','crop_plans','farm_performance','crop_history',
    'farm_workers','farm_tasks','inventory','inventory_transactions','farm_expenses','farm_income','harvest_records',
    'plant_health_reports','satellite_readings','farmer_profiles']
  loop
    execute format('alter table %I enable row level security', t);
    foreach r in array array['anon','authenticated'] loop
      if exists (select 1 from pg_roles where rolname = r) then
        execute format('revoke all on table %I from %I', t, r);
      end if;
    end loop;
    if exists (select 1 from pg_roles where rolname = 'service_role') then
      execute format('grant select, insert, update, delete on table %I to service_role', t);
    end if;
  end loop;
  revoke all on function save_farm(jsonb, jsonb, text) from public;
  foreach r in array array['anon','authenticated'] loop
    if exists (select 1 from pg_roles where rolname = r) then
      execute format('revoke all on function save_farm(jsonb, jsonb, text) from %I', r);
    end if;
  end loop;
  if exists (select 1 from pg_roles where rolname = 'service_role') then
    grant execute on function save_farm(jsonb, jsonb, text) to service_role;
  end if;
end $$;

notify pgrst, 'reload schema';                   -- the app sees the new tables at once
select 'Farm tables are ready' as result;
