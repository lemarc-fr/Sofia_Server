// Regroupement des avis REMIT et disponibilité par unité (RemitGrouping.kt, computeUnitStatuses).

import { SOFIA_BMUS, SOFIA_MAX_CAPACITY_MW, parseApiInstant } from "./api.js";

const HOUR = 3_600_000;
const DAY = 24 * HOUR;
const truncateToHour = (ms) => (ms === null ? null : Math.floor(ms / HOUR) * HOUR);

export function effectiveAvailableMw(notice) {
    if (notice.availableCapacityMw != null) return notice.availableCapacityMw;
    const n = notice.normalCapacityMw;
    const u = notice.unavailableCapacityMw;
    return n != null && u != null ? n - u : null;
}

/** « T_SOFOW-11 » → « 11 ». */
export function unitNumber(bmuId) {
    return bmuId.slice(bmuId.lastIndexOf("-") + 1).replace(/^T_/, "");
}

const sumOrNull = (values) => (values.some((v) => v == null) ? null : values.reduce((a, b) => a + b, 0));

/** Un avis seul, ou le même événement déclaré sur toutes les unités du parc. */
function makeGroup(key, phase, notices, isFarmWide) {
    const first = notices[0];
    const starts = notices.map((n) => n.eventStartTime).filter((t) => t !== null);
    const ends = notices.map((n) => n.eventEndTime);
    return {
        key,
        phase,
        notices,
        isFarmWide,
        first,
        title: first.cause || first.messageHeading || first.eventType,
        start: starts.length ? Math.min(...starts) : null,
        end: ends.some((t) => t === null) ? null : Math.max(...ends),
        availableMw: sumOrNull(notices.map(effectiveAvailableMw)),
        normalMw: sumOrNull(notices.map((n) => n.normalCapacityMw)),
    };
}

const byBmu = (a, b) => a.first.bmuId.localeCompare(b.first.bmuId);
const orMax = (t) => (t === null ? Infinity : t);
const compare = (x, y) => (x < y ? -1 : x > y ? 1 : 0);

/**
 * Avis en vigueur d'abord, puis avis à venir. Les avis terminés sont écartés. Un événement présent
 * sur toutes les [units] devient un seul groupe ; une perturbation partielle garde un avis par carte.
 */
export function groupRemits(notices, now, units = SOFIA_BMUS) {
    const inScope = notices.filter((n) => n.eventEndTime === null || n.eventEndTime >= now);
    const buckets = new Map();
    for (const notice of inScope) {
        const phase = notice.eventStartTime !== null && notice.eventStartTime > now ? "upcoming" : "current";
        const start = phase === "upcoming" ? truncateToHour(notice.eventStartTime) : null;
        const key = JSON.stringify([phase, notice.unavailabilityType, notice.cause, truncateToHour(notice.eventEndTime), start]);
        if (!buckets.has(key)) buckets.set(key, { phase, notices: [] });
        buckets.get(key).notices.push(notice);
    }

    const groups = [];
    for (const { phase, notices: grouped } of buckets.values()) {
        const sorted = [...grouped].sort((a, b) => a.bmuId.localeCompare(b.bmuId));
        const bmus = new Set(sorted.map((n) => n.bmuId));
        const farmWide = units.length > 1 && units.every((u) => bmus.has(u));
        if (farmWide) {
            groups.push(makeGroup(sorted.map((n) => n.id).join("-"), phase, sorted, true));
        } else {
            for (const n of sorted) groups.push(makeGroup(String(n.id), phase, [n], false));
        }
    }

    const current = groups
        .filter((g) => g.phase === "current")
        .sort((a, b) => (b.isFarmWide - a.isFarmWide) || byBmu(a, b) || compare(orMax(a.end), orMax(b.end)));
    const upcoming = groups
        .filter((g) => g.phase === "upcoming")
        .sort((a, b) => compare(orMax(a.start), orMax(b.start)) || (b.isFarmWide - a.isFarmWide) || byBmu(a, b));
    return { current, upcoming, noticeCount: groups.reduce((sum, g) => sum + g.notices.length, 0) };
}

/** `outage_profile` (JSON `[{startTime, endTime, capacity}]`) ; liste vide si absent ou illisible. */
export function parseOutageProfile(json) {
    if (!json || !json.trim()) return [];
    let items;
    try {
        items = JSON.parse(json);
    } catch {
        return [];
    }
    if (!Array.isArray(items)) return [];
    return items
        .map((item) => ({
            start: parseApiInstant(item?.startTime),
            end: parseApiInstant(item?.endTime),
            capacityMw: item?.capacity,
        }))
        .filter((s) => s.start !== null && s.end !== null && typeof s.capacityMw === "number")
        .sort((a, b) => a.start - b.start);
}

/** Profil du groupe : somme des profils de chaque unité, palier par palier ; vide si une unité n'en a pas. */
export function groupOutageProfile(group) {
    const profiles = group.notices.map((n) => parseOutageProfile(n.outageProfile));
    if (profiles.length === 0 || profiles.some((p) => p.length === 0)) return [];
    if (profiles.length === 1) return profiles[0];
    const bounds = [...new Set(profiles.flat().flatMap((s) => [s.start, s.end]))].sort((a, b) => a - b);
    const steps = [];
    for (let i = 0; i + 1 < bounds.length; i++) {
        const from = bounds[i];
        const capacities = profiles.map((p) => p.find((s) => s.start <= from && s.end > from)?.capacityMw);
        if (capacities.every((c) => c != null)) {
            steps.push({ start: from, end: bounds[i + 1], capacityMw: capacities.reduce((a, b) => a + b, 0) });
        }
    }
    return steps;
}

/** Délai avant le début d'un avis : en heures sous 24 h, sinon en jours calendaires. */
export function startsIn(start, now) {
    const duration = start - now;
    if (duration < DAY) return { hours: Math.max(1, Math.ceil(duration / HOUR)) };
    const a = new Date(now);
    const b = new Date(start);
    const days = Math.round(
        (Date.UTC(b.getFullYear(), b.getMonth(), b.getDate()) - Date.UTC(a.getFullYear(), a.getMonth(), a.getDate())) / DAY,
    );
    return { days: Math.max(1, days) };
}

const isInEffectAt = (n, t) => (n.eventStartTime === null || n.eventStartTime <= t) && (n.eventEndTime === null || n.eventEndTime >= t);

/** Disponibilité par unité à l'instant [now] (sans avis → pleine capacité nominale). */
export function computeUnitStatuses(notices, now) {
    const nominal = SOFIA_MAX_CAPACITY_MW / SOFIA_BMUS.length;
    const units = SOFIA_BMUS.map((bmuId) => {
        const active = notices.filter((n) => n.bmuId === bmuId && isInEffectAt(n, now));
        const normal = active.map((n) => n.normalCapacityMw).find((v) => v != null) ?? nominal;
        const available = active.map(effectiveAvailableMw).filter((v) => v != null);
        const availableMw = available.length ? Math.min(...available) : normal;
        const fraction = normal > 0 ? Math.min(1, Math.max(0, availableMw / normal)) : 1;
        return { bmuId, normalMw: normal, availableMw, fraction, hasNotice: active.length > 0 };
    });
    return {
        units,
        totalAvailable: units.reduce((sum, u) => sum + u.availableMw, 0),
        totalNormal: units.reduce((sum, u) => sum + u.normalMw, 0),
    };
}
