# Use-case traceability

The 41 cases below combine the 40 individual case PDFs with “Affecter les ressources à une tournée,” which appears in the UML/analysis/iteration plan but has no separate case PDF.

| # | Use case | Main actor | App screen/API | Status and implementation notes |
|---:|---|---|---|---|
| 1 | S'authentifier | Tous les profils | Connexion, /api/auth/login | Implemented with salted PBKDF2 hashes, sessions, role checks, and login lockout. |
| 2 | Demander l'inscription | Visiteur | Inscription | Implemented; admin reviews the request. |
| 3 | Gérer les comptes et les droits | Administrateur | Comptes | Implemented for staff creation and farmer approval; no account deletion or role editor. |
| 4 | Enregistrer les vergers | Agriculteur | Vergers, /api/orchards | Implemented for orchard and initial plot creation. |
| 5 | Déclarer une récolte | Agriculteur | Récoltes | Implemented with date/volume checks and manager notification. |
| 6 | Consulter les collectes prévues | Agriculteur | Récoltes | Implemented with owner-scoped requests and status. |
| 7 | Modifier une collecte | Agriculteur | /api/harvests/{id} | API supports editing before a tour starts; the screen currently offers cancellation, not an edit form. |
| 8 | Annuler une collecte prévue | Agriculteur | Récoltes | Implemented before a tour starts; releases its tour link. |
| 9 | Suivre l'avancement des récoltes et alertes | Agriculteur | Récoltes, Alertes, Suivi | Implemented across separate owner-scoped screens; Suivi shows active tours. |
| 10 | Examiner les demandes de récolte | Responsable de collecte | Récoltes | Implemented queue with orchard, farmer, date, and estimated volume. |
| 11 | Valider la demande de récolte | Responsable de collecte | Récoltes | Implemented; refusal requires a reason. |
| 12 | Planifier une tournée | Responsable de collecte | Récoltes, Tournées | Implemented for approved request IDs with maturity warning and optional override. |
| 13 | Vérifier la maturité des vergers | Responsable de collecte | Récoltes | Implemented with threshold, suggested date, and on-screen check action. |
| 14 | Affecter les ressources à une tournée | Responsable de collecte | Tournées | Implemented with multi-select resource assignment. |
| 15 | Vérifier la disponibilité des ressources | Responsable de collecte | Tournées, Calendrier | Implemented with availability, date-block, overlap, and stock checks. |
| 16 | Gérer les ouvriers | Responsable logistique | Ressources | Partial: worker records can be created and availability changed; no delete or full edit flow. |
| 17 | Gérer les tracteurs | Responsable logistique | Ressources | Partial: tractor records can be created and availability changed; no delete or full edit flow. |
| 18 | Gérer les bennes | Responsable logistique | Ressources | Partial: bins can be created and availability changed; positive capacity is required. |
| 19 | Gérer le matériel | Responsable logistique | Ressources | Partial: equipment records can be created and availability changed; no delete or full edit flow. |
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
| 31 | Gérer la carte interactive | Responsable/Agriculteur/Chef | Carte | Partial: shared markers, status, and maturity are shown; no live weather overlay or browser geolocation. |
| 32 | Consulter les informations générales | Visiteur | La coopérative | Implemented. |
| 33 | Demander l'aide en ligne | Visiteur/Utilisateur | Aide | Implemented with server-side Gemini, stored conversation history, quota handling, and written fallback. |
| 34 | Consulter le tableau de bord | Profils authentifiés | Tableau de bord | Implemented with operational counts; no weighted performance analytics yet. |
| 35 | Valider le document XML par XSD | Administrateur/Responsable | Échanges XML | Implemented with safe XML parsing, XSD checks, and validation log. |
| 36 | Importer les référentiels (XML) | Administrateur | Échanges XML | Implemented for orchard and resource references. |
| 37 | Fournir les données météo (XML) | Service météo | Échanges XML | Implemented as validated XML import; no live service connection. |
| 38 | Fournir les données de maturité (XML) | Capteur de maturité | Échanges XML | Implemented as validated XML import; no live sensor connection. |
| 39 | Fournir les données de capacité (XML) | Système du pressoir | Échanges XML | Implemented as validated XML import; no live mill connection. |
| 40 | Superviser les imports et exports XML | Administrateur | Échanges XML | Implemented admin exchange log and campaign report export. |
| 41 | Paramétrer le système | Administrateur | Paramètres | Implemented threshold and login/notification settings. |

## Verification

tests/test_workflows.py covers the main cross-role paths: registration/login, orchard privacy, harvest approval, maturity, tour/resource assignment, harvest entry, mill receipt/weight, alerts, XML import/export, settings, and mocked Gemini/quota behavior.

The selected VS Code interpreter reached the test file but does not have lxml installed, so the suite stopped at import. Install the listed dependency with python -m pip install -r requirements.txt, then run python -m unittest discover -s tests -v. No live Gemini call is made by the test suite.
