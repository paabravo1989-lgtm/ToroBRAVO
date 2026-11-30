# TORO BRAVO INTELLIGENCE

**Análisis cuantitativo de mercados cripto con inteligencia artificial explicable.**

TORO BRAVO INTELLIGENCE es un proyecto en desarrollo para analizar mercados de criptomonedas, convertir datos de mercado en métricas cuantitativas y presentar explicaciones comprensibles para apoyar decisiones informadas.

> **Estado del proyecto:** reconstrucción y desarrollo inicial. Este repositorio acaba de ser inicializado; todavía no contiene una versión ejecutable ni representa un sistema listo para producción.

## Objetivo

Construir una plataforma modular que separe claramente:

- **Datos:** captura, normalización y validación de datos de mercado.
- **Cuantificación:** indicadores técnicos, métricas y puntuaciones determinísticas.
- **Inteligencia artificial:** explicación de resultados calculados por el motor cuantitativo; el modelo no debe inventar precios ni sustituir los cálculos.
- **Riesgo y simulación:** reglas de riesgo, backtesting y paper trading.
- **Presentación:** panel web para explorar el mercado, señales, análisis y resultados.

## Principios del proyecto

1. **Crypto-only:** el alcance inicial se concentra en mercados de criptomonedas.
2. **Paper trading:** las operaciones serán simuladas. No se implementará ejecución de órdenes reales como parte del alcance inicial.
3. **Explicabilidad:** cada puntuación debe poder rastrearse hasta sus datos, indicadores y reglas.
4. **Separación de responsabilidades:** los cálculos cuantitativos son la fuente de verdad; la IA explica, resume y contextualiza.
5. **Seguridad:** ninguna clave, token, contraseña o credencial debe publicarse en el repositorio.
6. **Validación:** los resultados deben probarse con datos reproducibles antes de presentarse como señales confiables.

## Arquitectura objetivo

| Componente | Responsabilidad |
|---|---|
| Market Data Engine | Obtener y normalizar datos de mercado |
| Quantitative Engine | Calcular indicadores, métricas y score |
| Scanner | Explorar pares y temporalidades |
| Pattern Recognition | Identificar patrones bajo reglas explícitas |
| AI Intelligence | Explicar resultados sin reemplazar el cálculo |
| Strategy Engine | Evaluar reglas de estrategia |
| Risk Management | Definir límites y controles de riesgo |
| Backtesting | Evaluar estrategias con datos históricos |
| Paper Trading | Simular operaciones y registrar resultados |
| Web Dashboard | Mostrar análisis, métricas y trazabilidad |

## Stack tecnológico previsto

- **Backend:** Python + FastAPI.
- **Frontend:** Next.js + TypeScript.
- **Datos de mercado:** CCXT / Binance, sujeto a validación de disponibilidad y términos de uso.
- **Persistencia:** Supabase / PostgreSQL.
- **IA local:** Ollama con modelos Qwen, como opción de explicación en entorno local.

La disponibilidad de servicios externos, modelos y proveedores puede cambiar. Las integraciones se documentarán y validarán durante el desarrollo.

## Estructura prevista

```text
ToroBRAVO/
├── backend/
├── frontend/
├── docs/
├── scripts/
├── tests/
├── .env.example
├── .gitignore
└── README.md
```

La estructura se incorporará por etapas; no implica que esos módulos ya estén implementados.

## Estado y prioridades

Consulta [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) para distinguir antecedentes técnicos, trabajo pendiente y criterios de aceptación.

Consulta [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) para la arquitectura objetivo y los límites entre componentes.

## Seguridad y configuración

- No subir archivos `.env`, credenciales ni claves privadas.
- Usar variables de entorno y secretos de la plataforma de despliegue.
- Mantener los endpoints y permisos de Supabase con privilegios mínimos.
- No colocar claves de Binance con permisos de trading o retiro en una aplicación de análisis.
- Revisar dependencias y cambios antes de publicar.

## Aviso

Este software es una herramienta de análisis y simulación en desarrollo. No constituye asesoría financiera, no garantiza resultados y no debe usarse como única base para tomar decisiones de inversión.

## Licencia

La licencia aún no ha sido definida. Hasta que se agregue una licencia, no debe asumirse que el código puede reutilizarse, modificarse o redistribuirse libremente.
