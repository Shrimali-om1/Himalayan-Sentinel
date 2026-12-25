import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, waitFor } from "@testing-library/react";
import type { StyleSpecification } from "maplibre-gl";
import { guardShieldFilters, isCancelledStyleRequest, observeSourceUpdate, SentinelMap } from "@/components/maps/SentinelMap";

const mockMaps = vi.hoisted(() => [] as Array<{
  handlers: Map<string, (...args: never[]) => void>;
  sources: Map<string, { setData: ReturnType<typeof vi.fn> }>;
  remove: ReturnType<typeof vi.fn>;
  addSource: ReturnType<typeof vi.fn>;
  off: ReturnType<typeof vi.fn>;
}>);
vi.mock("@/lib/maplibre", () => ({ loadMapLibre: async () => ({
  setWorkerUrl: vi.fn(), NavigationControl: class {},
  Map: class {
    handlers = new Map<string, (...args: never[]) => void>();
    sources = new Map<string, { setData: ReturnType<typeof vi.fn> }>();
    remove = vi.fn();
    off = vi.fn();
    addSource = vi.fn((id: string) => { this.sources.set(id, { setData: vi.fn().mockResolvedValue(undefined) }); });
    addLayer = vi.fn(); setLayoutProperty = vi.fn(); addControl = vi.fn();
    getSource = (id: string) => this.sources.get(id);
    getLayer = () => undefined;
    on = (event: string, layer: string | ((...args: never[]) => void), handler?: (...args: never[]) => void) => {
      this.handlers.set(typeof layer === "string" ? `${event}:${layer}` : event, typeof layer === "string" ? handler! : layer);
    };
    constructor() { mockMaps.push(this); }
  },
}) }));

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("map initialization", () => {
  it("keeps the map on data updates and disposes listeners and map once", async () => {
    mockMaps.length = 0;
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ version: 8, sources: {}, layers: [] }) }));
    const view = render(<React.StrictMode><SentinelMap hazards={[]} assets={[]}/></React.StrictMode>);
    await waitFor(() => expect(mockMaps.length).toBe(1));
    const map = mockMaps[0];
    const load = map.handlers.get("load");
    expect(load).toBeDefined();
    React.act(() => { load?.(); });
    view.rerender(<React.StrictMode><SentinelMap hazards={[]} assets={[]}/></React.StrictMode>);
    expect(mockMaps).toHaveLength(1);
    expect(map.sources.get("assets")?.setData).toHaveBeenCalled();
    view.unmount();
    expect(map.remove).toHaveBeenCalledTimes(1);
    expect(map.off).toHaveBeenCalledWith("load", load);
    expect(map.off).toHaveBeenCalledWith("click", "hazards-layer", expect.any(Function));
    React.act(() => { load?.(); });
    expect(map.remove).toHaveBeenCalledTimes(1);
  });
  it("recognizes cancellation only for the aborted request", () => {
    const controller = new AbortController();
    const abort = new DOMException("Aborted", "AbortError");
    expect(isCancelledStyleRequest(abort, controller.signal)).toBe(false);
    controller.abort();
    expect(isCancelledStyleRequest(abort, controller.signal)).toBe(true);
    expect(isCancelledStyleRequest(new Error("network failure"), controller.signal)).toBe(false);
  });

  it("observes worker update rejections and reports genuine errors", async () => {
    const errors = vi.spyOn(console, "error").mockImplementation(() => {});
    observeSourceUpdate(Promise.reject(new DOMException("Aborted", "AbortError")), () => true);
    observeSourceUpdate(Promise.reject(new Error("worker failed")), () => true);
    observeSourceUpdate(Promise.reject(new DOMException("Aborted", "AbortError")), () => false);
    await Promise.resolve();
    expect(errors).toHaveBeenCalledTimes(2);
    errors.mockRestore();
  });
  it("guards the shield comparison without changing unrelated layers", () => {
    const style = { version: 8, sources: {}, layers: [
      { id: "highway-shield-non-us", type: "symbol", filter: ["<=", ["get", "ref_length"], 6] },
      { id: "other", type: "background" },
    ] } as StyleSpecification;
    const guarded = guardShieldFilters(style);
    expect(guarded.layers[0]).toMatchObject({ filter: ["all", ["==", ["typeof", ["get", "ref_length"]], "number"], ["<=", ["get", "ref_length"], 6]] });
    expect(guarded.layers[1]).toBe(style.layers[1]);
    expect(style.layers[0]).toMatchObject({ filter: ["<=", ["get", "ref_length"], 6] });
  });

  it("aborts a pending style request on unmount without reporting an error", async () => {
    let signal: AbortSignal | undefined;
    vi.stubGlobal("fetch", vi.fn((_url: string, options: RequestInit) => new Promise((_resolve, reject) => {
      signal = options.signal as AbortSignal;
      signal.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")), { once: true });
    })));
    const errors = vi.spyOn(console, "error").mockImplementation(() => {});
    const view = render(<SentinelMap hazards={[]} assets={[]}/>);
    await waitFor(() => expect(signal).toBeDefined());
    view.unmount();
    expect(signal?.aborted).toBe(true);
    await Promise.resolve();
    expect(errors).not.toHaveBeenCalled();
    errors.mockRestore();
  });
});
