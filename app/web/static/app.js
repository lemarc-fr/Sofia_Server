// Version web de l'app Sofia : onglets Graphique et Alertes, détail d'une alerte.
// Mêmes données, calculs et textes que les apps Android et iOS.

import * as api from "./api.js";
import { TimeChart, lowerBound } from "./chart.js";
import { Gauge } from "./gauge.js";
import { initPwa } from "./pwa.js";
import { LANG, alertDate, clock, dayMonth, dayMonthShort, int, isSameLocalDay, percent1, t, tPlural } from "./i18n.js";
import { computeUnitStatuses, effectiveAvailableMw, groupOutageProfile, groupRemits, startsIn, unitNumber } from "./remit.js";

const GRAPH_REFRESH_MS = 60_000;
const REMIT_REFRESH_MS = 120_000;
const HOUR = 3_600_000;
const DAY = 24 * HOUR;

const DATASETS = {
    b1610: { labelKey: "dataset_b1610", color: "#FF9800", unit: "MW", allowNegative: true },
    pn: { labelKey: "dataset_pn", color: "#1E88E5", unit: "MW", allowNegative: false },
    weather: { labelKey: "dataset_weather", color: "#4CAF50", unit: "km/h", allowNegative: false },
};
const SELECTOR_ORDER = ["b1610", "pn", "weather"];
const DRAW_ORDER = ["pn", "b1610", "weather"];

const TIME_WINDOWS = [
    { key: "time_window_6h", ms: 6 * HOUR },
    { key: "time_window_24h", ms: 24 * HOUR },
    { key: "time_window_48h", ms: 48 * HOUR },
    { key: "time_window_7d", ms: 7 * DAY },
    { key: "time_window_1m", ms: 30 * DAY },
    { key: "time_window_3m", ms: 90 * DAY },
    { key: "time_window_all", ms: null },
];

const COLORS = {
    planned: "#F2A900",
    availableGreen: "#1D9E75",
    unavailableRed: "#D85A30",
    good: "#4CAF50",
    warn: "#FFB300",
    bad: "#EF5350",
};

const ICON_CLOSE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>';
const ICON_CHECK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm-2 15-5-5 1.41-1.41L10 14.17l7.59-7.59L19 8l-9 9z"/></svg>';

const state = {
    graph: {
        loading: true,
        refreshing: false,
        error: false,
        window: TIME_WINDOWS[TIME_WINDOWS.length - 1],
        datasets: new Set(["pn"]),
        pn: null,
        b1610: null,
        weather: null,
        uou: [],
        gb: null,
        lastFetch: 0,
    },
    remit: { loading: true, refreshing: false, error: false, notices: [], lastFetch: 0 },
    route: { tab: "graph", alertKey: null },
};

const $ = (id) => document.getElementById(id);
const esc = (value) =>
    String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

// ── Textes statiques ─────────────────────────────────────────────────────────

function localizeStatic() {
    document.documentElement.lang = LANG;
    document.title = t("app_name");
    document.querySelector('meta[name="description"]').content = t("description");
    for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
    for (const el of document.querySelectorAll("[data-i18n-label]")) {
        el.setAttribute("aria-label", t(el.dataset.i18nLabel));
        el.title = t(el.dataset.i18nLabel);
    }
    for (const el of document.querySelectorAll("[data-footer]")) {
        el.innerHTML = `${esc(t("footer_disclaimer"))}<br>${esc(t("footer_sources"))} · <a href="/docs">${esc(t("footer_api"))}</a>`;
    }
}

function errorBanner(slot, messageKey, onDismiss) {
    if (!messageKey) {
        slot.replaceChildren();
        return;
    }
    slot.innerHTML = `<div class="error-banner" role="alert"><span>${esc(t(messageKey))}</span>
        <button class="icon-button" type="button" aria-label="${esc(t("dismiss_error"))}" title="${esc(t("dismiss_error"))}">${ICON_CLOSE}</button></div>`;
    slot.querySelector("button").addEventListener("click", onDismiss);
}

function updateRefreshIndicator() {
    const section = state.route.tab === "graph" && !state.route.alertKey ? state.graph : state.remit;
    $("refresh-indicator").hidden = !section.refreshing;
    for (const button of document.querySelectorAll('[data-action="refresh"]')) {
        const view = button.closest(".view");
        const busy = view.id === "view-graph" ? state.graph.refreshing || state.graph.loading : state.remit.refreshing || state.remit.loading;
        button.classList.toggle("is-busy", busy);
        button.disabled = busy;
    }
}

// ── Onglet Graphique ─────────────────────────────────────────────────────────

const gauge = new Gauge($("gauge"), (value, progress) => {
    $("gauge-value").textContent = t("mw_value", int(value));
    $("gauge-capacity").textContent = t("gauge_capacity", int(progress * 100), api.SOFIA_MAX_CAPACITY_MW);
});
const chart = new TimeChart($("chart"));
chart.setWindow(state.graph.window.ms, false);

function seriesPoints(key) {
    const points = state.graph[key];
    if (!points) return { t: [], v: [] };
    // B1610 : MWh par demi-heure → MW
    return key === "b1610" ? { t: points.t, v: points.v.map((v) => v * 2) } : points;
}

/** MW à gauche, l'autre unité (vent) à droite ; si seule une unité non-MW est choisie, elle passe à gauche. */
function chartSeries() {
    const series = DRAW_ORDER.filter((key) => state.graph.datasets.has(key)).map((key) => ({
        id: key,
        label: t(DATASETS[key].labelKey),
        unit: DATASETS[key].unit,
        color: DATASETS[key].color,
        allowNegative: DATASETS[key].allowNegative,
        points: seriesPoints(key),
    }));
    const mw = series.filter((s) => s.unit === "MW" && s.points.t.length);
    const other = series.filter((s) => s.unit !== "MW" && s.points.t.length);
    return mw.length ? { left: mw, right: other } : { left: other, right: [] };
}

function renderDatasetChips() {
    const row = $("dataset-chips");
    if (!row.childElementCount) {
        for (const key of SELECTOR_ORDER) {
            const chip = document.createElement("button");
            chip.type = "button";
            chip.className = "chip";
            chip.dataset.dataset = key;
            chip.innerHTML = `<span class="chip-swatch" style="background:${DATASETS[key].color}"></span>${esc(t(DATASETS[key].labelKey))}`;
            chip.addEventListener("click", () => toggleDataset(key));
            row.append(chip);
        }
    }
    for (const chip of row.children) chip.setAttribute("aria-pressed", String(state.graph.datasets.has(chip.dataset.dataset)));
}

function renderWindowChips() {
    const row = $("window-chips");
    if (!row.childElementCount) {
        for (const w of TIME_WINDOWS) {
            const chip = document.createElement("button");
            chip.type = "button";
            chip.className = "chip";
            chip.textContent = t(w.key);
            chip.addEventListener("click", () => selectWindow(w));
            row.append(chip);
        }
    }
    [...row.children].forEach((chip, i) => chip.setAttribute("aria-pressed", String(TIME_WINDOWS[i] === state.graph.window)));
}

function toggleDataset(key) {
    const datasets = new Set(state.graph.datasets);
    if (datasets.has(key)) datasets.delete(key);
    else datasets.add(key);
    // Au moins un jeu de données reste sélectionné
    state.graph.datasets = datasets.size ? datasets : new Set([key]);
    renderDatasetChips();
    renderChart();
}

function selectWindow(w) {
    state.graph.window = w;
    renderWindowChips();
    chart.setWindow(w.ms);
}

function renderChart() {
    const { left, right } = chartSeries();
    const empty = !left.length && !right.length;
    $("chart").hidden = empty;
    $("chart-empty").hidden = !empty;
    chart.setSeries(left, right);
    chart.canvas.setAttribute("aria-label", [...left, ...right].map((s) => s.label).join(", "));
}

/** « Donnée d'aujourd'hui, 14:30 » si la donnée date d'aujourd'hui, sinon « Donnée du 17/10 14:30 ». */
function dataTimestampText(ms) {
    if (ms == null) return t("gauge_data_timestamp", "—");
    return isSameLocalDay(ms, Date.now()) ? t("gauge_data_today", clock(ms)) : t("gauge_data_timestamp", `${dayMonth(ms)} ${clock(ms)}`);
}

function renderGauge() {
    const pn = state.graph.pn;
    const last = pn && pn.t.length ? pn.t.length - 1 : -1;
    const currentMw = last >= 0 ? pn.v[last] : 0;
    const progress = Math.min(1, Math.max(0, currentMw / api.SOFIA_MAX_CAPACITY_MW));
    gauge.set(progress, currentMw);
    $("gauge-time").textContent = dataTimestampText(last >= 0 ? pn.t[last] : null);
}

function cardTitle(title, subtitle) {
    return `<div><h2 class="title-medium">${esc(title)}</h2>${subtitle ? `<div class="body-small muted">${esc(subtitle)}</div>` : ""}</div>`;
}

const localDate = (iso) => {
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(y, m - 1, d).getTime();
};

function todayIso() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** « 14 prochains jours » : puissance utilisable prévue (UOU2T14D), une barre par jour. */
function renderNextDays() {
    const card = $("next-days");
    const today = todayIso();
    const shown = state.graph.uou.filter((d) => d.date >= today).slice(0, 14);
    let body;
    if (!shown.length) {
        body = `<p class="body-medium muted">${esc(t("next_days_empty"))}</p>`;
    } else {
        const scale = Math.max(1, api.SOFIA_MAX_CAPACITY_MW);
        const label = (d) => t("next_days_label", dayMonthShort(localDate(d.date)), int(d.mw));
        const bars = shown
            .map((d) => {
                const fraction = Math.min(1, Math.max(0, d.mw / scale));
                const height = fraction > 0 ? `${Math.max(fraction, 0.07) * 100}%` : "2px";
                const color = fraction > 0 ? COLORS.availableGreen : COLORS.unavailableRed;
                return `<span class="bar" style="height:${height};background:${color}" title="${esc(label(d))}"></span>`;
            })
            .join("");
        const ends = [shown[0], shown.length > 1 ? shown[shown.length - 1] : null].filter(Boolean);
        body = `<div class="bars" role="img" aria-label="${esc(shown.map(label).join(", "))}">${bars}</div>
            <div class="bar-labels body-small muted">${ends.map((d) => `<span>${esc(label(d))}</span>`).join("")}</div>`;
    }
    card.innerHTML = cardTitle(t("next_days_title"), t("next_days_subtitle")) + body;
}

/** Contexte national (AGWS) : part de Sofia (PN ÷ éolien GB), en pourcentage. */
function renderGbContext() {
    const card = $("gb-context");
    const context = state.graph.gb;
    if (!context) {
        card.innerHTML = cardTitle(t("gb_context_title")) + `<p class="body-medium muted">${esc(t("gb_empty"))}</p>`;
        return;
    }
    const wind = context.windOffshoreMw != null ? context.windOffshoreMw + (context.windOnshoreMw ?? 0) : null;
    const pn = state.graph.pn;
    let sofiaMw = null;
    if (pn) {
        const i = lowerBound(pn.t, context.timeFrom);
        if (pn.t[i] === context.timeFrom) sofiaMw = pn.v[i];
    }
    const share = wind != null && wind > 0 && sofiaMw != null ? (sofiaMw / wind) * 100 : null;
    card.innerHTML =
        cardTitle(t("gb_context_title")) +
        `<div class="headline-medium">${esc(share != null ? percent1(share) : "—")}</div>
        <div class="body-small muted">${esc(t("gb_share_label"))}</div>`;
}

function renderGraph() {
    const g = state.graph;
    const view = $("view-graph");
    view.classList.toggle("is-loading", g.loading && !g.pn && !g.b1610 && !g.weather);
    errorBanner($("graph-error"), g.error ? "error_unable_to_refresh_data" : null, () => {
        g.error = false;
        renderGraph();
    });
    renderGauge();
    renderDatasetChips();
    renderWindowChips();
    renderChart();
    renderNextDays();
    renderGbContext();
    updateRefreshIndicator();
}

async function refreshGraph() {
    const g = state.graph;
    if (g.refreshing) return;
    const hasData = Boolean(g.pn || g.b1610 || g.weather);
    g.loading = !hasData;
    g.refreshing = hasData;
    g.error = false;
    updateRefreshIndicator();

    const tasks = {
        pn: api.fetchProduction(),
        b1610: api.fetchB1610(),
        weather: api.fetchWeather(),
        uou: api.fetchUou(),
        gb: api.fetchGbContext(),
    };
    const keys = Object.keys(tasks);
    const results = await Promise.allSettled(Object.values(tasks));
    results.forEach((result, i) => {
        if (result.status === "fulfilled") g[keys[i]] = result.value;
        else console.warn(`Refresh ${keys[i]} failed`, result.reason);
    });
    g.error = results.some((r) => r.status === "rejected");
    g.loading = false;
    g.refreshing = false;
    g.lastFetch = Date.now();
    renderGraph();
}

// ── Onglet Alertes ───────────────────────────────────────────────────────────

function scopeText(group) {
    return group.isFarmWide ? t("remit_all_units") : t("remit_unit", unitNumber(group.first.bmuId));
}

/** « Planifié » / « Imprévu » (texte d'origine pour un autre type), null si absent. */
function typeLabel(group) {
    const type = group.first.unavailabilityType;
    if (type === "Planned") return t("remit_type_planned");
    if (type === "Unplanned") return t("remit_type_unplanned");
    return type.trim() ? type : null;
}

function typeColor(group) {
    const type = group.first.unavailabilityType;
    return type === "Planned" ? COLORS.planned : type === "Unplanned" ? "var(--error)" : "var(--outline)";
}

function availabilityText(availableMw, normalMw) {
    if (availableMw == null) return t("remit_available_unknown");
    if (normalMw == null) return t("remit_available", int(availableMw));
    return t("remit_available_of", int(availableMw), int(normalMw));
}

/** En cours : la fin. À venir : le début. */
function whenText(group) {
    if (group.phase === "upcoming" && group.start !== null) return t("remit_starts", alertDate(group.start));
    return group.end !== null ? t("remit_until", alertDate(group.end)) : t("remit_no_end");
}

function startsInBadge(start) {
    const s = startsIn(start, Date.now());
    const text = s.hours !== undefined ? tPlural("remit_in_hours", s.hours) : tPlural("remit_in_days", s.days);
    return `<span class="badge">${esc(text)}</span>`;
}

function alertCard(group) {
    const type = typeLabel(group);
    return `<a class="card alert-card" href="#alert/${encodeURIComponent(group.key)}" data-alert="${esc(group.key)}">
        <span class="dot" style="background:${typeColor(group)}"></span>
        <span class="alert-body">
            <span class="title-medium semibold clamp-2">${esc(group.title)}</span>
            <span class="body-medium">${esc(`${scopeText(group)} · ${availabilityText(group.availableMw, group.normalMw)}`)}</span>
            <span class="body-small muted">${esc([type, whenText(group)].filter(Boolean).join(" · "))}</span>
        </span>
        ${group.phase === "upcoming" && group.start !== null ? startsInBadge(group.start) : ""}
    </a>`;
}

function statusColor(unit) {
    return unit.fraction >= 0.999 ? COLORS.good : unit.fraction > 0 ? COLORS.warn : COLORS.bad;
}

/** Puissance disponible maintenant : total du parc, puis une jauge par unité. */
function unitsAvailabilityCard(data) {
    const units = data.units
        .map(
            (u) => `<div class="unit">
            <div class="label-medium muted">${esc(t("remit_unit", unitNumber(u.bmuId)))}</div>
            <div class="progress"><span style="width:${u.fraction * 100}%;background:${statusColor(u)}"></span></div>
            <div class="label-large bold">${esc(t("mw_value", int(u.availableMw)))}</div>
        </div>`,
        )
        .join("");
    return `<section class="card units-card">
        <div>
            <div class="label-large muted">${esc(t("remit_available_now"))}</div>
            <div class="units-total">
                <span class="headline-medium bold">${esc(t("mw_value", int(data.totalAvailable)))}</span>
                ${data.totalNormal > 0 ? `<span class="body-large muted">${esc(t("remit_out_of", int(data.totalNormal)))}</span>` : ""}
            </div>
        </div>
        <div class="units">${units}</div>
    </section>`;
}

function currentSections() {
    return groupRemits(state.remit.notices, Date.now());
}

function renderAlerts() {
    const r = state.remit;
    $("view-alerts").classList.toggle("is-loading", r.loading && !r.notices.length);
    $("alerts-updated").textContent = r.lastFetch ? t("remit_last_update", clock(r.lastFetch)) : "";
    errorBanner($("alerts-error"), r.error ? "error_unable_to_refresh_remit" : null, () => {
        r.error = false;
        renderAlerts();
    });

    const now = Date.now();
    const sections = currentSections();
    let html = r.lastFetch ? unitsAvailabilityCard(computeUnitStatuses(r.notices, now)) : "";
    if (r.lastFetch && sections.noticeCount === 0) {
        html += `<section class="card all-clear"><span class="all-clear-icon">${ICON_CHECK}</span>
            <span class="title-medium">${esc(t("remit_no_alerts"))}</span></section>`;
    }
    for (const [titleKey, groups] of [["remit_section_current", sections.current], ["remit_section_upcoming", sections.upcoming]]) {
        if (!groups.length) continue;
        html += `<h2 class="title-medium semibold section-title">${esc(t(titleKey))}</h2>`;
        html += groups.map(alertCard).join("");
    }
    $("alerts-list").innerHTML = html;
    updateRefreshIndicator();
    if (state.route.alertKey) renderDetail();
}

async function refreshRemits() {
    const r = state.remit;
    if (r.refreshing) return;
    const hasData = r.notices.length > 0;
    r.loading = !hasData;
    r.refreshing = hasData;
    updateRefreshIndicator();
    try {
        r.notices = await api.fetchRemits();
        r.error = false;
    } catch (error) {
        console.warn("Refresh REMIT failed", error);
        r.error = true;
    }
    r.loading = false;
    r.refreshing = false;
    r.lastFetch = Date.now();
    renderAlerts();
}

// ── Détail d'une alerte ──────────────────────────────────────────────────────

function detailRow(label, value) {
    return `<div class="detail-row"><span class="body-medium muted">${esc(label)}</span><span class="body-medium medium">${esc(value)}</span></div>`;
}

const measureContext = document.createElement("canvas").getContext("2d");

/** Largeur d'un libellé du profil (11 px, medium). */
function textWidth(text) {
    measureContext.font = `500 11px ${getComputedStyle(document.body).getPropertyValue("--font")}`;
    return measureContext.measureText(text).width;
}

/** Profil : capacité disponible en paliers, capacité normale en pointillés, trait « maintenant ». */
function outageProfileSvg(steps, normalMw, width) {
    const height = 180;
    const left = 40;
    const top = 6;
    const bottom = height - 20;
    const right = width - 4;
    const start = Math.min(...steps.map((s) => s.start));
    const end = Math.max(...steps.map((s) => s.end));
    const span = Math.max(end - start, 60_000);
    const topMw = Math.max(1, Math.max(...steps.map((s) => s.capacityMw), normalMw ?? 0)) * 1.15;
    const x = (ms) => left + ((ms - start) / span) * (right - left);
    const y = (mw) => bottom - (mw / topMw) * (bottom - top);

    let line = "";
    steps.forEach((s, i) => {
        line += `${i === 0 ? "M" : "L"}${x(s.start).toFixed(1)} ${y(s.capacityMw).toFixed(1)}L${x(s.end).toFixed(1)} ${y(s.capacityMw).toFixed(1)}`;
    });
    const area = `${line}L${x(steps[steps.length - 1].end).toFixed(1)} ${bottom}L${x(steps[0].start).toFixed(1)} ${bottom}Z`;
    let svg = `<svg class="profile" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(t("remit_profile_caption"))}">
        <line class="axis" x1="${left}" y1="${bottom}" x2="${right}" y2="${bottom}"/>
        <text x="4" y="${bottom + 4}">0</text>
        <path class="area" d="${area}"/><path class="step" d="${line}"/>`;
    if (normalMw != null) {
        const yn = y(normalMw).toFixed(1);
        svg += `<line class="normal" x1="${left}" y1="${yn}" x2="${right}" y2="${yn}"/>
            <text x="${right}" y="${yn - 4}" text-anchor="end">${esc(t("remit_profile_normal", int(normalMw)))}</text>
            <text x="4" y="${Number(yn) + 4}">${esc(int(normalMw))}</text>`;
    }
    const now = Date.now();
    if (now > start && now < end) {
        const xn = x(now);
        let yLabel = top + 10;
        if (normalMw != null) {
            // Le libellé « maintenant » passe sous la ligne normale s'il chevauche « Normale … MW »
            const normalLabelLeft = right - textWidth(t("remit_profile_normal", int(normalMw)));
            const nowLabelRight = xn + 3 + textWidth(t("remit_profile_now"));
            if (nowLabelRight > normalLabelLeft - 4 && Math.abs(y(normalMw) - 4 - yLabel) < 14) yLabel = y(normalMw) + 14;
        }
        svg += `<line class="now" x1="${xn.toFixed(1)}" y1="${top}" x2="${xn.toFixed(1)}" y2="${bottom}"/>
            <text class="now-label" x="${(xn + 3).toFixed(1)}" y="${yLabel.toFixed(1)}">${esc(t("remit_profile_now"))}</text>`;
    }
    svg += `<text x="${left}" y="${height - 4}">${esc(dayMonthShort(start))}</text>
        <text x="${right}" y="${height - 4}" text-anchor="end">${esc(dayMonthShort(end))}</text></svg>`;
    return svg;
}

function findGroup(key) {
    const sections = currentSections();
    return [...sections.current, ...sections.upcoming].find((g) => g.key === key) ?? null;
}

function renderDetail() {
    const content = $("detail-content");
    const group = findGroup(state.route.alertKey);
    if (!group) {
        content.innerHTML = state.remit.lastFetch
            ? `<section class="card"><p class="body-medium">${esc(t("remit_not_found"))}</p></section>`
            : `<div class="inline-spinner"><span class="spinner"></span></div>`;
        return;
    }
    const type = typeLabel(group);
    let html = `<div class="detail-head">
        ${type ? `<div class="label-large bold" style="color:${typeColor(group)}">${esc(type)}</div>` : ""}
        <h1 class="headline-small bold">${esc(group.title)}</h1>
        <div class="body-large muted">${esc(scopeText(group))}</div>
    </div>
    <section class="card detail-card">
        ${detailRow(t("remit_detail_available"), availabilityText(group.availableMw, group.normalMw))}
        ${detailRow(t("remit_detail_start"), group.start !== null ? alertDate(group.start) : "—")}
        ${detailRow(t("remit_detail_end"), group.end !== null ? alertDate(group.end) : t("remit_no_end"))}
    </section>`;
    if (group.notices.length > 1) {
        html += `<section class="card detail-card">${group.notices
            .map((n) => detailRow(t("remit_unit", unitNumber(n.bmuId)), availabilityText(effectiveAvailableMw(n), n.normalCapacityMw)))
            .join("")}</section>`;
    }
    const profile = groupOutageProfile(group);
    if (profile.length) {
        html += `<section class="card detail-card"><h2 class="title-small">${esc(t("remit_profile_caption"))}</h2>
            <div class="profile-host" data-profile></div></section>`;
    }
    const info = group.first.relatedInformation;
    if (info.trim()) {
        html += `<section class="card detail-card"><h2 class="title-small">${esc(t("remit_detail_related_info"))}</h2>
            <p class="body-medium muted pre-line">${esc(info)}</p></section>`;
    }
    content.innerHTML = html;
    const host = content.querySelector("[data-profile]");
    if (host) {
        const draw = () => (host.innerHTML = outageProfileSvg(profile, group.normalMw, Math.max(200, host.clientWidth)));
        draw();
        profileResize.disconnect();
        profileResize.observe(host);
        profileResize.draw = draw;
    }
}

const profileResize = new ResizeObserver(() => profileResize.draw?.());

// ── Navigation ───────────────────────────────────────────────────────────────

const scrollByTab = { graph: 0, alerts: 0 };

function parseRoute() {
    let hash = location.hash.replace(/^#\/?/, "");
    try {
        hash = decodeURIComponent(hash);
    } catch {
        // Lien mal encodé : on le garde tel quel
    }
    if (hash.startsWith("alert/")) return { tab: "alerts", alertKey: hash.slice("alert/".length) };
    if (hash === "alerts") return { tab: "alerts", alertKey: null };
    return { tab: "graph", alertKey: null };
}

function renderRoute(direction = null) {
    const { tab, alertKey } = state.route;
    const visible = alertKey ? "view-detail" : tab === "graph" ? "view-graph" : "view-alerts";
    for (const id of ["view-graph", "view-alerts", "view-detail"]) {
        const view = $(id);
        const show = id === visible;
        if (show && view.hidden && direction && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
            view.classList.remove("slide-from-left", "slide-from-right");
            void view.offsetWidth;
            view.classList.add(direction === "left" ? "slide-from-left" : "slide-from-right");
        }
        view.hidden = !show;
    }
    $("tab-bar").hidden = Boolean(alertKey);
    for (const button of document.querySelectorAll(".tab")) {
        const selected = button.dataset.tab === tab;
        button.setAttribute("aria-selected", String(selected));
        button.tabIndex = selected ? 0 : -1;
    }
    if (alertKey) {
        renderDetail();
        window.scrollTo(0, 0);
    } else {
        window.scrollTo(0, scrollByTab[tab] ?? 0);
    }
    updateRefreshIndicator();
}

function selectTab(tab, direction = null) {
    if (!state.route.alertKey) scrollByTab[state.route.tab] = window.scrollY;
    if (state.route.tab === tab && !state.route.alertKey) {
        window.scrollTo({ top: 0, behavior: "smooth" });
        return;
    }
    const url = tab === "graph" ? location.pathname + location.search : "#alerts";
    history.replaceState(null, "", url);
    state.route = { tab, alertKey: null };
    renderRoute(direction);
}

function openAlert(key) {
    scrollByTab.alerts = window.scrollY;
    history.pushState({ detail: true }, "", `#alert/${encodeURIComponent(key)}`);
    state.route = { tab: "alerts", alertKey: key };
    renderRoute();
}

function onLocationChange() {
    const next = parseRoute();
    if (next.tab === state.route.tab && next.alertKey === state.route.alertKey) return;
    state.route = next;
    renderRoute();
}

function bindNavigation() {
    for (const button of document.querySelectorAll(".tab")) {
        button.addEventListener("click", () => {
            const tab = button.dataset.tab;
            selectTab(tab, tab === "alerts" ? "right" : "left");
        });
        button.addEventListener("keydown", (e) => {
            if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
            const tab = e.key === "ArrowRight" ? "alerts" : "graph";
            selectTab(tab, e.key === "ArrowRight" ? "right" : "left");
            document.querySelector(`.tab[data-tab="${tab}"]`).focus();
        });
    }
    $("alerts-list").addEventListener("click", (e) => {
        const card = e.target.closest("[data-alert]");
        if (!card || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
        e.preventDefault();
        openAlert(card.dataset.alert);
    });
    $("detail-back").addEventListener("click", () => {
        if (history.state?.detail) history.back();
        else selectTab("alerts");
    });
    window.addEventListener("popstate", onLocationChange);
    window.addEventListener("hashchange", onLocationChange);
    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && state.route.alertKey) $("detail-back").click();
    });
    for (const button of document.querySelectorAll('[data-action="refresh"]')) {
        button.addEventListener("click", () => (button.closest("#view-graph") ? refreshGraph() : refreshRemits()));
    }

    // Balayage horizontal entre les deux onglets (HorizontalPager), hors graphique et puces
    let swipe = null;
    document.addEventListener(
        "touchstart",
        (e) => {
            swipe = null;
            const target = e.target instanceof Element ? e.target : null;
            if (e.touches.length !== 1 || state.route.alertKey || target?.closest("[data-no-swipe], .tab-bar")) return;
            swipe = { x: e.touches[0].clientX, y: e.touches[0].clientY, time: Date.now() };
        },
        { passive: true },
    );
    document.addEventListener(
        "touchend",
        (e) => {
            if (!swipe) return;
            const touch = e.changedTouches[0];
            const dx = touch.clientX - swipe.x;
            const dy = touch.clientY - swipe.y;
            const fast = Date.now() - swipe.time < 700;
            swipe = null;
            if (!fast || Math.abs(dx) < 70 || Math.abs(dx) < 2 * Math.abs(dy)) return;
            if (dx < 0 && state.route.tab === "graph") selectTab("alerts", "right");
            else if (dx > 0 && state.route.tab === "alerts") selectTab("graph", "left");
        },
        { passive: true },
    );
}

// ── Rafraîchissements ────────────────────────────────────────────────────────

function startTimers() {
    setInterval(() => document.visibilityState === "visible" && refreshGraph(), GRAPH_REFRESH_MS);
    setInterval(() => document.visibilityState === "visible" && refreshRemits(), REMIT_REFRESH_MS);
    document.addEventListener("visibilitychange", () => {
        if (document.visibilityState !== "visible") return;
        const now = Date.now();
        if (now - state.graph.lastFetch >= GRAPH_REFRESH_MS) refreshGraph();
        if (now - state.remit.lastFetch >= REMIT_REFRESH_MS) refreshRemits();
    });
    // Les délais « dans 3 h » et l'heure de la jauge changent avec le temps
    setInterval(() => {
        renderAlerts();
        $("gauge-time").textContent = dataTimestampText(state.graph.pn?.t.at(-1));
    }, 60_000);
}

localizeStatic();
initPwa();
state.route = parseRoute();
bindNavigation();
renderRoute();
renderGraph();
renderAlerts();
refreshGraph();
refreshRemits();
startTimers();
