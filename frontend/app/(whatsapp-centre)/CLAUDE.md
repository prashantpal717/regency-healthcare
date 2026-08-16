# WhatsApp Command Centre — Claude Code Context

<!-- Added 2026-08-15 (Aria-on-WhatsApp Phase 7).
     Source of truth: frontend/ARCHITECTURE.md · backend design
     backend/app/services/whatsapp_analytics_service.py -->

The `(whatsapp-centre)` route group — staff dashboard for the **Aria-on-WhatsApp**
bot (Meta Cloud API webhook in `backend/app/routers/whatsapp.py`). Single tabbed
page `/whatsapp-centre`; emerald accent, light theme aligned with the staff portals.

Sibling of `(command-centre)` (Aria-Voice), not a tab inside it: same audience,
different shape.

## Local Inventory

| Tab (one page: `whatsapp-centre/page.tsx`) | Data |
|---|---|
| Overview — KPIs, volume, peak hours, language/sentiment/resolution splits | `whatsappAnalyticsApi.overview(windowDays)` |
| Conversations — server-filtered table + thread drill-down | `.conversations(filters)` / `.conversation(id)` |
| Sentiment — daily trend, weekday×hour heatmap, flagged queue | `.sentimentTrends(windowDays)` |
| Intents & Gaps — top intents/topics + unanswered-question queue | `.intents(windowDays)` |
| Funnels — booking funnel conversion/drop-off | `.funnels(windowDays)` |
| Bot Health — latency percentiles, spend, template delivery, alerts | `.health(windowDays)` |

## Local Invariants

1. **Guard wrap:** `<AdminGuard allow={["command_centre","admin"]}
   portal="whatsapp-centre">`.
2. **API:** all calls via `whatsappAnalyticsApi`; hooks in
   `lib/hooks/useWhatsAppAnalytics.ts` with `["whatsapp", …]` query keys;
   15–60 s polling (no SSE — WhatsApp is bursty, so polling is
   indistinguishable from push here at a fraction of the complexity).
3. **i18n:** strings under `t.whatsappCentre.*` in both `en.ts` and `hi.ts`.
4. **Real data only — no MSW mocks** for this portal.
5. **Reuse the analytics suite** (`StatCard`, `DataTable`, `charts.tsx`,
   `Dialog`, `Select`) — don't add a chart library. `Heatmap` and
   `FunnelChart` were added to `charts.tsx` for this portal.
6. **Never render a full phone number outside the thread dialog.** List rows
   carry `wa_id_masked`; only `WaConversationDetail.wa_id` is unmasked, and
   fetching it writes a server-side audit row naming the reader. That is also
   why `useWhatsAppConversation` is not polled — a background refetch would
   fabricate access events for a dialog nobody is looking at.
