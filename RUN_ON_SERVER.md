# Run on a normal server / VPS (Docker)

1. `cp sample.env .env` and fill TOKEN, API_ID, API_HASH, STRING1, MONGO_URI, OWNER_ID, LOGGER_ID
2. `docker compose up -d --build`
3. `docker compose logs -f`

Update later: `git pull` then `docker compose up -d --build`.
Both bots (music + management) run in one container with the same token.
No web server is started because PORT is not set.
