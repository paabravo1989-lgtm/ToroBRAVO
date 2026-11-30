# TORO BRAVO — Arquitectura

## Capas
1. Next.js: dashboard, screener, fichas de activos, paper portfolio.
2. FastAPI: API de mercado, scoring, riesgo, órdenes simuladas.
3. Market adapter: yfinance hoy; adaptadores adicionales detrás de la misma interfaz.
4. SQLite local para MVP; migración PostgreSQL/Supabase incluida para despliegue.
5. Motor de scoring: factores transparentes, pesos por horizonte, cobertura y bloqueos.
6. Paper engine: ledger de efectivo y órdenes; posiciones derivadas de fills simulados.

## Principios
- Nunca etiquetar datos sintéticos como datos reales.
- Cada snapshot informa proveedor, timestamp, moneda y condición demo.
- Señal, recomendación y orden simulada son conceptos distintos.
- Paper trading separado de cualquier broker real.
- Las órdenes solo se aceptan con precio verificable y controles de efectivo/tenencia.
- No usar información posterior al timestamp de decisión en backtests.
- FX y moneda original se conservan; no comparar MXN con USD sin conversión fechada.

## Ranking
Ponderaciones de referencia: fundamentales 25, valoración 20, tendencia 20,
crecimiento 15, momentum/volumen 10, sentimiento 5, riesgo 5. Si faltan factores,
el score se normaliza sobre los factores disponibles y reporta cobertura.
Cobertura insuficiente bloquea la decisión. No es probabilidad de éxito.

## Horizontes
- SWING: datos diarios, EMA20/50, RSI, ATR y volumen.
- MEDIUM: tendencia diaria/semanal, SMA200 y fundamentales disponibles.
- LONG: fundamentales, SMA200 y tendencia de largo plazo.

## Seguridad y despliegue
- No incluir claves privadas en variables NEXT_PUBLIC_*.
- No existe endpoint de ejecución real con broker.
- Para Supabase, aplicar RLS y usar service role solo en backend.
- SQLite es una persistencia local de MVP. En Render Free el sistema de archivos es efímero; no usarlo como ledger cloud permanente.
- No exponer paper trading compartido sin autenticación. La escritura paper queda bloqueada en el despliegue público hasta integrar cuentas de usuario y persistencia por usuario.
