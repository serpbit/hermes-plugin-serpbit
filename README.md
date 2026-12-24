# hermes-plugin-serpbit

[Serpbit](https://serpbit.com/?ref=github-hermes) for [Hermes Agent](https://github.com/NousResearch/hermes-agent). One plugin, two
backends, use either or both:

- **Web search.** `web_search` gets Google's results: title, address and snippet for each result.
- **Cloud browser.** Hermes' browser tools drive a hosted Chrome on a home (residential) connection in the country
  you pick, for sites that block data-center traffic.

## Install

```bash
hermes plugins install serpbit/hermes-plugin-serpbit --enable
```

Create a key at [app.serpbit.com/keys](https://app.serpbit.com/keys?ref=github-hermes) and give it to Hermes as `SERPBIT_API_KEY`, with
`hermes tools` or in `~/.hermes/.env`:

```bash
SERPBIT_API_KEY=sb_live_...
```

Then pick what Serpbit should do:

```bash
hermes config set web.search_backend serpbit        # web_search through Serpbit
hermes config set browser.cloud_provider serpbit    # browser tools on Serpbit's Chrome
```

Requires Hermes 1.0.0 or later.

## Web search

Each `web_search` call reads one Google results page and returns up to 10 results (Hermes' `limit`, 5 by default).
The plugin asks for Google's phone page: there each result links to the site itself, while the desktop page sends
signed-out visitors through Google's redirect for many results. A result still behind Google's redirect is left out.

This backend searches only. Leave `web_extract` on another backend.

## Cloud browser

Each Hermes browser task opens one Serpbit session and ends it when the task ends. Hermes drives the session over CDP,
the same way it drives a local Chrome. A session ends by itself after its time to live (15 minutes unless you set
`SERPBIT_TTL`) or after 10 idle minutes. When a session has ended, Hermes opens a new one on its next browser call.

- **CAPTCHAs.** The browser solves a Cloudflare Turnstile or reCAPTCHA v2 widget that is still unsolved a few seconds
  after it shows. Each solve is billed as 1 MB of traffic, only when the page takes the answer. Set
  `SERPBIT_SOLVE_CAPTCHAS=false` to leave CAPTCHAs to the agent.
- **Saved profiles.** With `SERPBIT_PROFILE`, a session starts from that profile's cookies and logins. By default it
  does not save them back, so a Hermes task never changes the profile. Set `SERPBIT_PROFILE_SAVE=true` to save the
  session's cookies and logins into the profile when the session ends.

## Options

Optional. Set them next to the key.

| Variable | What it does | Example |
|---|---|---|
| `SERPBIT_COUNTRY` | Country of the search results and of the browser's exit (two letters) | `de` |
| `SERPBIT_LANGUAGE` | Language of the search results | `de` |
| `SERPBIT_PLATFORM` | What the browser presents: `linux`, `windows` or `macos` | `windows` |
| `SERPBIT_PROFILE` | A saved browser profile to start from (cookies, logins), by id | `p_...` |
| `SERPBIT_PROFILE_SAVE` | `true` saves the session's cookies and logins back into that profile at the end (default `false`) | `true` |
| `SERPBIT_SOLVE_CAPTCHAS` | `false` stops the browser solving Turnstile and reCAPTCHA v2 widgets (default `true`) | `false` |
| `SERPBIT_TTL` | Session time to live in seconds, up to 86400 | `1800` |
| `SERPBIT_API_URL` | Another API address (https only), for testing | `https://api.serpbit.com` |

## What the plugin sends, and where

- **Network.** The plugin calls only Serpbit's API, `https://api.serpbit.com` (or `SERPBIT_API_URL`): `GET /v1/search`
  for a search, `POST /v1/browser/sessions` to open a session and `DELETE /v1/browser/sessions/{id}` to end it. The
  browser then loads the pages Hermes asks for through Serpbit's residential exits.
- **Your data.** Serpbit receives your search queries and, through the browser, the pages Hermes opens and what it
  types into them. Serpbit's privacy policy: [serpbit.com/privacy](https://serpbit.com/privacy/?ref=github-hermes).
- **CAPTCHA solving.** On by default: Serpbit's browser solves Turnstile and reCAPTCHA v2 widgets through a
  CAPTCHA-solving service, and each solve is billed as 1 MB of traffic. `SERPBIT_SOLVE_CAPTCHAS=false` turns it off.
- **Saved profiles.** Read only by default. Cookies and logins are written back to a saved profile on Serpbit's side
  only with `SERPBIT_PROFILE_SAVE=true`.
- **Your key.** Read through Hermes' secret scope (`agent.secret_scope.get_secret`), sent only to Serpbit's API as a
  bearer token, and removed from every error message. The plugin never stores it.
- **Logs.** The plugin logs a query's length, not the query, and never logs the browser's connect address, which
  holds the session's token.
- **Nothing else.** No telemetry, no files written, no subprocesses, no updates of its own. Requests carry a
  `User-Agent` of `hermes-plugin-serpbit/<version>`.

## Price

10,000 credits are $1. You buy them once, from $10, and they don't expire. The free plan has 3,000 credits a month with
no card, which is 1,000 searches.

- **A search** is 3 credits, and a failed one is free.
- **The browser** spends the same credits by traffic: 10,000 a GB, after 1 GB free to try. A session is billed at least
  1 MB, and at least 10 MB for each hour it is open.

All prices: [serpbit.com/pricing](https://serpbit.com/pricing/?ref=github-hermes).

## Tests

The tests fake Serpbit's API, so they need no key and no network. Run them in a Hermes environment, or point
`HERMES_AGENT_PATH` at a hermes-agent checkout:

```bash
cd hermes-plugin-serpbit/tests
HERMES_AGENT_PATH=/path/to/hermes-agent python -m pytest
hermes plugins validate /path/to/hermes-plugin-serpbit
```

## Support

support@serpbit.com, or an issue in this repository.

## License

MIT
