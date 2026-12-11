# Correspondance UML ↔ XML OliveConnect

Ce document définit la convention appliquée aux échanges XML et aux documents conservés dans BaseX : les balises, attributs, valeurs d’énumération et noms de fichiers XSD sont en français. Les classes Python gardent les noms internes déjà utilisés par l’application. `backend/xml_names.py` traduit les documents à la frontière entre le format XML français et ces objets métier.

## Classes UML et types XSD

| Classe UML | Type XSD | Balise XML française | Classe Python |
|---|---|---|---|
| Agriculteur | `AgriculteurType` | `agriculteur` | `Agriculteur` |
| Verger | `VergerType` | `verger` | `Verger` |
| Parcelle | `ParcelleType` | `parcelle` | `Parcelle` |
| VariétéOlive | `VarieteOliveType` | `variete` | `VariétéOlive` |
| NiveauMaturité | `NiveauMaturiteType` | `mesure` dans `donneesMaturite` | `NiveauMaturité` |
| Récolte | `RecolteType` | `recolte` | `Recolte` |
| Alerte | `AlerteType` | `alerte` | `Alerte` |
| Notification | `NotificationType` | `notification` | `Notification` |
| Tournée | `TourneeType` | `tournee` | `Tournee` |
| Affectation | `AffectationType` | `affectation` | `Affectation` |
| Ressource | `RessourceType` | type abstrait des ressources | `Ressource` |
| Ouvrier | `OuvrierType` | `ouvrier` | `Ouvrier` |
| Tracteur | `TracteurType` | `tracteur` | `Tracteur` |
| Benne | `BenneType` | `benne` | `Benne` |
| Matière | `MatiereType` | `matiere` | `Matière` |
| Équipement | `EquipementType` | `equipement` | `Equipement` |
| Pressoir | `PressoirType` | `pressoir` | `Pressoir` |
| IndicateurRendement | `IndicateurRendementType` | `indicateurRendement` | `IndicateurRendement` |
| Délai | `DelaiType` | `delai` | `Délai` |
| TauxRemplissage | `TauxRemplissageType` | `tauxRemplissage` | `TauxRemplissage` |
| ServiceImport | `ServiceImportType` | `serviceImport` | `ServiceImport` |
| ValidateurXSD | `ValidateurXSDType` | `validateurXSD` | `ValidateurXSD` |
| Sérialiseur | `SerialiseurType` | `serialiseur` | `Sérialiseur` |
| GestionnaireAlertes | `GestionnaireAlertesType` | `gestionnaireAlertes` | `GestionnaireAlertes` |
| GestionnaireRécoltes | `GestionnaireRecoltesType` | `gestionnaireRecoltes` | `GestionnaireRécoltes` |
| GestionnaireTournées | `GestionnaireTourneesType` | `gestionnaireTournees` | `GestionnaireTournées` |

Les types d’analyse qui n’ont pas de flux opérationnel sont décrits dans `schemas/analyse-uml.xsd`. Les types de structure, comme `ListeVergersType`, représentent des conteneurs XML et non des classes métier supplémentaires.

## Attributs UML vers XML

| Classe | Attribut UML | Nom XML français |
|---|---|---|
| Agriculteur | nom, téléphone, email | `nom`, `telephone`, `courriel` |
| Verger | nom, superficie, localisation | `nom`, `superficieHa`, `latitude`, `longitude` |
| Parcelle | numéro, superficie | `numero`, `superficieHa`; contour : `limites/point` |
| VariétéOlive | nom, maturitéOptimale | `nom`, `maturiteOptimale` |
| NiveauMaturité | valeur, dateMesure | `valeur`, `dateMesure`, `vergerRef` |
| Récolte | type, quantitéEstimée, statut | `type`, `quantiteEstimeeKg`, `statut`, `dateSouhaitee` |
| Alerte | type, description, position, dateHeure, statut | `type`, `description`, `latitude`, `longitude`, `dateCreation`, `statut` |
| Notification | message, dateEnvoi, lue | `message`, `dateEnvoi`, `lu` |
| Tournée | date, statut | `datePlanifiee`, `statut` |
| Affectation | dateDébut, dateFin, ressource | `dateDebut`, `dateFin`, `ressourceRef`, `quantite` |
| Ressource | identifiant, nom, disponibilité | `code`, `nom`, `disponibiliteDebut`, `disponibiliteFin` |
| Ouvrier | spécialité | `specialite` |
| Tracteur | immatriculation | `immatriculation` |
| Benne | capacité, tauxRemplissage | `capaciteKg`; agrégat de rapport : `tauxRemplissageBenne` |
| Matière | type, quantité, état | `type`, `quantite`, `etat` |
| IndicateurRendement | valeur, période | `valeurParametre`, `periode` |
| Délai | durée, étapeDébut, étapeFin | `dureeHeures`, `etapeDebut`, `etapeFin` |
| TauxRemplissage | valeur, date | `valeurParametre`, `date` |
| ServiceImport | fichier, dateImport | `fichier`, `dateImport` |
| ValidateurXSD | schéma | `schemaXSD` |
| Sérialiseur | format | `format` |

Les clés techniques et associations utilisent aussi des noms français explicites comme `id`, `vergerRef`, `recolteRef`, `ressourceRef` et `utilisateurRef`.

## Énumérations

`schemas/commun.xsd` garde les noms UML des énumérations : `StatutRecolteEnum`, `TypeRecolteEnum`, `StatutAlerteEnum`, `TypeAlerteEnum`, `StatutVergerEnum`, `StatutTourneeEnum`, `EtatRessourceEnum` et `PeriodeBilanEnum`. Les valeurs transportées sont françaises, par exemple `en_attente`, `approuvee`, `planifiee`, `en_cours`, `terminee`, `nouvelle` et `disponible`. `xml_names.py` convertit ces valeurs vers les codes internes Python lors de l’import.

## Relations et cardinalités

- `Ouvrier`, `Tracteur`, `Benne` et `Equipement` étendent `RessourceType` avec `xs:extension`.
- Une tournée contient ses affectations par imbrication. Les clés XSD (`xs:key` et `xs:keyref`) contrôlent les références entre vergers, récoltes, ressources et tournées dans un même document.
- Une récolte isolée utilise `vergerRef`; l’application vérifie cette association lorsque le verger est dans un autre document BaseX.
- Un contour contient de 3 à 200 points. Un verger contient au moins une parcelle dans les échanges opérationnels.

## Fichiers et stockage

Les exemples français se trouvent sous `samples/` avec des noms comme `recolte.xml`, `referentiels.xml` et `tournees.xml`. Les schémas correspondants sont `schemas/recolte.xsd`, `schemas/referentiels.xsd` et `schemas/tournees.xsd`. Les XSD de `schemas/storage/` valident aussi la représentation française enregistrée dans BaseX; les noms techniques de collections BaseX restent des détails de stockage, pas des balises XML.
