/**
 * Regression test for the staff-hub tile bug: registering a portal in
 * `STAFF_PORTALS` is NOT enough for it to appear on `/staff-portal`.
 *
 * The hub renders `HUB_PORTAL_ORDER.map((id) => STAFF_PORTALS[id])` — a
 * hand-maintained list running parallel to the registry. The WhatsApp Command
 * Centre was added to the registry (so it had a working route, sidebar entry,
 * switcher entry and command-palette entry) but omitted from that list, so its
 * tile was invisible on the hub and the only way in was typing the URL.
 *
 * Nothing in the type system catches that: `HUB_PORTAL_ORDER` is a
 * `StaffPortalId[]`, and a *subset* of the ids is perfectly valid — which is
 * exactly what makes the omission silent. These tests are the check that
 * cannot be expressed as a type.
 */
import {
  HUB_GROUPS,
  HUB_PORTAL_ORDER,
  STAFF_PORTALS,
  portalAllowed,
  type StaffPortalId,
} from "@/lib/staff/registry";

describe("staff portal registry ↔ hub ordering", () => {
  it("lists every hub-visible portal in HUB_PORTAL_ORDER", () => {
    // `hubGroup` is what marks a portal as belonging on the hub; the `hub`
    // pseudo-portal deliberately has none.
    const expected = (Object.keys(STAFF_PORTALS) as StaffPortalId[]).filter(
      (id) => STAFF_PORTALS[id].hubGroup !== undefined,
    );
    const missing = expected.filter((id) => !HUB_PORTAL_ORDER.includes(id));

    expect(missing).toEqual([]);
  });

  it("does not reference unknown or hub-less portals in HUB_PORTAL_ORDER", () => {
    const bogus = HUB_PORTAL_ORDER.filter(
      (id) => !STAFF_PORTALS[id] || STAFF_PORTALS[id].hubGroup === undefined,
    );

    expect(bogus).toEqual([]);
  });

  it("has no duplicate entries in HUB_PORTAL_ORDER", () => {
    expect(HUB_PORTAL_ORDER).toHaveLength(new Set(HUB_PORTAL_ORDER).size);
  });

  it("only uses hubGroup values the hub actually renders", () => {
    // The hub iterates HUB_GROUPS and filters by hubGroup; a portal carrying a
    // group outside that list would be dropped just as silently.
    const rendered = new Set<string>(HUB_GROUPS);
    const orphaned = HUB_PORTAL_ORDER.filter(
      (id) => !rendered.has(STAFF_PORTALS[id].hubGroup as string),
    );

    expect(orphaned).toEqual([]);
  });

  it("gives every portal a route, roles and a name resolver", () => {
    for (const id of HUB_PORTAL_ORDER) {
      const portal = STAFF_PORTALS[id];
      expect(portal.homeHref).toMatch(/^\//);
      expect(portal.roles.length).toBeGreaterThan(0);
      expect(typeof portal.name).toBe("function");
    }
  });

  it("surfaces the WhatsApp Command Centre tile to command_centre and admin", () => {
    const portal = STAFF_PORTALS.whatsappCentre;
    expect(portal.homeHref).toBe("/whatsapp-centre");

    // Reproduce exactly what the hub computes: walk HUB_PORTAL_ORDER, keep the
    // portals this role unlocks, then filter by group. Asserting on the derived
    // list rather than on the registry fields is what makes this a test of the
    // tile being *visible*, not merely of the portal being *defined* — the
    // distinction the original bug turned on.
    const tilesFor = (role: string) =>
      HUB_PORTAL_ORDER.map((id) => STAFF_PORTALS[id])
        .filter((p) => portalAllowed(p, role))
        .filter((p) => p.hubGroup === "operations")
        .map((p) => p.id);

    expect(tilesFor("admin")).toContain("whatsappCentre");
    expect(tilesFor("command_centre")).toContain("whatsappCentre");
    // …and stays hidden from roles that must not read patient conversations.
    expect(tilesFor("doctor")).not.toContain("whatsappCentre");
    expect(tilesFor("front_desk")).not.toContain("whatsappCentre");
  });
});
