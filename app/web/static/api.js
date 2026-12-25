// Appels à l'API du serveur (mêmes endpoints que SofiaApiService.kt), même origine.

export const SOFIA_MAX_CAPACITY_MW = 1400;
export const SOFIA_BMUS = ["T_SOFOW-11", "T_SOFOW-12", "T_SOFOW-21", "T_SOFOW-22"];
const HISTORY_START = "2026-04-01T00:00:00Z";

/** Les dates de l'API sont en UTC sans fuseau ("2026-10-12T00:00:00") : parseApiInstant. */
export function parseApiInstant(value) {
    const text = (value ?? "").trim();
    if (!text) return null;
    const hasZone = /([zZ]|[+-]\d\d:?\d\d)$/.test(text);
    const ms = Date.parse(hasZone ? text : `${text}Z`);
    return Number.isNaN(ms) ? null : ms;
}

async function getJson(path, params = {}) {
    const query = new URLSearchParams(params).toString();
    const response = await fetch(query ? `${path}?${query}` : path, { headers: { Accept: "application/json" } });
    if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
    return response.json();
}

/** Jusqu'à la fin de la demi-heure en cours : mêmes données, et une URL que le CDN peut garder. */
function historyRange() {
    const halfHour = 30 * 60 * 1000;
    const end = new Date(Math.ceil(Date.now() / halfHour) * halfHour);
    return { time_from: HISTORY_START, time_to: end.toISOString().replace(".000Z", "Z") };
}

/** Série triée { t: [ms], v: [valeur] } (GraphPoint, positionné à son début). */
function toSeries(entries, value) {
    const rows = entries
        .map((e) => [parseApiInstant(e.time_from), value(e)])
        .filter(([time]) => time !== null)
        .sort((a, b) => a[0] - b[0]);
    return { t: rows.map((r) => r[0]), v: rows.map((r) => r[1]) };
}

/** Production annoncée (PN), somme des 4 unités Sofia, en MW. */
export async function fetchProduction() {
    return toSeries(await getJson("/pn/total", historyRange()), (e) => e.level_mw);
}

/** Production réelle (B1610) en MWh par demi-heure. */
export async function fetchB1610() {
    return toSeries(await getJson("/b1610/total", historyRange()), (e) => e.quantity);
}

/** Vent à 120 m, en km/h. */
export async function fetchWeather() {
    return toSeries(await getJson("/weather", historyRange()), (e) => e.wind_speed);
}

/** Puissance utilisable prévue par jour (UOU2T14D) : [{ date: "YYYY-MM-DD", mw }]. */
export async function fetchUou() {
    const entries = await getJson("/uou2t14d/total");
    return entries
        .map((e) => ({ date: e.forecast_date, mw: e.output_usable }))
        .sort((a, b) => a.date.localeCompare(b.date));
}

/** Dernière demi-heure publiée de l'éolien et du solaire GB (AGWS), ou null. */
export async function fetchGbContext() {
    const latest = await getJson("/agws/latest");
    const timeFrom = parseApiInstant(latest.time_from);
    if (timeFrom === null) return null;
    return {
        timeFrom,
        windOffshoreMw: latest.wind_offshore_mw,
        windOnshoreMw: latest.wind_onshore_mw,
        solarMw: latest.solar_mw,
    };
}

/** Avis REMIT actifs des 4 unités, dédoublonnés, du plus récent au plus ancien (SofiaRemitRepository). */
export async function fetchRemits() {
    const lists = await Promise.all(
        SOFIA_BMUS.map((bmu) => getJson("/remit", { bmu_id: bmu, event_status: "Active", limit: 100, offset: 0 })),
    );
    const byId = new Map();
    for (const dto of lists.flat()) if (!byId.has(dto.id)) byId.set(dto.id, dto);
    return [...byId.values()]
        .map((dto) => ({
            id: dto.id,
            mrid: dto.mrid,
            bmuId: dto.bmu_id,
            unavailabilityType: dto.unavailability_type ?? "",
            eventType: dto.event_type ?? "",
            messageHeading: dto.message_heading ?? "",
            normalCapacityMw: dto.normal_capacity_mw,
            availableCapacityMw: dto.available_capacity_mw,
            unavailableCapacityMw: dto.unavailable_capacity_mw,
            eventStatus: dto.event_status,
            eventStartTime: parseApiInstant(dto.event_start_time),
            eventEndTime: parseApiInstant(dto.event_end_time),
            cause: dto.cause ?? "",
            relatedInformation: dto.related_information ?? "",
            publishTime: parseApiInstant(dto.publish_time),
            outageProfile: dto.outage_profile ?? "",
        }))
        .sort((a, b) => (b.publishTime ?? 0) - (a.publishTime ?? 0));
}
