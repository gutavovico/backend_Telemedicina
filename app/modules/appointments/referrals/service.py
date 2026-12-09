from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import registrar_auditoria
from app.modules.appointments.models import Especialidad, Medico
from app.modules.appointments.referrals.models import DerivacionMedica
from app.modules.auth.models import Usuario
from app.modules.communications.notificaciones.service import NotificacionService
from app.modules.medical_records.hce.models import Consulta, HistoriaClinica
from app.modules.medical_records.models import Paciente
from app.modules.medical_records.clinical_documents.dependencies import get_role_name

logger = logging.getLogger(__name__)


def _now_date() -> date:
    return date.today()


def _medico_nombre(db: Session, m: Medico | None) -> str | None:
    if not m:
        return None
    u = getattr(m, 'usuario', None)
    if u is None and getattr(m, 'id_usuario', None):
        u = db.query(Usuario).filter(Usuario.id_usuario == m.id_usuario).first()
    if u is not None:
        name = f"{getattr(u,'nombres','') or ''} {getattr(u,'apellidos','') or ''}".strip()
        if name:
            return name
    return None


def _paciente_nombre(p: Paciente | None) -> str | None:
    if not p:
        return None
    return f"{getattr(p,'nombres','')} {getattr(p,'apellidos','')}".strip() or None


def _to_response(db: Session, d: DerivacionMedica) -> dict:
    return {
        "id_derivacion": d.id_derivacion,
        "id_clinica": d.id_clinica,
        "id_consulta_origen": d.id_consulta_origen,
        "id_paciente": d.id_paciente,
        "id_medico_origen": d.id_medico_origen,
        "id_medico_destino": d.id_medico_destino,
        "id_especialidad_destino": d.id_especialidad_destino,
        "id_cita_destino": d.id_cita_destino,
        "prioridad": d.prioridad,
        "motivo_derivacion": d.motivo_derivacion,
        "resumen_hce": d.resumen_hce,
        "estado": d.estado,
        "fecha_vencimiento": d.fecha_vencimiento,
        "created_at": d.created_at,
        "updated_at": d.updated_at,
        "paciente_nombre": _paciente_nombre(getattr(d, "paciente", None)),
        "medico_origen_nombre": _medico_nombre(db, getattr(d, "medico_origen", None)),
        "medico_destino_nombre": _medico_nombre(db, getattr(d, "medico_destino", None)),
        "especialidad_destino_nombre": getattr(getattr(d, "especialidad_destino", None), "nombre", None),
    }


def _get_medico_actual(db: Session, user: Usuario) -> Medico:
    medico = db.query(Medico).filter(Medico.id_usuario == user.id_usuario).first()
    if not medico:
        raise HTTPException(status_code=403, detail="Solo un médico puede realizar esta acción")
    return medico


def _mark_vencidas(db: Session, tenant_id: int) -> None:
    hoy = _now_date()
    db.query(DerivacionMedica).filter(
        DerivacionMedica.id_clinica == tenant_id,
        DerivacionMedica.estado == "PENDIENTE",
        DerivacionMedica.fecha_vencimiento < hoy,
    ).update({"estado": "VENCIDA"}, synchronize_session=False)


def crear_derivacion(db: Session, *, user: Usuario, tenant_id: int, payload) -> dict:
    role = (get_role_name(db, user.id_rol) or "").upper()
    if role != "MEDICO":
        raise HTTPException(status_code=403, detail="Solo un médico puede crear derivaciones")
    medico = _get_medico_actual(db, user)
    consulta = db.query(Consulta).filter(Consulta.id_consulta == payload.id_consulta_origen, Consulta.id_clinica == tenant_id).first()
    if not consulta:
        raise HTTPException(status_code=404, detail="Consulta origen no encontrada en la clínica")
    if consulta.id_medico != medico.id_medico:
        raise HTTPException(status_code=403, detail="Solo el médico de la consulta puede derivar")
    historia = db.query(HistoriaClinica).filter(HistoriaClinica.id_historia == consulta.id_historia, HistoriaClinica.id_clinica == tenant_id).first()
    if not historia:
        raise HTTPException(status_code=404, detail="Historia clínica no encontrada")
    paciente = db.query(Paciente).filter(Paciente.id_paciente == historia.id_paciente).first()
    if not paciente:
        raise HTTPException(status_code=404, detail="Paciente no encontrado")
    if getattr(paciente, "id_clinica", None) not in (None, tenant_id):
        raise HTTPException(status_code=403, detail="Paciente fuera de la clínica")

    especialidad = db.query(Especialidad).filter(Especialidad.id_especialidad == payload.id_especialidad_destino).first()
    if not especialidad:
        raise HTTPException(status_code=404, detail="Especialidad destino no encontrada")

    medico_destino = None
    if payload.id_medico_destino:
        medico_destino = db.query(Medico).filter(Medico.id_medico == payload.id_medico_destino).first()
        if not medico_destino:
            raise HTTPException(status_code=404, detail="Médico destino no encontrado")

    _mark_vencidas(db, tenant_id)
    duplicada = db.query(DerivacionMedica).filter(
        DerivacionMedica.id_clinica == tenant_id,
        DerivacionMedica.id_paciente == paciente.id_paciente,
        DerivacionMedica.id_especialidad_destino == payload.id_especialidad_destino,
        DerivacionMedica.estado == "PENDIENTE",
    ).first()
    if duplicada:
        raise HTTPException(status_code=409, detail="Ya existe una derivación pendiente para este paciente y especialidad")

    deriv = DerivacionMedica(
        id_clinica=tenant_id,
        id_consulta_origen=consulta.id_consulta,
        id_paciente=paciente.id_paciente,
        id_medico_origen=medico.id_medico,
        id_medico_destino=payload.id_medico_destino,
        id_especialidad_destino=payload.id_especialidad_destino,
        prioridad=payload.prioridad,
        motivo_derivacion=payload.motivo_clinico.strip(),
        resumen_hce=payload.resumen_hce,
        estado="PENDIENTE",
        fecha_vencimiento=_now_date() + timedelta(days=30),
    )
    db.add(deriv)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ya existe una derivación pendiente para este paciente y especialidad")
    db.refresh(deriv)

    registrar_auditoria(db, id_usuario=user.id_usuario, id_clinica=tenant_id, tabla_afectada="derivaciones_medicas", registro_id=deriv.id_derivacion,
                        accion="CREAR_DERIVACION", descripcion="Derivación médica creada",
                        datos_nuevos={"id_paciente": deriv.id_paciente, "id_especialidad_destino": deriv.id_especialidad_destino, "estado": deriv.estado})
    db.commit()
    db.refresh(deriv)

    try:
        notif = NotificacionService(db)
        if getattr(paciente, "id_usuario", None):
            notif.emitir_notificacion(
                id_usuario=paciente.id_usuario,
                id_clinica=tenant_id,
                tipo="DERIVACION",
                titulo="Nueva derivación médica",
                mensaje=f"Tienes una derivación a {especialidad.nombre}. Puedes agendar tu cita desde la app.",
                canal_objetivo="IN_APP",
                recurso_tipo="derivacion_medica",
                recurso_id=str(deriv.id_derivacion),
                payload_extra={"id_derivacion": deriv.id_derivacion, "id_especialidad_destino": deriv.id_especialidad_destino},
            )
            notif.procesar_outbox(limite=5)
            db.commit()
    except Exception as e:
        db.rollback()
        logger.warning("No se pudo notificar derivación %s: %s", deriv.id_derivacion, e)

    return _to_response(db, deriv)


def listar_derivaciones(db: Session, *, user: Usuario, tenant_id: int, estado: str | None = None, id_especialidad_destino: int | None = None,
                        id_paciente: int | None = None, tipo: str | None = None) -> dict:
    role = (get_role_name(db, user.id_rol) or "").upper()
    if role not in {"MEDICO", "RECEPCION", "ADMIN", "SUPERADMIN"}:
        raise HTTPException(status_code=403, detail="No autorizado")
    _mark_vencidas(db, tenant_id)
    db.commit()
    q = db.query(DerivacionMedica).filter(DerivacionMedica.id_clinica == tenant_id)
    if estado:
        q = q.filter(DerivacionMedica.estado == estado.upper())
    if id_especialidad_destino:
        q = q.filter(DerivacionMedica.id_especialidad_destino == id_especialidad_destino)
    if id_paciente:
        q = q.filter(DerivacionMedica.id_paciente == id_paciente)
    if tipo == "emitidas" and role == "MEDICO":
        medico = _get_medico_actual(db, user)
        q = q.filter(DerivacionMedica.id_medico_origen == medico.id_medico)
    elif tipo == "recibidas" and role == "MEDICO":
        medico = _get_medico_actual(db, user)
        q = q.filter(or_(DerivacionMedica.id_medico_destino == medico.id_medico, DerivacionMedica.id_medico_destino.is_(None)))
    items = q.order_by(DerivacionMedica.created_at.desc()).all()
    return {"items": [_to_response(db, d) for d in items], "total": len(items)}


def listar_mis_derivaciones(db: Session, *, user: Usuario, tenant_id: int) -> dict:
    role = (get_role_name(db, user.id_rol) or "").upper()
    if role != "PACIENTE":
        raise HTTPException(status_code=403, detail="Solo pacientes")
    _mark_vencidas(db, tenant_id)
    db.commit()
    paciente = db.query(Paciente).filter(Paciente.id_usuario == user.id_usuario).first()
    if not paciente:
        return {"items": [], "total": 0}
    items = db.query(DerivacionMedica).filter(
        DerivacionMedica.id_clinica == tenant_id,
        DerivacionMedica.id_paciente == paciente.id_paciente,
    ).order_by(DerivacionMedica.created_at.desc()).all()
    return {"items": [_to_response(db, d) for d in items], "total": len(items)}


def cambiar_estado_derivacion(db: Session, *, user: Usuario, tenant_id: int, id_derivacion: int, nuevo_estado: str) -> dict:
    role = (get_role_name(db, user.id_rol) or "").upper()
    if role not in {"MEDICO", "ADMIN", "SUPERADMIN"}:
        raise HTTPException(status_code=403, detail="No autorizado")
    deriv = db.query(DerivacionMedica).filter(DerivacionMedica.id_derivacion == id_derivacion, DerivacionMedica.id_clinica == tenant_id).first()
    if not deriv:
        raise HTTPException(status_code=404, detail="Derivación no encontrada")
    if role == "MEDICO":
        medico = _get_medico_actual(db, user)
        # receptor puede marcar atendida; origen/admin tambien permitido por simplicidad segura en tenant
        if deriv.id_medico_destino and deriv.id_medico_destino != medico.id_medico and deriv.id_medico_origen != medico.id_medico:
            raise HTTPException(status_code=403, detail="No autorizado para cambiar esta derivación")
    estado = nuevo_estado.upper()
    if estado not in {"ATENDIDA", "PENDIENTE", "AGENDADA", "VENCIDA"}:
        raise HTTPException(status_code=400, detail="Estado inválido")
    if estado == "ATENDIDA" and deriv.estado not in {"AGENDADA", "PENDIENTE"}:
        raise HTTPException(status_code=409, detail="Solo derivaciones pendientes/agendadas pueden marcarse como atendidas")
    deriv.estado = estado
    if estado == "PENDIENTE":
        deriv.id_cita_destino = None
    db.commit()
    db.refresh(deriv)
    registrar_auditoria(db, id_usuario=user.id_usuario, id_clinica=tenant_id, tabla_afectada="derivaciones_medicas", registro_id=deriv.id_derivacion,
                        accion="CAMBIAR_ESTADO_DERIVACION", descripcion=f"Derivación pasó a {estado}", datos_nuevos={"estado": estado})
    db.commit()
    db.refresh(deriv)
    return _to_response(db, deriv)


def vincular_cita_a_derivacion(db: Session, *, tenant_id: int, id_derivacion: int, id_cita: int, id_paciente: int, id_especialidad: int | None) -> DerivacionMedica:
    _mark_vencidas(db, tenant_id)
    deriv = db.query(DerivacionMedica).filter(DerivacionMedica.id_derivacion == id_derivacion, DerivacionMedica.id_clinica == tenant_id).first()
    if not deriv:
        raise HTTPException(status_code=404, detail="Derivación no encontrada")
    if deriv.id_paciente != id_paciente:
        raise HTTPException(status_code=400, detail="La derivación no pertenece al paciente de la cita")
    if id_especialidad and deriv.id_especialidad_destino != id_especialidad:
        raise HTTPException(status_code=400, detail="La derivación no corresponde a la especialidad de la cita")
    if deriv.estado not in {"PENDIENTE"}:
        raise HTTPException(status_code=409, detail="La derivación no está pendiente")
    if deriv.fecha_vencimiento < _now_date():
        deriv.estado = "VENCIDA"
        db.commit()
        raise HTTPException(status_code=409, detail="La derivación está vencida")
    deriv.estado = "AGENDADA"
    deriv.id_cita_destino = id_cita
    db.flush()
    return deriv


def liberar_derivacion_por_cita_cancelada(db: Session, *, tenant_id: int, id_cita: int) -> None:
    deriv = db.query(DerivacionMedica).filter(
        DerivacionMedica.id_clinica == tenant_id,
        DerivacionMedica.id_cita_destino == id_cita,
    ).first()
    if not deriv:
        return
    if deriv.estado == "AGENDADA" and deriv.fecha_vencimiento >= _now_date():
        # No puede volver a PENDIENTE si ya existe otra derivaci?n pendiente activa para el mismo destino.
        conflicto = db.query(DerivacionMedica.id_derivacion).filter(
            DerivacionMedica.id_clinica == tenant_id,
            DerivacionMedica.id_paciente == deriv.id_paciente,
            DerivacionMedica.id_especialidad_destino == deriv.id_especialidad_destino,
            DerivacionMedica.estado == "PENDIENTE",
            DerivacionMedica.id_derivacion != deriv.id_derivacion,
        ).first()
        if conflicto:
            deriv.estado = "CANCELADA"
        else:
            deriv.estado = "PENDIENTE"
        deriv.id_cita_destino = None
        db.flush()
    elif deriv.estado == "AGENDADA":
        deriv.estado = "VENCIDA"
        deriv.id_cita_destino = None
        db.flush()
