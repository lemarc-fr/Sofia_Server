// Textes de l'app (res/values/strings.xml et res/values-fr/strings.xml), langue du navigateur.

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
        gauge_data_timestamp: "Data from {0}",
        gauge_data_today: "Data from today, {0}",
        chart_title: "Chart",
        chart_hint: "Drag to move · Ctrl + wheel or pinch to zoom · Double-click to reset",
        dataset_weather: "Weather",
        dataset_pn: "Committed",
        dataset_b1610: "Actual production",
        error_unable_to_refresh_data: "Unable to refresh data.",
        chart_empty_title: "No data",
        chart_empty_message: "Nothing to display for this period",

        time_window_6h: "6h",
        time_window_24h: "24h",
        time_window_48h: "48h",
        time_window_7d: "7d",
        time_window_1m: "1m",
        time_window_3m: "3m",
        time_window_all: "All",

        next_days_title: "Next 14 days",
        next_days_subtitle: "Planned availability",
        next_days_empty: "No forecast yet.",
        next_days_label: "{0} · {1} MW",
        gb_context_title: "GB context",
        gb_share_label: "Sofia share in GB wind production",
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
    fr: {
        app_name: "Parc éolien Sofia",
        description: "Production en direct du parc éolien offshore Sofia",
        tab_graph: "Graphique",
        tab_remit: "Alertes",
        action_back: "Retour",
        action_refresh: "Actualiser",
        dismiss_error: "Fermer l'erreur",
        loading: "Chargement…",

        title_graph: "Puissance délivrée par Sofia",
        mw_value: "{0} MW",
        gauge_capacity: "{0} % de {1} MW",
        gauge_data_timestamp: "Donnée du {0}",
        gauge_data_today: "Donnée d'aujourd'hui, {0}",
        chart_title: "Courbe",
        chart_hint: "Glisser pour se déplacer · Ctrl + molette ou pincer pour zoomer · Double-clic pour revenir",
        dataset_weather: "Météo",
        dataset_pn: "Engagée",
        dataset_b1610: "Production réelle",
        error_unable_to_refresh_data: "Impossible d'actualiser les données.",
        chart_empty_title: "Aucune donnée",
        chart_empty_message: "Rien à afficher sur cette période",

        time_window_6h: "6h",
        time_window_24h: "24h",
        time_window_48h: "48h",
        time_window_7d: "7j",
        time_window_1m: "1 mois",
        time_window_3m: "3 mois",
        time_window_all: "Tout",

        next_days_title: "14 prochains jours",
        next_days_subtitle: "Disponibilité prévue",
        next_days_empty: "Pas encore de prévision.",
        next_days_label: "{0} · {1} MW",
        gb_context_title: "Contexte Grande-Bretagne",
        gb_share_label: "Part de Sofia dans l'énergie éolienne du Royaume-Uni",
        gb_empty: "Pas encore de données.",

        remit_last_update: "Mis à jour à {0}",
        remit_no_alerts: "Aucune alerte en cours",
        remit_available_now: "Disponible maintenant",
        remit_out_of: "sur {0} MW",
        error_unable_to_refresh_remit: "Impossible d'actualiser les alertes.",
        remit_detail_available: "Capacité",
        remit_detail_start: "Début",
        remit_detail_end: "Fin",
        remit_detail_related_info: "Informations complémentaires",
        remit_section_current: "En cours",
        remit_section_upcoming: "À venir",
        remit_type_planned: "Planifié",
        remit_type_unplanned: "Imprévu",
        remit_all_units: "Toutes les unités",
        remit_unit: "Unité {0}",
        remit_available_of: "{0} / {1} MW disponibles",
        remit_available: "{0} MW disponibles",
        remit_available_unknown: "Capacité disponible inconnue",
        remit_until: "jusqu'au {0}",
        remit_no_end: "sans date de fin",
        remit_starts: "début {0}",
        remit_profile_caption: "Capacité disponible au fil du temps",
        remit_profile_now: "maintenant",
        remit_profile_normal: "Normale {0} MW",
        remit_in_hours: { one: "dans {0} h", other: "dans {0} h" },
        remit_in_days: { one: "dans {0} jour", other: "dans {0} jours" },
        remit_not_found: "Cette alerte n'est plus active.",

        install_action: "Installer",
        install_title: "Installer l'application",
        install_message: "Ajoutez Sofia à votre écran d'accueil : plein écran, et les dernières données restent consultables hors ligne.",
        install_later: "Plus tard",
        install_ios_title: "Installer sur iPhone ou iPad",
        install_ios_step_share: "Touchez le bouton Partager dans la barre du navigateur.",
        install_ios_step_add: "Choisissez « Sur l'écran d'accueil ».",
        install_ios_step_confirm: "Touchez « Ajouter » : Sofia apparaît avec vos autres apps.",
        install_ios_close: "Fermer",
        offline_notice: "Hors ligne · dernières données reçues",

        footer_disclaimer: "Projet privé, sans lien avec aucune entreprise.",
        footer_sources: "Contient des données BMRS © Elexon Limited. Météo : Open-Meteo.com.",
        footer_api: "API",
    },
};

const preferred = (navigator.languages && navigator.languages[0]) || navigator.language || "en";
export const LANG = preferred.toLowerCase().startsWith("fr") ? "fr" : "en";
export const LOCALE = LANG === "fr" ? "fr-FR" : preferred;

const pluralRules = new Intl.PluralRules(LOCALE);

function fill(template, args) {
    return template.replace(/\{(\d+)\}/g, (_, i) => String(args[Number(i)]));
}

/** Texte traduit ; {0}, {1}… remplacés par les arguments. */
export function t(key, ...args) {
    const value = STRINGS[LANG][key] ?? STRINGS.en[key] ?? key;
    return fill(typeof value === "string" ? value : value.other, args);
}

/** Pluriel (`plurals` Android) : t("remit_in_days", n) choisit one / other. */
export function tPlural(key, count) {
    const forms = STRINGS[LANG][key];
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
