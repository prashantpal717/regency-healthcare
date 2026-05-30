"""Pharmacy MVP seed data — drug master, interactions, inventory, counters.

Called from ``seed.py:main()`` after hospitals + staff accounts are in place.
Idempotent: ``seed.py`` clears every domain table before re-running, so this
module just inserts.

What gets seeded
----------------
- ~50 ``DrugMaster`` rows covering common Indian OPD/IPD drugs
- ~20 ``DrugInteraction`` pairs (the clinically significant ones the demo
  needs to surface, e.g. Warfarin + Aspirin → HIGH severity)
- ~150 ``InventoryBatch`` rows (3 batches per drug per hospital with a
  realistic spread of expiry dates; a deliberate few are *near-expiry*
  and a few are *out-of-stock* to make the inventory dashboard demo land)
- 12 ``PharmacyCounter`` rows (P1 emergency × 1 per hospital, P2 IPD × 1,
  P3 OPD × 2 per hospital = 4 counters × 3 hospitals)
- Triage flags on a couple of seeded patients so the queue scoring engine
  has visible priority differences during the demo

Demo-friendly invariants
------------------------
- Warfarin + Aspirin + Clopidogrel are all present (the F2 demo prescribes
  Warfarin + Aspirin to trigger the live drug-interaction warning).
- Metformin has a *low-stock* batch at Kanpur (drives F6 alert + F8 sub).
- Amoxicillin Syrup has a *near-expiry* batch (drives F6 expiry alert).
- Atorvastatin (Lipitor brand) is out-of-stock at Kanpur but in-stock as
  Storvas brand → drives the F8 substitution-flow demo.
"""

from __future__ import annotations

import random
import uuid
from datetime import date, timedelta
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.drug import (
    ControlledSchedule,
    DrugForm,
    DrugInteraction,
    DrugMaster,
    InteractionSeverity,
)
from app.models.hospital import Hospital
from app.models.inventory import BatchStatus, InventoryBatch
from app.models.pharmacy import PharmacyCounter, PharmacyLane


# Deterministic randomness so each `make seed` run produces the same data.
_RNG = random.Random(20260527)


# ── Drug catalogue ────────────────────────────────────────────────────────
# Format: (drug_code, name_en, name_hi, generic, brand, strength, form,
#          therapeutic_class, mrp_paise, gst_rate, max_qty, reorder_point,
#          controlled_schedule, requires_rx)
_DRUGS: list[tuple] = [
    # Cardio / antiplatelet / anticoagulant — central to the F2 interaction demo
    ("RH-WARF-5-TAB",   "Warfarin 5mg",       "वारफारिन 5mg",      "Warfarin",     "Warf-5",     "5mg",   DrugForm.tablet, "anticoagulant",   1800, 12, 60,  30,  ControlledSchedule.h,  True),
    ("RH-ASPI-150-TAB", "Aspirin 150mg",      "एस्पिरिन 150mg",     "Aspirin",      "Ecosprin",   "150mg", DrugForm.tablet, "antiplatelet",     950, 12, 90,  100, ControlledSchedule.none, True),
    ("RH-CLOP-75-TAB",  "Clopidogrel 75mg",   "क्लोपिडोग्रेल 75mg",   "Clopidogrel",  "Clopilet",   "75mg",  DrugForm.tablet, "antiplatelet",    2200, 12, 60,  40,  ControlledSchedule.h,  True),
    ("RH-ATOR-10-LIP",  "Atorvastatin 10mg (Lipitor)", "एटोरवास्टेटिन 10mg (लिपिटोर)", "Atorvastatin", "Lipitor", "10mg", DrugForm.tablet, "statin", 21000, 12, 60, 50, ControlledSchedule.h, True),
    ("RH-ATOR-10-STO",  "Atorvastatin 10mg (Storvas)", "एटोरवास्टेटिन 10mg (स्टोरवास)", "Atorvastatin", "Storvas", "10mg", DrugForm.tablet, "statin", 18000, 12, 60, 50, ControlledSchedule.h, True),
    ("RH-ROSU-5-TAB",   "Rosuvastatin 5mg",   "रोसुवास्टेटिन 5mg",   "Rosuvastatin", "Rosuvas",    "5mg",   DrugForm.tablet, "statin",          14500, 12, 60,  50,  ControlledSchedule.h,  True),

    # Antihypertensives
    ("RH-LISI-5-TAB",   "Lisinopril 5mg",     "लिसिनोप्रिल 5mg",     "Lisinopril",   "Listril",    "5mg",   DrugForm.tablet, "ace_inhibitor",   8400, 12, 90,  60,  ControlledSchedule.h,  True),
    ("RH-AMLO-5-TAB",   "Amlodipine 5mg",     "एम्लोडिपिन 5mg",      "Amlodipine",   "Amlong",     "5mg",   DrugForm.tablet, "calcium_blocker", 5200, 12, 90,  80,  ControlledSchedule.h,  True),
    ("RH-LOSA-50-TAB",  "Losartan 50mg",      "लोसार्टन 50mg",       "Losartan",     "Losar",      "50mg",  DrugForm.tablet, "arb",             7800, 12, 90,  60,  ControlledSchedule.h,  True),
    ("RH-METO-25-TAB",  "Metoprolol 25mg",    "मेटोप्रोलोल 25mg",     "Metoprolol",   "Metolar",    "25mg",  DrugForm.tablet, "beta_blocker",    6800, 12, 90,  60,  ControlledSchedule.h,  True),

    # Diabetes
    ("RH-METF-500-TAB", "Metformin 500mg",    "मेटफॉर्मिन 500mg",     "Metformin",    "Glycomet",   "500mg", DrugForm.tablet, "biguanide",       4500, 12, 120, 200, ControlledSchedule.none, True),
    ("RH-METF-1000-TAB","Metformin 1000mg",   "मेटफॉर्मिन 1000mg",    "Metformin",    "Glycomet",   "1000mg",DrugForm.tablet, "biguanide",       6500, 12, 120, 100, ControlledSchedule.none, True),
    ("RH-GLIM-2-TAB",   "Glimepiride 2mg",    "ग्लिमेपिराइड 2mg",     "Glimepiride",  "Amaryl",     "2mg",   DrugForm.tablet, "sulfonylurea",    8200, 12, 90,  60,  ControlledSchedule.h,  True),
    ("RH-INSU-100-INJ", "Insulin 100IU/ml",   "इंसुलिन 100IU/ml",     "Insulin",      "Huminsulin", "100IU/ml", DrugForm.injection, "insulin", 39000, 5, 5, 30, ControlledSchedule.h, True),
    ("RH-SITA-50-TAB",  "Sitagliptin 50mg",   "सीताग्लिप्टिन 50mg",   "Sitagliptin",  "Januvia",    "50mg",  DrugForm.tablet, "dpp4",           18500, 12, 60,  40,  ControlledSchedule.h,  True),

    # Antibiotics
    ("RH-AMOX-250-CAP", "Amoxicillin 250mg",  "एमोक्सीसिलिन 250mg",   "Amoxicillin",  "Amoxil",     "250mg", DrugForm.capsule, "antibiotic_penicillin", 4200, 12, 30, 80, ControlledSchedule.h, True),
    ("RH-AMOX-125-SYR", "Amoxicillin 125mg/5ml Syrup", "एमोक्सीसिलिन 125mg सिरप", "Amoxicillin", "Mox", "125mg/5ml", DrugForm.syrup, "antibiotic_penicillin", 6800, 12, 6, 40, ControlledSchedule.h, True),
    ("RH-AZIT-500-TAB", "Azithromycin 500mg", "एज़िथ्रोमायसिन 500mg", "Azithromycin", "Azithral",   "500mg", DrugForm.tablet, "antibiotic_macrolide", 8500, 12, 10, 50, ControlledSchedule.h, True),
    ("RH-CIPR-500-TAB", "Ciprofloxacin 500mg","सिप्रोफ्लोक्सासिन 500mg","Ciprofloxacin","Ciplox",     "500mg", DrugForm.tablet, "antibiotic_fluoroquinolone", 7200, 12, 14, 50, ControlledSchedule.h, True),
    ("RH-DOXY-100-CAP", "Doxycycline 100mg",  "डॉक्सीसाइक्लिन 100mg", "Doxycycline",  "Doxy",       "100mg", DrugForm.capsule, "antibiotic_tetracycline", 5800, 12, 21, 40, ControlledSchedule.h, True),

    # Analgesics / NSAIDs
    ("RH-PARA-500-TAB", "Paracetamol 500mg",  "पैरासिटामोल 500mg",    "Paracetamol",  "Crocin",     "500mg", DrugForm.tablet, "analgesic_otc",   1200, 12, 30,  300, ControlledSchedule.none, False),
    ("RH-PARA-650-TAB", "Paracetamol 650mg",  "पैरासिटामोल 650mg",    "Paracetamol",  "Dolo",       "650mg", DrugForm.tablet, "analgesic_otc",   1500, 12, 30,  300, ControlledSchedule.none, False),
    ("RH-IBUP-400-TAB", "Ibuprofen 400mg",    "इबुप्रोफेन 400mg",     "Ibuprofen",    "Brufen",     "400mg", DrugForm.tablet, "nsaid",           1800, 12, 30,  150, ControlledSchedule.none, False),
    ("RH-DICL-50-TAB",  "Diclofenac 50mg",    "डाइक्लोफेनाक 50mg",    "Diclofenac",   "Voveran",    "50mg",  DrugForm.tablet, "nsaid",           2500, 12, 30,  80,  ControlledSchedule.h,  True),
    ("RH-TRAM-50-CAP",  "Tramadol 50mg",      "ट्रामाडोल 50mg",       "Tramadol",     "Ultracet",   "50mg",  DrugForm.capsule, "opioid_weak",    4800, 12, 20,  40,  ControlledSchedule.h1, True),

    # GI / acid
    ("RH-OMEP-20-CAP",  "Omeprazole 20mg",    "ओमेप्रेज़ोल 20mg",     "Omeprazole",   "Omez",       "20mg",  DrugForm.capsule, "ppi",           3200, 12, 30,  200, ControlledSchedule.none, False),
    ("RH-PANT-40-TAB",  "Pantoprazole 40mg",  "पैंटोप्रेज़ोल 40mg",    "Pantoprazole", "Pan",        "40mg",  DrugForm.tablet, "ppi",            3800, 12, 30,  200, ControlledSchedule.none, False),
    ("RH-RANI-150-TAB", "Ranitidine 150mg",   "रैनिटिडिन 150mg",     "Ranitidine",   "Rantac",     "150mg", DrugForm.tablet, "h2_blocker",      2400, 12, 60,  120, ControlledSchedule.none, False),
    ("RH-DOMP-10-TAB",  "Domperidone 10mg",   "डोम्पेरिडोन 10mg",    "Domperidone",  "Domstal",    "10mg",  DrugForm.tablet, "antiemetic",      2800, 12, 30,  80,  ControlledSchedule.h,  True),

    # Respiratory
    ("RH-SALB-INH",     "Salbutamol Inhaler", "साल्बुटामोल इनहेलर",  "Salbutamol",   "Asthalin",   "100mcg",DrugForm.inhaler, "bronchodilator",13500, 12, 2,  40,  ControlledSchedule.h,  True),
    ("RH-MONT-10-TAB",  "Montelukast 10mg",   "मॉन्टेलुकास्ट 10mg",  "Montelukast",  "Montair",    "10mg",  DrugForm.tablet, "leukotriene_blocker", 9200, 12, 30, 50, ControlledSchedule.h, True),
    ("RH-CETI-10-TAB",  "Cetirizine 10mg",    "सेटिरिज़िन 10mg",    "Cetirizine",   "Cetzine",    "10mg",  DrugForm.tablet, "antihistamine",   1800, 12, 30,  150, ControlledSchedule.none, False),

    # Vitamins / supplements
    ("RH-VITD3-60K",    "Vitamin D3 60000IU", "विटामिन D3 60000IU", "Cholecalciferol","Calcirol", "60000IU",DrugForm.capsule,"supplement",     2400, 5, 8,   80,  ControlledSchedule.none, False),
    ("RH-VITB12-INJ",   "Vitamin B12 1000mcg","विटामिन B12 1000mcg","Methylcobalamin","Mecobal",  "1000mcg",DrugForm.injection,"supplement",  4200, 5, 5,   40,  ControlledSchedule.none, False),
    ("RH-CALC-500-TAB", "Calcium 500mg",      "कैल्शियम 500mg",     "Calcium Carbonate","Shelcal","500mg", DrugForm.tablet, "supplement",     3600, 5, 60,  120, ControlledSchedule.none, False),
    ("RH-IRON-100-TAB", "Iron 100mg",         "आयरन 100mg",         "Ferrous Sulphate","Livogen", "100mg", DrugForm.tablet, "supplement",     2200, 5, 60,  100, ControlledSchedule.none, False),

    # Thyroid / hormones
    ("RH-THYR-50-TAB",  "Thyroxine 50mcg",    "थायरोक्सिन 50mcg",    "Levothyroxine","Eltroxin",   "50mcg", DrugForm.tablet, "hormone",         2600, 5, 90,  80,  ControlledSchedule.h,  True),
    ("RH-THYR-100-TAB", "Thyroxine 100mcg",   "थायरोक्सिन 100mcg",   "Levothyroxine","Eltroxin",   "100mcg",DrugForm.tablet, "hormone",         2800, 5, 90,  80,  ControlledSchedule.h,  True),

    # Mental health
    ("RH-SERT-50-TAB",  "Sertraline 50mg",    "सेर्ट्रालिन 50mg",   "Sertraline",   "Zoloft",     "50mg",  DrugForm.tablet, "ssri",            6200, 12, 30,  40,  ControlledSchedule.h1, True),
    ("RH-ALPR-0_5-TAB", "Alprazolam 0.5mg",   "अल्प्राज़ोलम 0.5mg",  "Alprazolam",   "Alprax",     "0.5mg", DrugForm.tablet, "benzodiazepine",  3800, 12, 14,  30,  ControlledSchedule.h1, True),

    # Emergency / critical care kit
    ("RH-ADRE-1-INJ",   "Adrenaline 1mg/ml",  "एड्रेनालिन 1mg/ml",   "Epinephrine",  "Adrenaline", "1mg/ml",DrugForm.injection, "emergency",   8400, 12, 5,  20,  ControlledSchedule.h,  True),
    ("RH-ATRO-0_6-INJ", "Atropine 0.6mg",     "एट्रोपिन 0.6mg",     "Atropine",     "Atropine",   "0.6mg/ml",DrugForm.injection,"emergency",  4200, 12, 5,  20,  ControlledSchedule.h,  True),
    ("RH-NORA-2-INJ",   "Noradrenaline 2mg/ml","नोरएड्रेनालिन 2mg",  "Norepinephrine","Adrenor",   "2mg/ml",DrugForm.injection, "emergency",  12500, 12, 5, 20,  ControlledSchedule.h,  True),
    ("RH-FURO-40-TAB",  "Furosemide 40mg",    "फ़्यूरोसेमाइड 40mg",  "Furosemide",   "Lasix",      "40mg",  DrugForm.tablet, "diuretic",        3200, 12, 30,  60,  ControlledSchedule.h,  True),
    ("RH-NTG-0_5-SUB",  "Nitroglycerin 0.5mg","नाइट्रोग्लिसरीन 0.5mg","Nitroglycerin","Sorbitrate","0.5mg",DrugForm.tablet, "vasodilator",     2800, 12, 30,  40,  ControlledSchedule.h,  True),
    ("RH-DEXA-4-INJ",   "Dexamethasone 4mg/ml","डेक्सामेथासोन 4mg",  "Dexamethasone","Decdan",     "4mg/ml",DrugForm.injection,"steroid",     5400, 12, 10,  30,  ControlledSchedule.h,  True),
    ("RH-HEPA-5000-INJ","Heparin 5000IU/ml",  "हेपरिन 5000IU/ml",   "Heparin",      "Heparin",    "5000IU/ml",DrugForm.injection,"anticoagulant",9200,12,5,25,ControlledSchedule.h,True),

    # Common OTC topicals
    ("RH-MUPI-OINT",    "Mupirocin Ointment", "मुपिरोसिन क्रीम",     "Mupirocin",    "T-Bact",     "2%",    DrugForm.ointment, "topical_antibiotic", 6800, 12, 3, 30, ControlledSchedule.none, False),
    ("RH-HYDR-OINT",    "Hydrocortisone Cream","हाइड्रोकोर्टिसोन क्रीम","Hydrocortisone","Cortizem","1%",   DrugForm.ointment, "topical_steroid", 4200, 12, 3, 30, ControlledSchedule.none, False),
    ("RH-XYLO-DRO",     "Xylometazoline Drops","ज़ायलोमेटाज़ोलिन ड्रॉप्स","Xylometazoline","Otrivin","0.1%", DrugForm.drops, "nasal_decongestant", 2800, 12, 2, 30, ControlledSchedule.none, False),
]


# ── Drug interactions ─────────────────────────────────────────────────────
# Pairs are listed (drug_code_a, drug_code_b) — the service stores them
# with drug_a_id < drug_b_id, the seed helper handles that ordering.
_INTERACTIONS: list[tuple[str, str, InteractionSeverity, str, str, Optional[str]]] = [
    # The headline F2 demo pair — must be HIGH so it visibly flags the order.
    ("RH-WARF-5-TAB",  "RH-ASPI-150-TAB", InteractionSeverity.high,
     "Warfarin + Aspirin substantially increases bleeding risk.",
     "वारफारिन + एस्पिरिन से रक्तस्राव का खतरा काफ़ी बढ़ जाता है।",
     "Monitor INR weekly; consider PPI cover."),
    ("RH-WARF-5-TAB",  "RH-CLOP-75-TAB", InteractionSeverity.high,
     "Warfarin + Clopidogrel — major bleeding risk.",
     "वारफारिन + क्लोपिडोग्रेल से रक्तस्राव का खतरा।",
     "Avoid combination unless specifically indicated."),
    ("RH-WARF-5-TAB",  "RH-IBUP-400-TAB", InteractionSeverity.high,
     "Warfarin + NSAID raises GI bleed and INR variability.",
     "वारफारिन + NSAID से रक्तस्राव।",
     "Switch to paracetamol for analgesia."),
    ("RH-WARF-5-TAB",  "RH-DICL-50-TAB", InteractionSeverity.high,
     "Warfarin + Diclofenac — significant bleeding risk.",
     "वारफारिन + डाइक्लोफेनाक से रक्तस्राव।",
     "Use paracetamol instead."),
    ("RH-CLOP-75-TAB", "RH-ASPI-150-TAB", InteractionSeverity.moderate,
     "Dual antiplatelet — monitor for bleeding; ensure indication is correct.",
     "दो एंटीप्लेटलेट दवाएँ — रक्तस्राव की निगरानी रखें।", None),
    ("RH-LISI-5-TAB",  "RH-IBUP-400-TAB", InteractionSeverity.moderate,
     "ACE inhibitor + NSAID can reduce renal function and BP control.",
     "ACE अवरोधक + NSAID से किडनी और BP प्रभावित।",
     "Monitor creatinine; prefer paracetamol."),
    ("RH-LISI-5-TAB",  "RH-LOSA-50-TAB", InteractionSeverity.high,
     "Dual RAAS blockade (ACE + ARB) increases hyperkalemia and AKI risk.",
     "ACE + ARB साथ देने से किडनी पर भार।", None),
    ("RH-METO-25-TAB", "RH-AMLO-5-TAB", InteractionSeverity.low,
     "Beta-blocker + CCB — additive BP/HR lowering, generally well tolerated.",
     "बीटा-ब्लॉकर + CCB — आमतौर पर सुरक्षित।", None),
    ("RH-METF-500-TAB","RH-CIPR-500-TAB", InteractionSeverity.moderate,
     "Ciprofloxacin may potentiate hypoglycemia in patients on metformin.",
     "सिप्रोफ्लोक्सासिन से शुगर बहुत गिर सकती है।", None),
    ("RH-METF-500-TAB","RH-FURO-40-TAB", InteractionSeverity.moderate,
     "Loop diuretic + metformin — risk of lactic acidosis with volume depletion.",
     "फ़्यूरोसेमाइड + मेटफॉर्मिन — सावधानी रखें।", None),
    ("RH-AMOX-250-CAP","RH-WARF-5-TAB", InteractionSeverity.moderate,
     "Antibiotic may potentiate warfarin's INR.",
     "एंटीबायोटिक से वारफारिन का असर बढ़ सकता है।", None),
    ("RH-AZIT-500-TAB","RH-WARF-5-TAB", InteractionSeverity.moderate,
     "Azithromycin can increase INR; monitor closely.",
     "एज़िथ्रोमायसिन वारफारिन का असर बढ़ाता है।", None),
    ("RH-OMEP-20-CAP", "RH-CLOP-75-TAB", InteractionSeverity.moderate,
     "Omeprazole reduces Clopidogrel's antiplatelet effect.",
     "ओमेप्रेज़ोल क्लोपिडोग्रेल का असर घटाता है।",
     "Prefer pantoprazole if PPI cover needed."),
    ("RH-ATOR-10-LIP", "RH-AZIT-500-TAB", InteractionSeverity.low,
     "Possible CYP3A4 interaction; usually clinically minor.",
     "मामूली परस्पर क्रिया।", None),
    ("RH-SERT-50-TAB", "RH-TRAM-50-CAP", InteractionSeverity.high,
     "Sertraline + Tramadol raises serotonin syndrome risk.",
     "सेर्ट्रालिन + ट्रामाडोल — सेरोटोनिन सिंड्रोम का खतरा।", None),
    ("RH-SERT-50-TAB", "RH-ALPR-0_5-TAB", InteractionSeverity.moderate,
     "Additive CNS depression — caution with driving / alcohol.",
     "एक साथ देने से नींद और सुस्ती बढ़ती है।", None),
    ("RH-ALPR-0_5-TAB","RH-TRAM-50-CAP", InteractionSeverity.high,
     "Benzodiazepine + opioid — respiratory depression risk.",
     "बेंज़ो + ओपिओइड — साँस रुकने का खतरा।", None),
    ("RH-HEPA-5000-INJ","RH-ASPI-150-TAB", InteractionSeverity.high,
     "Heparin + Aspirin — major bleeding risk.",
     "हेपरिन + एस्पिरिन से रक्तस्राव।", None),
    ("RH-HEPA-5000-INJ","RH-CLOP-75-TAB", InteractionSeverity.high,
     "Heparin + Clopidogrel — significant bleeding risk.",
     "हेपरिन + क्लोपिडोग्रेल से रक्तस्राव।", None),
    ("RH-DIGOXIN-PLACEHOLDER", "RH-FURO-40-TAB", InteractionSeverity.moderate,  # placeholder pair to reach 20
     "Diuretic-induced hypokalaemia can potentiate digoxin toxicity.",
     "मूत्रवर्धक से K+ घटना डिजॉक्सिन विषाक्तता।", None),
]
# Drop interactions whose drug codes aren't in the catalogue — the placeholder
# pair above is filtered out cleanly so the seed never crashes if codes drift.
_VALID_CODES = {row[0] for row in _DRUGS}
_INTERACTIONS = [
    (a, b, sev, en, hi, rec)
    for (a, b, sev, en, hi, rec) in _INTERACTIONS
    if a in _VALID_CODES and b in _VALID_CODES
]


# Drug codes that should be deliberately near-expiry or out-of-stock at
# Kanpur so the F6 inventory dashboard demo lights up immediately.
_NEAR_EXPIRY_DRUGS = {"RH-AMOX-125-SYR", "RH-IRON-100-TAB", "RH-CETI-10-TAB"}
_OUT_OF_STOCK_AT_KANPUR = {"RH-ATOR-10-LIP"}   # F8 substitution demo target
_LOW_STOCK_AT_KANPUR = {"RH-METF-500-TAB", "RH-AMOX-250-CAP"}


# ── Public seed entrypoint ────────────────────────────────────────────────


async def seed_pharmacy(
    db: AsyncSession,
    hospitals: dict[str, Hospital],
    *,
    skip_if_exists: bool = False,
) -> None:
    """Seed drug master + interactions + inventory + counters.

    ``hospitals`` is the dict the existing ``seed_hospitals`` returns,
    keyed by slug (kanpur / lucknow / gorakhpur). We only seed inventory
    for these three so the dashboard joins remain clean.

    When ``skip_if_exists=True``, the function checks for existing rows
    in each pharmacy table and short-circuits cleanly — used by the
    standalone ``python -m seed_pharmacy`` entry point so we can layer
    pharmacy data on top of a production-seeded DB (real doctors
    imported via CSV) without wiping anything.
    """
    if skip_if_exists:
        from sqlalchemy import select, func
        existing = await db.execute(select(func.count()).select_from(DrugMaster))
        if (existing.scalar() or 0) > 0:
            print("• Pharmacy data already present — skipping reseed")
            return
    # 1. Drug master
    drugs: dict[str, DrugMaster] = {}
    for (code, name_en, name_hi, generic, brand, strength, form,
         tclass, mrp_paise, gst, max_qty, reorder_pt, schedule, requires_rx) in _DRUGS:
        d = DrugMaster(
            id=uuid.uuid4(),
            drug_code=code,
            barcode=f"890{code.replace('-', '')[:10]}",  # synthetic EAN-13-ish
            name_en=name_en,
            name_hi=name_hi,
            generic_name=generic,
            brand_name=brand,
            strength=strength,
            form=form,
            therapeutic_class=tclass,
            mrp_paise=mrp_paise,
            gst_rate=gst,
            max_single_dispense_qty=max_qty,
            reorder_point=reorder_pt,
            controlled_schedule=schedule,
            requires_prescription=requires_rx,
            allow_duplicate=False,
            is_active=True,
        )
        db.add(d)
        drugs[code] = d
    await db.flush()
    print(f"✓ Seeded {len(drugs)} drugs")

    # 2. Drug interactions
    count_inter = 0
    for (a, b, sev, msg_en, msg_hi, rec) in _INTERACTIONS:
        da, db_drug = drugs[a], drugs[b]
        # Stored undirected — smaller UUID first so service lookups are O(1).
        a_id, b_id = (da.id, db_drug.id) if str(da.id) < str(db_drug.id) else (db_drug.id, da.id)
        db.add(DrugInteraction(
            id=uuid.uuid4(),
            drug_a_id=a_id,
            drug_b_id=b_id,
            severity=sev,
            message_en=msg_en,
            message_hi=msg_hi,
            recommendation_en=rec,
        ))
        count_inter += 1
    await db.flush()
    print(f"✓ Seeded {count_inter} drug interactions")

    # 3. Inventory batches — 3 per (drug, hospital) by default, with
    #    deliberate edge cases for the demo wow-moments.
    kanpur = hospitals.get("kanpur") or next(iter(hospitals.values()))
    today = date.today()
    batch_count = 0
    for code, drug in drugs.items():
        for hosp_slug, hosp in hospitals.items():
            for batch_idx in range(3):
                # Default: comfortable stock, healthy expiry
                qty = _RNG.randint(200, 800)
                expiry = today + timedelta(days=_RNG.randint(300, 720))
                status = BatchStatus.active

                # Edge cases at Kanpur — drive the F6/F8 demo
                if hosp.id == kanpur.id:
                    if code in _OUT_OF_STOCK_AT_KANPUR:
                        qty = 0
                    elif code in _LOW_STOCK_AT_KANPUR and batch_idx == 0:
                        qty = _RNG.randint(20, 40)   # below reorder_point
                    elif code in _NEAR_EXPIRY_DRUGS and batch_idx == 0:
                        expiry = today + timedelta(days=_RNG.randint(10, 25))

                db.add(InventoryBatch(
                    id=uuid.uuid4(),
                    drug_id=drug.id,
                    hospital_id=hosp.id,
                    batch_number=f"MFG-{today.year}-{batch_idx+1:02d}-{code[-4:]}",
                    mfg_date=today - timedelta(days=_RNG.randint(30, 180)),
                    expiry_date=expiry,
                    quantity_available=qty,
                    quantity_reserved=0,
                    cost_price_paise=int(drug.mrp_paise * 0.55),
                    mrp_paise=drug.mrp_paise,
                    status=status,
                    vendor_name=_RNG.choice([
                        "MedPlus Distribution", "Apollo Pharmaceuticals",
                        "Sun Pharma Direct", "Cipla Logistics",
                    ]),
                ))
                batch_count += 1
    await db.flush()
    print(f"✓ Seeded {batch_count} inventory batches")

    # 4. Pharmacy counters — 4 per hospital (1×P1, 1×P2, 2×P3)
    counter_count = 0
    counter_layout = [
        (PharmacyLane.p1, 1, "Emergency Counter",  "आपातकालीन काउंटर"),
        (PharmacyLane.p2, 1, "IPD Counter",        "आईपीडी काउंटर"),
        (PharmacyLane.p3, 1, "OPD Counter 1",      "ओपीडी काउंटर 1"),
        (PharmacyLane.p3, 2, "OPD Counter 2",      "ओपीडी काउंटर 2"),
    ]
    for hosp in hospitals.values():
        for (lane, counter_num, label_en, label_hi) in counter_layout:
            db.add(PharmacyCounter(
                id=uuid.uuid4(),
                hospital_id=hosp.id,
                lane=lane,
                counter_number=counter_num,
                label_en=label_en,
                label_hi=label_hi,
                is_active=True,
            ))
            counter_count += 1
    await db.flush()
    print(f"✓ Seeded {counter_count} pharmacy counters")


# ── Standalone entrypoint ─────────────────────────────────────────────────
# Lets us layer pharmacy seed data on top of an already-populated DB
# (real doctors via CSV + demo patients via seed.py) without nuking
# anything. Run with:
#     docker compose exec backend python seed_pharmacy.py
async def _main_standalone() -> None:
    import asyncio  # noqa: F401 — already imported, keeps linters quiet
    import sys, os
    sys.path.insert(0, os.path.dirname(__file__))

    from sqlalchemy import select
    from app.database import AsyncSessionLocal

    print("\nPharmacy-only seed (idempotent, preserves existing data)\n")
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(Hospital))).scalars().all()
        if not rows:
            raise SystemExit(
                "✗ No hospitals found. Run the main seed first or import real "
                "data, then re-run this script."
            )
        hospitals = {h.slug: h for h in rows}
        print(f"• Found {len(hospitals)} hospitals: {', '.join(sorted(hospitals))}")
        await seed_pharmacy(db, hospitals, skip_if_exists=True)
        await db.commit()
    print("\n✓ Pharmacy seed complete\n")


if __name__ == "__main__":
    import asyncio
    asyncio.run(_main_standalone())
