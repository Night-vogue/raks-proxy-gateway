import os
import secrets
import sqlite3
import string
import time
import httpx
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

app = FastAPI(title="RAKS VPN & Proxy Gateway")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DB_PATH = os.getenv("DB_PATH", "proxy_users.db")
DEFAULT_PROXY_HOST = os.getenv("PROXY_PUBLIC_IP", "127.0.0.1").strip()
DEFAULT_PROXY_PORT = int(os.getenv("PROXY_PUBLIC_PORT", "8888"))
RENDER_PUBLIC_URL = os.getenv(
    "RENDER_PUBLIC_URL", "https://raks-proxy-gateway.onrender.com"
).strip().rstrip("/")

PAYHERO_AUTH_TOKEN = os.getenv("PAYHERO_AUTH_TOKEN", "").strip()
if PAYHERO_AUTH_TOKEN.lower().startswith("basic "):
    PAYHERO_AUTH_TOKEN = PAYHERO_AUTH_TOKEN[6:].strip()

PAYHERO_CHANNEL_ID = int(os.getenv("PAYHERO_CHANNEL_ID", "0"))

PLANS = {
    "trial72h": {"name": "Free 72-Hour Welcome Pass", "days": 3, "price_kes": 0},
    "24h": {"name": "24-Hour Daily Pass", "days": 1, "price_kes": 30},
    "1d": {"name": "24-Hour Daily Pass", "days": 1, "price_kes": 30},
    "7d": {"name": "7-Day Weekly Pass", "days": 7, "price_kes": 200},
    "30d": {"name": "30-Day Monthly Pass", "days": 30, "price_kes": 500},
}

REGIONAL_GATEWAYS = {
    "USA": (os.getenv("GATEWAY_US", DEFAULT_PROXY_HOST), DEFAULT_PROXY_PORT, "us"),
    "UK": (os.getenv("GATEWAY_UK", DEFAULT_PROXY_HOST), DEFAULT_PROXY_PORT, "gb"),
    "Germany": (os.getenv("GATEWAY_DE", DEFAULT_PROXY_HOST), DEFAULT_PROXY_PORT, "de"),
    "Netherlands": (os.getenv("GATEWAY_NL", DEFAULT_PROXY_HOST), DEFAULT_PROXY_PORT, "nl"),
    "Singapore": (os.getenv("GATEWAY_SG", DEFAULT_PROXY_HOST), DEFAULT_PROXY_PORT, "sg"),
    "UAE": (os.getenv("GATEWAY_AE", DEFAULT_PROXY_HOST), DEFAULT_PROXY_PORT, "ae"),
    "Canada": (os.getenv("GATEWAY_CA", DEFAULT_PROXY_HOST), DEFAULT_PROXY_PORT, "ca"),
    "Kenya": (os.getenv("GATEWAY_KE", DEFAULT_PROXY_HOST), DEFAULT_PROXY_PORT, "ke"),
}


class AppPayRequest(BaseModel):
    phone: str
    plan: str
    amount: int = 0
    location: str = "USA - New York"


def resolve_gateway(location: str):
    for key, (host, port, code) in REGIONAL_GATEWAYS.items():
        if key.lower() in location.lower():
            return host, port, code
    clean_slug = "".join(c for c in location if c.isalpha()).lower()[:4] or "glbl"
    return DEFAULT_PROXY_HOST, DEFAULT_PROXY_PORT, clean_slug


def normalize_phone(phone: str) -> str:
    clean = phone.strip().replace(" ", "").replace("-", "").lstrip("+")
    if clean.startswith("0") and len(clean) == 10:
        return "254" + clean[1:]
    return clean


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                password TEXT NOT NULL,
                expires_at INTEGER NOT NULL,
                bytes_used INTEGER DEFAULT 0,
                is_active INTEGER DEFAULT 1,
                location TEXT DEFAULT 'Global'
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                invoice_id TEXT PRIMARY KEY,
                phone TEXT NOT NULL,
                plan_id TEXT NOT NULL,
                amount INTEGER NOT NULL,
                location TEXT DEFAULT 'Global',
                status TEXT DEFAULT 'PENDING',
                username TEXT,
                password TEXT,
                created_at INTEGER NOT NULL
            )
        """)
        conn.commit()


init_db()


def generate_credentials(region_code: str = "glbl"):
    suffix = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(5))
    username = f"raks_{region_code}_{suffix}"
    password = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12))
    return username, password


def provision_user(username: str, password: str, days: int, location: str = "Global"):
    expires_at = int(time.time()) + (days * 86400)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO users (username, password, expires_at, is_active, location)
            VALUES (?, ?, ?, 1, ?)
            ON CONFLICT(username) DO UPDATE SET
                password=excluded.password,
                expires_at=excluded.expires_at,
                is_active=1,
                location=excluded.location
            """,
            (username, password, expires_at, location),
        )
        conn.commit()


async def create_order_or_trial(phone: str, plan_id: str, location: str):
    if plan_id not in PLANS:
        raise HTTPException(status_code=400, detail=f"Invalid plan selected: {plan_id}")

    clean_phone = normalize_phone(phone)
    if len(clean_phone) < 9 or not clean_phone.isdigit():
        raise HTTPException(status_code=400, detail="Please enter a valid mobile money number.")

    plan = PLANS[plan_id]
    amount = plan["price_kes"]
    host, port, region_code = resolve_gateway(location)

    if plan_id == "trial72h" or amount == 0:
        with sqlite3.connect(DB_PATH) as conn:
            existing = conn.execute(
                "SELECT invoice_id FROM orders WHERE phone = ? AND plan_id = 'trial72h'",
                (clean_phone,),
            ).fetchone()
            if existing:
                raise HTTPException(
                    status_code=400,
                    detail="Free 72-Hour Welcome Pass already claimed for this number.",
                )

            invoice_id = f"TRIAL-{secrets.token_hex(4).upper()}"
            username, password = generate_credentials(region_code)
            provision_user(username, password, plan["days"], location)

            conn.execute(
                """
                INSERT INTO orders (invoice_id, phone, plan_id, amount, location, status, username, password, created_at)
                VALUES (?, ?, ?, 0, ?, 'PAID', ?, ?, ?)
                """,
                (invoice_id, clean_phone, "trial72h", location, username, password, int(time.time())),
            )
            conn.commit()

        return {
            "invoice_id": invoice_id,
            "status": "PAID",
            "host": host,
            "port": port,
            "username": username,
            "password": password,
            "location": location,
        }

    if not PAYHERO_AUTH_TOKEN or PAYHERO_CHANNEL_ID == 0:
        raise HTTPException(
            status_code=500,
            detail="PAYHERO_AUTH_TOKEN or PAYHERO_CHANNEL_ID not configured on Render.",
        )

    external_ref = f"RAKS-{secrets.token_hex(4).upper()}"
    headers = {
        "Authorization": f"Basic {PAYHERO_AUTH_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "amount": amount,
        "phone_number": clean_phone,
        "channel_id": PAYHERO_CHANNEL_ID,
        "provider": "m-pesa",
        "external_reference": external_ref,
        "callback_url": f"{RENDER_PUBLIC_URL}/payhero/webhook",
    }

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            "https://backend.payhero.co.ke/api/v2/payments",
            json=payload,
            headers=headers,
            timeout=15.0,
        )

    if resp.status_code not in (200, 201):
        raise HTTPException(status_code=502, detail=f"PayHero STK push failed: {resp.text}")

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO orders (invoice_id, phone, plan_id, amount, location, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'PENDING', ?)
            """,
            (external_ref, clean_phone, plan_id, amount, location, int(time.time())),
        )
        conn.commit()

    return {"invoice_id": external_ref, "status": "PENDING"}


@app.get("/", response_class=HTMLResponse)
async def home():
    return """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>RAKS Private Proxy Gateway</title>
    <style>
        body { font-family: system-ui, sans-serif; background: #0d1117; color: #e6edf3; display: flex; justify-content: center; padding: 40px 16px; margin: 0; }
        .card { background: #161b22; border: 1px solid #30363d; border-radius: 12px; max-width: 420px; width: 100%; padding: 28px; }
        h1 { font-size: 1.4rem; margin-top: 0; color: #58a6ff; }
        label { display: block; margin: 14px 0 6px; font-size: 0.9rem; color: #8b949e; }
        select, input { width: 100%; padding: 12px; border-radius: 8px; border: 1px solid #30363d; background: #0d1117; color: #fff; box-sizing: border-box; font-size: 1rem; }
        button { width: 100%; margin-top: 20px; padding: 14px; border: none; border-radius: 8px; background: #238636; color: #fff; font-weight: 700; font-size: 1rem; cursor: pointer; }
        button:hover { background: #2ea043; }
        button:disabled { opacity: 0.65; cursor: not-allowed; }
        .box { margin-top: 20px; padding: 14px; background: #0d1117; border: 1px solid #30363d; border-radius: 8px; font-size: 0.9rem; display: none; line-height: 1.6; }
        code { color: #79c0ff; font-weight: bold; }
        .err { color: #f85149; }
        .ok { color: #3fb950; font-weight: bold; margin-bottom: 8px; }
    </style>
</head>
<body>
    <div class="card">
        <h1>RAKS VPN &amp; Proxy</h1>
        <p style="color:#8b949e;font-size:0.9rem;">Instant dedicated proxy credentials delivered via Mobile Money prompt.</p>
        <form id="payForm">
            <label for="plan_id">Select Plan</label>
            <select id="plan_id" required>
                <option value="trial72h">Free 72-Hour Welcome Pass &mdash; KES 0</option>
                <option value="24h">24-Hour Daily Pass &mdash; KES 30</option>
                <option value="7d" selected>7-Day Weekly Pass &mdash; KES 200</option>
                <option value="30d">30-Day Monthly Pass &mdash; KES 500</option>
            </select>
            <label for="phone">Mobile Money Number (07... or 01...)</label>
            <input type="text" id="phone" placeholder="e.g. 0700000000" required />
            <button type="submit" id="btn">Activate / Pay</button>
        </form>
        <div class="box" id="statusBox"></div>
    </div>
    <script>
        (function() {
            const form = document.getElementById("payForm");
            const box = document.getElementById("statusBox");
            const btn = document.getElementById("btn");

            function escapeText(val) {
                const div = document.createElement("div");
                div.textContent = String(val == null ? "" : val);
                return div.innerHTML;
            }

            function renderCredentials(titleText, info) {
                box.innerHTML =
                    '<div class="ok">' + escapeText(titleText) + "</div>" +
                    "Host: <code>" + escapeText(info.host) + "</code><br/>" +
                    "Port: <code>" + escapeText(info.port) + "</code><br/>" +
                    "Username: <code>" + escapeText(info.username) + "</code><br/>" +
                    "Password: <code>" + escapeText(info.password) + "</code>";
            }

            function showError(msg) {
                box.innerHTML = '<span class="err">Error: ' + escapeText(msg || "Request failed") + "</span>";
                btn.disabled = false;
                btn.innerText = "Activate / Pay";
            }

            form.addEventListener("submit", async function(e) {
                e.preventDefault();
                btn.disabled = true;
                btn.innerText = "Sending Prompt...";
                box.style.display = "block";
                box.innerText = "Contacting RAKS Gateway...";

                try {
                    const formData = new URLSearchParams();
                    formData.append("plan_id", document.getElementById("plan_id").value);
                    formData.append("phone", document.getElementById("phone").value.trim());

                    const res = await fetch("/checkout", { method: "POST", body: formData });
                    const rawText = await res.text();
                    let data = {};
                    try {
                        data = JSON.parse(rawText);
                    } catch (parseErr) {
                        showError(rawText.slice(0, 180));
                        return;
                    }

                    if (!res.ok) {
                        showError(data.detail || "Failed");
                        return;
                    }

                    if (data.status === "PAID") {
                        renderCredentials("Activated!", data);
                        btn.innerText = "Active";
                        return;
                    }

                    const invoiceId = data.invoice_id;
                    box.innerHTML = "Prompt sent (Ref: <code>" + escapeText(invoiceId) + "</code>). Enter your PIN on your phone...";

                    const poll = setInterval(async function() {
                        try {
                            const check = await fetch("/order/" + encodeURIComponent(invoiceId));
                            const info = await check.json();
                            if (info.status === "PAID") {
                                clearInterval(poll);
                                renderCredentials("Payment Confirmed!", info);
                                btn.innerText = "Paid";
                            }
                        } catch (pollErr) {
                            // Keep polling on transient network hiccups
                        }
                    }, 3000);
                } catch (err) {
                    showError(err && err.message ? err.message : "Network error");
                }
            });
        })();
    </script>
</body>
</html>
"""


@app.post("/api/pay")
async def api_pay(req: AppPayRequest):
    return await create_order_or_trial(phone=req.phone, plan_id=req.plan, location=req.location)


@app.post("/checkout")
async def checkout(plan_id: str = Form(...), phone: str = Form(...), location: str = Form("USA - New York")):
    return await create_order_or_trial(phone=phone, plan_id=plan_id, location=location)


@app.post("/payhero/webhook")
async def payhero_webhook(request: Request):
    data = await request.json()
    response_obj = data.get("response", data)
    status = str(response_obj.get("Status", "")).upper()
    external_ref = response_obj.get("ExternalReference") or response_obj.get("external_reference")

    if status in ("SUCCESS", "COMPLETED", "PAID") and external_ref:
        with sqlite3.connect(DB_PATH) as conn:
            row = conn.execute(
                "SELECT plan_id, status, location FROM orders WHERE invoice_id = ?",
                (external_ref,),
            ).fetchone()
            if row and row[1] != "PAID":
                plan_id, _, location = row
                days = PLANS[plan_id]["days"]
                _, _, region_code = resolve_gateway(location or "USA - New York")
                username, password = generate_credentials(region_code)
                provision_user(username, password, days, location or "USA - New York")
                conn.execute(
                    "UPDATE orders SET status = 'PAID', username = ?, password = ? WHERE invoice_id = ?",
                    (username, password, external_ref),
                )
                conn.commit()

    return JSONResponse({"received": True})


@app.get("/order/{invoice_id}")
@app.get("/api/status/{invoice_id}")
async def check_order(invoice_id: str):
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT status, username, password, location FROM orders WHERE invoice_id = ?",
            (invoice_id,),
        ).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Order not found")

    status, username, password, location = row
    host, port, _ = resolve_gateway(location or "USA - New York")

    return {
        "status": status,
        "host": host,
        "port": port,
        "username": username,
        "password": password,
        "location": location,
    }
