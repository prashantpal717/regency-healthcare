"""Inventory portal SHOWCASE seed — every functionality, MVP-presentation depth.

Run AFTER ``alembic upgrade head`` (targets the active DATABASE_URL):

    cd backend && python -m scripts.seed_inventory_showcase

Purpose
-------
Enrich the Inventory portal (and the leadership AI-analytics chatbot that
queries the same tables via ``semantic/inventory.yml``) with realistic,
internally consistent synthetic data — ≥30 records per functionality:

==========================  =====  ==============================================
Functionality               Rows   Story it tells on the dashboard
==========================  =====  ==============================================
Item master                 49     All 10 categories, ABC classes, HSN/GST,
                                   cold-chain + controlled flags, bilingual names
Stores                      30     10-store hierarchy × 3 branches (central →
                                   OT / ICU / ER / Lab / CSSD / wards / linen)
Supply batches              ~300   FEFO spread + crafted at-risk zone: low-stock,
                                   out-of-stock, near-expiry, expired, quarantined,
                                   recalled, consumed, reserved
Vendors                     32     GSTIN, lead times, contacts, 2 inactive
Goods receipts (GRN)        36     120-day inbound history, 14 fulfil POs
Indents (requisition→issue) 36     Full lifecycle incl. issued outflow that feeds
                                   the 30-day consumption analytics + forecasts
Stock counts                30     Cycle counts with variances + reason codes
Purchase orders             36     draft→approved→sent→partial→received→cancelled
Purchase requisitions       32     Incl. 10 converted (linked to their POs)
Vendor returns              30     All 6 debit-note reasons
Recall notices              30     27 closed history + 3 open (2 with live
                                   recalled batches for the trace demo)
Cold-chain excursions       32     4 open (batches quarantined) + QA history
AI demand forecasts         32     HITL spread: pending / accepted / dismissed
==========================  =====  ==============================================

Scope & safety
--------------
- **Destructive, but only within the inventory portal**: wipes and rebuilds
  the ``inventory_*`` portal tables. Pharmacy drug stock
  (:mod:`app.models.inventory`) and every other domain are untouched.
- Hospitals are matched by city (get-or-create), so stock attaches to the
  same branches the rest of the analytics demo uses.
- Document numbers use the exact per-year formats the services generate
  (``GRN-2026-000001``, ``INV-IND-…``, ``PO-…``, ``REQ-…``, ``RET-…``,
  ``RCL-…``) and are seeded contiguously from 1, so documents created live
  during the demo continue the sequence without collisions.
- All dates are relative to the run day — **re-run on the morning of the
  presentation** so "today / this week / last 30 days" queries stay fresh.
- All data is SYNTHETIC — no real PHI, no real vendors.
"""

from __future__ import annotations

import asyncio
import random
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal
from app.models.hospital import Hospital
from app.models.inventory_portal import (
    ColdChainBreach,
    ColdChainExcursion,
    DemandForecast,
    ExcursionStatus,
    ForecastStatus,
    GoodsReceipt,
    GoodsReceiptLine,
    GoodsReceiptStatus,
    Indent,
    IndentLine,
    IndentPriority,
    IndentStatus,
    InventoryItem,
    ItemCategory,
    ItemStatus,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseOrderStatus,
    PurchaseRequisition,
    PurchaseRequisitionLine,
    RecallClass,
    RecallNotice,
    RecallStatus,
    RequisitionStatus,
    StockCount,
    StockCountLine,
    StockCountStatus,
    Store,
    StoreType,
    SupplyBatch,
    SupplyBatchStatus,
    UnitOfMeasure,
    Vendor,
    VendorReturn,
    VendorReturnLine,
    VendorReturnReason,
)
from app.models.user import User, UserRole
from app.services.auth_service import hash_password

# Deterministic so every re-run produces the same showcase (dates shift with
# the run day, but the shape of the data is stable).
_RNG = random.Random(20260716)

_TODAY = date.today()
_NOW = datetime.now(UTC)

_BRANCHES = [("Kanpur", "Regency Kanpur"), ("Lucknow", "Regency Lucknow"),
             ("Gorakhpur", "Regency Gorakhpur")]

# Separation-of-duties actors stamped onto documents (raiser ≠ approver).
# Demo credentials only — synthetic accounts, same pattern as seed.py.
_USERS = [
    (UserRole.inventory_manager, "inventory@regencyhealth.co.in", "Inventory@4321"),  # noqa: S106
    (UserRole.store_keeper, "storekeeper@regencyhealth.co.in", "Stores@4321"),  # noqa: S106
    (UserRole.procurement_officer, "procurement@regencyhealth.co.in", "Procure@4321"),  # noqa: S106
]

# ── Item master (49 SKUs across all 10 categories) ────────────────────────────
# (code, name_en, name_hi, category, uom, pack, hsn, gst, reorder, abc,
#  cold_chain, controlled, track_expiry, cost_paise, manufacturer)
_C, _U = ItemCategory, UnitOfMeasure
_ITEMS = [
    # Consumables
    ("RH-SYR-2ML", "Disposable Syringe 2ml", "डिस्पोजेबल सिरिंज 2ml", _C.consumable, _U.piece, 1, "9018", 12, 500, "A", False, False, True, 250, "Hindustan Syringes"),
    ("RH-SYR-5ML", "Disposable Syringe 5ml", "डिस्पोजेबल सिरिंज 5ml", _C.consumable, _U.piece, 1, "9018", 12, 600, "A", False, False, True, 300, "Hindustan Syringes"),
    ("RH-IV-SET", "IV Infusion Set", "आईवी इन्फ्यूजन सेट", _C.consumable, _U.piece, 1, "9018", 12, 300, "A", False, False, True, 1800, "Polymed"),
    ("RH-CANN-20G", "IV Cannula 20G", "आईवी कैनुला 20G", _C.consumable, _U.piece, 1, "9018", 12, 400, "A", False, False, True, 900, "Vygon India"),
    ("RH-CANN-22G", "IV Cannula 22G", "आईवी कैनुला 22G", _C.consumable, _U.piece, 1, "9018", 12, 350, "B", False, False, True, 950, "Vygon India"),
    ("RH-GAUZE-STER", "Sterile Gauze Pads", "स्टेराइल गॉज पैड", _C.consumable, _U.pack, 10, "3005", 12, 500, "A", False, False, True, 1200, "Datt Mediproducts"),
    ("RH-COTTON-500", "Absorbent Cotton Roll 500g", "अवशोषक रुई रोल 500g", _C.consumable, _U.roll, 1, "3005", 12, 200, "B", False, False, True, 9500, "Bombay Dyeing Med"),
    ("RH-CREPE-10", "Crepe Bandage 10cm", "क्रेप बैंडेज 10cm", _C.consumable, _U.roll, 1, "3005", 12, 250, "B", False, False, True, 4200, "Datt Mediproducts"),
    ("RH-ECG-ELEC", "ECG Electrodes (pack of 50)", "ईसीजी इलेक्ट्रोड (50)", _C.consumable, _U.pack, 50, "9018", 12, 120, "B", False, False, True, 22000, "BPL Medical"),
    ("RH-URINE-BAG", "Urine Collection Bag", "मूत्र संग्रह बैग", _C.consumable, _U.piece, 1, "9018", 12, 200, "B", False, False, True, 1500, "Polymed"),
    ("RH-SPIRIT-500", "Surgical Spirit 500ml", "सर्जिकल स्पिरिट 500ml", _C.consumable, _U.bottle, 1, "2207", 18, 150, "C", False, True, True, 6500, "Bengal Chemicals"),
    # Surgical
    ("RH-BLADE-22", "Surgical Blade No.22", "सर्जिकल ब्लेड नं.22", _C.surgical, _U.box, 100, "9018", 12, 40, "B", False, False, True, 28000, "Kehr Surgical"),
    ("RH-SUT-SILK30", "Suture Silk 3-0", "सिवनी सिल्क 3-0", _C.surgical, _U.box, 12, "3006", 12, 30, "A", False, False, True, 96000, "Ethicon"),
    ("RH-SUT-VIC20", "Suture Vicryl 2-0", "सिवनी विक्रिल 2-0", _C.surgical, _U.box, 12, "3006", 12, 30, "A", False, False, True, 285000, "Ethicon"),
    ("RH-CATGUT-20", "Catgut Chromic 2-0", "कैटगट क्रोमिक 2-0", _C.surgical, _U.box, 12, "3006", 12, 20, "C", False, False, True, 180000, "Dolphin Sutures"),
    ("RH-OT-DRAPE", "Sterile OT Drape Sheet", "स्टेराइल ओटी ड्रेप शीट", _C.surgical, _U.piece, 1, "6307", 12, 100, "B", False, False, True, 8500, "Sterimed"),
    ("RH-SKIN-STAPLER", "Disposable Skin Stapler", "डिस्पोजेबल स्किन स्टेपलर", _C.surgical, _U.piece, 1, "9018", 12, 40, "C", False, False, True, 42000, "Meril Life"),
    # PPE
    ("RH-GLOVE-M", "Nitrile Examination Gloves (M)", "नाइट्राइल दस्ताने (M)", _C.ppe, _U.box, 100, "4015", 12, 400, "A", False, False, True, 25000, "Kanam Latex"),
    ("RH-GLOVE-L", "Nitrile Examination Gloves (L)", "नाइट्राइल दस्ताने (L)", _C.ppe, _U.box, 100, "4015", 12, 400, "A", False, False, True, 25000, "Kanam Latex"),
    ("RH-MASK-3PLY", "Surgical Mask 3-ply", "सर्जिकल मास्क 3-प्लाई", _C.ppe, _U.box, 50, "6307", 5, 350, "A", False, False, True, 18000, "Venus Safety"),
    ("RH-MASK-N95", "N95 Respirator Mask", "एन95 रेस्पिरेटर मास्क", _C.ppe, _U.box, 20, "6307", 5, 150, "A", False, False, True, 90000, "Venus Safety"),
    ("RH-GOWN-SURG", "Sterile Surgical Gown", "स्टेराइल सर्जिकल गाउन", _C.ppe, _U.piece, 1, "6210", 12, 120, "B", False, False, True, 19500, "Sterimed"),
    ("RH-FACE-SHIELD", "Protective Face Shield", "सुरक्षात्मक फेस शील्ड", _C.ppe, _U.piece, 1, "3926", 18, 80, "C", False, False, True, 4500, "Venus Safety"),
    # Reagents (lab)
    ("RH-CBC-REAG", "CBC Reagent Kit", "सीबीसी अभिकर्मक किट", _C.reagent, _U.vial, 1, "3822", 5, 60, "A", True, False, True, 65000, "Transasia Bio"),
    ("RH-PCR-KIT", "RT-PCR Test Kit", "आरटी-पीसीआर टेस्ट किट", _C.reagent, _U.vial, 1, "3822", 5, 40, "A", True, False, True, 320000, "Mylab Discovery"),
    ("RH-ELISA-HIV", "HIV ELISA Kit (96T)", "एचआईवी एलिसा किट (96T)", _C.reagent, _U.vial, 1, "3822", 5, 25, "B", True, False, True, 480000, "J. Mitra & Co"),
    ("RH-GLUC-STRIP", "Glucometer Strips (50)", "ग्लूकोमीटर स्ट्रिप्स (50)", _C.reagent, _U.pack, 50, "3822", 12, 150, "A", False, False, True, 55000, "Accu-Chek"),
    ("RH-BGRP-SERA", "Blood Grouping Antisera Kit", "रक्त समूह एंटीसेरा किट", _C.reagent, _U.vial, 1, "3822", 5, 30, "B", True, False, True, 120000, "Tulip Diagnostics"),
    ("RH-URINE-STRIP", "Urinalysis Strips 10P (100)", "यूरिनलिसिस स्ट्रिप्स 10P", _C.reagent, _U.bottle, 100, "3822", 12, 80, "B", False, False, True, 38000, "Siemens Healthineers"),
    # Linen (durable — no expiry)
    ("RH-BEDSHEET", "Hospital Bedsheet (White)", "अस्पताल चादर (सफेद)", _C.linen, _U.piece, 1, "6302", 5, 150, "B", False, False, False, 32000, "LinenCraft"),
    ("RH-PILLOW-CVR", "Pillow Cover", "तकिया कवर", _C.linen, _U.piece, 1, "6302", 5, 150, "C", False, False, False, 9000, "LinenCraft"),
    ("RH-OT-TOWEL", "OT Green Towel", "ओटी हरा तौलिया", _C.linen, _U.piece, 1, "6302", 5, 100, "C", False, False, False, 14000, "LinenCraft"),
    ("RH-PAT-GOWN", "Patient Gown", "रोगी गाउन", _C.linen, _U.piece, 1, "6211", 5, 120, "C", False, False, False, 26000, "LinenCraft"),
    # Equipment (durable — no expiry)
    ("RH-BP-DIGITAL", "Digital BP Monitor", "डिजिटल बीपी मॉनिटर", _C.equipment, _U.piece, 1, "9018", 18, 6, "C", False, False, False, 185000, "Omron"),
    ("RH-THERMO-IR", "Infrared Thermometer", "इन्फ्रारेड थर्मामीटर", _C.equipment, _U.piece, 1, "9025", 18, 8, "C", False, False, False, 120000, "Dr Trust"),
    ("RH-PULSE-OXI", "Fingertip Pulse Oximeter", "फिंगरटिप पल्स ऑक्सीमीटर", _C.equipment, _U.piece, 1, "9018", 18, 10, "C", False, False, False, 95000, "BPL Medical"),
    ("RH-NEBULIZER", "Compressor Nebulizer", "कंप्रेसर नेब्युलाइज़र", _C.equipment, _U.piece, 1, "9019", 18, 5, "C", False, False, False, 165000, "Philips"),
    ("RH-WHEELCHAIR", "Folding Wheelchair", "फोल्डिंग व्हीलचेयर", _C.equipment, _U.piece, 1, "8713", 5, 4, "C", False, False, False, 650000, "Karma Mobility"),
    # Instruments (durable — no expiry)
    ("RH-ARTERY-FCP", "Artery Forceps 6in", "आर्टरी फोर्सेप्स 6in", _C.instrument, _U.piece, 1, "9018", 12, 20, "C", False, False, False, 32000, "GPC Medical"),
    ("RH-SCISSOR-SET", "Surgical Scissors Set", "सर्जिकल कैंची सेट", _C.instrument, _U.set, 1, "9018", 12, 10, "C", False, False, False, 145000, "GPC Medical"),
    ("RH-LARYNGO", "Laryngoscope Set", "लैरिंगोस्कोप सेट", _C.instrument, _U.set, 1, "9018", 12, 3, "C", False, False, False, 850000, "Truphatek"),
    # Implants (serialised + controlled register)
    ("RH-ORTHO-PLATE", "Ortho Bone Plate SS (Set)", "ऑर्थो बोन प्लेट SS (सेट)", _C.implant, _U.set, 1, "9021", 5, 10, "B", False, True, True, 1250000, "OrthoTech"),
    ("RH-HIP-PROS", "Hip Prosthesis (Cemented)", "हिप प्रोस्थेसिस (सीमेंटेड)", _C.implant, _U.set, 1, "9021", 5, 4, "A", False, True, True, 4500000, "Meril Life"),
    ("RH-HERNIA-MESH", "Hernia Mesh 15x15cm", "हर्निया मेश 15x15cm", _C.implant, _U.piece, 1, "9021", 5, 20, "B", False, True, True, 380000, "Lotus Surgicals"),
    # Stationery (no expiry)
    ("RH-CASE-SHEET", "OPD Case Sheet Pad", "ओपीडी केस शीट पैड", _C.stationery, _U.piece, 1, "4820", 12, 100, "C", False, False, False, 8000, "Sunrise Stationers"),
    ("RH-A4-REAM", "A4 Paper Ream", "ए4 पेपर रीम", _C.stationery, _U.piece, 1, "4802", 12, 60, "C", False, False, False, 28000, "JK Paper"),
    ("RH-THERMAL-ROLL", "Thermal Printer Roll", "थर्मल प्रिंटर रोल", _C.stationery, _U.dozen, 12, "4811", 18, 120, "C", False, False, False, 3500, "Sunrise Stationers"),
    # Other
    ("RH-BATT-AA", "AA Batteries (pack of 10)", "एए बैटरियाँ (10)", _C.other, _U.pack, 10, "8506", 18, 50, "C", False, False, True, 22000, "Duracell"),
    ("RH-DIST-WATER", "Distilled Water 5L", "आसुत जल 5L", _C.other, _U.bottle, 1, "2853", 12, 60, "C", False, False, True, 12000, "AquaPure"),
]

# 10-store hierarchy per branch: (code, name_en, name_hi, type, nests_under_central)
_STORES = [
    ("CENTRAL", "Central Store", "केंद्रीय भंडार", StoreType.central, False),
    ("OT", "OT Sub-store", "ओटी उप-भंडार", StoreType.sub_store, True),
    ("ICU", "ICU Ward Store", "आईसीयू वार्ड भंडार", StoreType.ward, True),
    ("ER", "Emergency Store", "आपातकालीन भंडार", StoreType.department, True),
    ("LAB", "Lab Sub-store", "लैब उप-भंडार", StoreType.sub_store, True),
    ("CSSD", "CSSD Sub-store", "सीएसएसडी उप-भंडार", StoreType.sub_store, True),
    ("WARD-GEN", "General Ward Store", "सामान्य वार्ड भंडार", StoreType.ward, True),
    ("WARD-MAT", "Maternity Ward Store", "प्रसूति वार्ड भंडार", StoreType.ward, True),
    ("LINEN", "Linen Room", "लिनन कक्ष", StoreType.sub_store, True),
    ("STAT", "Stationery Store", "लेखन सामग्री भंडार", StoreType.department, True),
]

# Which sub-store (besides CENTRAL) an item's category typically stocks in.
_CATEGORY_SUBSTORES = {
    _C.consumable: ["ICU", "ER", "WARD-GEN", "WARD-MAT"],
    _C.surgical: ["OT"],
    _C.ppe: ["OT", "ICU", "ER"],
    _C.reagent: ["LAB"],
    _C.linen: ["LINEN", "WARD-GEN"],
    _C.equipment: [],
    _C.instrument: ["CSSD"],
    _C.implant: ["OT"],
    _C.stationery: ["STAT"],
    _C.other: [],
}

# 32 vendors: (name_en, name_hi | None, city, lead_time_days, is_active)
_VENDORS = [
    ("MedSupply Co", "मेडसप्लाई कंपनी", "Kanpur", 5, True),
    ("SurgiCare Distributors", "सर्जिकेयर वितरक", "Lucknow", 7, True),
    ("LabReagents India", "लैबरीजेंट्स इंडिया", "Gorakhpur", 10, True),
    ("Apex Surgicals", None, "Kanpur", 6, True),
    ("Sterimed Devices", None, "Lucknow", 8, True),
    ("UP Medical Agencies", None, "Kanpur", 4, True),
    ("Kanpur Surgical House", None, "Kanpur", 3, True),
    ("Lucknow Pharma Distributors", None, "Lucknow", 5, True),
    ("Ganga Medical Systems", None, "Kanpur", 9, True),
    ("BioGen Diagnostics", None, "Lucknow", 12, True),
    ("OrthoTech Implants", None, "Delhi", 14, True),
    ("SafeHands PPE", None, "Noida", 7, True),
    ("LinenCraft Hospital Textiles", None, "Kanpur", 10, True),
    ("Medline Traders", None, "Lucknow", 6, True),
    ("Precision Instruments Co", None, "Delhi", 15, True),
    ("Awadh Enterprises", None, "Lucknow", 5, True),
    ("Shree Balaji Medicals", None, "Gorakhpur", 4, True),
    ("Neelam Surgical Mart", None, "Kanpur", 5, True),
    ("Gorakhpur Medical Stores", None, "Gorakhpur", 3, True),
    ("Cardio Devices India", None, "Delhi", 18, True),
    ("VaxCold Chain Logistics", None, "Lucknow", 8, True),
    ("Sunrise Stationers", None, "Kanpur", 4, True),
    ("AquaPure Solutions", None, "Kanpur", 6, True),
    ("Delta Diagnostics", None, "Lucknow", 11, True),
    ("Everest Meditech", None, "Delhi", 13, True),
    ("Hind Surgical Works", None, "Kanpur", 7, True),
    ("Kaveri Healthcare Supplies", None, "Lucknow", 9, True),
    ("Mediquip Rentals", None, "Kanpur", 21, True),
    ("Noble Implant House", None, "Delhi", 16, True),
    ("Om Sai Distributors", None, "Gorakhpur", 5, True),
    ("Prakash Medical Hall", None, "Kanpur", 6, False),
    ("Radiant Labcare", None, "Lucknow", 12, False),
]

_CONTACTS = ["R. Sharma", "A. Verma", "S. Gupta", "N. Singh", "P. Mishra",
             "K. Srivastava", "M. Khan", "D. Tiwari"]

# ── Crafted at-risk demo states (item codes) ──────────────────────────────────
# Globally out of stock — no active batch anywhere (consumed history only).
_OUT_OF_STOCK = {"RH-ELISA-HIV", "RH-SKIN-STAPLER"}
# Globally below reorder point: code → fraction of reorder point on hand.
_LOW_STOCK = {"RH-MASK-N95": 0.55, "RH-SUT-VIC20": 0.50, "RH-GLUC-STRIP": 0.60,
              "RH-CATGUT-20": 0.45, "RH-HIP-PROS": 0.50}
# Near-expiry batches at the branch's central store: (code, branch_idx, days_left).
_NEAR_EXPIRY = [
    ("RH-CBC-REAG", 0, 12), ("RH-PCR-KIT", 1, 21), ("RH-SUT-SILK30", 2, 9),
    ("RH-BGRP-SERA", 0, 26), ("RH-IV-SET", 1, 18), ("RH-GAUZE-STER", 2, 25),
    ("RH-GLOVE-M", 0, 29), ("RH-URINE-STRIP", 1, 7), ("RH-CREPE-10", 2, 15),
    ("RH-ORTHO-PLATE", 0, 30), ("RH-ECG-ELEC", 1, 11), ("RH-SPIRIT-500", 2, 23),
]
# Already-expired batches still on the shelf: (code, branch_idx, days_past).
_EXPIRED = [
    ("RH-CATGUT-20", 0, 20), ("RH-URINE-BAG", 1, 35), ("RH-COTTON-500", 2, 12),
    ("RH-GLOVE-L", 0, 8), ("RH-OT-DRAPE", 1, 45), ("RH-CANN-22G", 2, 25),
]
# Cold-chain quarantine (open excursions point at these): (code, branch_idx).
_QUARANTINED = [("RH-PCR-KIT", 0), ("RH-CBC-REAG", 1), ("RH-BGRP-SERA", 2),
                ("RH-PCR-KIT", 2)]
# Open recalls with live recalled stock: (code, batch_number, [branch_idx, ...]).
_RECALLED = [("RH-HERNIA-MESH", "LOT26-RC01", [0]),
             ("RH-GLOVE-M", "LOT25-RC02", [1, 2])]


def _dt(days_ago: int, hour: int = 10) -> datetime:
    """A tz-aware timestamp ``days_ago`` days back at a fixed business hour."""
    base = _NOW - timedelta(days=days_ago)
    return base.replace(hour=hour, minute=_RNG.randint(0, 59), second=0, microsecond=0)


class _DocNumbers:
    """Contiguous per-prefix-per-year serials matching the services' formats.

    The services derive the next serial from ``COUNT(rows LIKE prefix%) + 1``,
    so seeding 1..N contiguously keeps live demo creations collision-free.
    """

    def __init__(self) -> None:
        self._counters: dict[str, int] = {}

    def next(self, prefix: str, year: int) -> str:
        key = f"{prefix}-{year}-"
        self._counters[key] = self._counters.get(key, 0) + 1
        return f"{key}{self._counters[key]:06d}"


_DOCS = _DocNumbers()
_BATCH_SEQ = 0


def _next_lot() -> str:
    global _BATCH_SEQ
    _BATCH_SEQ += 1
    return f"LOT26-{_BATCH_SEQ:04d}"


# ── Purge (inventory portal tables only, children → parents) ─────────────────


async def _purge(db: AsyncSession) -> None:
    """Wipe every inventory-portal table so the showcase rebuilds cleanly.

    Order respects FKs: forecasts → requisitions → (GRN lines before batches
    and GRNs before POs) → counts/indents/returns → compliance → batches →
    stores → vendors → items. Nothing outside ``inventory_*`` is touched.
    """
    for model in (
        DemandForecast,
        GoodsReceiptLine, GoodsReceipt,
        PurchaseRequisitionLine, PurchaseRequisition,
        PurchaseOrderLine, PurchaseOrder,
        VendorReturnLine, VendorReturn,
        StockCountLine, StockCount,
        IndentLine, Indent,
        ColdChainExcursion, RecallNotice,
        SupplyBatch,
    ):
        await db.execute(delete(model))
    # Child stores first (self-referential parent_store_id), then the rest.
    await db.execute(delete(Store).where(Store.parent_store_id.is_not(None)))
    await db.execute(delete(Store))
    await db.execute(delete(Vendor))
    await db.execute(delete(InventoryItem))


# ── Foundations: hospitals, users, catalogue, stores, vendors ─────────────────


async def _ensure_hospitals(db: AsyncSession) -> list[Hospital]:
    """Get-or-create one hospital per branch city (reuse existing branches)."""
    out: list[Hospital] = []
    for city, name in _BRANCHES:
        hosp = (await db.execute(select(Hospital).where(Hospital.city == city))).scalars().first()
        if hosp is None:
            hosp = Hospital(
                name_en=name, name_hi=name, slug=name.lower().replace(" ", "-"),
                city=city, phone="0512-000000", emergency_phone="0512-308111",
                total_beds=200, icu_beds=20, nabh_accredited=True,
            )
            db.add(hosp)
            await db.flush()
        out.append(hosp)
    return out


async def _ensure_users(db: AsyncSession) -> dict[UserRole, User]:
    """Get-or-create the three SoD actors stamped onto documents."""
    out: dict[UserRole, User] = {}
    for role, email, password in _USERS:
        user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if user is None:
            user = User(email=email, role=role, is_active=True,
                        password_hash=hash_password(password))
            db.add(user)
            await db.flush()
        out[role] = user
    return out


async def _seed_items(db: AsyncSession) -> dict[str, InventoryItem]:
    items: dict[str, InventoryItem] = {}
    for (code, en, hi, cat, uom, pack, hsn, gst, reorder, abc,
         cold, controlled, track_exp, cost, mfr) in _ITEMS:
        item = InventoryItem(
            item_code=code, barcode=f"890{abs(hash(code)) % 10**10:010d}",
            name_en=en, name_hi=hi, category=cat, uom=uom, pack_size=pack,
            hsn_code=hsn, gst_rate=gst,
            reorder_point=reorder, min_stock=max(1, reorder // 2),
            max_stock=reorder * 6, par_level=reorder * 2, abc_class=abc,
            is_cold_chain=cold, is_controlled=controlled, track_expiry=track_exp,
            default_cost_paise=cost, manufacturer=mfr, status=ItemStatus.active,
        )
        db.add(item)
        items[code] = item
    await db.flush()
    return items


async def _seed_stores(db: AsyncSession, hospitals: list[Hospital]) -> dict[tuple[int, str], Store]:
    stores: dict[tuple[int, str], Store] = {}
    for bi, hosp in enumerate(hospitals):
        central: Store | None = None
        for code, en, hi, stype, nested in _STORES:
            store = Store(
                hospital_id=hosp.id, code=code, name_en=en, name_hi=hi,
                store_type=stype,
                parent_store_id=central.id if (nested and central) else None,
                location_desc=f"{hosp.city} campus",
            )
            db.add(store)
            await db.flush()
            if stype == StoreType.central:
                central = store
            stores[(bi, code)] = store
    return stores


async def _seed_vendors(db: AsyncSession) -> list[Vendor]:
    vendors: list[Vendor] = []
    for i, (name, hi, city, lead, active) in enumerate(_VENDORS):
        pan = "".join(chr(65 + (i * 7 + k * 3) % 26) for k in range(5))
        slug = "".join(ch for ch in name.upper() if ch.isalpha())[:8]
        vendors.append(Vendor(
            code=f"VEND-{slug}", name_en=name, name_hi=hi,
            gstin=f"09{pan}{1000 + i:04d}{chr(65 + i % 26)}1Z{i % 10}",
            gln=f"890{i:010d}", contact_person=_CONTACTS[i % len(_CONTACTS)],
            phone=f"05{12 + i % 60:02d}-{2200000 + i * 137:07d}",
            email=f"sales@{slug.lower()}.example.in",
            address=f"{city}, Uttar Pradesh" if city != "Delhi" else "New Delhi",
            lead_time_days=lead, is_active=active,
        ))
    for v in vendors:
        db.add(v)
    await db.flush()
    return vendors


# ── Stock: supply batches with the crafted at-risk zone ───────────────────────


def _mk_batch(item: InventoryItem, store: Store, qty: int, *,
              expiry: date | None, status: SupplyBatchStatus = SupplyBatchStatus.active,
              batch_number: str | None = None, received_days_ago: int | None = None,
              reserved: int = 0, vendor_name: str | None = None) -> SupplyBatch:
    cost = int((item.default_cost_paise or 1000) * _RNG.uniform(0.9, 1.1))
    days = received_days_ago if received_days_ago is not None else _RNG.randint(10, 150)
    return SupplyBatch(
        item_id=item.id, store_id=store.id,
        batch_number=batch_number or _next_lot(),
        mfg_date=(_TODAY - timedelta(days=days + _RNG.randint(30, 90))) if expiry else None,
        expiry_date=expiry,
        quantity_available=qty, quantity_reserved=reserved,
        cost_price_paise=cost, mrp_paise=int(cost * 1.25),
        status=status, vendor_name=vendor_name or "MedSupply Co",
        received_at=_dt(days),
    )


def _normal_expiry(item: InventoryItem) -> date | None:
    if not item.track_expiry:
        return None
    # Cold-chain reagents run shorter shelf lives than shelf consumables.
    lo, hi = (60, 240) if item.is_cold_chain else (120, 540)
    return _TODAY + timedelta(days=_RNG.randint(lo, hi))


async def _seed_batches(
    db: AsyncSession,
    items: dict[str, InventoryItem],
    stores: dict[tuple[int, str], Store],
    vendors: list[Vendor],
) -> tuple[list[SupplyBatch], list[SupplyBatch]]:
    """Populate ~300 batches: healthy FEFO stock + every crafted demo state.

    Returns ``(all_batches, quarantined_batches)`` — the quarantined lots are
    handed to the excursion seeder so each open excursion points at real stock.
    """
    near_expiry = {(c, b): d for c, b, d in _NEAR_EXPIRY}
    batches: list[SupplyBatch] = []
    vendor_names = [v.name_en for v in vendors if v.is_active]

    def add(batch: SupplyBatch) -> SupplyBatch:
        db.add(batch)
        batches.append(batch)
        return batch

    for code, item in items.items():
        for bi in range(len(_BRANCHES)):
            central = stores[(bi, "CENTRAL")]
            vendor = _RNG.choice(vendor_names)

            if code in _OUT_OF_STOCK:
                # History only — a consumed batch keeps the item queryable
                # ("when did we last have it?") while alerts flag it as OUT.
                add(_mk_batch(item, central, 0, expiry=_normal_expiry(item),
                              status=SupplyBatchStatus.consumed,
                              received_days_ago=_RNG.randint(90, 180), vendor_name=vendor))
                continue

            if code in _LOW_STOCK:
                # Split the global fraction across the 3 branches so the
                # aggregate lands below the reorder point (low-stock alert).
                qty = max(1, int(item.reorder_point * _LOW_STOCK[code] / 3))
                add(_mk_batch(item, central, qty, expiry=_normal_expiry(item),
                              vendor_name=vendor))
                continue

            # Healthy stock: one or two central batches (A-class gets a second
            # lot so FEFO picking is visible) + one sub-store batch.
            central_qty = int(item.reorder_point * _RNG.uniform(0.5, 1.4)) or 1
            exp = _normal_expiry(item)
            if (code, bi) in near_expiry:
                exp = _TODAY + timedelta(days=near_expiry[(code, bi)])
            reserved = _RNG.choice([0, 0, 0, 0, min(5, central_qty)])
            add(_mk_batch(item, central, central_qty, expiry=exp,
                          reserved=reserved, vendor_name=vendor))
            if item.abc_class == "A":
                add(_mk_batch(item, central,
                              int(item.reorder_point * _RNG.uniform(0.4, 0.9)) or 1,
                              expiry=_normal_expiry(item), vendor_name=vendor))

            subs = _CATEGORY_SUBSTORES[item.category]
            if subs:
                sub = stores[(bi, subs[(bi + len(code)) % len(subs)])]
                add(_mk_batch(item, sub,
                              int(item.reorder_point * _RNG.uniform(0.15, 0.5)) or 1,
                              expiry=_normal_expiry(item), vendor_name=vendor))

    # Expired stock still on the shelf (dashboard "expired" alert + write-off story).
    for code, bi, days_past in _EXPIRED:
        item = items[code]
        add(_mk_batch(item, stores[(bi, "CENTRAL")],
                      max(2, item.reorder_point // 10),
                      expiry=_TODAY - timedelta(days=days_past),
                      status=SupplyBatchStatus.expired,
                      received_days_ago=days_past + 120))

    # Quarantined cold-chain lots — the open excursions point at these.
    quarantined: list[SupplyBatch] = []
    for code, bi in _QUARANTINED:
        item = items[code]
        quarantined.append(add(_mk_batch(
            item, stores[(bi, "LAB")], max(3, item.reorder_point // 4),
            expiry=_TODAY + timedelta(days=_RNG.randint(45, 120)),
            status=SupplyBatchStatus.quarantined, received_days_ago=_RNG.randint(3, 20),
            vendor_name="VaxCold Chain Logistics")))

    # Recalled lots (same manufacturer batch number across stores → trace demo).
    for code, lot, branch_idxs in _RECALLED:
        item = items[code]
        for bi in branch_idxs:
            for store_code in ("CENTRAL", "OT") if item.category == _C.implant else ("CENTRAL",):
                add(_mk_batch(item, stores[(bi, store_code)],
                              max(2, item.reorder_point // 5),
                              expiry=_TODAY + timedelta(days=200),
                              status=SupplyBatchStatus.recalled, batch_number=lot,
                              received_days_ago=_RNG.randint(20, 60)))

    # A little consumed history on fast movers (kept for audit trails).
    for code in ("RH-SYR-5ML", "RH-GLOVE-M", "RH-MASK-3PLY", "RH-IV-SET",
                 "RH-GAUZE-STER", "RH-CANN-20G"):
        item = items[code]
        for bi in range(len(_BRANCHES)):
            add(_mk_batch(item, stores[(bi, "CENTRAL")], 0,
                          expiry=_TODAY + timedelta(days=_RNG.randint(60, 200)),
                          status=SupplyBatchStatus.consumed,
                          received_days_ago=_RNG.randint(120, 200)))

    await db.flush()
    return batches, quarantined


# ── Procurement: POs → requisitions → GRNs → vendor returns ──────────────────


def _po_lines(items: dict[str, InventoryItem], n: int) -> list[tuple[InventoryItem, int, int]]:
    """Pick ``n`` orderable items with (qty, unit_cost) scaled to reorder size."""
    pool = [i for i in items.values() if i.category not in (_C.equipment, _C.instrument)]
    picks = _RNG.sample(pool, n)
    out = []
    for item in picks:
        qty = max(2, int(item.reorder_point * _RNG.uniform(0.5, 1.5)))
        out.append((item, qty, int((item.default_cost_paise or 1000) * _RNG.uniform(0.85, 1.05))))
    return out


async def _seed_purchase_orders(
    db: AsyncSession, hospitals: list[Hospital],
    stores: dict[tuple[int, str], Store], vendors: list[Vendor],
    items: dict[str, InventoryItem], users: dict[UserRole, User],
) -> list[PurchaseOrder]:
    """36 POs across the full lifecycle; received quantities match status."""
    statuses = ([PurchaseOrderStatus.draft] * 4 + [PurchaseOrderStatus.approved] * 5
                + [PurchaseOrderStatus.sent] * 9 + [PurchaseOrderStatus.partially_received] * 6
                + [PurchaseOrderStatus.received] * 8 + [PurchaseOrderStatus.cancelled] * 4)
    _RNG.shuffle(statuses)
    procurement, manager = users[UserRole.procurement_officer], users[UserRole.inventory_manager]
    active_vendors = [v for v in vendors if v.is_active]
    pos: list[PurchaseOrder] = []

    for i, status in enumerate(statuses):
        bi = i % 3
        vendor = active_vendors[i % len(active_vendors)]
        created = _dt(120 - i * 3 + _RNG.randint(0, 2))
        po = PurchaseOrder(
            po_number=_DOCS.next("PO", created.year),
            hospital_id=hospitals[bi].id, store_id=stores[(bi, "CENTRAL")].id,
            vendor_id=vendor.id, status=status,
            expected_date=created.date() + timedelta(days=vendor.lead_time_days or 7),
            raised_by=procurement.id, created_at=created,
        )
        if status != PurchaseOrderStatus.draft:
            po.approved_by = manager.id
            po.approved_at = created + timedelta(days=1)
        if status in (PurchaseOrderStatus.sent, PurchaseOrderStatus.partially_received,
                      PurchaseOrderStatus.received):
            po.sent_at = created + timedelta(days=2)
        if status == PurchaseOrderStatus.cancelled:
            po.notes = "Cancelled — consolidated into a bulk rate contract order."
        db.add(po)
        await db.flush()

        total = 0
        for item, qty, cost in _po_lines(items, _RNG.randint(1, 4)):
            if status == PurchaseOrderStatus.received:
                received = qty
            elif status == PurchaseOrderStatus.partially_received:
                received = max(1, qty // 2)
            else:
                received = 0
            db.add(PurchaseOrderLine(po_id=po.id, item_id=item.id,
                                     quantity_ordered=qty, quantity_received=received,
                                     unit_cost_paise=cost, created_at=created))
            total += qty * cost
        po.total_value_paise = total
        pos.append(po)
    return pos


async def _seed_requisitions(
    db: AsyncSession, hospitals: list[Hospital],
    stores: dict[tuple[int, str], Store], vendors: list[Vendor],
    items: dict[str, InventoryItem], users: dict[UserRole, User],
    pos: list[PurchaseOrder],
) -> list[PurchaseRequisition]:
    """32 purchase requisitions; 10 converted ones link to real POs."""
    statuses = ([RequisitionStatus.pending] * 10 + [RequisitionStatus.approved] * 8
                + [RequisitionStatus.rejected] * 4 + [RequisitionStatus.converted] * 10)
    _RNG.shuffle(statuses)
    keeper, manager = users[UserRole.store_keeper], users[UserRole.inventory_manager]
    convertible = [p for p in pos if p.status not in
                   (PurchaseOrderStatus.draft, PurchaseOrderStatus.cancelled)]
    active_vendors = [v for v in vendors if v.is_active]
    reqs: list[PurchaseRequisition] = []
    conv_i = 0

    for i, status in enumerate(statuses):
        bi = i % 3
        created = _dt(100 - i * 3 + _RNG.randint(0, 2))
        req = PurchaseRequisition(
            requisition_number=_DOCS.next("REQ", created.year),
            hospital_id=hospitals[bi].id, store_id=stores[(bi, "CENTRAL")].id,
            status=status, raised_by=keeper.id, created_at=created,
        )
        if status in (RequisitionStatus.approved, RequisitionStatus.converted):
            req.approved_by = manager.id
            req.approved_at = created + timedelta(days=1)
        if status == RequisitionStatus.rejected:
            req.approved_by = manager.id
            req.notes = "Rejected — sufficient stock after last GRN; re-raise next month."
        if status == RequisitionStatus.converted and conv_i < len(convertible):
            req.po_id = convertible[conv_i].id
            conv_i += 1
        db.add(req)
        await db.flush()

        for item, qty, _cost in _po_lines(items, _RNG.randint(1, 3)):
            db.add(PurchaseRequisitionLine(
                requisition_id=req.id, item_id=item.id, quantity=qty,
                suggested_vendor_id=active_vendors[(i + qty) % len(active_vendors)].id,
                created_at=created,
            ))
        reqs.append(req)
    return reqs


async def _seed_goods_receipts(
    db: AsyncSession, hospitals: list[Hospital],
    stores: dict[tuple[int, str], Store], vendors: list[Vendor],
    items: dict[str, InventoryItem], users: dict[UserRole, User],
    pos: list[PurchaseOrder], batches: list[SupplyBatch],
) -> list[GoodsReceipt]:
    """36 GRNs over ~120 days; 14 fulfil POs, the rest are direct receipts."""
    keeper = users[UserRole.store_keeper]
    # Index existing batches so GRN lines can point at the lot they created.
    batch_by_item_store: dict[tuple, SupplyBatch] = {}
    for b in batches:
        if b.status == SupplyBatchStatus.active:
            batch_by_item_store.setdefault((b.item_id, b.store_id), b)

    po_backed = [p for p in pos if p.status in
                 (PurchaseOrderStatus.received, PurchaseOrderStatus.partially_received)]
    grns: list[GoodsReceipt] = []
    item_list = list(items.values())
    active_vendors = [v for v in vendors if v.is_active]

    for i in range(36):
        po = po_backed[i] if i < len(po_backed) else None
        if po is not None:
            bi = next(k[0] for k, s in stores.items() if s.id == po.store_id)
            store, vendor_id = stores[(bi, "CENTRAL")], po.vendor_id
            received = (po.sent_at or _NOW) + timedelta(days=_RNG.randint(2, 8))
            hospital_id = po.hospital_id
        else:
            bi = i % 3
            # A few receipts land straight in Lab / OT sub-stores for realism.
            store = stores[(bi, ("CENTRAL", "CENTRAL", "LAB", "OT")[i % 4])]
            vendor_id = active_vendors[(i * 3) % len(active_vendors)].id
            received = _dt(max(0, 118 - i * 4 + _RNG.randint(0, 3)))
            hospital_id = hospitals[bi].id

        grn = GoodsReceipt(
            grn_number=_DOCS.next("GRN", received.year),
            hospital_id=hospital_id, store_id=store.id, vendor_id=vendor_id,
            po_id=po.id if po else None,
            invoice_number=f"SI/{received.year}/{2400 + i * 17}",
            invoice_date=received.date() - timedelta(days=1),
            status=GoodsReceiptStatus.received,
            received_by=keeper.id, received_at=received, created_at=received,
        )
        db.add(grn)
        await db.flush()

        total = 0
        for item in _RNG.sample(item_list, _RNG.randint(1, 4)):
            qty = max(2, int(item.reorder_point * _RNG.uniform(0.3, 1.0)))
            cost = int((item.default_cost_paise or 1000) * _RNG.uniform(0.85, 1.05))
            linked = batch_by_item_store.get((item.id, store.id))
            db.add(GoodsReceiptLine(
                grn_id=grn.id, item_id=item.id,
                batch_number=linked.batch_number if linked else _next_lot(),
                mfg_date=received.date() - timedelta(days=60),
                expiry_date=linked.expiry_date if linked
                else (received.date() + timedelta(days=365) if item.track_expiry else None),
                quantity=qty, cost_price_paise=cost, mrp_paise=int(cost * 1.25),
                supply_batch_id=linked.id if linked else None, created_at=received,
            ))
            total += qty * cost
        grn.total_value_paise = total
        grns.append(grn)
    return grns


async def _seed_vendor_returns(
    db: AsyncSession, hospitals: list[Hospital],
    stores: dict[tuple[int, str], Store], vendors: list[Vendor],
    items: dict[str, InventoryItem], users: dict[UserRole, User],
    batches: list[SupplyBatch],
) -> int:
    """30 debit-note returns covering all six reasons."""
    reasons = ([VendorReturnReason.damaged] * 8 + [VendorReturnReason.expired] * 8
               + [VendorReturnReason.wrong_item] * 5 + [VendorReturnReason.excess] * 5
               + [VendorReturnReason.recall] * 2 + [VendorReturnReason.other] * 2)
    _RNG.shuffle(reasons)
    keeper = users[UserRole.store_keeper]
    active_vendors = [v for v in vendors if v.is_active]
    notes_by_reason = {
        VendorReturnReason.damaged: "Cartons crushed in transit; photos shared with vendor.",
        VendorReturnReason.expired: "Short-dated stock returned per purchase policy (<90 days).",
        VendorReturnReason.wrong_item: "Vendor shipped a different gauge/size than ordered.",
        VendorReturnReason.excess: "Over-supplied against PO; excess returned for credit.",
        VendorReturnReason.recall: "Returned under manufacturer recall notice.",
        VendorReturnReason.other: "Quality deviation observed at receiving QC.",
    }
    batch_by_item_store: dict[tuple, SupplyBatch] = {}
    for b in batches:
        batch_by_item_store.setdefault((b.item_id, b.store_id), b)
    item_list = list(items.values())

    for i, reason in enumerate(reasons):
        bi = i % 3
        store = stores[(bi, "CENTRAL")]
        created = _dt(max(0, 115 - i * 4 + _RNG.randint(0, 3)))
        ret = VendorReturn(
            return_number=_DOCS.next("RET", created.year),
            hospital_id=hospitals[bi].id, store_id=store.id,
            vendor_id=active_vendors[(i * 5) % len(active_vendors)].id,
            reason=reason, created_by=keeper.id, created_at=created,
            notes=notes_by_reason[reason],
        )
        db.add(ret)
        await db.flush()

        total = 0
        for item in _RNG.sample(item_list, _RNG.randint(1, 3)):
            qty = max(1, int(item.reorder_point * _RNG.uniform(0.05, 0.25)))
            cost = item.default_cost_paise or 1000
            linked = batch_by_item_store.get((item.id, store.id))
            db.add(VendorReturnLine(return_id=ret.id, item_id=item.id,
                                    batch_id=linked.id if linked else None,
                                    quantity=qty, unit_cost_paise=cost, created_at=created))
            total += qty * cost
        ret.total_value_paise = total
    return len(reasons)


# ── Movement: indents (→ consumption analytics) + cycle counts ────────────────


async def _seed_indents(
    db: AsyncSession, hospitals: list[Hospital],
    stores: dict[tuple[int, str], Store], items: dict[str, InventoryItem],
    users: dict[UserRole, User],
) -> int:
    """36 indents; the 14 issued ones create the 30/90-day outflow that the
    consumption analytics and AI demand forecasts are computed from."""
    statuses = ([IndentStatus.pending] * 8 + [IndentStatus.approved] * 6
                + [IndentStatus.issued] * 14 + [IndentStatus.rejected] * 4
                + [IndentStatus.cancelled] * 4)
    _RNG.shuffle(statuses)
    keeper, manager = users[UserRole.store_keeper], users[UserRole.inventory_manager]
    requesting_codes = ["ICU", "ER", "OT", "WARD-GEN", "WARD-MAT", "LAB"]
    issue_days = iter(sorted(_RNG.sample(range(0, 45), 14)))  # spread issues over 45 days

    for i, status in enumerate(statuses):
        bi = i % 3
        req_store = stores[(bi, requesting_codes[i % len(requesting_codes)])]
        created = _dt(max(0, 90 - i * 2 + _RNG.randint(0, 2)))
        if status == IndentStatus.issued:
            issued_at = _dt(next(issue_days), hour=14)
            created = issued_at - timedelta(days=_RNG.randint(1, 3))
        indent = Indent(
            indent_number=_DOCS.next("INV-IND", created.year),
            hospital_id=hospitals[bi].id,
            requesting_store_id=req_store.id,
            source_store_id=stores[(bi, "CENTRAL")].id,
            status=status,
            priority=IndentPriority.urgent if i % 5 == 0 else IndentPriority.routine,
            raised_by=keeper.id, created_at=created,
        )
        if status in (IndentStatus.approved, IndentStatus.issued):
            indent.approved_by = manager.id
            indent.approved_at = created + timedelta(hours=6)
        if status == IndentStatus.issued:
            indent.issued_by = keeper.id
            indent.issued_at = issued_at
        if status == IndentStatus.rejected:
            indent.approved_by = manager.id
            indent.notes = "Rejected — ward par level already met this week."
        if status == IndentStatus.cancelled:
            indent.notes = "Withdrawn by requester (duplicate of an earlier indent)."
        db.add(indent)
        await db.flush()

        pool = [it for it in items.values()
                if it.category in (_C.consumable, _C.ppe, _C.surgical, _C.reagent, _C.linen)]
        for item in _RNG.sample(pool, _RNG.randint(1, 4)):
            requested = max(2, int(item.reorder_point * _RNG.uniform(0.1, 0.4)))
            approved = None
            issued = 0
            if status in (IndentStatus.approved, IndentStatus.issued):
                approved = max(1, int(requested * _RNG.uniform(0.7, 1.0)))
            if status == IndentStatus.issued:
                issued = approved or requested
            db.add(IndentLine(indent_id=indent.id, item_id=item.id,
                              quantity_requested=requested, quantity_approved=approved,
                              quantity_issued=issued, created_at=created))
    return len(statuses)


async def _seed_stock_counts(
    db: AsyncSession, hospitals: list[Hospital],
    stores: dict[tuple[int, str], Store], users: dict[UserRole, User],
    batches: list[SupplyBatch],
) -> int:
    """30 cycle counts (24 completed w/ variances, 3 clean, 3 in progress)."""
    keeper = users[UserRole.store_keeper]
    count_store_codes = ["CENTRAL", "OT", "LAB", "WARD-GEN", "ICU",
                         "LINEN", "ER", "CSSD", "STAT", "WARD-MAT"]
    reason_codes = ["damaged", "count_error", "expiry_writeoff", "pilferage"]
    batches_by_store: dict = {}
    for b in batches:
        if b.status == SupplyBatchStatus.active and b.quantity_available > 0:
            batches_by_store.setdefault(b.store_id, []).append(b)

    made = 0
    for i in range(30):
        bi = i % 3
        store = stores[(bi, count_store_codes[i % len(count_store_codes)])]
        # 3 recent counts still in progress; 3 completed with zero variance.
        in_progress = i >= 27
        clean = 24 <= i < 27
        created = _dt(2 if in_progress else max(1, 88 - i * 3))
        count = StockCount(
            count_number=_DOCS.next("INV-CNT", created.year),
            hospital_id=hospitals[bi].id, store_id=store.id,
            status=StockCountStatus.in_progress if in_progress else StockCountStatus.completed,
            counted_by=keeper.id, created_at=created,
            completed_at=None if in_progress else created + timedelta(hours=5),
            notes="Monthly ABC cycle count" if i % 2 == 0 else "Surprise spot check",
        )
        db.add(count)
        await db.flush()

        pool = batches_by_store.get(store.id, [])
        for j, batch in enumerate(_RNG.sample(pool, min(len(pool), _RNG.randint(3, 6)))):
            if in_progress:
                # Half the lines still awaiting a physical count entry.
                counted = batch.quantity_available if j % 2 == 0 else None
                variance = 0 if counted is not None else None
                applied = False
                reason = None
            else:
                variance = 0 if clean else _RNG.choice([0, 0, -1, -2, -3, 1, 2])
                # Completed counts wrote counted_qty back onto the batch, so
                # the batch's current quantity IS the counted figure.
                counted = batch.quantity_available
                applied = variance != 0
                reason = _RNG.choice(reason_codes) if variance < 0 else (
                    "found_stock" if variance > 0 else None)
            db.add(StockCountLine(
                count_id=count.id, batch_id=batch.id, item_id=batch.item_id,
                system_qty=(counted if counted is not None else batch.quantity_available)
                - (variance or 0),
                counted_qty=counted, variance=variance,
                reason_code=reason, applied=applied, created_at=created,
            ))
        made += 1
    return made


# ── Compliance: recalls + cold-chain excursions ───────────────────────────────


async def _seed_recalls(
    db: AsyncSession, hospitals: list[Hospital],
    items: dict[str, InventoryItem], users: dict[UserRole, User],
    batches: list[SupplyBatch],
) -> int:
    """30 recall notices: 27 closed history + 3 open (2 with live stock)."""
    manager = users[UserRole.inventory_manager]
    classes = [RecallClass.class_i] * 3 + [RecallClass.class_ii] * 15 + [RecallClass.class_iii] * 12
    _RNG.shuffle(classes)
    reasons = [
        "Manufacturer advisory — sterility assurance failure in the affected lot.",
        "CDSCO field safety notice — packaging seal integrity defect.",
        "Vendor-initiated recall — labelling mismatch on outer carton.",
        "Batch failed post-market potency testing at the manufacturer.",
        "Particulate matter reported in a sibling lot; precautionary recall.",
    ]
    recallable = [i for i in items.values() if i.track_expiry]
    made = 0

    # Open recalls #1/#2 point at the crafted recalled batches (trace demo).
    for code, lot, _branches in _RECALLED:
        item = items[code]
        matching = [b for b in batches if b.batch_number == lot]
        created = _dt(_RNG.randint(2, 6))
        db.add(RecallNotice(
            recall_number=_DOCS.next("RCL", created.year),
            hospital_id=None,  # group-wide
            item_id=item.id, batch_number=lot,
            recall_class=RecallClass.class_i if item.category == _C.implant else RecallClass.class_ii,
            status=RecallStatus.open, reason=reasons[made % len(reasons)],
            affected_batch_count=len(matching),
            affected_quantity=sum(b.quantity_available for b in matching),
            initiated_by=manager.id, created_at=created,
            notes="Stock quarantined across stores; awaiting vendor pickup.",
        ))
        made += 1

    # Open recall #3 — trace ran clean (no units on the shelf), pending closure.
    created = _dt(1)
    db.add(RecallNotice(
        recall_number=_DOCS.next("RCL", created.year),
        hospital_id=hospitals[0].id, item_id=items["RH-SYR-5ML"].id,
        batch_number="LOT25-9981", recall_class=RecallClass.class_iii,
        status=RecallStatus.open, reason=reasons[2],
        affected_batch_count=0, affected_quantity=0,
        initiated_by=manager.id, created_at=created,
        notes="Trace complete — no on-hand stock from the affected lot; closing after vendor confirmation.",
    ))
    made += 1

    # 27 closed historical recalls spread over ~18 months (some last year,
    # numbered under the RCL-<prior-year>- sequence like real history).
    for k in range(27):
        item = recallable[(k * 5) % len(recallable)]
        days_ago = 30 + k * 18
        created = _dt(days_ago)
        db.add(RecallNotice(
            recall_number=_DOCS.next("RCL", created.year),
            hospital_id=hospitals[k % 3].id if k % 4 else None,
            item_id=item.id, batch_number=f"LOT{created.year % 100}-{7000 + k * 13}",
            recall_class=classes[k % len(classes)],
            status=RecallStatus.closed, reason=reasons[k % len(reasons)],
            affected_batch_count=_RNG.randint(1, 4),
            affected_quantity=_RNG.randint(5, 120),
            initiated_by=manager.id, created_at=created,
            closed_at=created + timedelta(days=_RNG.randint(3, 25)),
        ))
        made += 1
    return made


async def _seed_excursions(
    db: AsyncSession, hospitals: list[Hospital],
    stores: dict[tuple[int, str], Store], items: dict[str, InventoryItem],
    users: dict[UserRole, User], quarantined: list[SupplyBatch],
) -> int:
    """32 cold-chain excursions: 4 open on quarantined lots + QA history."""
    keeper = users[UserRole.store_keeper]
    made = 0
    cold_items = [i for i in items.values() if i.is_cold_chain]

    # 4 OPEN excursions — one per crafted quarantined batch, recorded recently.
    for n, batch in enumerate(quarantined):
        bi = next(k[0] for k, s in stores.items() if s.id == batch.store_id)
        recorded = _dt(n + 1, hour=6)
        db.add(ColdChainExcursion(
            hospital_id=hospitals[bi].id, store_id=batch.store_id,
            item_id=batch.item_id, batch_id=batch.id,
            temperature_c=round(_RNG.uniform(9.2, 14.8), 1),
            breach_type=ColdChainBreach.high,
            duration_minutes=_RNG.randint(45, 360),
            status=ExcursionStatus.open, recorded_at=recorded,
            recorded_by=keeper.id, created_at=recorded,
            notes="Fridge compressor fault overnight; lot quarantined pending QA review.",
        ))
        made += 1

    # 28 resolved excursions over the last ~6 months (20 released, 8 discarded).
    outcomes = [ExcursionStatus.released] * 20 + [ExcursionStatus.discarded] * 8
    _RNG.shuffle(outcomes)
    for k, outcome in enumerate(outcomes):
        bi = k % 3
        item = cold_items[k % len(cold_items)]
        high = k % 4 != 3  # mostly warm excursions; occasional freeze event
        recorded = _dt(7 + k * 6, hour=5)
        db.add(ColdChainExcursion(
            hospital_id=hospitals[bi].id,
            store_id=stores[(bi, "LAB" if k % 3 else "CENTRAL")].id,
            item_id=item.id, batch_id=None,
            temperature_c=round(_RNG.uniform(8.6, 13.5), 1) if high
            else round(_RNG.uniform(-3.0, 1.4), 1),
            breach_type=ColdChainBreach.high if high else ColdChainBreach.low,
            duration_minutes=_RNG.randint(20, 300),
            status=outcome, recorded_at=recorded,
            recorded_by=keeper.id, created_at=recorded,
            notes="QA released after stability review." if outcome == ExcursionStatus.released
            else "Potency could not be assured; stock written off.",
        ))
        made += 1
    return made


# ── AI demand forecasts (HITL) ────────────────────────────────────────────────


async def _seed_forecasts(
    db: AsyncSession, hospitals: list[Hospital],
    items: dict[str, InventoryItem], users: dict[UserRole, User],
    reqs: list[PurchaseRequisition],
) -> int:
    """32 forecast suggestions across the HITL states (never auto-ordered)."""
    manager = users[UserRole.inventory_manager]
    statuses = ([ForecastStatus.pending] * 14 + [ForecastStatus.accepted] * 10
                + [ForecastStatus.dismissed] * 8)
    fast_movers = [i for i in items.values()
                   if i.abc_class in ("A", "B")
                   and i.category in (_C.consumable, _C.ppe, _C.reagent, _C.surgical)]
    pending_reqs = [r for r in reqs if r.status == RequisitionStatus.pending]
    accepted_linked = 0
    made = 0

    for k, status in enumerate(statuses):
        item = fast_movers[k % len(fast_movers)]
        bi = k % 3
        avg_daily = round(max(0.3, item.reorder_point / _RNG.uniform(12, 25)), 1)
        total_out = int(avg_daily * 90)
        lead = _RNG.randint(4, 12)
        on_hand = int(item.reorder_point * (_RNG.uniform(1.1, 2.2)
                                            if status == ForecastStatus.dismissed
                                            else _RNG.uniform(0.3, 0.9)))
        suggested = max(0, int(avg_daily * (lead + 14) + item.min_stock - on_hand))
        if status != ForecastStatus.dismissed:
            suggested = max(suggested, item.reorder_point // 2)
        created = _dt(max(0, 20 - k))
        rationale = (
            f"~{avg_daily}/day issued over the last 90 days against {on_hand} on hand; "
            f"with a {lead}-day vendor lead time cover drops below the safety floor "
            f"inside {max(1, int(on_hand / max(avg_daily, 0.1)))} days."
            if status != ForecastStatus.dismissed else
            f"Usage of ~{avg_daily}/day is fully covered by {on_hand} on hand "
            f"(> par level); reorder can safely wait for the next cycle."
        )
        fc = DemandForecast(
            hospital_id=hospitals[bi].id, item_id=item.id,
            window_days=90, total_out=total_out, avg_daily_use=avg_daily,
            on_hand=on_hand, lead_time_days=lead, suggested_order_qty=suggested,
            rationale=rationale, status=status,
            created_by=manager.id, created_at=created,
        )
        if status != ForecastStatus.pending:
            fc.decided_by = manager.id
            fc.decided_at = created + timedelta(hours=_RNG.randint(2, 30))
        # HITL: an accepted forecast raises a draft requisition — link a few.
        if status == ForecastStatus.accepted and accepted_linked < min(5, len(pending_reqs)):
            fc.requisition_id = pending_reqs[accepted_linked].id
            accepted_linked += 1
        db.add(fc)
        made += 1
    return made


# ── Orchestration ─────────────────────────────────────────────────────────────


async def _report(db: AsyncSession) -> None:
    """Print per-functionality row counts as proof of the ≥30 target."""
    labels = [
        ("Items", InventoryItem), ("Stores", Store), ("Supply batches", SupplyBatch),
        ("Vendors", Vendor), ("Goods receipts", GoodsReceipt),
        ("GRN lines", GoodsReceiptLine), ("Indents", Indent), ("Indent lines", IndentLine),
        ("Stock counts", StockCount), ("Stock count lines", StockCountLine),
        ("Purchase orders", PurchaseOrder), ("PO lines", PurchaseOrderLine),
        ("Requisitions", PurchaseRequisition), ("Requisition lines", PurchaseRequisitionLine),
        ("Vendor returns", VendorReturn), ("Return lines", VendorReturnLine),
        ("Recall notices", RecallNotice), ("Cold-chain excursions", ColdChainExcursion),
        ("AI demand forecasts", DemandForecast),
    ]
    print("\n── Inventory showcase row counts ─────────────────────")
    for label, model in labels:
        n = await db.scalar(select(func.count()).select_from(model))
        print(f"  {label:<26} {n}")


async def _seed() -> None:
    async with AsyncSessionLocal() as db:
        await _purge(db)
        hospitals = await _ensure_hospitals(db)
        users = await _ensure_users(db)
        items = await _seed_items(db)
        stores = await _seed_stores(db, hospitals)
        vendors = await _seed_vendors(db)

        batches, quarantined = await _seed_batches(db, items, stores, vendors)
        pos = await _seed_purchase_orders(db, hospitals, stores, vendors, items, users)
        reqs = await _seed_requisitions(db, hospitals, stores, vendors, items, users, pos)
        await _seed_goods_receipts(db, hospitals, stores, vendors, items, users, pos, batches)
        await _seed_indents(db, hospitals, stores, items, users)
        await _seed_stock_counts(db, hospitals, stores, users, batches)
        await _seed_vendor_returns(db, hospitals, stores, vendors, items, users, batches)
        await _seed_recalls(db, hospitals, items, users, batches)
        await _seed_excursions(db, hospitals, stores, items, users, quarantined)
        await _seed_forecasts(db, hospitals, items, users, reqs)

        await db.commit()
        await _report(db)

    print(
        "\n✓ Inventory portal showcase seeded across Kanpur / Lucknow / Gorakhpur."
        "\n  At-risk zone live on the dashboard: 5 low-stock, 2 out-of-stock,"
        "\n  12 near-expiry, 6 expired, 4 quarantined (open excursions),"
        "\n  2 recalled lots (open recalls with trace), reserved stock on a few lots."
        "\n  Re-run on the morning of the presentation to refresh relative dates."
    )


if __name__ == "__main__":
    asyncio.run(_seed())
