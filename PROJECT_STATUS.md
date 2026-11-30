# Estado de entrega — TORO BRAVO 1.0.0

## Recuperación verificada
- Código fuente recuperado del paquete TORO_BRAVO_1.0.0.zip.
- Backend FastAPI y frontend Next.js restaurados en la rama restore/toro-bravo-1.0.0.
- Universo multi-mercado de 22 instrumentos: acciones USA, ETFs, acciones mexicanas y criptoactivos.
- Adaptador Yahoo Finance mediante yfinance.
- Indicadores técnicos y scoring multi-factor con cobertura y bloqueos.
- Paper ledger SQLite con validaciones de efectivo y tenencias.
- Dashboard Next.js.
- Migración SQL de referencia para PostgreSQL/Supabase.
- Pruebas Python: 7 pasaron localmente al inspeccionar el ZIP original.
- Compilación Python compileall: correcta.

## Incluido en la entrega original
- API REST.
- Universo multi-mercado.
- Adaptador Yahoo Finance.
- Cálculo de indicadores y scoring.
- Ranking por horizonte.
- Paper ledger persistente local.
- Validación de efectivo y tenencias.
- Dashboard Next.js conectado a API.
- Migración inicial PostgreSQL/Supabase.
- Pruebas de scoring y órdenes.

## No afirmar como terminado
- Cotizaciones institucionales en tiempo real: no garantizadas por Yahoo Finance.
- Fundamentales completos y auditados: solo los campos publicados por el proveedor.
- Backtesting profesional con walk-forward y costes por bolsa.
- Agentes IA y análisis de noticias.
- Despliegue cloud, autenticación y multiusuario.
- Valoración DCF y consolidación FX.
- Ejecución con broker real: fuera de alcance y deshabilitada.
- Persistencia durable del ledger SQLite en Render Free.
- Uso multiusuario y autenticado de paper trading.

## Despliegue público
- Frontend: Next.js con static export a Render Static Site.
- Backend: FastAPI en Render Web Service.
- Yahoo Finance/yfinance es el proveedor de esta versión.
- CORS restringido al dominio del dashboard.
- Escrituras paper deshabilitadas en Render hasta habilitar autenticación/persistencia por usuario.

## Criterio de aceptación siguiente
1. Pruebas backend en GitHub Actions pasan.
2. Build estático Next.js pasa.
3. Health API y endpoint universe responden en Render.
4. El dashboard se comunica con API sin errores CORS.
5. Verificar un grupo de símbolos por mercado desde el entorno de Render.
6. Completar Supabase Auth, persistencia por usuario y controles de paper antes de habilitar operaciones de escritura públicas.
