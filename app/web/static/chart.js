// Graphique à deux axes (ProductionChartContent.kt) : toutes les données sont tracées, la fenêtre
// de temps ne règle que le zoom, calé sur la fin des données. Glisser pour se déplacer, pincer ou
// Ctrl + molette pour zoomer, double-clic pour revenir à la fenêtre choisie.
// Heures en heure de Paris suivies de « CET », comme l'app Android. Chaque axe vertical a sa propre
// échelle, calculée sur ses séries (comme Vico) ; les graduations horizontales suivent l'axe de gauche.

import { fromParisWall, parisDateTime, parisFormats, parisWall } from "./i18n.js";

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
const MIN_VISIBLE = 2 * HOUR;
/** Au-delà de cet écart entre deux points, la courbe est interrompue. */
const GAP = 3 * HOUR;
/** Distance maximale entre le curseur et un point pour l'afficher dans l'infobulle. */
const SNAP = 2 * HOUR;
const ANIMATION_MS = 350;

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

export function lowerBound(values, x) {
    let lo = 0;
    let hi = values.length;
    while (lo < hi) {
        const mid = (lo + hi) >> 1;
        if (values[mid] < x) lo = mid + 1;
        else hi = mid;
    }
    return lo;
}

/** Plus petit pas « rond » (1, 2, 2,5, 5 × 10ⁿ) supérieur ou égal à [raw]. */
function niceStep(raw) {
    if (!(raw > 0)) return 1;
    const exp = 10 ** Math.floor(Math.log10(raw));
    const f = raw / exp;
    return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * exp;
}

/**
 * Échelle « ronde » couvrant [lo, hi] en 2 à `maxTicks` intervalles. Parmi les pas possibles, garde
 * celui qui laisse le moins de place vide : 110 km/h donne 0–125 et non 0–200, qui écrasait la courbe.
 */
export function niceScale(lo, hi, maxTicks) {
    if (!(hi > lo)) hi = lo + 1;
    let best = null;
    for (let n = 2; n <= Math.max(2, maxTicks); n++) {
        const step = niceStep((hi - lo) / n);
        const scale = { lo: Math.floor(lo / step) * step, hi: Math.ceil(hi / step) * step, step };
        const intervals = Math.round((scale.hi - scale.lo) / step);
        if (intervals > maxTicks) continue;
        // À étendue égale, plus de graduations
        if (!best || scale.hi - scale.lo < best.hi - best.lo - 1e-9 || (Math.abs(scale.hi - scale.lo - (best.hi - best.lo)) < 1e-9 && step < best.step)) {
            best = scale;
        }
    }
    return best ?? { lo, hi, step: hi - lo };
}

/** Valeurs des graduations d'une échelle : multiples du pas dans [lo, hi] (lo n'est pas forcément rond). */
function scaleTicks(scale, withNegative = true) {
    const first = Math.ceil((withNegative ? scale.lo : Math.max(scale.lo, 0)) / scale.step - 1e-9);
    const last = Math.floor(scale.hi / scale.step + 1e-9);
    const ticks = [];
    for (let i = first; i <= last; i++) ticks.push(i * scale.step);
    return ticks;
}

/** Haut minimal d'un axe : un parc à l'arrêt (que des 0) garde une échelle lisible, pas 0–1 MW. */
const MIN_AXIS_TOP = { MW: 50, "km/h": 10 };

// Pas de l'axe du temps, alignés sur l'heure locale.
const TIME_STEPS = [
    { ms: 15 * MINUTE, kind: "minute", n: 15 },
    { ms: 30 * MINUTE, kind: "minute", n: 30 },
    { ms: HOUR, kind: "hour", n: 1 },
    { ms: 2 * HOUR, kind: "hour", n: 2 },
    { ms: 3 * HOUR, kind: "hour", n: 3 },
    { ms: 6 * HOUR, kind: "hour", n: 6 },
    { ms: 12 * HOUR, kind: "hour", n: 12 },
    { ms: DAY, kind: "day", keep: () => true },
    { ms: 2 * DAY, kind: "day", keep: (d) => d.getUTCDate() % 2 === 1 && d.getUTCDate() !== 31 },
    { ms: 7 * DAY, kind: "day", keep: (d) => d.getUTCDay() === 1 },
    { ms: 15 * DAY, kind: "day", keep: (d) => d.getUTCDate() === 1 || d.getUTCDate() === 15 },
    { ms: 30 * DAY, kind: "month", n: 1 },
    { ms: 61 * DAY, kind: "month", n: 2 },
    { ms: 91 * DAY, kind: "month", n: 3 },
    { ms: 182 * DAY, kind: "month", n: 6 },
    { ms: 365 * DAY, kind: "month", n: 12 },
];

/** Graduations alignées sur l'heure de Paris (minuit, heures rondes, 1er du mois…). */
function timeTicks(start, end, step) {
    const ticks = [];
    const push = (wall) => {
        const time = fromParisWall(wall.getTime());
        if (time >= start && time <= end) ticks.push(time);
        return time;
    };
    const d = parisWall(start);
    d.setUTCSeconds(0, 0);
    if (step.kind === "minute" || step.kind === "hour") {
        if (step.kind === "minute") d.setUTCMinutes(Math.floor(d.getUTCMinutes() / step.n) * step.n);
        else d.setUTCHours(Math.floor(d.getUTCHours() / step.n) * step.n, 0);
        while (push(d) <= end && ticks.length < 500) {
            if (step.kind === "minute") d.setUTCMinutes(d.getUTCMinutes() + step.n);
            else d.setUTCHours(d.getUTCHours() + step.n);
        }
    } else if (step.kind === "day") {
        d.setUTCHours(0, 0, 0, 0);
        while (ticks.length < 500) {
            const time = fromParisWall(d.getTime());
            if (time > end) break;
            if (time >= start && step.keep(d)) ticks.push(time);
            d.setUTCDate(d.getUTCDate() + 1);
        }
    } else {
        d.setUTCHours(0, 0, 0, 0);
        d.setUTCDate(1);
        d.setUTCMonth(Math.floor(d.getUTCMonth() / step.n) * step.n);
        while (push(d) <= end && ticks.length < 500) d.setUTCMonth(d.getUTCMonth() + step.n);
    }
    return ticks;
}

/**
 * Format de l'axe X d'après la durée réellement visible (AxisTimeFormat de ProductionChartContent.kt),
 * il suit donc le zoom : ≤ 12 h « HH:mm », ≤ 3 jours récents « EEE HH:mm », ≤ 6 jours
 * « dd/MM HH:00 », au-delà « dd/MM ». Les formats avec l'heure finissent par « CET ».
 */
function timeFormat(span, start, dataEnd) {
    if (span <= 12 * HOUR) return { format: parisFormats.hours, showsTime: true };
    const recent = start >= dataEnd - 3 * DAY - span * 0.05;
    if (span <= 3 * DAY && recent) return { format: parisFormats.dayHours, showsTime: true };
    if (span <= 6 * DAY) return { format: parisFormats.datesWithHours, showsTime: true };
    return { format: parisFormats.dates, showsTime: false };
}

function cssVar(style, name) {
    return style.getPropertyValue(name).trim();
}

const easeInOut = (x) => (x < 0.5 ? 2 * x * x : 1 - (-2 * x + 2) ** 2 / 2);

export class TimeChart {
    /**
     * @param {HTMLElement} host conteneur, contient canvas, unités et infobulle
     */
    constructor(host) {
        this.host = host;
        this.canvas = host.querySelector("canvas");
        this.ctx = this.canvas.getContext("2d");
        this.leftUnit = host.querySelector("[data-unit-left]");
        this.rightUnit = host.querySelector("[data-unit-right]");
        this.tooltip = host.querySelector(".chart-tooltip");
        this.left = [];
        this.right = [];
        this.view = null;
        this.windowMs = null;
        this.hoverX = null;
        this.width = 0;
        this.height = 0;
        this.animation = null;
        this.pointers = new Map();
        this.drag = null;
        this.pinch = null;

        new ResizeObserver(() => this.resize()).observe(this.canvas);
        window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => this.draw());
        this.bindEvents();
    }

    // ── Données et fenêtre ───────────────────────────────────────────────────

    /** Séries : { id, label, unit, color, points: { t: [ms], v: [valeur] } }, non vides. */
    setSeries(left, right) {
        const oldBounds = this.bounds;
        this.left = left;
        this.right = right;
        this.bounds = this.computeBounds();
        this.leftUnit.textContent = left[0]?.unit ?? "";
        this.rightUnit.textContent = right[0]?.unit ?? "";
        if (!this.bounds) {
            this.view = null;
        } else if (!this.view || !oldBounds) {
            this.view = this.windowView(this.windowMs);
        } else {
            // Nouvelles données : on reste calé sur la fin si on y était
            const length = this.view.end - this.view.start;
            const wasAtEnd = this.view.end >= oldBounds.end - length * 0.05;
            this.view = this.clamp(wasAtEnd ? this.bounds.end - length : this.view.start, length);
        }
        this.draw();
    }

    /** Puce de fenêtre : zoom sur cette durée, à la fin des données (null = tout l'historique). */
    setWindow(windowMs, animate = true) {
        this.windowMs = windowMs;
        if (!this.bounds) return;
        this.animateTo(this.windowView(windowMs), animate);
    }

    computeBounds() {
        const all = [...this.left, ...this.right].filter((s) => s.points.t.length);
        if (!all.length) return null;
        const start = Math.min(...all.map((s) => s.points.t[0]));
        const end = Math.max(...all.map((s) => s.points.t[s.points.t.length - 1]));
        return { start, end: Math.max(end, start + MINUTE) };
    }

    windowView(windowMs) {
        const span = this.bounds.end - this.bounds.start;
        const length = windowMs ? Math.min(windowMs, span) : span;
        return this.clamp(this.bounds.end - length, length);
    }

    clamp(start, length) {
        const { start: s, end: e } = this.bounds;
        const span = e - s;
        const len = Math.min(Math.max(length, Math.min(MIN_VISIBLE, span)), span);
        const clampedStart = Math.min(Math.max(start, s), e - len);
        return { start: clampedStart, end: clampedStart + len };
    }

    animateTo(target, animate = true) {
        if (this.animation) cancelAnimationFrame(this.animation.frame);
        this.animation = null;
        if (!animate || !this.view || reducedMotion.matches) {
            this.view = target;
            this.draw();
            return;
        }
        const from = { ...this.view };
        const began = performance.now();
        const step = (now) => {
            const k = easeInOut(Math.min(1, (now - began) / ANIMATION_MS));
            this.view = { start: from.start + (target.start - from.start) * k, end: from.end + (target.end - from.end) * k };
            this.draw();
            if (k < 1) this.animation = { frame: requestAnimationFrame(step) };
            else this.animation = null;
        };
        this.animation = { frame: requestAnimationFrame(step) };
    }

    // ── Géométrie ────────────────────────────────────────────────────────────

    resize() {
        const rect = this.canvas.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) return;
        const dpr = window.devicePixelRatio || 1;
        this.width = rect.width;
        this.height = rect.height;
        this.canvas.width = Math.round(rect.width * dpr);
        this.canvas.height = Math.round(rect.height * dpr);
        this.dpr = dpr;
        this.draw();
    }

    /** Valeurs visibles d'un groupe de séries (avec les points tracés juste au-delà des bords). */
    visibleRange(seriesList) {
        let lo = Infinity;
        let hi = -Infinity;
        for (const s of seriesList) {
            const { t, v } = s.points;
            const i0 = lowerBound(t, this.view.start - GAP);
            const i1 = lowerBound(t, this.view.end + GAP);
            for (let i = i0; i < i1; i++) {
                if (v[i] < lo) lo = v[i];
                if (v[i] > hi) hi = v[i];
            }
        }
        return hi >= lo ? { lo, hi } : null;
    }

    /** Valeurs extrêmes sur toute la série : échelle de secours quand rien n'est visible. */
    fullRange(seriesList) {
        const values = seriesList.flatMap((s) => s.points.v);
        return values.length ? { lo: Math.min(...values), hi: Math.max(...values) } : null;
    }

    /**
     * Échelle d'un axe, sur les valeurs visibles de ses séries. Le haut est arrondi (0–125, 0–800…) ;
     * le bas reste 0, sauf valeurs négatives : l'axe descend alors juste assez pour les montrer,
     * sans pas entier sous zéro (−8 MW d'autoconsommation donnaient −500 à 500 MW).
     */
    axisScale(seriesList, maxTicks) {
        const range = this.visibleRange(seriesList) ?? this.fullRange(seriesList) ?? { lo: 0, hi: 0 };
        const allowNegative = seriesList.some((s) => s.allowNegative);
        const hi = Math.max(range.hi, MIN_AXIS_TOP[seriesList[0]?.unit] ?? 1);
        const scale = niceScale(0, hi, maxTicks);
        // Une valeur négative infime (−0,01 MW au compteur) ne descend pas l'axe
        if (allowNegative && range.lo < -0.01 * scale.hi) scale.lo = range.lo - 0.03 * (scale.hi - range.lo);
        scale.labelNegative = scale.lo < 0;
        return scale;
    }

    /**
     * Échelles : MW à gauche ; à droite, l'autre unité (vent) avec sa propre échelle. Les zéros des deux
     * axes sont à la même hauteur : l'axe qui descend le moins sous zéro est prolongé dans la même
     * proportion (sans graduation négative si ses valeurs ne le sont jamais).
     */
    scales(plotHeight) {
        const maxTicks = Math.max(2, Math.min(6, Math.floor(plotHeight / 48)));
        const left = this.axisScale(this.left, maxTicks);
        const right = this.right.length ? this.axisScale(this.right, maxTicks) : null;
        if (right) {
            const zero = (s) => -s.lo / (s.hi - s.lo); // part de la hauteur sous zéro
            const f = Math.max(zero(left), zero(right));
            for (const s of [left, right]) if (zero(s) < f) s.lo = (-f * s.hi) / (1 - f);
        }
        return { left, right };
    }

    // ── Dessin ───────────────────────────────────────────────────────────────

    draw() {
        if (!this.width || !this.ctx) return;
        const ctx = this.ctx;
        ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
        ctx.clearRect(0, 0, this.width, this.height);
        if (!this.bounds || !this.view) return;

        const style = getComputedStyle(this.host);
        const labelColor = cssVar(style, "--on-surface-variant");
        const gridColor = cssVar(style, "--chart-grid");
        ctx.font = `11px ${cssVar(style, "--font")}`;
        ctx.textBaseline = "middle";

        const top = 8;
        const bottom = this.height - 26;
        const sc = this.scales(bottom - top);
        const fmtValue = (v) => String(Math.round(v));
        const leftTicks = scaleTicks(sc.left, sc.left.labelNegative);
        const leftWidth = Math.max(...leftTicks.map((v) => ctx.measureText(fmtValue(v)).width));
        const rightTicks = sc.right ? scaleTicks(sc.right, sc.right.labelNegative) : [];
        const rightWidth = rightTicks.length ? Math.max(...rightTicks.map((v) => ctx.measureText(fmtValue(v)).width)) : 0;
        const plotLeft = Math.ceil(leftWidth) + 10;
        const plotRight = this.width - (sc.right ? Math.ceil(rightWidth) + 10 : 8);
        this.plot = { left: plotLeft, right: plotRight, top, bottom };

        const xOf = (time) => plotLeft + ((time - this.view.start) / (this.view.end - this.view.start)) * (plotRight - plotLeft);
        const yOf = (scale) => (value) => bottom - ((value - scale.lo) / (scale.hi - scale.lo)) * (bottom - top);
        const yLeft = yOf(sc.left);
        const yRight = sc.right ? yOf(sc.right) : null;

        // Graduations horizontales
        ctx.strokeStyle = gridColor;
        ctx.lineWidth = 1;
        ctx.setLineDash([4, 4]);
        ctx.fillStyle = labelColor;
        leftTicks.forEach((v) => {
            const y = Math.round(yLeft(v)) + 0.5;
            ctx.beginPath();
            ctx.moveTo(plotLeft, y);
            ctx.lineTo(plotRight, y);
            ctx.stroke();
            ctx.textAlign = "right";
            ctx.fillText(fmtValue(v), plotLeft - 6, y);
        });
        // Axe de droite : ses propres graduations, sans lignes (celles de gauche suffisent)
        ctx.textAlign = "left";
        for (const v of rightTicks) ctx.fillText(fmtValue(v), plotRight + 6, Math.round(yRight(v)) + 0.5);

        // Axe du temps
        const span = this.view.end - this.view.start;
        const pxPerMs = (plotRight - plotLeft) / span;
        const { format, showsTime } = timeFormat(span, this.view.start, this.bounds.end);
        const labelWidth = ctx.measureText(format(this.view.end)).width + 24;
        // Les dates seules ne se graduent pas plus finement que le jour
        const steps = TIME_STEPS.filter((candidate) => showsTime || candidate.ms >= DAY);
        const step = steps.find((candidate) => candidate.ms * pxPerMs >= labelWidth) ?? steps[steps.length - 1];
        ctx.textAlign = "center";
        ctx.textBaseline = "top";
        for (const tick of timeTicks(this.view.start, this.view.end, step)) {
            const x = Math.round(xOf(tick)) + 0.5;
            ctx.beginPath();
            ctx.moveTo(x, top);
            ctx.lineTo(x, bottom);
            ctx.stroke();
            const label = format(tick);
            const half = ctx.measureText(label).width / 2;
            ctx.fillText(label, Math.min(Math.max(x, half), this.width - half), bottom + 8);
        }
        ctx.setLineDash([]);
        ctx.beginPath();
        ctx.moveTo(plotLeft, bottom + 0.5);
        ctx.lineTo(plotRight, bottom + 0.5);
        ctx.strokeStyle = cssVar(style, "--outline-variant");
        ctx.stroke();

        // Courbes
        ctx.save();
        ctx.beginPath();
        ctx.rect(plotLeft, 0, plotRight - plotLeft, this.height);
        ctx.clip();
        for (const s of this.left) this.drawLine(s, xOf, yLeft);
        for (const s of this.right) this.drawLine(s, xOf, yRight);
        ctx.restore();

        this.drawHover(xOf, yLeft, yRight, style);
    }

    drawLine(series, xOf, yOf) {
        const ctx = this.ctx;
        const { t, v } = series.points;
        const i0 = Math.max(0, lowerBound(t, this.view.start) - 1);
        const i1 = Math.min(t.length, lowerBound(t, this.view.end) + 1);
        // Plus de points que de pixels : min et max par colonne de pixels, les pics restent visibles
        const decimate = i1 - i0 > (this.plot.right - this.plot.left) * 2;
        ctx.beginPath();
        ctx.strokeStyle = series.color;
        ctx.lineWidth = 2;
        ctx.lineJoin = "round";
        ctx.lineCap = "round";

        let penDown = false;
        let bucket = null;
        const flush = () => {
            if (!bucket) return;
            const { x, first, min, max, last, count } = bucket;
            if (penDown) ctx.lineTo(x, yOf(first));
            else ctx.moveTo(x, yOf(first));
            penDown = true;
            if (count > 1) {
                ctx.lineTo(x, yOf(min));
                ctx.lineTo(x, yOf(max));
                ctx.lineTo(x, yOf(last));
            }
            bucket = null;
        };
        for (let i = i0; i < i1; i++) {
            if (i > i0 && t[i] - t[i - 1] > GAP) {
                flush();
                penDown = false;
            }
            const x = decimate ? Math.round(xOf(t[i])) : xOf(t[i]);
            const value = v[i];
            if (bucket && bucket.x === x) {
                bucket.min = Math.min(bucket.min, value);
                bucket.max = Math.max(bucket.max, value);
                bucket.last = value;
                bucket.count++;
            } else {
                flush();
                bucket = { x, first: value, min: value, max: value, last: value, count: 1 };
            }
        }
        flush();
        ctx.stroke();
    }

    // ── Infobulle ────────────────────────────────────────────────────────────

    nearest(series, time) {
        const { t, v } = series.points;
        const i = lowerBound(t, time);
        let best = -1;
        for (const j of [i - 1, i]) {
            if (j >= 0 && j < t.length && (best < 0 || Math.abs(t[j] - time) < Math.abs(t[best] - time))) best = j;
        }
        return best >= 0 && Math.abs(t[best] - time) <= SNAP ? { time: t[best], value: v[best] } : null;
    }

    drawHover(xOf, yLeft, yRight, style) {
        if (this.hoverX === null || !this.plot) {
            this.tooltip.hidden = true;
            return;
        }
        const { left, right, top, bottom } = this.plot;
        const x = Math.min(Math.max(this.hoverX, left), right);
        const cursorTime = this.view.start + ((x - left) / (right - left)) * (this.view.end - this.view.start);
        const all = [...this.left.map((s) => [s, yLeft]), ...this.right.map((s) => [s, yRight])];
        // Le trait vertical se cale sur le point le plus proche de la première série
        const anchor = all.map(([s]) => this.nearest(s, cursorTime)).find(Boolean);
        if (!anchor) {
            this.tooltip.hidden = true;
            return;
        }
        const ctx = this.ctx;
        const ax = xOf(anchor.time);
        ctx.strokeStyle = cssVar(style, "--on-surface-variant");
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(Math.round(ax) + 0.5, top);
        ctx.lineTo(Math.round(ax) + 0.5, bottom);
        ctx.stroke();

        const rows = [];
        for (const [s, y] of all) {
            const point = this.nearest(s, anchor.time);
            if (!point) continue;
            ctx.beginPath();
            ctx.arc(xOf(point.time), y(point.value), 4, 0, Math.PI * 2);
            ctx.fillStyle = s.color;
            ctx.fill();
            ctx.lineWidth = 2;
            ctx.strokeStyle = cssVar(style, "--surface-container-highest");
            ctx.stroke();
            rows.push({ s, value: point.value });
        }

        this.tooltip.replaceChildren();
        const head = document.createElement("div");
        head.className = "chart-tooltip-time";
        head.textContent = parisDateTime(anchor.time);
        this.tooltip.append(head);
        for (const { s, value } of rows) {
            const row = document.createElement("div");
            row.className = "chart-tooltip-row";
            const swatch = document.createElement("span");
            swatch.className = "swatch";
            swatch.style.background = s.color;
            const label = document.createElement("span");
            label.textContent = s.label;
            const val = document.createElement("strong");
            val.textContent = `${Math.round(value)} ${s.unit}`;
            row.append(swatch, label, val);
            this.tooltip.append(row);
        }
        this.tooltip.hidden = false;
        const canvasLeft = this.canvas.offsetLeft;
        const width = this.tooltip.offsetWidth;
        const placeRight = ax + 12 + width <= this.width;
        this.tooltip.style.left = `${canvasLeft + (placeRight ? ax + 12 : ax - 12 - width)}px`;
        this.tooltip.style.top = `${this.canvas.offsetTop + top}px`;
    }

    setHover(x) {
        this.hoverX = x;
        this.draw();
    }

    // ── Gestes ───────────────────────────────────────────────────────────────

    timeAt(x) {
        const { left, right } = this.plot;
        return this.view.start + ((x - left) / (right - left)) * (this.view.end - this.view.start);
    }

    zoomAround(time, factor) {
        const length = this.view.end - this.view.start;
        const newLength = length * factor;
        const ratio = (time - this.view.start) / length;
        this.view = this.clamp(time - ratio * newLength, newLength);
        this.draw();
    }

    panBy(ms) {
        this.view = this.clamp(this.view.start + ms, this.view.end - this.view.start);
        this.draw();
    }

    bindEvents() {
        const c = this.canvas;
        const pos = (e) => {
            const rect = c.getBoundingClientRect();
            return { x: e.clientX - rect.left, y: e.clientY - rect.top };
        };
        const ready = () => this.view && this.plot;

        c.addEventListener("pointerdown", (e) => {
            if (!ready()) return;
            c.setPointerCapture(e.pointerId);
            this.pointers.set(e.pointerId, pos(e));
            if (this.pointers.size === 1) {
                this.drag = { x0: pos(e).x, view0: { ...this.view }, moved: false };
            } else if (this.pointers.size === 2) {
                const [a, b] = [...this.pointers.values()];
                this.drag = null;
                this.pinch = { dist0: Math.max(10, Math.abs(a.x - b.x)), time: this.timeAt((a.x + b.x) / 2), view0: { ...this.view } };
                this.setHover(null);
            }
        });
        c.addEventListener("pointermove", (e) => {
            if (!ready()) return;
            const p = pos(e);
            if (this.pointers.has(e.pointerId)) this.pointers.set(e.pointerId, p);
            if (this.pinch && this.pointers.size === 2) {
                const [a, b] = [...this.pointers.values()];
                const dist = Math.max(10, Math.abs(a.x - b.x));
                const length0 = this.pinch.view0.end - this.pinch.view0.start;
                const newLength = (length0 * this.pinch.dist0) / dist;
                const ratio = (this.pinch.time - this.pinch.view0.start) / length0;
                this.view = this.clamp(this.pinch.time - ratio * newLength, newLength);
                this.draw();
            } else if (this.drag) {
                const dx = p.x - this.drag.x0;
                if (!this.drag.moved && Math.abs(dx) > 4) {
                    this.drag.moved = true;
                    this.host.classList.add("is-dragging");
                }
                if (this.drag.moved) {
                    const { view0 } = this.drag;
                    const length = view0.end - view0.start;
                    this.view = this.clamp(view0.start - (dx / (this.plot.right - this.plot.left)) * length, length);
                    this.hoverX = e.pointerType === "mouse" ? p.x : null;
                    this.draw();
                }
            } else if (e.pointerType === "mouse") {
                this.setHover(p.x);
            }
        });
        const end = (e) => {
            if (this.drag && !this.drag.moved && e.type === "pointerup" && e.pointerType !== "mouse") {
                // Toucher sans glisser : affiche les valeurs à cet endroit
                this.setHover(pos(e).x);
            }
            this.pointers.delete(e.pointerId);
            if (this.pointers.size < 2) this.pinch = null;
            if (this.pointers.size === 0) this.drag = null;
            this.host.classList.remove("is-dragging");
        };
        c.addEventListener("pointerup", end);
        c.addEventListener("pointercancel", end);
        c.addEventListener("pointerleave", (e) => {
            if (e.pointerType === "mouse" && !this.drag) this.setHover(null);
        });
        c.addEventListener(
            "wheel",
            (e) => {
                if (!ready()) return;
                const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? this.width : 1;
                if (e.ctrlKey || e.metaKey) {
                    e.preventDefault();
                    this.zoomAround(this.timeAt(pos(e).x), Math.exp(Math.max(-1, Math.min(1, e.deltaY * unit * 0.01))));
                } else if (Math.abs(e.deltaX) > Math.abs(e.deltaY) || e.shiftKey) {
                    e.preventDefault();
                    const delta = (Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY) * unit;
                    this.panBy((delta / (this.plot.right - this.plot.left)) * (this.view.end - this.view.start));
                }
            },
            { passive: false },
        );
        c.addEventListener("dblclick", () => this.setWindow(this.windowMs));
        c.addEventListener("keydown", (e) => {
            if (!ready()) return;
            const length = this.view.end - this.view.start;
            const center = this.view.start + length / 2;
            const actions = {
                ArrowLeft: () => this.panBy(-length * 0.1),
                ArrowRight: () => this.panBy(length * 0.1),
                "+": () => this.zoomAround(center, 0.8),
                "=": () => this.zoomAround(center, 0.8),
                "-": () => this.zoomAround(center, 1.25),
                0: () => this.setWindow(this.windowMs),
            };
            const action = actions[e.key];
            if (action) {
                e.preventDefault();
                action();
            }
        });
    }
}
