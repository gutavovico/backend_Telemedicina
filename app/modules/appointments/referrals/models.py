from sqlalchemy import (
    BigInteger, CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer, String, Text, func,
)
from sqlalchemy.orm import relationship
from app.core.database import Base


class DerivacionMedica(Base):
    __tablename__ = "derivaciones_medicas"

    id_derivacion = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    id_clinica = Column(BigInteger().with_variant(Integer, "sqlite"), ForeignKey("clinicas.id_clinica", ondelete="RESTRICT"), nullable=False, index=True)
    id_consulta_origen = Column(BigInteger().with_variant(Integer, "sqlite"), ForeignKey("consultas.id_consulta", ondelete="RESTRICT"), nullable=False)
    id_paciente = Column(BigInteger().with_variant(Integer, "sqlite"), ForeignKey("pacientes.id_paciente", ondelete="RESTRICT"), nullable=False, index=True)
    id_medico_origen = Column(BigInteger().with_variant(Integer, "sqlite"), ForeignKey("medicos.id_medico", ondelete="RESTRICT"), nullable=False)
    id_medico_destino = Column(BigInteger().with_variant(Integer, "sqlite"), ForeignKey("medicos.id_medico", ondelete="SET NULL"), nullable=True)
    id_especialidad_destino = Column(BigInteger().with_variant(Integer, "sqlite"), ForeignKey("especialidades.id_especialidad", ondelete="RESTRICT"), nullable=False)
    id_cita_destino = Column(BigInteger().with_variant(Integer, "sqlite"), ForeignKey("citas.id_cita", ondelete="SET NULL"), nullable=True)

    prioridad = Column(String(20), nullable=False, default="MEDIA")
    motivo_derivacion = Column(Text, nullable=False)
    resumen_hce = Column(Text, nullable=True)
    estado = Column(String(20), nullable=False, default="PENDIENTE")
    fecha_vencimiento = Column(Date, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("prioridad IN ('NORMAL','MEDIA','ALTA','URGENTE')", name="ck_derivaciones_prioridad"),
        CheckConstraint("estado IN ('PENDIENTE','AGENDADA','ATENDIDA','VENCIDA')", name="ck_derivaciones_estado"),
        Index("ix_derivaciones_clinica_paciente_estado", "id_clinica", "id_paciente", "estado"),
        Index("ix_derivaciones_clinica_especialidad_estado", "id_clinica", "id_especialidad_destino", "estado"),
        Index("ix_derivaciones_clinica_medico_destino_estado", "id_clinica", "id_medico_destino", "estado"),
    )

    consulta_origen = relationship("Consulta", lazy="select")
    paciente = relationship("Paciente", lazy="select")
    medico_origen = relationship("Medico", foreign_keys=[id_medico_origen], lazy="select")
    medico_destino = relationship("Medico", foreign_keys=[id_medico_destino], lazy="select")
    especialidad_destino = relationship("Especialidad", lazy="select")
    cita_destino = relationship("Cita", foreign_keys=[id_cita_destino], lazy="select")
