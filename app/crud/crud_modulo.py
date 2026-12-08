"""Módulo de control de acceso: qué puede hacer cada rol.

Cada funcionalidad de la plataforma es un "módulo" (tabla modulo) y cada rol
tiene asignados los módulos que puede usar (tabla modulo_por_rol). Los
endpoints protegidos piden un módulo con `requerir_modulo` (ver
app/api/deps.py) en vez de comparar el nombre del rol a mano, así que para
dar o quitar un permiso basta con cambiar esta tabla.
"""

from sqlalchemy.orm import Session

from app.models.modulo import Modulo
from app.models.modulo_por_rol import ModuloPorRol
from app.models.rol import Rol

EXPLORAR = "explorar_servicios"
SOLICITAR = "solicitar_servicios"
PUBLICAR = "publicar_servicios"
GESTIONAR = "gestionar_solicitudes"
ADMINISTRAR = "panel_administrador"

MODULOS = {
    EXPLORAR: "Ver, buscar y filtrar servicios publicados",
    SOLICITAR: "Solicitar servicios, calificar, denunciar y pagar",
    PUBLICAR: "Publicar formularios de trabajo y reportar errores en ellos",
    GESTIONAR: "Atender, completar y confirmar el pago de solicitudes recibidas",
    ADMINISTRAR: "Panel de administración: usuarios, aprobaciones, denuncias y errores",
}

ROLES = {
    "Cliente": ("Persona que busca y contrata servicios", [EXPLORAR, SOLICITAR, PUBLICAR]),
    "Trabajador": ("Trabajador informal que ofrece servicios", [EXPLORAR, SOLICITAR, PUBLICAR, GESTIONAR]),
    "Administrador": ("Control total de la plataforma", list(MODULOS)),
}


def sembrar(db: Session) -> None:
    """Crea roles, módulos y asignaciones que falten. Es idempotente: se
    llama en cada arranque y no duplica nada ni borra lo que ya exista."""
    modulos = {m.nombre: m for m in db.query(Modulo).all()}
    for nombre, descripcion in MODULOS.items():
        if nombre not in modulos:
            modulos[nombre] = Modulo(nombre=nombre, descripcion=descripcion)
            db.add(modulos[nombre])
    db.flush()
    for nombre_rol, (descripcion, permitidos) in ROLES.items():
        rol = db.query(Rol).filter(Rol.nombre == nombre_rol).first()
        if rol is None:
            rol = Rol(nombre=nombre_rol, descripcion=descripcion)
            db.add(rol)
            db.flush()
        asignados = {mpr.id_modulo for mpr in db.query(ModuloPorRol).filter(ModuloPorRol.id_rol == rol.id)}
        for nombre_modulo in permitidos:
            if modulos[nombre_modulo].id not in asignados:
                db.add(ModuloPorRol(id_rol=rol.id, id_modulo=modulos[nombre_modulo].id))
    db.commit()


def nombres_por_rol(db: Session, id_rol: int) -> list[str]:
    filas = (
        db.query(Modulo.nombre)
        .join(ModuloPorRol, ModuloPorRol.id_modulo == Modulo.id)
        .filter(ModuloPorRol.id_rol == id_rol)
        .order_by(Modulo.id)
        .all()
    )
    return [nombre for (nombre,) in filas]


def tiene_modulo(db: Session, id_rol: int, nombre_modulo: str) -> bool:
    return (
        db.query(ModuloPorRol)
        .join(Modulo, Modulo.id == ModuloPorRol.id_modulo)
        .filter(ModuloPorRol.id_rol == id_rol, Modulo.nombre == nombre_modulo)
        .first()
        is not None
    )


def matriz(db: Session) -> list[dict]:
    """Roles con sus módulos, para mostrarlos en el panel de administración."""
    return [
        {"rol": rol.nombre, "descripcion": rol.descripcion, "modulos": nombres_por_rol(db, rol.id)}
        for rol in db.query(Rol).order_by(Rol.id).all()
    ]
