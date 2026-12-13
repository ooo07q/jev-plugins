# claude-tools

[English](README.en.md)

兩個 Claude Code 外掛：一個依每句話的難度挑模型，一個把這句話用不到的技能和工具先收起來，兩個都靠 Jev 判斷。另外附三個子代理，複製進 `~/.claude` 就能用。

| 外掛 | 做什麼 | 需要 |
|---|---|---|
| **model-auto-switch** | 每句話送出前，Jev 判斷這件事多難，Claude 再決定換模型（交給子代理）或調整思考深度 | Jev 金鑰 |
| **jev-tools-filter** | Jev 判斷這句話用得到哪些技能和工具，用不到的只留名字，少占 context | Jev 金鑰；和 model-auto-switch 一起裝最好 |

Jev 是 [TypeSafe](https://typesafe.ai) 的判斷模型。金鑰放在環境變數 `TYPESAFE_API_KEY`，或檔案 `~/.config/typesafe/api_key`。

## 安裝

在 Claude Code 裡輸入：

```
/plugin marketplace add ooo07q/claude-tools
/plugin install model-auto-switch@claude-tools
/plugin install jev-tools-filter@claude-tools
```

只裝需要的就好，開新對話後生效。已經裝過的話，先跑 `/plugin marketplace update claude-tools` 再更新外掛。

## model-auto-switch

每句話送出時，Jev 回答 12 個固定問題：範圍、難度、風險、要不要深想、這件事要不要用到目前的對話等等。程式依答案挑出模型和思考深度：

- haiku、sonnet、opus 各有 low、medium、high 三種深度。
- 沒有標準答案的開放問題（方向怎麼走、設計哪裡不對勁但說不出來）交給 fable，深度固定 medium。要 fable 用 high，得在句子裡同時講出 fable 和 high effort。
- 指定了模型或深度（「用 haiku 就好」「opus high effort」），照你說的。

判斷出來之後：

- 要換模型：Claude 把這件事交給那個模型的子代理。但如果這件事得靠目前的對話內容，就不交出去：該用更強的模型時，留在原地改用 high 深度；該用便宜的模型時，只在交出去真的比較省才交。
- 只換深度：Claude 先叫出 `jev-effort-low` 或 `jev-effort-high` 技能，再開始做。
- 跟目前的模型一樣、深度 medium：不顯示任何訊息。

關掉：`python3 <技能資料夾>/scripts/route.py off`。判斷規則和調整方法見 [SKILL.md](plugins/model-auto-switch/skills/model-auto-switch/SKILL.md)。

## jev-tools-filter

Claude Code 每次對話都會把所有技能和工具的說明放進 context。這個外掛先問 Jev 這句話用得到哪些：

- 很可能用到的，照常顯示完整說明。
- 可能用到的，只留一行（是什麼、什麼時候用）。
- 用不到的，只留名字。叫名字還是能用。
- 工具數 20 個以上的工具伺服器，用不到時縮成一行，需要時用 ToolSearch 找得到。

之後每句話，Jev 只判斷被收起來的那些，需要的再補回來。已經送出的內容不會改，所以 prompt cache 一直有效。Jev 這次沒回應，這一句就維持原狀，下一句照常判斷。

在作者的環境實測（約 60 個技能，結果因環境而異）：

- 每次呼叫的 context 從約 35,000 token 降到約 16,000。
- 4 句話的對話，費用從 0.26 美元降到 0.13–0.15 美元。
- 31 句測試句，該帶回的 17 個技能全部找到。
- Jev 每句約用 9,000 token，約 1 秒。

關掉：`touch ~/.claude/jev-tools-filter/off`，下次開對話起生效。細節見 [SKILL.md](plugins/jev-tools-filter/skills/jev-tools-filter/SKILL.md)。

## experts（不是外掛，複製使用）

三個子代理，和一個讓其中兩個只能讀、不能改檔的 hook：

| 子代理 | 做什麼 | 模型 |
|---|---|---|
| **researcher** | 查網路、讀文件和原始碼，回答一個具體問題，附來源。唯讀 | sonnet |
| **reviewer** | 審查一份改動的正確性、風險和缺漏，可以跑測試和型別檢查。唯讀 | sonnet |
| **writer** | 撰寫或改寫指定的文字檔，不碰程式碼 | haiku |

`hooks/read_only_bash.py` 只放行讀取和搜尋指令（reviewer 另外放行常見的測試和型別檢查），放行的指令再丟進 macOS 的 `sandbox-exec` 跑，寫不到暫存資料夾以外的地方。只支援 macOS。

外掛裡的子代理不能帶 hook（[官方文件](https://code.claude.com/docs/en/sub-agents)），所以這組不做成外掛，要自己複製：

```
cp experts/agents/*.md ~/.claude/agents/
mkdir -p ~/.claude/hooks && cp experts/hooks/read_only_bash.py ~/.claude/hooks/
```

開新對話後，主代理就能用 `Agent` 叫它們。

## 授權

MIT，見 [LICENSE](LICENSE)。
