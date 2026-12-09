from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class CertificadoCreateRequest(BaseModel):
    id_consulta: int = Field(..., gt=0)
    tipo: str = Field(..., pattern="^(REPOSO_MEDICO|BAJA_LABORAL|CONSTANCIA_ATENCION)$")
    fecha_inicio: date
    dias_reposo: int = Field(0, ge=0, le=365)
    observaciones: Optional[str] = Field(default=None, max_length=2000)


class CertificadoAnularRequest(BaseModel):
    motivo_anulacion: str = Field(..., min_length=3, max_length=1000)


class CertificadoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_certificado: int
    id_clinica: int
    id_consulta: int
    id_paciente: int
    id_medico_emisor: int
    id_documento_clinico: Optional[int] = None
    tipo: str
    fecha_emision: datetime
    fecha_inicio_reposo: date
    fecha_fin_reposo: date
    dias_reposo: int
    diagnostico_resumen: Optional[str] = None
    observaciones: Optional[str] = None
    estado: str
    motivo_anulacion: Optional[str] = None
    folio: str
    hash_documento: str
    algoritmo_firma: str
    key_id: Optional[str] = None
    qr_validation_code: str
    pdf_url: Optional[str] = None
    paciente_nombre: Optional[str] = None
    medico_nombre: Optional[str] = None
    matricula_profesional: Optional[str] = None
    entidad: Optional[str] = None


class CertificadoListResponse(BaseModel):
    items: list[CertificadoResponse]
    total: int


class CertificadoPublicValidationResponse(BaseModel):
    estado: str
    folio: str
    entidad: Optional[str] = None
    nombre_medico: Optional[str] = None
    matricula_profesional: Optional[str] = None
    fecha_inicio: Optional[date] = None
    fecha_fin: Optional[date] = None
    fecha_emision: Optional[datetime] = None
    paciente_enmascarado: Optional[str] = None
    vigente: bool
