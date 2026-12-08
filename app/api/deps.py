from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.crud import crud_modulo
from app.db.session import get_db  # re-exported for convenience
from app.models.usuario import Usuario

__all__ = ["get_db", "get_current_usuario", "requerir_modulo", "requerir_administrador"]

seguridad_bearer = HTTPBearer()


def get_current_usuario(
    credenciales: HTTPAuthorizationCredentials = Depends(seguridad_bearer),
    db: Session = Depends(get_db),
) -> Usuario:
    credenciales_invalidas = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="No se pudo validar la sesión",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(credenciales.credentials)
        id_usuario = payload.get("sub")
        if id_usuario is None:
            raise credenciales_invalidas
    except Exception:
        raise credenciales_invalidas

    usuario = db.query(Usuario).filter(Usuario.id == int(id_usuario)).first()
    if usuario is None or not usuario.activo:
        raise credenciales_invalidas
    return usuario


def requerir_modulo(nombre_modulo: str):
    """Dependencia para endpoints protegidos: solo pasa si el rol del usuario
    tiene asignado ese módulo en la tabla modulo_por_rol (ver crud_modulo)."""

    def verificar(
        usuario: Usuario = Depends(get_current_usuario),
        db: Session = Depends(get_db),
    ) -> Usuario:
        if not crud_modulo.tiene_modulo(db, usuario.id_rol, nombre_modulo):
            detalle = (
                "No tienes permisos de administrador"
                if nombre_modulo == crud_modulo.ADMINISTRAR
                else "Tu tipo de cuenta no tiene acceso a esta función"
            )
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detalle)
        return usuario

    return verificar


# Para endpoints del panel de admin: el rol debe tener el módulo panel_administrador.
requerir_administrador = requerir_modulo(crud_modulo.ADMINISTRAR)
