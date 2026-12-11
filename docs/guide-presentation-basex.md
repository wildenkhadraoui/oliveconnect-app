# Guide de démonstration OliveConnect avec BaseX

Ce guide sert à présenter les 41 cas d’utilisation, leurs scénarios nominaux et alternatifs, et les données BaseX associées. Les comptes et données sont destinés à la démonstration locale.

## 1. Démarrer après l’arrêt du PC

1. Ouvrir VS Code puis **Terminal → New Terminal**.
2. Aller à la racine du projet :

   ```powershell
   cd "C:\Users\user\Documents\Codex\2026-12-05\files-mentioned-by-the-user-les\oliveconnect"
   ```

3. Démarrer BaseX et OliveConnect :

   ```powershell
   .\scripts\start_demo.bat
   ```

4. Garder ce terminal ouvert. Attendre les lignes `Connexion BaseX réussie` et `OliveConnect prêt sur http://127.0.0.1:8081`.
5. Dans Edge, ouvrir `http://127.0.0.1:8081`. Pour la base, ouvrir un deuxième onglet sur `http://127.0.0.1:8984/dba/`.
6. Si le serveur BaseX est déjà lancé, ne pas le relancer : démarrer seulement l’application selon le message du terminal. À la fermeture, `Ctrl+C` arrête l’application; si Windows demande `Terminate batch job (Y/N)?`, répondre `Y`.

La fenêtre **Échanges XML** de l’application est distincte de BaseX DBA : la première importe/valide des fichiers XML; DBA sert à examiner les documents persistés. Le mot de passe DBA reste dans le `.env` local (`BASEX_USER`, `BASEX_PASSWORD`) et ne doit pas être publié.

## 2. Comptes locaux de démonstration

Mot de passe de démonstration commun : `123456789123`.

| Acteur | Adresse de connexion |
|---|---|
| Administrateur | `wildenkhadraoui199@gmail.com` |
| Responsable de collecte | `alaa123@gmail.com` |
| Agricultrice | `rahma@example.demo` |
| Agriculteur | `nabil@example.demo` |
| Agricultrice | `sana@example.demo` |
| Chef d’équipe récolte | `sofiane@example.demo` |
| Responsable logistique | `mouna@example.demo` |
| Responsable du pressoir | `hichem@example.demo` |

Tous ces comptes ont été vérifiés actifs dans la base locale au dernier contrôle. Si le mot de passe ne marche plus après une remise à zéro, vérifier le compte depuis **Comptes**; ne pas écrire le mot de passe dans GitHub.

## 3. Vérifier la base pendant la présentation

Dans BaseX DBA, ouvrir l’éditeur de requêtes, coller une requête ci-dessous et cliquer **Run**. Le compte indiqué dans le nom de la base est `oliveconnect`.

```xquery
db:list()
```

Collections courantes :

```xquery
db:get('oliveconnect', 'users')/*
db:get('oliveconnect', 'registration_requests')/*
db:get('oliveconnect', 'orchards')/*
db:get('oliveconnect', 'harvests')/*
db:get('oliveconnect', 'tours')/*
db:get('oliveconnect', 'resources')/*
db:get('oliveconnect', 'assignments')/*
db:get('oliveconnect', 'alerts')/*
db:get('oliveconnect', 'notifications')/*
db:get('oliveconnect', 'maturity_measurements')/*
db:get('oliveconnect', 'weather_measurements')/*
db:get('oliveconnect', 'mill_deliveries')/*
db:get('oliveconnect', 'mill_capacities')/*
db:get('oliveconnect', 'xml_exchanges')/*
```

Les noms exacts peuvent varier pour certaines collections auxiliaires. Pour les retrouver, utiliser `db:list()` puis `db:get('oliveconnect','NOM_AFFICHE')`. Exemples de recherche ciblée :

```xquery
db:get('oliveconnect', 'orchards')/*[@id = '1']
db:get('oliveconnect', 'maturity_measurements')/*[@orchardId = '1']
db:get('oliveconnect', 'harvests')/*[@id = '1']
```

Les données enregistrées apparaissent en documents XML : les attributs décrivent l’objet, et les références (`ownerId`, `orchardId`, `harvestRef`, etc.) relient les objets. Une consultation seule ne modifie rien; une création, validation, affectation, import ou changement d’état ajoute ou met à jour les documents concernés.

## 4. Données préparées

- Sept vergers fictifs `DÉMO`, avec parcelles cartographiées près de Sfax. Les limites sont illustratives, pas cadastrales.
- Les dernières mesures de maturité sont distribuées entre les stades faible, croissance, proche du seuil et prêt. La couleur suit le rapport entre la mesure et le seuil optimal de la variété.
- Récoltes en attente, validées, planifiées et terminées; tournées planifiée, en cours et terminée.
- Ressources d’essai dont `DEMO-BIN-01` (capacité 1 200 kg); un équipement d’essai est en maintenance pour vérifier les refus.
- Les flux météo, capteur et pressoir sont des exemples/imports XML, pas des connexions physiques à un capteur ou à une machine.

Sur la carte, toucher un polygone de parcelle pour montrer variété, mesure, seuil variétal et statut de récolte. Tester aussi les filtres, puis **Plan** si les tuiles satellite ne chargent pas.

## 5. Les 41 cas d’utilisation

Pour chaque cas, faire le parcours nominal, prendre une capture après le résultat, puis essayer le parcours alternatif et prendre une seconde capture. Nommer les captures `UC-01-nominal.png`, `UC-01-alternatif.png`, etc. Les emplacements de menus peuvent varier légèrement selon le rôle.

| # | Cas, acteur, écran et scénario nominal | Alternative à montrer | Vérification BaseX / code | Phrase simple pour le professeur |
|---:|---|---|---|---|
| 1 | **S’authentifier — tous.** Visiteur → Se connecter; saisir un compte actif; vérifier le tableau de bord propre au rôle. | Mauvais mot de passe : message de refus; refaire avec le bon mot de passe. | `users`, sessions; `backend/basex_identity.py`, `backend/api.py` (`/api/auth/login`). | « Le serveur vérifie le mot de passe haché et donne accès aux fonctions du rôle. » |
| 2 | **Demander l’inscription — visiteur.** Créer un compte; choisir un rôle; envoyer le formulaire. | Réutiliser l’e-mail ou omettre un champ requis : la demande est refusée. | `registration_requests`; `frontend/app.js`, `backend/api.py` (`/api/register`). | « Une inscription publique crée une demande en attente, elle n’active pas directement le compte. » |
| 3 | **Gérer comptes et droits — administrateur.** Comptes → ouvrir une demande → approuver; puis changer un rôle/accès. | Tenter de désactiver le dernier administrateur actif : l’action est bloquée. | `users`, `registration_requests`, `notifications`; `backend/basex_identity.py`, route `/api/admin/users`. | « L’administrateur valide les demandes et attribue les droits; les protections évitent de bloquer l’administration. » |
| 4 | **Enregistrer les vergers — agriculteur.** Vergers → Nouveau verger → saisir nom, position, surface, variété et parcelle → enregistrer. | Nom déjà utilisé ou surface invalide : erreur de validation. | `orchards`; `backend/api.py` (`/api/orchards`), `backend/basex_domain.py`. | « Le verger et ses parcelles sont enregistrés ensemble et associés à leur propriétaire. » |
| 5 | **Déclarer une récolte — agriculteur.** Récoltes → nouvelle demande → choisir son verger, type, date future et quantité → envoyer. | Date passée ou quantité invalide : la demande n’est pas créée. | `harvests`, `notifications`; route `/api/harvests`. | « La demande commence en attente de décision et le responsable est averti. » |
| 6 | **Consulter les collectes prévues — agriculteur.** Récoltes → voir date, verger, quantité et état. | Se connecter avec Sana : les demandes privées de Rahma n’apparaissent pas. | Lecture de `harvests`; `backend/basex_domain.py`, filtrage par `ownerId`. | « Chaque agriculteur ne consulte que ses propres demandes. » |
| 7 | **Modifier une collecte — agriculteur.** Ouvrir une demande non démarrée → Modifier la date ou quantité → enregistrer. | Après le démarrage de la tournée, vérifier que la modification est refusée. | Mise à jour `harvests` et notification; `/api/harvests/{id}`. | « Une demande modifiable retourne en examen pour que la collecte soit revalidée. » |
| 8 | **Annuler une collecte prévue — agriculteur.** Ouvrir une demande pas encore démarrée → Annuler → confirmer. | Une récolte déjà en cours ne peut pas être annulée par ce parcours. | Statut dans `harvests`, lien dans `tours`/`assignments`; route annulation. | « L’annulation met à jour l’état et libère les ressources si la tournée n’a pas commencé. » |
| 9 | **Suivre récoltes et alertes — agriculteur.** Ouvrir Récoltes, Alertes et Suivi; comparer états et progression. | Se connecter avec un autre agriculteur pour vérifier l’isolation des données. | `harvests`, `alerts`, `tours`; routes de consultation filtrées par propriétaire. | « Le suivi rassemble l’avancement sans exposer les données d’un autre agriculteur. » |
| 10 | **Examiner les demandes — responsable de collecte.** Récoltes → file d’attente → ouvrir une demande et vérifier verger, date, volume et maturité. | Appliquer un filtre sans résultat. | Lecture `harvests`, `orchards`, `maturity_measurements`; route de file d’examen. | « Le responsable dispose des informations nécessaires avant de décider. » |
| 11 | **Valider une demande — responsable de collecte.** Ouvrir une demande en attente → Valider; vérifier le statut et la notification. | Refuser avec un motif; essayer aussi sans motif. | Mise à jour `harvests`, historique et `notifications`. | « Chaque décision est enregistrée et communiquée à l’agriculteur. » |
| 12 | **Planifier une tournée — responsable de collecte.** Choisir une récolte validée, date future, équipe, puis créer la tournée. | Date passée ou demande non validée : refus. | `tours`, liens de récolte, notifications; routes `/api/tours`. | « Une tournée regroupe des demandes validées avec une date et une équipe. » |
| 13 | **Vérifier la maturité — responsable de collecte.** Sur la planification, cliquer Vérifier la maturité; comparer un verger peu mûr et un prêt. | Sans dérogation, essayer de planifier sous le seuil; vérifier l’avertissement. | Lecture `maturity_measurements`, `varieties`, réglage de seuil; `/api/maturity/check`. | « Le système compare la mesure au seuil optimal de la variété avant la collecte. » |
| 14 | **Affecter les ressources — responsable de collecte.** Tournées → tournée planifiée → Affecter; sélectionner ouvrier, tracteur, benne et matériel disponibles. | Choisir une ressource déjà affectée à une autre tournée simultanée. | `assignments`, `resources`; `backend/basex_domain.py` (`assign_resources`). | « L’affectation vérifie que les ressources existent et sont disponibles à cette date. » |
| 15 | **Vérifier la disponibilité — responsable de collecte.** Tournées/Calendrier → choisir date et ressources → vérifier le résultat. | Essayer la benne déjà réservée ou l’équipement en maintenance. | `resources`, `assignments`, blocs de calendrier; route de disponibilité. | « Le contrôle empêche les doubles réservations et les ressources indisponibles. » |
| 16 | **Gérer les ouvriers — responsable logistique.** Ressources → Ouvriers → Ajouter, modifier la disponibilité, enregistrer. | Supprimer un ouvrier déjà affecté; l’application doit protéger les références. | `resources` (type ouvrier); routes de ressources. | « Les ouvriers sont gérés comme des ressources avec une disponibilité vérifiable. » |
| 17 | **Gérer les tracteurs — responsable logistique.** Ressources → Tracteurs → ajouter avec immatriculation et dates. | Omettre l’immatriculation ou créer un chevauchement. | `resources` (type tracteur), `assignments`. | « Le tracteur a un identifiant propre et ne peut pas être réservé deux fois au même moment. » |
| 18 | **Gérer les bennes — responsable logistique.** Ressources → Bennes → ajouter une capacité positive; modifier une benne existante. | Capacité nulle/négative ou suppression d’une benne affectée. | `resources` (type benne et capacité), liens de tournée. | « La capacité de la benne est contrôlée et sert ensuite à vérifier le poids récolté. » |
| 19 | **Gérer le matériel — responsable logistique.** Ressources → Matériel → ajouter/modifier le stock; passer l’équipement d’essai en maintenance. | Stock négatif ou suppression d’un matériel encore affecté. | `resources`; champs quantité, état, disponibilité. | « Le stock et l’état du matériel déterminent s’il peut être affecté. » |
| 20 | **Gérer le calendrier par ressource — responsable logistique.** Calendrier → sélectionner ressource → créer une indisponibilité datée. | Fin avant début ou chevauchement avec une tournée. | `resource_blocks` ou collection équivalente listée par `db:list()`, `assignments`. | « Le calendrier regroupe les tournées et les périodes où une ressource est bloquée. » |
| 21 | **Mettre à jour l’avancement — chef d’équipe.** Tournées → tournée qui lui est affectée → Démarrer, puis Terminer. | Essayer de terminer une tournée qui n’a pas démarré ou qui ne lui appartient pas. | `tours`, historique, notifications; route de transition de tournée. | « Le chef d’équipe fait avancer la tournée selon les transitions autorisées. » |
| 22 | **Enregistrer les données de récolte — chef d’équipe.** Suivi → tournée en cours → saisir quantité et choisir `DEMO-BIN-01` → enregistrer. | Dépasser la capacité de 1 200 kg : vérifier l’avertissement/refus. | `harvest_entries` ou récolte, `resources`, affectations; route de saisie terrain. | « La quantité est associée à la tournée et contrôlée par la capacité de la benne. » |
| 23 | **Mettre à jour le statut d’un verger — chef d’équipe.** Carte → choisir un verger lié à sa tournée → passer à En cours puis Terminé. | Tenter de modifier un verger non lié à sa tournée. | `orchards`/statut de récolte et `tours`; autorisation de rôle. | « Le chef d’équipe ne peut mettre à jour que le terrain de sa tournée. » |
| 24 | **Confirmer la réception d’une benne — responsable du pressoir.** Pressoir → benne arrivée → Confirmer la réception. | Confirmer une seconde fois ou entrer un identifiant inconnu. | `mill_deliveries`/réception; route moulin. | « La réception crée un état horodaté qui autorise la saisie du poids réel. » |
| 25 | **Enregistrer poids et qualité — responsable du pressoir.** Après réception, saisir poids réel et qualité, puis enregistrer. | Essayer avant réception ou saisir un poids invalide. | `mill_deliveries`, `mill_weights` ou document de livraison associé. | « Le pressoir conserve le poids réellement reçu et son classement qualité. » |
| 26 | **Communiquer la capacité — responsable du pressoir.** Pressoir → capacité → saisir quantité et période → enregistrer. | Période inversée ou capacité négative. | `mill_capacities`; contrôle des dates et quantités. | « La capacité publiée permet d’anticiper le volume que le pressoir peut traiter. » |
| 27 | **Signaler une alerte — agriculteur.** Alertes → nouvelle alerte → choisir son verger, type et description → envoyer. | Choisir un verger d’un autre propriétaire ou laisser la description invalide. | `alerts`, `notifications`; route `/api/alerts`. | « L’alerte est rattachée au verger et transmise au responsable. » |
| 28 | **Traiter les alertes — responsable de collecte.** Alertes → ouvrir → ajouter une action → marquer traitée. | Tenter de retraiter une alerte déjà clôturée. | `alerts`, historique d’actions, `notifications`. | « L’historique indique ce qui a été fait et l’agriculteur reçoit la mise à jour. » |
| 29 | **Consulter les notifications — utilisateur connecté.** Notifications → ouvrir un message → le marquer comme lu. | Tenter d’accéder à une notification d’un autre compte. | `notifications` (destinataire et indicateur lu). | « Chaque utilisateur reçoit et marque ses propres notifications. » |
| 30 | **Consulter la carte publique — visiteur.** Carte des vergers → toucher une parcelle; afficher maturité, variété et statut de récolte. | Changer Satellite/Plan ou filtrer; seuls les vergers publics apparaissent. | Lecture publique de `orchards`, `plots`, `maturity_measurements`, récoltes. | « La carte publique montre les parcelles partagées sans révéler les informations privées du propriétaire. » |
| 31 | **Gérer la carte interactive — responsable/agriculteur/chef.** Filtrer par maturité, variété et statut; changer le fond; sélectionner le polygone. | Agriculteur : essayer une action réservée au chef/collecteur. | Lecture `orchards`, mesures, récoltes et parcelles; `frontend/app.js` (`mapView`, `mapMaturityColor`). | « Chaque polygone est coloré selon sa maturité par rapport au seuil variétal; le clic affiche le détail. » |
| 32 | **Consulter les informations générales — visiteur.** La coopérative → parcourir présentation et informations publiques. | Vérifier que les informations d’autres comptes ne sont pas visibles. | Aucune écriture BaseX; lecture des pages publiques. | « Les visiteurs peuvent comprendre le service sans se connecter. » |
| 33 | **Demander l’aide en ligne — visiteur/utilisateur.** Aide → poser une question; lancer aussi la visite guidée. | Si l’IA n’est pas configurée, vérifier que les guides écrits restent utilisables. | Conversations si activées; `/api/help/chat`; clé IA reste côté serveur dans `.env`. | « L’aide utilise le service configuré ou propose les guides écrits en secours. » |
| 34 | **Consulter le tableau de bord — profils connectés.** Tableau de bord → comparer les indicateurs du rôle; Alaa change la période. | Choisir une période sans activité. | Agrégation en lecture de récoltes, tournées, alertes et pressoir. | « Le tableau de bord calcule des indicateurs à partir des données opérationnelles. » |
| 35 | **Valider un XML par XSD — admin/responsable.** Échanges XML → choisir le type de `samples/recolte.xml` → Valider avec XSD → Traiter. | Retirer un champ obligatoire ou modifier une valeur d’énumération. | `xml_exchanges` ou journal de validation; `backend/xml_service.py`, `schemas/recolte.xsd`. | « Le XSD vérifie la structure et les valeurs avant toute importation. » |
| 36 | **Importer les référentiels XML — administrateur.** Échanges XML → Référentiels → choisir `samples/referentiels.xml` → importer. | Dans une copie de test, remplacer le propriétaire par un e-mail inconnu : l’import doit signaler l’erreur. | `varieties`, `orchards`, `plots`, `resources`, capacités; `schemas/referentiels.xsd`. | « L’import valide les références puis met à jour les données BaseX liées. » |
| 37 | **Fournir la météo XML — flux simulé.** Échanges XML → Météo → choisir `samples/meteo.xml` → importer. | Date, pluie ou température invalide : validation rejetée. | `weather_measurements`, journal XML; `schemas/meteo.xsd`. | « Les mesures météo importées apparaissent sur la carte et restent identifiées comme source XML. » |
| 38 | **Fournir la maturité XML — capteur simulé.** Échanges XML → Maturité → importer `samples/maturite.xml`; vérifier la valeur sur Carte. | Score supérieur à 1 ou verger inconnu : rejet XSD/référence. | `maturity_measurements`, dernière mesure de l’orchard; `schemas/maturite.xsd`. | « La nouvelle mesure devient la valeur affichée et peut changer la couleur du verger. » |
| 39 | **Fournir la capacité XML — pressoir simulé.** Échanges XML → Capacité → importer `samples/capacite.xml`. | Date de fin antérieure au début ou quantité invalide. | `mill_capacities`, journal XML; `schemas/capacite.xsd`. | « Le système du pressoir transmet sa capacité par un document validé. » |
| 40 | **Superviser les imports/exports XML — administrateur.** Échanges XML → consulter les journaux → générer un rapport de campagne. | Importer un fichier invalide puis vérifier l’état d’échec dans le journal. | `xml_exchanges`, document/rapport généré; `backend/xml_service.py`, XSD du rapport. | « L’administrateur garde une trace des validations, imports et exports. » |
| 41 | **Paramétrer le système — administrateur.** Paramètres → changer le seuil et une durée → enregistrer. | Saisir un seuil hors de 0–1 ou une durée négative. | `settings`; route `/api/admin/settings`. | « Les règles sont enregistrées dans BaseX et utilisées par les contrôles suivants. » |

## 6. Où se trouve le code

| Zone | Fichier à montrer dans VS Code |
|---|---|
| Routes HTTP et droits d’accès | `backend/api.py` |
| Opérations métier et lectures composées BaseX | `backend/basex_domain.py` |
| Connexion, collections, identifiants et séquences BaseX | `backend/basex_db.py` |
| Comptes, inscriptions, sessions, notifications et journaux | `backend/basex_identity.py` |
| Classes métier Python | `backend/models.py` |
| Lecture/écriture XML, validation et XSD | `backend/xml_service.py`, `schemas/*.xsd` |
| Interface, boutons, filtres et couleurs de carte | `frontend/app.js`, `frontend/styles.css` |
| Liste des cas d’utilisation et correspondance | `docs/use-case-traceability.md`, `docs/uml-xml-mapping.md` |
| Tests automatisés | `tests/test_basex.py`, `tests/test_usecase_matrix.py`, `tests/test_workflows.py`, `tests/test_xml_samples.py` |

## 7. Ordre conseillé devant le professeur

1. Visiteur : carte publique, détail d’un verger, informations générales, inscription en attente.
2. Administrateur : approuver la demande, montrer le rôle et l’état actif; ouvrir ensuite le journal XML.
3. Agriculteur : enregistrer/consulter un verger, déclarer puis suivre une récolte, signaler une alerte.
4. Responsable de collecte : examiner et décider, vérifier la maturité, planifier la tournée et affecter des ressources.
5. Responsable logistique : montrer ressources et calendrier; bloquer une ressource pour démontrer le cas alternatif.
6. Chef d’équipe : démarrer la tournée et enregistrer la quantité récoltée.
7. Responsable du pressoir : confirmer la réception, saisir poids/qualité et capacité.
8. Revenir à la carte et au tableau de bord; ouvrir BaseX DBA pour montrer les documents XML ajoutés ou modifiés.

Après chaque action importante, prendre la capture de l’écran de résultat et, dans l’onglet DBA, celle du document XML concerné. Ne jamais inclure le `.env` ou les secrets dans une capture ou dans GitHub.

## État des modifications et vérification

Le correctif de code est publié dans le commit `7b10524` sur `xml-basex` (`backend/basex_db.py`, `samples/referentiels.xml`, `tests/test_basex.py`). Les données de maturité d’essai mises à jour sont dans la base BaseX locale, ignorée par Git. Les 98 tests automatisés ont réussi avec BaseX sur un port temporaire. Le contrôle HTTP a obtenu `200` pour l’accueil et `/api/map`, avec sept vergers répartis sur quatre stades de maturité. Les ports par défaut sont réservés dans l’environnement Codex; sur ton PC, lance `scripts/start_demo.bat` et vérifie l’adresse locale affichée dans le terminal.
