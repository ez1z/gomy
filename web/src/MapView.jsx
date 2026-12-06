import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { hexColor, isPutrajaya } from "./format.js";
import { listReports } from "./api.js";
import { bboxOf, reportAria, reportType } from "./reports.js";

const KL_CENTRE = [3.139, 101.6869];

const FETCH_DELAY_MS = 400;

// Place names come from search and shared links: set them as text, never as HTML.
function labelNode(text) {
  const el = document.createElement("span");
  el.textContent = text;
  return el;
}

// One map. Layers kept in refs: route (selected option), pins (start/end), reports
// (active problem markers, fetched for the visible bounds) and the draggable report pin.
// Room for the floating top bar so pins and route ends are not hidden under it.
const FIT_PAD = { paddingTopLeft: [40, 84], paddingBottomRight: [40, 40] };

export default function MapView({
  from, to, stops = [], picking, onPick, option, userPos,
  reportPin, onReportPin, onViewChange, onSelectReport, reportsVersion,
}) {
  const elRef = useRef(null);
  const mapRef = useRef(null);
  const fitRef = useRef(null);
  const fit = (map, bounds, opts) => {
    fitRef.current = { bounds, opts };
    map.fitBounds(bounds, opts);
  };
  const userRef = useRef(null);
  const pinLayer = useRef(null);
  const routeLayer = useRef(null);
  const reportLayer = useRef(null);
  const pickRef = useRef({ picking, onPick });
  pickRef.current = { picking, onPick };
  const cb = useRef({});
  cb.current = { reportPin, onReportPin, onViewChange, onSelectReport };
  const dropRef = useRef(null);
  const reportsState = useRef({ timer: null, ctrl: null, schedule: null });

  useEffect(() => {
    const map = L.map(elRef.current, { zoomControl: true, attributionControl: false }).setView(KL_CENTRE, 12);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "© OpenStreetMap contributors",
    }).addTo(map);
    routeLayer.current = L.layerGroup().addTo(map);
    pinLayer.current = L.layerGroup().addTo(map);
    reportLayer.current = L.layerGroup().addTo(map);
    map.on("click", (e) => {
      const { picking: p, onPick: pick } = pickRef.current;
      if (p && pick) pick({ lat: e.latlng.lat, lon: e.latlng.lng });
      else if (cb.current.reportPin && cb.current.onReportPin) cb.current.onReportPin({ lat: e.latlng.lat, lon: e.latlng.lng });
    });
    mapRef.current = map;

    // Active reports in view: fetch on moveend, debounced; a newer fetch cancels the older one.
    const st = reportsState.current;
    const draw = (list) => {
      const layer = reportLayer.current;
      if (!layer) return;
      layer.clearLayers();
      for (const r of list) {
        const t = reportType(r.type);
        const m = L.marker([r.lat, r.lon], {
          keyboard: true,
          title: reportAria(r),
          icon: L.divIcon({
            className: "rpt-marker",
            html: `<span class="rpt-pin${t.tone ? ` rpt-pin-${t.tone}` : ""}" aria-hidden="true">${t.symbol}</span>`,
            iconSize: [36, 36],
            iconAnchor: [18, 18],
          }),
        });
        m.on("click", () => cb.current.onSelectReport?.(r));
        m.addTo(layer);
        m.getElement()?.setAttribute("aria-label", reportAria(r));
      }
    };
    const load = async () => {
      st.ctrl?.abort();
      const ctrl = new AbortController();
      st.ctrl = ctrl;
      try {
        const list = await listReports(bboxOf(map.getBounds()), ctrl.signal);
        if (!ctrl.signal.aborted && Array.isArray(list)) draw(list);
      } catch {
        /* keep the markers already shown; the map still works without them */
      }
    };
    st.schedule = (delay = FETCH_DELAY_MS) => {
      clearTimeout(st.timer);
      st.timer = setTimeout(load, delay);
    };
    map.on("moveend", () => {
      cb.current.onViewChange?.({ bounds: map.getBounds(), center: map.getCenter() });
      st.schedule();
    });
    cb.current.onViewChange?.({ bounds: map.getBounds(), center: map.getCenter() });
    st.schedule();
    // When the panel grows or shrinks, keep the trip or route in view, unless the user moved the map.
    map.on("dragstart", () => (fitRef.current = null));
    let resizeTimer = 0;
    const ro = new ResizeObserver(() => {
      map.invalidateSize();
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => {
        const f = fitRef.current;
        if (f && mapRef.current) mapRef.current.fitBounds(f.bounds, f.opts);
      }, 160);
    });
    ro.observe(elRef.current);
    return () => {
      clearTimeout(st.timer);
      clearTimeout(resizeTimer);
      st.ctrl?.abort();
      ro.disconnect();
      map.remove();
      dropRef.current = null;
      userRef.current = null;
      mapRef.current = null;
      pinLayer.current = routeLayer.current = reportLayer.current = null;
    };
  }, []);

  useEffect(() => {
    elRef.current?.classList.toggle("is-picking", !!picking || !!reportPin);
  }, [picking, reportPin]);

  // Refetch markers after a report or a vote changes what is active.
  useEffect(() => {
    reportsState.current.schedule?.(0);
  }, [reportsVersion]);

  // Draggable pin for the report flow: tap the map to move it, or drag it.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (!reportPin) {
      dropRef.current?.remove();
      dropRef.current = null;
      return;
    }
    if (dropRef.current) {
      dropRef.current.setLatLng([reportPin.lat, reportPin.lon]);
      return;
    }
    const m = L.marker([reportPin.lat, reportPin.lon], {
      draggable: true,
      keyboard: false,
      zIndexOffset: 1000,
      title: "Report location. Drag to move.",
      icon: L.divIcon({ className: "rpt-drop", html: '<span class="rpt-drop-dot" aria-hidden="true"></span>', iconSize: [40, 40], iconAnchor: [20, 38] }),
    });
    m.on("dragend", () => {
      const ll = m.getLatLng();
      cb.current.onReportPin?.({ lat: ll.lat, lon: ll.lng });
    });
    m.addTo(map);
    dropRef.current = m;
  }, [reportPin]);

  // The user's live position during a journey: one dot, moved with each fix, panned to but not re-zoomed.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (!userPos) {
      userRef.current?.remove();
      userRef.current = null;
      return;
    }
    if (userRef.current) {
      userRef.current.setLatLng(userPos);
    } else {
      userRef.current = L.marker(userPos, {
        interactive: false,
        keyboard: false,
        icon: L.divIcon({ className: "user-dot-wrap", html: '<span class="user-dot"></span>', iconSize: [22, 22] }),
      }).addTo(map);
    }
    map.panTo(userPos);
  }, [userPos]);

  useEffect(() => {
    const map = mapRef.current;
    const layer = pinLayer.current;
    if (!map || !layer) return;
    layer.clearLayers();
    const pts = [];
    if (from) {
      L.circleMarker([from.lat, from.lon], {
        radius: 9, weight: 4, color: "#13213c", fillColor: "#ffffff", fillOpacity: 1, interactive: false,
      })
        .bindTooltip(labelNode(`From: ${from.name}`), { permanent: true, direction: "top", offset: [0, -8], className: "map-label-you" })
        .addTo(layer);
      pts.push([from.lat, from.lon]);
    }
    if (to) {
      L.circleMarker([to.lat, to.lon], {
        radius: 9, weight: 3, color: "#ffffff", fillColor: "#13213c", fillOpacity: 1, interactive: false,
      })
        .bindTooltip(labelNode(`To: ${to.name}`), { permanent: true, direction: "top", offset: [0, -8], className: "map-label-dest" })
        .addTo(layer);
      pts.push([to.lat, to.lon]);
    }
    // Stops on the way that are not this part's start or end: small numbered pins.
    const same = (a, b) => a && b && a.lat === b.lat && a.lon === b.lon;
    stops.forEach((st, i) => {
      if (same(st, from) || same(st, to)) return;
      L.marker([st.lat, st.lon], {
        interactive: false,
        keyboard: false,
        icon: L.divIcon({ className: "stop-pin-wrap", html: `<span class="stop-pin">${i + 1}</span>`, iconSize: [24, 24], iconAnchor: [12, 12] }),
      })
        .bindTooltip(labelNode(`Stop ${i + 1}: ${st.name}`), { direction: "top", offset: [0, -10] })
        .addTo(layer);
      if (from && to) pts.push([st.lat, st.lon]);
    });
    if (pts.length >= 2) fit(map, L.latLngBounds(pts), { ...FIT_PAD, maxZoom: 15 });
    else if (pts.length === 1) {
      fitRef.current = null;
      map.setView(pts[0], Math.max(map.getZoom(), 14));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [from, to, stops.map((st) => `${st.lat},${st.lon}`).join(";")]);

  // Draw the selected option. Order: covered glow, then casings, then lines, so the glow sits underneath.
  useEffect(() => {
    const map = mapRef.current;
    const layer = routeLayer.current;
    if (!map || !layer) return;
    layer.clearLayers();
    if (!option) return;
    const glow = [];
    const casings = [];
    const lines = [];
    const pts = [];
    const ok = (p) => Array.isArray(p) && p.length > 1;
    for (const leg of option.legs ?? []) {
      if (leg.mode === "walk") {
        for (const cp of leg.covered_paths ?? []) {
          if (ok(cp)) glow.push(L.polyline(cp, { color: "#2bb3a0", weight: 14, opacity: 0.55, lineCap: "round", interactive: false }));
        }
        if (ok(leg.path)) {
          lines.push(L.polyline(leg.path, { color: "#1d4ed8", weight: 5, dashArray: "1 9", lineCap: "round", interactive: false }));
          pts.push(...leg.path);
        }
      } else if (leg.mode === "ehail") {
        if (ok(leg.path)) {
          casings.push(L.polyline(leg.path, { color: "#ffffff", weight: 9, interactive: false }));
          lines.push(L.polyline(leg.path, { color: "#13213c", weight: 5, interactive: false }));
          pts.push(...leg.path);
        }
      } else if (leg.mode === "bus") {
        for (const seg of leg.segments ?? []) {
          if (!ok(seg.path)) continue;
          casings.push(L.polyline(seg.path, { color: "#ffffff", weight: 9, interactive: false }));
          lines.push(L.polyline(seg.path, { color: hexColor(seg.color), weight: 5, dashArray: "10 6", interactive: false }));
          pts.push(...seg.path);
        }
      } else if (leg.mode === "train") {
        for (const seg of leg.segments ?? []) {
          if (!ok(seg.path)) continue;
          const dark = isPutrajaya(seg.color, seg.line);
          casings.push(L.polyline(seg.path, { color: dark ? "#13213c" : "#ffffff", weight: dark ? 11 : 10, interactive: false }));
          lines.push(L.polyline(seg.path, { color: hexColor(seg.color), weight: 6, interactive: false }));
          pts.push(...seg.path);
        }
      }
    }
    [...glow, ...casings, ...lines].forEach((l) => l.addTo(layer));
    if (pts.length > 1) fit(map, L.latLngBounds(pts), { ...FIT_PAD, maxZoom: 16 });
  }, [option]);

  return <div ref={elRef} className="live-map map-region" id="map" role="region" aria-label="Map" />;
}
