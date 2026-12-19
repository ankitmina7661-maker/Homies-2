# Deploy on Render (Web Service)

1. Push this folder to GitHub, then in Render: New > Blueprint (it reads `render.yaml`), or New > Web Service > Docker.
2. Fill the environment variables: TOKEN, API_ID, API_HASH, STRING1, MONGO_URI, LOGGER_ID, OWNER_ID (API_URL / API_KEY if you use them).
   The management bot reuses TOKEN, you do not need to set BOT_TOKEN.
3. Render sets PORT itself; the music bot then opens a tiny web server on `/` and `/health`,
   so Render accepts it as a Web Service. It also pings its own public URL every 10 minutes (RENDER_EXTERNAL_URL).
4. The disk in render.yaml keeps the management bot database across deploys. Disks need a paid plan.
   Without a disk, warns/notes/filters/settings reset on every deploy or restart.

Plan: `standard` (2 GB) for /vplay; `starter` (512 MB) is too small for both bots plus video.
Render's free plan sleeps and has only 512 MB, so it is not suitable.

## Commands renamed so the two bots do not clash
| Music bot command | Why |
|---|---|
| /mstop (or /end) | /stop is the management bot's "remove filter" |
| /msettings | /settings belongs to management |
| /mstats | /stats belongs to management |
| /mbroadcast, /mgcast | /broadcast belongs to management |
| /vmute, /vunmute | /mute and /unmute belong to management |
