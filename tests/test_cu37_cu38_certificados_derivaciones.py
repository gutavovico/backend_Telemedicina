"""Pruebas CU37 (certificados) y CU38 (derivaciones) - Sprint 5."""
import base64
import json
import unittest
from datetime import date

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings

# Stub database module before importing models/routers that import app.core.database
import types, sys
from sqlalchemy.orm import declarative_base
fake_db = types.ModuleType('app.core.database')
Base = declarative_base()
def get_db():
    raise RuntimeError('override')
fake_db.Base = Base
fake_db.get_db = get_db
fake_db.engine = None
fake_db.async_engine = None
fake_db.SessionLocal = None
fake_db.AsyncSessionLocal = None
fake_db.get_async_db = None
sys.modules.setdefault('app.core.database', fake_db)

# import models to register tables
from app.modules.auth.models import Usuario  # noqa
from app.modules.medical_records.models import Paciente  # noqa
from app.modules.medical_records.hce.models import HistoriaClinica, Consulta, Diagnostico  # noqa
from app.modules.appointments.models import Cita, Medico, Especialidad, MedicoEspecialidad  # noqa
from app.modules.medical_records.clinical_documents.models import DocumentoClinico  # noqa
from app.modules.medical_records.certificates.models import CertificadoMedico  # noqa
from app.modules.appointments.referrals.models import DerivacionMedica  # noqa

from app.modules.medical_records.certificates.router import router as cert_router
from app.modules.appointments.referrals.router import router as ref_router
from app.modules.appointments.consultas.router import router as citas_router
from app.modules.auth.dependencies import get_current_user, get_current_tenant_id, get_required_tenant_id


class Sprint5CU37CU38TestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        priv = Ed25519PrivateKey.generate()
        pub = priv.public_key()
        settings.PRESCRIPTION_SIGNING_PRIVATE_KEY_BASE64 = base64.b64encode(priv.private_bytes_raw()).decode("ascii")
        settings.PRESCRIPTION_SIGNING_KEY_ID = "test-key-1"
        settings.PRESCRIPTION_VERIFICATION_KEYS_JSON = json.dumps({
            "test-key-1": base64.b64encode(pub.public_bytes_raw()).decode("ascii"),
        })
        settings.PRESCRIPTION_TELEMETRY_HMAC_KEY = "test-hmac-secret"
        settings.PRESCRIPTION_PUBLIC_BASE_URL = "http://testserver"

        cls.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        cls.SessionLocal = sessionmaker(bind=cls.engine, autocommit=False, autoflush=False, expire_on_commit=False)
        Base.metadata.create_all(cls.engine)

        def override_get_db():
            db = cls.SessionLocal()
            try:
                yield db
            finally:
                db.close()

        cls.app = FastAPI()
        cls.app.include_router(cert_router)
        cls.app.include_router(ref_router)
        cls.app.include_router(citas_router, prefix="/api/v1/citas")
        cls.app.dependency_overrides[get_db] = override_get_db
        cls.client = TestClient(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def setUp(self):
        self._reset_data()
        self._auth_as(2)  # medico consulta 45

    def tearDown(self):
        self.app.dependency_overrides.pop(get_current_user, None)
        self.app.dependency_overrides.pop(get_current_tenant_id, None)
        self.app.dependency_overrides.pop(get_required_tenant_id, None)

    def _db(self):
        return self.SessionLocal()

    def _reset_data(self):
        tables = [
            "derivaciones_medicas", "certificados_medicos", "documentos_clinicos",
            "notificaciones", "outbox_eventos", "dispositivos_autorizados",
            "auditoria", "diagnosticos", "consultas", "historias_clinicas",
            "citas", "medico_especialidad", "medicos", "especialidades",
            "pacientes", "usuarios", "roles", "clinicas",
        ]
        with self.engine.begin() as conn:
            for table in tables:
                try:
                    conn.exec_driver_sql(f"DELETE FROM {table}")
                except Exception:
                    pass
            conn.exec_driver_sql("INSERT INTO clinicas (id_clinica, nombre, estado) VALUES (1,'Clinica Uno','ACTIVO'),(2,'Clinica Dos','ACTIVO')")
            conn.exec_driver_sql("INSERT INTO roles (id_rol, id_clinica, nombre, estado) VALUES (1,1,'ADMIN','ACTIVO'),(2,1,'MEDICO','ACTIVO'),(3,1,'RECEPCION','ACTIVO'),(4,1,'PACIENTE','ACTIVO')")
            conn.exec_driver_sql(
                """INSERT INTO usuarios (id_usuario, id_clinica, id_rol, nombres, apellidos, correo, password_hash, estado, token_version,
                   notificaciones_push, notificaciones_email, notificaciones_sms) VALUES
                (1,1,1,'Admin','Uno','admin@test.com','h','activo',0,1,1,0),
                (2,1,2,'Carlos','Medico','medico@test.com','h','activo',0,1,1,0),
                (3,1,3,'Rocio','Recepcion','recep@test.com','h','activo',0,1,1,0),
                (4,1,4,'Maria','Paciente','pac@test.com','h','activo',0,1,1,0),
                (7,1,2,'Ana','Doctora','medico2@test.com','h','activo',0,1,1,0),
                (6,2,2,'Luis','Otro','medico3@test.com','h','activo',0,1,1,0)"""
            )
            conn.exec_driver_sql("INSERT INTO pacientes (id_paciente, id_clinica, id_usuario, nombres, apellidos, ci, fecha_nacimiento, genero, telefono, estado) VALUES (10,1,4,'Maria Renee','Morales Lopez','1234910','1990-01-01','F','700','ACTIVO'),(20,2,NULL,'Ana','Gomez','999','1995-01-01','F','701','ACTIVO')")
            conn.exec_driver_sql("INSERT INTO medicos (id_medico, id_usuario, matricula_profesional, estado) VALUES (3,2,'MP-84920-SC','activo'),(7,7,'MP-00007','activo'),(8,6,'MP-00008','activo')")
            conn.exec_driver_sql("INSERT INTO especialidades (id_especialidad, nombre, descripcion, estado) VALUES (1,'Cardiologia','Corazon','activo'),(2,'Dermatologia','Piel','activo')")
            conn.exec_driver_sql("INSERT INTO medico_especialidad (id_medico, id_especialidad, es_principal) VALUES (3,1,1),(7,2,1)")
            conn.exec_driver_sql("INSERT INTO citas (id_cita, id_clinica, id_paciente, id_medico, id_especialidad, fecha_cita, hora_inicio, hora_fin, fecha_hora_inicio, modalidad, motivo, estado, tipo_consulta) VALUES (100,1,10,3,1,'2026-12-10','09:00','09:30','2026-12-10 09:00:00','PRESENCIAL','Control','COMPLETADA','PRESENCIAL'),(200,2,20,8,1,'2026-12-10','10:00','10:30','2026-12-10 10:00:00','PRESENCIAL','Control','COMPLETADA','PRESENCIAL')")
            conn.exec_driver_sql("INSERT INTO historias_clinicas (id_historia, id_clinica, id_paciente, numero_historia) VALUES (1,1,10,'HCE-1'),(2,2,20,'HCE-2')")
            conn.exec_driver_sql("""INSERT INTO consultas (id_consulta, id_clinica, id_historia, id_cita, id_medico, motivo_consulta, sintomas, evolucion, plan_medico)
                VALUES (45,1,1,100,3,'Dolor','Dolor toracico','Estable','Reposo'), (47,2,2,200,8,'Otra','Tos','Estable','Jarabe')""")
            conn.exec_driver_sql("INSERT INTO diagnosticos (id_diagnostico, id_consulta, codigo_cie, descripcion, tipo) VALUES (1,45,'J06.9','Infeccion respiratoria aguda','presuntivo')")

    def _auth_as(self, user_id: int, tenant_id: int = 1):
        db = self._db()
        try:
            user = db.query(Usuario).filter(Usuario.id_usuario == user_id).first()
            assert user is not None
            db.expunge(user)
        finally:
            db.close()
        self.app.dependency_overrides[get_current_user] = lambda: user
        self.app.dependency_overrides[get_current_tenant_id] = lambda: tenant_id
        self.app.dependency_overrides[get_required_tenant_id] = lambda: tenant_id

    def _cert_payload(self):
        return {"id_consulta": 45, "tipo": "REPOSO_MEDICO", "fecha_inicio": "2026-12-08", "dias_reposo": 3, "observaciones": "Reposo relativo"}

    def test_pr501_idempotencia_certificado_no_duplica(self):
        h = {"Idempotency-Key": "cert-key-1"}
        r1 = self.client.post("/api/v1/certificados", json=self._cert_payload(), headers=h)
        self.assertEqual(r1.status_code, 201, r1.text)
        r2 = self.client.post("/api/v1/certificados", json=self._cert_payload(), headers=h)
        self.assertEqual(r2.status_code, 200, r2.text)
        b1, b2 = r1.json(), r2.json()
        self.assertEqual(b1["id_certificado"], b2["id_certificado"])
        self.assertEqual(b1["folio"], b2["folio"])
        db = self._db()
        try:
            n = db.execute(text("SELECT COUNT(*) FROM certificados_medicos")).scalar()
            self.assertEqual(n, 1)
        finally:
            db.close()

    def test_pr502_validacion_publica_enmascara_y_sin_diagnostico(self):
        r = self.client.post("/api/v1/certificados", json=self._cert_payload(), headers={"Idempotency-Key": "cert-key-2"})
        self.assertEqual(r.status_code, 201, r.text)
        folio = r.json()["folio"]
        pub = self.client.get(f"/api/v1/public/certificados/{folio}/validar")
        self.assertEqual(pub.status_code, 200, pub.text)
        body = pub.json()
        self.assertEqual(body["estado"], "VIGENTE")
        self.assertEqual(body["folio"], folio)
        self.assertTrue(body["vigente"])
        self.assertIn("paciente_enmascarado", body)
        self.assertNotIn("Maria Renee Morales Lopez", body["paciente_enmascarado"])
        dumped = json.dumps(body).lower()
        self.assertNotIn("diagnostico", dumped)
        self.assertNotIn("j06.9", dumped)
        self.assertNotIn("dolor toracico", dumped)

    def test_pr503_roles_no_medico_no_emiten_certificado(self):
        self._auth_as(3)
        r = self.client.post("/api/v1/certificados", json=self._cert_payload(), headers={"Idempotency-Key": "cert-key-3"})
        self.assertEqual(r.status_code, 403, r.text)
        self._auth_as(4)
        r = self.client.post("/api/v1/certificados", json=self._cert_payload(), headers={"Idempotency-Key": "cert-key-4"})
        self.assertEqual(r.status_code, 403, r.text)

    def _crear_derivacion(self):
        return self.client.post("/api/v1/derivaciones", json={
            "id_consulta_origen": 45,
            "id_especialidad_destino": 2,
            "prioridad": "MEDIA",
            "motivo_clinico": "Evaluacion dermatologica",
            "resumen_hce": "Lesion cutanea",
        })

    def test_pr504_derivacion_pendiente_duplicada_409(self):
        r1 = self._crear_derivacion()
        self.assertEqual(r1.status_code, 201, r1.text)
        r2 = self._crear_derivacion()
        self.assertEqual(r2.status_code, 409, r2.text)

    def test_pr505_agendar_desde_derivacion_vincula(self):
        rd = self._crear_derivacion()
        self.assertEqual(rd.status_code, 201, rd.text)
        id_derivacion = rd.json()["id_derivacion"]
        # El paciente agenda desde su portal
        self._auth_as(4)
        rc = self.client.post("/api/v1/citas", json={
            "id_paciente": 10, "id_medico": 7, "id_especialidad": 2,
            "fecha_cita": "2026-12-20", "hora_inicio": "10:00", "hora_fin": "10:30",
            "motivo": "Control por derivacion", "tipo_consulta": "PRESENCIAL", "id_derivacion": id_derivacion,
        })
        self.assertEqual(rc.status_code, 201, rc.text)
        id_cita = rc.json()["id_cita"]
        db = self._db()
        try:
            row = db.execute(text("SELECT estado, id_cita_destino FROM derivaciones_medicas WHERE id_derivacion=:id"), {"id": id_derivacion}).first()
            self.assertEqual(row[0], "AGENDADA")
            self.assertEqual(row[1], id_cita)
        finally:
            db.close()

    def test_pr506_cancelar_cita_vinculada_libera_derivacion(self):
        rd = self._crear_derivacion()
        id_derivacion = rd.json()["id_derivacion"]
        self._auth_as(4)  # paciente agenda
        rc = self.client.post("/api/v1/citas", json={
            "id_paciente": 10, "id_medico": 7, "id_especialidad": 2,
            "fecha_cita": "2026-12-21", "hora_inicio": "11:00", "hora_fin": "11:30",
            "motivo": "Control", "tipo_consulta": "PRESENCIAL", "id_derivacion": id_derivacion,
        })
        self.assertEqual(rc.status_code, 201, rc.text)
        id_cita = rc.json()["id_cita"]
        cancel = self.client.put(f"/api/v1/citas/{id_cita}", json={"estado": "CANCELADA"})
        self.assertEqual(cancel.status_code, 200, cancel.text)
        db = self._db()
        try:
            row = db.execute(text("SELECT estado, id_cita_destino FROM derivaciones_medicas WHERE id_derivacion=:id"), {"id": id_derivacion}).first()
            self.assertEqual(row[0], "PENDIENTE")
            self.assertIsNone(row[1])
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
