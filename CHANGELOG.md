# Changelog

格式依照 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，版本號依照 [Semantic Versioning](https://semver.org/lang/zh-TW/)。

## [0.1.0] - 2026-12-03

### 新增
- model-auto-switch：每句話由 Jev 判斷，自動換模型或思考深度；附 `jev-effort-low`、`jev-effort-high`。
- jev-tools-filter：Jev 判斷每句話用得到的技能和工具，其餘收起來。讀對話紀錄、兩步判斷；不分長短，訊息都先精簡再送。
- llm-wiki 範本：四個指令、`CLAUDE.md`、`wiki.py`、`jev.py`、頁面範本。文章資料夾可用 `raw/essays/` 或 `raw/作品/`；概念頁的中文名稱檢查跟著 `CLAUDE.md` 的規則開關。

[0.1.0]: https://github.com/ooo07q/claude-tools/releases/tag/v0.1.0
