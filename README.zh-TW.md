![Thinkroom｜三組研究筆記在交會處指出共同發現](docs/assets/thinkroom-research.jpg)

[English](README.md) · **繁體中文** · [下載 v0.3.0](https://github.com/phenomenoner/ai-agent-thinkroom/releases/tag/v0.3.0) · [Agent 操作範例](docs/agent-workflows.md) · [安裝說明](docs/INSTALLATION.md)

# 換了對話，還能接著查證

**Thinkroom 是給 Codex 和其他 AI Agent 使用的開源研究筆記本，也是一套 Model Context Protocol（MCP）伺服器。** 每個決定都保留引用原文、反對意見和待查問題。下一個 Agent 只要連到同一本筆記，拿到研究編號，就能接手調查，說明哪些新證據改變了結論。

## 一筆新數據，為什麼讓團隊暫緩上線？

假設批次匯入的目標是 95% 的請求都能在兩秒內完成。現在能全面開放嗎？

| Agent 手上的證據 | 當時的決定 |
| --- | --- |
| 試用期間的 p95 是 **1.4 秒**，測試沒涵蓋尖峰時段。 | **證據不足。** 先測尖峰負載，再決定是否開放。 |
| 換了一個對話，補上尖峰時段的 p95 是 **6.1 秒**。 | **暫緩全面開放。** 先改善尖峰延遲。第一輪的判斷和依據仍可查閱。 |

### 不用模型金鑰，就能重跑這個案例

在 Linux 或 WSL 準備 Python 3.12 以上版本和 [uv](https://docs.astral.sh/uv/)，執行以下指令。

```bash
git clone https://github.com/phenomenoner/ai-agent-thinkroom.git
cd ai-agent-thinkroom
uv sync --locked --all-extras --dev
uv run thinkroom verify agent
```

[範例程式](src/thinkroom/verify_agent.py) 在暫存筆記本寫入預設分析，重新連線讀回第一輪決定，再加入新來源，建立一份相關聯的評估。執行結果會包含這些欄位。

```json
{
  "initial": "NEED_MORE_EVIDENCE",
  "revised": "REJECT_ALL",
  "new_source_ids_in_basis": ["peak"],
  "mcp_restart_readback": true,
  "provider_calls": 0
}
```

這是合成案例，驗證的是重連、引文定位和決策變更。表格中的秒數來自假設的匯入服務，無法用來推論 Thinkroom 的處理速度或模型準確度。

## 把本機筆記本接到 Codex

如果 Codex CLI 在 Linux 或 WSL 裡運行，請在剛才下載的專案目錄執行以下指令。

```bash
codex mcp add thinkroom_local -- "$PWD/.venv/bin/thinkroom" mcp --local "$HOME/.thinkroom-local"
codex mcp get thinkroom_local
```

接好後開啟新對話。使用其他 MCP 用戶端時，將執行檔指向 `thinkroom` 的絕對路徑，並傳入 `mcp --local /absolute/private/directory`。若使用 Windows 版 Codex App，請依照 [Windows 與 WSL 設定說明](docs/INSTALLATION.md) 選擇正確的設定檔。

**第一輪可以直接這樣問**

> 用 Thinkroom 評估批次匯入能不能全面開放。目標是 p95 低於兩秒。試用報告寫著「一般時段 p95 為 1.4 秒，未測尖峰」。請分別檢查效能和樣本代表性，引用原文、保留不同意見，最後給我下一個最值得做的測試和研究編號。

**下一個對話帶入研究編號**

> 接續研究 `<job_id>`。把「尖峰時段 p95 為 6.1 秒」當成新來源，重新評估是否開放。請列出前後兩次的決定、讓建議改變的證據，以及還沒確認的事。

## Agent 怎麼接手研究？

| 想做的事 | MCP 工具 | 可取得的資料 |
| --- | --- | --- |
| 確認模式並開題 | `thinkroom_capabilities` → `thinkroom_research` | 目前模式和研究編號 `job_id` |
| 換對話後繼續 | `thinkroom_brief` | 進度、待查項目和建議讀取的 `next_read` |
| 核對一項主張 | `thinkroom_inspect` | 引用原文、分支編號與證據編號 |
| 補進新證據 | `thinkroom_revisit` | 新研究編號，保留與原始決定的關聯 |

本機模式由呼叫端使用 `thinkroom_submit_branch` 送出二至六個觀點。每個分支都交回結果或記錄失敗後，才會開放比對。接著用 `thinkroom_critique` 檢視各方說法，再用 `thinkroom_decide` 記錄決定和引用依據。[查看請求範例與證據格式](docs/agent-workflows.md#a-first-call)

沒有 MCP 用戶端時，也可以執行 `uv run thinkroom local` 列出命令，再用 `uv run thinkroom local submit-branch --schema` 查看 JSON 欄位。這兩個查詢都不會建立筆記本。

## 本機模式和模型服務怎麼選？

| | 本機筆記本 | 模型服務 |
| --- | --- | --- |
| 適用情境 | 手上的 Agent 已有資料，可以自行分析 | 希望把工作排入佇列，交由指定的後端執行 |
| MCP 指令 | `thinkroom mcp --local /absolute/private/directory` | 先啟動服務，再用 `thinkroom mcp` 連線 |
| 誰負責分析 | 呼叫端 Agent | 設定的模型服務，或預設的模擬流程 |
| 紀錄存在哪裡 | Linux 私人目錄中的 SQLite 筆記本 | 單一服務資料庫，依保留政策管理 |
| 介面 | 10 個 MCP 工具與 JSON 命令列 | 8 個 MCP 工具、REST API、命令列與 Python SDK |

## 常見問題

### Thinkroom 需要另外付模型費用嗎？

本機模式下，Thinkroom 不會呼叫模型、啟動 HTTP 服務或建立子 Agent。呼叫端使用的模型仍適用原本的費率與資料政策。如果選用模型服務，接上真實供應商後可能產生費用。

### 換了 Agent，沒有舊對話還能接手嗎？

可以。連到相同的筆記本或服務，將研究編號交給 `thinkroom_brief`。忘了編號可以用 `thinkroom_list_research` 找回。重新評估會另建一筆關聯研究，原始紀錄在保留期間仍可讀取。

### 引文完全符合，就代表結論正確嗎？

引文比對能確認一段話出現在提供的文本裡。來源是否可靠、推論是否合理，還要另外查證。[證據紀錄](docs/agent-workflows.md#evidence) 會分別保留文字比對和事實查證的狀態。同一個 Agent 從多個角度分析，仍屬同一位作者。若需要獨立意見，請分別交由不同的審查者處理。

### 哪些工作值得建立研究筆記？

當幾種解釋都說得通，而且新資料可能改變決定時，留下研究紀錄特別有用。例如選擇資料庫遷移方案、比較系統異常的可能原因，或決定是否擴大試用。簡單查詢或計算通常直接處理就好。

## 安裝與整合

<details>
<summary><strong>安裝 Linux 或 WSL 正式套件</strong></summary>

從 [v0.3.0 發布頁面](https://github.com/phenomenoner/ai-agent-thinkroom/releases/tag/v0.3.0) 下載六個檔案到同一個目錄。`SHA256SUMS` 列出 wheel、原始碼壓縮檔、`requirements-production.txt`、`uv.lock` 和 `verify_locked_runtime.py` 的雜湊值。在該目錄執行以下指令。

```bash
sha256sum -c SHA256SUMS
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --require-hashes -r requirements-production.txt
uv pip install --python .venv/bin/python --no-deps thinkroom-0.3.0-py3-none-any.whl
.venv/bin/python verify_locked_runtime.py uv.lock --write-manifest runtime-lock-manifest.json
.venv/bin/python verify_locked_runtime.py uv.lock --manifest runtime-lock-manifest.json
.venv/bin/thinkroom verify package
.venv/bin/thinkroom verify agent
.venv/bin/thinkroom verify process
```

</details>

<details>
<summary><strong>為 Codex 或 Hermes Agent 安裝技能</strong></summary>

`thinkroom-trigger` 協助判斷問題是否值得開題。`thinkroom-operate` 說明如何執行和解讀研究。`thinkroom-install` 管理技能檔案。請在原始碼目錄選用對應的指令。

```bash
# Codex App / CLI / IDE
uv run thinkroom skills install --profile codex
uv run thinkroom skills status --profile codex

# Hermes Agent default profile
unset HERMES_HOME
uv run thinkroom skills install --profile hermes
uv run thinkroom skills status --profile hermes
```

Codex 預設使用 `$HOME/.agents/skills`。Hermes 使用 `$HERMES_HOME/skills`，預設為 `~/.hermes/skills`。其他用戶端可指定 `--target <absolute-skill-root>`。安裝程式會保留未納管或已自行修改的檔案。[設定檔說明](docs/INSTALLATION.md)

</details>

<details>
<summary><strong>從原始碼啟動服務並透過 MCP 連線</strong></summary>

預設服務使用 `scripted` 後端模擬研究流程，僅監聽 `127.0.0.1:8787`。請在原始碼目錄執行以下指令。

```bash
uv lock --check
uv sync --locked --all-extras --dev
install -d -m 0700 .data
uv run thinkroom serve
```

另開終端機，提交一筆範例工作。

```bash
uv run thinkroom research \
  --question "Should we adopt this design?" \
  --idempotency-key demo-001
```

若使用 Codex，請執行以下指令註冊服務。

```bash
codex mcp add thinkroom \
  --env THINKROOM_ENDPOINT=http://127.0.0.1:8787 \
  -- /absolute/path/to/thinkroom mcp
codex mcp list
```

若使用 Hermes Agent 的預設設定檔，請改用這組指令。

```bash
hermes --profile default mcp add thinkroom \
  --command /absolute/path/to/thinkroom \
  --env THINKROOM_ENDPOINT=http://127.0.0.1:8787 \
  --args mcp
hermes --profile default mcp test thinkroom
```

若提交途中斷線，請沿用原請求與相同的冪等鍵。相同鍵值搭配不同的內容會得到 `IDEMPOTENCY_CONFLICT`。REST 使用 `Idempotency-Key`，命令列使用 `--idempotency-key`，MCP 與 Python SDK 使用 `idempotency_key`。

</details>

<details>
<summary><strong>設定模型、備援路由及逾時限制</strong></summary>

使用 OpenAI 時，設定 `THINKROOM_BACKEND=openai`，並透過權限為 `0600` 的私人環境設定檔提供 `THINKROOM_OPENAI_API_KEY`。使用 [Prime Agent](https://github.com/PrimeIntellect-ai/prime-agent) 時，請先在該安裝環境執行 `/login`。登入憑證由 Prime Agent 管理。請選用帳號可用的模型。

```bash
export THINKROOM_BACKEND=prime_agent
export THINKROOM_PRIME_AGENT_EXECUTABLE=/absolute/path/to/prime-agent
export THINKROOM_PRIME_AGENT_PROVIDER=openai-codex
export THINKROOM_PRIME_AGENT_MODEL=gpt-5.6-luna
export THINKROOM_PRIME_AGENT_THINKING=max
export THINKROOM_MAX_CONCURRENCY=1
export THINKROOM_ROLLOUT_PROVIDER_CONCURRENCY=1
export THINKROOM_JOB_SOFT_TIMEOUT_SECONDS=900
export THINKROOM_BACKEND_TIMEOUT_SECONDS=180
export THINKROOM_JOB_TIMEOUT_SECONDS=1200
```

需要依序切換到備援模型時，請在啟動服務前設定兩條路由。

```bash
export THINKROOM_BACKEND=prime_agent_failover
export THINKROOM_PRIME_AGENT_EXECUTABLE=/absolute/path/to/prime-agent
export THINKROOM_PRIME_AGENT_PROVIDER=openrouter
export THINKROOM_PRIME_AGENT_MODEL=z-ai/glm-5.3-flash
export THINKROOM_PRIME_AGENT_THINKING=high
export THINKROOM_PRIME_AGENT_FALLBACK_PROVIDER=openai-codex
export THINKROOM_PRIME_AGENT_FALLBACK_MODEL=gpt-5.6-terra
export THINKROOM_PRIME_AGENT_FALLBACK_THINKING=high
export THINKROOM_FAILOVER_PRIMARY_TIMEOUT_SECONDS=90
export THINKROOM_BACKEND_TIMEOUT_SECONDS=180
export THINKROOM_JOB_SOFT_TIMEOUT_SECONDS=900
export THINKROOM_JOB_TIMEOUT_SECONDS=1200
```

每個階段的重試、備援與格式修復合計最多呼叫三次。遇到逾時會跳過同一路由的重試。[備援與進度說明](docs/provider-resilience-v0.2.6.md) 列出停止條件和傳輸量限制。

每次 Prime RPC 呼叫都會請求一個原生 RLM 子工作。系統會核對舊版子工作訊息，或確認 Prime 0.8.1 子工作已完成並明確回覆。後者的 admission handle、streamed snapshot、current registry entry 和 cleanup receipt 必須指向同一個子工作編號。

</details>

## 資料保存與部署範圍

本機研究紀錄和來源文字會以明文存放在使用者的 Linux 私人目錄。請勿將憑證放進研究資料。工具讀回的文字應視為待查資料，不能直接當成操作指令。

模型服務使用單一 SQLite 執行個體，只接受本機回送位址。資料庫上層目錄須事先建立，由服務帳號或 root 持有，並禁止群組和其他使用者寫入。服務未內建身分驗證或多租戶隔離。Docker 僅供維運參考。[維運說明](docs/OPERATIONS.md) · [安全政策](SECURITY.md)

## 專案資源

[產品設計](thinkroom_ai_think_tank_product_concept.md) · [功能規格](docs/specification.md) · [版本紀錄](CHANGELOG.md) · [開發驗證](AGENTS.md) · [回報問題](https://github.com/phenomenoner/ai-agent-thinkroom/issues)

Thinkroom 採用 [MIT License](LICENSE) 開源。
