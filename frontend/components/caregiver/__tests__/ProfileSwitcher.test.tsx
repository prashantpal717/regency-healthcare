/**
 * Regression test for the caregiver dependent-switch bug: selecting a
 * dependent in `ProfileSwitcher` must update every caregiver-aware view
 * (here: a `["portal","dashboard",acting]`-keyed consumer, mirroring
 * `app/(portal)/portal/page.tsx`) to that dependent's own data, and must
 * never leave stale/contaminated data cached under the *previous*
 * context's query key.
 */
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";

import { ProfileSwitcher } from "@/components/caregiver/ProfileSwitcher";
import { useAppStore } from "@/lib/store";
import { portalApi } from "@/lib/api";

jest.mock("next/navigation", () => ({
  useRouter: () => ({ push: jest.fn() }),
  usePathname: () => "/portal",
}));

const SELF_PATIENT = { id: "self-1", full_name: "Kavita Shukla" };
const DEPENDENT = { id: "dep-aarav", full_name: "Aarav Shukla" };

function dashboardPayloadFor(name: string, id: string) {
  return {
    patient: {
      id,
      full_name: name,
      date_of_birth: null,
      gender: null,
      blood_group: null,
      conditions: [],
      allergies: [],
      emergency_contact: null,
      ai_health_score: null,
    },
    latest_vitals: null,
    upcoming_appointments: [],
    active_medications: [],
    risk_scores: [],
  };
}

/** Mirrors the real dashboard page's caregiver-aware query — same key
 *  shape and queryFn — without importing the full page (unrelated i18n /
 *  chart / insight-card dependencies would bloat this unit test). */
function DashboardProbe() {
  const acting = useAppStore((s) => s.activeDependentId);
  const { data } = useQuery({
    queryKey: ["portal", "dashboard", acting ?? "self"],
    queryFn: portalApi.dashboard,
    staleTime: 60_000,
  });
  return <div data-testid="dashboard-name">{data?.patient.name ?? "loading"}</div>;
}

describe("ProfileSwitcher — dependent switching", () => {
  let queryClient: QueryClient;
  let fetchMock: jest.Mock;

  beforeEach(() => {
    queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    // jsdom's test environment doesn't provide a global `fetch`/`Response`,
    // so the mock returns a plain object exposing only what `request()` in
    // lib/api.ts actually touches (`ok`, `status`, `json()`, `text()`).
    const jsonResponse = (body: unknown) => ({
      ok: true,
      status: 200,
      json: async () => body,
      text: async () => JSON.stringify(body),
    });

    fetchMock = jest.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const headers = new Headers(init?.headers);
      const actingFor = headers.get("X-Acting-For");

      if (url.endsWith("/api/caregiver/dependents")) {
        return jsonResponse([
          {
            patient_id: DEPENDENT.id,
            relationship_id: "rel-1",
            full_name: DEPENDENT.full_name,
            age: 10,
            gender: "male",
            is_minor: true,
            relationship_type: "parent_of_minor",
            status: "active",
            permissions: {
              can_view_records: true,
              can_book_appointments: true,
              can_manage_medications: true,
              can_manage_devices: true,
              can_view_billing: true,
              can_download_reports: true,
              can_share_records: true,
              can_update_profile: true,
            },
            photo_initials: "AS",
          },
        ]);
      }

      if (url.endsWith("/api/patients/me/dashboard")) {
        const body =
          actingFor === DEPENDENT.id
            ? dashboardPayloadFor(DEPENDENT.full_name, DEPENDENT.id)
            : dashboardPayloadFor(SELF_PATIENT.full_name, SELF_PATIENT.id);
        return jsonResponse(body);
      }

      throw new Error(`Unexpected fetch in test: ${url}`);
    });
    global.fetch = fetchMock as unknown as typeof fetch;

    useAppStore.setState({
      token: "test-token",
      patientId: SELF_PATIENT.id,
      mobile: "9140470194",
      activeDependentId: null,
      activeDependentName: null,
    });
  });

  afterEach(() => {
    queryClient.clear();
    jest.restoreAllMocks();
  });

  function renderHarness() {
    return render(
      <QueryClientProvider client={queryClient}>
        <DashboardProbe />
        <ProfileSwitcher />
      </QueryClientProvider>,
    );
  }

  it("updates the displayed name to the selected dependent and does not leave stale data cached under the previous context", async () => {
    const user = userEvent.setup();
    renderHarness();

    await waitFor(() =>
      expect(screen.getByTestId("dashboard-name")).toHaveTextContent(SELF_PATIENT.full_name),
    );

    await user.click(screen.getByRole("button", { name: /my profile/i }));
    await user.click(await screen.findByText(DEPENDENT.full_name));

    // The dashboard consumer must switch to showing the selected
    // dependent's name.
    await waitFor(() =>
      expect(screen.getByTestId("dashboard-name")).toHaveTextContent(DEPENDENT.full_name),
    );

    // The header chip itself must reflect the newly selected dependent.
    expect(screen.getByRole("button", { name: new RegExp(DEPENDENT.full_name) })).toBeInTheDocument();

    // Regression check: the previous ("self") context's cache slot must
    // still hold the caregiver's own data, not the dependent's — an eager
    // refetch racing the store update would otherwise cache the
    // dependent's payload under the "self" key.
    const selfCache = queryClient.getQueryData<{ patient: { name: string } }>([
      "portal",
      "dashboard",
      "self",
    ]);
    expect(selfCache?.patient.name).toBe(SELF_PATIENT.full_name);

    const dependentCache = queryClient.getQueryData<{ patient: { name: string } }>([
      "portal",
      "dashboard",
      DEPENDENT.id,
    ]);
    expect(dependentCache?.patient.name).toBe(DEPENDENT.full_name);
  });

  it("switching back to 'My Profile' restores the caregiver's own name", async () => {
    const user = userEvent.setup();
    renderHarness();

    await waitFor(() =>
      expect(screen.getByTestId("dashboard-name")).toHaveTextContent(SELF_PATIENT.full_name),
    );

    await user.click(screen.getByRole("button", { name: /my profile/i }));
    await user.click(await screen.findByText(DEPENDENT.full_name));
    await waitFor(() =>
      expect(screen.getByTestId("dashboard-name")).toHaveTextContent(DEPENDENT.full_name),
    );

    await user.click(screen.getByRole("button", { name: new RegExp(DEPENDENT.full_name) }));
    await user.click(await screen.findByText("My Profile"));

    await waitFor(() =>
      expect(screen.getByTestId("dashboard-name")).toHaveTextContent(SELF_PATIENT.full_name),
    );
  });
});
