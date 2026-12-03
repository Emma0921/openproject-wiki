# opwiki 規格

狀態：第一版完成，試用中

## 1. 背景

OpenProject 17.x 的 API v3 不提供 wiki 列表和 wiki 內文，只能用 id 查到標題和所屬專案。網頁版要登入後才能讀內文，API 金鑰不能拿來登入網頁。

opwiki 補上這個缺口：讓命令列（以及 AI 助理）能讀到 OpenProject wiki 的內文。

## 2. 目標與範圍

- 讀得到 wiki 內文、頁面清單、修改紀錄、版本差異和搜尋結果。
- **唯讀**：不提供任何寫入 wiki 或工單的功能。
- 內容檢核（例如工單是否符合撰寫手冊）不在本工具範圍，由使用端另外處理。

## 3. 決策總表

| 項目 | 決定 |
|---|---|
| 登入方式 | 模擬網頁登入（帳號＋密碼走登入表單），使用者自己的帳號 |
| 形式 | Python 獨立工具 `opwiki`，單一檔案 |
| 伺服器網址 | 環境變數 `OPWIKI_HOST`，或程式旁的 `.env`；不寫死在程式或文件裡 |
| 帳號名稱 | `~/.config/opwiki/config.toml` |
| 密碼、session cookie | 作業系統的認證管理（`keyring` 套件；Windows 為認證管理員） |
| 使用方式 | 先給人手動用，穩定後再接進 AI 助理的流程 |

## 4. 憑證與 session

- `opwiki login` 時輸入一次密碼，存進認證管理。
- 專案資料夾裡不放任何憑證。
- 任何輸出、錯誤訊息和日誌，都不印出密碼或 session cookie。
- 每次請求先用快取的 session。被導到 `/login` 時，自動重新登入**一次**再重試；仍失敗就停止，不無限重試。
- 錯誤分類回報，方便 AI 助理標記缺漏：帳號密碼錯誤、帳號被鎖或要求兩步驟驗證、連不上伺服器、找不到頁面。
- `opwiki logout` 清除快取的 session。

## 5. 指令

| 指令 | 用途 |
|---|---|
| `login` | 輸入密碼並登入，存好密碼和 session |
| `logout` | 清除快取的 session |
| `status` | 顯示目前是否已登入、用哪個帳號 |
| `read <網址或代號>` | 讀單頁全文 |
| `list <專案> [--since 日期]` | 列出專案的 wiki 頁，可篩選某日以後更新的頁面 |
| `history <頁面>` | 顯示單頁的版本紀錄 |
| `diff <頁面> <版本1> <版本2>` | 比較同一頁的兩個版本 |
| `search <關鍵字>` | 搜尋 wiki |

- 讀取對象支援完整網址，以及「專案代號＋wiki 代號」兩種寫法。
- 所有指令只發 GET 請求；唯一例外是登入表單的那一次 POST。
- 補充參數：`read --version N`；`diff --changes-only`；`search --project P --limit N`；讀取類指令都有 `--json`。

## 6. 讀取來源與輸出

- 讀取來源：優先用 Markdown 匯出（`wiki/<代號>.markdown`）。失敗時退回「抓網頁 HTML，切出內文再轉成 Markdown」。
- 預設輸出 Markdown，開頭附基本資料：

```
---
title: <頁面標題>
project: <專案代號>
slug: <wiki 代號>
url: <完整網址>
source: md-export   # 或 html-converted
fetched_at: <讀取時間，含時區>
---
（內文）
```

- 加 `--json` 時改輸出 JSON。

## 7. 唯讀防護

使用者帳號本身通常有寫入權限，唯讀靠下面兩層，兩層都必須做到：

1. **程式**：除了登入那一次 POST，只允許 GET；以 grep 檢查確認。
2. **AI 助理設定**：例如 Claude Code 的 `.claude/settings.json` 禁止助理執行 `opwiki login`、讀取認證管理、或在指令中使用 session cookie（規則見 `AGENTS.md`）。

所有讀取紀錄在伺服器上都記在登入帳號名下。

## 8. 驗證結果（OpenProject 17.4.1）

- 登入流程：POST `/login` 之後會經過兩步驟驗證的轉址鏈。帳號沒有登記 2FA 裝置時不用輸入驗證碼，但轉址必須全部跟完才拿得到 session。
- Markdown 匯出是 `.markdown`；`.md`、`.txt` 不存在。
- 日期列表 `wiki/date_index` 不存在，`list --since` 改用目錄加上各頁修改紀錄。
- 只改頁面標題不會產生新版本，查不到改名時間。
- 登入失敗會不會鎖帳號：未實測，避免鎖住真實帳號。

## 9. 風險

- `list`、`history`、`diff`、`search` 解析網頁結構，OpenProject 升級後可能要跟著修。
- 使用個人帳號時，session 擁有該帳號的全部權限；改用專用的唯讀帳號可降低風險。
