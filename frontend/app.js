"use strict";

const API_BASE = new URLSearchParams(location.search).get("api")
  || (location.protocol === "file:" ? "http://localhost:8000" : "");

const $ = (id) => document.getElementById(id);
const fmtM = (v, d = 2) => (v / 1e6).toLocaleString("vi-VN", { minimumFractionDigits: d, maximumFractionDigits: d });
const fmtN = (v) => Math.round(v).toLocaleString("vi-VN");

async function api(path, opts) {
  const res = await fetch(API_BASE + path, opts);
  let data = null;
  try { data = await res.json(); } catch (_) {  }
  if (!res.ok) {
    let msg = data && data.detail;
    if (Array.isArray(msg)) msg = msg.map((e) => `${(e.loc || []).slice(-1)[0]}: ${e.msg}`).join("; ");
    throw new Error(msg || `Lỗi ${res.status}`);
  }
  return data;
}

let map = null, markersLayer = null, markerMap = new Map();
const chartInstances = {};
let analyticsLoaded = false;

function switchTab(tabName, { skipAutoLoad = false } = {}) {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    const active = btn.dataset.tab === tabName;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    const active = panel.id === `panel-${tabName}`;
    panel.hidden = !active;
    panel.classList.toggle("active", active);
  });
  if (tabName === "search" && map) {
    setTimeout(() => map.invalidateSize(), 50);
  }
  if (tabName === "analytics" && !analyticsLoaded && !skipAutoLoad) {
    loadAnalytics($("analytics-district") ? $("analytics-district").value : "");
  }
}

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

function dnnDiffInfo(actualVnd, predVnd) {
  const diffPct = ((actualVnd - predVnd) / predVnd) * 100;
  if (diffPct <= -5) {
    return { cls: "good", text: `Rẻ hơn DNN ${Math.abs(diffPct).toFixed(1)}%` };
  }
  if (diffPct >= 5) {
    return { cls: "high", text: `Cao hơn DNN ${diffPct.toFixed(1)}%` };
  }
  const sign = diffPct >= 0 ? "+" : "";
  return { cls: "good", text: `Sát giá DNN (${sign}${diffPct.toFixed(1)}%)` };
}

function popupNode(it) {
  const box = document.createElement("div");
  const areaTxt = it.area_m2 > 0 ? `${it.area_m2} m²` : "Chưa rõ m²";
  const b = document.createElement("b"); b.textContent = `${fmtM(it.price_vnd)} triệu · ${areaTxt}`;
  box.append(b, document.createElement("br"));
  if (it.predicted_price_vnd > 0 && it.price_vnd > 0) {
    const info = dnnDiffInfo(it.price_vnd, it.predicted_price_vnd);
    const dnnLine = document.createElement("span");
    dnnLine.textContent = `DNN dự đoán: ${fmtM(it.predicted_price_vnd)} tr (${info.text})`;
    box.append(dnnLine, document.createElement("br"));
  }
  box.append(document.createTextNode(it.address || it.title || ""));
  if (it.url && /^https?:\/\//i.test(it.url)) {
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
    if (it.predicted_price_vnd > 0 && it.price_vnd > 0) {
      const predTag = document.createElement("span");
      predTag.className = "tag";
      predTag.textContent = `DNN dự đoán: ${fmtM(it.predicted_price_vnd)} tr`;
      const info = dnnDiffInfo(it.price_vnd, it.predicted_price_vnd);
      const cmpTag = document.createElement("span");
      cmpTag.className = `tag ${info.cls}`;
      cmpTag.textContent = info.text;
      tags.append(predTag, cmpTag);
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
    if (it.url && /^https?:\/\//i.test(it.url)) {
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

function chartColors() {
  const cs = getComputedStyle(document.documentElement);
  return {
    text: cs.getPropertyValue("--text").trim() || "#1c2330",
    muted: cs.getPropertyValue("--muted").trim() || "#657084",
    line: cs.getPropertyValue("--line").trim() || "#e3e7ee",
    brand: cs.getPropertyValue("--brand").trim() || "#1f6feb",
    ok: cs.getPropertyValue("--ok").trim() || "#1a7f4b",
    warn: cs.getPropertyValue("--warn").trim() || "#b26a00",
  };
}

function makeChart(canvasId, config) {
  if (typeof Chart === "undefined") return;
  if (chartInstances[canvasId]) chartInstances[canvasId].destroy();
  const el = $(canvasId);
  if (!el) return;
  chartInstances[canvasId] = new Chart(el, config);
}

function renderAnalytics(a) {
  if (!a || !a.n) {
    $("kpi-n").textContent = "0";
    $("kpi-mean-price").textContent = "—";
    $("kpi-median-price").textContent = "—";
    $("kpi-mean-area").textContent = "—";
    $("kpi-mean-ppm2").textContent = "—";
    $("kpi-districts").textContent = "0";
    $("stats-sum").textContent = "Không có dữ liệu phù hợp với bộ lọc hiện tại.";
    $("district-table-body").replaceChildren();
    $("kmeans-meta").textContent = "Không đủ dữ liệu";
    $("kmeans-table-body").replaceChildren();
    Object.keys(chartInstances).forEach((id) => {
      if (chartInstances[id]) {
        chartInstances[id].destroy();
        delete chartInstances[id];
      }
    });
    return;
  }

  $("kpi-n").textContent = fmtN(a.n);
  $("kpi-mean-price").textContent = `${fmtM(a.mean_price)} tr`;
  $("kpi-median-price").textContent = `${fmtM(a.median_price)} tr`;
  $("kpi-mean-area").textContent = `${a.mean_area.toFixed(1)} m²`;
  $("kpi-mean-ppm2").textContent = `${fmtN(a.mean_ppm2 / 1000)}k`;
  $("kpi-districts").textContent = fmtN((a.districts || []).length);
  $("stats-sum").textContent = `${fmtN(a.n)} phòng · giá trung bình ${fmtM(a.mean_price)} triệu · trung vị ${fmtM(a.median_price)} triệu`;

  const tbody = $("district-table-body");
  tbody.replaceChildren();
  (a.districts || []).forEach((d) => {
    const tr = document.createElement("tr");
    const tdName = document.createElement("td"); tdName.textContent = d.district;
    const tdCnt = document.createElement("td"); tdCnt.textContent = fmtN(d.count);
    const tdMean = document.createElement("td"); tdMean.textContent = fmtM(d.mean_price);
    const tdMed = document.createElement("td"); tdMed.textContent = fmtM(d.median_price);
    const tdPpm2 = document.createElement("td"); tdPpm2.textContent = fmtN(d.mean_ppm2 / 1000);
    tr.append(tdName, tdCnt, tdMean, tdMed, tdPpm2);
    tbody.append(tr);
  });

  if (typeof Chart === "undefined") {
    const n = $("chart-note"); n.hidden = false;
    n.textContent = "Không tải được thư viện biểu đồ Chart.js (cần Internet). Bảng thống kê bên dưới vẫn hiển thị đầy đủ.";
    return;
  }

  const c = chartColors();
  const baseScales = {
    x: { ticks: { color: c.muted }, grid: { color: c.line } },
    y: { ticks: { color: c.muted }, grid: { color: c.line } },
  };
  const top12 = (a.districts || []).slice(0, 12);

  makeChart("chart-district-price", {
    type: "bar",
    data: {
      labels: top12.map((d) => d.district),
      datasets: [
        { label: "Giá TB (tr)", data: top12.map((d) => +(d.mean_price / 1e6).toFixed(2)), backgroundColor: c.brand, borderRadius: 5 },
        { label: "Trung vị (tr)", data: top12.map((d) => +(d.median_price / 1e6).toFixed(2)), backgroundColor: c.ok, borderRadius: 5 },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: c.text } } },
      scales: baseScales,
    },
  });

  makeChart("chart-district-count", {
    type: "bar",
    data: {
      labels: top12.map((d) => d.district),
      datasets: [{ label: "Số lượng phòng", data: top12.map((d) => d.count), backgroundColor: c.warn, borderRadius: 5 }],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: baseScales,
    },
  });

  makeChart("chart-price-dist", {
    type: "bar",
    data: {
      labels: (a.price_bins || []).map((b) => b.label),
      datasets: [{ label: "Số phòng", data: (a.price_bins || []).map((b) => b.count), backgroundColor: c.brand, borderRadius: 6 }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: baseScales,
    },
  });

  makeChart("chart-area-dist", {
    type: "bar",
    data: {
      labels: (a.area_bins || []).map((b) => b.label),
      datasets: [{ label: "Số phòng", data: (a.area_bins || []).map((b) => b.count), backgroundColor: c.ok, borderRadius: 6 }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: baseScales,
    },
  });

  makeChart("chart-scatter", {
    type: "scatter",
    data: {
      datasets: [{
        label: "Phòng trọ",
        data: (a.scatter || []).map((p) => ({ x: p.area_m2, y: p.price_m, district: p.district })),
        backgroundColor: "rgba(31, 111, 235, 0.55)",
        pointRadius: 4,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (ctx) => {
              const raw = ctx.raw;
              return `${raw.district ? raw.district + ": " : ""}${raw.x} m² – ${raw.y} tr`;
            },
          },
        },
      },
      scales: {
        x: { title: { display: true, text: "Diện tích (m²)", color: c.muted }, ticks: { color: c.muted }, grid: { color: c.line } },
        y: { title: { display: true, text: "Giá thuê (triệu)", color: c.muted }, ticks: { color: c.muted }, grid: { color: c.line } },
      },
    },
  });

  const ams = a.amenities || [];
  makeChart("chart-amenities", {
    type: "bar",
    data: {
      labels: ams.map((x) => `${x.label} (${x.pct}%)`),
      datasets: [
        { label: "Có tiện ích (tr)", data: ams.map((x) => x.avg_price_with ? +(x.avg_price_with / 1e6).toFixed(2) : 0), backgroundColor: c.brand, borderRadius: 5 },
        { label: "Không có (tr)", data: ams.map((x) => x.avg_price_without ? +(x.avg_price_without / 1e6).toFixed(2) : 0), backgroundColor: c.muted, borderRadius: 5 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: c.text } } },
      scales: baseScales,
    },
  });

  renderKmeans(a.kmeans, c);
}

function renderKmeans(km, c) {
  const tbody = $("kmeans-table-body");
  tbody.replaceChildren();
  if (!km || !km.clusters || !km.clusters.length) {
    $("kmeans-meta").textContent = "Cần tối thiểu 3 phòng hợp lệ";
    if (chartInstances["chart-kmeans"]) {
      chartInstances["chart-kmeans"].destroy();
      delete chartInstances["chart-kmeans"];
    }
    return;
  }

  const silTxt = km.silhouette != null ? ` · Silhouette = ${km.silhouette}` : "";
  $("kmeans-meta").textContent = `${fmtN(km.n)} phòng hợp lệ${silTxt}`;

  const palette = ["#1f6feb", "#e67700", "#1a7f4b"];
  const bgPalette = ["rgba(31, 111, 235, 0.65)", "rgba(230, 119, 0, 0.65)", "rgba(26, 127, 75, 0.65)"];

  km.clusters.forEach((cl, idx) => {
    const tr = document.createElement("tr");
    const tdId = document.createElement("td");
    const dot = document.createElement("span");
    dot.style.cssText = `display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;background:${palette[cl.cluster % palette.length]}`;
    tdId.append(dot, document.createTextNode(`Cụm ${cl.cluster}`));
    const tdLbl = document.createElement("td"); tdLbl.textContent = cl.label || "";
    const tdCnt = document.createElement("td"); tdCnt.textContent = fmtN(cl.count);
    const tdPrice = document.createElement("td"); tdPrice.textContent = cl.median_price_m.toFixed(1);
    const tdArea = document.createElement("td"); tdArea.textContent = cl.median_area.toFixed(1);
    const tdPpm2 = document.createElement("td"); tdPpm2.textContent = cl.median_ppm2_k.toFixed(1);
    tr.append(tdId, tdLbl, tdCnt, tdPrice, tdArea, tdPpm2);
    tbody.append(tr);
  });

  const pts = km.points || [];
  const datasets = km.clusters.map((cl) => ({
    label: `Cụm ${cl.cluster} (${cl.count})`,
    data: pts.filter((p) => p.cluster === cl.cluster),
    backgroundColor: bgPalette[cl.cluster % bgPalette.length],
    pointRadius: 4,
  }));

  makeChart("chart-kmeans", {
    type: "scatter",
    data: { datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { labels: { color: c.text } },
        tooltip: {
          callbacks: {
            label: (ctx) => {
              const raw = ctx.raw;
              return `${ctx.dataset.label} · ${raw.district ? raw.district + ": " : ""}${raw.x} m² – ${raw.y} tr`;
            },
          },
        },
      },
      scales: {
        x: { title: { display: true, text: "Diện tích (m²)", color: c.muted }, ticks: { color: c.muted }, grid: { color: c.line } },
        y: { title: { display: true, text: "Giá thuê (triệu/tháng)", color: c.muted }, ticks: { color: c.muted }, grid: { color: c.line } },
      },
    },
  });
}

let cachedMeta = null;

async function loadAnalytics(district = "") {
  const qs = district ? `?district=${encodeURIComponent(district)}` : "";
  $("analytics-scope").textContent = district
    ? `Đang phân tích riêng: ${district}`
    : "Đang hiển thị toàn bộ khu vực";
  try {
    const analytics = await api(`/api/analytics${qs}`);
    analyticsLoaded = true;
    renderAnalytics(analytics);
  } catch (e) {
    $("stats-sum").textContent = `Không tải được dữ liệu phân tích: ${e.message}`;
  }
}

function fillSelect(sel, values) {
  while (sel.options.length > 1) sel.remove(1);
  values.forEach((v) => { const o = document.createElement("option"); o.value = v; o.textContent = v; sel.append(o); });
}

function syncPriceBounds() {
  const minEl = $("min_price");
  const maxEl = $("max_price");
  if (!minEl || !maxEl) return;
  minEl.max = maxEl.value !== "" ? maxEl.value : "";
  maxEl.min = minEl.value !== "" ? minEl.value : "0";
}

function validateNumericInputs() {
  const minEl = $("min_price");
  const maxEl = $("max_price");
  const areaEl = $("min_area");
  const err = $("error");

  [minEl, maxEl, areaEl].forEach((el) => el && el.removeAttribute("aria-invalid"));

  const minRaw = minEl.value.trim();
  const maxRaw = maxEl.value.trim();
  const areaRaw = areaEl.value.trim();

  const minP = minRaw === "" ? null : parseFloat(minRaw);
  const maxP = maxRaw === "" ? null : parseFloat(maxRaw);
  const minA = areaRaw === "" ? null : parseFloat(areaRaw);

  const msgs = [];
  if (minP !== null && (!isFinite(minP) || minP < 0)) {
    minEl.setAttribute("aria-invalid", "true");
    msgs.push("Giá tối thiểu không được âm.");
  }
  if (maxP !== null && (!isFinite(maxP) || maxP < 0)) {
    maxEl.setAttribute("aria-invalid", "true");
    msgs.push("Giá tối đa không được âm.");
  }
  if (minP !== null && maxP !== null && isFinite(minP) && isFinite(maxP) && minP > maxP) {
    minEl.setAttribute("aria-invalid", "true");
    maxEl.setAttribute("aria-invalid", "true");
    msgs.push("Giá tối thiểu phải nhỏ hơn hoặc bằng giá tối đa.");
  }
  if (minA !== null && (!isFinite(minA) || minA <= 0)) {
    areaEl.setAttribute("aria-invalid", "true");
    msgs.push("Diện tích tối thiểu phải luôn dương (> 0).");
  }

  if (msgs.length) {
    err.textContent = msgs.join(" ");
    err.hidden = false;
    return false;
  }
  err.hidden = true;
  return true;
}

function setupNumericInputGuards() {
  const minEl = $("min_price");
  const maxEl = $("max_price");
  const areaEl = $("min_area");

  const blockInvalidKeys = (ev) => {
    if (["-", "+", "e", "E"].includes(ev.key)) ev.preventDefault();
  };

  [minEl, maxEl, areaEl].forEach((el) => {
    el.addEventListener("keydown", blockInvalidKeys);
  });

  minEl.addEventListener("input", () => {
    if (minEl.value !== "" && parseFloat(minEl.value) < 0) minEl.value = "0";
    syncPriceBounds();
    validateNumericInputs();
  });

  maxEl.addEventListener("input", () => {
    if (maxEl.value !== "" && parseFloat(maxEl.value) < 0) maxEl.value = "0";
    syncPriceBounds();
    validateNumericInputs();
  });

  areaEl.addEventListener("input", () => {
    if (areaEl.value.includes("-")) areaEl.value = areaEl.value.replace(/-/g, "");
    if (areaEl.value !== "" && parseFloat(areaEl.value) < 0) areaEl.value = "";
    validateNumericInputs();
  });

  minEl.addEventListener("change", () => {
    const minV = parseFloat(minEl.value);
    const maxV = parseFloat(maxEl.value);
    if (isFinite(minV) && minV < 0) minEl.value = "0";
    if (isFinite(minV) && isFinite(maxV) && minV > maxV) minEl.value = maxEl.value;
    syncPriceBounds();
    validateNumericInputs();
  });

  maxEl.addEventListener("change", () => {
    const minV = parseFloat(minEl.value);
    const maxV = parseFloat(maxEl.value);
    if (isFinite(maxV) && maxV < 0) maxEl.value = "0";
    if (isFinite(minV) && isFinite(maxV) && maxV < minV) maxEl.value = minEl.value;
    syncPriceBounds();
    validateNumericInputs();
  });

  areaEl.addEventListener("change", () => {
    if (areaEl.value.trim() !== "") {
      const a = parseFloat(areaEl.value);
      if (!isFinite(a) || a <= 0) areaEl.value = "1";
    }
    validateNumericInputs();
  });
}

function buildFilterParams() {
  const p = new URLSearchParams();
  const q = $("q").value.trim();
  const district = $("district").value;
  const minP = parseFloat($("min_price").value);
  const maxP = parseFloat($("max_price").value);
  const minA = parseFloat($("min_area").value);

  if (q) p.set("q", q);
  if (district) p.set("district", district);
  if (isFinite(minP) && minP > 0) p.set("min_price", String(minP * 1e6));
  if (isFinite(maxP) && maxP > 0) p.set("max_price", String(maxP * 1e6));
  if (isFinite(minA) && minA > 0) p.set("min_area", String(minA));
  if ($("dieu_hoa").checked) p.set("has_dieu_hoa", "true");
  if ($("may_giat").checked) p.set("has_may_giat", "true");
  if ($("noi_that").checked) p.set("has_noi_that", "true");
  if ($("cho_xe").checked) p.set("has_cho_xe", "true");
  return p;
}

function buildSearchParams() {
  const p = buildFilterParams();
  p.set("sort", $("sort").value);
  return p;
}

async function runSearch(ev) {
  if (ev) ev.preventDefault();
  if (!validateNumericInputs()) return;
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
  syncPriceBounds();
  validateNumericInputs();
  runSearch();
}

async function refreshData() {
  const btn = $("refresh-btn");
  const badge = $("status");
  const err = $("error");
  if (err) err.hidden = true;
  btn.disabled = true;
  btn.textContent = "Đang cập nhật…";
  badge.textContent = "Đang lấy dữ liệu từ LeaseMap…";
  badge.className = "badge badge-wait";

  try {
    const res = await api("/api/refresh", { method: "POST" });
    const meta = await api("/api/meta");
    cachedMeta = meta;
    const prevD = $("district").value, prevAD = $("analytics-district").value;
    fillSelect($("district"), meta.districts);
    fillSelect($("analytics-district"), meta.districts);
    $("district").value = prevD;
    $("analytics-district").value = prevAD;

    badge.textContent = `Đã cập nhật (${fmtN(res.n_listings)} phòng)`;
    badge.className = "badge badge-ok";

    await runSearch();
    if (analyticsLoaded) {
      await loadAnalytics($("analytics-district").value);
    }
  } catch (e) {
    badge.textContent = "Cập nhật thất bại";
    badge.title = e.message;
    badge.className = "badge badge-bad";
    if (err) {
      err.textContent = e.message;
      err.hidden = false;
    }
  } finally {
    btn.disabled = false;
    btn.textContent = "Cập nhật dữ liệu";
  }
}

async function init() {
  initMap();
  setupNumericInputGuards();
  $("form").addEventListener("submit", runSearch);
  $("analytics-district").addEventListener("change", (e) => loadAnalytics(e.target.value));
  $("reset-btn").addEventListener("click", resetFilters);
  $("refresh-btn").addEventListener("click", refreshData);
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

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
  const meta = await api("/api/meta");
  cachedMeta = meta;
  fillSelect($("district"), meta.districts);
  fillSelect($("analytics-district"), meta.districts);
  await runSearch();
}
init();
