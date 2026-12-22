-- Farm management tables (roadmap phase 2/3). NOT YET USED BY THE APP: today a farm is saved as one
-- "farm book" (JSON) in app_projects with data.kind = 'farm_book'. This file is the target design so the
-- same records can move into proper tables. Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- Existing tables app_users and app_projects are not changed.

create extension if not exists postgis;
create extension if not exists pgcrypto;          -- gen_random_uuid()

-- ---------- base: farms and plots ----------
create table if not exists farms (
  id           uuid primary key default gen_random_uuid(),
  owner_email  text not null references app_users(email) on delete cascade,
  name         text not null check (length(name) between 1 and 120),
  owner_name   text,
  district     text,
  sector       text,
  location     geography(Point, 4326),
  currency     text not null default 'USD' check (length(currency) between 1 and 6),
  usd_rate     numeric not null default 1 check (usd_rate > 0),
  is_demo      boolean not null default false,       -- example data is always marked
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now()
);
create index if not exists farms_owner_idx on farms(owner_email);
create index if not exists farms_location_gix on farms using gist(location);

create table if not exists farm_plots (
  id           uuid primary key default gen_random_uuid(),
  farm_id      uuid not null references farms(id) on delete cascade,
  name         text not null,
  boundary     geography(Polygon, 4326),
  area_m2      numeric check (area_m2 >= 0),
  soil         text,
  elevation_m  numeric,
  slope_pct    numeric,
  slope_source text default 'Copernicus 90 m DEM (estimate)',
  notes        text,
  unique (farm_id, name)
);
create index if not exists farm_plots_boundary_gix on farm_plots using gist(boundary);

-- ---------- planning ----------
create table if not exists farm_plans (                -- business plan per farm and year
  id           uuid primary key default gen_random_uuid(),
  farm_id      uuid not null references farms(id) on delete cascade,
  title        text not null,
  year         int check (year between 2000 and 2100),
  objectives   text,
  created_at   timestamptz not null default now()
);

create table if not exists farm_goals (
  id           uuid primary key default gen_random_uuid(),
  farm_plan_id uuid not null references farm_plans(id) on delete cascade,
  goal         text not null,
  measure      text not null check (measure in ('Income','Net profit','Harvest (kg)','Land planted (m²)','Trees planted','Other')),
  target       numeric not null check (target >= 0),
  achieved     numeric,                              -- only for 'Other' and 'Trees planted'; the rest is calculated
  due_date     date
);

create table if not exists seasonal_plans (
  id           uuid primary key default gen_random_uuid(),
  farm_id      uuid not null references farms(id) on delete cascade,
  name         text not null,                        -- e.g. Season 2027A
  start_date   date not null,
  end_date     date not null,
  notes        text,
  check (end_date > start_date),
  unique (farm_id, name)
);

create table if not exists crop_plans (
  id              uuid primary key default gen_random_uuid(),
  season_id       uuid not null references seasonal_plans(id) on delete cascade,
  plot_id         uuid not null references farm_plots(id) on delete restrict,
  crop            text not null,
  variety         text,
  area_m2         numeric not null check (area_m2 > 0),
  planting_date   date not null,
  harvest_date    date,
  watering        text not null default 'Drip',
  acid_soil       boolean not null default false,
  yield_t_ha      numeric check (yield_t_ha >= 0),
  price_per_kg    numeric check (price_per_kg >= 0)
);
create index if not exists crop_plans_season_idx on crop_plans(season_id);
create index if not exists crop_plans_plot_idx on crop_plans(plot_id, planting_date);   -- rotation history

create table if not exists crop_history (            -- crops grown before the farm used the app
  id           uuid primary key default gen_random_uuid(),
  plot_id      uuid not null references farm_plots(id) on delete cascade,
  season_label text,
  crop         text not null
);

-- ---------- people and tasks ----------
create table if not exists farm_workers (
  id           uuid primary key default gen_random_uuid(),
  farm_id      uuid not null references farms(id) on delete cascade,
  name         text not null,
  role         text,
  phone        text,
  daily_rate   numeric check (daily_rate >= 0)
);

create table if not exists farm_tasks (
  id            uuid primary key default gen_random_uuid(),
  farm_id       uuid not null references farms(id) on delete cascade,
  crop_plan_id  uuid references crop_plans(id) on delete set null,
  task          text not null,
  category      text,
  due_date      date not null,
  status        text not null default 'To do' check (status in ('To do','In progress','Done','Cancelled')),
  done_on       date,
  person_days   numeric check (person_days >= 0),
  input_item    text,                                -- product this task uses
  input_qty     numeric check (input_qty >= 0),
  notes         text,
  check (status <> 'Done' or done_on is not null)
);
create index if not exists farm_tasks_due_idx on farm_tasks(farm_id, status, due_date);

create table if not exists task_assignments (
  task_id      uuid not null references farm_tasks(id) on delete cascade,
  worker_id    uuid not null references farm_workers(id) on delete cascade,
  primary key (task_id, worker_id)
);

-- ---------- stock ----------
create table if not exists inventory (
  id           uuid primary key default gen_random_uuid(),
  farm_id      uuid not null references farms(id) on delete cascade,
  item         text not null,
  category     text check (category in ('Seed','Soil','Fertiliser','Crop protection','Materials','Equipment','Other')),
  unit         text not null,
  min_stock    numeric not null default 0 check (min_stock >= 0),
  unique (farm_id, item)
);

create table if not exists inventory_transactions (
  id            uuid primary key default gen_random_uuid(),
  inventory_id  uuid not null references inventory(id) on delete cascade,
  tx_date       date not null,
  tx_type       text not null check (tx_type in ('Purchase','Use','Adjustment')),
  qty           numeric not null,
  cost          numeric not null default 0 check (cost >= 0),
  crop_plan_id  uuid references crop_plans(id) on delete set null,
  task_id       uuid references farm_tasks(id) on delete set null,   -- automatic use when a task is done
  note          text
);
create index if not exists inv_tx_item_idx on inventory_transactions(inventory_id, tx_date);

-- ---------- money ----------
create table if not exists farm_budgets (
  id           uuid primary key default gen_random_uuid(),
  season_id    uuid not null references seasonal_plans(id) on delete cascade,
  title        text not null default 'Season budget'
);

create table if not exists budget_items (
  id            uuid primary key default gen_random_uuid(),
  budget_id     uuid not null references farm_budgets(id) on delete cascade,
  crop_plan_id  uuid references crop_plans(id) on delete cascade,
  category      text not null,
  item          text not null,
  qty           numeric check (qty >= 0),
  unit          text,
  rate          numeric check (rate >= 0),
  amount        numeric generated always as (coalesce(qty,0) * coalesce(rate,0)) stored,
  source        text not null default 'crop BOQ (typical values)'
);

create table if not exists farm_expenses (
  id            uuid primary key default gen_random_uuid(),
  farm_id       uuid not null references farms(id) on delete cascade,
  crop_plan_id  uuid references crop_plans(id) on delete set null,   -- null = whole-farm cost (overhead)
  spent_on      date not null,
  category      text not null,
  item          text,
  amount        numeric not null check (amount >= 0),
  note          text
);
create index if not exists farm_expenses_idx on farm_expenses(farm_id, spent_on);

create table if not exists farm_income (
  id            uuid primary key default gen_random_uuid(),
  farm_id       uuid not null references farms(id) on delete cascade,
  crop_plan_id  uuid references crop_plans(id) on delete set null,
  received_on   date not null,
  buyer         text,
  qty_kg        numeric check (qty_kg >= 0),
  amount        numeric not null check (amount >= 0)
);

-- ---------- water, harvest, risks ----------
create table if not exists irrigation_schedules (
  id            uuid primary key default gen_random_uuid(),
  crop_plan_id  uuid not null references crop_plans(id) on delete cascade,
  week_start    date not null,
  water_m3      numeric not null check (water_m3 >= 0),
  basis         text not null check (basis in ('average climate','forecast rain used','measured')),
  unique (crop_plan_id, week_start)
);

create table if not exists harvest_plans (
  id              uuid primary key default gen_random_uuid(),
  crop_plan_id    uuid not null references crop_plans(id) on delete cascade,
  expected_date   date not null,
  expected_kg     numeric not null check (expected_kg >= 0)
);

create table if not exists harvest_records (
  id              uuid primary key default gen_random_uuid(),
  crop_plan_id    uuid not null references crop_plans(id) on delete cascade,
  harvested_on    date not null,
  harvested_kg    numeric not null check (harvested_kg >= 0),
  lost_kg         numeric not null default 0 check (lost_kg >= 0),
  stored_kg       numeric check (stored_kg >= 0),
  note            text
);

create table if not exists farm_risk_plans (
  id            uuid primary key default gen_random_uuid(),
  farm_id       uuid not null references farms(id) on delete cascade,
  season_id     uuid references seasonal_plans(id) on delete cascade,
  hazard        text not null check (hazard in ('drought','flood','heat','wind','erosion','pest','other')),
  action        text not null,
  due_date      date,
  done          boolean not null default false
);

create table if not exists farm_performance (           -- yearly or seasonal snapshot for dashboards
  id              uuid primary key default gen_random_uuid(),
  farm_id         uuid not null references farms(id) on delete cascade,
  season_id       uuid references seasonal_plans(id) on delete cascade,
  computed_at     timestamptz not null default now(),
  planned_cost    numeric, actual_cost numeric, income numeric,
  gross_profit    numeric, net_profit numeric,
  planned_kg      numeric, actual_kg numeric,
  land_used_pct   numeric, water_m3 numeric
);

-- Lock every table: only the server key used by the app can read/write; the app checks the owner.
do $$
declare t text;
begin
  foreach t in array array['farms','farm_plots','farm_plans','farm_goals','seasonal_plans','crop_plans','crop_history',
    'farm_workers','farm_tasks','task_assignments','inventory','inventory_transactions','farm_budgets','budget_items',
    'farm_expenses','farm_income','irrigation_schedules','harvest_plans','harvest_records','farm_risk_plans','farm_performance']
  loop
    execute format('alter table %I enable row level security', t);
  end loop;
end $$;
