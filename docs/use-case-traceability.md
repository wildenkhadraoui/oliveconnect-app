# Use-case traceability

For a separate seeded demo database, example XML payloads, actor logins, and step-by-step nominal/alternative checks for all 41 cases, see [test-cases-et-donnees.md](test-cases-et-donnees.md).

The 41 cases below combine the 40 individual case PDFs with “Affecter les ressources à une tournée,” which appears in the UML/analysis/iteration plan but has no separate case PDF.

| # | Use case | Main actor | App screen/API | Status and implementation notes |
|---:|---|---|---|---|
| 1 | S'authentifier | Tous les profils | Connexion, /api/auth/login | Implemented with salted PBKDF2 hashes, sessions, role checks, and login lockout. |
| 2 | Demander l'inscription | Visiteur | Inscription | Implemented; admin reviews the request. |
| 3 | Gérer les comptes et les droits | Administrateur | Comptes | Implemented: create staff accounts, approve farmer requests, change roles, and disable access. The current administrator and last active administrator are protected. |
| 4 | Enregistrer les vergers | Agriculteur | Vergers, /api/orchards | Implemented for orchard and initial plot creation. |
| 5 | Déclarer une récolte | Agriculteur | Récoltes | Implemented with date/volume checks and manager notification. |
| 6 | Consulter les collectes prévues | Agriculteur | Récoltes | Implemented with owner-scoped requests and status. |
| 7 | Modifier une collecte | Agriculteur | Récoltes | Implemented with an edit form before the tour starts; changes return to review and notify collection managers. |
| 8 | Annuler une collecte prévue | Agriculteur | Récoltes | Implemented before a tour starts; releases its tour link. |
| 9 | Suivre l'avancement des récoltes et alertes | Agriculteur | Récoltes, Alertes, Suivi | Implemented across separate owner-scoped screens; Suivi shows active tours. |
| 10 | Examiner les demandes de récolte | Responsable de collecte | Récoltes | Implemented queue with orchard, farmer, date, and estimated volume. |
| 11 | Valider la demande de récolte | Responsable de collecte | Récoltes | Implemented; refusal requires a reason. |
| 12 | Planifier une tournée | Responsable de collecte | Récoltes, Tournées | Implemented for approved request IDs with maturity warning and optional override. |
| 13 | Vérifier la maturité des vergers | Responsable de collecte | Récoltes | Implemented with threshold, suggested date, and on-screen check action. |
| 14 | Affecter les ressources à une tournée | Responsable de collecte | Tournées | Implemented with multi-select resource assignment. |
| 15 | Vérifier la disponibilité des ressources | Responsable de collecte | Tournées, Calendrier | Implemented with availability, date-block, overlap, and stock checks. |
| 16 | Gérer les ouvriers | Responsable logistique | Ressources | Implemented with create, full edit, availability dates, and protected deletion. |
| 17 | Gérer les tracteurs | Responsable logistique | Ressources | Implemented with create, full edit, availability dates, and protected deletion. |
| 18 | Gérer les bennes | Responsable logistique | Ressources | Implemented with positive capacity checks, full edit, availability dates, and protected deletion when linked. |
| 19 | Gérer le matériel | Responsable logistique | Ressources | Implemented with stock checks, create, full edit, and protected deletion. |
| 20 | Gérer le calendrier des tournées par ressource | Responsable logistique | Calendrier | Implemented with assignment list and date-block creation. |
| 21 | Mettre à jour l'avancement d'une tournée | Chef d'équipe | Tournées | Implemented start/complete transitions and farmer notifications. |
| 22 | Enregistrer les données des récoltes | Chef d'équipe | Suivi | Implemented quantity entry and assigned-bin capacity warning. |
| 23 | Mettre à jour le statut d'un verger | Chef d'équipe | Carte | Implemented through map list action with role check. |
| 24 | Confirmer la réception d'une benne | Responsable du pressoir | Pressoir | Implemented as a one-way receipt transition. |
| 25 | Enregistrer le poids et la qualité | Responsable du pressoir | Pressoir | Implemented after receipt confirmation. |
| 26 | Communiquer la capacité de traitement | Responsable du pressoir | Pressoir | Implemented for manual capacity records; XML import is also available. |
| 27 | Signaler une alerte verger | Agriculteur | Alertes | Implemented with orchard coordinates, history, and manager notification. |
| 28 | Traiter les alertes | Responsable de collecte | Alertes | Implemented with in-progress/treated state, action history, and farmer notification. |
| 29 | Consulter les notifications | Utilisateur authentifié | Notifications | Implemented with user-scoped list and read marker. |
| 30 | Consulter la carte des vergers | Visiteur | Carte | Implemented for publicly shared orchard locations; list fallback remains available. |
| 31 | Gérer la carte interactive | Responsable/Agriculteur/Chef | Carte | Implemented with status, variety and maturity filters; orchard detail cards; maturity and imported-weather layers. Weather depends on validated XML feeds. |
| 32 | Consulter les informations générales | Visiteur | La coopérative | Implemented. |
| 33 | Demander l'aide en ligne | Visiteur/Utilisateur | Aide | Implemented with server-side Gemini, stored conversation history, quota handling, and written fallback. |
| 34 | Consulter le tableau de bord | Profils authentifiés | Tableau de bord | Implemented with role-scoped operational counts; collection managers also get seasonal/month/all-period yield, tour-duration and bin-fill metrics with a weekly harvest chart. |
| 35 | Valider le document XML par XSD | Administrateur/Responsable | Échanges XML | Implemented with safe XML parsing, XSD checks, and validation log. |
| 36 | Importer les référentiels (XML) | Administrateur | Échanges XML | Implemented for olive varieties and maturity targets, orchards and plots, resources, and mill capacities. Resource/mill XML can also be exported and reimported. |
| 37 | Fournir les données météo (XML) | Service météo | Échanges XML | Implemented as validated XML import; no live service connection. |
| 38 | Fournir les données de maturité (XML) | Capteur de maturité | Échanges XML | Implemented as validated XML import; no live sensor connection. |
| 39 | Fournir les données de capacité (XML) | Système du pressoir | Échanges XML | Implemented as validated XML import; no live mill connection. |
| 40 | Superviser les imports et exports XML | Administrateur | Échanges XML | Implemented admin exchange log and XSD-validated campaign report/resource exports. |
| 41 | Paramétrer le système | Administrateur | Paramètres | Implemented threshold and login/notification settings. |

## Verification

`tests/test_workflows.py` covers registration/login, farmer data privacy and map details, harvest review/editing, maturity checks, tour/resource assignment, harvest entry, mill receipt/weight, account-role administration, resource XML round-trip, alerts, settings, and mocked Gemini/quota behavior. The Gemini request is mocked; the suite does not call the live service.
