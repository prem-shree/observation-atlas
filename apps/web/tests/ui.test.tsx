import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { Drawer } from "@/components/Drawer";
import { Search } from "@/components/Search";
import { Sidebar } from "@/components/Sidebar";
import { DEFAULT_ACTIVE, DEFAULT_HIDDEN } from "@/lib/categories";
import { useMap } from "@/lib/store";

const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } });
let routes: Record<string, () => Response>;
beforeEach(() => {
  routes = {};
  URL.createObjectURL = () => "blob:x"; URL.revokeObjectURL = () => {};
  vi.stubGlobal("fetch", vi.fn(async (u: string) => { const k = Object.keys(routes).find((r) => u.includes(r)); return k ? routes[k]!() : json({ detail: "Not found" }, 404); }));
  useMap.setState({ active: DEFAULT_ACTIVE, hidden: DEFAULT_HIDDEN, selected: null, flight: null, at: null, sidebarOpen: true });
});
afterEach(cleanup);
const show = (ui: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

const observation = { id: "s:1", source_id: "s", source_type: "snapshot", category: "traffic_camera", subcategory: "urban", subcategory_label: "Urban", name: "Main Street", latitude: 1, longitude: 2, heading: 90, altitude: null,
  observed_at: new Date(Date.now() - 86400_000).toISOString(), last_seen: new Date().toISOString(), refresh_interval_sec: 300, attribution_url: "https://x.org", license_tier: "open_attribution", availability_status: "available", freshness: "stale", metadata: {}, media: [], has_track: false,
  source: { id: "s", name: "S", organization: "City Roads", homepage: null, license_name: "CC BY 4.0", license_url: null, attribution_text: "© City Roads", attribution_url: null, notes: null, state: "healthy", last_success_at: null } };

it("says plainly when an observation is stale, and credits its source", async () => {
  routes["/observations/s"] = () => json(observation);
  useMap.setState({ selected: "s:1" }); show(<Drawer />);
  expect(await screen.findByText("Main Street")).toBeTruthy();
  expect(screen.getByText("Stale")).toBeTruthy(); expect(screen.getByText("24 h ago")).toBeTruthy();
  expect(screen.getByText("City Roads")).toBeTruthy(); expect(screen.getByText("© City Roads")).toBeTruthy();
});
it("explains a record that has gone", async () => {
  useMap.setState({ selected: "s:gone" }); show(<Drawer />);
  expect(await screen.findByText(/no longer available/)).toBeTruthy();
});
it("shows a camera fault and offers a retry", async () => {
  routes["/observations/s"] = () => json({ ...observation, media: [{ kind: "snapshot", label: "Snapshot", src: "/api/v1/media/s:1/0", delivery: "proxy", refresh_sec: 300 }] });
  routes["/media/"] = () => json({ detail: "The camera is not responding" }, 502);
  useMap.setState({ selected: "s:1" }); show(<Drawer />);
  expect(await screen.findByText(/The camera is not responding/)).toBeTruthy(); expect(screen.getByRole("button", { name: /Try now/ })).toBeTruthy();
});
it("opens link-only cameras at the operator, with no image request", async () => {
  routes["/observations/s"] = () => json({ ...observation, media: [{ kind: "link", label: "View at operator", src: "https://op.org/", delivery: "link" }] });
  useMap.setState({ selected: "s:1" }); show(<Drawer />);
  expect((await screen.findByRole("link", { name: /View at operator/ })).getAttribute("href")).toBe("https://op.org/"); expect(document.querySelector("img")).toBeNull();
});
it("searches with the keyboard", async () => {
  routes["/search"] = () => json({ results: [{ kind: "city", name: "Oslo", detail: "NO", latitude: 59.9, longitude: 10.7, zoom: 10 }, { kind: "observation", id: "a:OSL", name: "Oslo Airport", detail: "OSL", category: "aviation", subcategory: "large_airport", latitude: 60.2, longitude: 11.1, zoom: 12 }] });
  show(<Search />); const u = userEvent.setup();
  await u.type(screen.getByRole("combobox"), "oslo"); await screen.findByText("Oslo Airport");
  await u.keyboard("{ArrowDown}{Enter}");
  expect(useMap.getState().selected).toBe("a:OSL"); expect(useMap.getState().flight?.target).toMatchObject({ lat: 60.2, lng: 11.1 });
});
it("switches layers and types independently", async () => {
  routes["/categories"] = () => json({ categories: [{ id: "aviation", label: "Airports & Aviation", count: 50, latest_observation: null, subcategories: [{ id: "large_airport", label: "Large airports", count: 10 }, { id: "heliport", label: "Heliports", count: 40 }], sources: [{ id: "o", name: "OurAirports", state: "quarantined", last_success_at: null }] }] });
  show(<Sidebar />); const u = userEvent.setup();
  await waitFor(() => expect(screen.getByText("10")).toBeTruthy()); // hidden types are not counted
  await u.click(screen.getByRole("switch", { name: "Show Airports & Aviation" })); expect(useMap.getState().active).not.toContain("aviation");
  await u.click(screen.getByText("Airports & Aviation")); expect(screen.getByText("Quarantined")).toBeTruthy();
  await u.click(screen.getByRole("checkbox", { name: /Heliports/ }));
  expect(useMap.getState().active).toContain("aviation"); expect(useMap.getState().hidden).not.toContain("aviation.heliport");
});
