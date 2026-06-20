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
  InventoryVendorRow,
  InventoryVendorCreateInput,
  InventoryGrnRow,
  InventoryGrnDetail,
  InventoryGrnCreateInput,
  InventoryGs1ParseResult,
  InventoryIndentRow,
  InventoryIndentDetail,
  InventoryIndentCreateInput,
  InventoryStockCountRow,
  InventoryStockCountDetail,
  InventoryReorderSuggestion,
  InventoryPoRow,
  InventoryPoDetail,
  InventoryPoCreateInput,
  InventoryRequisitionRow,
  InventoryRequisitionDetail,
  InventoryRequisitionCreateInput,
  InventoryReturnRow,
  InventoryReturnDetail,
  InventoryReturnCreateInput,
  InventoryExpiryReport,
  InventoryRecallRow,
  InventoryRecallCreateInput,
  InventoryRecallTrace,
  InventoryExcursionRow,
  InventoryExcursionCreateInput,
  InventoryControlledItem,
  InventoryAnalytics,
  InventoryDigest,
  InventoryForecastRow,
  InventoryForecastGenerate,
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

const VENDORS: InventoryVendorRow[] = [
  {
    id: "vend-1", code: "VEND-MEDSUP", name_en: "MedSupply Co", name_hi: "मेडसप्लाई कंपनी",
    gstin: "09ABCDE1234F1Z5", drug_license_no: null, gln: null, contact_person: "R. Sharma",
    phone: "0512-2200001", email: null, address: null, lead_time_days: 5, is_active: true,
  },
  {
    id: "vend-2", code: "VEND-SURGI", name_en: "SurgiCare Distributors", name_hi: "सर्जिकेयर वितरक",
    gstin: "09FGHIJ5678K2Z1", drug_license_no: null, gln: null, contact_person: "A. Verma",
    phone: "0522-3300002", email: null, address: null, lead_time_days: 7, is_active: true,
  },
];

const RECEIPTS: InventoryGrnRow[] = [
  {
    id: "grn-1", grn_number: "GRN-2026-000001", hospital_id: "h1", store_id: "store-1",
    store_name_en: "Central Store", vendor_id: "vend-1", vendor_name_en: "MedSupply Co",
    invoice_number: "INV-88", invoice_date: null, status: "received", total_value_paise: 2000000,
    received_at: new Date().toISOString(), line_count: 2,
  },
];

export const inventoryHandlers = [
  http.get("/api/inventory/summary", () => HttpResponse.json(SUMMARY)),
  http.get("/api/inventory/alerts", () => HttpResponse.json(ALERTS)),
  http.get("/api/inventory/items", () => HttpResponse.json(ITEMS)),
  http.get("/api/inventory/stores", () => HttpResponse.json(STORES)),
  http.get("/api/inventory/batches", () => HttpResponse.json(BATCHES)),
  http.get("/api/inventory/vendors", () => HttpResponse.json(VENDORS)),
  http.get("/api/inventory/goods-receipts", () => HttpResponse.json(RECEIPTS)),
  http.post("/api/inventory/vendors", async ({ request }: { request: Request }) => {
    const body = (await request.json()) as InventoryVendorCreateInput;
    const row: InventoryVendorRow = {
      id: `vend-${Date.now()}`, code: body.code, name_en: body.name_en, name_hi: body.name_hi ?? null,
      gstin: body.gstin ?? null, drug_license_no: body.drug_license_no ?? null, gln: body.gln ?? null,
      contact_person: body.contact_person ?? null, phone: body.phone ?? null, email: body.email ?? null,
      address: body.address ?? null, lead_time_days: body.lead_time_days ?? null, is_active: true,
    };
    return HttpResponse.json(row, { status: 201 });
  }),
  http.post("/api/inventory/goods-receipts", async ({ request }: { request: Request }) => {
    const body = (await request.json()) as InventoryGrnCreateInput;
    const total = body.lines.reduce((s, l) => s + l.quantity * (l.cost_price_paise ?? 0), 0);
    const detail: InventoryGrnDetail = {
      id: `grn-${Date.now()}`, grn_number: `GRN-2026-${String(Date.now()).slice(-6)}`,
      hospital_id: body.hospital_id, store_id: body.store_id, store_name_en: "Central Store",
      vendor_id: body.vendor_id ?? null, vendor_name_en: null, invoice_number: body.invoice_number ?? null,
      invoice_date: body.invoice_date ?? null, status: "received", total_value_paise: total,
      received_at: new Date().toISOString(), line_count: body.lines.length, notes: body.notes ?? null,
      lines: body.lines.map((l, i) => ({
        id: `grnl-${i}`, item_id: l.item_id, item_code: "", item_name_en: "", batch_number: l.batch_number,
        mfg_date: l.mfg_date ?? null, expiry_date: l.expiry_date ?? null, quantity: l.quantity,
        cost_price_paise: l.cost_price_paise ?? null, mrp_paise: l.mrp_paise ?? null, supply_batch_id: null,
      })),
    };
    return HttpResponse.json(detail, { status: 201 });
  }),
  http.post("/api/inventory/parse-gs1", async ({ request }: { request: Request }) => {
    const { barcode } = (await request.json()) as { barcode: string };
    const m = /\(?01\)?(\d{14})/.exec(barcode);
    const batch = /\(?10\)?([^(\x1d]+)/.exec(barcode);
    const result: InventoryGs1ParseResult = {
      gtin: m ? m[1] : null,
      batch_number: batch ? batch[1].trim() : null,
      expiry_date: null, mfg_date: null,
      item_id: null, item_code: null, item_name_en: null,
    };
    return HttpResponse.json(result);
  }),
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

  // Phase 3 — indents
  http.get("/api/inventory/indents", () => HttpResponse.json<InventoryIndentRow[]>([])),
  http.post("/api/inventory/indents", async ({ request }: { request: Request }) => {
    const body = (await request.json()) as InventoryIndentCreateInput;
    const detail: InventoryIndentDetail = {
      id: `ind-${Date.now()}`, indent_number: `INV-IND-2026-${String(Date.now()).slice(-6)}`,
      hospital_id: body.hospital_id, requesting_store_id: body.requesting_store_id, requesting_store_name_en: "Ward 1",
      source_store_id: body.source_store_id, source_store_name_en: "Central Store",
      status: "pending", priority: body.priority ?? "routine", notes: body.notes ?? null,
      created_at: new Date().toISOString(), line_count: body.lines.length,
      lines: body.lines.map((l, i) => ({
        id: `indl-${i}`, item_id: l.item_id, item_code: "", item_name_en: "",
        quantity_requested: l.quantity_requested, quantity_approved: null, quantity_issued: 0,
      })),
    };
    return HttpResponse.json(detail, { status: 201 });
  }),
  http.post("/api/inventory/indents/:id/approve", () => HttpResponse.json({ ok: true })),
  http.post("/api/inventory/indents/:id/issue", () => HttpResponse.json({ ok: true })),
  http.post("/api/inventory/indents/:id/cancel", () => HttpResponse.json({ ok: true })),
  http.post("/api/inventory/indents/:id/reject", () => HttpResponse.json({ ok: true })),

  // Phase 3 — cycle counts
  http.get("/api/inventory/stock-counts", () => HttpResponse.json<InventoryStockCountRow[]>([])),
  http.get("/api/inventory/stock-counts/:id", ({ params }: { params: Record<string, string> }) =>
    HttpResponse.json<InventoryStockCountDetail>({
      id: params.id, count_number: "INV-CNT-2026-000001", hospital_id: "h1", store_id: "store-1",
      store_name_en: "Central Store", status: "in_progress", notes: null,
      created_at: new Date().toISOString(), line_count: 0, lines: [],
    })),
  http.post("/api/inventory/stock-counts", async ({ request }: { request: Request }) => {
    const body = (await request.json()) as { hospital_id: string; store_id: string };
    const detail: InventoryStockCountDetail = {
      id: `cnt-${Date.now()}`, count_number: `INV-CNT-2026-${String(Date.now()).slice(-6)}`,
      hospital_id: body.hospital_id, store_id: body.store_id, store_name_en: "Central Store",
      status: "in_progress", notes: null, created_at: new Date().toISOString(), line_count: 0, lines: [],
    };
    return HttpResponse.json(detail, { status: 201 });
  }),
  http.patch("/api/inventory/stock-counts/:id/lines/:lineId", () => HttpResponse.json({ ok: true })),
  http.post("/api/inventory/stock-counts/:id/complete", () => HttpResponse.json({ ok: true })),

  // Phase 4 — reorder suggestions
  http.get("/api/inventory/reorder-suggestions", () => HttpResponse.json<InventoryReorderSuggestion[]>([
    { item_id: "inv-1", item_code: "RH-GLOVE-L", item_name_en: "Nitrile Gloves (L)", on_hand: 6, reorder_point: 10, max_stock: 80, suggested_qty: 74, has_open_po: false },
    { item_id: "inv-3", item_code: "RH-PCR-REAGENT", item_name_en: "PCR Reagent Kit", on_hand: 0, reorder_point: 20, max_stock: 100, suggested_qty: 100, has_open_po: false },
  ])),

  // Phase 4 — purchase orders
  http.get("/api/inventory/purchase-orders", () => HttpResponse.json<InventoryPoRow[]>([])),
  http.get("/api/inventory/purchase-orders/:id", ({ params }: { params: Record<string, string> }) =>
    HttpResponse.json<InventoryPoDetail>({
      id: params.id, po_number: "PO-2026-000001", hospital_id: "h1", store_id: "store-1", store_name_en: "Central Store",
      vendor_id: "vend-1", vendor_name_en: "MedSupply Co", status: "draft", expected_date: null,
      total_value_paise: 0, notes: null, created_at: new Date().toISOString(), line_count: 0, lines: [],
    })),
  http.post("/api/inventory/purchase-orders", async ({ request }: { request: Request }) => {
    const body = (await request.json()) as InventoryPoCreateInput;
    const total = body.lines.reduce((s, l) => s + l.quantity_ordered * (l.unit_cost_paise ?? 0), 0);
    const detail: InventoryPoDetail = {
      id: `po-${Date.now()}`, po_number: `PO-2026-${String(Date.now()).slice(-6)}`, hospital_id: body.hospital_id,
      store_id: body.store_id, store_name_en: "Central Store", vendor_id: body.vendor_id, vendor_name_en: "Vendor",
      status: "draft", expected_date: body.expected_date ?? null, total_value_paise: total, notes: body.notes ?? null,
      created_at: new Date().toISOString(), line_count: body.lines.length,
      lines: body.lines.map((l, i) => ({ id: `pol-${i}`, item_id: l.item_id, item_code: "", item_name_en: "",
        quantity_ordered: l.quantity_ordered, quantity_received: 0, unit_cost_paise: l.unit_cost_paise ?? null })),
    };
    return HttpResponse.json(detail, { status: 201 });
  }),
  http.post("/api/inventory/purchase-orders/:id/approve", () => HttpResponse.json({ ok: true })),
  http.post("/api/inventory/purchase-orders/:id/send", () => HttpResponse.json({ ok: true })),
  http.post("/api/inventory/purchase-orders/:id/cancel", () => HttpResponse.json({ ok: true })),

  // Phase 4 — requisitions
  http.get("/api/inventory/requisitions", () => HttpResponse.json<InventoryRequisitionRow[]>([])),
  http.get("/api/inventory/requisitions/:id", ({ params }: { params: Record<string, string> }) =>
    HttpResponse.json<InventoryRequisitionDetail>({
      id: params.id, requisition_number: "REQ-2026-000001", hospital_id: "h1", store_id: "store-1",
      store_name_en: "Central Store", status: "pending", po_id: null, notes: null,
      created_at: new Date().toISOString(), line_count: 0, lines: [],
    })),
  http.post("/api/inventory/requisitions", async ({ request }: { request: Request }) => {
    const body = (await request.json()) as InventoryRequisitionCreateInput;
    const detail: InventoryRequisitionDetail = {
      id: `req-${Date.now()}`, requisition_number: `REQ-2026-${String(Date.now()).slice(-6)}`, hospital_id: body.hospital_id,
      store_id: body.store_id, store_name_en: "Central Store", status: "pending", po_id: null, notes: body.notes ?? null,
      created_at: new Date().toISOString(), line_count: body.lines.length,
      lines: body.lines.map((l, i) => ({ id: `rl-${i}`, item_id: l.item_id, item_code: "", item_name_en: "",
        quantity: l.quantity, suggested_vendor_id: l.suggested_vendor_id ?? null })),
    };
    return HttpResponse.json(detail, { status: 201 });
  }),
  http.post("/api/inventory/requisitions/:id/approve", () => HttpResponse.json({ ok: true })),
  http.post("/api/inventory/requisitions/:id/reject", () => HttpResponse.json({ ok: true })),
  http.post("/api/inventory/requisitions/:id/convert", ({ params }: { params: Record<string, string> }) =>
    HttpResponse.json<InventoryPoDetail>({
      id: `po-${Date.now()}`, po_number: `PO-2026-${String(Date.now()).slice(-6)}`, hospital_id: "h1", store_id: "store-1",
      store_name_en: "Central Store", vendor_id: "vend-1", vendor_name_en: "Vendor", status: "draft", expected_date: null,
      total_value_paise: 0, notes: `From requisition ${params.id}`, created_at: new Date().toISOString(), line_count: 0, lines: [],
    }, { status: 201 })),

  // Phase 4 — vendor returns
  http.get("/api/inventory/returns", () => HttpResponse.json<InventoryReturnRow[]>([])),
  http.get("/api/inventory/returns/:id", ({ params }: { params: Record<string, string> }) =>
    HttpResponse.json<InventoryReturnDetail>({
      id: params.id, return_number: "RET-2026-000001", hospital_id: "h1", store_id: "store-1", store_name_en: "Central Store",
      vendor_id: null, vendor_name_en: null, reason: "damaged", total_value_paise: 0, notes: null,
      created_at: new Date().toISOString(), line_count: 0, lines: [],
    })),
  http.post("/api/inventory/returns", async ({ request }: { request: Request }) => {
    const body = (await request.json()) as InventoryReturnCreateInput;
    const detail: InventoryReturnDetail = {
      id: `ret-${Date.now()}`, return_number: `RET-2026-${String(Date.now()).slice(-6)}`, hospital_id: body.hospital_id,
      store_id: body.store_id, store_name_en: "Central Store", vendor_id: body.vendor_id ?? null, vendor_name_en: null,
      reason: body.reason, total_value_paise: 0, notes: body.notes ?? null, created_at: new Date().toISOString(),
      line_count: body.lines.length,
      lines: body.lines.map((l, i) => ({ id: `retl-${i}`, item_id: l.item_id, item_code: "", item_name_en: "",
        batch_id: l.batch_id ?? null, quantity: l.quantity, unit_cost_paise: l.unit_cost_paise ?? null })),
    };
    return HttpResponse.json(detail, { status: 201 });
  }),

  // Phase 5 — compliance
  http.get("/api/inventory/expiry-report", () => HttpResponse.json<InventoryExpiryReport>({
    expired: [], within_7: [], within_30: [], within_90: [],
    expired_count: 0, within_7_count: 0, within_30_count: 0, within_90_count: 0,
  })),
  http.get("/api/inventory/recalls", () => HttpResponse.json<InventoryRecallRow[]>([])),
  http.post("/api/inventory/recalls", async ({ request }: { request: Request }) => {
    const body = (await request.json()) as InventoryRecallCreateInput;
    return HttpResponse.json<InventoryRecallRow>({
      id: `rcl-${Date.now()}`, recall_number: `RCL-2026-${String(Date.now()).slice(-6)}`,
      hospital_id: body.hospital_id ?? null, item_id: body.item_id ?? null, batch_number: body.batch_number,
      recall_class: body.recall_class ?? "class_ii", status: "open", reason: body.reason ?? null,
      affected_batch_count: 0, affected_quantity: 0, notes: body.notes ?? null, created_at: new Date().toISOString(),
    }, { status: 201 });
  }),
  http.post("/api/inventory/recalls/:id/close", () => HttpResponse.json({ ok: true })),
  http.get("/api/inventory/recall-trace", ({ request }: { request: Request }) => {
    const batch = new URL(request.url).searchParams.get("batch_number") ?? "";
    return HttpResponse.json<InventoryRecallTrace>({
      batch_number: batch, item_id: null, locations: [], receipts: [], total_on_hand: 0, recalls: [],
    });
  }),
  http.get("/api/inventory/cold-chain", () => HttpResponse.json<InventoryExcursionRow[]>([])),
  http.post("/api/inventory/cold-chain", async ({ request }: { request: Request }) => {
    const body = (await request.json()) as InventoryExcursionCreateInput;
    return HttpResponse.json<InventoryExcursionRow>({
      id: `exc-${Date.now()}`, hospital_id: body.hospital_id, store_id: body.store_id, store_name_en: "Central Store",
      item_id: body.item_id ?? null, item_name_en: null, batch_id: body.batch_id ?? null, batch_number: null,
      temperature_c: body.temperature_c, breach_type: body.breach_type, duration_minutes: body.duration_minutes ?? null,
      status: "open", recorded_at: new Date().toISOString(), notes: body.notes ?? null,
    }, { status: 201 });
  }),
  http.post("/api/inventory/cold-chain/:id/resolve", () => HttpResponse.json({ ok: true })),
  http.get("/api/inventory/controlled-register", () => HttpResponse.json<InventoryControlledItem[]>([])),

  // Phase 6 — analytics, digest, forecasts
  http.get("/api/inventory/analytics", () => HttpResponse.json<InventoryAnalytics>({
    total_items: 12, active_items: 12, total_stock_value_paise: 1500000, stock_out_count: 1, low_stock_count: 1,
    near_expiry_count: 1, expired_count: 1, open_recalls: 0, open_excursions: 0,
    value_by_category: [{ category: "consumable", value_paise: 1200000, item_count: 8 }],
    abc: [{ abc_class: "A", item_count: 2, value_paise: 1200000 }, { abc_class: "B", item_count: 4, value_paise: 250000 }, { abc_class: "C", item_count: 6, value_paise: 50000 }],
    fast_movers: [{ item_id: "inv-2", item_code: "RH-SYRINGE-5ML", item_name_en: "Disposable Syringe 5ml", out_qty: 320 }],
    slow_movers: [{ item_id: "inv-1", item_code: "RH-GLOVE-L", item_name_en: "Nitrile Gloves (L)", out_qty: 2 }],
  })),
  http.get("/api/inventory/digest", () => HttpResponse.json<InventoryDigest>({
    generated_at: new Date().toISOString(), low_stock_count: 1, expiring_30_count: 1, open_recalls: 0, open_excursions: 0,
    low_stock: [{ label: "Nitrile Gloves (L)", detail: "on-hand 6 / reorder 10" }],
    expiring_30: [{ label: "Nitrile Gloves (L)", detail: "batch GL-2026-01 @ Central Store · 25d" }],
  })),
  http.get("/api/inventory/forecasts", () => HttpResponse.json<InventoryForecastRow[]>([])),
  http.post("/api/inventory/forecasts/generate", () => HttpResponse.json<InventoryForecastGenerate>({
    generated: 1, briefing: "1 item below projected demand cover. Review and accept to raise requisitions.",
    forecasts: [{
      id: "fc-1", item_id: "inv-2", item_code: "RH-SYRINGE-5ML", item_name_en: "Disposable Syringe 5ml",
      window_days: 90, total_out: 320, avg_daily_use: 3.6, on_hand: 40, lead_time_days: 7, suggested_order_qty: 10,
      rationale: "90-day usage 320 (~3.6/day). Cover 14d needs ~50; on-hand 40 → suggest ordering 10.",
      status: "pending", requisition_id: null, created_at: new Date().toISOString(),
    }],
  })),
  http.post("/api/inventory/forecasts/:id/accept", () => HttpResponse.json({ ok: true })),
  http.post("/api/inventory/forecasts/:id/dismiss", () => HttpResponse.json({ ok: true })),
];
