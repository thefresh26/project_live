"""Pruebas de flujo completo de Voz Profesional con los tres roles.

Cada prueba es un paso del recorrido real de la plataforma (registro,
publicación, aprobación, solicitud, pago, calificación, denuncias, panel de
administración y control de acceso por módulos) y se ejecutan en orden,
compartiendo el estado del paso anterior, igual que lo haría un usuario.
"""

import os
import struct
import zlib

import pytest

PASOS = []
E = {}  # estado compartido entre pasos


def paso(nombre):
    def registrar(fn):
        PASOS.append((nombre, fn))
        return fn

    return registrar


def png():
    def bloque(tipo, datos):
        return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", zlib.crc32(tipo + datos) & 0xFFFFFFFF)

    return (
        b"\x89PNG\r\n\x1a\n"
        + bloque(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + bloque(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
        + bloque(b"IEND", b"")
    )


CLAVE = "Clave12345"


def registro(c, nombre, cedula, foto=False, **extra):
    datos = dict(
        nombre=nombre, apellido="Prueba", correo=f"{nombre.lower()}@test.com", contrasena=CLAVE,
        cedula=cedula, celular="3001234567", ciudad="Barranquilla", direccion="Cra 1 # 2-3",
        latitud="10.96", longitud="-74.79",
    )
    datos.update(extra)
    archivos = {"foto": ("f.png", png(), "image/png")} if foto else None
    return c.post("/api/v1/auth/registro", data=datos, files=archivos)


def login(c, correo, clave=CLAVE):
    return c.post("/api/v1/auth/login", json={"correo": correo, "contrasena": clave})


def cab(c, correo, clave=CLAVE):
    return {"Authorization": "Bearer " + login(c, correo, clave).json()["access_token"]}


@pytest.fixture(scope="module")
def c():
    from fastapi.testclient import TestClient

    from app.db.base import Base
    from app.db.session import engine
    from app.main import app

    Base.metadata.drop_all(bind=engine)
    with TestClient(app) as cliente:
        yield cliente


# ---------------------------------------------------------------- públicos
@paso("categorías iniciales sembradas")
def _(c):
    assert len(c.get("/api/v1/categorias").json()) >= 40


@paso("roles y módulos sembrados")
def _(c):
    from app.crud import crud_modulo
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        roles = {f["rol"]: f["modulos"] for f in crud_modulo.matriz(db)}
    finally:
        db.close()
    assert set(roles) >= {"Cliente", "Trabajador", "Administrador"}
    assert "panel_administrador" in roles["Administrador"] and "panel_administrador" not in roles["Cliente"]
    assert "gestionar_solicitudes" in roles["Trabajador"] and "gestionar_solicitudes" not in roles["Cliente"]


@paso("sin servicios públicos al inicio")
def _(c):
    assert c.get("/api/v1/servicios").json() == []


@paso("página de inicio responde")
def _(c):
    r = c.get("/")
    assert r.status_code == 200


# ---------------------------------------------------------------- registro
@paso("registro con foto de perfil")
def _(c):
    r = registro(c, "Trabajadora", "111", foto=True)
    assert r.status_code == 201, r.text
    E["foto"] = r.json()["foto_url"]


@paso("la foto subida es accesible")
def _(c):
    assert E["foto"] and c.get(E["foto"]).status_code == 200


@paso("registro de cliente")
def _(c):
    assert registro(c, "Cliente", "222").status_code == 201


@paso("toda cuenta nueva nace como cliente")
def _(c):
    me = c.get("/api/v1/auth/me", headers=cab(c, "trabajadora@test.com")).json()
    assert "gestionar_solicitudes" not in me["modulos"] and "publicar_servicios" in me["modulos"]


@paso("correo duplicado rechazado")
def _(c):
    assert registro(c, "Trabajadora", "333").status_code == 400


@paso("cédula duplicada rechazada")
def _(c):
    assert registro(c, "Otro", "111").status_code == 400


@paso("contraseña corta rechazada")
def _(c):
    assert registro(c, "Corta", "444", contrasena="123").status_code == 422


@paso("archivo que no es imagen rechazado")
def _(c):
    r = c.post(
        "/api/v1/auth/registro",
        data=dict(nombre="a", apellido="b", correo="falsa@test.com", contrasena=CLAVE, cedula="555",
                  celular="1", ciudad="x", direccion="y"),
        files={"foto": ("f.png", b"no es una imagen", "image/png")},
    )
    assert r.status_code == 400


# ---------------------------------------------------------------- sesión
@paso("login con contraseña incorrecta")
def _(c):
    assert login(c, "cliente@test.com", "mala").status_code == 401


@paso("login correcto entrega token")
def _(c):
    E["hw"], E["hc"] = cab(c, "trabajadora@test.com"), cab(c, "cliente@test.com")
    assert E["hw"] and E["hc"]


@paso("perfil de la sesión (/auth/me)")
def _(c):
    me = c.get("/api/v1/auth/me", headers=E["hc"]).json()
    E["id_cliente"], E["rol_cliente"] = me["id"], me["id_rol"]
    assert me["correo"] == "cliente@test.com"


@paso("sin token no hay acceso")
def _(c):
    assert c.get("/api/v1/auth/me").status_code in (401, 403)


@paso("token inválido rechazado")
def _(c):
    assert c.get("/api/v1/auth/me", headers={"Authorization": "Bearer x"}).status_code == 401


@paso("guardar dato de pago Nequi")
def _(c):
    r = c.patch("/api/v1/auth/datos-pago", headers=E["hw"], json={"datos_pago": "Nequi 3001234567"})
    assert r.json()["datos_pago"] == "Nequi 3001234567"


@paso("olvidé mi contraseña no revela si el correo existe")
def _(c):
    a = c.post("/api/v1/auth/olvide-contrasena", json={"correo": "noexiste@test.com"})
    assert a.status_code == 200 and "Si ese correo" in a.json()["mensaje"]


@paso("enlace de restablecimiento inválido")
def _(c):
    r = c.post("/api/v1/auth/restablecer-contrasena", json={"token": "x", "nueva_contrasena": CLAVE})
    assert r.status_code == 400


@paso("enlace de verificación inválido")
def _(c):
    assert c.post("/api/v1/auth/verificar-correo", json={"token": "x"}).status_code == 400


@paso("verificación de correo con enlace válido")
def _(c):
    from app.crud import crud_email_verification
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        token = crud_email_verification.crear_token(db, E["id_cliente"]).token
    finally:
        db.close()
    assert c.post("/api/v1/auth/verificar-correo", json={"token": token}).status_code == 200
    assert c.get("/api/v1/auth/me", headers=E["hc"]).json()["correo_verificado"] is True


# ---------------------------------------------------------------- admin
@paso("crear administrador de pruebas")
def _(c):
    from app.core.security import hash_password
    from app.crud import crud_usuario
    from app.db.session import SessionLocal
    from app.models.usuario import Usuario

    db = SessionLocal()
    try:
        rol = crud_usuario.obtener_o_crear_rol_administrador(db)
        db.add(Usuario(correo="admin@test.com", contrasena=hash_password(CLAVE), nombre="Admin", apellido="Pruebas",
                       cedula="999", celular="1", ciudad="B", direccion="-", id_rol=rol.id, correo_verificado=True))
        db.commit()
    finally:
        db.close()
    E["ha"] = cab(c, "admin@test.com")
    assert "panel_administrador" in c.get("/api/v1/auth/me", headers=E["ha"]).json()["modulos"]


@paso("cliente no entra al panel de administrador")
def _(c):
    assert c.get("/api/v1/admin/usuarios", headers=E["hc"]).status_code == 403


@paso("matriz de roles y módulos en el panel")
def _(c):
    roles = {f["rol"] for f in c.get("/api/v1/admin/roles", headers=E["ha"]).json()}
    assert {"Cliente", "Trabajador", "Administrador"} <= roles


# ---------------------------------------------------------------- servicios
@paso("publicar un servicio queda pendiente")
def _(c):
    r = c.post("/api/v1/servicios", headers=E["hw"], data={
        "id_categoria": "1", "titulo": "Plomería express", "descripcion": "Arreglo fugas",
        "precio_desde": "40000", "disponibilidad": "Fines de semana"})
    assert r.status_code == 201 and r.json()["estado"] == "pendiente"
    E["sid"] = r.json()["id"]


@paso("precio negativo rechazado")
def _(c):
    r = c.post("/api/v1/servicios", headers=E["hw"], data={"id_categoria": "1", "titulo": "x", "precio_desde": "-5"})
    assert r.status_code == 422


@paso("categoría inexistente rechazada")
def _(c):
    r = c.post("/api/v1/servicios", headers=E["hw"], data={"id_categoria": "99999", "titulo": "x"})
    assert r.status_code == 400


@paso("servicio pendiente no es público")
def _(c):
    assert c.get(f"/api/v1/servicios/{E['sid']}").status_code == 404


@paso("servicio pendiente no aparece en la lista pública")
def _(c):
    assert all(s["id"] != E["sid"] for s in c.get("/api/v1/servicios").json())


@paso("el dueño ve su servicio pendiente")
def _(c):
    assert any(s["id"] == E["sid"] for s in c.get("/api/v1/servicios/mios", headers=E["hw"]).json())


@paso("no se puede solicitar un servicio pendiente")
def _(c):
    assert c.post(f"/api/v1/servicios/{E['sid']}/solicitar", headers=E["hc"], json={}).status_code == 404


@paso("no se puede calificar un servicio pendiente")
def _(c):
    r = c.post(f"/api/v1/servicios/{E['sid']}/calificaciones", json={"nombre_cliente": "x", "puntuacion": 5})
    assert r.status_code == 404


@paso("el administrador ve los pendientes")
def _(c):
    assert any(s["id"] == E["sid"] for s in c.get("/api/v1/admin/servicios/pendientes", headers=E["ha"]).json())


@paso("el administrador aprueba el servicio")
def _(c):
    assert c.patch(f"/api/v1/admin/servicios/{E['sid']}/aprobar", headers=E["ha"]).json()["estado"] == "aprobado"


@paso("al aprobar, la cuenta asciende a trabajador")
def _(c):
    me = c.get("/api/v1/auth/me", headers=E["hw"]).json()
    E["id_trabajador"] = me["id"]
    assert me["id_rol"] != E["rol_cliente"] and "gestionar_solicitudes" in me["modulos"]


@paso("el administrador rechaza con motivo")
def _(c):
    otro = c.post("/api/v1/servicios", headers=E["hw"], data={"id_categoria": "2", "titulo": "Incompleto"}).json()
    r = c.patch(f"/api/v1/admin/servicios/{otro['id']}/rechazar", headers=E["ha"], json={"motivo": "Falta precio"})
    assert r.json()["estado"] == "rechazado" and r.json()["motivo_rechazo"] == "Falta precio"


@paso("servicio aprobado es público")
def _(c):
    assert c.get(f"/api/v1/servicios/{E['sid']}").status_code == 200


@paso("filtro por categoría")
def _(c):
    servicios = c.get("/api/v1/servicios?id_categoria=1").json()
    assert servicios and all(s["id_categoria"] == 1 for s in servicios)


@paso("mapa público sin datos privados")
def _(c):
    mapa = c.get("/api/v1/trabajadores/mapa").json()
    assert mapa and not any(k in mapa[0] for k in ("correo", "cedula", "celular", "direccion"))


@paso("trabajadores destacados")
def _(c):
    assert any(t["id"] == E["id_trabajador"] for t in c.get("/api/v1/trabajadores/destacados").json())


# ---------------------------------------------------------------- solicitud y pago
@paso("no se puede solicitar el propio servicio")
def _(c):
    assert c.post(f"/api/v1/servicios/{E['sid']}/solicitar", headers=E["hw"], json={}).status_code == 400


@paso("el cliente solicita el servicio")
def _(c):
    r = c.post(f"/api/v1/servicios/{E['sid']}/solicitar", headers=E["hc"], json={"mensaje": "¿Puede el sábado?"})
    assert r.status_code == 201
    E["qid"] = r.json()["id"]


@paso("el trabajador ve la solicitud con el contacto")
def _(c):
    s = next(s for s in c.get("/api/v1/solicitudes/mias", headers=E["hw"]).json() if s["id"] == E["qid"])
    assert s["correo_cliente"] == "cliente@test.com"


@paso("el cliente ve su solicitud")
def _(c):
    assert any(s["id"] == E["qid"] for s in c.get("/api/v1/solicitudes/mias-hechas", headers=E["hc"]).json())


@paso("un cliente no puede atender solicitudes (módulo)")
def _(c):
    assert c.patch(f"/api/v1/solicitudes/{E['qid']}/atender", headers=E["hc"]).status_code == 403


@paso("el trabajador atiende la solicitud")
def _(c):
    assert c.patch(f"/api/v1/solicitudes/{E['qid']}/atender", headers=E["hw"]).json()["atendida"] is True


@paso("no se reporta pago antes de completar")
def _(c):
    assert c.patch(f"/api/v1/solicitudes/{E['qid']}/reportar-pago", headers=E["hc"]).status_code == 400


@paso("completar genera el cobro por el precio")
def _(c):
    r = c.patch(f"/api/v1/solicitudes/{E['qid']}/completar", headers=E["hw"]).json()
    assert r["estado_pago"] == "pendiente" and r["monto_pago"] == 40000


@paso("no se puede completar dos veces")
def _(c):
    assert c.patch(f"/api/v1/solicitudes/{E['qid']}/completar", headers=E["hw"]).status_code == 400


@paso("el cliente ve el Nequi del trabajador")
def _(c):
    s = next(s for s in c.get("/api/v1/solicitudes/mias-hechas", headers=E["hc"]).json() if s["id"] == E["qid"])
    assert s["datos_pago_trabajador"] == "Nequi 3001234567"


@paso("no se confirma un pago no reportado")
def _(c):
    assert c.patch(f"/api/v1/solicitudes/{E['qid']}/confirmar-pago", headers=E["hw"]).status_code == 400


@paso("el cliente marca ya pagué")
def _(c):
    assert c.patch(f"/api/v1/solicitudes/{E['qid']}/reportar-pago", headers=E["hc"]).json()["estado_pago"] == "reportado"


@paso("el trabajador confirma el pago")
def _(c):
    r = c.patch(f"/api/v1/solicitudes/{E['qid']}/confirmar-pago", headers=E["hw"])
    assert r.json()["estado_pago"] == "confirmado"


# ---------------------------------------------------------------- calificación, denuncia, reporte
@paso("calificar el servicio")
def _(c):
    r = c.post(f"/api/v1/servicios/{E['sid']}/calificaciones",
               json={"nombre_cliente": "Cliente", "puntuacion": 5, "comentario": "Excelente"})
    assert r.status_code == 201


@paso("puntuación fuera de rango rechazada")
def _(c):
    r = c.post(f"/api/v1/servicios/{E['sid']}/calificaciones", json={"nombre_cliente": "x", "puntuacion": 9})
    assert r.status_code == 422


@paso("promedio de calificaciones")
def _(c):
    s = c.get(f"/api/v1/servicios/{E['sid']}").json()
    assert s["calificacion_promedio"] == 5 and s["total_calificaciones"] == 1


@paso("denunciar a un trabajador")
def _(c):
    r = c.post(f"/api/v1/trabajadores/{E['id_trabajador']}/denuncias", headers=E["hc"],
               json={"motivo": "No llegó", "id_servicio": E["sid"]})
    assert r.status_code == 201
    E["did"] = r.json()["id"]


@paso("nadie se denuncia a sí mismo")
def _(c):
    r = c.post(f"/api/v1/trabajadores/{E['id_trabajador']}/denuncias", headers=E["hw"], json={"motivo": "x"})
    assert r.status_code == 400


@paso("el dueño reporta un error en su formulario")
def _(c):
    r = c.post(f"/api/v1/servicios/{E['sid']}/reportar-error", headers=E["hw"], json={"descripcion": "Precio mal"})
    assert r.status_code == 201
    E["rid"] = r.json()["id"]


@paso("otro usuario no puede reportar ese formulario")
def _(c):
    r = c.post(f"/api/v1/servicios/{E['sid']}/reportar-error", headers=E["hc"], json={"descripcion": "x"})
    assert r.status_code == 403


# ---------------------------------------------------------------- panel de administración
@paso("estadísticas del panel")
def _(c):
    st = c.get("/api/v1/admin/estadisticas", headers=E["ha"]).json()
    assert st["solicitudes_totales"] == 1 and st["denuncias_trabajador_pendientes"] == 1
    assert st["formularios_aprobados"] == 1 and st["formularios_rechazados"] == 1


@paso("resolver reporte de formulario")
def _(c):
    r = c.patch(f"/api/v1/admin/reportes-formulario/{E['rid']}/resolver", headers=E["ha"], json={"resolucion": "Corregido"})
    assert r.json()["estado"] == "resuelto"


@paso("resolver denuncia")
def _(c):
    r = c.patch(f"/api/v1/admin/denuncias-trabajador/{E['did']}/resolver", headers=E["ha"],
                json={"resolucion": "Advertencia", "accion": "ninguna"})
    assert r.json()["estado"] == "resuelta"


@paso("lista de usuarios")
def _(c):
    correos = {u["correo"] for u in c.get("/api/v1/admin/usuarios", headers=E["ha"]).json()}
    assert {"cliente@test.com", "trabajadora@test.com", "admin@test.com"} <= correos


@paso("el administrador asigna una contraseña nueva")
def _(c):
    r = c.patch(f"/api/v1/admin/usuarios/{E['id_cliente']}/contrasena", headers=E["ha"], json={"contrasena": "NuevaClave1"})
    assert r.status_code == 204 and login(c, "cliente@test.com", "NuevaClave1").status_code == 200


@paso("desactivar una cuenta")
def _(c):
    assert c.patch(f"/api/v1/admin/usuarios/{E['id_cliente']}/desactivar", headers=E["ha"]).json()["activo"] is False


@paso("una cuenta desactivada no inicia sesión")
def _(c):
    assert login(c, "cliente@test.com", "NuevaClave1").status_code == 403


@paso("reactivar la cuenta")
def _(c):
    assert c.patch(f"/api/v1/admin/usuarios/{E['id_cliente']}/reactivar", headers=E["ha"]).json()["activo"] is True


@paso("crear un usuario desde el panel")
def _(c):
    r = c.post("/api/v1/admin/usuarios", headers=E["ha"], json=dict(
        nombre="N", apellido="U", correo="nuevo@test.com", contrasena=CLAVE, cedula="777", celular="1",
        ciudad="B", rol="Cliente"))
    assert r.status_code == 201


@paso("registro de errores y marcar vistos")
def _(c):
    assert c.get("/api/v1/admin/errores", headers=E["ha"]).status_code == 200
    assert c.post("/api/v1/admin/errores/marcar-todos-vistos", headers=E["ha"]).status_code == 204


@paso("un servicio eliminado deja de ser público")
def _(c):
    assert c.delete(f"/api/v1/servicios/{E['sid']}", headers=E["hw"]).status_code == 204
    assert c.get(f"/api/v1/servicios/{E['sid']}").status_code == 404


@paso("eliminar un usuario con todo su historial")
def _(c):
    assert c.delete(f"/api/v1/admin/usuarios/{E['id_trabajador']}", headers=E["ha"]).status_code == 204


@paso("el administrador no puede eliminarse a sí mismo")
def _(c):
    yo = c.get("/api/v1/auth/me", headers=E["ha"]).json()["id"]
    assert c.delete(f"/api/v1/admin/usuarios/{yo}", headers=E["ha"]).status_code == 400


@paso("rutas del sitio responden")
def _(c):
    for ruta in ["/login", "/registro", "/cuenta", "/admin", "/politica-de-privacidad", "/olvide-contrasena"]:
        assert c.get(ruta).status_code == 200, ruta


@paso("no se puede salir de la carpeta del sitio")
def _(c):
    assert b"SECRET" not in c.get("/..%2f..%2f.env").content


@pytest.mark.parametrize("nombre,fn", PASOS, ids=[n for n, _ in PASOS])
def test_paso(c, nombre, fn):
    fn(c)
