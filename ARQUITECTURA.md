# TORO BRAVO — Arquitectura y diagnóstico inicial

**Fecha:** 30 de noviembre de 2026  
**Repositorio:** paabravo1989-lgtm/ToroBRAVO  
**Rama inspeccionada:** main  
**Commit inspeccionado:** 63b6953b42f1b061c8b392bd6b3024bdcca38c3f

> Diagnóstico de solo lectura del código versionado y de checks publicados en GitHub. No certifica disponibilidad de Render ni de los proveedores. La ejecución local y las peticiones HTTP en vivo no pudieron completarse desde este entorno porque falló la resolución DNS externa de GitHub y Render. Los defectos confirmados por código se distinguen de los fallos operativos no reproducidos.

## 1. Resumen ejecutivo

TORO BRAVO usa un frontend Next.js 16 / React 19 / TypeScript y una API Python FastAPI. Render publica el dashboard como sitio estático y la API como servicio Python. Yahoo Finance mediante yfinance sirve acciones USA, ETFs y acciones mexicanas. Para cripto, CCXT consulta Binance Spot público primero y usa OKX / Bybit como respaldo.

La rama main contiene 22 activos, Opportunity Scanner, señales cripto multi-temporalidad, backtest histórico cripto, Walk-Forward / Monte Carlo y ledger paper local SQLite. No hay broker ni ejecución real. El Blueprint de Render configura PAPER_TRADING_ENABLED=false.

**Conclusión central:** el código explica los síntomas de CHECKING, scanner vacío y saldo “—”, pero no permite asegurar qué ocurrió en la instancia de Render. El scanner procesa símbolos secuencialmente, no tiene caché ni reintentos de aplicación, y la carga del saldo depende de que el scanner termine. El endpoint /health solo indica que FastAPI responde; no prueba que los proveedores estén disponibles.

El motor de backtest incluye defensas explícitas contra lookahead, ejecución en la siguiente apertura, costes, sizing y reglas de salida. Hay tests sintéticos y validación walk-forward, pero no existe todavía la comparación VectorBT solicitada ni una prueba equivalente de cruce SMA 20/50.

## 2. Stack y estructura del repositorio

### Backend

- Python; Render fija Python 3.12.11.
- FastAPI 0.115.12 y Uvicorn 0.34.2.
- Pydantic 2.11.7.
- pandas >=2.2.3 y NumPy >=2.2.0.
- yfinance >=0.2.54 y CCXT >=4.4,<5.
- pytest 8.3.5 y httpx 0.28.1.
- SQLite local en backend/toro_bravo.db.

Archivos clave:
- backend/app/main.py: endpoints, CORS, health, scanner, paper, señales, backtest y validación.
- backend/app/market_data.py: snapshots de equities, ETFs, México y cripto.
- backend/app/crypto_market.py: OHLCV público, velas cerradas y fallback CCXT.
- backend/app/scoring.py: score, cobertura, clasificación y bloqueos.
- backend/app/models.py y backend/app/universe.py: modelos y universo.
- backend/app/store.py: ledger SQLite.
- backend/app/crypto_strategy.py: LONG / SHORT / WAIT.
- backend/app/crypto_backtesting.py: simulador histórico.
- backend/app/crypto_validation.py: ventanas cronológicas y bootstrap.

### Frontend

- Next.js 16.3.8, React 19.2.0 y TypeScript 5.8.3.
- next.config.ts activa output export y trailingSlash.
- Build estático en frontend/out.
- package.json solo declara Next, React y React DOM; no incluye librería de gráficos.

Archivos clave:
- frontend/app/page.tsx: dashboard y llamadas HTTP.
- frontend/app/globals.css: estilos.
- frontend/app/layout.tsx: layout.
- frontend/next.config.ts y frontend/package.json: build y dependencias.

Las etiquetas del menú para Fundamental Research, Technical Analysis, Quant Lab, Portfolio Risk y Market Intelligence se renderizan como divs sin navegación funcional. frontend/app.js, frontend/config.js e index.html parecen residuos de una interfaz anterior; la página Next inspeccionada implementa el dashboard desde app/page.tsx.

### Repositorio y configuración

- Árbol inspeccionado: 70 rutas, 24 archivos Python y 11 módulos de pruebas bajo backend/tests.
- .env.example existe y define NEXT_PUBLIC_API_URL, CORS_ORIGINS y PAPER_TRADING_ENABLED.
- config/universe.yml describe mercados y riesgos, pero backend/app/universe.py construye el universo directamente en Python; no se observó lectura del YAML.
- No existe CHANGELOG.md.
- ARCHITECTURE.md y docs/ARCHITECTURE.md son documentos en inglés, parcialmente desactualizados frente al código actual.

## 3. Flujo de datos

### Acciones USA, ETFs y México

GET /scan selecciona los instrumentos y recorre el universo secuencialmente. fetch_snapshot() llama a yfinance.Ticker(...).history(period="1y", interval="1d") y después intenta ticker.get_info() para obtener nombre y métricas fundamentales. Calcula EMA20, EMA50, SMA200, RSI, volumen relativo y ATR%. No se encontró caché, reintento con backoff ni timeout de aplicación para Yahoo. get_info() puede fallar y sus excepciones se silencian.

### Cripto

crypto_market.py normaliza BTC, ETH, SOL y XRP contra pares USDT. La política usa Binance Spot público, después OKX y Bybit. Descarta velas abiertas y valida datos OHLCV, antigüedad y cantidad mínima. Las señales usan 1D + 4H para régimen y 1H para entrada. El backtest descarga OHLCV histórico paginado del mismo proveedor para las tres temporalidades.

CCXT tiene enableRateLimit y timeout de 15 segundos en los clientes. No se encontró caché de aplicación ni backoff exponencial. fetch_crypto_history() documenta que el llamador debería cachear resultados, pero no se encontró esa capa implementada.

### Endpoints observados

GET /health, /universe, /market/providers, /market/quote/{symbol}, /scan, /crypto/signal/{symbol}, /crypto/signals, /crypto/backtest/{symbol}, /crypto/validation/{symbol}, /paper/account.  
POST /paper/account/capital y /paper/orders.

## 4. Despliegue y variables

render.yaml define dos servicios:
1. toro-bravo-api: servicio Python, plan free, raíz backend, Uvicorn en 0.0.0.0:$PORT y health check /health.
2. toro-bravo-dashboard: sitio estático, raíz frontend, npm install && npm run build, publicación de ./out.

NEXT_PUBLIC_API_URL se inyecta al build desde RENDER_EXTERNAL_URL del servicio API. CORS se configura para https://toro-bravo-dashboard.onrender.com. El Blueprint fija PAPER_TRADING_ENABLED=false.

Variables observadas:
- NEXT_PUBLIC_API_URL: URL pública de FastAPI.
- CORS_ORIGINS: orígenes autorizados.
- PAPER_TRADING_ENABLED: escritura del ledger; false en Render.
- PYTHON_VERSION y NODE_VERSION: runtimes.

No se observaron claves de broker. El cliente Binance configura mercado público y elimina apiKey y secret. El backend utiliza SQLite local; el filesystem del plan free de Render no debe considerarse persistencia durable.

## 5. Diagnóstico de los síntomas

### CHECKING

**Confirmado por código:** el frontend inicia health en checking. Si fetch(API + "/health") falla por conexión, DNS o CORS, el catch muestra un aviso y vacía las filas, pero no cambia el estado health. La etiqueta puede quedarse indefinidamente en CHECKING.

**Confirmado por código:** /health devuelve status ok sin consultar Yahoo, Binance, OKX o Bybit; tampoco devuelve timestamp ni antigüedad de datos. Un 2xx solo confirma que FastAPI respondió.

**No verificado:** cold start, rate limit de Yahoo/CCXT o URL/CORS defectuosa en Render. La consulta en vivo no se pudo completar.

### Scanner sin resultados

**Confirmado por código:**
- /scan recorre los 22 instrumentos de forma secuencial.
- No tiene caché ni reintentos/backoff de proveedor.
- Los errores se capturan por símbolo y pueden dar HTTP 200 con count=0.
- La UI presenta el mismo texto genérico cuando no hay filas; los errores quedan dentro de un details colapsado.
- No distingue sin oportunidades, datos parciales, rate limit, timeout o caída del proveedor.

La causa raíz operacional no puede determinarse sin logs y respuestas HTTP de Render, pero el diseño explica la fragilidad y el mensaje ambiguo.

### Saldo simulado en “—”

**Confirmado por código:** GET /paper/account se ejecuta después de GET /scan dentro del mismo try. Si falla health o scanner, el frontend sale antes de consultar la cuenta; account permanece null y la UI muestra “—”.

El endpoint GET de cuenta no está bloqueado por PAPER_TRADING_ENABLED. Por tanto, la desactivación de escritura no explica por sí sola el guion.

Riesgo adicional: el ledger inicia con 100,000 MXN y rechaza compras si la moneda de la orden no coincide con la cuenta. No hay FX ni una interfaz para cambiar moneda. Con una cuenta MXN no se pueden comprar activos USD sin configurar una cuenta USD por fuera o añadir conversión explícita.

### Gráficos

Confirmado: package.json no contiene Lightweight Charts ni otra librería de gráficos, y page.tsx muestra tablas, métricas y formularios. No se observó endpoint dedicado a devolver velas históricas para el frontend. El backtest no muestra una curva de equity/drawdown ni distribución Monte Carlo en gráficos.

### Scoring / fundamentales

- El campo llamado roic se llena con Yahoo returnOnAssets, que representa ROA, no ROIC.
- scoring.py define pesos globales. El horizonte solo activa un bloqueo de volatilidad para SWING; los pesos no cambian entre SWING, MEDIUM y LONG.
- sentiment y fcf_yield están contemplados en modelos/pesos pero no se calculan en el flujo revisado.
- No hay control sistemático de frescura de precios equities/ETFs/México en el scanner.
- El YAML del universo no se consume; el universo efectivo está definido en Python.

## 6. Auditoría preliminar del backtest

### Controles que sí existen

- OHLCV se ordena, deduplica y valida.
- EMA20/50/200, RSI, MACD, ATR y volumen relativo se calculan de forma causal.
- 1D y 4H se alinean con 1H por timestamp de cierre mediante merge_asof(direction="backward").
- La señal se evalúa en vela 1H cerrada y la entrada se simula desde entry_index + 1, es decir, en la siguiente apertura.
- Se incorporan comisión y slippage por lado, presupuesto de riesgo y tope de notional.
- Stop tiene prioridad cuando stop y target coinciden dentro de una vela.
- TP1 realiza 50%, el stop restante pasa a breakeven y TP2 cierra el resto.
- Hay límite de duración, una posición a la vez y tests sintéticos para futuro, siguiente apertura, costes, exposición, stop/target y warm-up.
- Existe Walk-Forward no solapado y Monte Carlo por bootstrap de bloques.

### Pendientes para aprobarlo

1. No existe comparación VectorBT. El backtest es una estrategia cripto multi-timeframe LONG/SHORT/WAIT, no un cruce SMA 20/50. VectorBT no aparece en dependencias ni pruebas.
2. signal_time registra el timestamp de apertura de la vela horaria, aunque la señal solo se conoce al cierre. Debe exponer explícitamente el cierre de vela y contrastarlo con entry_time.
3. Si el precio abre atravesando el stop, el fill ocurre al open y la pérdida puede exceder el presupuesto. El riesgo no es un máximo garantizado.
4. El drawdown se calcula con equity realizada al cierre de operaciones; no incluye pérdida flotante ni drawdown intrabar.
5. SHORT no modela préstamo, funding, margen, liquidación ni restricciones de venta en corto.
6. Buy & Hold se reporta sin costes; no es una comparación de ejecución equivalente.
7. No hay curva de equity diaria mark-to-market ni QuantStats.
8. Una suite aprobada valida software, no demuestra una ventaja estadística o rentabilidad.

No concluyo que haya lookahead en la alineación inspeccionada: sí hay una defensa temporal razonable y una prueba que cambia datos futuros para comprobar señales anteriores. La auditoría cuantitativa definitiva queda pendiente de tests locales y del oráculo VectorBT con el mismo dataset y convenciones.

## 7. Deuda técnica priorizada

| Prioridad | Hallazgo | Impacto | Evidencia |
|---|---|---|---|
| P0 | Health queda en CHECKING ante error de fetch | Estado engañoso | page.tsx |
| P0 | Scanner secuencial sin caché/backoff | Latencia, rate limit, cero filas | main.py / market_data.py |
| P0 | Saldo depende del scanner | Saldo “—” | page.tsx |
| P0 | /health no sondea proveedores ni frescura | OK puede ocultar proveedor caído | main.py |
| P1 | Sin comparación VectorBT SMA20/50 | Requisito B pendiente | Ausente del árbol/dependencias |
| P1 | ROIC toma returnOnAssets | Fundamental mal etiquetado | market_data.py |
| P1 | Gap risk y drawdown solo realizado | Riesgo subestimado | crypto_backtesting.py |
| P1 | Ledger SQLite local de cuenta única y sin FX | No apto para multiusuario/monedas mixtas | store.py |
| P1 | Sin idempotencia ni transacción atómica de orden | Doble envío/concurrencia si se habilita | store.py |
| P2 | YAML de universo no consumido | Configuración duplicada | universe.py |
| P2 | Pesos no varían por horizonte | Ranking sobrepromete diferenciación | scoring.py |
| P2 | Menú de módulos sin navegación funcional | Producto incompleto | page.tsx |
| P2 | Sin charts ni endpoint de velas | Falta de visualización | frontend / API |
| P2 | Sin CHANGELOG y docs duplicados | Menor trazabilidad | árbol del repo |

## 8. Tests y CI

Hay 11 módulos de pruebas en backend/tests. Los workflows remotos instalan backend/requirements.txt y ejecutan pytest -q; frontend ejecuta npm run lint y npm run build. El script llamado lint en package.json ejecuta tsc --noEmit, no ESLint. No se encontraron formatter/linter Python ni tests frontend.

En el commit inspeccionado, GitHub reportó los checks remotos test y build como success el 30 de noviembre de 2026. Esto no equivale a ejecución local en esta sesión. TEST_RESULTS.txt sigue describiendo la recuperación inicial con 7 pruebas, por lo que está desactualizado. GitHub reporta main con protected=false; conviene configurar protección y checks obligatorios.

## 9. Plan por bloques

No iniciar cambios funcionales grandes hasta aprobar este diagnóstico.

### A — Fiabilidad de datos
1. Separar health, scanner y cuenta en frontend, con estados, timeouts y errores independientes.
2. Health debe informar API, proveedor por mercado, estado ok/degradado/caído y timestamp/antigüedad del último dato.
3. Distinguir NO_OPPORTUNITIES, PARTIAL_DATA y PROVIDER_UNAVAILABLE.
4. Añadir caché TTL, single-flight, concurrencia limitada, timeout y reintentos acotados con backoff+jitter.
5. Mantener el fallback cripto por proveedor sin mezclar temporalidades.
6. Mostrar “iniciando servicio” durante cold start; no llamar OK al mercado solo porque FastAPI despertó.

### B — Correctitud del backtest
1. Añadir tests para gap stop, comisiones por lado, slippage, sizing, TP1, BE, TP2, cierre por tiempo, límites y timestamps.
2. Implementar el caso SMA20/50 que se desea comparar, sobre dataset idéntico.
3. Comparar con VectorBT en entorno de investigación/desarrollo solamente: entrada siguiente apertura, comisión 0.1% por lado y slippage 5 bps por lado.
4. Documentar diferencias de convención; VectorBT no se convierte en dependencia de producción.
5. Incorporar equity mark-to-market y drawdown flotante; documentar gaps y short.

### C — Visualización
Integrar Lightweight Charts cuando exista endpoint estable OHLCV; velas, volumen, marcadores LONG/SHORT, stop/objetivos y curvas de equity/drawdown/Monte Carlo.

### D — Calidad analítica y riesgo
Corregir ROA/ROIC; definir pesos por horizonte o retirar esa afirmación; cuantificar factores presentes/ausentes; integrar QuantStats solo cuando la serie temporal sea consistente; implementar correlación, VaR y concentración con moneda y ventana documentadas.

### E — Producto
Autenticación, portafolios por usuario, persistencia durable, RLS, órdenes idempotentes, transacciones atómicas, saldo/tenencias no negativos e historial auditable. Mantener escritura pública deshabilitada hasta probar aislamiento, concurrencia y recuperación.

### Gobierno del repo
Una rama por tarea, commits Conventional Commits, PR por bloque y CI antes de integrar. Añadir formatters y linters reales. Mantener README, ARQUITECTURA.md, CHANGELOG.md y .env.example. Nunca añadir broker, claves de broker ni ejecución con dinero real.

## 10. Evidencia y límites

- Código inspeccionado: main, commit 63b6953b42f1b061c8b392bd6b3024bdcca38c3f.
- Árbol GitHub: 70 rutas.
- Checks remotos del commit: backend test success y frontend build success.
- Inspeccionados backend, frontend, configuración Render, variables, tests, workflows y documentación de backtest.
- Clonación/ejecución local: no completada por fallo de resolución DNS externa en este entorno.
- Prueba HTTP de Render: no completada; no atribuyo el fallo de producción a cold start, proveedor o CORS sin logs/respuestas.
- No se modificó lógica de aplicación ni se habilitó paper trading público.

**Recomendación:** aprobar primero el Bloque A como tarea aislada. La corrección inmediata es desacoplar el estado health y la carga del saldo del scanner; acompañarla con observabilidad, caché y errores por activo para que el estado refleje disponibilidad real.

---

## 11. Implementación del Bloque A — rama feature/bloque-a-fiabilidad-datos

Esta sección describe los cambios propuestos en esta rama; se incorporarán a main después de revisión del PR.

### Salud y observabilidad

- `GET /health/api` reporta liveness de FastAPI.
- `GET /health/market` expone estado agregado y estado por proveedor: Yahoo Finance, Binance, OKX y Bybit.
- `GET /health` combina API y mercado sin confundir ambos estados.
- Los estados de proveedor son OK, DEGRADADO o CAIDO. Un proveedor sin observaciones desde el arranque aparece DEGRADADO (no se presume saludable ni se marca caído sin evidencia).
- Cada evento de proveedor registra JSON en stdout: provider, symbol, latency_ms, success, cache_hit, http_status, error, timestamp y data_timestamp.
- Cripto registra cada intento Binance → OKX → Bybit; se guarda la fuente finalmente usada.

### Scanner y frontend

- Snapshot TTL en memoria, reintentos acotados con backoff exponencial y jitter.
- Límite global de llamadas activas del scanner y timeout por activo. El worker bloqueante puede terminar después de que venza la espera HTTP; conserva su cupo de concurrencia hasta finalizar.
- Scanner devuelve COMPLETO, PARCIAL o SIN_OPORTUNIDADES. Si todos los activos fallan, responde HTTP 503 con PROVIDER_UNAVAILABLE y errores individuales.
- La UI reintenta el endpoint health mientras despierta Render, presenta CAÍDO al agotar intentos y nunca utiliza CHECKING.
- El saldo consulta `/paper/account` de manera independiente. Los errores individuales del scanner quedan visibles y el último timestamp aparece en la pantalla.

### Configuración añadida

Variables nuevas en `.env.example`: MARKET_CACHE_TTL_SECONDS, MARKET_FETCH_RETRY_ATTEMPTS, MARKET_FETCH_RETRY_BASE_SECONDS, YAHOO_REQUEST_TIMEOUT_SECONDS, SCAN_MAX_CONCURRENCY y SCAN_ASSET_TIMEOUT_SECONDS.

### Persistencia y límites conocidos

SQLite se mantiene local. Render documenta que el filesystem de Web Service Free es efímero; los archivos locales se pierden con restart, deploy y spin-down. El dashboard puede despertar el servicio después de 15 minutos sin tráfico; el arranque puede tardar cerca de un minuto. Postgres es la recomendación para ledger persistente y multiusuario; Persistent Disk + SQLite exige servicio pagado y una única instancia. Ninguna de esas opciones se configura en el Bloque A.

### Evidencia pendiente

El acceso a logs/shell y la región de Render no están disponibles desde este entorno. Por ello no se afirma que Binance responda 451 o 403 desde Render. El Bloque A deja registro HTTP y último estado para verificarlo en Render Logs. La prueba externa debe hacerse desde el Web Service desplegado; una solicitud desde otra región no sería evidencia equivalente.

No se modificó `backend/app/crypto_backtesting.py`.
