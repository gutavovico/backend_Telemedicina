from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.dependencies import get_current_tenant_id, get_current_user
from app.modules.auth.models import Usuario
from app.modules.appointments.doctor_entity_links.dependencies import require_active_medical_link
from app.modules.appointments.referrals import schemas, service

router = APIRouter(tags=["Derivaciones Médicas (CU38)"])


@router.post("/api/v1/derivaciones", response_model=schemas.DerivacionResponse, status_code=201)
def crear_derivacion(
    payload: schemas.DerivacionCreateRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(require_active_medical_link),
    tenant_id: Optional[int] = Depends(get_current_tenant_id),
):
    if tenant_id is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Tenant no resuelto")
    return service.crear_derivacion(db, user=current_user, tenant_id=tenant_id, payload=payload)


@router.get("/api/v1/derivaciones", response_model=schemas.DerivacionListResponse)
def listar_derivaciones(
    estado: Optional[str] = Query(default=None),
    id_especialidad_destino: Optional[int] = Query(default=None),
    id_paciente: Optional[int] = Query(default=None),
    tipo: Optional[str] = Query(default=None, pattern="^(emitidas|recibidas)$"),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
    tenant_id: Optional[int] = Depends(get_current_tenant_id),
):
    if tenant_id is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Tenant no resuelto")
    return service.listar_derivaciones(db, user=current_user, tenant_id=tenant_id, estado=estado,
                                       id_especialidad_destino=id_especialidad_destino, id_paciente=id_paciente, tipo=tipo)


@router.get("/api/v1/derivaciones/mias", response_model=schemas.DerivacionListResponse)
def listar_mis_derivaciones(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
    tenant_id: Optional[int] = Depends(get_current_tenant_id),
):
    if tenant_id is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Tenant no resuelto")
    return service.listar_mis_derivaciones(db, user=current_user, tenant_id=tenant_id)


@router.patch("/api/v1/derivaciones/{id_derivacion}/estado", response_model=schemas.DerivacionResponse)
def cambiar_estado_derivacion(
    id_derivacion: int,
    payload: schemas.DerivacionEstadoRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
    tenant_id: Optional[int] = Depends(get_current_tenant_id),
):
    if tenant_id is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Tenant no resuelto")
    return service.cambiar_estado_derivacion(db, user=current_user, tenant_id=tenant_id, id_derivacion=id_derivacion, nuevo_estado=payload.estado)
