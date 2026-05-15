"""Central re-export of every ORM model.

Alembic's ``env.py`` imports ``Base.metadata`` to discover tables for
``--autogenerate``.  Because SQLAlchemy only registers a model on
``Base`` when Python actually evaluates the class body, every model
module must be imported at least once before ``metadata.sorted_tables``
is called.  This package-level ``__init__`` handles that by re-exporting
every model and enum, so a single ``from app.models import ...`` is
sufficient everywhere — routers, services, seed scripts, and tests.
"""

# Re-export all models so Alembic autogenerate discovers them via Base.metadata
from app.models.user import User, UserRole
from app.models.specialty import Specialty
from app.models.hospital import Hospital
from app.models.patient import Patient, Vital, Gender, RecordedBy
from app.models.doctor import Doctor
from app.models.slot import Slot
from app.models.appointment import Appointment, AppointmentType, AppointmentStatus
from app.models.medication import Medication, MedicationStatus
from app.models.record import HealthRecord, RecordType
from app.models.report import Report, ReportStatus
from app.models.consent import Consent
from app.models.audit_log import AuditLog
from app.models.operations_metric import (
    OperationsMetric,
    DepartmentLoad,
    AIAlert,
    AlertLevel,
    TrendDirection,
)
from app.models.soap_note import SOAPNote, GeneratedBy, SOAPStatus
from app.models.grievance_ticket import GrievanceTicket, GrievanceStatus

__all__ = [
    "User",
    "UserRole",
    "Specialty",
    "Hospital",
    "Patient",
    "Vital",
    "Gender",
    "RecordedBy",
    "Doctor",
    "Slot",
    "Appointment",
    "AppointmentType",
    "AppointmentStatus",
    "Medication",
    "MedicationStatus",
    "HealthRecord",
    "RecordType",
    "Report",
    "ReportStatus",
    "Consent",
    "AuditLog",
    "OperationsMetric",
    "DepartmentLoad",
    "AIAlert",
    "AlertLevel",
    "TrendDirection",
    "SOAPNote",
    "GeneratedBy",
    "SOAPStatus",
    "GrievanceTicket",
    "GrievanceStatus",
]
