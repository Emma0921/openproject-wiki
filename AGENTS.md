# AGENTS.md — opwiki

Machine-oriented guide for AI coding agents working on or with this repository.
Human docs: `README.md`. Design record: `docs/SPEC.md`. Claude Code skill: `skills/opwiki/SKILL.md`.

## 1. What this is

`opwiki` is a **read-only** Python CLI that reads OpenProject wiki pages.
OpenProject 17.x API v3 exposes no wiki list and no wiki body, and API keys cannot open web pages,
so opwiki signs in through the web login form with a personal account and exports/scrapes pages.

- Target instance: set `OPWIKI_HOST` (precedence: environment variable > `.env` next to `opwiki.py` >
  `host` in `~/.config/opwiki/config.toml`). Copy `.env.example` to `.env`. `.env` is git-ignored:
  never commit it and never hard-code a host, account name or internal path in code or docs.
- Single file: `opwiki.py`. Python ≥3.11 (uses `tomllib`). Deps: `requirements.txt`.
- Verified against OpenProject 17.4.1.

## 2. Hard rules (do not break)

1. **GET only.** The only non-GET request in the program is the login form POST in `Client._login()`.
   Do not add `post/put/patch/delete/request(` calls. Verify after any change:
   `grep -nE "\.(post|put|patch|delete|request)\(" opwiki.py` → exactly one line, inside `_login`.
2. **Agents never log in.** Do not run `opwiki login`; a human runs it in their own terminal
   (it needs a TTY for `getpass`). If a command exits 2, report and stop.
3. **Never read or print secrets.** Password and session cookies live in the OS credential store
   (`keyring`, service `opwiki:<host netloc>`, entries `password:<user>` and `session:<user>`).
   Do not call keyring functions from ad-hoc scripts, and do not put session cookie values in
   commands or output.
4. The login account may have write or admin rights in OpenProject. Rules 1–3 are then the only
   read-only guarantee. Do not weaken them.
5. Do not follow redirects or fetch URLs outside the configured host (`_raw_get` enforces this).

Recommended Claude Code deny rules (`.claude/settings.json` → `permissions.deny`):

```json
"Bash(opwiki login:*)", "Bash(opwiki.cmd login:*)",
"Bash(*keyring get*)", "Bash(*keyring set*)", "Bash(*keyring del*)",
"Bash(*get_password*)", "Bash(*set_password*)", "Bash(*delete_password*)",
"Bash(*_open_project_session*)"
```

## 3. Commands

| Command | Purpose | Output |
|---|---|---|
| `opwiki login [--username U] [--host H]` | human only; stores password + session | text |
| `opwiki logout [--forget-password]` | clear session (and password) | text |
| `opwiki status [--json]` | host, user, password stored, session valid | text / JSON |
| `opwiki read <url \| project/slug \| project slug> [--version N] [--json]` | full page | Markdown with front matter / JSON |
| `opwiki list <project> [--since YYYY-MM-DD] [--json]` | wiki tree; with `--since`, pages whose latest version is on/after date | tree / Markdown table / JSON |
| `opwiki history <page> [--json]` | versions: version, updated_at, author, comment | Markdown table / JSON |
| `opwiki diff <page> <v1> <v2> [--changes-only] [--json]` | compare versions; `{+added+}` `[-removed-]` | Markdown / JSON |
| `opwiki search <query> [--project P] [--limit N] [--json]` | wiki-only search | list / JSON |
| `opwiki _probe <path>...` | dev only: status, type, size, `<title>`; never body | TSV |

`read` front matter keys: `title` (JSON-quoted), `project`, `slug`, `version` (if given), `url`,
`source` (`md-export` | `html-converted`), `fetched_at` (ISO 8601 with offset).

Project identifier = the URL segment after `/projects/`. It can differ from the display name.

## 4. Exit codes

| Code | Meaning | Agent action |
|---|---|---|
| 0 | OK | — |
| 1 | other error (incl. `OPWIKI_HOST` not set, HTTP 403) | report message |
| 2 | bad credentials / not logged in / re-login failed | ask the human to run `opwiki login`; stop |
| 3 | account locked or 2FA required | ask the human to check the account; stop |
| 4 | network | report |
| 5 | page / project not found | check identifier / slug |

Never retry login in a loop. The client itself re-logs in at most once per request.

## 5. Server facts (OpenProject 17.4.1)

### Login flow
`GET /login` (scrape `authenticity_token`) → `POST /login` (`username`, `password`, `autologin=1`)
→ 302 `/two_factor_authentication/request` → 302 `/login/two_factor_authentication/<one-time token>`
→ 302 `/my/page` (sets `autologin` + new `_open_project_session`).
For an account with no 2FA device no code is asked, but **every redirect must be followed**.
Stopping after the first hop yields no session. Redirect to `…/failure`, `two_factor_devices` or an
OTP form → `AccountLocked` (exit 3). Success is confirmed by `GET /my/account` → 200.

### Routes
| Need | Route | Notes |
|---|---|---|
| Markdown export | `/projects/<p>/wiki/<slug>.markdown[?version=N]` | `text/plain`; title in `Content-Disposition` `filename*=UTF-8''…`; decode body as UTF-8 (requests guesses ISO-8859-1) |
| HTML page | `/projects/<p>/wiki/<slug>[?version=N]` | body in `.wiki-content` (fallback source) |
| Tree | `/projects/<p>/wiki/index` | `.wiki-content ul.pages-hierarchy` → `li > span.tree-menu--item[slug] > a.tree-menu--title`; nested `ul` = children |
| History | `/projects/<p>/wiki/<slug>/history` | `table tbody tr` with `td.id`, `td.updated_at`, `td.author`, `td.comments` |
| Diff | `/projects/<p>/wiki/<slug>/diff?version=<to>&version_from=<from>` | `.text-diff` with `<ins>` / `<del>` |
| Search | `/search?q=…&filter=wiki_pages&scope=all` or `/projects/<p>/search?q=…&filter=wiki_pages` | `#search-results dt` (class contains `wiki`) + following `dd .description`; unwrap `.search-highlight`; next page via `offset=` link |
| Projects (session works) | `/api/v3/projects?pageSize=200` | to enumerate identifiers |

Routes that do **not** exist: `<slug>.md`, `<slug>.txt`, `<slug>/export.md`, `wiki/date_index`.
A non-existent slug returns the "new wiki page" form (HTTP 200), so `.markdown` of a missing page is
HTML, not `text/plain`; `read` then fails on missing `.wiki-content` → exit 5.
A project with the wiki module disabled returns 404 on `wiki/index`; no wiki permission returns 403.

### Dates
History shows e.g. `2026年12月03日 08:19 AM` (zh-TW UI) or `12/03/2026 08:19 AM` in the account's
display time zone. `parse_op_datetime()` → `2026-12-03T08:19` (no offset). The index page shows only
relative times, so `list --since` fetches every page's history (N+1 requests).
Renaming a page does not create a version, so rename dates cannot be found.

### Search quirks
`wiki_pages=1` does not filter; `filter=wiki_pages` does. Result URLs use the page **title** as slug;
`read` accepts them.

## 6. Environment notes (Windows + Git Bash)

- Git Bash rewrites args starting with `/` into Windows paths when calling native exes.
  `bin/opwiki` sets `MSYS_NO_PATHCONV=1` and passes the script path via `cygpath -w`.
- `bin/opwiki` must keep LF line endings (`.gitattributes`).
- stdout/stderr are reconfigured to UTF-8. Broken pipes (`| head`) exit 0 quietly.

## 7. Working on the code

- Probe first, then implement: `opwiki _probe <paths>` prints metadata only.
- Selectors for `list`, `history`, `diff`, `search` depend on HTML structure; re-verify after an
  OpenProject upgrade.
- Smoke set after any change (needs a logged-in session; replace `<p>` / `<slug>` with a real page):
  ```
  opwiki status
  opwiki read <p>/<slug> | head
  opwiki list <p> --since <YYYY-MM-DD>
  opwiki history <p> <slug>
  opwiki diff <p>/<slug> 1 2 --changes-only
  opwiki search <word> --limit 3
  opwiki read <p>/no-such-page   # expect exit 5
  ```
- Then re-run the GET-only grep (rule 1) and confirm no host, account or local path was added:
  `git grep -nE "https://[a-z0-9.-]+\.(app|com|net|tw)" -- ':!*.example' ':!README.md'`.

## 8. Design history

1. Requirements interview → `docs/SPEC.md` (read-only, personal account, OS keyring, one automatic
   re-login, Markdown export first with HTML fallback, 8 commands, manual use first).
2. Built `login` / `logout` / `status` / `_probe`. First login was a false success (stopped at the
   first redirect); fixed by following the full 2FA redirect chain and confirming via `/my/account`.
3. Probed routes: found the `.markdown` export and that `date_index` does not exist.
4. Built `read`; verified against a manually copied page (character counts within 0.1%).
5. Built `list`, `history`, `diff`, `search`; fixed search highlight spacing and project field.
6. Added Claude Code deny rules, docs, the skill, and moved the host to `OPWIKI_HOST`.

## 9. Not done / open

- Login-failure lockout threshold not tested (avoid locking a real account).
- No automated test suite; the smoke set needs a live server.
- Using a separate read-only account instead of a personal one would remove the write-session risk.
