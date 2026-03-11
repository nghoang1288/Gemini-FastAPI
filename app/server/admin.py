from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.server.middleware import verify_api_key
from app.server.model_registry import get_available_models, get_model_by_name
from app.services import GeminiClientPool, GeminiClientWrapper, list_accounts, save_accounts
from app.utils.config import GeminiClientSettings

router = APIRouter()


class AccountPayload(BaseModel):
    id: str = Field(..., min_length=1)
    secure_1psid: str = Field(..., min_length=1)
    secure_1psidts: str = Field(..., min_length=1)
    proxy: str | None = Field(default=None)


class AccountsUpdateRequest(BaseModel):
    accounts: list[AccountPayload]


class TestChatRequest(BaseModel):
    model: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)
    client_id: str | None = Field(default=None)


_SETTINGS_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Gemini FastAPI Settings</title>
  <style>
    :root {
      --bg: #f3f4f6;
      --card: #ffffff;
      --text: #0f172a;
      --accent: #0f766e;
      --muted: #475569;
      --danger: #b91c1c;
      --border: #cbd5e1;
    }
    body { font-family: "Segoe UI", Tahoma, sans-serif; background: linear-gradient(135deg, #ecfeff, #f8fafc); color: var(--text); margin: 0; }
    .wrap { max-width: 1100px; margin: 28px auto; padding: 0 16px 20px; }
    h1 { margin: 0 0 8px; }
    .muted { color: var(--muted); margin-bottom: 18px; }
    .grid { display: grid; grid-template-columns: 1.1fr 1fr; gap: 16px; }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 14px; box-shadow: 0 8px 20px rgba(15, 118, 110, 0.08); }
    table { width: 100%; border-collapse: collapse; margin-top: 8px; }
    th, td { border-bottom: 1px solid #e2e8f0; padding: 8px; text-align: left; vertical-align: top; }
    input, select, textarea, button { font: inherit; }
    input, select, textarea { width: 100%; box-sizing: border-box; border: 1px solid var(--border); border-radius: 8px; padding: 8px; }
    textarea { min-height: 80px; resize: vertical; }
    .row { display: flex; gap: 8px; align-items: center; margin-top: 8px; }
    .row > * { flex: 1; }
    .row .fit { flex: 0; white-space: nowrap; }
    button { background: var(--accent); color: white; border: none; border-radius: 8px; padding: 8px 12px; cursor: pointer; }
    button.secondary { background: #334155; }
    button.warn { background: var(--danger); }
    pre { white-space: pre-wrap; background: #0b1120; color: #d1fae5; border-radius: 8px; padding: 10px; max-height: 280px; overflow: auto; }
    .status { margin-top: 8px; color: var(--muted); min-height: 20px; }
    @media (max-width: 920px) { .grid { grid-template-columns: 1fr; } }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Gemini Settings + Account Test</h1>
    <div class="muted">Manage multiple Gemini accounts, test chat by model/account, and monitor round-robin usage.</div>

    <div class="card">
      <div class="row">
        <input id="apiToken" placeholder="Bearer token (optional, only if server.api_key is set)" />
        <button class="secondary fit" onclick="refreshAll()">Refresh</button>
      </div>
    </div>

    <div class="grid">
      <div class="card">
        <h3>Accounts</h3>
        <table id="accountsTable">
          <thead>
            <tr>
              <th>ID</th>
              <th>Secure 1PSID</th>
              <th>Secure 1PSIDTS</th>
              <th>Proxy (optional)</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody></tbody>
        </table>
        <div class="row">
          <button onclick="addAccountRow()">Add Account</button>
          <button class="secondary" onclick="loadAccounts()">Reload</button>
          <button onclick="saveAccounts()">Save + Reload Pool</button>
        </div>
      </div>

      <div class="card">
        <h3>Chat Test</h3>
        <div class="row">
          <select id="modelSelect"></select>
          <button class="secondary fit" onclick="loadModels()">Reload Models</button>
        </div>
        <div class="row">
          <select id="clientSelect"></select>
        </div>
        <div class="row">
          <textarea id="messageInput" placeholder="Type a test prompt...">Say hello and identify yourself.</textarea>
        </div>
        <div class="row">
          <button onclick="sendTestChat()">Send Test Chat</button>
        </div>
        <div class="status" id="chatStatus"></div>
        <pre id="chatOutput">(empty)</pre>
      </div>
    </div>

    <div class="card" style="margin-top: 16px;">
      <h3>Usage Statistics (Round-Robin)</h3>
      <div class="row">
        <button class="secondary fit" onclick="loadUsage()">Refresh Usage</button>
      </div>
      <pre id="usageOutput">(empty)</pre>
    </div>
  </div>
  <script>
    function authHeaders() {
      const token = document.getElementById("apiToken").value.trim();
      const headers = { "Content-Type": "application/json" };
      if (token) headers["Authorization"] = "Bearer " + token;
      return headers;
    }

    function setStatus(msg) {
      document.getElementById("chatStatus").textContent = msg || "";
    }

    function accountRow(account = {}) {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><input value="${account.id || ""}" data-k="id"></td>
        <td><input value="${account.secure_1psid || ""}" data-k="secure_1psid"></td>
        <td><input value="${account.secure_1psidts || ""}" data-k="secure_1psidts"></td>
        <td><input value="${account.proxy || ""}" data-k="proxy"></td>
        <td><button class="warn" onclick="this.closest('tr').remove()">Remove</button></td>
      `;
      return tr;
    }

    async function loadAccounts() {
      const res = await fetch("/admin/api/accounts", { headers: authHeaders() });
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();
      const tbody = document.querySelector("#accountsTable tbody");
      tbody.innerHTML = "";
      (data.accounts || []).forEach(acc => tbody.appendChild(accountRow(acc)));
      if ((data.accounts || []).length === 0) addAccountRow();
      fillClientSelect(data.accounts || []);
    }

    function addAccountRow() {
      document.querySelector("#accountsTable tbody").appendChild(accountRow({}));
    }

    function collectAccounts() {
      const rows = Array.from(document.querySelectorAll("#accountsTable tbody tr"));
      return rows.map(row => {
        const obj = {};
        row.querySelectorAll("input[data-k]").forEach(inp => obj[inp.dataset.k] = inp.value.trim());
        if (!obj.proxy) obj.proxy = null;
        return obj;
      }).filter(a => a.id || a.secure_1psid || a.secure_1psidts);
    }

    async function saveAccounts() {
      const payload = { accounts: collectAccounts() };
      const res = await fetch("/admin/api/accounts", {
        method: "PUT",
        headers: authHeaders(),
        body: JSON.stringify(payload)
      });
      if (!res.ok) {
        alert("Save failed: " + await res.text());
        return;
      }
      await loadAccounts();
      await loadModels();
      await loadUsage();
      alert("Saved and reloaded pool successfully.");
    }

    function fillClientSelect(accounts) {
      const select = document.getElementById("clientSelect");
      const current = select.value;
      select.innerHTML = "";
      const auto = document.createElement("option");
      auto.value = "";
      auto.textContent = "Auto (Round-Robin)";
      select.appendChild(auto);
      accounts.forEach(acc => {
        const opt = document.createElement("option");
        opt.value = acc.id;
        opt.textContent = acc.id;
        select.appendChild(opt);
      });
      if (current) select.value = current;
    }

    async function loadModels() {
      const res = await fetch("/admin/api/models", { headers: authHeaders() });
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();
      const select = document.getElementById("modelSelect");
      select.innerHTML = "";
      (data.models || []).forEach(m => {
        const opt = document.createElement("option");
        opt.value = m.id;
        opt.textContent = `${m.id} (${m.owned_by})`;
        select.appendChild(opt);
      });
    }

    async function sendTestChat() {
      setStatus("Sending...");
      const payload = {
        model: document.getElementById("modelSelect").value,
        message: document.getElementById("messageInput").value,
        client_id: document.getElementById("clientSelect").value || null
      };
      const res = await fetch("/admin/api/test-chat", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify(payload)
      });
      if (!res.ok) {
        const txt = await res.text();
        setStatus("Failed");
        document.getElementById("chatOutput").textContent = txt;
        return;
      }
      const data = await res.json();
      setStatus(`OK via ${data.client_id}`);
      document.getElementById("chatOutput").textContent = data.output || "(empty)";
      await loadUsage();
    }

    async function loadUsage() {
      const res = await fetch("/admin/api/usage", { headers: authHeaders() });
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();
      document.getElementById("usageOutput").textContent = JSON.stringify(data, null, 2);
    }

    async function refreshAll() {
      try {
        await loadAccounts();
        await loadModels();
        await loadUsage();
        setStatus("Ready");
      } catch (err) {
        setStatus("Error: " + err.message);
      }
    }

    refreshAll();
  </script>
</body>
</html>
"""


@router.get("/settings", response_class=HTMLResponse)
async def settings_page() -> HTMLResponse:
    return HTMLResponse(content=_SETTINGS_HTML)


@router.get("/admin/api/accounts")
async def get_accounts(api_key: str = Depends(verify_api_key)) -> dict[str, Any]:
    return {"accounts": [a.model_dump(mode="json") for a in list_accounts()]}


@router.put("/admin/api/accounts")
async def update_accounts(
    payload: AccountsUpdateRequest,
    api_key: str = Depends(verify_api_key),
) -> dict[str, Any]:
    if not payload.accounts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one account must be provided.",
        )

    normalized: list[GeminiClientSettings] = []
    for account in payload.accounts:
        normalized.append(
            GeminiClientSettings(
                id=account.id.strip(),
                secure_1psid=account.secure_1psid.strip(),
                secure_1psidts=account.secure_1psidts.strip(),
                proxy=account.proxy.strip() if account.proxy else None,
            )
        )

    save_accounts(normalized)
    pool = GeminiClientPool()
    await pool.reload(init_clients=True)
    return {"ok": True, "accounts": [a.model_dump(mode="json") for a in list_accounts()]}


@router.get("/admin/api/models")
async def admin_models(api_key: str = Depends(verify_api_key)) -> dict[str, Any]:
    pool = GeminiClientPool()
    models = await get_available_models(pool)
    return {"models": [m.model_dump(mode="json") for m in models]}


@router.get("/admin/api/usage")
async def admin_usage(api_key: str = Depends(verify_api_key)) -> dict[str, Any]:
    pool = GeminiClientPool()
    return pool.usage_stats()


@router.post("/admin/api/test-chat")
async def test_chat(
    payload: TestChatRequest,
    api_key: str = Depends(verify_api_key),
) -> dict[str, Any]:
    pool = GeminiClientPool()
    try:
        model = get_model_by_name(payload.model)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    client = None
    try:
        client = await pool.acquire(payload.client_id)
        session = client.start_chat(model=model)
        response = await session.send_message(payload.message)
        output = GeminiClientWrapper.extract_output(response, include_thoughts=False)
        pool.report_request_result(client.id, success=True)
        return {"ok": True, "client_id": client.id, "output": output}
    except Exception as exc:
        if client is not None:
            pool.report_request_result(client.id, success=False, error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Chat test failed: {exc}",
        ) from exc
