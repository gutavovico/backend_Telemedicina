from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class DerivacionCreateRequest(BaseModel):
    id_consulta_origen: int = Field(..., gt=0)
    id_especialidad_destino: int = Field(..., gt=0)
    id_medico_destino: Optional[int] = Field(default=None, gt=0)
    prioridad: str = Field(default="MEDIA", pattern="^(NORMAL|MEDIA|ALTA|URGENTE)$")
    motivo_clinico: str = Field(..., min_length=3, max_length=4000)
    resumen_hce: Optional[str] = Field(default=None, max_length=8000)


class DerivacionEstadoRequest(BaseModel):
    estado: str = Field(..., pattern="^(ATENDIDA|PENDIENTE|AGENDADA|VENCIDA)$")


class DerivacionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_derivacion: int
    id_clinica: int
    id_consulta_origen: int
    id_paciente: int
    id_medico_origen: int
    id_medico_destino: Optional[int] = None
    id_especialidad_destino: int
    id_cita_destino: Optional[int] = None
    prioridad: str
    motivo_derivacion: str
    resumen_hce: Optional[str] = None
    estado: str
    fecha_vencimiento: date
    created_at: datetime
    updated_at: datetime
    paciente_nombre: Optional[str] = None
    medico_origen_nombre: Optional[str] = None
    medico_destino_nombre: Optional[str] = None
    especialidad_destino_nombre: Optional[str] = None


class DerivacionListResponse(BaseModel):
    items: list[DerivacionResponse]
    total: int
