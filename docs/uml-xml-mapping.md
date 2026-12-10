# Correspondance UML ↔ XML OliveConnect

Les noms de balises restent en anglais pour conserver la compatibilité avec l'API. Les types XSD nommés reprennent les classes du diagramme UML en français, sans accents.

| Classe UML | Type XSD | Balise d'échange | Rôle |
|---|---|---|---|
| Verger | `VergerType` | `orchard` | Verger et parcelles |
| Parcelle | `ParcelleType` | `plot` | Parcelle d'un verger |
| Variété | `VarieteType` | `variety` | Variété d'olivier |
| Récolte | `RecolteType` | `harvest` | Demande de récolte |
| Alerte | `AlerteType` | `orchardAlert` | Alerte associée à un verger |
| Ressource | `RessourceType` | ressource typée | Type commun abstrait |
| Ouvrier / Tracteur / Benne / Équipement | `OuvrierType` / `TracteurType` / `BenneType` / `EquipementType` | `worker` / `tractor` / `bin` / `equipment` | Sous-types de ressource |
| Pressoir | `PressoirType` | `mill` | Capacité du pressoir |
| Mesure météo | `MesureMeteoType` | `measurement` | Pluie et température |
| Mesure de maturité | `MesureMaturiteType` | `measurement` | Score de maturité |
| Bilan de campagne | `BilanCampagneType` | `campaignReport` | Indicateurs de campagne |
| Tournée / Affectation | `TourneeType` / `AffectationType` | `tour` / `assignment` | Planification et ressources |
| Utilisateur | — | — | Compte d'accès conservé dans la base métier, non exporté dans les échanges XML |
| Notification | — | — | Notification interne à l'application, hors flux XML |
| Livraison | — | — | Événement métier lié à une tournée; son support XML dépend du format retenu par le diagramme de conception |
| Indicateur de rendement / Délai / Taux de remplissage | `BilanCampagneType` | champs de `campaignReport` | Agrégats de campagne exposés dans le rapport |
| Flux météo / maturité / capacité | `FluxMeteoType` / `FluxMaturiteType` / `FluxCapaciteType` | `weatherData` / `maturityData` / `capacityData` | Enveloppes des données simulées |

## Attributs et relations

Les valeurs atomiques sont des attributs typés : `id` est un entier positif, `areaHa` est un `positiveDecimal`, `desiredDate` est une date XML. Les collections et compositions sont des éléments imbriqués, par exemple `orchard/plots/plot` et `tour/assignment`.

`orchardRef` représente la relation Récolte → Verger. Les documents isolés ne peuvent pas vérifier une référence à un autre document par `keyref`; l'application doit vérifier l'existence du verger à l'import. Le document `tourPlan` rassemble les vergers, récoltes, ressources et tournées pour permettre les contraintes `key`/`keyref` dans un seul document.

`worker`, `tractor`, `bin` et `equipment` héritent du type abstrait `RessourceType` avec `xs:extension`. Les statuts sont limités par des énumérations (`StatutRecolteEnum`, `TypeRecolteEnum`, `StatutAlerteEnum`, `TypeAlerteEnum`, `StatutVergerEnum`, `StatutTourneeEnum`, `EtatRessourceEnum`, `PeriodeBilanEnum`). Les cardinalités sont exprimées avec `minOccurs` et `maxOccurs`; les sommets de parcelle ont une cardinalité de 3 à 200.

## Justification des choix

- Les attributs conviennent aux valeurs simples; les éléments expriment les listes et compositions.
- Les balises anglaises préservent l'API et les fichiers d'échange existants, tandis que les types nommés français montrent le lien avec le diagramme UML.
- `key` et `keyref` s'appliquent dans la portée d'un même document. `orchardRef` reste donc vérifié par l'application dans les XML isolés.

## BaseX : collection → document → type XSD → classe Python

Les classes marquées « — » restent des objets internes ou des éléments non couverts par les formats d'échange définis ici; elles ne sont pas inventées dans les XSD.

Dans BaseX, les documents sont rangés par collection et portent un nom stable. `VergerStockeType` étend `VergerType` pour ajouter `ownerId`; les champs internes absents des échanges suivent le même principe.

| Collection BaseX | Document | Type XML | Classe UML / Python |
|---|---|---|---|
| `orchards` | `orchards/3.xml` | `VergerStockeType` étend `VergerType` | Verger |
| `varieties` | `varieties/Chemlali.xml` | `VarieteType` | Variete |
| `users` | `users/12.xml` | `UtilisateurType` | Utilisateur |
| `sessions` | `sessions/<empreinte>.xml` | `SessionType` | Session de sécurité |
| `settings` | `settings/settings.xml` | `SettingsType` | Paramètres |
| `meta` | `meta/sequences.xml` | `SequencesType` | Compteurs d'identifiants |

`backend/basex_db.py` lie les valeurs XQuery comme variables externes. Les documents couverts par `schemas/storage/` sont validés avant leur écriture.

