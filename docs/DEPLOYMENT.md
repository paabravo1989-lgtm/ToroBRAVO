# Publicación gratuita

## Arquitectura de publicación propuesta

- Repositorio público: GitHub, como código fuente y control de versiones.
- API: Render Web Service en el plan Free.
- Dashboard: Render Static Site en el plan Free.
- Datos de mercado: Binance public endpoints vía CCXT.
- Persistencia: Supabase existente, cuando se reintegre y vuelva a validarse.

## Importante sobre el plan gratuito

Render permite publicar servicios web y sitios estáticos en el plan gratuito. Los servicios web gratuitos se suspenden tras 15 minutos sin tráfico y la siguiente petición puede tardar aproximadamente un minuto en reactivarlos. El almacenamiento local del servicio es efímero. El plan gratuito también tiene límites de horas de instancia, ancho de banda y minutos de compilación. Es adecuado para una demo o proyecto personal, no para producción crítica.

No crear una base de datos Postgres de Render para datos persistentes del proyecto: las bases Postgres gratuitas tienen fecha de expiración. La persistencia de la aplicación se integrará posteriormente con el proyecto Supabase existente.

## Despliegue con Blueprint

1. Inicia sesión en Render y conecta tu cuenta de GitHub.
2. Selecciona New +, Blueprint.
3. Elige el repositorio público paabravo1989-lgtm/ToroBRAVO.
4. Render leerá render.yaml y propondrá crear la API y el dashboard.
5. Revisa que ambos servicios utilicen el plan Free.
6. Ejecuta el despliegue.
7. Cuando termine, abre primero la URL del dashboard.
8. Prueba BTC/USDT en 4h y comprueba el estado de la conexión a la API.

El dashboard obtiene la dirección pública de la API mediante una referencia entre servicios de Render. No se requiere insertar una URL ni una clave secreta en el código.

## Límites y seguridad

- No agregues secretos a render.yaml ni a archivos del repositorio.
- La API inicial solo consulta datos públicos y permite peticiones GET.
- No hay endpoints de ejecución de órdenes.
- El servicio gratuito puede despertar lentamente tras la inactividad.
- No usar esta infraestructura gratuita como sistema de trading ni como servicio crítico.

## Recursos oficiales

- Render Free: https://render.com/docs/free
- Render Blueprints: https://render.com/docs/blueprint-spec
- Primer despliegue: https://render.com/docs/your-first-deploy
