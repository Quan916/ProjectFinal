"use strict";

const API_BASE = new URLSearchParams(location.search).get("api")
  || (location.protocol === "file:" ? "http://localhost:8000" : "");

const $ = (id) => document.getElementById(id);
const fmtM = (v, d = 2) => (v / 1e6).toLocaleString("vi-VN", { minimumFractionDigits: d, maximumFractionDigits: d });
const fmtN = (v) => Math.round(v).toLocaleString("vi-VN");

async function api(path, opts) {
  const res = await fetch(API_BASE + path, opts);
  let data = null;
  try { data = await res.json(); } catch (_) { /* không phải JSON */ }
  if (!res.ok) {
    let msg = data && data.detail;
    if (Array.isArray(msg)) msg = msg.map((e) => `${(e.loc || []).slice(-1)[0]}: ${e.msg}`).join("; ");
    throw new Error(msg || `Lỗi ${res.status}`);
  }
  return data;
}

// ------------------------------------------------------------------ bản đồ
let map = null, markersLayer = null, markerMap = new Map();

function initMap() {
  if (typeof L === "undefined") {
    $("map").style.display = "none";
    const n = $("map-note"); n.hidden = false;
    n.textContent = "Không tải được thư viện bản đồ (cần Internet). Bạn vẫn có thể tìm kiếm bình thường.";
    return;
  }
  map = L.map("map").setView([10.7725, 106.6980], 11);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: "&copy; OpenStreetMap contributors",
  }).addTo(map);
  markersLayer = L.layerGroup().addTo(map);
}

function tierColor(p, q1, q2) { return p <= q1 ? "#2e9e6b" : p <= q2 ? "#e0a100" : "#d6453d"; }

function popupNode(it) {
  const box = document.createElement("div");
  const areaTxt = it.area_m2 > 0 ? `${it.area_m2} m²` : "Chưa rõ m²";
  const b = document.createElement("b"); b.textContent = `${fmtM(it.price_vnd)} triệu · ${areaTxt}`;
  box.append(b, document.createElement("br"));
  box.append(document.createTextNode(it.address || it.title || ""));
  if (it.url && /^https?:\/\//.test(it.url)) {
    box.append(document.createElement("br"));
    const a = document.createElement("a"); a.href = it.url; a.target = "_blank"; a.rel = "noopener noreferrer";
    a.textContent = "Xem tin"; box.append(a);
  }
  return box;
}

function renderMapResults(items) {
  if (!map || !markersLayer) return;
  markersLayer.clearLayers();
  markerMap.clear();
  if (!items.length) return;
  const prices = items.map((i) => i.price_vnd).sort((a, b) => a - b);
  const q1 = prices[Math.floor(prices.length / 3)], q2 = prices[Math.floor((prices.length * 2) / 3)];
  const bounds = [];
  items.forEach((it, idx) => {
    if (it.lat == null || it.lng == null) return;
    const m = L.circleMarker([it.lat, it.lng], {
      radius: 6, weight: 1.5, color: "#fff",
      fillColor: tierColor(it.price_vnd, q1, q2), fillOpacity: .9,
    }).bindPopup(popupNode(it)).addTo(markersLayer);
    markerMap.set(idx, m);
    bounds.push([it.lat, it.lng]);
  });
  if (bounds.length) map.fitBounds(bounds, { padding: [30, 30], maxZoom: 14 });
}

// ------------------------------------------------------------------ kết quả tìm kiếm
function renderResults(res) {
  const list = $("results-list");
  list.replaceChildren();
  const items = res.items || [];
  $("results-count").textContent = `Tìm thấy ${res.total ?? items.length} phòng phù hợp`
    + (res.total > items.length ? ` (hiển thị ${items.length} phòng đầu)` : "");

  if (!items.length) {
    const p = document.createElement("p");
    p.className = "muted";
    p.textContent = "Không có phòng nào khớp điều kiện lọc. Hãy thử nới rộng mức giá, diện tích hoặc bán kính.";
    list.append(p);
    renderMapResults([]);
    return;
  }

  items.forEach((it, idx) => {
    const card = document.createElement("article");
    card.className = "room-card";

    const head = document.createElement("div"); head.className = "room-head";
    const title = document.createElement("h3"); title.className = "room-title";
    title.textContent = it.title || "Phòng trọ";
    const price = document.createElement("span"); price.className = "room-price";
    price.textContent = `${fmtM(it.price_vnd)} tr`;
    head.append(title, price);

    const meta = document.createElement("p"); meta.className = "room-meta";
    const areaTxt = it.area_m2 > 0 ? `${it.area_m2} m²` : "Chưa rõ diện tích";
    const ppm2Txt = it.area_m2 > 0 ? ` · ${fmtN((it.price_per_m2 || (it.price_vnd / it.area_m2)) / 1000)}k/m²` : "";
    const distTxt = it.distance_km != null ? ` · Cách ${it.distance_km} km` : "";
    meta.textContent = `${it.district || "Không rõ"} · ${areaTxt}${ppm2Txt}${distTxt}`;

    const addr = document.createElement("p"); addr.className = "room-addr";
    addr.textContent = it.address || "";

    const tags = document.createElement("div"); tags.className = "room-tags";
    if (it.match_pct != null && it.match_pct < 100) {
      const m = document.createElement("span");
      m.className = "tag " + (it.match_pct >= 80 ? "good" : "high");
      m.textContent = `Phù hợp ${it.match_pct}%`;
      tags.append(m);
    } else if (it.match_pct === 100) {
      const m = document.createElement("span");
      m.className = "tag good";
      m.textContent = "Khớp 100%";
      tags.append(m);
    }

    const actions = document.createElement("div"); actions.className = "room-actions";
    if (it.lat != null && it.lng != null && map) {
      const mapBtn = document.createElement("button");
      mapBtn.type = "button"; mapBtn.className = "link-btn";
      mapBtn.textContent = "Xem trên bản đồ";
      mapBtn.addEventListener("click", () => {
        map.setView([it.lat, it.lng], 15);
        const mk = markerMap.get(idx);
        if (mk) mk.openPopup();
        $("map").scrollIntoView({ behavior: "smooth", block: "center" });
      });
      actions.append(mapBtn);
    }
    if (it.url && /^https?:\/\//.test(it.url)) {
      const a = document.createElement("a");
      a.href = it.url; a.target = "_blank"; a.rel = "noopener noreferrer";
      a.textContent = "Xem tin gốc";
      actions.append(a);
    }

    card.append(head, meta, addr);
    if (tags.childNodes.length) card.append(tags);
    if (actions.childNodes.length) card.append(actions);
    list.append(card);
  });

  renderMapResults(items);
}

// ------------------------------------------------------------------ thống kê
function renderStats(s) {
  const bars = $("bars"); bars.replaceChildren();
  if (!s.n) { $("stats-sum").textContent = "Chưa có dữ liệu (data/phongtro_clean.csv)."; return; }
  $("stats-sum").textContent = `${s.n} phòng · giá trung bình ${fmtM(s.mean_price)} triệu · diện tích trung bình ${s.mean_area.toFixed(0)} m²`;
  const max = Math.max(...s.districts.map((d) => d.mean_price));
  s.districts.slice(0, 12).forEach((d) => {
    const row = document.createElement("div"); row.className = "bar";
    const name = document.createElement("span"); name.textContent = d.district;
    const track = document.createElement("div"); track.className = "track";
    const fill = document.createElement("div"); fill.className = "fill"; fill.style.width = `${(d.mean_price / max) * 100}%`;
    track.append(fill);
    const val = document.createElement("span"); val.className = "val"; val.textContent = `${fmtM(d.mean_price)} tr (${d.count})`;
    row.append(name, track, val); bars.append(row);
  });
}

function fillSelect(sel, values) {
  values.forEach((v) => { const o = document.createElement("option"); o.value = v; o.textContent = v; sel.append(o); });
}

// ------------------------------------------------------------------ tìm kiếm
function buildSearchParams() {
  const p = new URLSearchParams();
  const q = $("q").value.trim();
  const district = $("district").value;
  const minP = parseFloat($("min_price").value);
  const maxP = parseFloat($("max_price").value);
  const minA = parseFloat($("min_area").value);
  const sort = $("sort").value;

  if (q) p.set("q", q);
  if (district) p.set("district", district);
  if (isFinite(minP) && minP > 0) p.set("min_price", String(minP * 1e6));
  if (isFinite(maxP) && maxP > 0) p.set("max_price", String(maxP * 1e6));
  if (isFinite(minA) && minA > 0) p.set("min_area", String(minA));
  if ($("dieu_hoa").checked) p.set("has_dieu_hoa", "true");
  if ($("may_giat").checked) p.set("has_may_giat", "true");
  if ($("noi_that").checked) p.set("has_noi_that", "true");
  if ($("cho_xe").checked) p.set("has_cho_xe", "true");
  p.set("sort", sort);
  return p;
}

async function runSearch(ev) {
  if (ev) ev.preventDefault();
  const err = $("error"); err.hidden = true;
  const btn = $("btn"); btn.disabled = true; btn.textContent = "Đang tìm…";
  try {
    const res = await api("/api/search?" + buildSearchParams().toString());
    renderResults(res);
  } catch (e) {
    err.textContent = e.message; err.hidden = false;
  } finally {
    btn.disabled = false; btn.textContent = "Tìm phòng trọ";
  }
}

function resetFilters() {
  $("form").reset();
  runSearch();
}

// ------------------------------------------------------------------ khởi động
async function init() {
  initMap();
  $("form").addEventListener("submit", runSearch);
  $("reset-btn").addEventListener("click", resetFilters);

  const badge = $("status");
  try {
    const h = await api("/api/health");
    badge.textContent = h.model_loaded ? `Sẵn sàng (${h.n_listings} phòng)` : "Chưa có mô hình";
    badge.className = "badge " + (h.model_loaded ? "badge-ok" : "badge-bad");
  } catch (_) {
    badge.textContent = "Không kết nối được API"; badge.className = "badge badge-bad";
    const e = $("error"); e.textContent = "Hãy chạy backend: uvicorn app:app --port 8000 (trong thư mục backend/)."; e.hidden = false;
    return;
  }
  const [meta, stats] = await Promise.all([api("/api/meta"), api("/api/stats")]);
  fillSelect($("district"), meta.districts);
  renderStats(stats);
  await runSearch();
}
init();
