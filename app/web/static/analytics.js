// Mesure d'audience de la version web : Umami auto-hébergé sur stats.lemarc.fr.
//
// Sans cookie ni stockage dans le navigateur, adresse IP non conservée. Le script est
// chargé après le premier rendu : s'il est bloqué ou hors ligne, l'app fonctionne pareil.
// Les évènements émis avant son chargement sont mis en attente. Désactivé hors de la
// production pour ne pas fausser les chiffres pendant le développement.
//
// Suivi automatique désactivé : l'URL contient l'identifiant de l'alerte (#alert/…), on
// envoie nous-mêmes une page vue par écran avec une URL stable (voir SCREEN_URLS).

const UMAMI_SCRIPT = "https://stats.lemarc.fr/script.js";
const WEBSITE_ID = "57fdff3c-febb-409e-8006-184473bfdbb8";

const SCREEN_URLS = { graph: "/", alerts: "/alerts", alert_detail: "/alert" };

const ENABLED = location.hostname === "sofia.lemarc.fr";

const pending = [];

function umami() {
    return typeof window.umami?.track === "function" ? window.umami : null;
}

function track(...args) {
    if (!ENABLED) return;
    const tracker = umami();
    if (tracker) tracker.track(...args);
    else if (pending.length < 50) pending.push(args);
}

/** Évènement personnalisé (ex. pwa_install). */
export function logEvent(name, data) {
    track(name, data);
}

/** Écran affiché (onglet Graphique, Alertes, détail d'une alerte) : une page vue. */
export function logScreen(screen) {
    const url = SCREEN_URLS[screen] ?? `/${screen}`;
    track((props) => ({ ...props, url, title: `Sofia – ${screen}` }));
}

export function initAnalytics() {
    if (!ENABLED) return;
    const script = document.createElement("script");
    script.src = UMAMI_SCRIPT;
    script.defer = true;
    script.dataset.websiteId = WEBSITE_ID;
    script.dataset.autoTrack = "false";
    script.dataset.domains = "sofia.lemarc.fr";
    script.addEventListener("load", () => {
        const tracker = umami();
        if (tracker) for (const args of pending.splice(0)) tracker.track(...args);
    });
    document.head.append(script);
}
