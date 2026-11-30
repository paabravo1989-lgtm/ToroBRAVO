# Observabilidad de proveedores y persistencia del ledger

Fecha: 30 de noviembre de 2026  
Rama: feature/bloque-a-fiabilidad-datos

## Resultado del diagnóstico de Binance desde Render

**No se pudo verificar una respuesta HTTP 451/403 desde la región de Render en esta ejecución.** No se dispone aquí de logs de la instancia ni de shell/ejecución dentro del servicio. Los intentos de abrir Render y el host `data-api.binance.vision` desde este entorno no llegaron a establecer conexión; el contenedor de diagnóstico devolvió error DNS antes de HTTP. Esto no permite inferir el código que vería Render.

El Blueprint (`render.yaml`) no especifica `region`; la región real debe confirmarse en Render Dashboard. Tampoco debe extrapolarse una prueba desde otra red al egress del servicio de Render.

### Qué queda instrumentado

El backend registra un evento JSON por activo y proveedor con:
- `provider`, `symbol`, `latency_ms`, `success`, `cache_hit`.
- `http_status` cuando CCXT/yfinance exponen el estado en la excepción o en la respuesta.
- `error`, `timestamp` y `data_timestamp` del último dato validado.

Para cripto, cada intento de Binance, OKX y Bybit queda registrado separadamente. Los errores finales incluyen códigos HTTP cuando son detectables. La ruta `GET /health/market` muestra por proveedor el último timestamp válido, estado, último error y último código HTTP. Los logs estructurados se escriben a stdout para que Render los recoja.

### Interpretación de 451 y 403

- **451:** el código HTTP significa «Unavailable For Legal Reasons». Si aparece desde Render, demuestra que el endpoint probado respondió con una restricción de esa clase, pero por sí solo no identifica la regla ni demuestra que la IP de Render esté geobloqueada. Registrar host, región, timestamp y respuesta antes de sacar esa conclusión; mantener el fallback configurado mientras se investiga.
- **403:** Binance documenta que puede corresponder a reglas del WAF, incluyendo límites de frecuencia o bloqueos de seguridad. Aplicar backoff y revisar el volumen de peticiones/IP; no insistir en bucle.
- **429/418:** respetar `Retry-After` y suspender temporalmente el proveedor si aplica. El backoff implementado reduce reintentos, pero una mejora posterior puede interpretar explícitamente `Retry-After`.

Documentación pública de Binance:
- [Market Data Only URLs](https://github.com/binance/binance-spot-api-docs/blob/master/faqs/market_data_only.md)
- [Spot REST API: HTTP return codes](https://github.com/binance/binance-spot-api-docs/blob/master/rest-api.md)
- [FAQ de errores 403/WAF](https://www.binance.com/en/support/faq/detail/360004492232)

**Criterio para cerrar el hallazgo regional:** ejecutar desde el mismo Web Service de Render un escaneo o una prueba de conectividad controlada; revisar el evento JSON en Render Logs. Confirmar el `region` en Dashboard. Adjuntar al cierre la respuesta concreta del endpoint `data-api.binance.vision` (host público de market-data-only) y no confundirla con una respuesta de `api.binance.com`.

## Configuración de fiabilidad

Variables configurables (también listadas en `.env.example`):

| Variable | Default | Uso |
|---|---:|---|
| `MARKET_CACHE_TTL_SECONDS` | 180 | TTL del snapshot validado en memoria |
| `MARKET_FETCH_RETRY_ATTEMPTS` | 2 | Intentos totales por snapshot |
| `MARKET_FETCH_RETRY_BASE_SECONDS` | 0.35 | Base exponencial de espera con jitter |
| `YAHOO_REQUEST_TIMEOUT_SECONDS` | 12 | Timeout de histórico yfinance |
| `SCAN_MAX_CONCURRENCY` | 6 | Máximo de activos consultados a la vez |
| `SCAN_ASSET_TIMEOUT_SECONDS` | 15 | Límite por símbolo en la petición scanner |

La caché es deliberadamente local al proceso. No pretende compartir datos entre instancias ni ser una base histórica. Los errores no se convierten en cotizaciones ficticias.

## Persistencia: ¿SQLite sobrevive a reinicios en Render?

**No.** El ledger está en `backend/toro_bravo.db`, en el filesystem local del Web Service. Render documenta que el filesystem por defecto es efímero; los archivos locales —incluidas bases SQLite— se pierden al redeploy, restart y, en servicios gratuitos, al apagarse por inactividad. Los servicios gratuitos se duermen tras 15 minutos sin tráfico y normalmente tardan cerca de un minuto en despertar. Un disco persistente no está disponible para Web Services Free.

Fuentes oficiales consultadas:
- [Render FAQ: ephemeral filesystem y cold start](https://render.com/docs/faq)
- [Render Free services: archivos locales y limitaciones](https://render.com/docs/free)
- [Render Persistent Disks: requisitos y limitaciones](https://render.com/docs/disks)

### Alternativas

**Opción recomendada: Render Postgres.** Es la opción correcta para un ledger auditable y futuro multiusuario: transacciones ACID, restricciones, índices, aislamiento por usuario y RLS en el diseño de datos. Evita compartir un archivo SQLite entre instancias. El Postgres gratuito de Render expira a los 30 días y no debe tratarse como almacenamiento de producción; para conservar portafolios se requerirá un plan con persistencia y backups adecuados.

**Alternativa de transición: Persistent Disk + SQLite.** Solo funciona con un Web Service de Render en plan pagado; el disco se monta en una ruta configurada y únicamente esa ruta es persistente. El disco se conecta a una sola instancia, impide escalar horizontalmente y deshabilita zero-downtime deploys. Puede servir para una sola instancia y bajo volumen, pero no resuelve multiusuario ni concurrencia avanzada.

### Recomendación y alcance

Recomiendo **Render Postgres** antes de habilitar escritura pública, especialmente porque el producto apunta a portafolios individuales. En este bloque no se cambia la base de datos, no se crea un disco, no se toca el Blueprint de persistencia y se mantiene `PAPER_TRADING_ENABLED=false` en Render. La migración requiere aprobación separada y pruebas de migración/rollback, aislamiento y consistencia del ledger.


## Ventanas de espera: cold start y scanner

### Cold start de Render Free

El frontend mantiene el estado `INICIANDO` durante una ventana total configurable:
- Variable: `NEXT_PUBLIC_HEALTH_STARTUP_TIMEOUT_MS`.
- Default: **90,000 ms (90 s)**.
- La ventana es tiempo de pared desde el inicio de `refreshHealth()`; cada request de health usa como máximo 12 s o el tiempo restante, y se reintenta cada 3 s.
- Solo cambia a `CAIDO` cuando vence la ventana completa. Si la API responde antes, pasa a su estado real inmediatamente.

### Cálculo de latencia máxima de /scan

Parámetros actuales:
- Universo máximo: 22 activos.
- Concurrencia por scanner: 6 activos.
- Timeout exterior por activo: 15 s.
- Intentos de snapshot: 2 en total (1 reintento).
- Backoff exponencial base: 0.35 s; con jitter máximo 1.2, el único backoff alcanza **0.42 s**.

### Qué cubre realmente el timeout de 15 s por activo

En `main.py`, el timeout se aplica una sola vez alrededor de `asyncio.to_thread(fetch_limited)`, y `fetch_limited()` llama a `fetch_snapshot(symbol)`. Por tanto, **los 15 s cubren el presupuesto de espera completo de un activo**, no cada intento por separado. Dentro de ese presupuesto se ejecuta:
- `MARKET_FETCH_RETRY_ATTEMPTS=2`: hasta dos intentos totales (intento inicial + un reintento).
- Backoff entre intentos: base 0.35 s con jitter de 0.8 a 1.2; el máximo configurado es 0.42 s.
- La llamada completa de snapshot, incluida la lectura del proveedor y el scoring posterior a su retorno.

Así que el cálculo de la respuesta HTTP **no es** `2 × 15 s + 0.42 s` por activo. El reintento y el backoff están dentro del mismo `asyncio.wait_for(..., timeout=15 s)`; si la operación supera el deadline, el scanner registra timeout para ese activo y deja de esperarlo.

### Límite importante: timeout de espera vs cancelación del trabajo

`asyncio.to_thread()` mueve la función bloqueante a un hilo. Cuando vence `asyncio.wait_for`, se cancela la espera async, pero Python **no mata el hilo que ya está ejecutando la consulta**. Ese hilo puede seguir hasta que terminen las llamadas bloqueantes y conserva el semáforo global mientras ejecuta `fetch_snapshot()`. Los hilos que aún esperan un cupo tienen un `acquire(timeout=15 s)`; el worker comprueba el cupo antes de consultar, pero no hay cancelación forzosa de una consulta que ya comenzó.

Esto significa:
- **Presupuesto de respuesta del endpoint:** cada activo consume como máximo unos 15 s de espera async.
- **Duración real del trabajo externo:** puede exceder 15 s y continuar después de que el scanner haya respondido. No existe un límite global de vida del hilo en este diseño.
- En Yahoo, `Ticker.history()` recibe timeout de 12 s, pero `Ticker.get_info()` no recibe un timeout explícito en este código.
- En CCXT, cada cliente tiene timeout de 15 s por request HTTP, y el fallback procesa temporalidades y proveedores secuencialmente; el trabajo en el hilo puede superar el timeout exterior antes de terminar.

Por eso los 60 s siguientes son un **límite nominal del tiempo que espera la petición HTTP del scanner**, no una garantía de que todos los hilos/proveedores hayan dejado de trabajar a los 60 s. Si las consultas bloqueantes permanecen activas entre solicitudes, pueden ocupar el semáforo y provocar timeouts tempranos en escaneos posteriores.

### Peor caso nominal de respuesta de /scan

Parámetros:
- 22 activos seleccionados.
- Concurrencia async por petición: 6 activos.
- Timeout exterior de espera por activo: 15 s, incluyendo ambos intentos y su backoff.
- 2 intentos totales; backoff máximo 0.42 s, ya contenido en los 15 s.

`waves = ceil(22 / 6) = 4`  
`scanner_response_budget = 4 × 15 s = 60 s`

El máximo nominal es **60 s más un pequeño overhead de scheduling, serialización y respuesta HTTP**. No se deben sumar otra vez los dos intentos ni los 0.42 s de backoff. La duración de los hilos huérfanos/activos puede ser mayor y no está acotada por este cálculo.

### ¿Los 165 s del frontend siguen cubriendo la espera?

Sí, para la respuesta HTTP nominal:
- Ventana de inicio de Render en frontend: 90 s.
- Scanner ya despierto: hasta 60 s nominales.
- Margen: 15 s.
- Timeout de navegador configurado para `/scan`: 165 s.

`90 s + 60 s + 15 s = 165 s`.

Así, **165 s cubre el presupuesto de espera cold start + scanner + margen**, siempre que la petición permanezca pendiente durante el despertar y llegue al backend. No detiene hilos backend después de un timeout ni garantiza que Render/proxy mantenga una conexión durante toda esa ventana; eso debe comprobarse con la evidencia de producción. Si el proxy devuelve un error de conexión inmediato antes de que el servicio esté listo, la UI muestra el fallo de esa petición y no realiza un reintento automático del scanner en esta versión.

La latencia real normalmente será menor. Este cálculo describe el presupuesto de respuesta del código, no una promesa de disponibilidad del proveedor.


## Ajustes pre-fusión de PR #7

### Cold start de frontend

El tiempo total de espera se configura con `NEXT_PUBLIC_HEALTH_STARTUP_TIMEOUT_MS` y su valor predeterminado es `90000` ms. La interfaz permanece en `INICIANDO` durante toda la ventana; sondea cada 3 s con timeout individual máximo de 12 s (o el tiempo restante). Solo declara `CAIDO` al vencer el deadline total. El valor se inyecta al build del sitio estático, por lo que cambiarlo requiere reconstruir/desplegar el frontend.

### Presupuesto de timeout del scanner

Con 22 símbolos, 6 consultas concurrentes y 15 s como límite exterior por activo:
- `ceil(22 / 6) = 4` oleadas.
- `4 × 15 s = 60 s` como espera máxima de la petición scanner una vez que la API está despierta.
- El snapshot permite 2 intentos en total; el único backoff máximo es `0.35 × 1.2 = 0.42 s`. Ambos ocurren dentro del timeout exterior de 15 s, no se suman encima de este.
- El frontend usa ahora 165 s para `/scan`: `90 s` de cold start + `60 s` de scanner + `15 s` de margen.

El presupuesto es conservador y se basa en los límites configurados. El timeout async no mata un worker bloqueante ya iniciado; el semáforo global limita esos trabajos incluso cuando la petición que los esperaba ya expiró.

### Manejo de HTTP 503 PROVIDER_UNAVAILABLE

El frontend usa `parseScannerFailure()` para conservar `detail.status`, `detail.message` y `detail.errors`. El componente `ScannerErrorList` muestra símbolo, proveedor, tipo, HTTP status, latencia y detalle del error. El cuerpo JSON estructurado no se sustituye por el mensaje genérico de fallo de red.

No se añadió Testing Library, Jest, Vitest ni jsdom. La prueba usa el `node:test` integrado con `react-dom/server` ya instalado para renderizar el componente React real a HTML. El CI ejecuta `npm run test:unit` antes del build.

### Seguridad de logs

`sanitize_log_text()` se aplica antes de persistir el último error en el registro en memoria y antes de emitir eventos JSON. Redacta:
- Credenciales `user:password@` en URLs.
- Query params sensibles (`api_key`, `token`, `secret`, `password`, `signature`, etc.).
- Valores de encabezados Authorization, Proxy-Authorization, Cookie y Set-Cookie.
- Valores Bearer y asignaciones de claves/tokens/secretos.

Las rutas directas de warning de yfinance y del fallback cripto también sanitizan el texto de excepción. La prueba verifica que los valores secretos no aparecen en la línea JSON ni en el snapshot de health; valida además que el evento mantiene solo el esquema de campos permitido. La sanitización es una defensa adicional: no se deben introducir credenciales privadas en integraciones públicas de mercado.
