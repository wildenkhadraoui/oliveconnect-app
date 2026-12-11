# Architecture BaseX d'OliveConnect

## Instance isolée et configuration

OliveConnect utilise une base BaseX nommée `oliveconnect`, sur `127.0.0.1:1984`. Son répertoire propre est `data/basex-instance`; il est ignoré par Git. Il ne partage donc pas les fichiers d'une autre installation BaseX de l'ordinateur. Le mot de passe est lu depuis `.env`, jamais depuis le code ou `.env.example`.

BaseX 13 a remplacé l'ancienne authentification MD5 par une poignée de main SHA-256 salée. `backend/basex_db.py` garde le client Python `BaseXClient` pour les opérations de protocole et adapte seulement cette authentification à BaseX 13. Les paramètres de requête sont transmis avec `bind()`; seules les clés de champ et collections contrôlées par le code entrent dans le texte XQuery.

## Collection, document, type XSD, classe Python

| Collection | Document exemple | Type XML de stockage | Classe métier |
|---|---|---|---|
| `users` | `users/12.xml` | `UtilisateurType` | `Utilisateur` |
| `sessions` | `sessions/<empreinte>.xml` | `SessionType` | `Session` |
| `orchards` | `orchards/3.xml` | `VergerStockeType` étend `VergerType` | `Verger` |
| `meta` | `meta/sequences.xml` | `SequencesType` | séquences d'identifiants |
| `settings` | `settings/settings.xml` | `SettingsType` | paramètres métier |
| `varieties` | `varieties/Chemlali.xml` | `VarieteType` | `Variete` |
| `harvests` | `harvests/7.xml` | `RecolteStockeeType` | Récolte et historique imbriqué |
| `alerts` | `alerts/4.xml` | `AlerteStockeeType` | Alerte et historique imbriqué |
| `tours` | `tours/5.xml` | `TourneeStockeeType` | Tournée, références de récolte et affectations |
| `resources` | `resources/TR-01.xml` | sous-type `OuvrierStockeType`, `TracteurStockeType`, `BenneStockeeType` ou `EquipementStockeType` | Ressource |
| `deliveries` | `deliveries/12.xml` | `LivraisonStockeeType` | Livraison |
| `weather_measurements` / `maturity_measurements` | document de mesure | `MesureMeteoStockeeType` / `MesureMaturiteStockeeType` | Mesures |

Les parcelles sont des éléments imbriqués dans leur verger, les affectations et récoltes dans leur tournée, et l'historique dans l'entité concernée. Cette composition évite les copies incohérentes entre plusieurs documents.

`schemas/storage/enregistrements.xsd` déclare des types nommés au contenu ouvert pour les historiques et documents internes. Les collections principales ont des schémas spécifiques ou réutilisent les types d'échange. Les règles métier restent à vérifier par les routes lors de leur migration.

`scripts/migrate_sqlite_to_basex.py` lit la source SQLite en lecture seule, range les parcelles sous leur verger, les récoltes et affectations sous leur tournée et les messages sous leur conversation. Il réutilise les chemins de documents afin qu'une relance remplace les documents existants au lieu de créer des doublons. Il ne supprime jamais le fichier SQLite source.

## Séquences, validation et atomicité

`meta/sequences.xml` garde un compteur positif par collection. `next_id()` incrémente le compteur avec une requête XQuery Update atomique. `put()` valide les documents associés à un schéma de stockage avant `db:put`. Une mise à jour XQuery lie le nom de base, le chemin et le texte XML comme variables externes.

BaseX protège les mises à jour d'une même requête comme une transaction. Les opérations qui mettent à jour plusieurs documents doivent donc être regroupées dans une requête XQuery Update unique; les routes métier seront migrées collection par collection.

`backend/xml_repository.py` convertit les dictionnaires Python en documents XML puis relit les documents comme objets UML et dictionnaires snake_case. L'allocation d'un identifiant et l'écriture d'un nouveau document passent dans une même mise à jour BaseX.

`backend/basex_identity.py` stocke les comptes, sessions, paramètres, demandes d'inscription, notifications et traces d'audit sous forme XML. `STORAGE_BACKEND=basex` active ces accès lors des tests. Cette option reste désactivée par défaut tant que toutes les routes métier de `api.py` ne sont pas migrées; l'application ne doit pas être lancée avec cette option avant la fin du portage.

Les routes de connexion/déconnexion, d'administration des comptes (création, rôle, activation), des paramètres, des demandes d'inscription et de leur validation par l'administrateur ont maintenant une branche BaseX. Les notifications personnelles sont aussi filtrées par utilisateur, marquées comme lues et purgées selon la durée de conservation configurée. Les scénarios BaseX correspondants créent leurs propres bases temporaires et vérifient l'activation après approbation, le verrouillage après échecs, la révocation des sessions lors d'un changement de rôle ou d'état, l'enregistrement des paramètres et la confidentialité des notifications.

La lecture de `/api/map`, de `/api/orchards` et de `/api/orchards/mine` lit les vergers et les documents liés dans BaseX. Les réponses gardent les champs attendus par la carte : propriétaire masqué au public, maturité mesurée, optimum de variété, état de récolte, parcelles et contours. Les routes de création d'un verger avec sa parcelle initiale, de changement de statut et de liste des chefs d'équipe utilisent aussi BaseX. Les tests vérifient les doublons, la visibilité publique et le fait qu'un agriculteur ne voit pas les vergers privés d'un autre compte.

La route de lecture des récoltes assemble les documents récolte, verger, compte utilisateur et tournée. Elle applique les mêmes limites d'accès : agriculteur propriétaire, chef d'équipe affecté, ou gestionnaire autorisé.

La création d'une demande de récolte valide et journalise le XML d'échange, puis ajoute la demande et son premier événement d'historique dans le document BaseX. La décision du responsable met à jour ce document et ajoute un événement; les notifications et l'audit sont aussi enregistrés. La lecture de l'historique respecte le propriétaire et l'affectation au chef d'équipe.

Les alertes sont lues depuis BaseX avec leur verger, leur auteur, les dernières données météo et l'historique. La création, le traitement, l'historique, les notifications et l'audit utilisent également BaseX. Une action de récolte urgente issue d'une alerte crée la demande et son journal XML dans la même base.

La liste des tournées est filtrée par rôle dans BaseX. La vérification de maturité et la planification lient les récoltes au document tournée, changent leurs statuts et conservent l'historique, les notifications et l'audit. Une dérogation explicite permet de planifier malgré un niveau de maturité insuffisant. Le chef d'équipe affecté peut démarrer puis terminer la tournée; chaque transition actualise les récoltes liées.

Les ressources sont stockées par code dans BaseX et leurs opérations de création, lecture, modification et suppression vérifient l'identifiant et les liens aux tournées. L'affectation contrôle la disponibilité, les blocages de calendrier et les conflits de date; les bennes produisent un document de livraison associé.

La saisie des quantités récoltées vérifie l'affectation à une tournée active et la capacité de la benne. La réception et la pesée modifient le document de livraison et sont consignées dans l'audit BaseX.

L'agriculteur peut modifier ou annuler une demande qui n'est pas engagée dans une tournée démarrée. Le changement retire la référence de récolte de la tournée planifiée, et annule/nettoie cette tournée avec ses affectations si elle ne contient plus aucune récolte.

## Commandes de diagnostic

```powershell
java -version
scripts\start_demo.bat
.\.venv\bin\python.exe scripts\test_basex.py
```

Le client Python doit utiliser la même version majeure de protocole que le serveur. BaseX 13 utilise SHA-256 salé et `db:get`/`db:put`; `backend/basex_db.py` suit ces comportements.
