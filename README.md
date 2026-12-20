# MExtract

Turns a video page URL into a playable stream link.

```
your backend ──POST /resolve──► app  (its own headless Firefox opens the page,
     │                           │    the app watches its network traffic)
     │  ◄── {kind, src} ─────────┤
     │                           ▼
     │                         redis  (stream records: url + headers to replay)
     ▼                           ▲
player (hls.js / <video>) ──GET src──► app ──► video CDN
```

Two services:

- **app** (one image, Firefox included) does both halves of the job, in two
  parts of one process:
  - *sniffer* (`POST /resolve`) opens the page in Firefox, starts playback and
    catches the first `.m3u8` (or MP4) plus the request headers the player sent
    for it. It stores them as a *stream record* in Redis and returns a link to it.
    One Firefox runs for the app's lifetime; each sniff gets a fresh, isolated
    context in it.
  - *proxy* (`GET /s/...`, the link) looks up the record for each request,
    fetches from the CDN with its headers, and rewrites HLS playlists so every
    follow-up request comes back through it. It only fetches from the stream's
    own hosts.
- **redis** ([Valkey](https://valkey.io), Redis-compatible) holds the stream
  records. Only the app can reach it.

`compose.yaml` is for local testing and also runs **browserless**, a remote
Firefox that the app drives instead of its own. Set `BROWSER_WS_URL=` (empty) in
`.env` to use the app's built-in Firefox instead; the app image is the same either way.

## Run

```sh
cp .env.example .env      # fill in REDIS_PASSWORD, API_KEY, BROWSERLESS_TOKEN
docker compose up -d --build
```

The app listens on `:8100`.

## API

`POST /resolve` with header `X-API-Key: <API_KEY>`:

```json
{ "url": "https://example.com/video/123", "debug": false }
```

```json
{
  "kind": "hls",
  "src": "http://localhost:8100/s/k7Qp2mX9vR4tL8wNa1b2cQ/pl?u=https%3A%2F%2Fcdn.example.com%2Fmaster.m3u8",
  "upstream": "https://cdn.example.com/master.m3u8"
}
```

- `src`: hand it to the player. With `kind: "hls"` use hls.js (Safari plays it natively); with `"mp4"` set it as the `<video>` src.
- `upstream`: the stream's own URL. If the CDN needs no special headers and sends CORS headers, the player can use it directly and skip the proxy.
- `src` keeps working as long as the CDN accepts the stored request. If it stops, resolve again.
- `debug: true` sniffs even if cached (and replaces the cached record), and adds `trace` (request timeline) and `screenshot` (base64 JPEG). Use it when a cached record plays the wrong thing, e.g. an ad.

Errors: `401` bad key, `403` not a public address, `422` no stream found, `503` browser or Redis unavailable.

### Caching

Resolving the same page again reuses its record:

- checked less than a minute ago: returned as is;
- otherwise the app requests the playlist once with the stored headers. If it
  still answers, the record is returned; if not, the page is sniffed again
  and the new record replaces (and deletes) the old one;
- if the CDN wrote an expiry into the URL (`exp=`, `expires=`, Akamai tokens…),
  a record never outlives it and is sniffed again 10 minutes before.
  Records without such an expiry are deleted `KEEP_RECORDS_DAYS` (30) days
  after they were last found working.

So resolving episodes ahead of time is cheap, and a player that gets an error
mid-playback just resolves again.

## Redis contents

Per stream, a few KB; no video data and no segment URLs:

```
stream:{id}          hash    url, kind, headers (JSON), page, created, checked, hard_expires
stream:{id}:hosts    set     hosts the proxy may fetch from for this stream
page:{sha256(url)}   string  id of the latest stream for that page
```

All three expire together: at `hard_expires`, or else `KEEP_RECORDS_DAYS` after the record was last found working. The format is defined in `mextract/common/redis/store.py`, reads and writes in `mextract/common/redis/client.py`.
Users (see the `redis` service in `compose.yaml`): `app` reads and writes
`stream:*` and `page:*`, `default` is off.

## Configuration

See `.env.example`. The important ones:

| Variable | |
|---|---|
| `REDIS_PASSWORD` | Password of the app's Redis user. |
| `API_KEY` | Required. Callers of `POST /resolve` send it as `X-API-Key`; the endpoint is public wherever the links are. |
| `PUBLIC_URL` | The app's URL **as the browser sees it** (e.g. `https://media.example.com`); goes into every `src`. |
| `ALLOWED_ORIGINS` | Sites allowed to play through the proxy (CORS). |
| `MAX_CONCURRENT` | Sniffs at once (each is one Firefox context). |
| `KEEP_RECORDS_DAYS` | How long records without a CDN expiry are kept after they last worked. |
| `BROWSER_WS_URL`, `BROWSERLESS_TOKEN` | Remote Firefox (Browserless) to use instead of the built-in one. Compose points it at its browserless service; empty `BROWSER_WS_URL` = built-in. |

## Inside another compose project

Pull in its services with Compose's `include`:

```yaml
include:
  - path: ../MExtract/compose.yaml
    env_file: ../MExtract/.env
```

Your backend then calls `http://app:8000/resolve` over the default network.
Redis stays on its own network, out of its reach.

## Local development

```sh
pip install -r requirements.txt
playwright install firefox
uvicorn mextract.app:app
```

It needs a Redis and the variables from `.env.example` (`REDIS_URL` instead of
`REDIS_PASSWORD`, e.g. `redis://localhost:6379/0`).
