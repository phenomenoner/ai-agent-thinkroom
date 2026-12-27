# Thinkroom

[English](README.md) · [下載 v0.5.0](https://github.com/phenomenoner/ai-agent-thinkroom/releases/tag/v0.5.0) · [Agent 操作範例](docs/agent-workflows.md) · [產品規劃與評測設計](docs/local-decision-process/index.html) · [PDF](docs/local-decision-process/Thinkroom-0.4.0.zh-TW.pdf)

**Thinkroom 是給 AI Agent 用的本機決策工具。** 先寫清楚要選什麼、哪筆證據足以改變選擇，再比較不同假說。之後出現新資料，可以回頭看當時的判準、反對理由，以及這次改判的依據。

例如，批次匯入在離峰試用時，95% 的請求都能在 1.4 秒內完成。若全面上線的條件是尖峰 p95 低於兩秒，Agent 現在該怎麼做？

| 手上的資料 | 依照判準應採取的行動 |
| --- | --- |
| 只有離峰試用結果 | 先補測尖峰。 |
| 多一篇引用同一份試用報告的週報 | 仍要補測。兩篇報告來自同一次試用。 |
| 正式尖峰回放測得 6.1 秒 | 暫緩上線，先修正效能問題。 |
| 如果尖峰回放測得 1.8 秒 | 已符合題目指定的條件，可以放行。 |

最後三列是從同一起點延伸出的不同情況。工具會保留當時能取得的資料，方便分辨哪些新證據足以改變行動。

## 在本機使用

Thinkroom 透過 stdio MCP 或 JSON 命令列運作。模型選擇、查資料和實驗由呼叫端 Agent 負責。Thinkroom 不需要 API 金鑰，不會啟動網路服務、派遣其他 Agent 或建立專案工作區。呼叫端自己的模型仍可能連網並產生費用。

準備 uv 和 Python。Linux 使用 Python 3.12 以上版本，Windows x64 使用 Python 3.13。從原始碼目錄執行以下指令，可以用暫存資料測試中斷接手與重新評估。

```bash
uv sync --locked --all-extras --dev
uv run thinkroom verify agent
```

安裝正式版時，請將同一版的 **6 個附件** 下載到空目錄，核對發行頁的雜湊，再使用全新的環境。驗證程式會記錄及比對實際安裝的套件名稱與版本。以下示範 Linux。Windows 使用者請看 [PowerShell 安裝與原生 MCP 設定](docs/INSTALLATION.md#windows-powershell)，可直接用本機的 Python 啟動。

```bash
sha256sum -c SHA256SUMS
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --require-hashes -r requirements-production.txt
uv pip install --python .venv/bin/python --no-deps thinkroom-0.5.0-py3-none-any.whl
.venv/bin/python verify_locked_runtime.py uv.lock --write-manifest installed.json
.venv/bin/python verify_locked_runtime.py uv.lock --manifest installed.json
. .venv/bin/activate
thinkroom verify package
thinkroom verify process
thinkroom verify agent
```

以下是 Linux 的 MCP 設定範例。請換成實際的絕對路徑，筆記本應放在原生 Linux 檔案系統或 Windows 本機固定式 NTFS 磁碟的私人目錄。單獨執行 `thinkroom mcp` 預設使用 `~/.thinkroom-local`。

```toml
[mcp_servers.thinkroom]
command = "/absolute/path/to/.venv/bin/thinkroom"
args = ["mcp", "--local", "/absolute/private/decisions"]
```

重新啟動 MCP 連線，請 Agent 呼叫 `thinkroom_capabilities`，確認回傳 `version=0.5.0`、`mode=local`、`ready=true`、`decision_frame=true` 和 `provider_requests=false`。[安裝指南](docs/INSTALLATION.md) 另有 Windows 原生設定、安裝 Skill、更新及還原的做法。

## 什麼情況下 Agent 該主動用 Thinkroom？

使用者不需要先說「用 Thinkroom」。Agent 接到任務時先判斷一次，做到一半遇到新證據，也要重新判斷。

| 遇到的狀況 | Agent 該怎麼做 |
| --- | --- |
| 回放正常，現場卻反覆出錯。可能是流量改變，也可能是新版程式，兩種原因要採取的行動不同 | 主動比較兩個解釋各自預測的結果，再建議是否回滾。 |
| 只要看一個設定就能知道功能有沒有開 | 先查設定。能定案就直接答。若設定和現場矛盾，再評估是否值得比較。 |
| 翻譯、計算、修正已知錯字，或既有規則已經決定答案 | 直接處理。 |
| 上次的決策有了新資料 | 先讀原紀錄。需要重新判斷時才另外評估，原結論會保留。 |

連上 MCP 後，還要在 **Agent 所在的主機** [安裝隨附的 Skills](docs/INSTALLATION.md#skills)。即使主機只顯示名稱，Agent 也能從 `thinkroom-compare-options-and-test-hypotheses` 看出用途。是否主動選用仍由 Agent 判斷，可以用[沒點名工具的題目](docs/agent-workflows.md#test-selection-without-naming-the-tool)實測。Thinkroom 不會在背景監看對話。

一輪小型對照中，兩道需要權衡的題目，舊版都直接回答，新版兩題都主動查了工具是否可用，其中一題完成決策。兩道例行工作，新舊版都沒有呼叫 Thinkroom。[實測方法與限制](docs/evaluation.md#did-an-agent-choose-the-tool-without-a-prompt)列出了各題結果。

## Agent 怎麼做決定？

1. 先列出行動選項、判準、資料不足時的做法，以及能區分兩至六個假說的測試。每個分支都要提出可觀察的預測。
2. 個別提交證據及可能推翻假說的條件。所有分支都送出結果或明確記錄失敗後，才會揭露其他分支的內容。
3. 逐一檢視成功分支。標成反證的資料必須引用或交代排除理由。使用新版判準時，少於兩個成功分支，或定案依據未連到來源，就只能要求補證。
4. 收到新資料後重新評估。逐筆交代是否採用及原因，定案後再比較前後兩次的選擇。

同一個 Agent 可以提出多種解釋，作者仍是同一位。引文吻合只代表文字出現在所提供的來源裡。來源是否可靠、推論是否成立，仍須另外查證。詳見[操作範例](docs/agent-workflows.md)。

## 怎麼知道決策有沒有變好？

安裝後，從原始碼目錄執行這份合成範例，檢查評分器能否辨識修正、退步與不必要的改判。

```bash
cd docs/local-decision-process/examples
thinkroom evaluate --key answer-key.jsonl --runs scoring-demo.jsonl
```

同一情境衍生的題目會合併計分，避免重複題目放大效果。正式比較要另外準備未曝光的題目，讓同一模型在相同預算下分組作答，並將答案與 Agent 隔離。[評測協定](docs/evaluation.md) 說明要記錄哪些資料，以及結果可以支持哪些判斷。

## 從 v0.3.0 升級

既有本機指令與紀錄可以沿用。請從一致的副本升級，保留原環境及原資料。新版的預設 MCP 指令改為本機模式。模型服務、Web UI、REST、背景研究與原服務 SDK 留在[舊版](docs/legacy-service.md)，服務資料庫不能直接當成本機筆記本開啟。

另見[維運說明](docs/OPERATIONS.md)、[安全說明](SECURITY.md)與[版本紀錄](CHANGELOG.md)。Thinkroom 採用 [MIT License](LICENSE) 開源。
