# Correspondance UML ↔ XML OliveConnect

Ce document relie le diagramme de classes d'analyse (Partie 2), les types XSD et les objets de `backend/models.py`. Les types d'analyse absents des échanges opérationnels sont décrits dans `schemas/uml-analysis.xsd`; les schémas d'échange gardent leurs balises historiques en anglais.

## Classes, types et balises

| Classe UML | Type XSD canonique | Balise XML anglaise | Classe Python |
|---|---|---|---|
| Agriculteur | `AgriculteurType` | `farmer` (analyse) | `Agriculteur` |
| Verger | `VergerType` | `orchard` | `Verger` |
| Parcelle | `ParcelleType` | `plot` | `Parcelle` |
| VariétéOlive | `VarieteOliveType` | `variety` | `VariétéOlive` |
| NiveauMaturité | `NiveauMaturiteType` | `measurement` (maturité) | `NiveauMaturité` |
| Récolte | `RecolteType` | `harvest` | `Recolte` |
| Alerte | `AlerteType` | `orchardAlert` | `Alerte` |
| Notification | `NotificationType` | `notification` (analyse) | `Notification` |
| Tournée | `TourneeType` | `tour` | `Tournee` |
| Affectation | `AffectationType` | `assignment` | `Affectation` |
| Ressource | `RessourceType` | parent des ressources | `Ressource` |
| Ouvrier | `OuvrierType` | `worker` | `Ouvrier` |
| Tracteur | `TracteurType` | `tractor` | `Tracteur` |
| Benne | `BenneType` | `bin` | `Benne` |
| Matière | `MatiereType` | `material` (analyse) | `Matière` |
| Équipement | `EquipementType` | `equipment` | `Equipement` |
| Pressoir | `PressoirType` | `mill` | `Pressoir` |
| IndicateurRendement | `IndicateurRendementType` | `yieldIndicator` (analyse) | `IndicateurRendement` |
| Délai | `DelaiType` | `delay` (analyse) | `Délai` |
| TauxRemplissage | `TauxRemplissageType` | `fillRate` (analyse) | `TauxRemplissage` |
| ServiceImport | `ServiceImportType` | `serviceImport` (analyse) | `ServiceImport` |
| ValidateurXSD | `ValidateurXSDType` | `xsdValidator` (analyse) | `ValidateurXSD` |
| Sérialiseur | `SerialiseurType` | `serializer` (analyse) | `Sérialiseur` |
| GestionnaireAlertes | `GestionnaireAlertesType` | `alertManager` (analyse) | `GestionnaireAlertes` |
| GestionnaireRécoltes | `GestionnaireRecoltesType` | `harvestManager` (analyse) | `GestionnaireRécoltes` |
| GestionnaireTournées | `GestionnaireTourneesType` | `tourManager` (analyse) | `GestionnaireTournées` |

Les contrôleurs sont des classes d'analyse et ne sont pas des enregistrements métier persistés. Leurs types dans `uml-analysis.xsd` servent à assurer une correspondance explicite avec le diagramme, pas à les ajouter aux flux d'échange. Les comptes opérationnels restent des `Utilisateur`.

## Attributs UML vers attributs XML

| Classe | Attribut UML | Représentation XML | Note |
|---|---|---|---|
| Agriculteur | nom, téléphone, email | `farmer/@name`, `@phone`, `@email` | `Verger/@ownerEmail` référence l'email hors du document d'échange. |
| Verger | nom, superficie, localisation | `orchard/@name`, `@areaHa`, `@latitude` + `@longitude` | `id`, `ownerEmail`, `variety`, `treeCount`, `status` et `publiclyVisible` sont des attributs techniques ou de contexte. |
| Parcelle | numéro, superficie | `plot/@number`, `@areaHa` | `id`, `variety`, `treeCount`, `boundary/point` complètent le format cartographique. |
| VariétéOlive | nom, maturitéOptimale | `variety/@name`, `@optimalMaturity` | Ancien nom XSD `VarieteType` conservé pour compatibilité; le type canonique est `VarieteOliveType`. |
| NiveauMaturité | valeur, dateMesure | `measurement/@score`, `@observedAt` | `orchardRef` identifie le verger. `MesureMaturiteType` reste accepté comme alias historique. |
| Récolte | type, quantitéEstimée, statut | `harvest/@type`, `@estimatedKg`, `@status` | `id`, `orchardRef`, `desiredDate`, `createdAt` sont des clés/contexte nécessaires au workflow. |
| Alerte | type, description, position, dateHeure, statut | `orchardAlert/@type`, `@description`, `@latitude` + `@longitude`, `@createdAt`, `@status` | `id` et `orchardRef` identifient l'alerte et son verger. |
| Notification | message, dateEnvoi, lue | `notification/@message`, `@sentAt`, `@read` | Les documents de stockage BaseX gardent aussi leur enveloppe technique. |
| Tournée | date, statut | `tour/@scheduledDate`, `@status` | `id`, `leadUser`, références récoltes et affectations complètent le scénario. |
| Affectation | dateDébut, dateFin | `assignment/@startDate`, `@endDate` | `resourceRef` et `quantity` représentent la ressource affectée. |
| Ressource | identifiant, nom, disponibilité | `@code`, `@name`, `@availabilityStart`, `@availabilityEnd` | `state`, `quantity`, `active`, `notes` sont des attributs de gestion. |
| Ouvrier | spécialité | `worker/@specialty` | Le reste est hérité de Ressource. |
| Tracteur | immatriculation | `tractor/@plate` | Le reste est hérité de Ressource. |
| Benne | capacité, tauxRemplissage | `bin/@capacityKg`; `fillRate/@value` ou `campaignReport/binFillPercent` | Le taux détaillé est daté; le rapport de campagne donne une agrégation. |
| Matière | type, quantité, état | `material/@type`, `@quantity`, `@state` | Type d'analyse, hors référentiel opérationnel courant. |
| IndicateurRendement | valeur, période | `yieldIndicator/@value`, `@period` | Le rapport opérationnel agrège le rendement sous `yieldKgPerHa`. |
| Délai | durée, étapeDébut, étapeFin | `delay/@durationHours`, `@stepStart`, `@stepEnd` | `campaignReport/averageTourDurationHours` est une moyenne, pas le délai individuel. |
| TauxRemplissage | valeur, date | `fillRate/@value`, `@date` | `campaignReport/binFillPercent` est une agrégation. |
| ServiceImport | fichier, dateImport | `serviceImport/@file`, `@importDate` | Journal d'échange; ce n'est pas le contenu métier importé. |
| ValidateurXSD | schéma | `xsdValidator/@schema` | Outil de contrôle. |
| Sérialiseur | format | `serializer/@format` | Outil de sérialisation. |

## Énumérations

Les types Python et `schemas/common.xsd` utilisent les mêmes valeurs : `StatutRecolteEnum`, `TypeRecolteEnum`, `StatutAlerteEnum`, `TypeAlerteEnum`, `StatutVergerEnum`, `StatutTourneeEnum`, `EtatRessourceEnum` et `PeriodeBilanEnum`. Dans le diagramme fourni, ces champs sont montrés comme attributs typés; la Partie 2 ne dessine pas de classes d'énumération distinctes. Il s'agit donc de contraintes de valeurs de conception, et non d'énums nommées explicitement dans le diagramme.

## Relations et cardinalités

- `Ouvrier`, `Tracteur`, `Benne` et `Equipement` étendent `RessourceType` avec `xs:extension`.
- Une tournée contient ses `assignment` par imbrication; chaque affectation contient `resourceRef`. Les clés et `keyref` de `tourPlan` vérifient les références récolte, verger et ressource dans un document groupé.
- Une récolte XML isolée utilise `orchardRef`; l'application vérifie la référence, car un XSD ne peut pas résoudre une clé située dans un autre document.
- Les limites de parcelle utilisent 3 à 200 points. Le diagramme UML impose 1..* parcelles par verger. L'échange garde `plots` facultatif pour accepter les brouillons et les documents historiques; l'application crée toutefois une parcelle initiale avec chaque nouveau verger BaseX.
- Les associations vers un propriétaire externe (`ownerEmail`) et les mesures de maturité isolées (`orchardRef`) sont vérifiées par l'application quand la clé est dans un autre document.

## Noms anglais des balises et annotations

Les noms XML historiques restent en anglais (`orchard`, `plot`, `harvest`, `orchardAlert`, `tour`, `assignment`, `worker`, `tractor`, `bin`, `equipment`, `mill`, `measurement`). Les annotations des XSD indiquent maintenant explicitement la classe UML française et les attributs correspondants. Les types d'analyse utilisent le nom français sans accents suivi de `Type`; les enveloppes anglaises comme `FluxMeteoType` et les conteneurs (`PlotsType`, etc.) décrivent la structure XML et ne remplacent pas le nom d'une classe métier.

## BaseX

Les XSD `schemas/storage/` décrivent des enveloppes de persistance, parfois extensibles, et ne doivent pas être confondus avec les types d'échange. `VergerStockeType` étend `VergerType`; les documents utilisateurs, sessions, paramètres et journaux ont leurs types de stockage dédiés. Les classes d'analyse et les contrôleurs ne sont pas tous des documents BaseX.
