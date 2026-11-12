http://localhost:8000/openapi.json

Version web de l'app : http://localhost:8000/ (fichiers dans app/web/static, servis par app/web).

La page d'accueil est une application web installable (PWA) : manifeste
`app/web/static/manifest.webmanifest`, icônes PNG 192 / 512 / maskable (celle de l'app Android), et service worker
`app/web/static/sw.js` servi à la racine (`/sw.js`) pour que sa portée couvre la page.
Le service worker interroge toujours le réseau d'abord ; hors ligne, il rend la page et les
dernières réponses de l'API gardées en cache. Le bouton « Installer » apparaît quand le
navigateur le permet (Chrome, Edge, Android) ; sur iPhone et iPad, il explique
« Partager → Sur l'écran d'accueil ». L'installation exige HTTPS (ou localhost).
