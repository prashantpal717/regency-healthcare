# Domain: Pathology / Lab (LIS)

Lab & Pathology portal L1–L3: order → collection → accession → result entry → validation/sign-out, plus QC, reagents, home-collection, histopath, NABL print, public display.

| Layer | Owns |
|---|---|
| Routers | `lab_portal.py` (`/api/lab/*`, role `admin` + `get_optional_user`) · `lab_reports.py` (`/api/lab-reports`, patient-facing) |
| Services | `lab_order_service.py` · `lab_result_service.py` · `lab_analyzer_service.py` · `lab_interpretation_graph.py` / `lab_summary.py` · `lab_qc_service.py` / `lab_westgard.py` / `lab_reference.py` · `lab_reagent_service.py` · `lab_histopath_service.py` · `lab_report_service.py` |
| Models | `lab_order.py` · `lab_specimen.py` · `lab_report.py` · `lab_analyzer.py` · `lab_qc.py` · `lab_reagent.py` · `lab_histopath.py` · `test_catalog.py` |
| Migrations | `0021`–`0027` (orders, report-item link, analyzer, QC, reagent, outreach, histopath) |
| Frontend | `app/(lab)/lab/*` + public `(lab)/lab-display` · patient `components/patient/LabTracker.tsx` |
| API client | `labApi` · `labReportsApi` |

**Key contracts**
- Results never auto-release — sign-out only via the validation canvas (HITL); AI interpretation is the human edit surface.
- Lab roles (lab_tech/phlebotomist/pathologist) are a future auth slice; backend uses `get_optional_user` + audits when a token is present.

**Deep docs:** [`lab-pathology-portal-design.md`](../lab-pathology-portal-design.md) · [`frontend/app/(lab)/CLAUDE.md`](../../frontend/app/(lab)/CLAUDE.md).
