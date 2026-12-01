-- TORO BRAVO core schema copied to the new Supabase project.
-- This migration matches the inspected source schema:
-- market_snapshots, analysis_runs, watchlist. All three source tables were empty.

create table public.market_snapshots (
    id uuid not null default gen_random_uuid(),
    exchange text not null default 'binance',
    market_type text not null,
    symbol text not null,
    timeframe text not null,
    candle_open_time timestamptz not null,
    candle_close_time timestamptz not null,
    quote_currency text not null,
    last_price numeric(30,12),
    quant_score numeric(6,2),
    trend text,
    indicators jsonb not null default '{}'::jsonb,
    analysis text,
    ai_model text,
    analysis_source text,
    created_at timestamptz not null default now(),
    constraint market_snapshots_pkey primary key (id),
    constraint market_snapshots_exchange_market_type_symbol_timeframe_cand_key
        unique (exchange, market_type, symbol, timeframe, candle_open_time),
    constraint market_snapshots_market_type_check
        check (market_type = any (array['spot'::text, 'futures'::text])),
    constraint market_snapshots_timeframe_check
        check (timeframe = any (array['15m'::text, '1h'::text, '4h'::text, '1d'::text])),
    constraint market_snapshots_quant_score_check
        check (quant_score >= 0::numeric and quant_score <= 100::numeric),
    constraint market_snapshots_analysis_source_check
        check (
          analysis_source = any (array['ollama'::text, 'python_fallback'::text, 'quantitative_only'::text])
          or analysis_source is null
        )
);
create index idx_market_snapshots_created_at
    on public.market_snapshots using btree (created_at desc);
create index idx_market_snapshots_symbol_time
    on public.market_snapshots using btree (symbol, timeframe, candle_close_time desc);

create table public.analysis_runs (
    id uuid not null default gen_random_uuid(),
    exchange text not null default 'binance',
    market_type text not null,
    universe_size integer not null default 100,
    timeframe text not null,
    status text not null,
    symbols_requested integer not null default 0,
    symbols_processed integer not null default 0,
    symbols_failed integer not null default 0,
    started_at timestamptz not null default now(),
    finished_at timestamptz,
    metadata jsonb not null default '{}'::jsonb,
    constraint analysis_runs_pkey primary key (id),
    constraint analysis_runs_market_type_check
        check (market_type = any (array['spot'::text, 'futures'::text])),
    constraint analysis_runs_status_check
        check (status = any (array['running'::text, 'completed'::text, 'partial'::text, 'failed'::text])),
    constraint analysis_runs_symbols_failed_check check (symbols_failed >= 0),
    constraint analysis_runs_symbols_processed_check check (symbols_processed >= 0),
    constraint analysis_runs_symbols_requested_check check (symbols_requested >= 0),
    constraint analysis_runs_timeframe_check
        check (timeframe = any (array['15m'::text, '1h'::text, '4h'::text, '1d'::text])),
    constraint analysis_runs_universe_size_check check (universe_size > 0)
);
create index idx_analysis_runs_started
    on public.analysis_runs using btree (started_at desc);

create table public.watchlist (
    id uuid not null default gen_random_uuid(),
    exchange text not null default 'binance',
    market_type text not null,
    symbol text not null,
    enabled boolean not null default true,
    created_at timestamptz not null default now(),
    constraint watchlist_pkey primary key (id),
    constraint watchlist_exchange_market_type_symbol_key
        unique (exchange, market_type, symbol),
    constraint watchlist_market_type_check
        check (market_type = any (array['spot'::text, 'futures'::text]))
);

alter table public.market_snapshots enable row level security;
alter table public.analysis_runs enable row level security;
alter table public.watchlist enable row level security;

-- Matches the source grants: server-side service_role only; no browser role access.
revoke all on table public.market_snapshots, public.analysis_runs, public.watchlist
    from anon, authenticated;
grant all privileges on table public.market_snapshots, public.analysis_runs, public.watchlist
    to service_role;
