# TORO BRAVO INTELLIGENCE

**Análisis cuantitativo de mercados cripto con inteligencia artificial explicable.**

TORO BRAVO INTELLIGENCE es una plataforma en desarrollo para analizar mercados de criptomonedas, convertir datos de mercado en métricas cuantitativas y presentar explicaciones comprensibles para apoyar decisiones informadas.

> **Estado actual:** reconstrucción pública en progreso. Ya existe un backend inicial y un dashboard web estático en desarrollo. La demo alojada todavía no se ha desplegado ni validado.

## Qué hace el proyecto

- Captura y normaliza datos OHLCV de mercados cripto.
- Calcula EMA 9/21/50/200, RSI(14), MACD(12,26,9) y volumen relativo.
- Genera un índice cuantitativo heurístico de 0 a 100 con desglose explicable.
- Separa los cálculos determinísticos de las explicaciones que posteriormente podrá generar IA.
- Mantiene el alcance inicial en análisis y paper trading; no ejecuta órdenes reales.

## Estado de módulos

| Módulo | Estado |
|---|---|
| Market Data Engine | Primera integración pública Binance/CCXT |
| Quantitative Engine | Indicadores y score inicial en reconstrucción |
| Dashboard web | Primera versión estática en construcción |
| Scanner multi-activo | Pendiente |
| Pattern Recognition | Pendiente |
| AI Intelligence (Qwen) | Pendiente de reintegración y pruebas |
| Strategy Engine | Pendiente |
| Risk Management | Pendiente |
| Backtesting | Pendiente |
| Paper Trading | Pendiente |
| Supabase persistence | Pendiente de reintegración y validación |

Consulta [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) para conocer qué está implementado y qué no se ha validado todavía.

## Arquitectura prevista

- **Backend:** Python + FastAPI.
- **Frontend:** HTML/CSS/JavaScript estático para la primera demo; la arquitectura futura contempla Next.js + TypeScript.
- **Datos de mercado:** CCXT / Binance, sujeto a disponibilidad y términos del proveedor.
- **Persistencia:** Supabase / PostgreSQL, todavía no integrado en esta reconstrucción.
- **IA:** Ollama + Qwen como capa de explicación opcional, no como motor de cálculo.

Consulta [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) y [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Ejecutar el backend localmente

Requiere Python 3.11 o superior.

Desde la raíz del repositorio:

```bash
python -m venv .venv
```

Activa el entorno virtual y ejecuta:

```bash
python -m pip install -r backend/requirements.txt
pytest -c backend/pytest.ini
uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

API: http://127.0.0.1:8000  
Documentación interactiva: http://127.0.0.1:8000/docs

Endpoints iniciales:

- GET /health
- GET /api/v1/market/ohlcv?symbol=BTC%2FUSDT&timeframe=4h&limit=300
- GET /api/v1/analysis?symbol=BTC%2FUSDT&timeframe=4h&limit=300

## Puntuación cuantitativa

El score es un **índice heurístico normalizado**, no una probabilidad, tasa de acierto, pronóstico ni garantía. El resultado muestra sus componentes y reglas; cualquier ajuste deberá estar acompañado de pruebas.

## Publicación gratuita

El repositorio es público. Se está preparando un despliegue gratuito de la API y del dashboard mediante Render. El plan gratuito de la API puede suspender el proceso por inactividad y tardar en despertar; no es una infraestructura de producción. Consulta [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Seguridad

- Nunca publiques archivos .env, tokens, contraseñas ni claves privadas.
- La API inicial usa endpoints públicos de mercado y no necesita claves de Binance.
- No coloques claves de servicio de Supabase en el navegador.
- El archivo .env.example contiene únicamente nombres y valores de ejemplo.
- No se habilita ejecución de órdenes reales.

## Aviso

Software de análisis en desarrollo. No constituye asesoría financiera y no garantiza resultados. No tomes decisiones de inversión basándote únicamente en este sistema.

## Licencia

La licencia todavía no está definida. La visibilidad pública del repositorio no concede por sí sola permisos de reutilización o redistribución.
