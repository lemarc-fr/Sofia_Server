// Mesure d'audience de la version web (Google Analytics via Firebase, projet sofia-927c5).
//
// Le SDK est importé dynamiquement depuis gstatic après le premier rendu : s'il est bloqué
// (bloqueur de publicité, hors ligne…), l'app fonctionne exactement pareil. Les évènements
// émis avant la fin du chargement sont mis en attente. Désactivé hors de la production pour
// ne pas fausser les chiffres pendant le développement.

const SDK = "https://www.gstatic.com/firebasejs/13.3.0";

// Configuration web Firebase : identifiants publics par conception (pas des secrets).
const FIREBASE_CONFIG = {
    apiKey: "AIzaSyCc0VrgX-LS_oXhluNdW00u9GsTTbUcWdY",
    authDomain: "sofia-927c5.firebaseapp.com",
    projectId: "sofia-927c5",
    storageBucket: "sofia-927c5.firebasestorage.app",
    messagingSenderId: "435686182364",
    appId: "1:435686182364:web:0b09caa43aba7ce395d319",
    measurementId: "G-YP3K9MBLY3",
};

const ENABLED = location.hostname === "sofia.lemarc.fr";

let send = null; // (name, params) => void, une fois le SDK prêt
const pending = [];

export function logEvent(name, params = {}) {
    if (!ENABLED) return;
    if (send) send(name, params);
    else if (pending.length < 50) pending.push([name, params]);
}

/** Écran affiché (onglet Graphique, Alertes, détail d'une alerte). */
export function logScreen(screen) {
    logEvent("screen_view", { firebase_screen: screen, firebase_screen_class: screen });
}

export async function initAnalytics() {
    if (!ENABLED) return;
    try {
        const [{ initializeApp }, fa] = await Promise.all([
            import(`${SDK}/firebase-app.js`),
            import(`${SDK}/firebase-analytics.js`),
        ]);
        if (!(await fa.isSupported())) return;
        const analytics = fa.getAnalytics(initializeApp(FIREBASE_CONFIG));
        send = (name, params) => fa.logEvent(analytics, name, params);
        for (const [name, params] of pending.splice(0)) send(name, params);
    } catch (error) {
        console.info("Analytics unavailable", error);
    }
}
