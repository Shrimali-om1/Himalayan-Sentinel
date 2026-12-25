# Limitations

Himalayan Sentinel is an experimental academic prototype. It provides no official warnings or emergency-response advice.

- The default boundary and screening point locations are illustrative. They do not represent administrative boundaries or verified hazard sites.
- Copernicus GLO-30 is a surface model. Its nominal 30 m sampling, vegetation, buildings and variable vertical accuracy limit local slope estimates. Derived previews and statistics depend on the input coverage and projection.
- Open-Meteo values are model and forecast products, not ground-station observations. A shared point forecast cannot establish rainfall at each screening location.
- OSM coverage may be incomplete or outdated. Separate mapped objects may describe the same real-world place. Clipping and category precedence affect counts. Retain © OpenStreetMap contributors attribution and ODbL terms.
- Screening weights and thresholds are uncalibrated. Scores are not landslide probabilities. Proximity does not establish damage or river blockage.
- The chain is hypothetical. No physical flood or river-blockage simulation is implemented. User reports remain unverified.
- SQLite is an explicitly labelled demo fallback. PostGIS validation used an isolated native PostgreSQL 18/PostGIS 3.7 database. The existing service on port 5432 required credentials unavailable to this session and was left untouched.
- Browser verification was stopped by the user during the desktop check. API, CORS, build and automated checks provide partial verification of the interface.
