# Données et scénarios de test OliveConnect

Ce jeu d’essai couvre les 41 cas de la matrice de traçabilité et les scénarios décrits dans le dossier TP. Il utilise une base locale séparée et des données fictives préfixées `DÉMO`. Il ne modifie pas la base réelle.

## Démarrer l’environnement isolé

Depuis la racine du projet dans PowerShell :

```powershell
$env:OLIVECONNECT_DB = (Join-Path (Get-Location) '.audit-tp\usecase-demo.sqlite3')
$env:HOST = '127.0.0.1'
$env:PORT = '8090'
$env:DEMO_MODE = '0'
.\.venv\bin\python.exe scripts\seed_usecase_demo.py
.\.venv\bin\python.exe -m backend.server
```

Ouvrir ensuite `http://127.0.0.1:8090`. Garder ce terminal ouvert pendant l’essai. Cette base n’est pas un mode de démonstration sans connexion : chaque profil doit se connecter avec son compte.

Pour repartir de zéro, arrêter le serveur, puis supprimer **uniquement** `.audit-tp\usecase-demo.sqlite3`, `.audit-tp\usecase-demo.sqlite3-shm` et `.audit-tp\usecase-demo.sqlite3-wal`, puis relancer les deux commandes Python ci-dessus.

## Comptes de démonstration

À la première exécution, le script crée un mot de passe aléatoire commun aux comptes de test et l’affiche dans le terminal. Il faut le conserver pour les essais. Une nouvelle exécution renouvelle ce mot de passe. N’utilisez pas ces comptes pour de vraies données.

| Acteur | Compte | Données associées |
|---|---|---|
| Administrateur | `wilden@example.demo` | Approbation, comptes, paramètres, XML et rapports |
| Agricultrice | `rahma@example.demo` | Trois vergers, demandes de récolte, alertes et notifications |
| Responsable de collecte | `alaa@example.demo` | File d’examen, tournées, affectations et indicateurs |
| Chef d’équipe | `sofiane@example.demo` | Tournée planifiée, active et terminée; saisie terrain |
| Responsable logistique | `mouna@example.demo` | Ouvriers, tracteurs, bennes, matériel et calendrier |
| Responsable du pressoir | `hichem@example.demo` | Benne en route, réception enregistrée et capacité |
| Agricultrice | `sana@example.demo` | Deux vergers de maturités différentes |
| Agriculteur | `nabil@example.demo` | Deux vergers de maturités différentes |

Tous les comptes de démonstration sont actifs dans cette base isolée. Les autres demandes de création de compte sont fictives et marquées « en attente ».

## Jeux de données préparés

| Donnée | Exemple prêt à utiliser | Résultat à vérifier |
|---|---|---|
| Verger et parcelle | `DÉMO · Verger El Amal`, propriétaire Rahma, 3,8 ha, variété Chemlali, maturité 44 % | La carte montre un polygone rural coloré; sélectionner la parcelle ouvre sa variété, maturité et statut. |
| Maturité | Parcelles avec scores 28 %, 44 %, 58 %, 69 %, 78 %, 88 % et 93 % | La couleur évolue avec le score; les filtres variétés et maturité réduisent la liste. |
| Récoltes | Demandes fictives de 600 à 1 140 kg, en attente, validées ou planifiées | L’agriculteur ne voit que ses récoltes; le responsable les examine et décide. |
| Tournée planifiée | `DÉMO UI — tournée planifiée`, prévue demain, équipe Sofiane | Date, chef et ressources affectées sont visibles au calendrier et à la tournée. |
| Tournée en cours | `DÉMO UI — tournée en cours`, date du jour | Sofiane peut enregistrer une entrée de 520 kg; la benne reste « en route ». |
| Tournée terminée | `DÉMO UI — tournée terminée`, date d’hier | Historique de 980 kg; réception moulin 965,5 kg, qualité de démonstration « Extra vierge ». |
| Ressources | Ouvrier, tracteur, benne 1 200 kg, filets, équipement en maintenance | Tester l’affectation, les conflits de calendrier, le stock et le blocage des ressources indisponibles. |
| Alerte | Ravageurs sur El Amal et maturité proche du seuil sur Oliviers du Nord | Le responsable ajoute une intervention ou déclenche une collecte urgente; l’historique et notification sont visibles. |
| Capacité moulin | `DÉMO · Pressoir de Sfax`, 9 000 kg pour les 30 prochains jours | La capacité est visible au pressoir et peut être communiquée aussi par XML. |
| Échanges XML | Importations météo, maturité, référentiels et capacité; validation récolte/alerte; export bilan | Ouvrir **Échanges XML**, contrôler statut, type, fichier, message et possibilité de relance quand disponible. |

Les limites des parcelles et les coordonnées sont **illustratives**, pas des relevés cadastraux. Les flux météo, capteur, pressoir et IA sont simulés par des exemples; aucun service externe en direct n’est appelé par ce jeu de données.

## Les 41 cas d’utilisation à parcourir

Utiliser le compte de l’acteur indiqué, réaliser les actions nominales du dossier TP, puis vérifier le résultat attendu. Pour le scénario alternatif, essayer le cas d’erreur décrit dans la dernière colonne. Les numéros correspondent à `docs/use-case-traceability.md`.

| # | Cas / acteur | Donnée de test et résultat nominal | Vérification alternative |
|---:|---|---|---|
| 1 | S’authentifier — tous les profils | Connecter Rahma, Alaa puis Wilden; chaque rôle ouvre ses menus. | Mauvais mot de passe; observer le refus puis le verrouillage selon le seuil configuré. |
| 2 | Demander l’inscription — visiteur | Créer une demande avec un rôle non administrateur; elle apparaît « en attente ». | Réutiliser le même courriel ou soumettre une adresse invalide. |
| 3 | Gérer les comptes et droits — Wilden | Examiner la demande, approuver/refuser, modifier un rôle et l’accès d’un compte. | Essayer de désactiver le dernier administrateur ou de modifier son propre rôle. |
| 4 | Enregistrer les vergers — Rahma | Ajouter un verger avec nom, coordonnées GPS, superficie, variété et arbres. | Réutiliser un nom de verger ou envoyer une superficie nulle. |
| 5 | Déclarer une récolte — Rahma | Choisir El Amal, type planifié, date future et 650 kg estimés. | Date passée, verger absent ou quantité invalide. |
| 6 | Consulter les collectes prévues — Rahma | Voir ses demandes avec date, verger, volume et état. | Comparer avec Sana : ses récoltes privées ne doivent pas apparaître. |
| 7 | Modifier une collecte — Rahma | Modifier date/quantité avant démarrage; le responsable reçoit la mise à jour. | Tenter de modifier après démarrage de la tournée. |
| 8 | Annuler une collecte — Rahma | Annuler une demande planifiée; confirmer l’action et vérifier que les ressources se libèrent. | Tenter d’annuler une demande dont la tournée est démarrée. |
| 9 | Suivre récoltes et alertes — Rahma | Ouvrir Suivi, Récoltes et Alertes; observer les états et l’avancement de sa tournée. | Se connecter comme autre agriculteur et vérifier le cloisonnement. |
| 10 | Examiner les demandes — Alaa | Ouvrir la file; voir demande, verger, date, volume et maturité. | Vérifier l’écran quand la file filtrée ne contient aucune demande. |
| 11 | Valider une demande — Alaa | Approuver une demande en attente; vérifier statut et notification du propriétaire. | Refuser sans motif, puis avec un motif; le motif doit être demandé/traçable. |
| 12 | Planifier une tournée — Alaa | Choisir une demande approuvée, une date future et Sofiane; créer une tournée. | Date passée ou demande non approuvée. |
| 13 | Vérifier la maturité — Alaa | Contrôler une demande liée à un verger à 44 % puis une à 93 %. | Vérifier qu’une maturité basse signale un avertissement et demande une décision explicite. |
| 14 | Affecter les ressources — Alaa | Affecter ouvrier, tracteur, benne et filets à la tournée planifiée. | Affecter une ressource déjà utilisée en même temps. |
| 15 | Vérifier la disponibilité — Alaa | Consulter le calendrier pour les ressources disponibles à la date prévue. | Tenter d’affecter l’équipement marqué en maintenance ou un stock insuffisant. |
| 16 | Gérer les ouvriers — Mouna | Créer/modifier un ouvrier et son intervalle de disponibilité. | Quantité invalide ou suppression d’une ressource affectée. |
| 17 | Gérer les tracteurs — Mouna | Créer/modifier un tracteur avec immatriculation et disponibilité. | Immatriculation manquante ou période qui chevauche une réservation. |
| 18 | Gérer les bennes — Mouna | Créer/modifier une benne avec capacité positive. | Capacité nulle/négative ou suppression d’une benne liée à une tournée. |
| 19 | Gérer le matériel — Mouna | Créer/modifier le stock de filets; passer l’équipement démo en maintenance. | Quantité négative ou suppression d’un équipement encore affecté. |
| 20 | Gérer le calendrier des ressources — Mouna | Consulter les dates et créer un bloc d’indisponibilité. | Plage de dates invalide ou chevauchement avec une tournée. |
| 21 | Mettre à jour l’avancement — Sofiane | Démarrer la tournée planifiée puis la marquer terminée. | Tenter de terminer une tournée non démarrée ou non affectée. |
| 22 | Enregistrer les données de récolte — Sofiane | Sur la tournée en cours, enregistrer 520 kg avec DEMO-BIN-01. | Volume au-delà de la capacité de la benne; observer l’avertissement. |
| 23 | Mettre à jour le statut du verger — Sofiane | Pour un verger de la tournée attribuée, sélectionner « En cours », puis « Terminé ». | Mettre à jour un verger non attribué à sa tournée. |
| 24 | Confirmer la réception d’une benne — Hichem | Confirmer la benne de la tournée terminée et vérifier l’horodatage. | Reconfirmer la même benne ou fournir un identifiant inconnu. |
| 25 | Enregistrer poids et qualité — Hichem | Enregistrer 965,5 kg et « Extra vierge » pour la benne reçue. | Essayer d’enregistrer avant réception ou avec poids invalide. |
| 26 | Communiquer la capacité — Hichem | Ajouter une capacité manuelle avec période; vérifier le calendrier du pressoir. | Période inversée ou capacité négative; comparer ensuite l’exemple XML. |
| 27 | Signaler une alerte — Rahma | Déclarer « ravageurs » pour El Amal; confirmer description et position du verger. | Choisir un verger d’un autre agriculteur ou coordonnées hors plage. |
| 28 | Traiter une alerte — Alaa | Ajouter une intervention, puis consulter l’historique et la notification de Rahma. | Tenter de clôturer une alerte déjà traitée. |
| 29 | Consulter notifications — utilisateur connecté | Ouvrir les messages puis marquer le message de récolte comme lu. | Tenter de lire/modifier une notification appartenant à un autre compte. |
| 30 | Consulter carte publique — visiteur | Ouvrir Carte; choisir un verger public et lire maturité/variété/récolte. | Utiliser Plan si le fond satellite est indisponible; seules les parcelles publiques restent visibles. |
| 31 | Gérer carte interactive — rôles autorisés | Filtrer par maturité/variété, changer fond, sélectionner une parcelle; voir le détail. | Mettre à jour une récolte depuis un rôle non autorisé. |
| 32 | Informations générales — visiteur | Consulter présentation, rôles et contact sans connexion. | Vérifier qu’aucune information privée de propriétaire n’est affichée. |
| 33 | Aide en ligne — visiteur/utilisateur | Poser une question sur l’inscription ou démarrer la visite guidée. | Couper l’accès IA/configuration; les guides écrits doivent rester accessibles. |
| 34 | Tableau de bord — profils connectés | Voir indicateurs; Alaa choisit la période et exporte le bilan. | Sélectionner une période vide; vérifier le message d’absence de données. |
| 35 | Valider XML par XSD — Wilden/Alaa | Dans Échanges XML, coller `samples/recolte.xml` et valider type `harvest`. | Retirer un attribut obligatoire ou changer `type="planned"` en valeur inconnue. |
| 36 | Importer référentiels XML — Wilden | Importer `samples/referentiels.xml` dans la base de démonstration si aucun code conflictuel; vérifier variété, verger, ressources et pressoir. | Courriel propriétaire absent, code ressource dupliqué ou XML non conforme. |
| 37 | Fournir météo XML — service simulé | Importer `samples/meteo.xml` pour le verger de démonstration. | Température/pluie invalide ou référence du verger inconnue. |
| 38 | Fournir maturité XML — capteur simulé | Importer `samples/maturite.xml`; contrôler le score actualisé sur la carte. | Score supérieur à 1 ou date XML incorrecte. |
| 39 | Fournir capacité XML — système du pressoir simulé | Importer `samples/capacite.xml`; voir la capacité et sa période. | Date de fin antérieure à la date de début. |
| 40 | Superviser échanges XML — Wilden | Ouvrir journaux; vérifier imports, validations et exports déjà préparés. | Sélectionner `DÉMO references-retry.xml` et utiliser Relancer après vérification du propriétaire et des données. |
| 41 | Paramétrer le système — Wilden | Modifier seuil de maturité, verrouillage de connexion et rétention des notifications. | Valeur hors limites ou type de paramètre non autorisé. |

## Fichiers XML disponibles

| Fichier | Schéma | Usage |
|---|---|---|
| `samples/referentiels.xml` | `schemas/referentiels.xsd` | Référentiels, verger, parcelles, ressources et pressoir |
| `samples/meteo.xml` | `schemas/meteo.xsd` | Pluie et température |
| `samples/maturite.xml` | `schemas/maturite.xsd` | Score de maturité |
| `samples/capacite.xml` | `schemas/capacite.xsd` | Capacité du moulin |
| `samples/recolte.xml` | `schemas/recolte.xsd` | Validation XML de demande de récolte |
| `samples/alerte.xml` | `schemas/alerte.xsd` | Validation XML d’alerte verger |
| `samples/bilan-campagne.xml` | `schemas/bilan-campagne.xsd` | Exemple de bilan exporté |

`tests/test_workflows.py` et `tests/test_usecase_matrix.py` exercent également les variantes nominales et alternatives au niveau API. Les appels à l’IA y sont simulés; l’authentification et les autorisations sont vérifiées avec des comptes temporaires.
