# Implementation notes

The supplied Downloads contained the DOCX, project brief PDF, reference archive, and legacy .eap model, but no web source tree. OliveConnect was created as a focused Python, SQLite, and browser-native app. The legacy Access model could not be read with the installed ACE/DAO provider, so the exported actor, use-case, iteration, and analysis reports are the traceability source.

The 41-case list contains 40 individual use-case PDFs plus “Affecter les ressources à une tournée,” which is shown in the UML, analysis, and iteration plan but has no separate use-case PDF.

The app uses Leaflet with OpenStreetMap tiles for shared orchard locations. The map has status, variety, and maturity filters, selected-orchard details, and a weather layer populated from validated XML measurements. Weather, maturity, reference, and mill capacity data are imported through XSD-validated XML; these feeds are not connected to live external providers. Notifications are stored in the app; no SMS or email provider is configured.

Resource records support create, edit, availability windows, and protected deletion. Administrators can update account roles and disable access while preserving an active administrator. The collection manager dashboard includes seasonal and selected-period performance metrics. See the use-case traceability table for the remaining provider and workflow boundaries.

The Gemini Developer API call is made by the backend using GEMINI_API_KEY from the local .env. The browser bundle contains no key. Gemini errors distinguish quota exhaustion from configuration and temporary service failures. The assistant sends the user message plus role-level context and limited aggregate farmer counts; avoid entering personal or confidential data.

Install Python 3.11+, then run python -m pip install -r requirements.txt. Copy .env.example to .env and add the key locally. Never include .env or the SQLite database in a source archive.
