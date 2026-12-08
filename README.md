# Voz Profesional

Plataforma web que conecta a trabajadores independientes informales de Barranquilla con las personas que necesitan sus servicios. Proyecto académico PIN III, Institución Universitaria de Barranquilla.

- Sitio publicado: https://project-live-14x4.onrender.com
- Servidor: FastAPI (Python 3.12) · Base de datos: PostgreSQL (Neon) · Interfaz: SvelteKit, ya compilada en `app/frontend_dist` · Despliegue: Render

## Funciones

- Registro con foto y ubicación en el mapa; toda cuenta nace como **Cliente**.
- Publicación de servicios con aprobación del administrador; al aprobar el primero, la cuenta pasa a **Trabajador**.
- Búsqueda, filtros por categoría y mapa público sin datos privados.
- Solicitudes, atención y cierre del servicio.
- Pago directo por Nequi o llave Bancolombia, confirmado en dos pasos (la plataforma no maneja dinero).
- Calificaciones, denuncias y reportes de errores en formularios.
- Panel de administrador: estadísticas, usuarios, aprobaciones, denuncias, cambio de contraseña asistido y registro de errores.

## Control de acceso por roles y módulos

Cada funcionalidad es un **módulo** (tabla `modulo`) y cada **rol** (tabla `rol`) tiene asignados sus módulos (tabla `modulo_por_rol`). Los endpoints protegidos piden un módulo con `requerir_modulo(...)` (ver `app/api/deps.py` y `app/crud/crud_modulo.py`). Los roles, módulos y asignaciones se crean solos al arrancar el servidor.

| Módulo | Cliente | Trabajador | Administrador |
|---|:-:|:-:|:-:|
| `explorar_servicios` | ✓ | ✓ | ✓ |
| `solicitar_servicios` | ✓ | ✓ | ✓ |
| `publicar_servicios` | ✓ | ✓ | ✓ |
| `gestionar_solicitudes` |  | ✓ | ✓ |
| `panel_administrador` |  |  | ✓ |

## Seguridad

Contraseñas cifradas con bcrypt, sesiones con tokens JWT, límite de intentos de inicio de sesión, verificación del tipo real de las imágenes subidas y tratamiento de datos personales según la Ley 1581 de 2012.

## Ejecutar en local

```bash
python -m venv venv && venv\Scripts\activate      # en Linux/Mac: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                             # y poner DATABASE_URL y SECRET_KEY
uvicorn app.main:app --reload
```

Scripts útiles: `python -m app.scripts.crear_admin` (crea el administrador) y `python -m app.scripts.poblar_datos_prueba` (datos de demostración).

## Pruebas automáticas

76 pruebas recorren el flujo completo con los tres roles. Necesitan una base PostgreSQL **solo para pruebas** (se borra al empezar):

```bash
pip install -r requirements-dev.txt
set TEST_DATABASE_URL=postgresql://usuario:clave@localhost/voz_pruebas   # en Linux/Mac: export
pytest
```
