create extension if not exists pgcrypto;
create table if not exists public.instruments(
 id uuid primary key default gen_random_uuid(), symbol text not null, name text not null,
 asset_class text not null check(asset_class in('US_EQUITY','ETF','MX_EQUITY','CRYPTO')),
 exchange text not null, quote_currency text not null, is_active boolean not null default true,
 unique(symbol,exchange));
create table if not exists public.market_bars(
 id bigserial primary key,instrument_id uuid not null references public.instruments(id),
 timeframe text not null,bar_time timestamptz not null,open numeric(24,10) not null,
 high numeric(24,10) not null,low numeric(24,10) not null,close numeric(24,10) not null,
 volume numeric(30,10),provider text not null,is_demo boolean not null default false,
 unique(instrument_id,timeframe,bar_time,provider));
create table if not exists public.opportunity_scores(
 id uuid primary key default gen_random_uuid(),instrument_id uuid not null references public.instruments(id),
 horizon text not null check(horizon in('SWING','MEDIUM','LONG')),score numeric(6,2) not null check(score between 0 and 100),
 coverage numeric(6,2) not null check(coverage between 0 and 100),classification text not null,
 decision text not null check(decision in('REVISAR','NO_OPERAR')),factors jsonb not null default '{}'::jsonb,
 blockers jsonb not null default '[]'::jsonb,data_as_of timestamptz not null,created_at timestamptz not null default now());
create table if not exists public.paper_accounts(
 id uuid primary key default gen_random_uuid(),user_id uuid not null references auth.users(id) on delete cascade,
 name text not null default 'Portfolio demo',base_currency text not null default 'MXN',
 starting_cash numeric(24,2) not null check(starting_cash>0),created_at timestamptz not null default now());
create table if not exists public.paper_orders(
 id uuid primary key default gen_random_uuid(),account_id uuid not null references public.paper_accounts(id) on delete cascade,
 user_id uuid not null references auth.users(id) on delete cascade,instrument_id uuid not null references public.instruments(id),
 side text not null check(side in('BUY','SELL')),quantity numeric(24,10) not null check(quantity>0),
 reference_price numeric(24,10) not null check(reference_price>0),currency text not null,
 status text not null default 'SIMULATED' check(status in('SIMULATED','CANCELLED')),
 note text not null default '',created_at timestamptz not null default now());
alter table public.paper_accounts enable row level security;
alter table public.paper_orders enable row level security;
alter table public.instruments enable row level security;
alter table public.market_bars enable row level security;
alter table public.opportunity_scores enable row level security;
create policy "read instruments auth" on public.instruments for select to authenticated using(true);
create policy "read bars auth" on public.market_bars for select to authenticated using(true);
create policy "read scores auth" on public.opportunity_scores for select to authenticated using(true);
create policy "own paper account" on public.paper_accounts for all to authenticated using((select auth.uid())=user_id) with check((select auth.uid())=user_id);
create policy "own paper orders" on public.paper_orders for all to authenticated using((select auth.uid())=user_id) with check((select auth.uid())=user_id);
