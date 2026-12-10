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
| `harvests` | `harvests/7.xml` | type de stockage à compléter | `Recolte` |
| `tours` | `tours/5.xml` | type de stockage à compléter | `Tournee` |

Les parcelles sont des éléments imbriqués dans leur verger, les affectations et récoltes dans leur tournée, et l'historique dans l'entité concernée. Cette composition évite les copies incohérentes entre plusieurs documents.

## Séquences, validation et atomicité

`meta/sequences.xml` garde un compteur positif par collection. `next_id()` incrémente le compteur avec une requête XQuery Update atomique. `put()` valide les documents associés à un schéma de stockage avant `db:put`. Une mise à jour XQuery lie le nom de base, le chemin et le texte XML comme variables externes.

BaseX protège les mises à jour d'une même requête comme une transaction. Les opérations qui mettent à jour plusieurs documents doivent donc être regroupées dans une requête XQuery Update unique; les routes métier seront migrées collection par collection.

## Commandes de diagnostic

```powershell
java -version
scripts\start_demo.bat
.\.venv\bin\python.exe scripts\test_basex.py
```

Le client Python doit utiliser la même version majeure de protocole que le serveur. BaseX 13 utilise SHA-256 salé et `db:get`/`db:put`; `backend/basex_db.py` suit ces comportements.
