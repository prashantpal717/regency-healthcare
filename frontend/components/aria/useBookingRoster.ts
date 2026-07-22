"use client";

/**
 * useBookingRoster — the signed-in patient's family roster for booking.
 *
 * When a `patient` is logged in, both Aria booking flows can book for the
 * account holder **or** any of their caregiver dependents without re-typing a
 * name/phone. This assembles that roster — self + active dependents — from the
 * auth store and `caregiverApi.listDependents`. The chosen member's
 * `patient_id` is sent to `/aria/booking/confirm`, where the backend
 * re-validates it against the phone's roster
 * (`booking_identity.resolve_online_patient`).
 *
 * Key responsibilities:
 * - Report `enabled` only when we truly have a patient identity to book under
 *   (role `patient` + a `patientId` + a `mobile` to anchor on).
 * - Expose the account-holder `phone` (the identity anchor sent with
 *   `patient_id`) and a flat `members` list with a `isSelf` flag.
 *
 * Notes:
 * - Guests (logged out) get `enabled === false` and an empty roster, so the
 *   flows fall back to their existing name/phone capture unchanged.
 * - Dependents are filtered to `status === "active"` — mirrors the backend
 *   roster query, which only includes active caregiver relationships.
 *
 * @module
 */

import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";

import { caregiverApi } from "@/lib/api";
import { useAppStore } from "@/lib/store";

/** One bookable identity — the account holder or an active dependent. */
export interface RosterMember {
  patientId: string;
  name: string;
  isSelf: boolean;
}

export interface BookingRoster {
  /** True when a signed-in patient identity can anchor a `patient_id` booking. */
  enabled: boolean;
  /** Account-holder mobile — sent as the identity anchor with `patient_id`. */
  phone: string | null;
  members: RosterMember[];
  isLoading: boolean;
}

export function useBookingRoster(): BookingRoster {
  const role = useAppStore((s) => s.role);
  const patientId = useAppStore((s) => s.patientId);
  const mobile = useAppStore((s) => s.mobile);
  const displayName = useAppStore((s) => s.displayName);

  const enabled = role === "patient" && Boolean(patientId) && Boolean(mobile);

  const dependentsQuery = useQuery({
    queryKey: ["aria-booking-roster", patientId],
    queryFn: () => caregiverApi.listDependents(),
    enabled,
    staleTime: 5 * 60_000,
  });

  const members = useMemo<RosterMember[]>(() => {
    if (!enabled || !patientId) return [];
    const self: RosterMember = { patientId, name: displayName || "Myself", isSelf: true };
    const dependents = (dependentsQuery.data ?? [])
      .filter((d) => d.status === "active")
      .map((d) => ({ patientId: d.patient_id, name: d.full_name, isSelf: false }));
    return [self, ...dependents];
  }, [enabled, patientId, displayName, dependentsQuery.data]);

  return { enabled, phone: mobile, members, isLoading: dependentsQuery.isLoading };
}
