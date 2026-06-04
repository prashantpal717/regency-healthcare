"""Seed the Lab & Pathology portal catalogue (phase L1-A).

Populates:
- ``test_catalog``     — a starter set of common orderable tests + two
                          panels (CBC, Lipid Profile) with realistic
                          LOINC codes, units, age/sex reference ranges,
                          and critical (panic) thresholds.
- ``test_panel_items`` — the panel → component-test expansion.
- ``lab_worklists``    — one work queue per department per hospital.

Tests are linked to the existing billing tariffs (``INV-CBC``,
``INV-LIPID``, ``INV-HBA1C`` seeded by :func:`seed.seed_billing_catalog`)
so a released result can post a priced charge (``charges.source = "lab"``)
with zero extra config. Component analytes are bundled (no tariff) — the
panel row carries the price.

Imported and called from ``seed.py``'s ``main()`` after the billing
catalogue is seeded (so the tariff lookup resolves).
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.billing_catalog import Tariff
from app.models.hospital import Hospital
from app.models.lab_specimen import LabWorklist
from app.models.test_catalog import TestCatalog, TestDepartment, TestPanelItem


# A reference range row: any-sex adult unless overridden. ``sex`` is
# "A" (any), "M", or "F"; bounds are inclusive.
def _rng(ref_low: float, ref_high: float, sex: str = "A",
         age_min: int = 0, age_max: int = 120) -> dict:
    return {
        "sex": sex,
        "age_min": age_min,
        "age_max": age_max,
        "ref_low": ref_low,
        "ref_high": ref_high,
    }


# Standalone tests + panel components.
# (code, loinc, name_en, name_hi, dept, specimen, container, method, unit,
#  ranges, crit_low, crit_high, tat_minutes, tariff_code, fasting)
_TESTS: list[tuple] = [
    # ── Haematology — CBC components ──────────────────────────────────────
    ("HB", "718-7", "Haemoglobin", "हीमोग्लोबिन", TestDepartment.haematology,
     "Whole blood", "EDTA (purple)", "Photometry", "g/dL",
     [_rng(13.0, 17.0, "M"), _rng(12.0, 15.0, "F")], 7.0, 20.0, 60, None, False),
    ("WBC", "6690-2", "Total WBC Count", "कुल डब्ल्यूबीसी गणना", TestDepartment.haematology,
     "Whole blood", "EDTA (purple)", "Impedance", "10^3/µL",
     [_rng(4.0, 11.0)], 2.0, 30.0, 60, None, False),
    ("PLT", "777-3", "Platelet Count", "प्लेटलेट गणना", TestDepartment.haematology,
     "Whole blood", "EDTA (purple)", "Impedance", "10^3/µL",
     [_rng(150.0, 410.0)], 30.0, 1000.0, 60, None, False),
    ("RBC", "789-8", "RBC Count", "आरबीसी गणना", TestDepartment.haematology,
     "Whole blood", "EDTA (purple)", "Impedance", "10^6/µL",
     [_rng(4.5, 5.9, "M"), _rng(4.1, 5.1, "F")], None, None, 60, None, False),
    # ── Biochemistry — Lipid components ───────────────────────────────────
    ("CHOL", "2093-3", "Total Cholesterol", "कुल कोलेस्ट्रॉल", TestDepartment.biochemistry,
     "Serum", "Plain (red)", "Enzymatic", "mg/dL",
     [_rng(125.0, 200.0)], None, 400.0, 240, None, True),
    ("HDL", "2085-9", "HDL Cholesterol", "एचडीएल कोलेस्ट्रॉल", TestDepartment.biochemistry,
     "Serum", "Plain (red)", "Enzymatic", "mg/dL",
     [_rng(40.0, 60.0)], None, None, 240, None, True),
    ("LDL", "13457-7", "LDL Cholesterol", "एलडीएल कोलेस्ट्रॉल", TestDepartment.biochemistry,
     "Serum", "Plain (red)", "Calculated", "mg/dL",
     [_rng(0.0, 100.0)], None, 250.0, 240, None, True),
    ("TRIG", "2571-8", "Triglycerides", "ट्राइग्लिसराइड्स", TestDepartment.biochemistry,
     "Serum", "Plain (red)", "Enzymatic", "mg/dL",
     [_rng(0.0, 150.0)], None, 1000.0, 240, None, True),
    # ── Biochemistry — standalone ─────────────────────────────────────────
    ("HBA1C", "4548-4", "HbA1c", "एचबीए1सी", TestDepartment.biochemistry,
     "Whole blood", "EDTA (purple)", "HPLC", "%",
     [_rng(4.0, 5.6)], None, None, 240, "INV-HBA1C", False),
    ("FBS", "1558-6", "Fasting Blood Sugar", "उपवास रक्त शर्करा", TestDepartment.biochemistry,
     "Plasma", "Fluoride (grey)", "Enzymatic", "mg/dL",
     [_rng(70.0, 100.0)], 40.0, 500.0, 120, None, True),
    ("CREAT", "2160-0", "Serum Creatinine", "सीरम क्रिएटिनिन", TestDepartment.biochemistry,
     "Serum", "Plain (red)", "Jaffe", "mg/dL",
     [_rng(0.7, 1.3, "M"), _rng(0.6, 1.1, "F")], None, 10.0, 240, None, False),
    ("UREA", "3094-0", "Blood Urea", "रक्त यूरिया", TestDepartment.biochemistry,
     "Serum", "Plain (red)", "Urease", "mg/dL",
     [_rng(15.0, 40.0)], None, 200.0, 240, None, False),
    ("ALT", "1742-6", "SGPT / ALT", "एसजीपीटी / एएलटी", TestDepartment.biochemistry,
     "Serum", "Plain (red)", "IFCC", "U/L",
     [_rng(0.0, 45.0)], None, 1000.0, 240, None, False),
    # ── Serology / Endocrine ──────────────────────────────────────────────
    ("TSH", "11580-8", "TSH", "टीएसएच", TestDepartment.serology,
     "Serum", "Plain (red)", "CLIA", "µIU/mL",
     [_rng(0.4, 4.0)], None, None, 360, None, False),
    ("VITD", "1989-3", "Vitamin D (25-OH)", "विटामिन डी", TestDepartment.serology,
     "Serum", "Plain (red)", "CLIA", "ng/mL",
     [_rng(30.0, 100.0)], None, None, 720, None, False),
    # ── Microbiology — qualitative (no numeric range) ─────────────────────
    ("URINE-RM", "5767-9", "Urine Routine & Microscopy", "मूत्र रूटीन और माइक्रोस्कोपी",
     TestDepartment.microbiology, "Urine", "Sterile container", "Microscopy", None,
     [], None, None, 120, None, False),
]

# Panels (priced) and their ordered component codes.
# (panel_code, loinc, name_en, name_hi, dept, tariff_code, [component codes])
_PANELS: list[tuple] = [
    ("CBC", "58410-2", "Complete Blood Count (CBC)", "पूर्ण रक्त गणना (सीबीसी)",
     TestDepartment.haematology, "INV-CBC", ["HB", "WBC", "PLT", "RBC"]),
    ("LIPID", "57698-3", "Lipid Profile", "लिपिड प्रोफ़ाइल",
     TestDepartment.biochemistry, "INV-LIPID", ["CHOL", "HDL", "LDL", "TRIG"]),
]

# (department, label_en, label_hi) — one worklist per department per hospital.
_WORKLISTS: list[tuple[TestDepartment, str, str]] = [
    (TestDepartment.haematology, "Haematology", "रुधिर विज्ञान"),
    (TestDepartment.biochemistry, "Biochemistry", "जैव रसायन"),
    (TestDepartment.microbiology, "Microbiology", "सूक्ष्म जीव विज्ञान"),
    (TestDepartment.serology, "Serology / Immunology", "सीरम विज्ञान"),
]


async def seed_lab_catalog(db: AsyncSession, hospitals: dict[str, Hospital]) -> None:
    """Seed the test catalogue, panels, and per-hospital worklists."""
    # Resolve existing billing tariffs by code for the price bridge.
    tariff_by_code = {
        t.code: t.id for t in (await db.execute(select(Tariff))).scalars().all()
    }

    created: dict[str, TestCatalog] = {}

    # Standalone tests + panel components.
    for (code, loinc, name_en, name_hi, dept, specimen, container, method,
         unit, ranges, crit_lo, crit_hi, tat, tariff_code, fasting) in _TESTS:
        obj = TestCatalog(
            code=code, loinc_code=loinc, name_en=name_en, name_hi=name_hi,
            department=dept, specimen_type=specimen, container_type=container,
            method=method, unit=unit, reference_ranges=ranges,
            critical_low=crit_lo, critical_high=crit_hi, tat_minutes=tat,
            tariff_id=tariff_by_code.get(tariff_code) if tariff_code else None,
            is_panel=False, requires_fasting=fasting, is_active=True,
        )
        db.add(obj)
        created[code] = obj

    # Panels (priced parent rows).
    for panel_code, loinc, name_en, name_hi, dept, tariff_code, _comps in _PANELS:
        obj = TestCatalog(
            code=panel_code, loinc_code=loinc, name_en=name_en, name_hi=name_hi,
            department=dept, reference_ranges=[],
            tat_minutes=max(created[c].tat_minutes for c in _comps),
            tariff_id=tariff_by_code.get(tariff_code) if tariff_code else None,
            is_panel=True, requires_fasting=any(created[c].requires_fasting for c in _comps),
            is_active=True,
        )
        db.add(obj)
        created[panel_code] = obj

    await db.flush()

    # Panel → component links.
    n_links = 0
    for panel_code, _loinc, _en, _hi, _dept, _tariff, comp_codes in _PANELS:
        for i, comp_code in enumerate(comp_codes):
            db.add(TestPanelItem(
                panel_id=created[panel_code].id,
                component_id=created[comp_code].id,
                sort_order=i,
            ))
            n_links += 1

    # One worklist per department per hospital.
    n_worklists = 0
    for _slug, hosp in hospitals.items():
        for dept, label_en, label_hi in _WORKLISTS:
            db.add(LabWorklist(
                hospital_id=hosp.id, department=dept,
                analyzer_name=None, label_en=label_en, label_hi=label_hi,
                is_active=True,
            ))
            n_worklists += 1

    # QC control materials (L3-A) — two levels for a couple of analytes.
    from app.models.lab_qc import QcMaterial

    # (test_code, level, name, target_mean, target_sd, unit)
    qc_defs = [
        ("HB", "Normal", "Haematology Control L1", 14.0, 0.4, "g/dL"),
        ("HB", "Abnormal", "Haematology Control L2", 8.0, 0.3, "g/dL"),
        ("FBS", "Normal", "Chemistry Control L1", 90.0, 4.0, "mg/dL"),
        ("FBS", "Abnormal", "Chemistry Control L2", 250.0, 10.0, "mg/dL"),
    ]
    n_qc = 0
    first_hosp = next(iter(hospitals.values()), None)
    for test_code, level, name, mean, sd, unit in qc_defs:
        test = created.get(test_code)
        if test is None:
            continue
        db.add(QcMaterial(
            hospital_id=first_hosp.id if first_hosp else None,
            test_id=test.id, name=name, level=level,
            lot_number=f"LOT-{test_code}-{level[:3].upper()}",
            target_mean=mean, target_sd=sd, unit=unit, is_active=True,
        ))
        n_qc += 1

    # Reagent lots (L3-B) — a few with varied expiry to exercise the alerts.
    import datetime as _dt

    from app.models.lab_reagent import ReagentLot

    today = _dt.date.today()
    # (name, test_code, vendor, unit, qty, reorder, days_to_expiry)
    reagent_defs = [
        ("CBC Diluent", "HB", "Sysmex", "mL", 2000, 500, 180),
        ("Cyanide-free Hb Reagent", "HB", "Sysmex", "mL", 300, 500, 60),   # low stock
        ("Glucose GOD-POD Kit", "FBS", "Erba", "tests", 120, 50, 20),       # near expiry
        ("Lipid Cholesterol Reagent", "CHOL", "Roche", "mL", 800, 200, -5), # expired
    ]
    n_reagent = 0
    for name, test_code, vendor, unit, qty, reorder, days in reagent_defs:
        test = created.get(test_code)
        db.add(ReagentLot(
            hospital_id=first_hosp.id if first_hosp else None,
            test_id=test.id if test else None,
            name=name, lot_number=f"RL-{test_code}-{abs(days):03d}",
            vendor=vendor, unit=unit, quantity_on_hand=qty, reorder_level=reorder,
            received_date=today - _dt.timedelta(days=30),
            expiry_date=today + _dt.timedelta(days=days), is_active=True,
        ))
        n_reagent += 1

    await db.flush()
    print(
        f"✓ Seeded lab catalogue: {len(_TESTS)} tests, {len(_PANELS)} panels "
        f"({n_links} components), {n_worklists} worklists, {n_qc} QC materials, "
        f"{n_reagent} reagent lots"
    )
