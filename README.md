# openproject-wiki · opwiki

[繁體中文](#繁體中文) · [English](#english)

---

## 繁體中文

`opwiki` 是一支**只讀**的命令列工具，用來讀取 OpenProject 的 wiki 內容。

OpenProject 的 API 讀不到 wiki 內文，所以 opwiki 改用你的帳號模擬網頁登入，再把頁面轉成 Markdown 輸出。除了登入那一次，opwiki 不會對伺服器做任何修改。

### 能做什麼

| 指令 | 用途 | 範例 |
|---|---|---|
| `status` | 看登入狀態 | `opwiki status` |
| `read` | 讀一頁全文 | `opwiki read pm/<頁面代號>` |
| `list` | 列出專案的 wiki 頁 | `opwiki list pm` |
| `list --since` | 列出某天以後改過的頁 | `opwiki list pm --since 2026-11-26` |
| `history` | 看一頁的修改紀錄 | `opwiki history pm <頁面代號>` |
| `diff` | 比較兩個版本 | `opwiki diff pm/<頁面代號> 1 2 --changes-only` |
| `search` | 搜尋 wiki | `opwiki search DoR` |
| `logout` | 登出 | `opwiki logout` |

- 每個讀取指令都可以加 `--json`。
- 頁面可以用完整網址、`專案/代號` 或 `專案 代號` 指定。
- 「頁面代號」是網址中 `/wiki/` 後面那一段。
- `diff` 結果中，`{+…+}` 是新增，`[-…-]` 是刪除。

### 安裝（Windows）

需要 Python 3.11 以上。

```powershell
git clone https://github.com/Emma0921/openproject-wiki.git
cd openproject-wiki
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env
```

用記事本打開 `.env`，把 `OPWIKI_HOST` 改成你們的 OpenProject 網址，例如 `OPWIKI_HOST=https://openproject.example.com`。`.env` 不會被推上 GitHub。也可以直接設定同名的環境變數，環境變數優先。

再把 `openproject-wiki\bin` 加進 PATH。PowerShell 會用 `opwiki.cmd`，Git Bash 會用 `opwiki`。

### 第一次登入

在**你自己的終端機視窗**執行：

```powershell
opwiki login
```

輸入帳號和密碼，密碼不會顯示在畫面上。

- 密碼和登入狀態存在 Windows 認證管理員，不會寫進任何檔案。
- 登入狀態過期時，opwiki 會自動重新登入一次。
- 改了密碼的話，請再執行一次 `opwiki login`。

### 錯誤代碼

| 代碼 | 意思 | 怎麼處理 |
|---|---|---|
| 0 | 成功 | — |
| 1 | 其他錯誤，包含沒設定 `OPWIKI_HOST` | 看錯誤訊息 |
| 2 | 沒登入或密碼錯誤 | 重新執行 `opwiki login` |
| 3 | 帳號被鎖或要求兩步驟驗證 | 用瀏覽器確認帳號狀態 |
| 4 | 連不上伺服器 | 檢查網路或 VPN |
| 5 | 找不到頁面或專案 | 檢查代號 |

### 安全

- 程式只發讀取請求，唯一例外是登入表單。
- 不要把密碼貼到聊天或 AI 對話裡。
- 如果讓 AI 助理使用 opwiki，請禁止它執行 `opwiki login`，也禁止它讀取認證管理員。設定方式見 `AGENTS.md`。

### 已知限制

- `list --since` 要逐頁讀修改紀錄，頁面多時會比較慢。
- 時間以帳號設定的時區顯示。
- 列表、紀錄、比較和搜尋是解析網頁畫面。OpenProject 升級後，這幾個指令可能要跟著修。

### 搭配 Claude Code 使用（Skill）

把 `skills/opwiki` 資料夾複製到 `%USERPROFILE%\.claude\skills\`：

```powershell
xcopy /E /I skills\opwiki %USERPROFILE%\.claude\skills\opwiki
```

之後在 Claude Code 問「最近一週 wiki 改了什麼」「讀這篇 wiki」這類問題，Claude 會自動用 opwiki 讀取，並遵守只讀規則。

### 文件

- `AGENTS.md`：給 AI 助理看的技術說明，包含伺服器路由、登入流程和開發規則。
- `docs/SPEC.md`：需求與設計決策紀錄。
- `skills/opwiki/SKILL.md`：Claude Code 的 Skill。

---

## English

`opwiki` is a **read-only** command-line tool for reading OpenProject wiki pages.

The OpenProject API cannot return wiki content. opwiki signs in through the web login form with your account and outputs pages as Markdown. Apart from that one login request, it never changes anything on the server.

### Commands

| Command | Purpose | Example |
|---|---|---|
| `status` | Show login state | `opwiki status` |
| `read` | Read one page | `opwiki read pm/<page-slug>` |
| `list` | List a project's wiki pages | `opwiki list pm` |
| `list --since` | Pages changed on or after a date | `opwiki list pm --since 2026-11-26` |
| `history` | Version history of a page | `opwiki history pm <page-slug>` |
| `diff` | Compare two versions | `opwiki diff pm/<page-slug> 1 2 --changes-only` |
| `search` | Search wiki pages | `opwiki search DoR` |
| `logout` | Sign out | `opwiki logout` |

- Every read command accepts `--json`.
- Give a page as a full URL, `project/slug`, or `project slug`.
- The slug is the part of the URL after `/wiki/`.
- In `diff` output, `{+…+}` marks added text and `[-…-]` marks removed text.

### Install (Windows)

Requires Python 3.11 or later.

```powershell
git clone https://github.com/Emma0921/openproject-wiki.git
cd openproject-wiki
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env
```

Open `.env` and set `OPWIKI_HOST` to your OpenProject URL, for example `OPWIKI_HOST=https://openproject.example.com`. `.env` is never pushed to GitHub. You can also set an environment variable with the same name; it takes precedence.

Add `openproject-wiki\bin` to your PATH. PowerShell uses `opwiki.cmd`. Git Bash uses `opwiki`.

### First login

Run this in **your own terminal window**:

```powershell
opwiki login
```

Enter your username and password. The password is not shown on screen.

- The password and the session are stored in Windows Credential Manager, never in a file.
- When the session expires, opwiki signs in again once by itself.
- If you change your password, run `opwiki login` again.

### Exit codes

| Code | Meaning | What to do |
|---|---|---|
| 0 | Success | — |
| 1 | Other error, including `OPWIKI_HOST` not set | Read the message |
| 2 | Not logged in or wrong password | Run `opwiki login` again |
| 3 | Account locked or two-factor required | Check the account in a browser |
| 4 | Cannot reach the server | Check the network or VPN |
| 5 | Page or project not found | Check the slug |

### Security

- The program sends only read requests. The single exception is the login form.
- Never paste your password into a chat or an AI conversation.
- If an AI assistant uses opwiki, block it from running `opwiki login` and from reading Credential Manager. See `AGENTS.md` for the settings.

### Known limits

- `list --since` reads each page's history, so it is slow on large wikis.
- Times use the time zone set on the account.
- `list`, `history`, `diff` and `search` parse web pages. They may need fixes after an OpenProject upgrade.

### Use with Claude Code (skill)

Copy the `skills/opwiki` folder to `%USERPROFILE%\.claude\skills\`:

```powershell
xcopy /E /I skills\opwiki %USERPROFILE%\.claude\skills\opwiki
```

Then ask Claude Code questions such as "what changed in the wiki last week" or "read this wiki page". Claude uses opwiki to read the pages and follows the read-only rules.

### Documents

- `AGENTS.md`: technical guide for AI agents, with server routes, the login flow and development rules.
- `docs/SPEC.md`: requirements and design decisions (Traditional Chinese).
- `skills/opwiki/SKILL.md`: the Claude Code skill (Traditional Chinese).
