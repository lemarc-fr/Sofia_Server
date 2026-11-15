// Installation de la version web (PWA) : service worker, bouton « Installer », état hors ligne.
//
// Chrome, Edge et Android proposent l'installation par l'évènement `beforeinstallprompt`.
// Safari sur iOS n'a pas d'invite : on explique « Partager → Sur l'écran d'accueil ».

import { t } from "./i18n.js";
import { logEvent } from "./analytics.js";

const DISMISSED_KEY = "sofia.install.dismissed";
const $ = (id) => document.getElementById(id);

/** Invite d'installation retenue en attendant le clic (Chrome, Edge, Android). */
let deferredPrompt = null;

function isStandalone() {
    return matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
}

/** iPhone, iPad (qui se présente comme un Mac tactile) : installation par le menu Partager. */
function isIos() {
    return /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

function canInstall() {
    return !isStandalone() && (deferredPrompt !== null || isIos());
}

function bannerDismissed() {
    try {
        return localStorage.getItem(DISMISSED_KEY) === "1";
    } catch {
        return false;
    }
}

function render() {
    const installable = canInstall();
    for (const button of document.querySelectorAll('[data-action="install"]')) button.hidden = !installable;
    $("install-banner").hidden = !installable || bannerDismissed();
}

async function install() {
    if (deferredPrompt) {
        const prompt = deferredPrompt;
        deferredPrompt = null;
        prompt.prompt();
        await prompt.userChoice.catch(() => null);
        render();
        return;
    }
    if (isIos()) $("install-help").showModal();
}

function dismissBanner() {
    try {
        localStorage.setItem(DISMISSED_KEY, "1");
    } catch {
        // Stockage indisponible (navigation privée) : le bandeau reviendra au prochain chargement
    }
    render();
}

function renderOffline() {
    $("offline-pill").hidden = navigator.onLine;
}

export function initPwa() {
    if ("serviceWorker" in navigator) {
        window.addEventListener("load", () => {
            navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch((error) => console.warn("Service worker", error));
        });
    }

    $("install-help-steps").replaceChildren(
        ...["install_ios_step_share", "install_ios_step_add", "install_ios_step_confirm"].map((key) => {
            const step = document.createElement("li");
            step.textContent = t(key);
            return step;
        }),
    );

    window.addEventListener("beforeinstallprompt", (event) => {
        // On garde l'invite pour la déclencher depuis notre bouton
        event.preventDefault();
        deferredPrompt = event;
        render();
    });
    window.addEventListener("appinstalled", () => {
        logEvent("pwa_install");
        deferredPrompt = null;
        render();
    });
    matchMedia("(display-mode: standalone)").addEventListener("change", render);

    for (const button of document.querySelectorAll('[data-action="install"]')) button.addEventListener("click", install);
    $("install-dismiss").addEventListener("click", dismissBanner);
    $("install-help-close").addEventListener("click", () => $("install-help").close());
    $("install-help").addEventListener("click", (event) => {
        // Clic sur le fond assombri
        if (event.target === event.currentTarget) event.currentTarget.close();
    });

    window.addEventListener("online", renderOffline);
    window.addEventListener("offline", renderOffline);
    // Filet de sécurité : l'évènement peut manquer si le réseau change pendant un chargement
    document.addEventListener("visibilitychange", renderOffline);
    setInterval(renderOffline, 10_000);

    render();
    renderOffline();
}
