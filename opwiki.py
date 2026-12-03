"""opwiki: read-only CLI for OpenProject wiki pages (see SPEC.md).

Read-only by design: the only non-GET request this program ever sends is the
login form POST in Client._login(). Do not add other methods.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import sys
import tomllib
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlparse

import keyring
import requests
from bs4 import BeautifulSoup
from markdownify import markdownify

ENV_FILE = Path(__file__).resolve().parent / ".env"  # OPWIKI_HOST=https://openproject.example.com
CONFIG_PATH = Path.home() / ".config" / "opwiki" / "config.toml"
TIMEOUT = 30

# Exit codes (SPEC 4): agents map these to 【缺】<reason>
EXIT_OK, EXIT_OTHER, EXIT_BAD_CREDENTIALS, EXIT_LOCKED, EXIT_NETWORK, EXIT_NOT_FOUND = 0, 1, 2, 3, 4, 5


class OpwikiError(Exception):
    code = EXIT_OTHER


class BadCredentials(OpwikiError):
    code = EXIT_BAD_CREDENTIALS


class AccountLocked(OpwikiError):
    code = EXIT_LOCKED


class NetworkError(OpwikiError):
    code = EXIT_NETWORK


class NotFound(OpwikiError):
    code = EXIT_NOT_FOUND


# ---------------------------------------------------------------- config

def load_dotenv(path: Path = ENV_FILE) -> None:
    """Minimal .env reader (KEY=VALUE lines). Real environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_config(require_host: bool = True) -> dict:
    """Host precedence: OPWIKI_HOST env var > .env next to opwiki.py > host in config.toml."""
    load_dotenv()
    cfg = {"host": "", "username": ""}
    if CONFIG_PATH.exists():
        with CONFIG_PATH.open("rb") as f:
            cfg.update(tomllib.load(f))
    cfg["host"] = (os.environ.get("OPWIKI_HOST") or cfg["host"]).rstrip("/")
    if require_host and not cfg["host"].startswith("https://"):
        raise OpwikiError("未設定 OpenProject 網址：請在 .env 設定 OPWIKI_HOST=https://…（參考 .env.example）")
    return cfg


def save_config(cfg: dict) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    lines = [f'{k} = "{v}"' for k, v in cfg.items() if isinstance(v, str)]
    CONFIG_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _service(host: str) -> str:
    return f"opwiki:{urlparse(host).netloc}"


# ---------------------------------------------------------------- client

class Client:
    """HTTP client that only does GET, plus the single login POST."""

    def __init__(self, cfg: dict):
        self.host = cfg["host"]
        self.username = cfg["username"]
        self.service = _service(self.host)
        self.http = requests.Session()
        self.http.headers["User-Agent"] = "opwiki/0.1"
        self._load_session()

    # --- secrets (never printed) ---
    def _password(self) -> str | None:
        return keyring.get_password(self.service, f"password:{self.username}")

    def _load_session(self) -> None:
        raw = keyring.get_password(self.service, f"session:{self.username}") if self.username else None
        if not raw:
            return
        for c in json.loads(raw):
            self.http.cookies.set(c["name"], c["value"], domain=c["domain"], path=c["path"])

    def _save_session(self) -> None:
        jar = [{"name": c.name, "value": c.value, "domain": c.domain, "path": c.path} for c in self.http.cookies]
        keyring.set_password(self.service, f"session:{self.username}", json.dumps(jar))

    def clear_session(self) -> None:
        try:
            keyring.delete_password(self.service, f"session:{self.username}")
        except keyring.errors.PasswordDeleteError:
            pass
        self.http.cookies.clear()

    # --- transport ---
    def _raw_get(self, path: str) -> requests.Response:
        url = path if path.startswith("http") else urljoin(self.host + "/", path.lstrip("/"))
        if urlparse(url).netloc != urlparse(self.host).netloc:
            raise OpwikiError(f"refusing to fetch outside {self.host}")
        try:
            return self.http.get(url, allow_redirects=False, timeout=TIMEOUT)
        except requests.RequestException as e:
            raise NetworkError(f"連不上伺服器：{type(e).__name__}") from None

    @staticmethod
    def _is_login_redirect(r: requests.Response) -> bool:
        return r.status_code in (301, 302, 303) and "/login" in r.headers.get("Location", "")

    def get(self, path: str) -> requests.Response:
        """GET with one automatic re-login when the session has expired (SPEC 4)."""
        r = self._raw_get(path)
        if self._is_login_redirect(r) or r.status_code == 401:
            self._login()
            r = self._raw_get(path)
            if self._is_login_redirect(r) or r.status_code == 401:
                raise BadCredentials("重新登入後仍被導回登入頁")
        # follow ordinary (non-login) redirects inside the host, a few hops at most
        hops = 0
        while r.status_code in (301, 302, 303, 307, 308) and hops < 5:
            loc = r.headers.get("Location", "")
            if "/login" in loc:
                raise BadCredentials("被導回登入頁")
            r = self._raw_get(loc)
            hops += 1
        if r.status_code == 404:
            raise NotFound(f"找不到頁面：{path}")
        if r.status_code >= 400:
            raise OpwikiError(f"HTTP {r.status_code}：{path}")
        return r

    def _login(self) -> None:
        """The one and only non-GET request in this program."""
        if not self.username:
            raise BadCredentials("尚未設定帳號，請先執行 opwiki login")
        password = self._password()
        if not password:
            raise BadCredentials("認證管理員裡沒有密碼，請先執行 opwiki login")
        self.http.cookies.clear()
        page = self._raw_get("/login")
        m = re.search(r'name="authenticity_token" value="([^"]+)"', page.text)
        if not m:
            raise OpwikiError("登入頁格式改變，找不到 authenticity_token")
        try:
            r = self.http.post(
                urljoin(self.host + "/", "login"),
                data={"authenticity_token": m.group(1), "username": self.username,
                      "password": password, "autologin": "1"},
                allow_redirects=False, timeout=TIMEOUT,
            )
        except requests.RequestException as e:
            raise NetworkError(f"連不上伺服器：{type(e).__name__}") from None
        # Success path observed on 17.4.1 (no 2FA device):
        #   POST /login -> /two_factor_authentication/request -> /login/two_factor_authentication/<token>
        #   -> /my/page (sets autologin + new session cookie). Follow it with GETs only.
        hops = 0
        while r.status_code in (301, 302, 303) and hops < 6:
            loc = r.headers.get("Location", "")
            if "failure" in loc or "two_factor_devices" in loc or "otp" in loc:
                raise AccountLocked(f"兩步驟驗證未通過（{urlparse(loc).path}）")
            if urlparse(loc).path.rstrip("/") == "/login":
                break  # back on the login form = wrong credentials
            r = self._raw_get(loc)
            hops += 1
        if r.status_code == 200 and "/login" not in r.url.split("?")[0] and self.check():
            self._save_session()
            return
        if "two_factor" in r.url:
            raise AccountLocked("伺服器要求輸入兩步驟驗證碼，opwiki 目前不支援")
        flash = " ".join(t.get_text(" ", strip=True) for t in
                         BeautifulSoup(r.text, "html.parser").select(".op-toast, .flash, .errorExplanation, [role=alert]"))
        if re.search(r"lock|block|鎖|封|two.?factor|otp|驗證碼|兩步驟", flash, re.I):
            raise AccountLocked(f"帳號被鎖或要求兩步驟驗證：{flash[:120]}")
        raise BadCredentials(f"帳號或密碼錯誤：{flash[:120] or '登入未成功'}")

    def check(self) -> bool:
        r = self._raw_get("/my/account")
        return r.status_code == 200


# ---------------------------------------------------------------- commands

def cmd_login(args) -> int:
    cfg = load_config(require_host=not args.host)
    if args.host:
        cfg["host"] = args.host.rstrip("/")
    username = args.username or input(f"OpenProject 帳號 [{cfg['username']}]: ").strip() or cfg["username"]
    if not username:
        raise BadCredentials("未輸入帳號")
    password = getpass.getpass("密碼（不會顯示）: ")
    if not password:
        raise BadCredentials("未輸入密碼")
    cfg["username"] = username
    service = _service(cfg["host"])
    previous = keyring.get_password(service, f"password:{username}")
    keyring.set_password(service, f"password:{username}", password)
    client = Client(cfg)
    try:
        client._login()
    except OpwikiError:
        if previous is None:
            keyring.delete_password(service, f"password:{username}")
        else:
            keyring.set_password(service, f"password:{username}", previous)
        raise
    save_config(cfg)
    print(f"登入成功：{username} @ {cfg['host']}（密碼與 session 已存入 Windows 認證管理員）")
    return EXIT_OK


def cmd_logout(args) -> int:
    cfg = load_config()
    client = Client(cfg)
    client.clear_session()
    if args.forget_password and cfg["username"]:
        try:
            keyring.delete_password(client.service, f"password:{cfg['username']}")
        except keyring.errors.PasswordDeleteError:
            pass
        print("已清除 session 與密碼")
    else:
        print("已清除 session（密碼仍保留；加 --forget-password 一併刪除）")
    return EXIT_OK


def cmd_status(args) -> int:
    cfg = load_config()
    client = Client(cfg)
    has_pw = bool(cfg["username"] and client._password())
    valid = client.check() if cfg["username"] else False
    info = {"host": cfg["host"], "username": cfg["username"] or None,
            "password_stored": has_pw, "session_valid": valid}
    if args.json:
        print(json.dumps(info, ensure_ascii=False))
    else:
        print(f"主機：{info['host']}\n帳號：{info['username'] or '（未設定）'}\n"
              f"密碼已存：{'是' if has_pw else '否'}\nsession 有效：{'是' if valid else '否'}")
    return EXIT_OK


def parse_target(target: str, slug: str | None, host: str) -> tuple[str, str]:
    """Accept a full wiki URL, 'project/slug', or 'project slug'."""
    if target.startswith("http"):
        u = urlparse(target)
        if u.netloc != urlparse(host).netloc:
            raise OpwikiError(f"網址不在 {host}")
        m = re.match(r"/projects/([^/]+)/wiki/([^/?#]+)", unquote(u.path))
        if not m:
            raise OpwikiError(f"看不懂的 wiki 網址：{target}")
        return m.group(1), m.group(2)
    if slug:
        return target, slug
    if "/" in target:
        project, _, s = target.partition("/")
        return project, s
    raise OpwikiError("請給完整網址，或「專案代號 wiki代號」")


def _filename_title(cd: str) -> str | None:
    m = re.search(r"filename\*=UTF-8''([^;]+)", cd or "")
    if not m:
        return None
    return re.sub(r"\.md$", "", unquote(m.group(1)))


def fetch_page(client: Client, project: str, slug: str, version: int | None) -> dict:
    base = f"/projects/{quote(project)}/wiki/{quote(slug, safe='-_.~%')}"
    qs = f"?version={version}" if version else ""
    url = client.host + base + qs
    source, title, body = None, None, None
    try:
        r = client.get(base + ".markdown" + qs)
        if r.headers.get("Content-Type", "").startswith("text/plain"):
            source, title, body = "md-export", _filename_title(r.headers.get("Content-Disposition", "")), \
                r.content.decode("utf-8")
    except NotFound:
        pass
    if body is None:  # fallback: HTML page -> Markdown
        r = client.get(base + qs)
        soup = BeautifulSoup(r.content.decode("utf-8"), "html.parser")
        node = soup.select_one(".wiki-content")
        if node is None:
            raise NotFound(f"找不到 wiki 內文：{project}/{slug}")
        source, body = "html-converted", markdownify(str(node), heading_style="ATX").strip() + "\n"
        t = soup.title.get_text(strip=True) if soup.title else ""
        title = t.split("|", 1)[1].strip() if "|" in t else t
    return {"title": title or slug, "project": project, "slug": slug, "version": version, "url": url,
            "source": source, "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "content": body}


def cmd_read(args) -> int:
    cfg = load_config()
    client = Client(cfg)
    project, slug = parse_target(args.target, args.slug, cfg["host"])
    page = fetch_page(client, project, slug, args.version)
    if args.json:
        print(json.dumps(page, ensure_ascii=False))
        return EXIT_OK
    meta = {k: page[k] for k in ("title", "project", "slug", "version", "url", "source", "fetched_at")
            if page[k] is not None}
    print("---")
    for k, v in meta.items():
        print(f"{k}: {json.dumps(v, ensure_ascii=False) if k == 'title' else v}")  # quoted: titles may hold ':'
    print("---")
    sys.stdout.write(page["content"] if page["content"].endswith("\n") else page["content"] + "\n")
    return EXIT_OK


# ---------------------------------------------------------------- list / history / diff / search
# These parse OpenProject 17.4.1 HTML (SPEC 10); selectors may need updating after an upgrade.

def _soup(client: Client, path: str) -> BeautifulSoup:
    return BeautifulSoup(client.get(path).content.decode("utf-8"), "html.parser")


def _wiki_base(project: str, slug: str) -> str:
    return f"/projects/{quote(project)}/wiki/{quote(slug, safe='-_.~%')}"


def _next_href(soup: BeautifulSoup, seen: set) -> str | None:
    for a in soup.select("a[href]"):
        text = a.get_text(" ", strip=True)
        if a.get("rel") == ["next"] or re.search(r"下一|next|»|›", text, re.I) or "pagination--next" in " ".join(a.get("class", [])):
            href = a["href"]
            if href not in seen and not href.startswith("#"):
                return href
    return None


_ZH_DT = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日\s+(\d{1,2}):(\d{2})\s*(AM|PM|上午|下午)?", re.I)
_EN_DT = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})\s+(\d{1,2}):(\d{2})\s*(AM|PM)?", re.I)


def parse_op_datetime(text: str) -> str | None:
    """'2026年12月03日 08:19 AM' -> '2026-12-03T08:19' (the display time zone set on the OpenProject account)."""
    m = _ZH_DT.search(text)
    if m:
        y, mo, d, h, mi, ap = m.groups()
    else:
        m = _EN_DT.search(text)
        if not m:
            return None
        mo, d, y, h, mi, ap = m.groups()
    h = int(h)
    if ap and ap.upper() in ("PM", "下午") and h != 12:
        h += 12
    if ap and ap.upper() in ("AM", "上午") and h == 12:
        h = 0
    return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}T{h:02d}:{int(mi):02d}"


def fetch_index(client: Client, project: str) -> list[dict]:
    soup = _soup(client, f"/projects/{quote(project)}/wiki/index")
    root = soup.select_one(".wiki-content ul.pages-hierarchy") or soup.select_one("ul.pages-hierarchy")
    if root is None:
        raise NotFound(f"找不到 {project} 的 wiki 目錄")
    pages = []

    def walk(ul, depth, parent):
        for li in ul.find_all("li", recursive=False):
            item = li.select_one(".tree-menu--item")
            a = item.select_one("a.tree-menu--title") if item else None
            if not a:
                continue
            slug = item.get("slug") or unquote(a["href"].rsplit("/", 1)[-1])
            pages.append({"title": a.get_text(strip=True), "slug": slug, "depth": depth, "parent": parent,
                          "url": client.host + a["href"]})
            for sub in li.find_all("ul", recursive=False):
                walk(sub, depth + 1, slug)

    walk(root, 0, None)
    return pages


def fetch_history(client: Client, project: str, slug: str) -> list[dict]:
    path, seen, rows = _wiki_base(project, slug) + "/history", set(), []
    while path and len(seen) < 50:
        seen.add(path)
        soup = _soup(client, path)
        for tr in soup.select("table tbody tr"):
            cell = lambda cls: tr.select_one(f"td.{cls}")
            vid = cell("id")
            if not vid or not vid.get_text(strip=True).isdigit():
                continue
            when = cell("updated_at").get_text(" ", strip=True) if cell("updated_at") else ""
            rows.append({"version": int(vid.get_text(strip=True)), "updated_at": parse_op_datetime(when) or when,
                         "author": cell("author").get_text(" ", strip=True) if cell("author") else "",
                         "comment": cell("comments").get_text(" ", strip=True) if cell("comments") else ""})
        path = _next_href(soup.select_one("#content") or soup, seen)
        if path and "/history" not in path:
            break
    return sorted({r["version"]: r for r in rows}.values(), key=lambda r: r["version"])


def _md_table(rows: list[dict], cols: list[str]) -> str:
    esc = lambda v: str("" if v is None else v).replace("|", "\\|").replace("\n", " ")
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(esc(r.get(c)) for c in cols) + " |" for r in rows]
    return "\n".join(out)


def cmd_list(args) -> int:
    client = Client(load_config())
    pages = fetch_index(client, args.project)
    if args.since:
        try:
            since = datetime.strptime(args.since, "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            raise OpwikiError("--since 格式要 YYYY-MM-DD") from None
        kept = []
        for p in pages:
            hist = fetch_history(client, args.project, p["slug"])
            last = hist[-1] if hist else None
            p["updated_at"] = last["updated_at"] if last else None
            p["updated_by"] = last["author"] if last else None
            p["version"] = last["version"] if last else None
            if p["updated_at"] and p["updated_at"][:10] >= since:
                kept.append(p)
        pages = sorted(kept, key=lambda p: p["updated_at"], reverse=True)
    if args.json:
        print(json.dumps(pages, ensure_ascii=False))
    elif args.since:
        print(_md_table(pages, ["updated_at", "updated_by", "version", "title", "slug"]))
    else:
        for p in pages:
            print(f"{'  ' * p['depth']}- {p['title']}  ({p['slug']})")
    return EXIT_OK


def cmd_history(args) -> int:
    cfg = load_config()
    client = Client(cfg)
    project, slug = parse_target(args.target, args.slug, cfg["host"])
    rows = fetch_history(client, project, slug)
    if not rows:
        raise NotFound(f"找不到版本紀錄：{project}/{slug}")
    print(json.dumps(rows, ensure_ascii=False) if args.json else _md_table(rows, ["version", "updated_at", "author", "comment"]))
    return EXIT_OK


def fetch_diff(client: Client, project: str, slug: str, v_from: int, v_to: int) -> dict:
    path = f"{_wiki_base(project, slug)}/diff?version={v_to}&version_from={v_from}"
    soup = _soup(client, path)
    node = soup.select_one(".text-diff")
    if node is None:
        raise NotFound(f"找不到差異內容：{project}/{slug} v{v_from}→v{v_to}")
    added = [t.get_text(" ", strip=True) for t in node.find_all("ins")]
    removed = [t.get_text(" ", strip=True) for t in node.find_all("del")]
    for t in node.find_all("ins"):
        t.replace_with(f"{{+{t.get_text()}+}}")
    for t in node.find_all("del"):
        t.replace_with(f"[-{t.get_text()}-]")
    body = markdownify(str(node), heading_style="ATX").strip() + "\n"
    return {"project": project, "slug": slug, "from": v_from, "to": v_to, "url": client.host + path,
            "added": added, "removed": removed, "content": body}


def cmd_diff(args) -> int:
    cfg = load_config()
    client = Client(cfg)
    pos = args.args
    if len(pos) not in (3, 4) or not (pos[-1].isdigit() and pos[-2].isdigit()):
        raise OpwikiError("用法：opwiki diff <網址|專案/代號|專案 代號> <版本1> <版本2>")
    project, slug = parse_target(pos[0], pos[1] if len(pos) == 4 else None, cfg["host"])
    v1, v2 = sorted((int(pos[-2]), int(pos[-1])))
    d = fetch_diff(client, project, slug, v1, v2)
    if args.json:
        print(json.dumps(d, ensure_ascii=False))
        return EXIT_OK
    print(f"---\nproject: {project}\nslug: {slug}\nfrom: {v1}\nto: {v2}\nurl: {d['url']}\n"
          f"added: {len(d['added'])}\nremoved: {len(d['removed'])}\n---")
    if args.changes_only:
        lines = [l for l in d["content"].splitlines() if "{+" in l or "[-" in l]
        print("\n\n".join(lines) if lines else "（兩個版本內文相同）")
    else:
        sys.stdout.write(d["content"])
    return EXIT_OK


def fetch_search(client: Client, query: str, project: str | None, limit: int) -> list[dict]:
    base = f"/projects/{quote(project)}/search" if project else "/search"
    path = f"{base}?q={quote(query)}&filter=wiki_pages" + ("" if project else "&scope=all")
    seen, hits = set(), []
    while path and len(hits) < limit and len(seen) < 20:
        seen.add(path)
        soup = _soup(client, path)
        dl = soup.select_one("#search-results")
        if dl is None:
            break
        for dt in dl.find_all("dt"):
            if "wiki" not in " ".join(dt.get("class", [])):
                continue
            a = dt.select_one("a[href]")
            if not a:
                continue
            dd = dt.find_next_sibling("dd")
            for hl in dt.select(".search-highlight") + (dd.select(".search-highlight") if dd else []):
                hl.unwrap()  # keep highlighted words glued to their neighbours
            dt.smooth()
            if dd:
                dd.smooth()
            proj = dt.select_one(".project")
            m = re.match(r"/projects/([^/]+)/wiki/", a["href"])
            desc = dd.select_one(".description") if dd else None
            hits.append({"title": re.sub(r"^.*?維基[:：]\s*", "", a.get_text("", strip=True)),
                         "project": m.group(1) if m else project,
                         "project_name": proj.get_text(strip=True) if proj else None,
                         "url": client.host + a["href"],
                         "snippet": re.sub(r"\s+", " ", desc.get_text(" ", strip=True))[:200] if desc else ""})
        path = _next_href(dl.parent or soup, seen)
        if path and "search" not in path:
            break
    return hits[:limit]


def cmd_search(args) -> int:
    client = Client(load_config())
    hits = fetch_search(client, args.query, args.project, args.limit)
    if args.json:
        print(json.dumps(hits, ensure_ascii=False))
    elif not hits:
        print("（沒有符合的 wiki 頁面）")
    else:
        for h in hits:
            print(f"- [{h['project_name'] or h['project']}] {h['title']}\n  {h['url']}\n  {h['snippet']}")
    return EXIT_OK


def cmd_probe(args) -> int:
    """Development only: report status/type/size of pages, never their content."""
    client = Client(load_config())
    for path in args.paths:
        try:
            r = client.get(path)
            title = re.search(r"<title>(.*?)</title>", r.text, re.S)
            print(f"{r.status_code}\t{r.headers.get('Content-Type', '')}\t{len(r.content)}B\t"
                  f"{(title.group(1).strip()[:60] if title else '-')}\t{path}")
        except OpwikiError as e:
            print(f"ERR{e.code}\t{e}\t{path}")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="opwiki", description="唯讀讀取 OpenProject wiki")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("login", help="輸入密碼並登入")
    s.add_argument("--username")
    s.add_argument("--host")
    s.set_defaults(func=cmd_login)
    s = sub.add_parser("logout", help="清除快取的 session")
    s.add_argument("--forget-password", action="store_true")
    s.set_defaults(func=cmd_logout)
    s = sub.add_parser("status", help="顯示登入狀態")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_status)
    s = sub.add_parser("read", help="讀單頁全文（Markdown，或 --json）")
    s.add_argument("target", help="完整網址、專案/wiki代號，或專案代號")
    s.add_argument("slug", nargs="?", help="wiki 代號（target 為專案代號時）")
    s.add_argument("--version", type=int, help="指定版本號")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_read)
    s = sub.add_parser("list", help="列出專案的 wiki 頁（--since 篩更新日）")
    s.add_argument("project", help="專案代號（網址 /projects/ 之後那段）")
    s.add_argument("--since", help="YYYY-MM-DD，只列此日（含）以後更新的頁面")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_list)
    s = sub.add_parser("history", help="單頁版本紀錄")
    s.add_argument("target")
    s.add_argument("slug", nargs="?")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_history)
    s = sub.add_parser("diff", help="比較同一頁兩個版本：diff <頁面> <版本1> <版本2>")
    s.add_argument("args", nargs="+", metavar="ARG")
    s.add_argument("--changes-only", action="store_true", help="只印有異動的段落")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_diff)
    s = sub.add_parser("search", help="搜尋 wiki")
    s.add_argument("query")
    s.add_argument("--project", help="只搜某個專案")
    s.add_argument("--limit", type=int, default=50)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_search)
    s = sub.add_parser("_probe")
    s.add_argument("paths", nargs="+")
    s.set_defaults(func=cmd_probe)
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    args = build_parser().parse_args(argv)
    try:
        code = args.func(args)
        sys.stdout.flush()
        return code
    except OpwikiError as e:
        print(f"opwiki 錯誤：{e}", file=sys.stderr)
        return e.code
    except KeyboardInterrupt:
        return EXIT_OTHER
    except (BrokenPipeError, OSError) as e:
        if isinstance(e, BrokenPipeError) or getattr(e, "errno", None) == 22:  # reader (e.g. head) closed the pipe
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
            return EXIT_OK
        raise


if __name__ == "__main__":
    sys.exit(main())
