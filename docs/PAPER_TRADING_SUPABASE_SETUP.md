# Habilitar paper trading privado en Render + Supabase

Este bloque añade el código y la migración. **No aplica el DDL en la base compartida ni activa escrituras en Render.** La activación requiere completar el checklist siguiente.

## 1. Aplicar la migración

Después de revisar y aprobar el PR, aplica:

`supabase/migrations/20261201120000_paper_trading_single_user.sql`

en el proyecto Supabase `TORO-BRAVO-INTELLIGENCE` (`uzstsecpbkvjtmuesbvi`). La migración crea el ledger, wallets separados por moneda, eventos de capital y órdenes, con RLS. Los RPC públicos son SECURITY INVOKER y operan con el JWT del usuario. Las escrituras se delegan en helpers SECURITY DEFINER de un esquema privado no expuesto en la Data API; estos helpers verifican auth.uid() y el claim administrado app_metadata.paper_trading_enabled. Las tablas son de solo lectura para el navegador: no se conceden permisos directos de INSERT/UPDATE.



**Importante:** confirma en Supabase Dashboard > Settings > API > Data API que el esquema `private` no está entre los esquemas expuestos. Mantén `public` como esquema de API. El backend invoca únicamente los RPC de `public`; los helpers de escritura del esquema `private` no deben publicarse directamente.

Verifica en Table Editor que aparezcan:
- `paper_accounts`
- `paper_cash_balances`
- `paper_funding_events`
- `paper_orders`



Cuando `PAPER_TRADING_ENABLED=true` y existen las tres variables del backend, el middleware exige sesión válida y el UUID allowlisted para `/universe`, `/market/quote`, `/scan` y las rutas `/crypto/*`. Se mantienen públicas solo las rutas de liveness/health y el catálogo no sensible `/market/providers`; las rutas `/paper/*` aplican su propio control de sesión y RLS. Así la API de investigación queda privada al activar el ledger.

## 2. Crear el único usuario privado

En Supabase Dashboard > Authentication > Users, crea manualmente el único usuario que podrá iniciar sesión. No habilites registro público.

El frontend usa enlace mágico con `shouldCreateUser: false`, por lo que no crea cuentas nuevas. Configura Authentication > URL Configuration para permitir:
- `https://toro-bravo-dashboard.onrender.com`
- `http://localhost:3000` (solo para desarrollo local, si se requiere)

Copia el UUID de ese usuario. En SQL Editor, activa la autorización administrada por el servidor para ese UUID:

```sql
update auth.users
set raw_app_meta_data =
  coalesce(raw_app_meta_data, '{}'::jsonb)
  || '{"paper_trading_enabled": true}'::jsonb
where id = '<UUID_DEL_USUARIO_AUTORIZADO>';
```

Comprueba que se actualizó un solo registro. Después cierra sesión y vuelve a entrar para recibir un JWT con el nuevo claim.

**No uses `user_metadata` para este control.** Ese campo puede ser editado por el propio usuario; las políticas RLS consultan `app_metadata`.

## 3. Configurar Render

En Render, configura estas variables:

**Web Service `toro-bravo-api`**
- `SUPABASE_URL` = URL del proyecto Supabase.
- `SUPABASE_PUBLISHABLE_KEY` = publishable key `sb_publishable_...`.
- `PAPER_ALLOWED_USER_ID` = UUID del único usuario autorizado.
- `PAPER_TRADING_ENABLED` = `true`, solo después de completar los pasos anteriores.

**Static Site `toro-bravo-dashboard`**
- `NEXT_PUBLIC_SUPABASE_URL` = la misma URL.
- `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` = la misma publishable key.

La publishable key puede estar en el frontend. **Nunca configures `service_role`, `sb_secret_...` ni claves privadas en variables `NEXT_PUBLIC_*` o en el repositorio.** El backend valida el JWT con Supabase Auth y usa el token del propio usuario en PostgREST.

## 4. Comportamiento del ledger

- La primera cuenta privada crea una cartera de 100,000 MXN simulados.
- Se pueden añadir fondos simulados por separado en MXN, USD o USDT.
- No hay conversión FX automática: cada orden consume saldo de la misma moneda de cotización.
- La orden usa el precio y moneda que obtiene el backend del proveedor; ignora cualquier precio enviado por el navegador.
- Se rechazan precios demo, datos con más de cinco días, saldos insuficientes y ventas superiores a la posición disponible.
- PostgreSQL serializa las operaciones por cuenta y persiste el historial aunque Render reinicie.

## 5. Verificación posterior al despliegue

1. Sin sesión, `GET /paper/account` devuelve HTTP 401.
2. Con un usuario distinto al UUID permitido, el backend devuelve HTTP 403.
3. Con el usuario autorizado pero sin claim, RLS bloquea la consulta.
4. Con usuario y claim correctos, `GET /paper/account` devuelve las wallets y el historial.
5. Añadir capital MXN/USD/USDT aumenta solo esa wallet y crea un evento de fondeo.
6. Una compra válida reduce saldo e incorpora posición; una venta válida reduce posición y devuelve efectivo.
7. Una compra sin fondos o una venta en exceso falla sin dejar una operación parcial.
8. Reinicia o redepliega el backend y confirma que órdenes y saldos siguen en Supabase.
9. Confirma que `PAPER_TRADING_ENABLED` sigue en `false` hasta que las pruebas 1–8 estén completas.

## Límites del bloque

Esta entrega habilita una única cuenta privada y ledger simulado. No conecta Binance personal, no ejecuta órdenes reales, no realiza conversiones de moneda y no incluye ejecución de comisiones/tasas de bolsa. El motor de mercado conserva su proveedor actual; esta entrega no modifica la política de datos.
