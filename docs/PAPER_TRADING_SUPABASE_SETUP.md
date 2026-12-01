# TORO BRAVO privado: Supabase + Render

## Estado de la copia al 1 de diciembre de 2026

El destino de TORO BRAVO es el proyecto Supabase:

- Proyecto: `paabravo1989-lgtm's Project`
- Project ref: `vikmhhkmscebjvonasai`
- Región: `us-west-2`
- URL: `https://vikmhhkmscebjvonasai.supabase.co`

Se copió el esquema de aplicación desde el proyecto anterior. Las migraciones del destino son:

1. `20261201190003_copy_toro_bravo_core_schema`
2. `20261201190014_paper_trading_single_user`
3. `20261201190246_harmonize_service_role_ledger_grants`

La comprobación origen/destino confirmó igualdad en 67 columnas, 43 restricciones, 17 índices, 4 políticas RLS y 6 funciones de paper trading. Las 7 tablas tienen RLS activado. Las cuatro extensiones instaladas en el origen también están presentes en el destino.

**No había datos de negocio que copiar:** las siete tablas del origen estaban vacías y `auth.users` tenía cero usuarios. Ya se creó la invitación para el único usuario privado; la cuenta sigue pendiente de aceptación/confirmación de correo (`email_confirmed_at` aún es NULL). El claim administrado `app_metadata.paper_trading_enabled=true` ya está asociado a ese usuario. El proyecto anterior se conserva intacto como respaldo; no lo elimines hasta terminar la verificación de Render.

## 1. Seguridad de la base de datos

Las tablas del ledger son:

- `paper_accounts`
- `paper_cash_balances`
- `paper_funding_events`
- `paper_orders`

Las tablas de investigación son `market_snapshots`, `analysis_runs` y `watchlist`.

Los helpers de escritura están en el esquema `private` y son funciones `SECURITY DEFINER` que validan `auth.uid()` y el claim administrado `app_metadata.paper_trading_enabled`. Los RPC públicos usan `SECURITY INVOKER`. Las escrituras directas del navegador están revocadas.

En Supabase Dashboard > Settings > API > Data API, verifica que `private` no esté incluido en los esquemas expuestos. Mantén `public` como esquema API. No publiques los helpers privados.

La seguridad permanece cerrada mientras `PAPER_TRADING_ENABLED=false`.

## 2. Crear el único usuario privado

En Supabase Dashboard > Authentication > Users se envió la invitación para el único usuario privado `paabravo1989@gmail.com`. La invitación está pendiente de aceptación/confirmación. Abre el correo de invitación y completa el acceso antes de probar el magic link del dashboard. No habilites registros públicos. El frontend usa magic link con `shouldCreateUser: false`, por lo que no crea usuarios nuevos.

El UUID ya quedó configurado en `PAPER_ALLOWED_USER_ID` como dato administrativo del entorno de Render, no versionado en Git. El claim `app_metadata.paper_trading_enabled=true` ya está aplicado en Supabase. El backend sigue desactivado mediante `PAPER_TRADING_ENABLED=false`.

En Authentication > URL Configuration, permite:

- `https://toro-bravo-dashboard.onrender.com`
- `http://localhost:3000` (solo para desarrollo local)

Copia el UUID del usuario creado. En SQL Editor, activa el claim administrado:

```sql
update auth.users
set raw_app_meta_data =
    coalesce(raw_app_meta_data, '{}'::jsonb)
    || '{"paper_trading_enabled": true}'::jsonb
where id = '<UUID_DEL_USUARIO_AUTORIZADO>';
```

Comprueba que se actualizó exactamente un registro. Después cierra sesión y vuelve a entrar para recibir un JWT con el claim nuevo.

**No uses `user_metadata` para este control.** Ese campo puede editarlo el usuario; RLS consulta `app_metadata`.

## 3. Configurar Render para el nuevo proyecto

Configura estas variables en Render. Usa la publishable key del proyecto nuevo, disponible en Supabase > Project Settings > API Keys. Nunca uses una clave `service_role` o `sb_secret_...` en el navegador.

**Web Service `toro-bravo-api`**

- `SUPABASE_URL=https://vikmhhkmscebjvonasai.supabase.co`
- `SUPABASE_PUBLISHABLE_KEY=<PUBLISHABLE_KEY_DEL_NUEVO_PROYECTO>`
- `PAPER_ALLOWED_USER_ID=<UUID_DEL_USUARIO_AUTORIZADO>`
- `PAPER_TRADING_ENABLED=false` hasta superar todas las pruebas de activación

**Static Site `toro-bravo-dashboard`**

- `NEXT_PUBLIC_SUPABASE_URL=https://vikmhhkmscebjvonasai.supabase.co`
- `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=<PUBLISHABLE_KEY_DEL_NUEVO_PROYECTO>`

Guarda las variables y redepliega ambos servicios para incorporar los valores nuevos. No incluyas claves privadas en variables `NEXT_PUBLIC_*` ni en Git.

## 4. Comportamiento del ledger

- La primera cuenta autorizada crea 100,000 MXN simulados.
- Se pueden añadir fondos por separado en MXN, USD o USDT.
- No hay conversión FX automática: cada orden consume saldo en la moneda de su cotización.
- La orden utiliza precio, moneda, proveedor y timestamp revalidados por el backend.
- Se rechazan precios demo, cotizaciones con más de cinco días, saldos insuficientes y ventas superiores a la posición disponible.
- PostgreSQL conserva saldos e historial aunque Render reinicie.

## 5. Activación y pruebas

Mantén `PAPER_TRADING_ENABLED=false` hasta comprobar todo lo siguiente:

1. Sin sesión, `GET /paper/account` devuelve HTTP 401.
2. Un usuario distinto del UUID permitido recibe HTTP 403.
3. El usuario permitido sin claim no puede consultar el ledger.
4. El usuario permitido con claim obtiene la cuenta y sus wallets.
5. Añadir capital MXN/USD/USDT modifica solamente la wallet elegida y registra el evento.
6. Una compra válida reduce efectivo e incorpora posición.
7. Una venta válida reduce posición y devuelve efectivo.
8. Una compra sin fondos o venta excesiva falla sin dejar cambios parciales.
9. Tras reiniciar o redeplegar Render, saldos y órdenes siguen presentes en Supabase.

Solo después de superar estas pruebas cambia `PAPER_TRADING_ENABLED=true`.

## Límites

Esta entrega habilita una sola cuenta privada y paper trading simulado. No conecta una cuenta personal de Binance, no ejecuta órdenes reales, no convierte monedas y no calcula comisiones o tasas bursátiles. El motor de mercado conserva los proveedores actuales.
