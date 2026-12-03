---
name: opwiki
description: 用 opwiki CLI 唯讀讀取 OpenProject 的 wiki（文章、手冊、規範頁）。使用時機：user 提到「wiki」「opwiki」「OP wiki」「OpenProject 文章／頁面」或某份 wiki 手冊／指南，或問「某天／最近一週 wiki 改了什麼」「哪些文章有更新」「讀某篇 wiki」「某頁的修改紀錄／誰改的」「兩個版本差在哪」「wiki 裡有沒有提到 X」，或貼上 OpenProject 的 /projects/<專案>/wiki/ 網址時。也用於需要以 wiki 規範當依據的判斷。NOT 用於工單（work package）查詢；NOT 用於修改 wiki（opwiki 只讀）。
---

# opwiki：唯讀讀取 OpenProject wiki

opwiki 是安裝在 PATH 的命令列程式（Git Bash 用 `opwiki`，PowerShell 用 `opwiki.cmd`，都可直接打 `opwiki`）。以使用者帳號的網頁登入狀態讀取 wiki，輸出 Markdown 或 JSON。伺服器網址來自 `OPWIKI_HOST`（環境變數或 `.env`）。

## 絕對規則

1. **只讀。** 不要嘗試任何寫入 wiki 的方式（不用 curl 帶 cookie、不寫腳本發 POST）。登入帳號可能有管理權限，誤寫入後果很大。
2. **不要執行 `opwiki login`。** 它需要使用者本人在自己的終端機輸入密碼。
3. **不讀、不印密碼或 session cookie。** 不要在腳本裡呼叫 keyring，也不要在指令中出現 session cookie。
4. **遇到錯誤碼就照表處理，不要重試登入：**

| 碼 | 意思 | 處理 |
|---|---|---|
| 1 | 其他錯誤（含未設定 `OPWIKI_HOST`、HTTP 403） | 照錯誤訊息回報 |
| 2 | 未登入／密碼錯 | 停下，請使用者在自己的終端機執行 `opwiki login` |
| 3 | 帳號被鎖或要求兩步驟驗證 | 停下，請使用者用瀏覽器確認帳號 |
| 4 | 連不上伺服器 | 請使用者確認網路／VPN |
| 5 | 找不到頁面或專案 | 檢查代號 |

5. 寫進報告時，讀不到的部分明確標示缺漏，不要用猜的補。

## 指令

| 目的 | 指令 |
|---|---|
| 確認登入 | `opwiki status`（`--json`） |
| 讀全文 | `opwiki read <網址>`、`opwiki read <專案> <代號>`、`opwiki read <專案>/<代號> --version N`（`--json`） |
| 列出頁面樹 | `opwiki list <專案>`（`--json`） |
| 某日以後更新的頁 | `opwiki list <專案> --since YYYY-MM-DD`（`--json`；逐頁讀紀錄，較慢） |
| 修改紀錄 | `opwiki history <頁面>`（`--json`） |
| 比較版本 | `opwiki diff <頁面> <v1> <v2> --changes-only`（`{+新增+}`、`[-刪除-]`；`--json`） |
| 搜尋 | `opwiki search <關鍵字> [--project <專案>] [--limit N]`（`--json`） |

- `<頁面>` 可以是完整網址、`專案/代號`、`專案 代號`。代號是網址 `/wiki/` 之後那段；`search` 回傳的網址也可以直接給 `read`。
- 專案代號是網址 `/projects/` 之後那段，可能和顯示名稱不同。不確定時用 `opwiki search` 的結果網址，或 API `/api/v3/projects` 查。
- 時間是帳號設定的顯示時區，格式 `2026-12-03T08:19`。
- 長文用 `--json` 或導到檔案再讀，避免輸出被截斷。

## 常用流程

### 「某天／某段期間 wiki 改了什麼」
1. 列出要掃的專案；問「全部」時，先用 `/api/v3/projects` 取得所有專案代號。沒開 wiki 的專案會回錯誤碼 5，沒權限的回 1（HTTP 403），記下並略過。
2. 對每個專案跑 `opwiki list <專案> --since <起日> --json`。
3. `--since` 只看各頁「最新一版」的時間。要找「某一天」的異動，再對候選頁跑 `opwiki history <頁面> --json`，挑出 `updated_at` 落在那天的版本；以 v1 的時間判斷是「新增」還是「修改」。
4. 對有修改的頁跑 `opwiki diff <頁面> <前一版> <該版> --changes-only`，摘要改了什麼。
5. 回報：掃了哪些專案、略過哪些及原因、每頁的作者／時間／版本、改動摘要。
6. 註明限制：只改標題不會產生新版本，查不到改名時間。

### 「讀某篇／依某篇規範判斷」
1. 不知道代號時先 `opwiki search <關鍵字>`。
2. `opwiki read <網址或代號> --json`，引用時附章節名稱。

### 「兩版差在哪」
1. `opwiki history <頁面>` 找版本號。
2. `opwiki diff <頁面> <舊> <新> --changes-only`，再讀全文找出改動所在章節。
3. 檢查同一份文件其他段落是否還留著舊說法，有就標出來。

## 回報原則

- 結論先講；附頁面網址、版本號、作者、時間當證據。
- 發現內容前後矛盾，只標記給使用者，不修改任何東西。
