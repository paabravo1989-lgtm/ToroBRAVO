-- TORO BRAVO: private, persistent single-user paper-trading ledger.
-- Installed in the new TORO BRAVO Supabase project; user access remains disabled until Auth and Render setup.
--
-- Public RPC wrappers are SECURITY INVOKER. All write-capable helpers live in
-- the non-exposed "private" schema, are SECURITY DEFINER, verify auth.uid()
-- and the server-controlled app_metadata claim, and are executable only by
-- authenticated users. Direct table writes are revoked from API roles.

create schema if not exists private;
revoke all on schema private from public, anon;
grant usage on schema private to authenticated;

create table if not exists public.paper_accounts (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    base_currency text not null default 'MXN'
        check (base_currency in ('MXN', 'USD', 'USDT')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint paper_accounts_one_per_user unique (user_id),
    constraint paper_accounts_id_user_key unique (id, user_id)
);

create table if not exists public.paper_cash_balances (
    id uuid primary key default gen_random_uuid(),
    account_id uuid not null,
    user_id uuid not null references auth.users(id) on delete cascade,
    currency text not null check (currency in ('MXN', 'USD', 'USDT')),
    initial_cash numeric(24, 8) not null default 0 check (initial_cash >= 0),
    available_cash numeric(24, 8) not null default 0 check (available_cash >= 0),
    updated_at timestamptz not null default now(),
    constraint paper_cash_balances_one_currency unique (account_id, currency),
    constraint paper_cash_balances_owner_fk
        foreign key (account_id, user_id)
        references public.paper_accounts(id, user_id) on delete cascade
);

create table if not exists public.paper_funding_events (
    id uuid primary key default gen_random_uuid(),
    account_id uuid not null,
    user_id uuid not null references auth.users(id) on delete cascade,
    amount numeric(24, 8) not null check (amount > 0),
    currency text not null check (currency in ('MXN', 'USD', 'USDT')),
    note text not null default 'Capital inicial simulado',
    created_at timestamptz not null default now(),
    constraint paper_funding_events_owner_fk
        foreign key (account_id, user_id)
        references public.paper_accounts(id, user_id) on delete cascade
);

create table if not exists public.paper_orders (
    id uuid primary key default gen_random_uuid(),
    account_id uuid not null,
    user_id uuid not null references auth.users(id) on delete cascade,
    symbol text not null,
    side text not null check (side in ('BUY', 'SELL')),
    quantity numeric(24, 10) not null check (quantity > 0),
    reference_price numeric(24, 10) not null check (reference_price > 0),
    currency text not null check (currency in ('MXN', 'USD', 'USDT')),
    gross numeric(24, 8) not null check (gross > 0),
    provider text not null,
    market_as_of timestamptz not null,
    status text not null default 'SIMULATED' check (status in ('SIMULATED', 'CANCELLED')),
    note text not null default '',
    created_at timestamptz not null default now(),
    constraint paper_orders_owner_fk
        foreign key (account_id, user_id)
        references public.paper_accounts(id, user_id) on delete cascade
);

create index if not exists paper_orders_user_created_idx
    on public.paper_orders (user_id, created_at desc);
create index if not exists paper_orders_account_symbol_idx
    on public.paper_orders (account_id, symbol, currency, created_at);

alter table public.paper_accounts enable row level security;
alter table public.paper_cash_balances enable row level security;
alter table public.paper_funding_events enable row level security;
alter table public.paper_orders enable row level security;

-- RLS is row-level protection. Grants below make the ledger read-only to
-- browser roles; the private write helpers own the only write path.
create policy paper_accounts_owner_select on public.paper_accounts
    for select to authenticated
    using (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    );

create policy paper_cash_owner_select on public.paper_cash_balances
    for select to authenticated
    using (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    );

create policy paper_funding_owner_select on public.paper_funding_events
    for select to authenticated
    using (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    );

create policy paper_orders_owner_select on public.paper_orders
    for select to authenticated
    using (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    );

revoke all on public.paper_accounts, public.paper_cash_balances,
    public.paper_funding_events, public.paper_orders from public, anon, authenticated;
grant select on public.paper_accounts, public.paper_cash_balances,
    public.paper_funding_events, public.paper_orders to authenticated;

-- Internal helpers are deliberately in a schema that should not be exposed
-- through the Supabase Data API. They are SECURITY DEFINER only because direct
-- browser writes are revoked; each helper validates the caller and account.
create or replace function private.ensure_paper_account()
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_user_id uuid := (select auth.uid());
    v_account_id uuid;
begin
    if v_user_id is null then
        raise exception 'Authentication required' using errcode = '28000';
    end if;
    if coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') <> 'true' then
        raise exception 'Paper access is not enabled for this account' using errcode = '42501';
    end if;

    insert into public.paper_accounts (user_id)
    values (v_user_id)
    on conflict (user_id) do nothing;

    select id into v_account_id
    from public.paper_accounts
    where user_id = v_user_id
    for update;

    if v_account_id is null then
        raise exception 'Paper account is not available' using errcode = '42501';
    end if;

    -- First account receives virtual MXN 100,000. USD and USDT are separate
    -- wallets and must be funded explicitly; no FX conversion is performed.
    insert into public.paper_cash_balances (
        account_id, user_id, currency, initial_cash, available_cash
    )
    values (v_account_id, v_user_id, 'MXN', 100000, 100000)
    on conflict (account_id, currency) do nothing;

    return v_account_id;
end;
$$;

create or replace function private.paper_add_cash(
    p_amount numeric,
    p_currency text,
    p_note text default 'Capital inicial simulado'
)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_user_id uuid := (select auth.uid());
    v_account_id uuid;
    v_currency text := pg_catalog.upper(pg_catalog.trim(p_currency));
begin
    if v_user_id is null then
        raise exception 'Authentication required' using errcode = '28000';
    end if;
    if coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') <> 'true' then
        raise exception 'Paper access is not enabled for this account' using errcode = '42501';
    end if;
    if p_amount is null or p_amount <= 0 then
        raise exception 'Amount must be positive' using errcode = '22023';
    end if;
    if v_currency not in ('MXN', 'USD', 'USDT') then
        raise exception 'Currency must be MXN, USD or USDT' using errcode = '22023';
    end if;

    v_account_id := private.ensure_paper_account();

    insert into public.paper_cash_balances (
        account_id, user_id, currency, initial_cash, available_cash
    )
    values (v_account_id, v_user_id, v_currency, p_amount, p_amount)
    on conflict (account_id, currency) do update
    set initial_cash = public.paper_cash_balances.initial_cash + excluded.initial_cash,
        available_cash = public.paper_cash_balances.available_cash + excluded.available_cash,
        updated_at = now();

    insert into public.paper_funding_events (
        account_id, user_id, amount, currency, note
    )
    values (
        v_account_id, v_user_id, p_amount, v_currency,
        coalesce(nullif(pg_catalog.trim(p_note), ''), 'Capital inicial simulado')
    );
end;
$$;

create or replace function private.paper_execute_order(
    p_symbol text,
    p_side text,
    p_quantity numeric,
    p_reference_price numeric,
    p_currency text,
    p_provider text,
    p_market_as_of timestamptz,
    p_note text default ''
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_user_id uuid := (select auth.uid());
    v_account_id uuid;
    v_symbol text := pg_catalog.upper(pg_catalog.trim(p_symbol));
    v_side text := pg_catalog.upper(pg_catalog.trim(p_side));
    v_currency text := pg_catalog.upper(pg_catalog.trim(p_currency));
    v_gross numeric(24, 8);
    v_position numeric(24, 10);
    v_order public.paper_orders%rowtype;
    v_updated integer;
begin
    if v_user_id is null then
        raise exception 'Authentication required' using errcode = '28000';
    end if;
    if coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') <> 'true' then
        raise exception 'Paper access is not enabled for this account' using errcode = '42501';
    end if;
    if v_symbol is null or v_symbol = '' then
        raise exception 'Symbol is required' using errcode = '22023';
    end if;
    if v_side is null or v_side not in ('BUY', 'SELL') then
        raise exception 'Side must be BUY or SELL' using errcode = '22023';
    end if;
    if p_quantity is null or p_quantity <= 0 or p_reference_price is null or p_reference_price <= 0 then
        raise exception 'Quantity and price must be positive' using errcode = '22023';
    end if;
    if v_currency not in ('MXN', 'USD', 'USDT') then
        raise exception 'Currency must be MXN, USD or USDT' using errcode = '22023';
    end if;
    if p_market_as_of is null or p_provider is null or pg_catalog.trim(p_provider) = '' then
        raise exception 'Verified market source and timestamp are required' using errcode = '22023';
    end if;

    -- Serialize every account mutation to prevent concurrent overspending or overselling.
    v_account_id := private.ensure_paper_account();
    perform 1
    from public.paper_accounts
    where id = v_account_id and user_id = v_user_id
    for update;

    v_gross := p_quantity * p_reference_price;

    if v_side = 'BUY' then
        update public.paper_cash_balances
        set available_cash = available_cash - v_gross,
            updated_at = now()
        where account_id = v_account_id
          and user_id = v_user_id
          and currency = v_currency
          and available_cash >= v_gross;
        get diagnostics v_updated = row_count;
        if v_updated = 0 then
            raise exception 'Insufficient cash in % wallet. Add simulated capital in the same currency.', v_currency
                using errcode = '22023';
        end if;
    else
        select coalesce(sum(
            case when side = 'BUY' then quantity else -quantity end
        ), 0)
        into v_position
        from public.paper_orders
        where account_id = v_account_id
          and user_id = v_user_id
          and symbol = v_symbol
          and currency = v_currency
          and status = 'SIMULATED';

        if v_position < p_quantity then
            raise exception 'Insufficient position to sell % %', p_quantity, v_symbol
                using errcode = '22023';
        end if;

        insert into public.paper_cash_balances (
            account_id, user_id, currency, initial_cash, available_cash
        )
        values (v_account_id, v_user_id, v_currency, 0, v_gross)
        on conflict (account_id, currency) do update
        set available_cash = public.paper_cash_balances.available_cash + excluded.available_cash,
            updated_at = now();
    end if;

    insert into public.paper_orders (
        account_id, user_id, symbol, side, quantity, reference_price,
        currency, gross, provider, market_as_of, note
    )
    values (
        v_account_id, v_user_id, v_symbol, v_side, p_quantity, p_reference_price,
        v_currency, v_gross, p_provider, p_market_as_of, coalesce(p_note, '')
    )
    returning * into v_order;

    return pg_catalog.to_jsonb(v_order);
end;
$$;

-- Exposed RPCs remain SECURITY INVOKER. They call the private write helpers.
create or replace function public.paper_get_account_state()
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
    v_user_id uuid := (select auth.uid());
    v_account_id uuid;
begin
    if v_user_id is null then
        raise exception 'Authentication required' using errcode = '28000';
    end if;

    v_account_id := private.ensure_paper_account();

    return pg_catalog.jsonb_build_object(
        'account', (
            select pg_catalog.jsonb_build_object(
                'id', a.id,
                'base_currency', a.base_currency,
                'created_at', a.created_at
            )
            from public.paper_accounts a
            where a.id = v_account_id and a.user_id = v_user_id
        ),
        'cash_balances', coalesce((
            select pg_catalog.jsonb_agg(pg_catalog.to_jsonb(c) order by c.currency)
            from public.paper_cash_balances c
            where c.account_id = v_account_id and c.user_id = v_user_id
        ), '[]'::jsonb),
        'orders', coalesce((
            select pg_catalog.jsonb_agg(pg_catalog.to_jsonb(o) order by o.created_at desc)
            from public.paper_orders o
            where o.account_id = v_account_id and o.user_id = v_user_id
        ), '[]'::jsonb),
        'funding_events', coalesce((
            select pg_catalog.jsonb_agg(pg_catalog.to_jsonb(f) order by f.created_at desc)
            from public.paper_funding_events f
            where f.account_id = v_account_id and f.user_id = v_user_id
        ), '[]'::jsonb)
    );
end;
$$;

create or replace function public.paper_add_cash(
    p_amount numeric,
    p_currency text,
    p_note text default 'Capital inicial simulado'
)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
begin
    perform private.paper_add_cash(p_amount, p_currency, p_note);
    return public.paper_get_account_state();
end;
$$;

create or replace function public.paper_execute_order(
    p_symbol text,
    p_side text,
    p_quantity numeric,
    p_reference_price numeric,
    p_currency text,
    p_provider text,
    p_market_as_of timestamptz,
    p_note text default ''
)
returns jsonb
language sql
security invoker
set search_path = ''
as $$
    select private.paper_execute_order(
        p_symbol, p_side, p_quantity, p_reference_price,
        p_currency, p_provider, p_market_as_of, p_note
    );
$$;

-- Only read access is granted on the tables. All writes are via reviewed
-- SECURITY INVOKER public RPCs -> private SECURITY DEFINER helpers.
revoke all on function private.ensure_paper_account() from public, anon;
revoke all on function private.paper_add_cash(numeric, text, text) from public, anon;
revoke all on function private.paper_execute_order(text, text, numeric, numeric, text, text, timestamptz, text) from public, anon;
grant execute on function private.ensure_paper_account() to authenticated;
grant execute on function private.paper_add_cash(numeric, text, text) to authenticated;
grant execute on function private.paper_execute_order(text, text, numeric, numeric, text, text, timestamptz, text) to authenticated;

revoke all on function public.paper_get_account_state() from public, anon;
revoke all on function public.paper_add_cash(numeric, text, text) from public, anon;
revoke all on function public.paper_execute_order(text, text, numeric, numeric, text, text, timestamptz, text) from public, anon;
grant execute on function public.paper_get_account_state() to authenticated;
grant execute on function public.paper_add_cash(numeric, text, text) to authenticated;
grant execute on function public.paper_execute_order(text, text, numeric, numeric, text, text, timestamptz, text) to authenticated;

comment on schema private is 'Internal TORO BRAVO ledger write helpers; do not expose through Supabase Data API.';
comment on table public.paper_accounts is 'Single-user TORO BRAVO simulated investment account; ownership enforced by RLS.';
comment on table public.paper_cash_balances is 'Currency-specific paper cash wallets. No implicit MXN/USD/USDT conversion.';
comment on function public.paper_execute_order(text, text, numeric, numeric, text, text, timestamptz, text)
    is 'Atomic simulated order; public invoker wrapper calls a private owner-checked write helper.';
