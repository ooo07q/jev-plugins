# claude-tools

[English](README.en.md)

讓 Claude Code 更省、更準的幾個外掛，和一套用 AI 整理筆記的 Obsidian 範本。

| 名稱 | 做什麼 | 需要 |
|---|---|---|
| **model-auto-switch** | 每句話送出前，請 Jev 判斷這件事多難，再決定換模型（交給子代理）或調整思考深度 | Jev 金鑰 |
| **jev-tools-filter** | 請 Jev 判斷這句話用得到哪些技能和工具，用不到的先收起來，少占 context | Jev 金鑰；和 model-auto-switch 一起裝效果最好 |
| **llm-wiki**（範本，不是外掛） | AI 幫你把筆記整理成互相連結的 wiki：匯入、查詢、檢查 | Obsidian、Jev 金鑰 |

Jev 是 [TypeSafe](https://typesafe.ai) 的判斷模型。金鑰放在環境變數 `TYPESAFE_API_KEY`，或檔案 `~/.config/typesafe/api_key`。

## 安裝外掛

在 Claude Code 裡輸入：

```
/plugin marketplace add ooo07q/claude-tools
/plugin install model-auto-switch@claude-tools
/plugin install jev-tools-filter@claude-tools
```

只裝需要的就好。裝完開新對話才會生效。

## model-auto-switch

每句話送出時，Jev 回答 11 個固定問題（範圍、難度、風險、要不要深想……），程式依答案選出模型和思考深度：

- 要換模型：Claude 把這件事交給那個模型的子代理。
- 只要換思考深度：Claude 先叫出對應的技能（`jev-effort-low`／`jev-effort-high`），再開始做。
- 預設（opus／medium）不顯示任何訊息。

關掉：`python3 <技能資料夾>/scripts/route.py off`。細節見 [SKILL.md](plugins/model-auto-switch/skills/model-auto-switch/SKILL.md)。

## jev-tools-filter

Claude Code 每次對話都會把所有技能和工具的說明放進 context。這個外掛請 Jev 先判斷：這句話用得到的照常顯示，用不到的只留名字（需要時仍然叫得到）。

在作者的環境實測（60 個技能，結果因環境而異）：

- 每次呼叫的 context 從約 35,000 token 降到約 16,000。
- 4 句話的對話，費用從 0.26 美元降到 0.13–0.15 美元。
- 27 句需要 0–4 個技能的測試句，該帶回的 46 個技能找到 45 個。
- Jev 每句約用 5,000 token。

關掉：`touch ~/.claude/jev-tools-filter/off`。

## llm-wiki 範本

根據 Andrej Karpathy 的 [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) 點子做成的一套能直接用的版本。他的原文只描述概念；這裡多了：

- `/ingest`、`/query`、`/lint`、`/status` 四個指令，和寫好步驟的 `CLAUDE.md`
- `tools/wiki.py`：搜尋、檢查、重建目錄、PDF 轉筆記、引用出處
- `tools/jev.py`：請 Jev 判斷該先匯入哪篇、筆記提到哪些頁面、哪些說法互相衝突、哪些連結漏了
- 人物、概念、來源、分析的頁面範本
- 繁簡中文互通的搜尋

用法：

1. 把 `llm-wiki/` 整個資料夾複製一份，當成新的筆記庫，用 Obsidian 打開。
2. 把資料（網頁剪藏、逐字稿、PDF）放進 `raw/`。
3. 在這個資料夾開 Claude Code，輸入 `/status` 看狀態，`/ingest` 開始整理。

日記（`raw/journal/` 或 Obsidian 的每日筆記資料夾）和看起來像日記的資料夾永遠不會送給 Jev。其他不想給 AI 看的資料夾，寫進 `tools/private.json`，例如 `{"raw/letters": true}`。

PDF 轉筆記需要 [uv](https://docs.astral.sh/uv/)。

想要有介面的版本，可以看 [Lumen](https://github.com/ooo07q/lumen)。

## 授權

MIT，見 [LICENSE](LICENSE)。
