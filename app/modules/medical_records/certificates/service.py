from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import registrar_auditoria
from app.core.config import settings
from app.modules.auth.models import Clinica, Usuario
from app.modules.communications.notificaciones.service import NotificacionService
from app.modules.medical_records.certificates.models import CertificadoMedico
from app.modules.medical_records.certificates.pdf_qr import generar_pdf_certificado
from app.modules.medical_records.clinical_documents.dependencies import get_role_name, user_has_permission
from app.modules.medical_records.clinical_documents.models import DocumentoClinico
from app.modules.medical_records.clinical_documents.storage import storage
from app.modules.medical_records.hce.models import Consulta, Diagnostico
from app.modules.medical_records.models import Paciente
from app.modules.appointments.models import Medico
from app.modules.medical_records.prescriptions.crypto import (
    canonicalize_jcs,
    ensure_prescription_crypto_configured,
    generate_verification_token,
    hash_idempotency_key,
    sign_canonical_payload,
)

logger = logging.getLogger(__name__)

# Rate limit simple en memoria para validación pública: {ip: [(ts,...)]}
_public_hits: dict[str, list[datetime]] = {}
PUBLIC_RATE_LIMIT = 20
PUBLIC_RATE_WINDOW_SECONDS = 60


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _mask_patient(nombres: str | None, apellidos: str | None) -> str:
    def mask_word(w: str) -> str:
        w = (w or "").strip()
        if not w:
            return ""
        return w[0] + ("*" * max(1, len(w) - 1))
    n = " ".join(mask_word(x) for x in (nombres or "").split()[:1]).strip()
    a = " ".join(mask_word(x) for x in (apellidos or "").split()[:1]).strip()
    return (n + " " + a).strip() or "Paciente"


def _get_medico_for_user(db: Session, user: Usuario, tenant_id: int) -> Medico:
    medico = db.query(Medico).filter(Medico.id_usuario == user.id_usuario).first()
    if not medico:
        raise HTTPException(status_code=403, detail="Solo un médico registrado puede emitir certificados")
    # tenant isolation via clinica of user/consulta checked later; also ensure medico has link? soft check
    return medico


def _medico_nombre(db: Session, medico: Medico | None, user: Usuario | None = None) -> str | None:
    if medico is None and user is None:
        return None
    u = getattr(medico, "usuario", None) if medico is not None else None
    if u is None and medico is not None and getattr(medico, "id_usuario", None):
        u = db.query(Usuario).filter(Usuario.id_usuario == medico.id_usuario).first()
    if u is not None:
        name = f"{getattr(u, 'nombres', '') or ''} {getattr(u, 'apellidos', '') or ''}".strip()
        if name:
            return name
    if user is not None:
        name = f"{getattr(user, 'nombres', '') or ''} {getattr(user, 'apellidos', '') or ''}".strip()
        return name or getattr(user, "correo", None)
    return None


def _get_consulta_tenant(db: Session, id_consulta: int, tenant_id: int) -> Consulta:
    consulta = db.query(Consulta).filter(Consulta.id_consulta == id_consulta, Consulta.id_clinica == tenant_id).first()
    if not consulta:
        raise HTTPException(status_code=404, detail="Consulta no encontrada en la clínica")
    return consulta


def _rate_limit_public(ip: str) -> None:
    now = _now()
    window_start = now - timedelta(seconds=PUBLIC_RATE_WINDOW_SECONDS)
    hits = [t for t in _public_hits.get(ip, []) if t >= window_start]
    if len(hits) >= PUBLIC_RATE_LIMIT:
        raise HTTPException(status_code=429, detail="Demasiadas solicitudes de validación. Intente más tarde.")
    hits.append(now)
    _public_hits[ip] = hits


def _build_folio(db: Session, tenant_id: int, fecha: date) -> str:
    year = fecha.year
    prefix = f"CERT-{year}-"
    # count existing in tenant/year; use max sequence from folio
    rows = db.query(CertificadoMedico.folio).filter(
        CertificadoMedico.id_clinica == tenant_id,
        CertificadoMedico.folio.like(f"{prefix}%"),
    ).all()
    max_seq = 0
    for (folio,) in rows:
        try:
            max_seq = max(max_seq, int(str(folio).split("-")[-1]))
        except Exception:
            pass
    return f"{prefix}{max_seq + 1:06d}"


def _cert_to_response(db: Session, cert: CertificadoMedico) -> dict:
    paciente = cert.paciente
    medico = cert.medico_emisor
    clinica = db.query(Clinica).filter(Clinica.id_clinica == cert.id_clinica).first()
    nombre_paciente = f"{getattr(paciente,'nombres','') or ''} {getattr(paciente,'apellidos','') or ''}".strip() if paciente else None
    nombre_medico = _medico_nombre(db, medico)
    pdf_url = f"/api/v1/certificados/{cert.id_certificado}/pdf"
    return {
        "id_certificado": cert.id_certificado,
        "id_clinica": cert.id_clinica,
        "id_consulta": cert.id_consulta,
        "id_paciente": cert.id_paciente,
        "id_medico_emisor": cert.id_medico_emisor,
        "id_documento_clinico": cert.id_documento_clinico,
        "tipo": cert.tipo,
        "fecha_emision": cert.fecha_emision,
        "fecha_inicio_reposo": cert.fecha_inicio_reposo,
        "fecha_fin_reposo": cert.fecha_fin_reposo,
        "dias_reposo": cert.dias_reposo,
        "diagnostico_resumen": cert.diagnostico_resumen,
        "observaciones": cert.observaciones,
        "estado": cert.estado,
        "motivo_anulacion": cert.motivo_anulacion,
        "folio": cert.folio,
        "hash_documento": cert.hash_documento,
        "algoritmo_firma": cert.algoritmo_firma,
        "key_id": cert.key_id,
        "qr_validation_code": cert.qr_validation_code,
        "pdf_url": pdf_url,
        "paciente_nombre": nombre_paciente,
        "medico_nombre": nombre_medico,
        "matricula_profesional": getattr(medico, "matricula_profesional", None) if medico else None,
        "entidad": getattr(clinica, "nombre_legal", None) or getattr(clinica, "nombre_comercial", None) if clinica else None,
    }


def emitir_certificado(db: Session, *, user: Usuario, tenant_id: int, payload: Any, idempotency_key: str, client_ip: str | None = None) -> tuple[dict, bool]:
    ensure_prescription_crypto_configured()
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(status_code=422, detail="El header Idempotency-Key es obligatorio")
    role = (get_role_name(db, user.id_rol) or "").upper()
    if role != "MEDICO":
        raise HTTPException(status_code=403, detail="Solo un médico puede emitir certificados")

    medico = _get_medico_for_user(db, user, tenant_id)
    consulta = _get_consulta_tenant(db, payload.id_consulta, tenant_id)
    # medico debe ser el de la consulta o mismo usuario (flexible pero seguro)
    if consulta.id_medico != medico.id_medico and (get_role_name(db, user.id_rol) or "").upper() == "MEDICO":
        # permitir solo emisor de la consulta para evitar fraude
        raise HTTPException(status_code=403, detail="Solo el médico de la consulta puede emitir este certificado")

    from app.modules.medical_records.hce.models import HistoriaClinica
    historia = db.query(HistoriaClinica).filter(HistoriaClinica.id_historia == consulta.id_historia, HistoriaClinica.id_clinica == tenant_id).first()
    if not historia:
        raise HTTPException(status_code=404, detail="Historia clínica no encontrada para la consulta")
    paciente = db.query(Paciente).filter(Paciente.id_paciente == historia.id_paciente).first()
    if not paciente:
        raise HTTPException(status_code=404, detail="Paciente no encontrado")
    # tenant isolation: paciente debe pertenecer a clínica
    if getattr(paciente, "id_clinica", None) not in (None, tenant_id):
        raise HTTPException(status_code=403, detail="Paciente fuera de la clínica")

    req_payload = payload.model_dump(mode="json")
    req_hash = _sha256_hex(_canonical_json(req_payload).encode("utf-8"))
    key_hash = hash_idempotency_key(idempotency_key.strip())

    existing = db.query(CertificadoMedico).filter(
        CertificadoMedico.id_clinica == tenant_id,
        CertificadoMedico.id_medico_emisor == medico.id_medico,
        CertificadoMedico.idempotency_key_hash == key_hash,
    ).first()
    if existing:
        # same key means same resource; if payload differs we cannot safely detect without stored request hash, so conflict
        # compare semantic fields
        same = (existing.id_consulta == payload.id_consulta and existing.tipo == payload.tipo and str(existing.fecha_inicio_reposo) == str(payload.fecha_inicio) and int(existing.dias_reposo) == int(payload.dias_reposo) and (existing.observaciones or "") == (payload.observaciones or ""))
        if not same:
            raise HTTPException(status_code=409, detail="La Idempotency-Key ya fue usada con un payload diferente")
        return _cert_to_response(db, existing), True

    fecha_inicio = payload.fecha_inicio
    dias = int(payload.dias_reposo or 0)
    fecha_fin = fecha_inicio + timedelta(days=max(dias, 0))
    folio = _build_folio(db, tenant_id, _now().date())
    qr_code, qr_hash = generate_verification_token()
    # qr_validation_code stored as hash-safe code? use token itself for lookup but keep unique; better store hash? requirement gives code validation by folio not code.
    # we'll store token as qr_validation_code and use folio for public validation.
    clinica = db.query(Clinica).filter(Clinica.id_clinica == tenant_id).first()
    entidad = getattr(clinica, "nombre_legal", None) or getattr(clinica, "nombre_comercial", None) or "Entidad"
    nombre_paciente = f"{paciente.nombres} {paciente.apellidos}".strip()
    nombre_medico = f"{getattr(medico,'nombres','')} {getattr(medico,'apellidos','')}".strip() or f"{getattr(user,'nombres','')} {getattr(user,'apellidos','')}".strip() or getattr(user,'correo','Médico')
    matricula = getattr(medico, "matricula_profesional", None) or ""
    diag = db.query(Diagnostico).filter(Diagnostico.id_consulta == consulta.id_consulta).order_by(Diagnostico.id_diagnostico.asc()).first()
    diagnostico_resumen = None
    if diag:
        diagnostico_resumen = f"{diag.codigo_cie} - {diag.descripcion}" if getattr(diag, 'codigo_cie', None) else getattr(diag, 'descripcion', None)
    elif payload.tipo == 'CONSTANCIA_ATENCION':
        diagnostico_resumen = "Constancia de atención médica"
    else:
        diagnostico_resumen = "Reposo/indicación médica según evaluación clínica"

    base_public = (getattr(settings, 'FRONTEND_URL', None) or settings.PRESCRIPTION_PUBLIC_BASE_URL or 'http://localhost:4200').rstrip('/')
    verify_url = f"{base_public}/verificar-certificado/{folio}"
    # prebuild payload for signature
    sign_payload = {
        "folio": folio,
        "tenant_id": tenant_id,
        "id_consulta": consulta.id_consulta,
        "id_paciente": paciente.id_paciente,
        "id_medico_emisor": medico.id_medico,
        "tipo": payload.tipo,
        "fecha_inicio_reposo": str(fecha_inicio),
        "fecha_fin_reposo": str(fecha_fin),
        "dias_reposo": dias,
        "estado": "VIGENTE",
    }
    canonical = canonicalize_jcs(sign_payload)
    firma, kid = sign_canonical_payload(canonical)
    pdf_bytes = generar_pdf_certificado(
        folio=folio, entidad=entidad, paciente_nombre=nombre_paciente, paciente_mask=_mask_patient(paciente.nombres, paciente.apellidos),
        medico_nombre=nombre_medico, matricula=matricula, tipo=payload.tipo,
        fecha_emision=_now().strftime('%Y-%m-%d %H:%M UTC'), fecha_inicio=str(fecha_inicio), fecha_fin=str(fecha_fin),
        dias_reposo=dias, diagnostico_resumen=diagnostico_resumen, observaciones=payload.observaciones,
        estado="VIGENTE", hash_documento="PENDING", verify_url=verify_url,
    )
    # embed hash: regenerate with actual hash? easier compute hash of pdf bytes and put in separate field; pdf contains placeholder then hash differs.
    # fix by computing hash on bytes and regenerating once with hash.
    hash_doc = _sha256_hex(pdf_bytes)
    pdf_bytes = generar_pdf_certificado(
        folio=folio, entidad=entidad, paciente_nombre=nombre_paciente, paciente_mask=_mask_patient(paciente.nombres, paciente.apellidos),
        medico_nombre=nombre_medico, matricula=matricula, tipo=payload.tipo,
        fecha_emision=_now().strftime('%Y-%m-%d %H:%M UTC'), fecha_inicio=str(fecha_inicio), fecha_fin=str(fecha_fin),
        dias_reposo=dias, diagnostico_resumen=diagnostico_resumen, observaciones=payload.observaciones,
        estado="VIGENTE", hash_documento=hash_doc, verify_url=verify_url,
    )
    hash_doc = _sha256_hex(pdf_bytes)
    storage_key = f"clinicas/{tenant_id}/certificados/{folio}.pdf"
    storage.write(storage_key, pdf_bytes, "application/pdf")

    cert = CertificadoMedico(
        id_clinica=tenant_id,
        id_consulta=consulta.id_consulta,
        id_paciente=paciente.id_paciente,
        id_medico_emisor=medico.id_medico,
        tipo=payload.tipo,
        fecha_inicio_reposo=fecha_inicio,
        fecha_fin_reposo=fecha_fin,
        dias_reposo=dias,
        diagnostico_resumen=diagnostico_resumen,
        observaciones=payload.observaciones,
        estado="VIGENTE",
        folio=folio,
        hash_documento=hash_doc,
        firma_digital=firma,
        algoritmo_firma="Ed25519",
        key_id=kid,
        pdf_storage_key=storage_key,
        qr_validation_code=qr_code,
        idempotency_key_hash=key_hash,
    )
    db.add(cert)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.query(CertificadoMedico).filter(
            CertificadoMedico.id_clinica == tenant_id,
            CertificadoMedico.id_medico_emisor == medico.id_medico,
            CertificadoMedico.idempotency_key_hash == key_hash,
        ).first()
        if existing:
            return _cert_to_response(db, existing), True
        raise

    doc = DocumentoClinico(
        id_clinica=tenant_id,
        id_paciente=paciente.id_paciente,
        id_cita=getattr(consulta, "id_cita", None),
        tipo_documento="CERTIFICADO",
        titulo=f"Certificado médico {folio}",
        descripcion=f"Tipo: {payload.tipo}. Folio {folio}.",
        archivo_url=storage_key,
        hash_archivo=hash_doc,
        firmado_por=user.id_usuario,
        fecha_documento=_now().date(),
        metadatos={"folio": folio, "tipo": payload.tipo, "estado": "VIGENTE", "id_certificado": cert.id_certificado},
        estado="ACTIVO",
    )
    db.add(doc)
    db.flush()
    cert.id_documento_clinico = doc.id_documento

    registrar_auditoria(db, id_usuario=user.id_usuario, id_clinica=tenant_id, tabla_afectada="certificados_medicos", registro_id=cert.id_certificado,
                        accion="EMITIR_CERTIFICADO", descripcion=f"Certificado {folio} emitido", datos_nuevos={"folio": folio, "tipo": payload.tipo, "id_paciente": paciente.id_paciente})
    db.commit()
    db.refresh(cert)

    # notificación CU20 (best effort)
    try:
        notif = NotificacionService(db)
        if getattr(paciente, "id_usuario", None):
            notif.emitir_notificacion(
                id_usuario=paciente.id_usuario,
                id_clinica=tenant_id,
                tipo="DOCUMENTO_CLINICO",
                titulo="Nuevo certificado médico",
                mensaje=f"Se emitió tu certificado {folio} ({payload.tipo}). Puedes descargarlo desde Mis Documentos.",
                canal_objetivo="IN_APP",
                recurso_tipo="certificado_medico",
                recurso_id=str(cert.id_certificado),
                payload_extra={"folio": folio, "id_certificado": cert.id_certificado},
            )
            notif.procesar_outbox(limite=5)
            db.commit()
    except Exception as e:
        db.rollback()
        logger.warning("No se pudo notificar certificado %s: %s", folio, e)

    return _cert_to_response(db, cert), False

def listar_certificados(db: Session, *, user: Usuario, tenant_id: int, estado: str | None = None, id_paciente: int | None = None,
                        fecha_desde: date | None = None, fecha_hasta: date | None = None, solo_mios: bool = False) -> dict:
    role = (get_role_name(db, user.id_rol) or "").upper()
    q = db.query(CertificadoMedico).filter(CertificadoMedico.id_clinica == tenant_id)
    if solo_mios or role == "PACIENTE":
        paciente = db.query(Paciente).filter(Paciente.id_usuario == user.id_usuario).first()
        if not paciente:
            return {"items": [], "total": 0}
        q = q.filter(CertificadoMedico.id_paciente == paciente.id_paciente)
    else:
        if role not in {"MEDICO", "RECEPCION", "ADMIN", "SUPERADMIN"}:
            raise HTTPException(status_code=403, detail="No autorizado")
        if id_paciente:
            q = q.filter(CertificadoMedico.id_paciente == id_paciente)
    if estado:
        q = q.filter(CertificadoMedico.estado == estado.upper())
    if fecha_desde:
        q = q.filter(func.date(CertificadoMedico.fecha_emision) >= fecha_desde)
    if fecha_hasta:
        q = q.filter(func.date(CertificadoMedico.fecha_emision) <= fecha_hasta)
    q = q.order_by(CertificadoMedico.fecha_emision.desc(), CertificadoMedico.id_certificado.desc())
    items = q.all()
    return {"items": [_cert_to_response(db, c) for c in items], "total": len(items)}


def obtener_certificado(db: Session, *, user: Usuario, tenant_id: int, id_certificado: int) -> CertificadoMedico:
    cert = db.query(CertificadoMedico).filter(CertificadoMedico.id_certificado == id_certificado, CertificadoMedico.id_clinica == tenant_id).first()
    if not cert:
        raise HTTPException(status_code=404, detail="Certificado no encontrado")
    role = (get_role_name(db, user.id_rol) or "").upper()
    if role == "PACIENTE":
        paciente = db.query(Paciente).filter(Paciente.id_usuario == user.id_usuario).first()
        if not paciente or cert.id_paciente != paciente.id_paciente:
            raise HTTPException(status_code=403, detail="No autorizado")
    elif role not in {"MEDICO", "RECEPCION", "ADMIN", "SUPERADMIN"}:
        raise HTTPException(status_code=403, detail="No autorizado")
    return cert


def descargar_pdf_certificado(db: Session, *, user: Usuario, tenant_id: int, id_certificado: int) -> tuple[bytes, str]:
    cert = obtener_certificado(db, user=user, tenant_id=tenant_id, id_certificado=id_certificado)
    if not cert.pdf_storage_key:
        raise HTTPException(status_code=404, detail="PDF no disponible")
    content = storage.read(cert.pdf_storage_key)
    if not content:
        raise HTTPException(status_code=404, detail="Archivo PDF no encontrado")
    return content, cert.folio


def anular_certificado(db: Session, *, user: Usuario, tenant_id: int, id_certificado: int, motivo: str) -> dict:
    role = (get_role_name(db, user.id_rol) or "").upper()
    if role != "MEDICO":
        raise HTTPException(status_code=403, detail="Solo el médico emisor puede anular certificados")
    cert = db.query(CertificadoMedico).filter(CertificadoMedico.id_certificado == id_certificado, CertificadoMedico.id_clinica == tenant_id).first()
    if not cert:
        raise HTTPException(status_code=404, detail="Certificado no encontrado")
    medico = db.query(Medico).filter(Medico.id_usuario == user.id_usuario).first()
    if not medico or cert.id_medico_emisor != medico.id_medico:
        raise HTTPException(status_code=403, detail="Solo el médico emisor puede anular este certificado")
    if cert.estado == "ANULADO":
        return _cert_to_response(db, cert), False
    cert.estado = "ANULADO"
    cert.motivo_anulacion = motivo.strip()
    cert.updated_at = _now()
    if cert.id_documento_clinico:
        doc = db.query(DocumentoClinico).filter(DocumentoClinico.id_documento == cert.id_documento_clinico).first()
        if doc:
            meta = dict(doc.metadatos or {})
            meta["estado"] = "ANULADO"
            meta["motivo_anulacion"] = motivo.strip()
            doc.metadatos = meta
            doc.descripcion = (doc.descripcion or "") + f" | ANULADO: {motivo.strip()}"
    registrar_auditoria(db, id_usuario=user.id_usuario, id_clinica=tenant_id, tabla_afectada="certificados_medicos", registro_id=cert.id_certificado,
                        accion="ANULAR_CERTIFICADO", descripcion=f"Certificado {cert.folio} anulado", datos_nuevos={"estado": "ANULADO", "motivo": motivo.strip()})
    db.commit()
    db.refresh(cert)
    return _cert_to_response(db, cert), False


def validar_certificado_publico(db: Session, *, folio: str, client_ip: str) -> dict:
    _rate_limit_public(client_ip or "unknown")
    cert = db.query(CertificadoMedico).filter(CertificadoMedico.folio == folio).first()
    if not cert:
        raise HTTPException(status_code=404, detail="Certificado no encontrado")
    clinica = db.query(Clinica).filter(Clinica.id_clinica == cert.id_clinica).first()
    medico = cert.medico_emisor
    paciente = cert.paciente
    entidad = (
        getattr(clinica, "nombre_legal", None)
        or getattr(clinica, "nombre_comercial", None)
        or getattr(clinica, "razon_social", None)
        or getattr(clinica, "nombre", None)
    ) if clinica else None
    nombre_medico = _medico_nombre(db, medico)
    return {
        "estado": cert.estado,
        "folio": cert.folio,
        "entidad": entidad,
        "nombre_medico": nombre_medico,
        "matricula_profesional": getattr(medico, "matricula_profesional", None) if medico else None,
        "fecha_inicio": cert.fecha_inicio_reposo,
        "fecha_fin": cert.fecha_fin_reposo,
        "fecha_emision": cert.fecha_emision,
        "paciente_enmascarado": _mask_patient(getattr(paciente, "nombres", None), getattr(paciente, "apellidos", None)),
        "vigente": cert.estado == "VIGENTE",
    }
