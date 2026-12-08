from html import escape

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_usuario, get_db, requerir_modulo
from app.crud.crud_modulo import GESTIONAR, SOLICITAR
from app.core.config import settings
from app.core.email import enviar_correo
from app.crud import crud_error_log, crud_pago, crud_servicio, crud_solicitud
from app.models.usuario import Usuario
from app.schemas.solicitud import Solicitud, SolicitudCrear

router = APIRouter(tags=["solicitudes"])


def _enviar_correo_nueva_solicitud(db: Session, solicitud) -> None:
    """Le avisa al trabajador que le llegó una solicitud nueva, para que no
    dependa de entrar a revisar el panel. Nunca deja que un problema de
    envío tumbe la petición (igual que en registro/olvide-contraseña): si
    falla, queda registrado en la pestaña "Errores" del panel de admin."""
    trabajador = solicitud.servicio.usuario if solicitud.servicio else None
    if trabajador is None:
        return
    enlace = f"{settings.frontend_url_principal}/cuenta"
    try:
        enviar_correo(
            trabajador.correo,
            "Nueva solicitud de servicio — Voz Profesional",
            (
                f"<p>Hola {escape(trabajador.nombre)},</p>"
                f"<p><strong>{escape(solicitud.cliente.nombre)} {escape(solicitud.cliente.apellido)}</strong> "
                f"solicitó tu servicio \"{escape(solicitud.servicio.titulo)}\".</p>"
                + (f"<p>Mensaje: \"{escape(solicitud.mensaje)}\"</p>" if solicitud.mensaje else "")
                + f"<p>Contacto: {escape(solicitud.cliente.correo)} · {escape(solicitud.cliente.celular)}</p>"
                f'<p>Entra a <a href="{enlace}">tu cuenta</a> para responderle.</p>'
            ),
        )
    except Exception as exc:
        db.rollback()
        crud_error_log.registrar(
            db,
            metodo="POST",
            ruta=f"/api/v1/servicios/{solicitud.id_servicio}/solicitar",
            tipo_error=type(exc).__name__,
            mensaje=str(exc),
            traceback=None,
        )


def _enviar_correo_solicitud_atendida(db: Session, solicitud) -> None:
    """Le avisa al cliente que el trabajador ya vio su solicitud y lo va a
    contactar. Misma política de no romper nada si el envío falla."""
    trabajador = solicitud.servicio.usuario if solicitud.servicio else None
    if solicitud.cliente is None or trabajador is None:
        return
    enlace = f"{settings.frontend_url_principal}/cuenta"
    try:
        enviar_correo(
            solicitud.cliente.correo,
            "Tu solicitud fue atendida — Voz Profesional",
            (
                f"<p>Hola {escape(solicitud.cliente.nombre)},</p>"
                f"<p><strong>{escape(trabajador.nombre)} {escape(trabajador.apellido)}</strong> ya vio tu solicitud "
                f"para \"{escape(solicitud.servicio.titulo)}\" y se va a poner en contacto contigo pronto.</p>"
                f'<p>Puedes ver el estado en <a href="{enlace}">tu cuenta</a>.</p>'
            ),
        )
    except Exception as exc:
        db.rollback()
        crud_error_log.registrar(
            db,
            metodo="PATCH",
            ruta=f"/api/v1/solicitudes/{solicitud.id}/atender",
            tipo_error=type(exc).__name__,
            mensaje=str(exc),
            traceback=None,
        )


def _a_solicitud(s) -> Solicitud:
    trabajador = s.servicio.usuario if s.servicio else None
    return Solicitud(
        id=s.id,
        id_servicio=s.id_servicio,
        titulo_servicio=s.servicio.titulo if s.servicio else "",
        nombre_cliente=f"{s.cliente.nombre} {s.cliente.apellido}".strip() if s.cliente else "",
        correo_cliente=s.cliente.correo if s.cliente else "",
        celular_cliente=s.cliente.celular if s.cliente else "",
        nombre_trabajador=f"{trabajador.nombre} {trabajador.apellido}".strip() if trabajador else "",
        celular_trabajador=trabajador.celular if trabajador else "",
        mensaje=s.mensaje,
        atendida=s.atendida,
        completada=s.completada,
        estado_pago=s.pago.estado if s.pago else None,
        monto_pago=s.pago.monto if s.pago else None,
        datos_pago_trabajador=(trabajador.datos_pago if s.completada and trabajador else None),
        creado_en=s.creado_en,
    )


@router.post(
    "/servicios/{id_servicio}/solicitar",
    response_model=Solicitud,
    status_code=status.HTTP_201_CREATED,
)
def solicitar_servicio(
    id_servicio: int,
    data: SolicitudCrear,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(requerir_modulo(SOLICITAR)),
):
    """Cualquier usuario logueado (Cliente o Trabajador actuando como
    cliente) puede solicitar un servicio aprobado. El trabajador dueño ve
    los datos de contacto de quien lo solicita en su panel."""
    servicio = crud_servicio.obtener(db, id_servicio)
    if not crud_servicio.es_publico(servicio):
        raise HTTPException(status_code=404, detail="Servicio no encontrado")
    if servicio.id_usuario == usuario.id:
        raise HTTPException(status_code=400, detail="No puedes solicitar tu propio servicio")

    solicitud = crud_solicitud.crear(db, data, id_cliente=usuario.id, id_servicio=id_servicio)
    solicitud_completa = crud_solicitud.obtener(db, solicitud.id)
    _enviar_correo_nueva_solicitud(db, solicitud_completa)
    return _a_solicitud(solicitud_completa)


@router.get("/solicitudes/mias", response_model=list[Solicitud])
def mis_solicitudes_recibidas(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_usuario),
):
    """Solicitudes que le han llegado a los servicios del usuario logueado."""
    return [_a_solicitud(s) for s in crud_solicitud.listar_recibidas_por_trabajador(db, usuario.id)]


@router.get("/solicitudes/mias-hechas", response_model=list[Solicitud])
def mis_solicitudes_hechas(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_usuario),
):
    """Solicitudes que el usuario logueado ha hecho como cliente, para ver
    su estado y, si el trabajador ya la marcó como completada, pagarle
    directo por Nequi/Bancolombia."""
    return [_a_solicitud(s) for s in crud_solicitud.listar_hechas_por_cliente(db, usuario.id)]


@router.patch("/solicitudes/{id_solicitud}/atender", response_model=Solicitud)
def atender_solicitud(
    id_solicitud: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(requerir_modulo(GESTIONAR)),
):
    solicitud = crud_solicitud.obtener(db, id_solicitud)
    if solicitud is None:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")
    if solicitud.servicio.id_usuario != usuario.id:
        raise HTTPException(status_code=403, detail="Esta solicitud no es tuya")
    solicitud_atendida = crud_solicitud.marcar_atendida(db, solicitud)
    _enviar_correo_solicitud_atendida(db, solicitud_atendida)
    return _a_solicitud(solicitud_atendida)


@router.patch("/solicitudes/{id_solicitud}/completar", response_model=Solicitud)
def completar_solicitud(
    id_solicitud: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(requerir_modulo(GESTIONAR)),
):
    """El trabajador confirma que ya hizo el trabajo. Esto crea el cobro
    (Pago) por el precio_desde del servicio; el trabajador no puede elegir
    ni cambiar ese monto. El cliente ve en 'Mis solicitudes' el numero de
    Nequi/llave del trabajador para transferirle directo."""
    solicitud = crud_solicitud.obtener(db, id_solicitud)
    if solicitud is None:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")
    if solicitud.servicio.id_usuario != usuario.id:
        raise HTTPException(status_code=403, detail="Esta solicitud no es tuya")
    if solicitud.completada:
        raise HTTPException(status_code=400, detail="Esta solicitud ya fue marcada como completada")
    if not solicitud.servicio.precio_desde:
        raise HTTPException(
            status_code=400,
            detail="Tu servicio no tiene precio definido; no se puede generar el cobro.",
        )

    solicitud = crud_solicitud.marcar_completada(db, solicitud)

    if crud_pago.obtener_por_solicitud(db, solicitud.id) is None:
        precio = solicitud.servicio.precio_desde or 0.0
        crud_pago.crear(db, id_solicitud=solicitud.id, monto=precio)
        solicitud = crud_solicitud.obtener(db, solicitud.id)

    return _a_solicitud(solicitud)


@router.patch("/solicitudes/{id_solicitud}/reportar-pago", response_model=Solicitud)
def reportar_pago(
    id_solicitud: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(requerir_modulo(SOLICITAR)),
):
    """El cliente marca que ya le transfirió al trabajador. Todavía falta
    que el trabajador confirme que de verdad le llegó (ver
    confirmar_pago)."""
    solicitud = crud_solicitud.obtener(db, id_solicitud)
    if solicitud is None:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")
    if solicitud.id_cliente != usuario.id:
        raise HTTPException(status_code=403, detail="Esta solicitud no es tuya")
    if not solicitud.completada or solicitud.pago is None:
        raise HTTPException(
            status_code=400, detail="El trabajador todavía no marcó este servicio como completado"
        )
    if solicitud.pago.estado != "pendiente":
        raise HTTPException(status_code=400, detail="Ya habías reportado este pago")

    crud_pago.marcar_reportado(db, solicitud.pago)
    return _a_solicitud(crud_solicitud.obtener(db, id_solicitud))


@router.patch("/solicitudes/{id_solicitud}/confirmar-pago", response_model=Solicitud)
def confirmar_pago(
    id_solicitud: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(requerir_modulo(GESTIONAR)),
):
    """El trabajador confirma que el dinero ya le llegó a su Nequi/cuenta."""
    solicitud = crud_solicitud.obtener(db, id_solicitud)
    if solicitud is None:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")
    if solicitud.servicio.id_usuario != usuario.id:
        raise HTTPException(status_code=403, detail="Esta solicitud no es tuya")
    if solicitud.pago is None or solicitud.pago.estado != "reportado":
        raise HTTPException(
            status_code=400, detail="El cliente todavía no ha reportado que hizo el pago"
        )

    crud_pago.marcar_confirmado(db, solicitud.pago)
    return _a_solicitud(crud_solicitud.obtener(db, id_solicitud))
