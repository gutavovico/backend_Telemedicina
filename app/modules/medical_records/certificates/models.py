from sqlalchemy import (
    BigInteger, CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func,
)
from sqlalchemy.orm import relationship
from app.core.database import Base


class CertificadoMedico(Base):
    __tablename__ = "certificados_medicos"

    id_certificado = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    id_clinica = Column(BigInteger().with_variant(Integer, "sqlite"), ForeignKey("clinicas.id_clinica", ondelete="RESTRICT"), nullable=False, index=True)
    id_consulta = Column(BigInteger().with_variant(Integer, "sqlite"), ForeignKey("consultas.id_consulta", ondelete="RESTRICT"), nullable=False, index=True)
    id_paciente = Column(BigInteger().with_variant(Integer, "sqlite"), ForeignKey("pacientes.id_paciente", ondelete="RESTRICT"), nullable=False, index=True)
    id_medico_emisor = Column(BigInteger().with_variant(Integer, "sqlite"), ForeignKey("medicos.id_medico", ondelete="RESTRICT"), nullable=False, index=True)
    id_documento_clinico = Column(BigInteger().with_variant(Integer, "sqlite"), ForeignKey("documentos_clinicos.id_documento", ondelete="SET NULL"), nullable=True)

    tipo = Column(String(40), nullable=False)
    fecha_emision = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    fecha_inicio_reposo = Column(Date, nullable=False)
    fecha_fin_reposo = Column(Date, nullable=False)
    dias_reposo = Column(Integer, nullable=False)
    diagnostico_resumen = Column(Text, nullable=True)
    observaciones = Column(Text, nullable=True)
    estado = Column(String(20), nullable=False, default="VIGENTE")
    motivo_anulacion = Column(Text, nullable=True)

    folio = Column(String(40), nullable=False)
    hash_documento = Column(String(64), nullable=False)
    firma_digital = Column(Text, nullable=False)
    algoritmo_firma = Column(String(30), nullable=False, default="Ed25519")
    key_id = Column(String(120), nullable=True)
    pdf_storage_key = Column(String(500), nullable=True)
    qr_validation_code = Column(String(64), nullable=False)
    idempotency_key_hash = Column(String(64), nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("id_clinica", "folio", name="uq_certificados_clinica_folio"),
        UniqueConstraint("id_clinica", "qr_validation_code", name="uq_certificados_clinica_qr"),
        UniqueConstraint("id_clinica", "id_medico_emisor", "idempotency_key_hash", name="uq_certificados_idempotencia"),
        CheckConstraint("tipo IN ('REPOSO_MEDICO','BAJA_LABORAL','CONSTANCIA_ATENCION')", name="ck_certificados_tipo"),
        CheckConstraint("estado IN ('VIGENTE','ANULADO')", name="ck_certificados_estado"),
        CheckConstraint("dias_reposo >= 0", name="ck_certificados_dias_reposo"),
        Index("ix_certificados_clinica_paciente_fecha", "id_clinica", "id_paciente", "fecha_emision"),
        Index("ix_certificados_clinica_medico_fecha", "id_clinica", "id_medico_emisor", "fecha_emision"),
        Index("ix_certificados_folio", "folio"),
    )

    consulta = relationship("Consulta", lazy="select")
    paciente = relationship("Paciente", lazy="select")
    medico_emisor = relationship("Medico", lazy="select")
    documento = relationship("DocumentoClinico", lazy="select")
