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
# M19.9 P2A — dual-mode scheduling models. Imported BEFORE slot (which
# references AvailabilityMode) so the enum is defined first.
from app.models.doctor_availability import (
    DoctorAvailability,
    AvailabilityOverride,
    AvailabilityMode,
    AvailabilityOverrideAction,
)
from app.models.slot import Slot
from app.models.appointment import Appointment, AppointmentType, AppointmentStatus
from app.models.opd_session import OpdSession, OpdSessionStatus
from app.models.doctor_analytics import DoctorAnalytics
from app.models.medication import Medication, MedicationStatus
from app.models.record import HealthRecord, RecordType
from app.models.report import Report, ReportStatus
from app.models.consent import Consent
from app.models.audit_log import AuditLog
from app.models.analytics_audit import AnalyticsAudit
# Aria-Voice telephony agent — call logs, transcripts, post-call analytics,
# and agent-health snapshots powering the Command Centre dashboard.
from app.models.voice_call import (
    VoiceCall,
    VoiceCallTurn,
    VoiceCallAnalytics,
    VoiceAgentHealth,
    VoiceCallStatus,
    VoiceCallOutcome,
    VoiceTurnRole,
    VoiceGroundingSource,
    VoiceSentiment,
    VoiceResolution,
    VoiceAnalyticsStatus,
)
from app.models.operations_metric import (
    OperationsMetric,
    DepartmentLoad,
    AIAlert,
    AlertLevel,
    TrendDirection,
)
from app.models.soap_note import SOAPNote, GeneratedBy, SOAPStatus
from app.models.grievance_ticket import GrievanceTicket, GrievanceStatus
from app.models.encounter import (
    Encounter,
    EncounterStatus,
    EncounterType,
    ConsultationNote,
    Diagnosis,
)
# IPD bed-management & admissions (nurse-portal Phase 0, IPD-portal Phase 2):
# wards, beds, admissions — the in-patient source of truth shared across
# portals — plus the admission-desk/ADT-ledger/housekeeping extensions.
from app.models.ipd import (
    Ward,
    Bed,
    Admission,
    WardType,
    BedStatus,
    AdmissionStatus,
    BedClass,
    AdmissionType,
    AdmissionSource,
    PayerMode,
    DischargeType,
    BedAssignment,
    AdmissionRequest,
    AdmissionRequestUrgency,
    AdmissionRequestStatus,
    BedClassTariff,
    HousekeepingTask,
    HousekeepingTaskStatus,
    ClearanceStatus,
    DischargeWorkflow,
    DischargeWorkflowState,
    DischargeSummary,
    DischargeSummaryStatus,
)
# Nursing workflow (nurse-portal Phase 2): tasks + SBAR shift handover.
from app.models.nursing import (
    NursingTask,
    ShiftHandover,
    MedicationAdministration,
    CarePlanItem,
    IntakeOutputEvent,
    ClinicalEscalation,
    NursingTaskType,
    TaskPriority,
    NursingTaskStatus,
    HandoverShift,
    HandoverStatus,
    MARStatus,
    CarePlanCategory,
    CarePlanStatus,
    IOKind,
    EscalationSeverity,
    EscalationStatus,
)
from app.models.lab_report import (
    LabReport,
    LabReportStatus,
    LabResultItem,
    LabResultStatus,
    LabReportSummary,
)
# Lab & Pathology portal (L1): test catalogue, orders, specimens, worklists
from app.models.test_catalog import (
    TestCatalog,
    TestDepartment,
    TestPanelItem,
)
from app.models.lab_order import (
    LabOrder,
    LabOrderItem,
    LabOrderItemStatus,
    LabOrderPriority,
    LabOrderStatus,
)
from app.models.lab_specimen import (
    LabSpecimen,
    LabWorklist,
    SpecimenRejectionReason,
    SpecimenStatus,
)
from app.models.lab_analyzer import (
    AnalyzerProtocol,
    AnalyzerResult,
    AnalyzerResultStatus,
)
from app.models.lab_qc import (
    QcMaterial,
    QcRun,
    QcStatus,
)
from app.models.lab_reagent import ReagentLot
from app.models.lab_histopath import HistopathCase, HistopathStatus
from app.models.prescription import (
    Prescription,
    PrescriptionStatus,
    PrescriptionItem,
    PrescriptionFulfillment,
    FulfillmentStatus,
    RefillRequest,
    RefillStatus,
    ValidationStatus,
)
# Pharmacy MVP: drug catalogue + interactions
from app.models.drug import (
    DrugMaster,
    DrugForm,
    ControlledSchedule,
    DrugInteraction,
    InteractionSeverity,
)
# Pharmacy MVP: physical stock (batches, FEFO)
from app.models.inventory import (
    InventoryBatch,
    BatchStatus,
)
# Inventory portal (Phase 1) — general non-drug supply chain: item master,
# store hierarchy, batch-level stock. Separate from pharmacy drug stock.
from app.models.inventory_portal import (
    InventoryItem,
    Store,
    SupplyBatch,
    ItemCategory,
    UnitOfMeasure,
    ItemStatus,
    StoreType,
    SupplyBatchStatus,
    Vendor,
    GoodsReceipt,
    GoodsReceiptLine,
    GoodsReceiptStatus,
    Indent,
    IndentLine,
    IndentStatus,
    IndentPriority,
    StockCount,
    StockCountLine,
    StockCountStatus,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseOrderStatus,
    PurchaseRequisition,
    PurchaseRequisitionLine,
    RequisitionStatus,
    VendorReturn,
    VendorReturnLine,
    VendorReturnReason,
    RecallNotice,
    RecallClass,
    RecallStatus,
    ColdChainExcursion,
    ColdChainBreach,
    ExcursionStatus,
    DemandForecast,
    ForecastStatus,
)
# Pharmacy MVP: workflow rows (counters, tokens, substitutions, PRs)
from app.models.pharmacy import (
    PharmacyCounter,
    PharmacyLane,
    PharmacyToken,
    TokenStatus,
    PrescriptionSubstitution,
    SubstitutionType,
    SubstitutionStatus,
    PurchaseRequest,
    PurchaseRequestStatus,
    PurchaseRequestTrigger,
)
from app.models.invoice import (
    Invoice,
    InvoiceStatus,
    InvoiceLineItem,
    LineItemCategory,
    Payment,
    PaymentMethod,
)
from app.models.billing_catalog import (
    DEFAULT_TENANT_ID,
    Payer,
    PayerType,
    RatePlan,
    Tariff,
    TariffCategory,
    TariffRate,
)
from app.models.billing_account import (
    BillingAccount,
    BillingAccountStatus,
    BillingAccountType,
    Charge,
    ChargeSource,
)
from app.models.package import Package, PackageCategory, PackageItem
from app.models.insurance_claim import ClaimEvent, ClaimStatus, InsuranceClaim
from app.models.ot import OtBooking, OtBookingStatus, OtTheatre
from app.models.notification import (
    Notification,
    NotificationEventType,
    NotificationChannel,
    NotificationStatus,
)
# Employee / HR & Workforce ERP portal (HR programme S1 — Employee Master)
from app.models.employee import (
    Department,
    Designation,
    Employee,
    EmployeeDocument,
    EmployeeLicense,
    EmploymentType,
    EmployeeStatus,
    LicenseType,
    LicenseStatus,
)
# HR programme S2 — Attendance & Leave
from app.models.attendance import (
    Shift,
    ShiftAssignment,
    AttendanceRecord,
    AttendanceStatus,
    AttendanceSource,
)
from app.models.leave import (
    LeaveType,
    LeaveBalance,
    LeaveRequest,
    LeaveRequestStatus,
)
# HR programme S3 — Payroll engine
from app.models.payroll import (
    SalaryStructure,
    SalaryComponent,
    PayrollRun,
    Payslip,
    ComponentType,
    CalcType,
    PayrollRunStatus,
)
# HR programme S4 — Statutory compliance
from app.models.statutory import StatutoryConfig, Statute
# HR programme P3.S1 — Credentialing & Privileging (healthcare moat)
from app.models.credentialing import (
    ClinicalPrivilege,
    CredentialingRecord,
    PrivilegeGrant,
    PrivilegeCategory,
    CredentialingStatus,
    GrantStatus,
)
# HR programme P3.S2 — Clinical rostering & skill-mix safety
from app.models.rostering import StaffingRequirement
# HR programme P3.S3 — On-call duty & CME/CPD tracking
from app.models.duty import (
    OnCallAssignment,
    CmeRecord,
    OnCallRole,
    CmeCategory,
)
# HR programme P3.S4 — Locum / contract clinician management
from app.models.locum import (
    LocumEngagement,
    LocumSession,
    LocumStatus,
    RateBasis,
)
# HR programme — Recruitment / ATS (first AI feature: resume parsing, HITL-gated)
from app.models.recruitment import (
    Candidate,
    CandidateStatus,
    JobRequisition,
    ParseStatus,
    RequisitionStatus,
)
# HR programme — Payroll anomaly detection (AI-assisted, HITL-gated)
from app.models.payroll_anomaly import (
    AnomalySeverity,
    AnomalyStatus,
    AnomalyType,
    PayrollAnomaly,
)
# HR programme Phase 2 — Performance / PMS (appraisals; feeds NABH A3)
from app.models.performance import (
    Appraisal,
    AppraisalCycle,
    AppraisalCycleStatus,
    AppraisalGoal,
    AppraisalStatus,
    SummaryStatus,
)
# HR programme Phase 2 — Training / L&D (feeds NABH A3 HRM.TRAINING)
from app.models.training import (
    TrainingCategory,
    TrainingCourse,
    TrainingRecord,
    TrainingRecordStatus,
    TrainingSession,
    TrainingSessionStatus,
)
# HR programme Phase 2 — Onboarding (pre-join → joined; converts to Employee)
from app.models.onboarding import (
    OnboardingCase,
    OnboardingStatus,
    OnboardingTask,
    TaskAssignee,
    TaskCategory,
    TaskStatus,
)
# HR programme Phase 2 — Reimbursements (expense claims; ESS + HR approval)
from app.models.reimbursement import (
    ReimbursementCategory,
    ReimbursementClaim,
    ReimbursementItem,
    ReimbursementStatus,
)
# HR programme Phase 2 — Loans (salary advances; ESS request + EMI schedule)
from app.models.loan import (
    EmployeeLoan,
    LoanRepayment,
    LoanStatus,
    LoanType,
    RepaymentStatus,
)
# HR programme Phase 2 — Exit + auto-FnF (lifecycle capstone)
from app.models.exit_ import (
    ClearanceItem,
    ClearanceStatus,
    ExitCase,
    ExitStatus,
    ExitType,
    SettlementStatus,
)
# HR programme Phase 2 — Attrition prediction (AI-assisted, HITL-gated)
from app.models.attrition import (
    AttritionRisk,
    RetentionActionStatus,
    RiskBand,
    RiskStatus,
)
# Blood Bank portal (Phase 0–1) — donors, donations, screening, unit inventory
from app.models.blood_bank import (
    BloodDonor,
    BloodDonation,
    DonationScreening,
    BloodUnit,
    BloodGroup,
    DonationType,
    DonorStatus,
    DeferralType,
    DonationStatus,
    ComponentType,
    BloodUnitStatus,
    ScreeningResult,
    ScreeningStatus,
    # Phase 2 — clinical transfusion loop
    BloodRequest,
    BloodCrossmatch,
    BloodTransfusion,
    TransfusionReaction,
    RequestPriority,
    BloodRequestStatus,
    CrossmatchMethod,
    CrossmatchResult,
    CrossmatchStatus,
    TransfusionStatus,
    ReactionType,
    ReactionSeverity,
    # Phase 3b — donation camps
    BloodCamp,
    CampStatus,
)
# Aria-on-WhatsApp programme — Phase 1: webhook foundation message log.
from app.models.whatsapp_message import (
    WhatsAppMessage,
    WhatsAppDirection,
    WhatsAppMessageType,
    WhatsAppMessageStatus,
)
# Aria-on-WhatsApp programme — Phase 2: wa_id ⇄ Patient identity links.
from app.models.whatsapp_link import WhatsAppLink, WhatsAppLinkMethod
# Aria-on-WhatsApp programme — Phase 3: no-show prevention check tracking.
from app.models.whatsapp_noshow_check import WhatsAppNoShowCheck, WhatsAppNoShowStatus
# Aria-on-WhatsApp programme — Phase 5: sweep-driven outbound reminder ledger.
from app.models.whatsapp_outbound_dispatch import WhatsAppOutboundDispatch
# Aria-on-WhatsApp programme — Phase 6: background outbound send queue.
from app.models.whatsapp_outbound_queue import WhatsAppOutboundQueue
# Aria-on-WhatsApp programme — Phase 7: analytics & conversation dashboard.
from app.models.whatsapp_analytics import (
    WhatsAppAnalyticsEvent,
    WhatsAppAnalyticsEventType,
    WhatsAppAnalyticsStatus,
    WhatsAppContactProfile,
    WhatsAppConversation,
    WhatsAppConversationAnalytics,
    WhatsAppConversationEndReason,
    WhatsAppConversationStatus,
    WhatsAppEntryStage,
    WhatsAppFallbackReason,
    WhatsAppLifecycleStage,
    WhatsAppMessageAnalytics,
    WhatsAppResolution,
    WhatsAppSentiment,
)
# Feedback ecosystem Phase 0 — shared engine foundation (question bank,
# templates, trigger rules, invitations, responses, derived signals).
from app.models.feedback import (
    EmployeeRecognition,
    RaterRelation,
    ReviewSlate,
    ReviewSlateRater,
    ReviewSlateStatus,
    ServiceRelationship,
    FeedbackQuestion,
    FeedbackScaleType,
    RespondentType,
    SurveyTemplate,
    SurveyTemplateQuestion,
    SurveyInstrumentType,
    SurveyTemplateStatus,
    FeedbackTriggerRule,
    FeedbackEventType,
    FeedbackChannel,
    FeedbackInvitation,
    InvitationStatus,
    FeedbackResponse,
    FeedbackAnswer,
    FeedbackSignal,
    FeedbackSignalSource,
)

_DUAL_MODE_SCHEDULING = [
    "DoctorAvailability",
    "AvailabilityOverride",
    "AvailabilityMode",
    "AvailabilityOverrideAction",
    "OpdSession",
    "OpdSessionStatus",
    "DoctorAnalytics",
]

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
    "AnalyticsAudit",
    # Aria-Voice telephony agent (Command Centre)
    "VoiceCall",
    "VoiceCallTurn",
    "VoiceCallAnalytics",
    "VoiceAgentHealth",
    "VoiceCallStatus",
    "VoiceCallOutcome",
    "VoiceTurnRole",
    "VoiceGroundingSource",
    "VoiceSentiment",
    "VoiceResolution",
    "VoiceAnalyticsStatus",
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
    "Encounter",
    "EncounterStatus",
    "EncounterType",
    "ConsultationNote",
    "Diagnosis",
    "Ward",
    "Bed",
    "Admission",
    "WardType",
    "BedStatus",
    "AdmissionStatus",
    # IPD portal (Phase 2) — admission-desk fields, ADT ledger, housekeeping
    "BedClass",
    "AdmissionType",
    "AdmissionSource",
    "PayerMode",
    "DischargeType",
    "BedAssignment",
    "AdmissionRequest",
    "AdmissionRequestUrgency",
    "AdmissionRequestStatus",
    "BedClassTariff",
    "HousekeepingTask",
    "HousekeepingTaskStatus",
    "ClearanceStatus",
    "DischargeWorkflow",
    "DischargeWorkflowState",
    "DischargeSummary",
    "DischargeSummaryStatus",
    "NursingTask",
    "ShiftHandover",
    "MedicationAdministration",
    "CarePlanItem",
    "IntakeOutputEvent",
    "ClinicalEscalation",
    "NursingTaskType",
    "TaskPriority",
    "NursingTaskStatus",
    "HandoverShift",
    "HandoverStatus",
    "MARStatus",
    "CarePlanCategory",
    "CarePlanStatus",
    "IOKind",
    "EscalationSeverity",
    "EscalationStatus",
    "LabReport",
    "LabReportStatus",
    "LabResultItem",
    "LabResultStatus",
    "LabReportSummary",
    # Lab & Pathology portal (L1)
    "TestCatalog",
    "TestDepartment",
    "TestPanelItem",
    "LabOrder",
    "LabOrderItem",
    "LabOrderItemStatus",
    "LabOrderPriority",
    "LabOrderStatus",
    "LabSpecimen",
    "LabWorklist",
    "SpecimenRejectionReason",
    "SpecimenStatus",
    "AnalyzerProtocol",
    "AnalyzerResult",
    "AnalyzerResultStatus",
    "QcMaterial",
    "QcRun",
    "QcStatus",
    "ReagentLot",
    "HistopathCase",
    "HistopathStatus",
    "Prescription",
    "PrescriptionStatus",
    "PrescriptionItem",
    "PrescriptionFulfillment",
    "FulfillmentStatus",
    "RefillRequest",
    "RefillStatus",
    "ValidationStatus",
    # Pharmacy MVP
    "DrugMaster",
    "DrugForm",
    "ControlledSchedule",
    "DrugInteraction",
    "InteractionSeverity",
    "InventoryBatch",
    "BatchStatus",
    # Inventory portal (Phase 1) — general non-drug supply chain
    "InventoryItem",
    "Store",
    "SupplyBatch",
    "ItemCategory",
    "UnitOfMeasure",
    "ItemStatus",
    "StoreType",
    "SupplyBatchStatus",
    "Vendor",
    "GoodsReceipt",
    "GoodsReceiptLine",
    "GoodsReceiptStatus",
    "Indent",
    "IndentLine",
    "IndentStatus",
    "IndentPriority",
    "StockCount",
    "StockCountLine",
    "StockCountStatus",
    "PurchaseOrder",
    "PurchaseOrderLine",
    "PurchaseOrderStatus",
    "PurchaseRequisition",
    "PurchaseRequisitionLine",
    "RequisitionStatus",
    "VendorReturn",
    "VendorReturnLine",
    "VendorReturnReason",
    "RecallNotice",
    "RecallClass",
    "RecallStatus",
    "ColdChainExcursion",
    "ColdChainBreach",
    "ExcursionStatus",
    "DemandForecast",
    "ForecastStatus",
    "PharmacyCounter",
    "PharmacyLane",
    "PharmacyToken",
    "TokenStatus",
    "PrescriptionSubstitution",
    "SubstitutionType",
    "SubstitutionStatus",
    "PurchaseRequest",
    "PurchaseRequestStatus",
    "PurchaseRequestTrigger",
    "Invoice",
    "InvoiceStatus",
    "InvoiceLineItem",
    "LineItemCategory",
    "Payment",
    "PaymentMethod",
    "DEFAULT_TENANT_ID",
    "Payer",
    "PayerType",
    "RatePlan",
    "Tariff",
    "TariffCategory",
    "TariffRate",
    "BillingAccount",
    "BillingAccountStatus",
    "BillingAccountType",
    "Charge",
    "ChargeSource",
    "Package",
    "PackageCategory",
    "PackageItem",
    "InsuranceClaim",
    "ClaimEvent",
    "ClaimStatus",
    "Notification",
    "NotificationEventType",
    "NotificationChannel",
    "NotificationStatus",
    # Employee / HR & Workforce ERP portal (HR programme S1)
    "Department",
    "Designation",
    "Employee",
    "EmployeeDocument",
    "EmployeeLicense",
    "EmploymentType",
    "EmployeeStatus",
    "LicenseType",
    "LicenseStatus",
    # HR programme S2 — Attendance & Leave
    "Shift",
    "ShiftAssignment",
    "AttendanceRecord",
    "AttendanceStatus",
    "AttendanceSource",
    "LeaveType",
    "LeaveBalance",
    "LeaveRequest",
    "LeaveRequestStatus",
    # HR programme S3 — Payroll engine
    "SalaryStructure",
    "SalaryComponent",
    "PayrollRun",
    "Payslip",
    "ComponentType",
    "CalcType",
    "PayrollRunStatus",
    # HR programme S4 — Statutory
    "StatutoryConfig",
    "Statute",
    # HR programme P3.S1 — Credentialing & Privileging
    "ClinicalPrivilege",
    "CredentialingRecord",
    "PrivilegeGrant",
    "PrivilegeCategory",
    "CredentialingStatus",
    "GrantStatus",
    # HR programme P3.S2 — Clinical rostering & skill-mix safety
    "StaffingRequirement",
    # HR programme P3.S3 — On-call duty & CME/CPD tracking
    "OnCallAssignment",
    "CmeRecord",
    "OnCallRole",
    "CmeCategory",
    # HR programme P3.S4 — Locum / contract clinician management
    "LocumEngagement",
    "LocumSession",
    "LocumStatus",
    "RateBasis",
    # HR programme — Recruitment / ATS (resume parsing, HITL-gated)
    "JobRequisition",
    "Candidate",
    "RequisitionStatus",
    "CandidateStatus",
    "ParseStatus",
    # HR programme — Payroll anomaly detection (AI-assisted, HITL-gated)
    "PayrollAnomaly",
    "AnomalyType",
    "AnomalySeverity",
    "AnomalyStatus",
    # HR programme Phase 2 — Performance / PMS (appraisals)
    "AppraisalCycle",
    "Appraisal",
    "AppraisalGoal",
    "AppraisalCycleStatus",
    "AppraisalStatus",
    "SummaryStatus",
    # HR programme Phase 2 — Training / L&D
    "TrainingCourse",
    "TrainingSession",
    "TrainingRecord",
    "TrainingCategory",
    "TrainingSessionStatus",
    "TrainingRecordStatus",
    # HR programme Phase 2 — Onboarding
    "OnboardingCase",
    "OnboardingTask",
    "OnboardingStatus",
    "TaskCategory",
    "TaskAssignee",
    "TaskStatus",
    # HR programme Phase 2 — Reimbursements
    "ReimbursementClaim",
    "ReimbursementItem",
    "ReimbursementCategory",
    "ReimbursementStatus",
    # HR programme Phase 2 — Loans
    "EmployeeLoan",
    "LoanRepayment",
    "LoanType",
    "LoanStatus",
    "RepaymentStatus",
    # HR programme Phase 2 — Exit + auto-FnF
    "ExitCase",
    "ClearanceItem",
    "ExitType",
    "ExitStatus",
    "SettlementStatus",
    "ClearanceStatus",
    # HR programme Phase 2 — Attrition prediction
    "AttritionRisk",
    "RiskBand",
    "RiskStatus",
    "RetentionActionStatus",
    # Blood Bank portal (Phase 0–1)
    "BloodDonor",
    "BloodDonation",
    "DonationScreening",
    "BloodUnit",
    "BloodGroup",
    "DonationType",
    "DonorStatus",
    "DeferralType",
    "DonationStatus",
    "ComponentType",
    "BloodUnitStatus",
    "ScreeningResult",
    "ScreeningStatus",
    # Blood Bank Phase 2 — clinical transfusion loop
    "BloodRequest",
    "BloodCrossmatch",
    "BloodTransfusion",
    "TransfusionReaction",
    "RequestPriority",
    "BloodRequestStatus",
    "CrossmatchMethod",
    "CrossmatchResult",
    "CrossmatchStatus",
    "TransfusionStatus",
    "ReactionType",
    "ReactionSeverity",
    # Blood Bank Phase 3b — donation camps
    "BloodCamp",
    "CampStatus",
    # Aria-on-WhatsApp programme Phase 1 — webhook foundation message log
    "WhatsAppMessage",
    "WhatsAppDirection",
    "WhatsAppMessageType",
    "WhatsAppMessageStatus",
    # Aria-on-WhatsApp programme Phase 2 — identity links
    "WhatsAppLink",
    "WhatsAppLinkMethod",
    # Aria-on-WhatsApp programme Phase 3 — no-show prevention
    "WhatsAppNoShowCheck",
    "WhatsAppNoShowStatus",
    "WhatsAppOutboundDispatch",
    "WhatsAppOutboundQueue",
    # Aria-on-WhatsApp programme Phase 7 — analytics & conversation dashboard
    "WhatsAppConversation",
    "WhatsAppConversationStatus",
    "WhatsAppConversationEndReason",
    "WhatsAppEntryStage",
    "WhatsAppMessageAnalytics",
    "WhatsAppConversationAnalytics",
    "WhatsAppAnalyticsEvent",
    "WhatsAppAnalyticsEventType",
    "WhatsAppAnalyticsStatus",
    "WhatsAppContactProfile",
    "WhatsAppLifecycleStage",
    "WhatsAppSentiment",
    "WhatsAppResolution",
    "WhatsAppFallbackReason",
    # Feedback ecosystem Phase 0 — shared engine foundation
    "EmployeeRecognition",
    "RaterRelation",
    "ReviewSlate",
    "ReviewSlateRater",
    "ReviewSlateStatus",
    "ServiceRelationship",
    "FeedbackQuestion",
    "FeedbackScaleType",
    "RespondentType",
    "SurveyTemplate",
    "SurveyTemplateQuestion",
    "SurveyInstrumentType",
    "SurveyTemplateStatus",
    "FeedbackTriggerRule",
    "FeedbackEventType",
    "FeedbackChannel",
    "FeedbackInvitation",
    "InvitationStatus",
    "FeedbackResponse",
    "FeedbackAnswer",
    "FeedbackSignal",
    "FeedbackSignalSource",
    *_DUAL_MODE_SCHEDULING,
]
