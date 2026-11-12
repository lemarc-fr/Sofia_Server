// Textes de l'app (res/values/strings.xml) : en anglais seulement, comme les apps Android et iOS.
// Les dates suivent la langue du navigateur.

const STRINGS = {
    en: {
        app_name: "Sofia Wind Farm",
        description: "Live generation of the Sofia offshore wind farm",
        tab_graph: "Graph",
        tab_remit: "Alerts",
        action_back: "Back",
        action_refresh: "Refresh",
        dismiss_error: "Dismiss error",
        loading: "Loading…",

        title_graph: "Sofia Generation",
        mw_value: "{0} MW",
        gauge_capacity: "{0}% of {1} MW",
        gauge_data_timestamp: "Power committed\n{0}",
        timestamp_today: "today at {0}",
        chart_subtitle: "Actual generation is reported with 7 days delay.",
        chart_hint: "Drag to move · Ctrl + wheel or pinch to zoom · Double-click to reset",
        dataset_weather: "Wind speed",
        dataset_pn: "Committed",
        dataset_b1610: "Actual",
        error_unable_to_refresh_data: "Unable to refresh data.",
        chart_empty_title: "No data",
        chart_empty_message: "Nothing to display for this period",

        time_window_24h: "24h",
        time_window_7d: "1w",
        time_window_1m: "1m",
        time_window_6m: "6m",
        time_window_all: "All",

        gb_share_subtitle: "of the UK committed wind power generation",
        gb_empty: "No data yet.",

        remit_last_update: "Updated at {0}",
        remit_no_alerts: "No active alerts",
        remit_available_now: "Available now",
        remit_out_of: "of {0} MW",
        error_unable_to_refresh_remit: "Unable to refresh alerts.",
        remit_detail_available: "Capacity",
        remit_detail_start: "Start",
        remit_detail_end: "End",
        remit_detail_related_info: "Additional information",
        remit_section_current: "Ongoing",
        remit_section_upcoming: "Upcoming",
        remit_type_planned: "Planned",
        remit_type_unplanned: "Unplanned",
        remit_all_units: "All units",
        remit_unit: "Unit {0}",
        remit_available_of: "{0} / {1} MW available",
        remit_available: "{0} MW available",
        remit_available_unknown: "Available capacity unknown",
        remit_until: "until {0}",
        remit_no_end: "no end date",
        remit_starts: "starts {0}",
        remit_profile_caption: "Available capacity over time",
        remit_profile_now: "now",
        remit_profile_normal: "Normal {0} MW",
        remit_in_hours: { one: "in {0} h", other: "in {0} h" },
        remit_in_days: { one: "in {0} day", other: "in {0} days" },
        remit_not_found: "This alert is no longer active.",

        install_action: "Install",
        install_title: "Install the app",
        install_message: "Add Sofia to your home screen: opens full screen and keeps the last data offline.",
        install_later: "Not now",
        install_ios_title: "Install on iPhone or iPad",
        install_ios_step_share: "Tap the Share button in the browser toolbar.",
        install_ios_step_add: "Choose “Add to Home Screen”.",
        install_ios_step_confirm: "Tap “Add”: Sofia appears with your other apps.",
        install_ios_close: "Close",
        offline_notice: "Offline · showing the last data received",

        footer_disclaimer: "Private project, not affiliated with any company.",
        footer_sources: "Contains BMRS data © Elexon Limited. Weather data by Open-Meteo.com.",
        footer_api: "API",
    },
};

const preferred = (navigator.languages && navigator.languages[0]) || navigator.language || "en";
export const LANG = "en";
export const LOCALE = preferred;

const pluralRules = new Intl.PluralRules(LOCALE);

function fill(template, args) {
    return template.replace(/\{(\d+)\}/g, (_, i) => String(args[Number(i)]));
}

/** Texte traduit ; {0}, {1}… remplacés par les arguments. */
export function t(key, ...args) {
    const value = STRINGS.en[key] ?? key;
    return fill(typeof value === "string" ? value : value.other, args);
}

/** Pluriel (`plurals` Android) : t("remit_in_days", n) choisit one / other. */
export function tPlural(key, count) {
    const forms = STRINGS.en[key];
    return fill(forms[pluralRules.select(count)] ?? forms.other, [count]);
}

// ── Formats de date, dans le fuseau du navigateur ─────────────────────────────

const pad = (n) => String(n).padStart(2, "0");
const weekdayShort = new Intl.DateTimeFormat(LOCALE, { weekday: "short" });
const monthShort = new Intl.DateTimeFormat(LOCALE, { month: "short" });

/** "HH:mm" */
export function clock(ms) {
    const d = new Date(ms);
    return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** "dd/MM" */
export function dayMonth(ms) {
    const d = new Date(ms);
    return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}`;
}

/** "MM/yy" */
export function monthYear(ms) {
    const d = new Date(ms);
    return `${pad(d.getMonth() + 1)}/${pad(d.getFullYear() % 100)}`;
}

/** "EEE" : "mer." / "Wed" */
export function weekday(ms) {
    return weekdayShort.format(new Date(ms));
}

/** "d MMM" : "22 oct." / "22 Oct" */
export function dayMonthShort(ms) {
    const d = new Date(ms);
    return `${d.getDate()} ${monthShort.format(d)}`;
}

/** "EEE d MMM HH:mm" : "mer. 22 oct. 18:00" (alertDate de AlertCard.kt). */
export function alertDate(ms) {
    return `${weekday(ms)} ${dayMonthShort(ms)} ${clock(ms)}`;
}

export function isSameLocalDay(a, b) {
    const da = new Date(a);
    const db = new Date(b);
    return da.getFullYear() === db.getFullYear() && da.getMonth() === db.getMonth() && da.getDate() === db.getDate();
}

/** Entier sans séparateur de milliers, comme le %d des chaînes Android. */
export function int(value) {
    return String(Math.round(value));
}

const percentFormat = new Intl.NumberFormat(LOCALE, { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/** "12,3 %" / "12.3 %" */
export function percent1(value) {
    return `${percentFormat.format(value)} %`;
}

// ── Heure de Paris (graphique et jauge, comme l'app Android) ─────────────────
//
// L'app affiche l'heure de Paris suivie de « CET », quel que soit le fuseau de l'appareil.
// Comme sur Android, « CET » est écrit en dur, y compris en heure d'été (CEST).

export const PARIS_LABEL = "CET";
const parisParts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Paris",
    hourCycle: "h23",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
});

/** Écart de Paris sur UTC à l'instant `ms`, en millisecondes. */
function parisOffset(ms) {
    const p = Object.fromEntries(parisParts.formatToParts(new Date(ms)).map((x) => [x.type, x.value]));
    const wall = Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second);
    return wall - Math.floor(ms / 1000) * 1000;
}

/** Date dont les champs UTC (getUTCHours…) sont l'heure murale de Paris à l'instant `ms`. */
export function parisWall(ms) {
    return new Date(ms + parisOffset(ms));
}

/** Instant correspondant à une heure murale de Paris (champs UTC de `wallMs`). */
export function fromParisWall(wallMs) {
    const guess = wallMs - parisOffset(wallMs);
    return wallMs - parisOffset(guess);
}

const weekdayShortUtc = new Intl.DateTimeFormat(LOCALE, { weekday: "short", timeZone: "UTC" });
const monthShortUtc = new Intl.DateTimeFormat(LOCALE, { month: "short", timeZone: "UTC" });

/** Formats de l'axe X (AxisTimeFormat de ProductionChartContent.kt), en heure de Paris. */
export const parisFormats = {
    /** « HH:mm CET » */
    hours: (ms) => {
        const d = parisWall(ms);
        return `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} ${PARIS_LABEL}`;
    },
    /** « EEE HH:mm CET » */
    dayHours: (ms) => {
        const d = parisWall(ms);
        return `${weekdayShortUtc.format(d)} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} ${PARIS_LABEL}`;
    },
    /** « dd/MM HH:00 CET » */
    datesWithHours: (ms) => {
        const d = parisWall(ms);
        return `${pad(d.getUTCDate())}/${pad(d.getUTCMonth() + 1)} ${pad(d.getUTCHours())}:00 ${PARIS_LABEL}`;
    },
    /** « dd/MM » */
    dates: (ms) => {
        const d = parisWall(ms);
        return `${pad(d.getUTCDate())}/${pad(d.getUTCMonth() + 1)}`;
    },
};

/** « Wed 22 Oct 18:00 CET » (infobulle du graphique). */
export function parisDateTime(ms) {
    const d = parisWall(ms);
    return `${weekdayShortUtc.format(d)} ${d.getUTCDate()} ${monthShortUtc.format(d)} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} ${PARIS_LABEL}`;
}

/** Jauge : « today at 2 PM CET » si la donnée date d'aujourd'hui (à Paris), sinon « 17/10 14:30 CET ». */
export function gaugeTimestamp(ms) {
    if (ms == null) return "—";
    const d = parisWall(ms);
    const today = parisWall(Date.now());
    if (d.getUTCFullYear() === today.getUTCFullYear() && d.getUTCMonth() === today.getUTCMonth() && d.getUTCDate() === today.getUTCDate()) {
        const h = d.getUTCHours();
        return t("timestamp_today", `${h % 12 === 0 ? 12 : h % 12} ${h < 12 ? "AM" : "PM"} ${PARIS_LABEL}`);
    }
    return `${pad(d.getUTCDate())}/${pad(d.getUTCMonth() + 1)} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} ${PARIS_LABEL}`;
}
