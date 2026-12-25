http://localhost:8000/openapi.json

Version web de l'app : http://localhost:8000/ (fichiers dans app/web/static, servis par app/web).

La page d'accueil est une application web installable (PWA) : manifeste
`app/web/static/manifest.webmanifest`, icônes PNG 192 / 512 / maskable (celle de l'app Android), et service worker
`app/web/static/sw.js` servi à la racine (`/sw.js`) pour que sa portée couvre la page.
Le service worker interroge toujours le réseau d'abord ; hors ligne, il rend la page et les
dernières réponses de l'API gardées en cache. Le bouton « Installer » apparaît quand le
navigateur le permet (Chrome, Edge, Android) ; sur iPhone et iPad, il explique
« Partager → Sur l'écran d'accueil ». L'installation exige HTTPS (ou localhost).


## Hébergement sur Vercel + Neon

Le même code tourne sur le Raspberry Pi (`agsi:app`, SQLite, APScheduler) et sur Vercel (`index.py`,
Postgres, collecte toutes les 30 min par Vercel Schedules, voir `vercel.json` et `app/serverless.py`).

1. **Neon** : créer un projet dans la région Frankfurt (la même que `regions` dans `vercel.json`) et
   copier l'URL de connexion « pooled ».
2. **Copier la base** sans arrêter le service, sur le Raspberry Pi, dans le dossier de Sofia :

       .venv/bin/python -c "import sqlite3; sqlite3.connect('sofia.db').backup(sqlite3.connect('/tmp/sofia-copy.db'))"

3. **Transférer**, depuis un PC avec les dépendances installées (relançable, ne modifie pas la copie) :

       $env:DATABASE_URL = "postgresql://…"
       python -m app.db.transfer sofia-copy.db

   Étape obligatoire : elle crée les tables et reprend l'historique du vent, que la collecte ne
   retélécharge que sur 7 jours.
4. **Vercel** : importer le dépôt et définir pour Production `DATABASE_URL` et `CRON_SECRET` (chaîne
   aléatoire d'au moins 16 caractères). Un changement de `CRON_SECRET` demande un redéploiement.
5. **Vérifier** sur l'adresse `.vercel.app` : `/`, `/pn/date-range`, puis les exécutions de `collect`.
6. **Domaine** : ajouter `sofia.lemarc.fr` au projet Vercel, puis changer le DNS.

Quotas gratuits : l'API garde ses réponses 30 min dans le CDN (6 h pour `/quality` et `/visual`) et
redirige les bornes `time_from` / `time_to` vers la demi-heure ronde, sinon chaque requête des apps
relirait tout l'historique dans Neon (5 Go par mois).

`SOFIA_UMAMI_URL` (ex. `https://…/api/send`) active les statistiques de l'API, coupées par défaut sur Vercel.

Tests sur Postgres : `TEST_DATABASE_URL=postgresql://… pytest` (**la base est vidée** à chaque test).
