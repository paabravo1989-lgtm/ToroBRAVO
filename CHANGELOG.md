# Changelog

## Unreleased — Identificación de build y health check

### Añadido
- Hash corto del commit y fecha UTC de build en el pie del dashboard y en `/health/api`.
- Aviso discreto cuando los commits publicados del frontend y del API no coinciden.
- Build metadata del backend generado durante el build; el hash se toma de `RENDER_GIT_COMMIT`, sin ejecutar Git.

### Observabilidad / despliegue
- Se conserva `healthCheckPath: /health`: la ruta lee únicamente el registro de observabilidad en memoria, no llama a proveedores y responde HTTP 200 mientras el handler termina normalmente, incluso si el mercado está `DEGRADADO` o `CAIDO`. `/health/api` queda disponible como liveness independiente.
- `frontend/index.html`, `frontend/app.js` y `frontend/config.js` son entradas heredadas no importadas por el App Router ni publicadas por el build estático Next.js (`out`). Se documentan para una decisión posterior; no se movieron ni eliminaron.


Los cambios se registran por bloque funcional. Las fechas siguen el calendario UTC del repositorio.

## Unreleased — Bloque A: fiabilidad de datos

### Añadido
- Registro JSON estructurado de eventos por símbolo y proveedor, con latencia, error, código HTTP y timestamp del dato.
- Endpoints separados `/health/api` y `/health/market`, más resumen `/health`.
- Estados de mercado `OK`, `DEGRADADO` y `CAIDO`, con último timestamp válido por proveedor.
- Cache TTL de snapshots en memoria, reintentos con backoff exponencial y jitter, timeout por activo (15 s) y límite global de concurrencia del scanner (6 activos simultáneos).
- Estados explícitos del scanner: `COMPLETO`, `PARCIAL`, `SIN_OPORTUNIDADES`; HTTP 503 cuando todos los activos fallan.
- Errores individuales visibles en el dashboard y timestamp del último dato.
- Reintentos de health al despertar el servicio de Render; el estado inicial es `INICIANDO`, no CHECKING.
- Carga independiente de health, scanner y ledger.
- Pruebas de fallo total, fallo parcial, recuperación, caché, reintentos, timeout y concurrencia.

### Cambiado
- La interfaz reporta el estado real de API y proveedores sin bloquear el saldo por un fallo del scanner.
- Los errores por proveedor cripto identifican el intento Binance / OKX / Bybit y extraen HTTP status cuando está disponible.

### No implementado deliberadamente
- No se modificó `crypto_backtesting.py` ni el motor de backtest.
- No se cambió SQLite, no se creó Persistent Disk ni base Postgres.
- No se habilitó paper trading público.
- No se afirma que Render reciba 451/403 desde Binance: requiere comprobar logs desde el Web Service y su región.


## Ajustes pre-fusión PR #7

### Corregido
- La ventana de cold start del frontend ahora es configurable por `NEXT_PUBLIC_HEALTH_STARTUP_TIMEOUT_MS` y por defecto dura 90 s. Se mantiene `INICIANDO` hasta agotar esa ventana.
- El timeout del scanner en frontend sube a 165 s para cubrir 90 s de cold start + 60 s de escaneo máximo + 15 s de margen.
- El 503 `PROVIDER_UNAVAILABLE` se parsea explícitamente y los errores por activo se renderizan mediante un componente compartido.
- La telemetría redacta credenciales de URL, query tokens, claves, Bearer y encabezados Authorization/Cookie antes de registrar o emitir eventos.

### Pruebas añadidas
- Test de frontend con `node:test` y `react-dom/server` (sin dependencias nuevas): simula el cuerpo HTTP 503 y verifica el HTML del componente real para símbolo, proveedor, tipo, código HTTP y latencia.
- Test backend de redacción: verifica que los secretos simulados no aparecen en el evento JSON ni en el estado del proveedor.

### CI
- El workflow frontend ejecuta `npm run test:unit` además de typecheck y build.

## Unreleased — Bloque A2: endurecimiento de timeouts de clientes

### Añadido
- Timeout de Yahoo por request y deadline compartido por snapshot; la sesión limita también llamadas internas de timezone/cookie y get_info.
- Timeout CCXT en milisegundos para Binance, OKX y Bybit, con enableRateLimit activo y deadline único para toda la cadena de fallback.
- Validación de que dos intentos + backoff + margen de rate limiter caben dentro del timeout exterior de 15 s por activo.
- Contadores in_flight_queries y orphaned_queries del Opportunity Scanner en /health/market y eventos estructurados market_query_started, market_query_orphaned, market_query_orphan_recovered y market_query_finished. No incluyen llamadas directas de otros endpoints.
- Degradación del estado de mercado al superar el umbral configurable de huérfanos.
- Pruebas de timeouts simulados Yahoo/CCXT, recuperación del escaneo siguiente, umbral y limpieza de contadores.

### Configuración
- YAHOO_REQUEST_TIMEOUT_SECONDS=4
- MARKET_CLIENT_ATTEMPT_TIMEOUT_SECONDS=5.75
- CCXT_REQUEST_TIMEOUT_MS=2500
- MARKET_ORPHAN_DEGRADED_THRESHOLD=0
- MARKET_FETCH_RETRY_ATTEMPTS=2
- MARKET_FETCH_RETRY_BASE_SECONDS=0.35

### Alcance conservado
- No se modificó crypto_backtesting.py.
- No se modificó SQLite ni se agregó dependencia.
- PAPER_TRADING_ENABLED permanece false en render.yaml.
- La prueba utiliza proveedores/transporte simulados; el comportamiento real de red debe verificarse en Render.
