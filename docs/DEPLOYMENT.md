# Deployment

Use the Linux development procedure in [README.md](../README.md). Set immutable image references and unique secrets before starting Compose. Use an isolated and dedicated Docker daemon. Only the broker receives its socket. Keep PostgreSQL, Redis and broker services off public interfaces. The API is published on loopback for the development profile.

Run `docker compose exec worker verigym doctor --strict`. A failing preflight means that the runner stops before starting evaluation work. Preserve PostgreSQL metadata and artifact backups together. Use a separate deployment profile and validate stronger isolation before considering public access.
