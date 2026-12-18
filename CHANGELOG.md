# Changelog

格式依照 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，版本號依照 [Semantic Versioning](https://semver.org/lang/zh-TW/)。

## [0.3.2] - 2026-12-18

### 修正
- jev-tools-filter 0.2.16：找 model-auto-switch 的 `route.py` 時，先用 Claude Code 記錄的已安裝版本，其次是 repo 裡的旁邊那份，最後才是 cache 裡版本號最大的那份。原本在 cache 裡照字串排序，同時有舊市集的副本時會選到舊版。

## [0.3.1] - 2026-12-18

### 修正
- jev-tools-filter 0.2.15：技能描述的一行提示切得更準。中文句號後面不必加空格就能切出第一句；`CLAUDE.md` 這類檔名裡的點不再被當成句尾；認得中文的「使用時機」「適用於」「觸發詞」。
- jev-tools-filter 0.2.15：SKILL.md 寫的比較步驟逾時改成實際的 2.5 秒。
- model-auto-switch 0.2.3：SKILL.md 改成和程式一致：「best」會交給 fable / medium；需要目前對話的工作留在原地、改用 high；成本比較用 session 目前模型的價格。jev-effort 兩個技能的描述照實際注入的那一行寫。

### 移除
- model-auto-switch 0.2.3：用不到的對話轉交程式（`context.py` 和寫出對話摘錄的函式）。判斷結果不變。

## [0.3.0] - 2026-12-14

### 變更
- repo 和外掛市集改名為 `jev-plugins`。已經裝過的人要重新加入市集：`/plugin marketplace add ooo07q/jev-plugins`，再安裝 `model-auto-switch@jev-plugins`、`jev-tools-filter@jev-plugins`。
- jev-tools-filter 0.2.14：平常不啟動的工具伺服器（`HOLD`）改寫在各自電腦的 `~/.claude/jev-tools-filter/hold.json`，程式裡預設為空。
- model-auto-switch 0.2.2：只改註解，行為不變。

## [0.2.2] - 2026-12-14

### 移除
- experts 子代理和唯讀 hook。

## [0.2.1] - 2026-12-14

### 變更
- repo 改名為 `tools`，外掛市集名稱也改成 `tools`。已經裝過的人要重新加入市集：`/plugin marketplace add ooo07q/tools`，再安裝 `model-auto-switch@tools`、`jev-tools-filter@tools`。
- 兩個外掛呼叫 Python 的方式：macOS 和 Linux 用系統內建的 `/usr/bin/python3`，Windows 用 PATH 上的 `python`。model-auto-switch 0.2.1、jev-tools-filter 0.2.13。
- model-auto-switch 的 hook 逾時改為 25 秒，等待時顯示「Jev is sizing up the request…」。
- jev-tools-filter 在同一個 repo 裡也找得到 model-auto-switch 的 `route.py`。

## [0.2.0] - 2026-12-14

### model-auto-switch 0.2.0

#### 新增
- fable 等級：沒有標準答案的開放問題交給 fable，深度固定 medium。只有同時講出 fable 和 high effort 才會用 high。
- 第 12 個問題 `open_problem`，判斷目標本身是否還沒定。
- 「不顯示訊息」改看目前對話用的模型：同一個模型、深度 medium 就不出聲，不再固定以 opus／medium 為準。
- 需要目前對話內容的工作留在原地，該用更強的模型時改用 high 深度。

### jev-tools-filter 0.2.12

#### 新增
- 三種顯示方式：完整說明、一行提示、只留名字，依 Jev 的分數決定。
- 兩個以上技能都符合時，多問 Jev 一次哪個最合適，或是它們各做不同部分。
- `hooks/register.ts` 的 `HOLD` 清單：列在裡面的工具伺服器平常不啟動，Jev 判斷需要、或叫到對應技能時才連上。
- `JEV_TOOLS_FILTER_TEST` 環境變數，不動金鑰就能模擬 Jev 失敗。

#### 變更
- 第一步的候選名單不再限定 5 個，Jev 給到 1% 以上的都進下一步。
- Jev 沒回應時，這一句維持原狀，下一句照常判斷。以前一次失敗會把所有收起來的東西放回來，之後整個對話都不再收。
- 失敗會寫進記錄檔（`{"error"}`）。

### experts

#### 新增
- researcher、reviewer、writer 三個子代理，和讓 researcher、reviewer 只能讀的 `read_only_bash.py`。不是外掛，複製到 `~/.claude` 使用。

### 移除
- llm-wiki 範本。

## [0.1.0] - 2026-12-03

### 新增
- model-auto-switch：每句話由 Jev 判斷，自動換模型或思考深度；附 `jev-effort-low`、`jev-effort-high`。
- jev-tools-filter：Jev 判斷每句話用得到的技能和工具，其餘收起來。讀對話紀錄、兩步判斷；不分長短，訊息都先精簡再送。
- llm-wiki 範本：四個指令、`CLAUDE.md`、`wiki.py`、`jev.py`、頁面範本。文章資料夾可用 `raw/essays/` 或 `raw/作品/`；概念頁的中文名稱檢查跟著 `CLAUDE.md` 的規則開關。

[0.3.0]: https://github.com/ooo07q/jev-plugins/releases/tag/v0.3.0
[0.2.2]: https://github.com/ooo07q/jev-plugins/releases/tag/v0.2.2
[0.2.1]: https://github.com/ooo07q/jev-plugins/releases/tag/v0.2.1
[0.2.0]: https://github.com/ooo07q/jev-plugins/releases/tag/v0.2.0
[0.1.0]: https://github.com/ooo07q/jev-plugins/releases/tag/v0.1.0
