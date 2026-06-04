# Domain: EMR / Clinical Records

There is **no standalone "EMR" service** — the electronic record is the
composite of encounters, SOAP notes, structured records, and reports
surfaced through the doctor canvas and patient portal.

| Layer | Owns |
|---|---|
| Routers | `records.py` (`/api/records` generic record + report fetch) · clinical flows in `doctor_portal.py` (canvas, notes, IPD) · `lab_reports.py` · `prescriptions.py` |
| Services | `record_service.py` · `doctor_service.py` (notes/IPD) · `lab_report_service.py` · `prescription_service.py` |
| Models | `encounter.py` · `soap_note.py` · `record.py` · `report.py` · `medication.py` · `prescription.py` · `lab_report.py` |
| Frontend | `(doctor)` canvas (`PatientBanner`, `CanvasTabs`, `VitalsTable`, `MedicationsList`, `VisitHistory`, `SOAPEditor`) · `(portal)/records` · `(portal)/reports` |

**Key contracts**
- SOAP notes: signed = immutable; edits via `NoteAmendModal` (amendment rows).
- All AI-authored clinical content (SOAP, discharge) passes the HITL gate before persistence.

**Deep docs:** [`frontend/ARCHITECTURE.md §8,§9`](../../frontend/ARCHITECTURE.md) · [`backend/ARCHITECTURE.md §4,§5`](../../backend/ARCHITECTURE.md).
