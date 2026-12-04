# Verificación en producción — Bloque A de fiabilidad de datos

**Objetivo:** comprobar en Render el comportamiento real del Bloque A después de fusionar PR #7. Este runbook no prueba que el despliegue actual haya terminado; debe completarse con observaciones del servicio y logs reales.

## 1. Identificar el despliegue

PR #7 quedó fusionado mediante merge normal el 30 de noviembre de 2026.

- Commit de merge en main: 70865c77270dd6f228f2d0efcd36fbcaf09f9655.
- Web Service: toro-bravo-api.
- Static Site: toro-bravo-dashboard.
- API: https://toro-bravo-api.onrender.com.
- Dashboard: https://toro-bravo-dashboard.onrender.com.

En Render Dashboard, abre cada servicio y entra a **Deploys**:
1. Confirma que el último deploy está en estado **Live** (no Building, Deploying, Canceled ni Failed).
2. Confirma que el commit desplegado sea 70865c7 o un descendiente posterior de main.
3. Revisa logs del deploy. El backend debe completar el build, ejecutar Uvicorn y registrar que el servicio está live. El sitio estático debe completar el build y publicar ./out.
4. En la configuración del API confirma PAPER_TRADING_ENABLED=false. No habilites escritura paper pública.
5. En la configuración del Static Site confirma NEXT_PUBLIC_HEALTH_STARTUP_TIMEOUT_MS=90000. Esta variable NEXT_PUBLIC_ queda embebida en el build; cambiarla requiere reconstruir/desplegar el dashboard.

Render puede desplegar automáticamente al fusionar un commit, pero Auto-Deploy puede estar configurado como On Commit, After CI Checks Pass u Off. Por eso el merge de GitHub no demuestra por sí solo que Render haya desplegado. Revisa Deploys en ambos servicios.

Referencia: https://render.com/docs/deploys

## 2. Medir el cold start del API

Render Free apaga un Web Service después de 15 minutos sin tráfico entrante. La documentación indica que vuelve a iniciar cuando recibe una petición y que el arranque tarda aproximadamente un minuto; es una referencia de plataforma, no una garantía para cada despliegue o región.

Fuentes:
- https://render.com/docs/free
- https://render.com/docs/faq

### Procedimiento

1. Confirma que el servicio API está Live.
2. Deja pasar al menos 16 minutos sin peticiones al API. No uses el dashboard durante ese intervalo porque puede generar tráfico.
3. Registra la hora UTC justo antes de la primera petición.
4. Ejecuta una sola petición a /health/api y mide el tiempo hasta recibir HTTP 200.

Ejemplo para PowerShell (usa curl.exe):

    $api = "https://toro-bravo-api.onrender.com"
    curl.exe -sS --max-time 180 -o .\health-api.json -w "http=%{http_code} ttfb_s=%{time_starttransfer} total_s=%{time_total}" "$api/health/api"
    Get-Content .\health-api.json

- ttfb_s indica el tiempo hasta el primer byte; total_s mide el tiempo total.
- Registra el primer resultado, incluso si es un error del proxy o una respuesta de arranque. Si no devuelve 200, vuelve a consultar /health/api cada 3–5 segundos hasta obtener respuesta y registra ambos tiempos por separado.
- El tiempo de despertar se mide desde la primera solicitud después del periodo inactivo hasta la primera respuesta HTTP 200. No uses una petición realizada con el servicio ya caliente.

Después valida:

    curl.exe -i "$api/health/api"
    curl.exe -i "$api/health/market"
    curl.exe -i "$api/health"

### Cuándo ajustar la ventana del frontend

La variable configurable es NEXT_PUBLIC_HEALTH_STARTUP_TIMEOUT_MS. El default comprometido en render.yaml es 90000 (90 segundos).

- Si la API devuelve 200 antes de 90 s, conserva 90000.
- Si la medición real supera 90 s, aumenta el valor con margen respecto al tiempo observado. Como punto de partida usa 120000 (120 s) y vuelve a medir; si la medición supera ese valor, ajusta de nuevo con base en varias observaciones.
- Cambia la variable en el servicio toro-bravo-dashboard y reconstruye el Static Site. Cambiarla solo en una terminal local no afecta al sitio estático ya desplegado.
- La UI debe permanecer en INICIANDO dentro de la ventana y declarar CAÍDO solo cuando se agote.

No mantengas tráfico artificial para impedir el spin-down como sustituto de medir el cold start.

## 3. Ejecutar Opportunity Scanner con todos los mercados

El endpoint no recibe asset_class para incluir el universo completo. No pases symbols; así consulta los 22 activos definidos.

    $api = "https://toro-bravo-api.onrender.com"
    curl.exe -sS --max-time 180 -D .\scan-headers.txt -o .\scan-all.json -w "http=%{http_code} ttfb_s=%{time_starttransfer} total_s=%{time_total}" "$api/scan?horizon=MEDIUM"
    $scan = Get-Content .\scan-all.json -Raw | ConvertFrom-Json
    $scan | ConvertTo-Json -Depth 12

Guarda el código HTTP, el JSON, generated_at, last_data_timestamp, selected_count, successful_count, count, opportunity_count y el contenido de errors.

### Estados esperados

| Estado | HTTP esperado | Interpretación |
|---|---:|---|
| COMPLETO | 200 | Se obtuvieron datos de todos los activos seleccionados y al menos uno quedó en decisión REVISAR. |
| PARCIAL | 200 | Hay datos utilizables, pero uno o más activos fallaron. Revisar errors por símbolo. |
| PROVEEDOR_NO_DISPONIBLE | 503 | Ningún activo pudo consultarse. El cuerpo contiene detail.code=PROVIDER_UNAVAILABLE y detail.errors. |
| SIN_OPORTUNIDADES | 200 | Los datos se obtuvieron sin errores, pero ningún activo superó los criterios de revisión. No significa que el proveedor esté caído. |

Para un 503, conserva encabezados y cuerpo. Para leer sus errores:

    $failure = Get-Content .\scan-all.json -Raw | ConvertFrom-Json
    $failure.detail.code
    $failure.detail.errors | Format-Table symbol, provider, error_type, http_status, latency_ms, error -Wrap

Tras el escaneo vuelve a consultar /health/market. Comprueba que cada proveedor tenga estado, último dato válido y error HTTP coherentes con los eventos observados. El timestamp del scanner debe ser posterior o igual a los datos que devuelve.

**Importante sobre los tiempos:** los 15 s del scanner son un timeout exterior por activo que cubre el presupuesto de espera completo de fetch_snapshot(), incluidos los dos intentos y el backoff. Con 22 activos y concurrencia 6 hay cuatro oleadas, unos 60 s de espera HTTP nominales. El navegador tiene 165 s para cubrir 90 s de cold start + 60 s de scanner + 15 s de margen. Ese cálculo limita la espera HTTP, no la vida de un hilo bloqueante que ya comenzó a consultar un proveedor; el hilo puede continuar después del timeout y retener el semáforo. Consulta la explicación completa en OBSERVABILIDAD_DATOS.md.

## 4. Revisar Render Logs

Los logs de runtime pertenecen al Web Service toro-bravo-api. Render no emite logs de runtime para Static Sites; sus logs se encuentran en el historial del deploy/build.

Referencia: https://render.com/docs/logging

### Eventos del Bloque A

Busca estos nombres de evento dentro del mensaje JSON:

| Evento | Qué significa |
|---|---|
| market_provider_result | Resultado de un intento por proveedor y activo. Incluye provider, symbol, latency_ms, success, http_status, error, timestamp y data_timestamp. |
| market_provider_chain_error | Falló el ciclo de obtención de un activo cripto después de ejecutar la política de proveedor/fallback; revisar los eventos individuales anteriores. |
| market_provider_auxiliary_error | Falló la consulta complementaria de fundamentales de Yahoo (get_info). Es auxiliar: si el histórico principal sí llegó, el snapshot todavía puede ser utilizable. |

Un evento exitoso tiene success=true y normalmente http_status=null. Un error de proveedor tiene success=false; conserva símbolo, proveedor, latencia, estado HTTP y mensaje. Los errores se sanitizan antes de formar el evento: no copies secretos ni encabezados de autenticación en reportes.

### Interpretación de códigos de Binance

Los eventos cripto registran los intentos de Binance, OKX y Bybit por separado. fetch_crypto_frames() requiere las tres temporalidades 1D, 4H y 1H de un mismo proveedor; si alguna falla, prueba el proveedor siguiente. No mezcla velas de exchanges distintos.

- **451 — Unavailable For Legal Reasons:** el host respondió con ese estado. Registra el host exacto (data-api.binance.vision), región de Render, hora UTC y símbolo. No concluyas que es un bloqueo geográfico de Render únicamente por el código; el 451 no identifica por sí solo la regla aplicada.
- **403 — Forbidden:** puede ser una regla WAF o una restricción de acceso. Conserva el mensaje y host. No aumentes la concurrencia ni repitas pruebas en bucle; deja actuar la política de fallback.
- **429 — Too Many Requests:** indica limitación de frecuencia. Reduce la frecuencia de pruebas y conserva la hora/código. El cliente CCXT tiene enableRateLimit y el snapshot tiene un reintento acotado, pero el código actual no interpreta explícitamente el encabezado Retry-After.
- **418 — respuesta asociada a bloqueo automático de IP en el contexto de Binance:** trátalo como posible bloqueo automático asociado a rate limits. Detén pruebas repetitivas contra Binance; registra hora/host y permite que el fallback mantenga el análisis. No intentes eludir un bloqueo.

Para todos los códigos, confirma el evento posterior del fallback:
- provider=OKX, success=true: OKX devolvió todas las temporalidades requeridas y fue seleccionado.
- provider=Bybit, success=true: Binance y OKX no completaron el conjunto y Bybit sí lo hizo.
- Si los tres fallan, el cripto puede quedar sin datos y el scanner puede ser parcial o 503, según los demás mercados.

Si Binance falla y OKX/Bybit suministra datos, el mercado cripto aparece DEGRADADO frente al proveedor primario, aunque se pueda seguir obteniendo información cripto. El fallback no debe presentarse como recuperación de Binance.

### Interpretación de Yahoo Finance

- market_provider_result con provider=Yahoo Finance, success=false: falló la obtención del snapshot/histórico de ese símbolo; revisar tipo de error, HTTP y latencia.
- market_provider_auxiliary_error en operación fundamentals: falló get_info(). Es un dato complementario; el scanner puede usar el histórico y mostrar el activo con fundamentales ausentes.
- Si todos los históricos fallan, el scanner devuelve 503; si algunos funcionan y otros no, devuelve PARCIAL.

### Filtrar eventos: Render CLI

Con Render CLI instalado y autenticado, obtiene el ID del Web Service toro-bravo-api desde su página de servicio en Render Dashboard. Sustituye <RESOURCE_ID> y el rango UTC:

    render logs --resources <RESOURCE_ID> --start 2026-11-30T22:00:00Z --end 2026-11-30T23:00:00Z --text market_provider_result,market_provider_chain_error,market_provider_auxiliary_error --output json

Para seguir los eventos en vivo:

    render logs --resources <RESOURCE_ID> --tail

También puedes abrir toro-bravo-api → Logs en Render Dashboard y buscar literalmente market_provider_result, market_provider_chain_error o market_provider_auxiliary_error. Selecciona la ventana temporal que incluya el primer health y el primer scanner. La CLI permite filtros por recurso, texto y rango temporal.

Referencia: https://render.com/docs/cli-reference

## 5. Plantilla de reporte de producción

Copia y completa después de realizar las pruebas. Adjunta JSON de health, JSON de scanner y líneas de log relevantes, ocultando cualquier dato sensible.

    TORO BRAVO — VALIDACIÓN BLOQUE A
    Fecha/hora UTC:
    Responsable:
    Commit desplegado (debe incluir 70865c7 o descendiente):
    Deploy API: Live / Failed / otro
    Deploy Dashboard: Live / Failed / otro
    Región de toro-bravo-api:
    PAPER_TRADING_ENABLED: false / inesperado

    COLD START
    Tiempo inactivo previo:
    Hora de primera petición UTC:
    Primera respuesta HTTP:
    Hora de primer /health/api HTTP 200 UTC:
    Tiempo hasta HTTP 200 (s):
    ¿La UI permaneció INICIANDO hasta conectar?: Sí / No
    NEXT_PUBLIC_HEALTH_STARTUP_TIMEOUT_MS desplegada:

    PRIMER SCANNER — TODOS LOS MERCADOS
    Hora inicio UTC:
    Hora respuesta UTC:
    Tiempo total (s):
    HTTP:
    status:
    generated_at:
    last_data_timestamp:
    selected_count:
    successful_count:
    count:
    opportunity_count:
    errors (cantidad):
    Estado por proveedor (/health/market):
    - Yahoo Finance:
    - Binance:
    - OKX:
    - Bybit:

    EVENTOS DE LOG
    - market_provider_result:
    - market_provider_chain_error:
    - market_provider_auxiliary_error:
    Códigos HTTP observados (451/403/429/418/otros):
    Fallback observado (Binance / OKX / Bybit):
    Símbolos afectados:
    Resumen de errores Yahoo:
    ¿El estado del dashboard coincide con los logs?: Sí / No

    RESULTADO
    COMPLETO / PARCIAL / PROVEEDOR_NO_DISPONIBLE / SIN_OPORTUNIDADES:
    Incidencias:
    Evidencia adjunta:
    Conclusión:

## 6. Criterios para cerrar la validación

- [ ] Ambos servicios están Live y el commit desplegado corresponde al merge de PR #7 o a un descendiente.
- [ ] /health/api responde HTTP 200.
- [ ] El cold start se midió después de más de 15 minutos sin tráfico y se comparó con la ventana configurada.
- [ ] /health/market muestra estados y timestamps por proveedor.
- [ ] /scan?horizon=MEDIUM se ejecutó sin filtro de mercado y cubrió los 22 activos.
- [ ] El estado HTTP/JSON del scanner es coherente: completo, parcial, sin oportunidades o proveedor no disponible.
- [ ] Los errores por activo están visibles en la UI y los logs permiten identificar proveedor, símbolo, latencia y HTTP.
- [ ] Si Binance falla, se verificó si se usó OKX o Bybit sin presentar el fallback como recuperación de Binance.
- [ ] PAPER_TRADING_ENABLED=false sigue activo y no existe ejecución con dinero real.

No marques un criterio como aprobado sin adjuntar la respuesta HTTP, JSON o log correspondiente. Una prueba de CI no sustituye esta verificación en producción.
