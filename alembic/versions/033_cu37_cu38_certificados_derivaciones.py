"""CU37/CU38 certificados medicos y derivaciones.

Revision ID: cu37_cu38_certificados_derivaciones_033
Revises: merge_heads_cu20_cu29_032
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "cu37_cu38_certificados_derivaciones_033"
down_revision = "merge_heads_cu20_cu29_032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "certificados_medicos",
        sa.Column("id_certificado", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("id_clinica", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("clinicas.id_clinica", ondelete="RESTRICT"), nullable=False),
        sa.Column("id_consulta", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("consultas.id_consulta", ondelete="RESTRICT"), nullable=False),
        sa.Column("id_paciente", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("pacientes.id_paciente", ondelete="RESTRICT"), nullable=False),
        sa.Column("id_medico_emisor", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("medicos.id_medico", ondelete="RESTRICT"), nullable=False),
        sa.Column("id_documento_clinico", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("documentos_clinicos.id_documento", ondelete="SET NULL"), nullable=True),
        sa.Column("tipo", sa.String(length=40), nullable=False),
        sa.Column("fecha_emision", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("fecha_inicio_reposo", sa.Date(), nullable=False),
        sa.Column("fecha_fin_reposo", sa.Date(), nullable=False),
        sa.Column("dias_reposo", sa.Integer(), nullable=False),
        sa.Column("diagnostico_resumen", sa.Text(), nullable=True),
        sa.Column("observaciones", sa.Text(), nullable=True),
        sa.Column("estado", sa.String(length=20), nullable=False, server_default="VIGENTE"),
        sa.Column("motivo_anulacion", sa.Text(), nullable=True),
        sa.Column("folio", sa.String(length=40), nullable=False),
        sa.Column("hash_documento", sa.String(length=64), nullable=False),
        sa.Column("firma_digital", sa.Text(), nullable=False),
        sa.Column("algoritmo_firma", sa.String(length=30), nullable=False, server_default="Ed25519"),
        sa.Column("key_id", sa.String(length=120), nullable=True),
        sa.Column("pdf_storage_key", sa.String(length=500), nullable=True),
        sa.Column("qr_validation_code", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("tipo IN ('REPOSO_MEDICO','BAJA_LABORAL','CONSTANCIA_ATENCION')", name="ck_certificados_tipo"),
        sa.CheckConstraint("estado IN ('VIGENTE','ANULADO')", name="ck_certificados_estado"),
        sa.CheckConstraint("dias_reposo >= 0", name="ck_certificados_dias_reposo"),
        sa.UniqueConstraint("id_clinica", "folio", name="uq_certificados_clinica_folio"),
        sa.UniqueConstraint("id_clinica", "qr_validation_code", name="uq_certificados_clinica_qr"),
        sa.UniqueConstraint("id_clinica", "id_medico_emisor", "idempotency_key_hash", name="uq_certificados_idempotencia"),
    )
    op.create_index("ix_certificados_clinica_paciente_fecha", "certificados_medicos", ["id_clinica", "id_paciente", "fecha_emision"])
    op.create_index("ix_certificados_clinica_medico_fecha", "certificados_medicos", ["id_clinica", "id_medico_emisor", "fecha_emision"])
    op.create_index("ix_certificados_folio", "certificados_medicos", ["folio"])

    op.create_table(
        "derivaciones_medicas",
        sa.Column("id_derivacion", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("id_clinica", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("clinicas.id_clinica", ondelete="RESTRICT"), nullable=False),
        sa.Column("id_consulta_origen", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("consultas.id_consulta", ondelete="RESTRICT"), nullable=False),
        sa.Column("id_paciente", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("pacientes.id_paciente", ondelete="RESTRICT"), nullable=False),
        sa.Column("id_medico_origen", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("medicos.id_medico", ondelete="RESTRICT"), nullable=False),
        sa.Column("id_medico_destino", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("medicos.id_medico", ondelete="SET NULL"), nullable=True),
        sa.Column("id_especialidad_destino", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("especialidades.id_especialidad", ondelete="RESTRICT"), nullable=False),
        sa.Column("id_cita_destino", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("citas.id_cita", ondelete="SET NULL"), nullable=True),
        sa.Column("prioridad", sa.String(length=20), nullable=False, server_default="MEDIA"),
        sa.Column("motivo_derivacion", sa.Text(), nullable=False),
        sa.Column("resumen_hce", sa.Text(), nullable=True),
        sa.Column("estado", sa.String(length=20), nullable=False, server_default="PENDIENTE"),
        sa.Column("fecha_vencimiento", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("prioridad IN ('NORMAL','MEDIA','ALTA','URGENTE')", name="ck_derivaciones_prioridad"),
        sa.CheckConstraint("estado IN ('PENDIENTE','AGENDADA','ATENDIDA','VENCIDA')", name="ck_derivaciones_estado"),
    )
    op.create_index("ix_derivaciones_clinica_paciente_estado", "derivaciones_medicas", ["id_clinica", "id_paciente", "estado"])
    op.create_index("ix_derivaciones_clinica_especialidad_estado", "derivaciones_medicas", ["id_clinica", "id_especialidad_destino", "estado"])
    op.create_index("ix_derivaciones_clinica_medico_destino_estado", "derivaciones_medicas", ["id_clinica", "id_medico_destino", "estado"])
    op.create_index(
        "uq_derivaciones_pendiente_activa",
        "derivaciones_medicas",
        ["id_clinica", "id_paciente", "id_especialidad_destino"],
        unique=True,
        postgresql_where=sa.text("estado = 'PENDIENTE'"),
        sqlite_where=sa.text("estado = 'PENDIENTE'"),
    )


def downgrade() -> None:
    op.drop_index("uq_derivaciones_pendiente_activa", table_name="derivaciones_medicas")
    op.drop_index("ix_derivaciones_clinica_medico_destino_estado", table_name="derivaciones_medicas")
    op.drop_index("ix_derivaciones_clinica_especialidad_estado", table_name="derivaciones_medicas")
    op.drop_index("ix_derivaciones_clinica_paciente_estado", table_name="derivaciones_medicas")
    op.drop_table("derivaciones_medicas")

    op.drop_index("ix_certificados_folio", table_name="certificados_medicos")
    op.drop_index("ix_certificados_clinica_medico_fecha", table_name="certificados_medicos")
    op.drop_index("ix_certificados_clinica_paciente_fecha", table_name="certificados_medicos")
    op.drop_table("certificados_medicos")
