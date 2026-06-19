"""Inventory portal (Phase 1) seed — items, stores, batch stock.

Called from ``seed.py:main()`` after hospitals are in place. Idempotent in
the same way as the other domain seeders: ``seed.py`` clears the inventory
tables before re-running, so this module only inserts.

What gets seeded
----------------
- One central ``Store`` per hospital (Kanpur / Lucknow / Gorakhpur).
- ~12 ``InventoryItem`` rows across categories (consumable, surgical, PPE,
  reagent, linen, equipment) — non-drug supplies only; drugs stay in pharmacy.
- ``SupplyBatch`` rows per item at each hospital's central store with a
  realistic spread so the dashboard's at-risk zone lands during a demo:
    * a *low-stock* item (on-hand below reorder point),
    * an *out-of-stock* item (no active batch),
    * a *near-expiry* batch (~25 days out),
    * an *expired* batch (already past expiry).
"""

from __future__ import annotations

import random
from datetime import date, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.hospital import Hospital
from app.models.inventory_portal import (
    InventoryItem,
    ItemCategory,
    Store,
    StoreType,
    SupplyBatch,
    SupplyBatchStatus,
    UnitOfMeasure,
    Vendor,
)

# Deterministic so each seed run produces the same demo data.
_RNG = random.Random(20260618)


# (code, name_en, name_hi, category, uom, pack_size, gst, reorder, cold, controlled)
_ITEMS = [
    ("RH-GLOVE-L", "Nitrile Gloves (L)", "नाइट्राइल दस्ताने (L)", ItemCategory.consumable, UnitOfMeasure.box, 100, 12, 10, False, False),
    ("RH-GLOVE-M", "Nitrile Gloves (M)", "नाइट्राइल दस्ताने (M)", ItemCategory.consumable, UnitOfMeasure.box, 100, 12, 10, False, False),
    ("RH-SYRINGE-5ML", "Disposable Syringe 5ml", "डिस्पोजेबल सिरिंज 5ml", ItemCategory.consumable, UnitOfMeasure.piece, 1, 12, 200, False, False),
    ("RH-IV-SET", "IV Infusion Set", "आईवी इन्फ्यूजन सेट", ItemCategory.consumable, UnitOfMeasure.piece, 1, 12, 100, False, False),
    ("RH-SURG-BLADE", "Surgical Blade No.22", "सर्जिकल ब्लेड नं.22", ItemCategory.surgical, UnitOfMeasure.box, 100, 12, 20, False, False),
    ("RH-SUTURE-30", "Suture 3-0 Silk", "सिवनी 3-0 सिल्क", ItemCategory.surgical, UnitOfMeasure.box, 12, 12, 15, False, False),
    ("RH-MASK-N95", "N95 Respirator Mask", "एन95 रेस्पिरेटर मास्क", ItemCategory.ppe, UnitOfMeasure.box, 50, 5, 30, False, False),
    ("RH-GOWN-SURG", "Sterile Surgical Gown", "स्टेराइल सर्जिकल गाउन", ItemCategory.ppe, UnitOfMeasure.piece, 1, 12, 40, False, False),
    ("RH-PCR-REAGENT", "PCR Reagent Kit", "पीसीआर अभिकर्मक किट", ItemCategory.reagent, UnitOfMeasure.vial, 1, 5, 20, True, False),
    ("RH-BEDSHEET", "Hospital Bedsheet", "अस्पताल चादर", ItemCategory.linen, UnitOfMeasure.piece, 1, 5, 50, False, False),
    ("RH-BP-CUFF", "BP Cuff (Adult)", "बीपी कफ (वयस्क)", ItemCategory.equipment, UnitOfMeasure.piece, 1, 18, 5, False, False),
    ("RH-THERMO-IR", "Infrared Thermometer", "इन्फ्रारेड थर्मामीटर", ItemCategory.equipment, UnitOfMeasure.piece, 1, 18, 3, False, False),
]


async def seed_inventory(db: AsyncSession, hospitals: dict[str, Hospital]) -> None:
    """Insert inventory items, one central store per hospital, and batches."""
    if not hospitals:
        print("✗ Skipped inventory seed (no hospitals)")
        return

    today = date.today()

    # Vendor master (shared across locations) — populates the receiving dropdown.
    vendors = [
        Vendor(code="VEND-MEDSUP", name_en="MedSupply Co", name_hi="मेडसप्लाई कंपनी",
               gstin="09ABCDE1234F1Z5", contact_person="R. Sharma", phone="0512-2200001",
               lead_time_days=5),
        Vendor(code="VEND-SURGI", name_en="SurgiCare Distributors", name_hi="सर्जिकेयर वितरक",
               gstin="09FGHIJ5678K2Z1", contact_person="A. Verma", phone="0522-3300002",
               lead_time_days=7),
        Vendor(code="VEND-LABREAG", name_en="LabReagents India", name_hi="लैबरीजेंट्स इंडिया",
               gstin="09KLMNO9012P3Z9", contact_person="S. Gupta", phone="0551-4400003",
               lead_time_days=10),
    ]
    for v in vendors:
        db.add(v)
    await db.flush()
    print(f"✓ Seeded {len(vendors)} vendors")

    # Item master (shared catalogue across all locations).
    items: list[InventoryItem] = []
    for (code, en, hi, cat, uom, pack, gst, reorder, cold, controlled) in _ITEMS:
        item = InventoryItem(
            item_code=code,
            name_en=en,
            name_hi=hi,
            category=cat,
            uom=uom,
            pack_size=pack,
            gst_rate=gst,
            reorder_point=reorder,
            min_stock=max(1, reorder // 2),
            is_cold_chain=cold,
            is_controlled=controlled,
            default_cost_paise=_RNG.choice([800, 5000, 12000, 50000, 250000]),
        )
        db.add(item)
        items.append(item)
    await db.flush()

    # One central store per hospital + a spread of batches.
    store_count = 0
    batch_count = 0
    for slug, hosp in hospitals.items():
        store = Store(
            hospital_id=hosp.id,
            code="CENTRAL",
            name_en="Central Store",
            name_hi="केंद्रीय भंडार",
            store_type=StoreType.central,
            location_desc="Ground floor",
        )
        db.add(store)
        await db.flush()
        store_count += 1

        for idx, item in enumerate(items):
            # Deliberate demo states on the first few items at every hospital:
            #   idx 0 → low stock, idx 8 (PCR reagent) → out of stock,
            #   idx 2 → near-expiry batch, idx 3 → an expired batch.
            if idx == 8:
                continue  # leave PCR reagent out-of-stock (no active batch)

            qty = item.reorder_point * 5
            expiry = today + timedelta(days=_RNG.randint(180, 720))
            if idx == 0:
                qty = max(1, item.reorder_point - 4)  # below reorder → low
            if idx == 2:
                expiry = today + timedelta(days=25)   # near-expiry

            db.add(
                SupplyBatch(
                    item_id=item.id,
                    store_id=store.id,
                    batch_number=f"{item.item_code[-4:]}-{today.year}-{idx:02d}",
                    mfg_date=today - timedelta(days=_RNG.randint(60, 200)),
                    expiry_date=expiry,
                    quantity_available=qty,
                    cost_price_paise=item.default_cost_paise,
                    mrp_paise=int((item.default_cost_paise or 0) * 1.2),
                    status=SupplyBatchStatus.active,
                    vendor_name="MedSupply Co",
                )
            )
            batch_count += 1

            # Add one expired batch on item idx 3 at each hospital.
            if idx == 3:
                db.add(
                    SupplyBatch(
                        item_id=item.id,
                        store_id=store.id,
                        batch_number=f"{item.item_code[-4:]}-{today.year - 1}-EXP",
                        mfg_date=today - timedelta(days=400),
                        expiry_date=today - timedelta(days=15),
                        quantity_available=item.reorder_point,
                        cost_price_paise=item.default_cost_paise,
                        status=SupplyBatchStatus.active,
                        vendor_name="MedSupply Co",
                    )
                )
                batch_count += 1

    print(
        f"✓ Seeded {len(items)} inventory items, {store_count} stores, "
        f"{batch_count} supply batches"
    )
