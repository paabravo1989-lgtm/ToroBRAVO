# Estado del proyecto

Actualizado: 30 de noviembre de 2026

## Repositorio

- Repositorio: paabravo1989-lgtm/ToroBRAVO.
- Visibilidad: público.
- Rama principal: main.
- El repositorio estaba vacío al iniciar esta recuperación.

## Contexto del proyecto anterior

El desarrollo local anterior fue descrito como un backend FastAPI y frontend Next.js/TypeScript. Se reportaron pruebas previas para BTC/USDT en 4h con EMA 9/21/50/200, RSI, MACD, volumen relativo y puntuación heurística. También se trabajó con Ollama/Qwen y se creó un proyecto Supabase.

Estos antecedentes conservan las decisiones y pruebas informadas durante el trabajo anterior; no demuestran que el código fuente original haya sido recuperado. No se encontró el código anterior en los repositorios de GitHub accesibles durante la revisión.

## Reconstrucción publicada

- FastAPI con endpoint de salud.
- Adaptador de datos públicos Binance mediante CCXT.
- Endpoint OHLCV.
- Endpoint de análisis técnico.
- EMA 9/21/50/200, RSI(14), MACD(12,26,9) y volumen relativo.
- Score heurístico normalizado 0-100 y desglose visible de componentes.
- Pruebas unitarias iniciales.
- Plantilla .env.example y .gitignore.
- Dashboard estático inicial en construcción.
- Configuración de despliegue gratuito Render en preparación.

## Validación pendiente

Aunque el código está publicado, todavía no se ha ejecutado el conjunto de pruebas en un entorno limpio ni se ha comprobado una llamada en vivo al proveedor de datos. El despliegue público tampoco está activo hasta completar el proceso de conexión de Render y verificar las URLs.

- Re-run pytest after subsequent backend changes.
- Verificar /health.
- Verificar datos OHLCV y análisis en vivo de Binance.
- Validar el dashboard contra la API desplegada.
- Revisar la configuración CORS.
- Revisar historial para confirmar que no se incluyeron secretos.
- Reintegration of Supabase persistence and policies.
- Reintegrar Ollama/Qwen como explicación de resultados.
- Crear Scanner, Pattern Recognition, Strategy, Risk, Backtesting y Paper Trading.

## Criterios para declarar la primera demo lista

1. Pruebas automatizadas pasan.
2. La API devuelve datos de mercado y análisis correctos.
3. La escala 0-100 coincide con el desglose de componentes.
4. El dashboard consume la API sin errores CORS.
5. Los secretos permanecen fuera del repositorio.
6. API y dashboard están accesibles mediante URLs públicas.
7. La latencia de arranque en plan gratuito está documentada.
