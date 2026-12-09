# Déployer OliveConnect et garder la démo disponible

Le dépôt contient `render.yaml`, qui configure un service Render pour l’application Python, active HTTPS pour les cookies et stocke SQLite sur un disque persistant. Le service est prévu sur une offre payante Render, car les services gratuits ne prennent pas en charge un disque persistant et peuvent s’arrêter après une période sans trafic.

## Première mise en ligne

1. Ouvrir Render et choisir **New → Blueprint**.
2. Connecter le dépôt GitHub `wildenkhadraoui/oliveconnect-app`, branche `main`, puis lancer la synchronisation de `render.yaml`.
3. Au prompt `GEMINI_API_KEY`, saisir la clé dans Render. Ne jamais la mettre dans Git, dans ce fichier ou dans `render.yaml`.
4. Attendre que le service `oliveconnect-demo` affiche **Live**, puis ouvrir l’adresse `onrender.com` fournie par Render.
5. Dans le Shell du service Render, exécuter une seule fois :

   ```sh
   python scripts/seed_usecase_demo.py
   ```

   Le script prépare les comptes, parcelles rurales illustratives, récoltes, tournées, ressources et exemples XML. Il affiche un mot de passe temporaire aléatoire commun aux comptes fictifs. Le conserver en lieu sûr. Une nouvelle exécution réinitialise ce mot de passe.

Comptes préparés : `wilden@example.demo`, `rahma@example.demo`, `alaa@example.demo`, `sofiane@example.demo`, `mouna@example.demo`, `hichem@example.demo`, `sana@example.demo` et `nabil@example.demo`. Utiliser le mot de passe temporaire affiché par le script. Ce sont des profils de démonstration, à ne pas utiliser pour de vraies données.

## Mises à jour et conservation

Les prochains commits poussés sur `main` seront déployés par Render. Le disque `/var/data` garde la base SQLite entre redémarrages et déploiements. La base locale, les sauvegardes, `.env` et le dossier `.audit-tp` sont exclus de Git : ils restent sur l’ordinateur et ne remplacent pas la base du site.

Les parcelles du jeu d’essai ont des limites illustratives près de Chaal; elles ne représentent pas des mesures cadastrales.
