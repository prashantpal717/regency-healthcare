/**
 * MSW handlers for the Inventory portal (Phase 1) — used when
 * NEXT_PUBLIC_USE_MSW=true so the dashboard + item master work without a
 * running backend. Backed by a small in-memory dataset that exercises every
 * render path: healthy stock, low, out, near-expiry, and expired.
 */

import { http, HttpResponse } from "msw";

import type {
  InventoryItemRow,
  InventoryStoreRow,
  InventoryBatchRow,
  InventoryDashboardSummary,
  InventoryAlertsResponse,
  InventoryItemCreateInput,
  InventoryStoreCreateInput,
} from "@/lib/api";

function daysFromNow(n: number): string {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
}

const ITEMS: InventoryItemRow[] = [
  {
    id: "inv-1", item_code: "RH-GLOVE-L", barcode: null,
    name_en: "Nitrile Gloves (L)", name_hi: "नाइट्राइल दस्ताने (L)",
    category: "consumable", uom: "box", pack_size: 100, hsn_code: null,
    gst_rate: 12, reorder_point: 10, min_stock: 5, max_stock: 80, par_level: 40,
    abc_class: "A", is_cold_chain: false, is_controlled: false, track_expiry: true,
    default_cost_paise: 50000, manufacturer: null, status: "active",
    total_on_hand: 6, total_available: 6, stock_value_paise: 300000, stock_status: "low",
  },
  {
    id: "inv-2", item_code: "RH-SYRINGE-5ML", barcode: null,
    name_en: "Disposable Syringe 5ml", name_hi: "डिस्पोजेबल सिरिंज 5ml",
    category: "consumable", uom: "piece", pack_size: 1, hsn_code: null,
    gst_rate: 12, reorder_point: 200, min_stock: 100, max_stock: 2000, par_level: 1000,
    abc_class: "B", is_cold_chain: false, is_controlled: false, track_expiry: true,
    default_cost_paise: 800, manufacturer: null, status: "active",
    total_on_hand: 1500, total_available: 1500, stock_value_paise: 1200000, stock_status: "ok",
  },
  {
    id: "inv-3", item_code: "RH-PCR-REAGENT", barcode: null,
    name_en: "PCR Reagent Kit", name_hi: "पीसीआर अभिकर्मक किट",
    category: "reagent", uom: "vial", pack_size: 1, hsn_code: null,
    gst_rate: 5, reorder_point: 20, min_stock: 10, max_stock: 100, par_level: 50,
    abc_class: "A", is_cold_chain: true, is_controlled: false, track_expiry: true,
    default_cost_paise: 250000, manufacturer: null, status: "active",
    total_on_hand: 0, total_available: 0, stock_value_paise: 0, stock_status: "out",
  },
];

const STORES: InventoryStoreRow[] = [
  {
    id: "store-1", hospital_id: "h1", code: "CENTRAL", name_en: "Central Store",
    name_hi: "केंद्रीय भंडार", store_type: "central", parent_store_id: null,
    location_desc: "Ground floor", is_active: true,
  },
];

const BATCHES: InventoryBatchRow[] = [
  {
    id: "batch-1", item_id: "inv-1", item_code: "RH-GLOVE-L", item_name_en: "Nitrile Gloves (L)",
    store_id: "store-1", store_name_en: "Central Store", batch_number: "GL-2026-01",
    mfg_date: daysFromNow(-120), expiry_date: daysFromNow(25), quantity_available: 6,
    quantity_reserved: 0, cost_price_paise: 50000, mrp_paise: 60000, status: "active",
    vendor_name: "MedSupply Co", received_at: new Date().toISOString(), days_to_expiry: 25,
  },
  {
    id: "batch-2", item_id: "inv-2", item_code: "RH-SYRINGE-5ML", item_name_en: "Disposable Syringe 5ml",
    store_id: "store-1", store_name_en: "Central Store", batch_number: "SY-2025-09",
    mfg_date: daysFromNow(-300), expiry_date: daysFromNow(-10), quantity_available: 50,
    quantity_reserved: 0, cost_price_paise: 800, mrp_paise: 1000, status: "active",
    vendor_name: "MedSupply Co", received_at: new Date().toISOString(), days_to_expiry: -10,
  },
];

const SUMMARY: InventoryDashboardSummary = {
  total_items: ITEMS.length, active_items: ITEMS.length, total_stock_value_paise: 1500000,
  low_stock_count: 1, out_of_stock_count: 1, near_expiry_count: 1, expired_count: 1,
  quarantined_count: 0, store_count: STORES.length,
};

const ALERTS: InventoryAlertsResponse = {
  low_stock: [{
    item_id: "inv-1", item_code: "RH-GLOVE-L", item_name_en: "Nitrile Gloves (L)",
    category: "consumable", alert_type: "low_stock", on_hand: 6, reorder_point: 10,
    batch_number: null, store_name_en: null, expiry_date: null, days_to_expiry: null,
  }],
  out_of_stock: [{
    item_id: "inv-3", item_code: "RH-PCR-REAGENT", item_name_en: "PCR Reagent Kit",
    category: "reagent", alert_type: "out_of_stock", on_hand: 0, reorder_point: 20,
    batch_number: null, store_name_en: null, expiry_date: null, days_to_expiry: null,
  }],
  near_expiry: [{
    item_id: "inv-1", item_code: "RH-GLOVE-L", item_name_en: "Nitrile Gloves (L)",
    category: "consumable", alert_type: "near_expiry", on_hand: 6, reorder_point: 10,
    batch_number: "GL-2026-01", store_name_en: "Central Store", expiry_date: daysFromNow(25), days_to_expiry: 25,
  }],
  expired: [{
    item_id: "inv-2", item_code: "RH-SYRINGE-5ML", item_name_en: "Disposable Syringe 5ml",
    category: "consumable", alert_type: "expired", on_hand: 50, reorder_point: 200,
    batch_number: "SY-2025-09", store_name_en: "Central Store", expiry_date: daysFromNow(-10), days_to_expiry: -10,
  }],
};

export const inventoryHandlers = [
  http.get("/api/inventory/summary", () => HttpResponse.json(SUMMARY)),
  http.get("/api/inventory/alerts", () => HttpResponse.json(ALERTS)),
  http.get("/api/inventory/items", () => HttpResponse.json(ITEMS)),
  http.get("/api/inventory/stores", () => HttpResponse.json(STORES)),
  http.get("/api/inventory/batches", () => HttpResponse.json(BATCHES)),
  http.post("/api/inventory/items", async ({ request }: { request: Request }) => {
    const body = (await request.json()) as InventoryItemCreateInput;
    const row: InventoryItemRow = {
      id: `inv-${Date.now()}`, item_code: body.item_code, barcode: body.barcode ?? null,
      name_en: body.name_en, name_hi: body.name_hi ?? null, category: body.category,
      uom: body.uom ?? "piece", pack_size: body.pack_size ?? 1, hsn_code: body.hsn_code ?? null,
      gst_rate: body.gst_rate ?? 12, reorder_point: body.reorder_point ?? 0,
      min_stock: body.min_stock ?? 0, max_stock: body.max_stock ?? null, par_level: body.par_level ?? null,
      abc_class: null, is_cold_chain: body.is_cold_chain ?? false, is_controlled: body.is_controlled ?? false,
      track_expiry: body.track_expiry ?? true, default_cost_paise: body.default_cost_paise ?? null,
      manufacturer: body.manufacturer ?? null, status: "active",
      total_on_hand: 0, total_available: 0, stock_value_paise: 0, stock_status: "out",
    };
    return HttpResponse.json(row, { status: 201 });
  }),
  http.post("/api/inventory/stores", async ({ request }: { request: Request }) => {
    const body = (await request.json()) as InventoryStoreCreateInput;
    const row: InventoryStoreRow = {
      id: `store-${Date.now()}`, hospital_id: body.hospital_id, code: body.code,
      name_en: body.name_en, name_hi: body.name_hi ?? null, store_type: body.store_type ?? "central",
      parent_store_id: body.parent_store_id ?? null, location_desc: body.location_desc ?? null, is_active: true,
    };
    return HttpResponse.json(row, { status: 201 });
  }),
];
