from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.dependencies import get_current_tenant_id, get_current_user
from app.modules.auth.models import Usuario
from app.modules.appointments.doctor_entity_links.dependencies import require_active_medical_link
from app.modules.medical_records.certificates import schemas, service

router = APIRouter(tags=["Certificados Médicos Digitales (CU37)"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.post("/api/v1/certificados", response_model=schemas.CertificadoResponse, status_code=201)
def emitir_certificado(
    payload: schemas.CertificadoCreateRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_active_medical_link),
    tenant_id: Optional[int] = Depends(get_current_tenant_id),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
):
    if tenant_id is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Tenant no resuelto")
    result, existed = service.emitir_certificado(db, user=current_user, tenant_id=tenant_id, payload=payload,
                                      idempotency_key=idempotency_key or "", client_ip=_client_ip(request))
    if existed:
        response.status_code = 200
    return result


@router.post("/api/v1/certificados/{id_certificado}/anular", response_model=schemas.CertificadoResponse)
def anular_certificado(
    id_certificado: int,
    payload: schemas.CertificadoAnularRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
    tenant_id: Optional[int] = Depends(get_current_tenant_id),
):
    if tenant_id is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Tenant no resuelto")
    return service.anular_certificado(db, user=current_user, tenant_id=tenant_id, id_certificado=id_certificado, motivo=payload.motivo_anulacion)


@router.get("/api/v1/certificados", response_model=schemas.CertificadoListResponse)
def listar_certificados(
    estado: Optional[str] = Query(default=None),
    id_paciente: Optional[int] = Query(default=None),
    fecha_desde: Optional[date] = Query(default=None),
    fecha_hasta: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
    tenant_id: Optional[int] = Depends(get_current_tenant_id),
):
    if tenant_id is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Tenant no resuelto")
    return service.listar_certificados(db, user=current_user, tenant_id=tenant_id, estado=estado, id_paciente=id_paciente,
                                       fecha_desde=fecha_desde, fecha_hasta=fecha_hasta, solo_mios=False)


@router.get("/api/v1/certificados/mios", response_model=schemas.CertificadoListResponse)
def listar_mis_certificados(
    estado: Optional[str] = Query(default=None),
    fecha_desde: Optional[date] = Query(default=None),
    fecha_hasta: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
    tenant_id: Optional[int] = Depends(get_current_tenant_id),
):
    if tenant_id is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Tenant no resuelto")
    return service.listar_certificados(db, user=current_user, tenant_id=tenant_id, estado=estado,
                                       fecha_desde=fecha_desde, fecha_hasta=fecha_hasta, solo_mios=True)


@router.get("/api/v1/certificados/{id_certificado}/pdf")
def descargar_pdf_certificado(
    id_certificado: int,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
    tenant_id: Optional[int] = Depends(get_current_tenant_id),
):
    if tenant_id is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Tenant no resuelto")
    content, folio = service.descargar_pdf_certificado(db, user=current_user, tenant_id=tenant_id, id_certificado=id_certificado)
    return Response(content=content, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{folio}.pdf"'})


@router.get("/api/v1/public/certificados/{folio}/validar", response_model=schemas.CertificadoPublicValidationResponse)
def validar_certificado_publico(
    folio: str,
    request: Request,
    db: Session = Depends(get_db),
):
    return service.validar_certificado_publico(db, folio=folio, client_ip=_client_ip(request))
