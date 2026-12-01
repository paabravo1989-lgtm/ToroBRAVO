# TORO BRAVO — Investment Intelligence & Paper Trading

Proyecto independiente de investigación bursátil y simulación de inversiones para:
- Acciones de Estados Unidos
- ETFs
- Acciones mexicanas (BMV/BIVA mediante símbolos de proveedor)
- Criptoactivos

## Qué incluye esta versión
- Dashboard web Next.js.
- API FastAPI.
- Proveedor de mercado Yahoo Finance mediante `yfinance` (requiere conexión a Internet; disponibilidad y cobertura dependen del proveedor).
- Screener técnico multi-horizonte con RSI, EMA, SMA, ATR, volumen relativo.
- Capa fundamental inicial cuando el proveedor publica datos (P/E, ROE, crecimiento, márgenes y flujo de efectivo).
- Ranking explicable con cobertura de datos y bloqueos.
- Crypto Signal Engine con decisiones LONG / SHORT / WAIT sobre 1D, 4H y 1H.
- Backtesting histórico paginado (6 meses–3 años) con costes, slippage y controles de no anticipación.
- Validación walk-forward con ventanas cronológicas no solapadas y Monte Carlo mediante bootstrap por bloques sobre operaciones fuera de muestra.
- Entrada, invalidación, stop-loss, objetivos 1R/2R y tamaño teórico con riesgo configurable.
- Binance Spot como proveedor principal de datos cripto públicos, con fallback OKX → Bybit mediante CCXT.
- Opportunity Scanner, señales y backtesting cripto comparten la misma prioridad de proveedor; cada resultado identifica la fuente efectiva.
- Paper trading persistente en SQLite para ejecución local.
- Controles de efectivo disponible y tenencia disponible.
- Migración SQL de referencia para Supabase.
- Pruebas automatizadas.

## Límites honestos
Esta versión es funcional como aplicación local de investigación y paper trading. No incluye ejecución real con broker. Yahoo Finance no es un feed institucional, puede retrasarse, limitar consultas o cambiar su cobertura. Los resultados del proveedor deben validarse antes de tomar decisiones. El ranking no es una probabilidad de ganancia ni asesoría financiera.

Los datos de demostración están deshabilitados por defecto. Si no hay datos disponibles, el sistema muestra el error y no convierte fixtures en cotizaciones reales.

**Despliegue público:** el dashboard y la API pueden publicarse gratuitamente, pero el plan gratuito de Render utiliza almacenamiento efímero para el backend. La base SQLite no debe considerarse persistente en la nube. Además, el paper trading multiusuario requiere autenticación y persistencia por usuario. Por seguridad, las órdenes paper quedan deshabilitadas en el despliegue público hasta completar esa integración; siguen disponibles para pruebas locales.

La migración Supabase incluida es un esquema de referencia. La aplicación 1.0.0 no está conectada aún a Supabase Auth ni utiliza esa migración automáticamente.

## Requisitos
- Python 3.11+
- Node.js 20.9+
- Conexión a Internet para consultas de mercado.

## Ejecutar backend — Windows PowerShell
```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
Documentación API: http://127.0.0.1:8000/docs

Crypto data providers:
- GET /market/providers (Binance Spot público como principal; OKX y Bybit como respaldo)

Crypto signals:
- GET /crypto/signal/BTC-USD?capital=10000&risk_pct=1
- GET /crypto/signals?capital=10000&risk_pct=1
- GET /crypto/backtest/BTC-USD?days=365&capital=10000&risk_pct=1&fee_pct=0.1&slippage_bps=5
- GET /crypto/validation/BTC-USD?days=1095&initial_window_days=365&test_window_days=90&simulations=1000&block_size=3

See [docs/BINANCE_PUBLIC_MARKET.md](docs/BINANCE_PUBLIC_MARKET.md) for the Binance public market connection. See [docs/CRYPTO_SIGNAL_ENGINE.md](docs/CRYPTO_SIGNAL_ENGINE.md) for entry rules, [docs/CRYPTO_BACKTESTING.md](docs/CRYPTO_BACKTESTING.md) for historical simulation methodology, and [docs/CRYPTO_WALK_FORWARD_MONTE_CARLO.md](docs/CRYPTO_WALK_FORWARD_MONTE_CARLO.md) for out-of-sample robustness validation.

## Ejecutar frontend
```powershell
cd frontend
npm install
# crear .env.local con NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
npm run dev
```
Abrir http://localhost:3000

## Pruebas
```powershell
cd backend
pytest -q
```

## Símbolos iniciales
- USA: AAPL, MSFT, NVDA, AMZN, GOOGL
- ETFs: SPY, QQQ, VTI, SCHD
- México: WALMEX.MX, FEMSAUBD.MX, CEMEXCPO.MX, GFNORTEO.MX
- Cripto: BTC-USD, ETH-USD, SOL-USD

Los tickers mexicanos pueden requerir ajuste según serie, listado y cobertura del proveedor.

## Próximas fases
1. Sustituir/añadir proveedores de datos con licencia contractual y SLA.
2. Integrar fundamentales oficiales SEC/XBRL y reportes BMV.
3. Validación de estrategia cripto con costes, walk-forward OOS y Monte Carlo por bloques.
4. Servicio de alertas y trabajos programados.
5. Autenticación multiusuario y despliegue seguro.
6. Conectar Supabase Auth, portafolios persistentes y ledger por usuario.
7. Evaluación de modelos IA con fuentes y trazabilidad.

Consulta [ROADMAP.md](ROADMAP.md), [ARCHITECTURE.md](ARCHITECTURE.md) y [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Fiabilidad de datos y estado operativo

- `GET /health/api`: liveness de FastAPI.
- `GET /health/market`: estado por proveedor (Yahoo Finance, Binance, OKX y Bybit), último dato válido, latencia y último error/código HTTP.
- `GET /health`: resumen combinado de API y mercado.
- Estados: `OK`, `DEGRADADO` y `CAIDO`. Si no hay observaciones de mercado desde el arranque, el mercado aparece como degradado y no se declara sano por defecto.
- `GET /scan`: usa TTL cache en proceso, reintentos con backoff+jitter, concurrencia global limitada (6 activos simultáneos) y timeout por activo (15 s). Responde con `COMPLETO`, `PARCIAL` o `SIN_OPORTUNIDADES`; si ningún activo pudo consultarse devuelve HTTP 503 con código `PROVIDER_UNAVAILABLE`.
- Los eventos JSON de proveedor se escriben a stdout con proveedor, símbolo, latencia, éxito/error, código HTTP y timestamp.
- El dashboard carga salud, scanner y ledger de forma independiente; el inicio de Render se comunica como “Servicio iniciando” y la conexión termina en CAÍDO cuando se agotan los reintentos.

Configuración operativa: consulta `.env.example` y [docs/OBSERVABILIDAD_DATOS.md](docs/OBSERVABILIDAD_DATOS.md).

**Persistencia cloud:** SQLite permanece como ledger local de desarrollo. En Render Free el filesystem es efímero y el ledger puede perderse al reiniciar, desplegar o apagar el servicio. No habilitar escritura pública. Postgres es la solución recomendada, pendiente de aprobación e implementación separada.


## Acceso privado y paper trading persistente con Supabase

La aplicación web usa Supabase Auth con enlace mágico y no permite registros desde el dashboard (shouldCreateUser: false). El backend valida cada bearer token contra Supabase Auth y exige que el UUID coincida con PAPER_ALLOWED_USER_ID. El ledger reside en PostgreSQL/Supabase y usa el token del usuario en cada RPC: no se requiere ni se acepta una clave service-role.

El nuevo ledger mantiene carteras separadas en MXN, USD y USDT, registra aportaciones simuladas, y ejecuta órdenes en una transacción PostgreSQL que bloquea la cuenta para evitar doble gasto o sobreventa. No convierte divisas automáticamente. La primera cartera inicia con 100,000 MXN virtuales; se pueden agregar saldos separados en USD o USDT.

Antes de habilitarlo, sigue docs/PAPER_TRADING_SUPABASE_SETUP.md. PAPER_TRADING_ENABLED debe permanecer false hasta aplicar la migración, crear el único usuario, activar su claim app_metadata.paper_trading_enabled=true y configurar los UUID/variables de Render. Las escrituras públicas no se habilitan automáticamente al desplegar este cambio.


Cuando `PAPER_TRADING_ENABLED=true` y existen las tres variables del backend, el middleware exige sesión válida y el UUID allowlisted para `/universe`, `/market/quote`, `/scan` y las rutas `/crypto/*`. Se mantienen públicas solo las rutas de liveness/health y el catálogo no sensible `/market/providers`; las rutas `/paper/*` aplican su propio control de sesión y RLS. Así la API de investigación queda privada al activar el ledger.
