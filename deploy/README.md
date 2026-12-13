# Deploy

A single container behind Caddy on a Linux host.

1. Create `deploy/.env` with a long random secret (never commit it):
   `RESEARCH_SECRET_KEY=<output of python3 -c "import secrets; print(secrets.token_hex(32))">`
2. Build and start: `docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build`
3. The app listens on `127.0.0.1:5005` only. Add `Caddyfile.snippet` to the host Caddyfile for HTTPS.
4. Check it: `bash deploy/smoke.sh` (or `bash deploy/smoke.sh https://your-host`).

Data lives in the `research-data` volume (`/data/research.db`). The demo account is seeded on first start; delete it or change its password on a public host.
