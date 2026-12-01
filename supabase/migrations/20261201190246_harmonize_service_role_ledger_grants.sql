-- Match source table grants on the persistent paper ledger.
-- Direct writes from anon/authenticated remain revoked by the paper migration.
grant all privileges on table
    public.paper_accounts,
    public.paper_cash_balances,
    public.paper_funding_events,
    public.paper_orders
to service_role;
