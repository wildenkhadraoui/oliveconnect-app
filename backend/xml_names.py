"""Noms français des documents XML échangés et stockés dans BaseX.

Le backend garde ses noms internes historiques pour éviter de mélanger le format
XML public et les clés Python. La conversion se fait à la frontière de stockage
et d'échange; les fichiers XML et les schémas XSD utilisent le vocabulaire UML
français.
"""
from copy import deepcopy


ELEMENTS_FR = {
    "referenceData": "referentiel", "varieties": "varietes", "variety": "variete",
    "orchards": "vergers", "orchard": "verger", "plots": "parcelles", "plot": "parcelle",
    "boundary": "limites", "point": "point", "resources": "ressources", "worker": "ouvrier",
    "tractor": "tracteur", "bin": "benne", "equipment": "equipement", "mills": "pressoirs",
    "mill": "pressoir", "weatherData": "donneesMeteo", "maturityData": "donneesMaturite",
    "capacityData": "donneesCapacite", "measurement": "mesure", "capacity": "capacite",
    "harvest": "recolte", "orchardAlert": "alerte", "tourPlan": "planTournees",
    "harvests": "recoltes", "harvestRef": "referenceRecolte", "tours": "tournees",
    "tour": "tournee", "assignment": "affectation", "campaignReport": "bilanCampagne",
    "orchardCount": "nombreVergers", "harvestCount": "nombreRecoltes",
    "completedHarvestCount": "nombreRecoltesTerminees", "alertCount": "nombreAlertes",
    "tourCount": "nombreTournees", "deliveredKg": "quantiteLivreeKg",
    "yieldKgPerHa": "rendementKgParHa", "averageTourDurationHours": "dureeMoyenneTourneeHeures",
    "binFillPercent": "tauxRemplissageBenne", "user": "utilisateur",
    "registrationRequest": "demandeInscription", "harvestHistory": "historiqueRecolte",
    "alertHistory": "historiqueAlerte", "resource": "ressource", "resourceBlock": "blocRessource",
    "harvestEntry": "saisieRecolte", "delivery": "livraison", "millCapacity": "capacitePressoir",
    "weatherMeasurement": "mesureMeteo", "maturityMeasurement": "mesureMaturite",
    "notification": "notification", "xmlExchange": "echangeXML", "auditEntry": "entreeAudit",
    "aiConversation": "conversationIA", "aiMessage": "messageIA", "history": "historique",
    "session": "session", "settings": "parametres", "setting": "parametre",
    "sequences": "sequences", "seq": "sequence", "resourceBlock": "blocRessource",
    "harvestEntry": "saisieRecolte", "harvestRef": "referenceRecolte",
    "planOrchards": "vergersPlanifies", "planHarvests": "recoltesPlanifiees",
    "planResources": "ressourcesPlanifiees", "planTours": "tourneesPlanifiees",
    "farmer": "agriculteur", "material": "matiere", "yieldIndicator": "indicateurRendement",
    "delay": "delai", "fillRate": "tauxRemplissage", "serviceImport": "serviceImport",
    "xsdValidator": "validateurXSD", "serializer": "serialiseur",
    "alertManager": "gestionnaireAlertes", "harvestManager": "gestionnaireRecoltes",
    "tourManager": "gestionnaireTournees", "weatherData": "donneesMeteo",
    "maturityData": "donneesMaturite", "capacityData": "donneesCapacite",
    "tourPlan": "planTournees", "reference": "reference", "message": "message",
    "content": "contenu", "payload": "chargeUtile", "orchardSummary": "resumeVerger",
}
ELEMENTS_INTERNAL = {value: key for key, value in ELEMENTS_FR.items()}

ATTRIBUTES_FR = {
    "name": "nom", "email": "courriel", "phone": "telephone", "ownerEmail": "courrielProprietaire",
    "ownerId": "proprietaireId", "orchardId": "vergerId", "orchardRef": "vergerRef",
    "harvestId": "recolteId", "resourceId": "ressourceId", "userId": "utilisateurId",
    "orchard": "verger",
    "actorId": "acteurId", "managerId": "responsableId", "leadUser": "chefEquipe",
    "leadUserId": "chefEquipeId", "tourId": "tourneeId", "binId": "benneId",
    "quantityKg": "quantiteKg", "deliveredKg": "quantiteLivreeKg",
    "harvestIds": "recolteIds", "tourIds": "tourneeIds", "resourceIds": "ressourceIds",
    "plotId": "parcelleId", "millId": "pressoirId", "conversationId": "conversationId",
    "requestId": "demandeId", "importDate": "dateImport", "ownerName": "nomProprietaire",
    "areaHa": "superficieHa", "treeCount": "nombreArbres", "publiclyVisible": "visiblePubliquement",
    "variety": "variete", "optimalMaturity": "maturiteOptimale", "maturityScore": "scoreMaturite",
    "capacityKg": "capaciteKg", "quantity": "quantite", "estimatedKg": "quantiteEstimeeKg",
    "deliveredKg": "quantiteLivreeKg", "rainMm": "pluieMm", "temperatureC": "temperatureC",
    "score": "valeur", "observedAt": "dateMesure", "desiredDate": "dateSouhaitee",
    "scheduledDate": "datePlanifiee", "periodStart": "debutPeriode", "periodEnd": "finPeriode",
    "startDate": "dateDebut", "endDate": "dateFin", "createdAt": "dateCreation",
    "updatedAt": "dateModification", "generatedAt": "dateGeneration", "reviewedAt": "dateExamen",
    "completedAt": "dateAchevement", "startedAt": "dateDemarrage", "expiresAt": "dateExpiration",
    "readAt": "dateLecture", "sentAt": "dateEnvoi", "date": "date", "number": "numero",
    "status": "statut", "state": "etat", "alertType": "typeAlerte", "harvestType": "typeRecolte",
    "resourceRef": "ressourceRef", "ref": "reference", "mill": "pressoir", "plate": "immatriculation",
    "specialty": "specialite", "availabilityStart": "disponibiliteDebut",
    "availabilityEnd": "disponibiliteFin", "read": "lu", "value": "valeurParametre", "period": "periode",
    "durationHours": "dureeHeures", "stepStart": "etapeDebut", "stepEnd": "etapeFin",
    "schema": "schemaXSD", "file": "fichier", "format": "format", "message": "message",
    "description": "description", "action": "action", "notes": "notes", "code": "code",
    "id": "id", "type": "type", "latitude": "latitude", "longitude": "longitude",
    "source": "source", "active": "actif", "failedAttempts": "tentativesEchouees",
    "lockedUntil": "verrouilleJusqua", "passwordHash": "hachageMotPasse", "salt": "sel",
    "role": "role", "csrfToken": "jetonCSRF", "tokenHash": "hachageJeton",
    "userRef": "utilisateurRef", "tourRef": "tourneeRef", "key": "cle", "next": "suivant",
    "updatedBy": "modifiePar", "retryOf": "repriseDe", "targetId": "cibleId",
    "targetType": "typeCible", "kind": "nature", "title": "titre", "userAgent": "agentUtilisateur",
    "ipAddress": "adresseIP", "attempts": "tentatives", "latitude": "latitude",
    "longitude": "longitude", "plotRef": "parcelleRef", "quantityKg": "quantiteKg",
    "binRef": "benneRef", "millRef": "pressoirRef", "resourceCode": "codeRessource",
    "decisionNote": "noteDecision", "details": "details", "direction": "sens",
    "filename": "nomFichier", "actorRole": "roleActeur", "question": "question",
    "answer": "reponse", "language": "langue", "provider": "fournisseur",
    "model": "modele", "imported": "importe", "error": "erreur", "note": "note",
    "content": "contenu", "orchardSummary": "resumeVerger",
    "alertId": "alerteId", "quality": "qualite", "millName": "nomPressoir",
    "body": "corps", "link": "lien", "entity": "entite", "entityId": "entiteId",
    "detail": "detail", "visitorKey": "cleVisiteur", "arrivedAt": "dateArrivee",
    "receivedBy": "recuPar", "weightKg": "poidsKg", "recordedBy": "enregistrePar",
    "recordedAt": "dateEnregistrement",
}
ATTRIBUTES_INTERNAL = {value: key for key, value in ATTRIBUTES_FR.items()}

VALUES_FR = {
    "harvest": "recolte", "orchard": "verger", "plot": "parcelle", "tour": "tournee",
    "alert": "alerte", "weather": "meteo", "maturity": "maturite", "capacity": "capacite",
    "report": "bilanCampagne", "references": "referentiels", "variety": "variete",
    "worker": "ouvrier", "tractor": "tracteur", "bin": "benne", "equipment": "equipement",
    "mill": "pressoir", "resource": "ressource", "xml": "XML",
    "pending_review": "en_attente", "approved": "approuvee", "rejected": "refusee",
    "scheduled": "programmee", "in_progress": "en_cours", "completed": "terminee",
    "cancelled": "annulee", "planned": "planifiee", "urgent": "urgente",
    "new": "nouvelle", "treated": "traitee", "available": "disponible",
    "unavailable": "indisponible", "attention": "attention", "maintenance": "maintenance",
    "month": "mois", "season": "campagne", "all": "tout", "approved": "approuvee",
    "active": "actif", "inactive": "inactif", "visitor": "visiteur", "farmer": "agriculteur",
    "collection_manager": "responsable_collecte", "logistics_manager": "responsable_logistique",
    "team_lead": "chef_equipe_recolte", "mill_manager": "responsable_pressoir",
    "admin": "administrateur", "open": "ouverte", "closed": "fermee", "read": "lue",
    "unread": "non_lue", "success": "reussie", "failure": "echouee",
}
VALUES_INTERNAL = {value: key for key, value in VALUES_FR.items()}


def _convert(element, element_names, attribute_names, values):
    node = deepcopy(element)
    for item in node.iter():
        item.tag = element_names.get(item.tag, item.tag)
        converted = {}
        for key, value in item.attrib.items():
            target_key = attribute_names.get(key, key)
            if key in {"status", "state", "harvestType", "type", "period", "statut", "etat",
                       "typeRecolte", "typeAlerte", "periode", "role", "nature", "kind"}:
                value = values.get(value, value)
            converted[target_key] = value
        item.attrib = converted
    return node


def to_french(element, *, preserve_meta=False):
    """Copie un élément interne sous les noms de balises/attributs français."""
    if preserve_meta and element.tag == "sequences":
        return deepcopy(element)
    return _convert(element, ELEMENTS_FR, ATTRIBUTES_FR, VALUES_FR)


def to_internal(element, *, preserve_meta=False):
    """Copie un document XML français vers les noms internes Python/BaseX."""
    if preserve_meta and element.tag == "sequences":
        return deepcopy(element)
    return _convert(element, ELEMENTS_INTERNAL, ATTRIBUTES_INTERNAL, VALUES_INTERNAL)
