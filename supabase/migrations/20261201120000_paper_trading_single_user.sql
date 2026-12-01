-- TORO BRAVO: private, persistent single-user paper-trading ledger.
-- Apply only after creating the Supabase Auth user and setting
-- app_metadata.paper_trading_enabled=true for that user.
-- No service-role key is required by the application.

create table if not exists public.paper_accounts (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    base_currency text not null default 'MXN'
        check (base_currency in ('MXN', 'USD', 'USDT')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint paper_accounts_one_per_user unique (user_id)
);

create table if not exists public.paper_cash_balances (
    id uuid primary key default gen_random_uuid(),
    account_id uuid not null references public.paper_accounts(id) on delete cascade,
    user_id uuid not null references auth.users(id) on delete cascade,
    currency text not null check (currency in ('MXN', 'USD', 'USDT')),
    initial_cash numeric(24, 8) not null default 0 check (initial_cash >= 0),
    available_cash numeric(24, 8) not null default 0 check (available_cash >= 0),
    updated_at timestamptz not null default now(),
    constraint paper_cash_balances_one_currency unique (account_id, currency)
);

create table if not exists public.paper_funding_events (
    id uuid primary key default gen_random_uuid(),
    account_id uuid not null references public.paper_accounts(id) on delete cascade,
    user_id uuid not null references auth.users(id) on delete cascade,
    amount numeric(24, 8) not null check (amount > 0),
    currency text not null check (currency in ('MXN', 'USD', 'USDT')),
    note text not null default 'Capital inicial simulado',
    created_at timestamptz not null default now()
);

create table if not exists public.paper_orders (
    id uuid primary key default gen_random_uuid(),
    account_id uuid not null references public.paper_accounts(id) on delete cascade,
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
    created_at timestamptz not null default now()
);

create index if not exists paper_orders_user_created_idx
    on public.paper_orders (user_id, created_at desc);
create index if not exists paper_orders_account_symbol_idx
    on public.paper_orders (account_id, symbol, currency, created_at);

alter table public.paper_accounts enable row level security;
alter table public.paper_cash_balances enable row level security;
alter table public.paper_funding_events enable row level security;
alter table public.paper_orders enable row level security;

-- The second condition is an admin-controlled Supabase Auth app_metadata claim.
-- Do not use user_metadata: users can edit it themselves.
create policy paper_accounts_owner_select on public.paper_accounts
    for select to authenticated
    using (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    );
create policy paper_accounts_owner_insert on public.paper_accounts
    for insert to authenticated
    with check (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    );
create policy paper_accounts_owner_update on public.paper_accounts
    for update to authenticated
    using (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    )
    with check (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    );

create policy paper_cash_owner_select on public.paper_cash_balances
    for select to authenticated
    using (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    );
create policy paper_cash_owner_insert on public.paper_cash_balances
    for insert to authenticated
    with check (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    );
create policy paper_cash_owner_update on public.paper_cash_balances
    for update to authenticated
    using (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    )
    with check (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    );

create policy paper_funding_owner_select on public.paper_funding_events
    for select to authenticated
    using (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    );
create policy paper_funding_owner_insert on public.paper_funding_events
    for insert to authenticated
    with check (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    );

create policy paper_orders_owner_select on public.paper_orders
    for select to authenticated
    using (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    );
create policy paper_orders_owner_insert on public.paper_orders
    for insert to authenticated
    with check (
        user_id = (select auth.uid())
        and coalesce((select auth.jwt() -> 'app_metadata' ->> 'paper_trading_enabled'), 'false') = 'true'
    );

revoke all on public.paper_accounts, public.paper_cash_balances,
    public.paper_funding_events, public.paper_orders from public, anon, authenticated;
grant select, insert, update on public.paper_accounts to authenticated;
grant select, insert, update on public.paper_cash_balances to authenticated;
grant select, insert on public.paper_funding_events to authenticated;
grant select, insert on public.paper_orders to authenticated;

create or replace function public.paper_get_account_state()
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
    v_user_id uuid := (select auth.uid());
    v_account public.paper_accounts%rowtype;
begin
    if v_user_id is null then
        raise exception 'Authentication required' using errcode = '28000';
    end if;

    insert into public.paper_accounts (user_id)
    values (v_user_id)
    on conflict (user_id) do nothing;

    select * into v_account
    from public.paper_accounts
    where user_id = v_user_id
    for update;

    if not found then
        raise exception 'Paper access not enabled for this account' using errcode = '42501';
    end if;

    -- The first paper account starts with virtual MXN 100,000. Additional
    -- USD/USDT capital must be explicitly funded as separate currency wallets;
    -- this function never performs an FX conversion.
    insert into public.paper_cash_balances (
        account_id, user_id, currency, initial_cash, available_cash
    )
    values (v_account.id, v_user_id, 'MXN', 100000, 100000)
    on conflict (account_id, currency) do nothing;

    return pg_catalog.jsonb_build_object(
        'account', pg_catalog.jsonb_build_object(
            'id', v_account.id,
            'base_currency', v_account.base_currency,
            'created_at', v_account.created_at
        ),
        'cash_balances', coalesce((
            select pg_catalog.jsonb_agg(pg_catalog.to_jsonb(c) order by c.currency)
            from public.paper_cash_balances c
            where c.account_id = v_account.id
        ), '[]'::jsonb),
        'orders', coalesce((
            select pg_catalog.jsonb_agg(pg_catalog.to_jsonb(o) order by o.created_at desc)
            from public.paper_orders o
            where o.account_id = v_account.id
        ), '[]'::jsonb),
        'funding_events', coalesce((
            select pg_catalog.jsonb_agg(pg_catalog.to_jsonb(f) order by f.created_at desc)
            from public.paper_funding_events f
            where f.account_id = v_account.id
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
declare
    v_user_id uuid := (select auth.uid());
    v_account_id uuid;
    v_currency text := pg_catalog.upper(pg_catalog.trim(p_currency));
begin
    if v_user_id is null then
        raise exception 'Authentication required' using errcode = '28000';
    end if;
    if p_amount is null or p_amount <= 0 then
        raise exception 'Amount must be positive' using errcode = '22023';
    end if;
    if v_currency not in ('MXN', 'USD', 'USDT') then
        raise exception 'Currency must be MXN, USD or USDT' using errcode = '22023';
    end if;

    perform public.paper_get_account_state();

    select id into v_account_id
    from public.paper_accounts
    where user_id = v_user_id
    for update;

    if v_account_id is null then
        raise exception 'Paper account not found or access not enabled' using errcode = '42501';
    end if;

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
    values (v_account_id, v_user_id, p_amount, v_currency, coalesce(nullif(pg_catalog.trim(p_note), ''), 'Capital inicial simulado'));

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
language plpgsql
security invoker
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
    if v_symbol = '' or v_symbol is null then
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

    -- Serialize all account mutations to prevent concurrent overspending/overselling.
    perform public.paper_get_account_state();

    select id into v_account_id
    from public.paper_accounts
    where user_id = v_user_id
    for update;

    if v_account_id is null then
        raise exception 'Paper account not found or access not enabled' using errcode = '42501';
    end if;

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

revoke all on function public.paper_get_account_state() from public, anon;
revoke all on function public.paper_add_cash(numeric, text, text) from public, anon;
revoke all on function public.paper_execute_order(text, text, numeric, numeric, text, text, timestamptz, text) from public, anon;
grant execute on function public.paper_get_account_state() to authenticated;
grant execute on function public.paper_add_cash(numeric, text, text) to authenticated;
grant execute on function public.paper_execute_order(text, text, numeric, numeric, text, text, timestamptz, text) to authenticated;

comment on table public.paper_accounts is 'Single-user TORO BRAVO simulated investment account; ownership enforced by RLS.';
comment on table public.paper_cash_balances is 'Currency-specific paper cash wallets. No implicit MXN/USD/USDT conversion.';
comment on function public.paper_execute_order(text, text, numeric, numeric, text, text, timestamptz, text)
    is 'Atomic simulated order: checks wallet/position, then writes the order under caller RLS.';
