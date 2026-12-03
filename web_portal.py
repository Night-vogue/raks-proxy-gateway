import hashlib
import hmac
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import httpx
import jwt
from fastapi import FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    psycopg2 = None
    RealDictCursor = None

app = FastAPI(title="RAKS Private Proxy Gateway")

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
JWT_SECRET = os.getenv("JWT_SECRET", "raks_secret_key_2026_998877")
APK_DOWNLOAD_URL = os.getenv(
    "APK_DOWNLOAD_URL",
    "https://github.com/Night-vogue/raks-proxy-gateway/releases/latest/download/RAKS-Ghost-Proxy-v1.0.apk",
).strip()

OWNER_PHONES = {"254726226606"}
OWNER_EMAILS = {"johnstoneimbaro004@gmail.com"}
OWNER_USERNAMES = {"ghost._.kernel"}
OWNER_EXPIRY = datetime(2099, 12, 31, 23, 59, 59, tzinfo=timezone.utc)

ORDERS: Dict[str, Dict[str, Any]] = {}
CLAIMED_TRIALS: set[str] = set()

PLANS: Dict[str, Dict[str, Any]] = {
    "trial72h": {"label": "Free 72-Hour Welcome Pass", "amount": 0, "duration_sec": 72 * 3600},
    "24h": {"label": "24-Hour Daily Pass", "amount": 30, "duration_sec": 24 * 3600},
    "7d": {"label": "7-Day Weekly Pass", "amount": 200, "duration_sec": 7 * 24 * 3600},
    "30d": {"label": "30-Day Monthly Pass", "amount": 500, "duration_sec": 30 * 24 * 3600},
}

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>RAKS Private Proxy Gateway</title>
    <style>
        body { font-family: system-ui, sans-serif; background: #0d1117; color: #e6edf3; display: flex; justify-content: center; padding: 40px 16px; }
        .card { background: #161b22; border: 1px solid #30363d; border-radius: 12px; max-width: 440px; width: 100%; padding: 28px; }
        h1 { font-size: 1.4rem; margin-top: 0; color: #58a6ff; }
        .tabs { display: flex; gap: 8px; margin-bottom: 18px; border-bottom: 1px solid #30363d; padding-bottom: 12px; }
        .tab-btn { flex: 1; margin-top: 0; padding: 10px 8px; background: #21262d; color: #8b949e; border: 1px solid #30363d; border-radius: 8px; font-size: 0.9rem; font-weight: 600; cursor: pointer; }
        .tab-btn.active { background: #1f6feb; color: #ffffff; border-color: #388bfd; }
        .panel { display: none; }
        .panel.active { display: block; }
        label { display: block; margin: 12px 0 6px; font-size: 0.9rem; color: #8b949e; }
        select, input { width: 100%; padding: 12px; border-radius: 8px; border: 1px solid #30363d; background: #0d1117; color: #fff; box-sizing: border-box; font-size: 1rem; }
        .pw-wrap { position: relative; display: flex; align-items: center; }
        .pw-wrap input { padding-right: 44px; }
        .eye-btn {
            position: absolute;
            right: 8px;
            background: transparent;
            border: none;
            color: #8b949e;
            cursor: pointer;
            padding: 6px;
            display: flex;
            align-items: center;
            justify-content: center;
        }
        .eye-btn:hover { color: #e6edf3; }
        button.primary { width: 100%; margin-top: 20px; padding: 14px; border: none; border-radius: 8px; background: #238636; color: #fff; font-weight: 700; font-size: 1rem; cursor: pointer; }
        button.primary:hover:not(:disabled) { background: #2ea043; }
        button:disabled { opacity: 0.65; cursor: not-allowed; }
        .topbar-user {
            display: flex;
            justify-content: space-between;
            align-items: center;
            background: #0d1117;
            border: 1px solid #30363d;
            border-radius: 8px;
            padding: 10px 12px;
            margin-bottom: 16px;
            font-size: 0.85rem;
        }
        .logout-btn {
            background: #21262d;
            border: 1px solid #30363d;
            color: #f85149;
            border-radius: 6px;
            padding: 5px 10px;
            font-size: 0.8rem;
            font-weight: 600;
            cursor: pointer;
        }
        .logout-btn:hover { background: #30363d; }
        .apk-btn {
            display: block;
            width: 100%;
            box-sizing: border-box;
            text-align: center;
            margin-top: 12px;
            padding: 13px;
            border-radius: 8px;
            border: 1px solid #30363d;
            background: #21262d;
            color: #58a6ff;
            font-weight: 700;
            font-size: 0.95rem;
            text-decoration: none;
        }
        .apk-btn:hover { background: #30363d; color: #79c0ff; }
        .divider { margin-top: 22px; padding-top: 16px; border-top: 1px solid #30363d; text-align: center; }
        .box { margin-top: 18px; padding: 14px; background: #0d1117; border: 1px solid #30363d; border-radius: 8px; font-size: 0.9rem; display: none; line-height: 1.6; }
        code { color: #79c0ff; font-weight: bold; }
    </style>
</head>
<body>
    <div class="card">
        <h1>RAKS VPN &amp; Proxy</h1>
        <p style="color:#8b949e;font-size:0.9rem;">Sign in or create an account to activate &amp; manage your proxy.</p>

        <!-- AUTH VIEW (SHOWN BEFORE LOGIN) -->
        <div id="authSection">
            <div class="tabs">
                <button type="button" class="tab-btn active" id="tabLoginBtn" onclick="switchAuthTab('login')">Log In</button>
                <button type="button" class="tab-btn" id="tabSignupBtn" onclick="switchAuthTab('signup')">Sign Up</button>
            </div>

            <!-- LOG IN PANEL -->
            <div id="panel-login" class="panel active">
                <form id="loginForm">
                    <label>Phone Number, Email, or Username</label>
                    <input type="text" id="login_id" placeholder="07..., email, or username" required />
                    <label>Password</label>
                    <div class="pw-wrap">
                        <input type="password" id="login_password" placeholder="Enter your password" required />
                        <button type="button" class="eye-btn" onclick="togglePw('login_password', this)" aria-label="Show password">
                            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path>
                                <circle cx="12" cy="12" r="3"></circle>
                            </svg>
                        </button>
                    </div>
                    <button type="submit" class="primary" id="loginBtn">Log In</button>
                </form>
                <div class="box" id="loginBox"></div>
            </div>

            <!-- SIGN UP PANEL -->
            <div id="panel-signup" class="panel">
                <form id="signupForm">
                    <label>Phone Number (07... or 01...)</label>
                    <input type="text" id="reg_phone" placeholder="e.g. 0712345678" required />
                    <label>Email Address</label>
                    <input type="email" id="reg_email" placeholder="you@example.com" required />
                    <label>Username</label>
                    <input type="text" id="reg_username" placeholder="Choose a username" minlength="3" required />
                    <label>Password</label>
                    <div class="pw-wrap">
                        <input type="password" id="reg_password" placeholder="Min 6 characters" minlength="6" required />
                        <button type="button" class="eye-btn" onclick="togglePw('reg_password', this)" aria-label="Show password">
                            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path>
                                <circle cx="12" cy="12" r="3"></circle>
                            </svg>
                        </button>
                    </div>
                    <label>Confirm Password</label>
                    <div class="pw-wrap">
                        <input type="password" id="reg_confirm_password" placeholder="Re-enter your password" minlength="6" required />
                        <button type="button" class="eye-btn" onclick="togglePw('reg_confirm_password', this)" aria-label="Show confirm password">
                            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path>
                                <circle cx="12" cy="12" r="3"></circle>
                            </svg>
                        </button>
                    </div>
                    <button type="submit" class="primary" id="regBtn">Create Account</button>
                </form>
                <div class="box" id="signupBox"></div>
            </div>
        </div>

        <!-- DASHBOARD VIEW (ONLY SHOWN AFTER SIGN UP OR LOG IN) -->
        <div id="dashboardSection" style="display:none;">
            <div class="topbar-user">
                <span id="signedInLabel" style="color:#3fb950;font-weight:600;">Signed in</span>
                <button type="button" class="logout-btn" onclick="logoutUser()">Log Out</button>
            </div>

            <div class="box" id="accountProxyBox" style="margin-top:0;margin-bottom:16px;"></div>

            <form id="payForm">
                <label>Select Plan to Activate / Pay</label>
                <select id="plan_id" required>
                    <option value="trial72h">Free 72-Hour Welcome Pass &mdash; KES 0</option>
                    <option value="24h">24-Hour Daily Pass &mdash; KES 30</option>
                    <option value="7d" selected>7-Day Weekly Pass &mdash; KES 200</option>
                    <option value="30d">30-Day Monthly Pass &mdash; KES 500</option>
                </select>
                <label>Mobile Money Number (07... or 01...)</label>
                <input type="text" id="phone" placeholder="e.g. 0700000000" required />
                <button type="submit" class="primary" id="btn">Activate / Pay</button>
            </form>
            <div class="box" id="statusBox"></div>
        </div>

        <div class="divider">
            <span style="color:#8b949e;font-size:0.85rem;">Want one-tap connect on your Android phone?</span>
            <a href="/download/apk" class="apk-btn">&#11015; Download Android App (.APK)</a>
        </div>
    </div>

    <script>
        const EYE_OPEN = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path><circle cx="12" cy="12" r="3"></circle></svg>';
        const EYE_OFF = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path><line x1="1" y1="1" x2="23" y2="23"></line></svg>';

        function togglePw(inputId, btnEl) {
            const inp = document.getElementById(inputId);
            if (inp.type === "password") {
                inp.type = "text";
                btnEl.innerHTML = EYE_OFF;
            } else {
                inp.type = "password";
                btnEl.innerHTML = EYE_OPEN;
            }
        }

        function switchAuthTab(name) {
            document.getElementById("tabLoginBtn").classList.toggle("active", name === "login");
            document.getElementById("tabSignupBtn").classList.toggle("active", name === "signup");
            document.getElementById("panel-login").classList.toggle("active", name === "login");
            document.getElementById("panel-signup").classList.toggle("active", name === "signup");
        }

        function esc(val) {
            const el = document.createElement("div");
            el.textContent = val == null ? "" : String(val);
            return el.innerHTML;
        }

        function enterDashboard(user) {
            document.getElementById("authSection").style.display = "none";
            document.getElementById("dashboardSection").style.display = "block";
            const label = user.username || user.phone || user.email || "Member";
            document.getElementById("signedInLabel").textContent = "Signed in: " + label;
            if (user.phone) {
                document.getElementById("phone").value = user.phone;
            }

            const accBox = document.getElementById("accountProxyBox");
            accBox.style.display = "block";
            if (user.proxy_host && user.proxy_username) {
                accBox.innerHTML =
                    "<div style='color:#3fb950;font-weight:bold;margin-bottom:4px;'>Your Active Proxy Credentials</div>" +
                    "Host: <code>" + esc(user.proxy_host) + "</code><br/>" +
                    "Port: <code>" + esc(user.proxy_port) + "</code><br/>" +
                    "Username: <code>" + esc(user.proxy_username) + "</code><br/>" +
                    "Password: <code>" + esc(user.proxy_password) + "</code>" +
                    (user.expires_at ? "<br/>Expires (UTC): <code>" + esc(user.expires_at) + "</code>" : "");
            } else {
                accBox.innerHTML =
                    "Welcome <code>" + esc(label) + "</code>! Select a plan below and click <b>Activate / Pay</b> to get your proxy credentials.";
            }
        }

        function logoutUser() {
            localStorage.removeItem("raks_token");
            document.getElementById("dashboardSection").style.display = "none";
            document.getElementById("authSection").style.display = "block";
            document.getElementById("statusBox").style.display = "none";
        }

        // Auto-restore session if already logged in
        (async function restoreSession() {
            const token = localStorage.getItem("raks_token");
            if (!token) return;
            try {
                const res = await fetch("/api/me", {
                    headers: { "Authorization": "Bearer " + token }
                });
                if (res.ok) {
                    const data = await res.json();
                    if (data.user) enterDashboard(data.user);
                } else {
                    localStorage.removeItem("raks_token");
                }
            } catch (e) {}
        })();

        // --- SIGN UP ---
        document.getElementById("signupForm").addEventListener("submit", async function(e) {
            e.preventDefault();
            const box = document.getElementById("signupBox");
            const btn = document.getElementById("regBtn");

            const pw = document.getElementById("reg_password").value;
            const confirmPw = document.getElementById("reg_confirm_password").value;
            if (pw !== confirmPw) {
                box.style.display = "block";
                box.innerHTML = "<span style='color:#f85149;'>Error: Passwords do not match.</span>";
                return;
            }

            btn.disabled = true;
            btn.innerText = "Creating Account...";
            box.style.display = "block";
            box.textContent = "Registering...";

            try {
                const body = new URLSearchParams();
                body.append("phone", document.getElementById("reg_phone").value.trim());
                body.append("email", document.getElementById("reg_email").value.trim());
                body.append("username", document.getElementById("reg_username").value.trim());
                body.append("password", pw);
                body.append("confirm_password", confirmPw);

                const res = await fetch("/api/register", { method: "POST", body });
                const data = await res.json();
                if (!res.ok) {
                    box.innerHTML = "<span style='color:#f85149;'>Error: " + esc(data.detail || "Registration failed") + "</span>";
                } else {
                    localStorage.setItem("raks_token", data.token);
                    box.style.display = "none";
                    enterDashboard(data.user);
                }
            } catch (err) {
                box.innerHTML = "<span style='color:#f85149;'>Error: " + esc(err.message) + "</span>";
            } finally {
                btn.disabled = false;
                btn.innerText = "Create Account";
            }
        });

        // --- LOG IN ---
        document.getElementById("loginForm").addEventListener("submit", async function(e) {
            e.preventDefault();
            const box = document.getElementById("loginBox");
            const btn = document.getElementById("loginBtn");
            btn.disabled = true;
            btn.innerText = "Logging In...";
            box.style.display = "block";
            box.textContent = "Verifying credentials...";

            try {
                const body = new URLSearchParams();
                body.append("login_id", document.getElementById("login_id").value.trim());
                body.append("password", document.getElementById("login_password").value);

                const res = await fetch("/api/login", { method: "POST", body });
                const data = await res.json();
                if (!res.ok) {
                    box.innerHTML = "<span style='color:#f85149;'>Error: " + esc(data.detail || "Login failed") + "</span>";
                } else {
                    localStorage.setItem("raks_token", data.token);
                    box.style.display = "none";
                    enterDashboard(data.user);
                }
            } catch (err) {
                box.innerHTML = "<span style='color:#f85149;'>Error: " + esc(err.message) + "</span>";
            } finally {
                btn.disabled = false;
                btn.innerText = "Log In";
            }
        });

        // --- CHECKOUT / PAY (ONLY ACCESSIBLE AFTER LOGIN) ---
        const form = document.getElementById("payForm");
        const box = document.getElementById("statusBox");
        const btn = document.getElementById("btn");
        let activePoll = null;

        function setError(message) {
            if (activePoll) {
                clearInterval(activePoll);
                activePoll = null;
            }
            box.innerHTML = "<span style='color:#f85149;'>Error: " + esc(message) + "</span>";
            btn.disabled = false;
            btn.innerText = "Activate / Pay";
        }

        function renderCreds(title, info) {
            if (activePoll) {
                clearInterval(activePoll);
                activePoll = null;
            }
            const receiptLine = info.mpesa_receipt
                ? "<br/>Receipt: <code>" + esc(info.mpesa_receipt) + "</code>"
                : "";
            const expLine = info.expires_at
                ? "<br/>Expires (UTC): <code>" + esc(info.expires_at) + "</code>"
                : "";
            box.innerHTML =
                "<div style='color:#3fb950;font-weight:bold;margin-bottom:8px;'>" + esc(title) + "</div>" +
                "Host: <code>" + esc(info.host) + "</code><br/>" +
                "Port: <code>" + esc(info.port) + "</code><br/>" +
                "Username: <code>" + esc(info.username) + "</code><br/>" +
                "Password: <code>" + esc(info.password) + "</code>" +
                receiptLine +
                expLine;
        }

        form.addEventListener("submit", async function(e) {
            e.preventDefault();
            if (activePoll) {
                clearInterval(activePoll);
                activePoll = null;
            }

            const planId = document.getElementById("plan_id").value;
            const cleanPhone = document.getElementById("phone").value.replace(/\D/g, "");

            if (!cleanPhone || cleanPhone.length < 9) {
                box.style.display = "block";
                setError("Enter a valid Kenyan mobile money number (e.g. 0712345678 or 254712345678).");
                return;
            }

            btn.disabled = true;
            btn.innerText = "Sending Prompt...";
            box.style.display = "block";
            box.textContent = "Contacting RAKS Gateway...";

            try {
                const formData = new URLSearchParams();
                formData.append("plan_id", planId);
                formData.append("phone", cleanPhone);

                const res = await fetch("/checkout", { method: "POST", body: formData });
                const text = await res.text();
                let data = {};
                try {
                    data = JSON.parse(text);
                } catch (err) {
                    setError(text.slice(0, 180) || "Invalid JSON response from server.");
                    return;
                }

                if (!res.ok) {
                    setError(data.detail || data.message || "Checkout request failed.");
                    return;
                }

                if (data.status === "PAID") {
                    renderCreds("Activated!", data);
                    btn.innerText = "Active";
                    btn.disabled = false;
                    return;
                }

                const invoiceId = data.invoice_id || data.reference;
                if (!invoiceId) {
                    setError("Server did not return an invoice_id/reference.");
                    return;
                }

                box.innerHTML = "Prompt sent (Ref: <code>" + esc(invoiceId) + "</code>). Enter your PIN on your phone...";

                let attempts = 0;
                activePoll = setInterval(async function() {
                    attempts += 1;
                    try {
                        const check = await fetch("/order/" + encodeURIComponent(invoiceId));
                        const info = await check.json();

                        if (info.status === "PAID") {
                            renderCreds("Payment Confirmed!", info);
                            btn.innerText = "Paid";
                            btn.disabled = false;
                            return;
                        }

                        const st = String(info.status || "").toUpperCase();
                        if (["FAILED", "CANCELLED", "EXPIRED", "REJECTED"].includes(st)) {
                            setError("Payment " + st + (info.message ? " - " + info.message : ""));
                            return;
                        }

                        if (attempts >= 40) {
                            setError("Timed out waiting for M-Pesa confirmation. Check your phone or try again.");
                        }
                    } catch (pollErr) {
                        if (attempts >= 40) {
                            setError("Could not confirm payment status.");
                        }
                    }
                }, 3000);
            } catch (netErr) {
                setError(netErr.message || "Network error");
            }
        });
    </script>
</body>
</html>"""


def get_db_conn():
    if not DATABASE_URL or psycopg2 is None:
        return None
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)


def init_db() -> None:
    conn = get_db_conn()
    if not conn:
        return
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        id SERIAL PRIMARY KEY,
                        identifier VARCHAR(120) UNIQUE NOT NULL,
                        phone VARCHAR(32) UNIQUE,
                        email VARCHAR(255) UNIQUE,
                        username VARCHAR(120) UNIQUE,
                        password_hash TEXT NOT NULL,
                        proxy_host VARCHAR(128),
                        proxy_port INTEGER,
                        proxy_username VARCHAR(128),
                        proxy_password VARCHAR(128),
                        expires_at TIMESTAMPTZ,
                        created_at TIMESTAMPTZ DEFAULT NOW()
                    );
                    """
                )
                cur.execute(
                    """
                    ALTER TABLE users
                        ADD COLUMN IF NOT EXISTS phone VARCHAR(32) UNIQUE,
                        ADD COLUMN IF NOT EXISTS email VARCHAR(255) UNIQUE,
                        ADD COLUMN IF NOT EXISTS username VARCHAR(120) UNIQUE,
                        ADD COLUMN IF NOT EXISTS proxy_host VARCHAR(128),
                        ADD COLUMN IF NOT EXISTS proxy_port INTEGER,
                        ADD COLUMN IF NOT EXISTS proxy_username VARCHAR(128),
                        ADD COLUMN IF NOT EXISTS proxy_password VARCHAR(128);
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS orders (
                        invoice_id VARCHAR(128) PRIMARY KEY,
                        reference VARCHAR(128) NOT NULL,
                        plan_id VARCHAR(32) NOT NULL,
                        phone VARCHAR(32) NOT NULL,
                        status VARCHAR(32) NOT NULL,
                        message TEXT,
                        mpesa_receipt VARCHAR(64),
                        host VARCHAR(128) NOT NULL,
                        port INTEGER NOT NULL,
                        username VARCHAR(128) NOT NULL,
                        password VARCHAR(128) NOT NULL,
                        expires_at TIMESTAMPTZ,
                        created_at TIMESTAMPTZ DEFAULT NOW()
                    );
                    """
                )
    finally:
        conn.close()


@app.on_event("startup")
def on_startup() -> None:
    init_db()


def serialize_record(record: Dict[str, Any]) -> Dict[str, Any]:
    clean = dict(record)
    for key in ("expires_at", "created_at"):
        val = clean.get(key)
        if isinstance(val, datetime):
            clean[key] = val.astimezone(timezone.utc).isoformat()
    return clean


def hash_password(raw_password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", raw_password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${dk.hex()}"


def verify_password(raw_password: str, stored_hash: str) -> bool:
    if "$" not in (stored_hash or ""):
        return False
    salt, expected_hex = stored_hash.split("$", 1)
    dk = hashlib.pbkdf2_hmac("sha256", raw_password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return hmac.compare_digest(dk.hex(), expected_hex)


def is_owner_account(
    phone: Optional[str] = None,
    email: Optional[str] = None,
    username: Optional[str] = None,
) -> bool:
    if phone and phone.strip() in OWNER_PHONES:
        return True
    if email and email.strip().lower() in OWNER_EMAILS:
        return True
    if username and username.strip().lower() in OWNER_USERNAMES:
        return True
    return False


def ensure_owner_proxy_access(user_row: Dict[str, Any]) -> Dict[str, Any]:
    """Automatically provisions lifetime owner proxy credentials if missing."""
    user_data = serialize_record(dict(user_row))
    user_data.pop("password_hash", None)

    if not is_owner_account(
        phone=user_data.get("phone") or user_data.get("identifier"),
        email=user_data.get("email"),
        username=user_data.get("username"),
    ):
        return user_data

    if user_data.get("proxy_host") and user_data.get("proxy_username") and user_data.get("proxy_password"):
        return user_data

    creds = generate_proxy_creds("owner")
    conn = get_db_conn()
    if conn:
        try:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE users
                        SET proxy_host = %s,
                            proxy_port = %s,
                            proxy_username = %s,
                            proxy_password = %s,
                            expires_at = %s
                        WHERE id = %s
                        RETURNING *
                        """,
                        (
                            creds["host"],
                            int(creds["port"]),
                            creds["username"],
                            creds["password"],
                            OWNER_EXPIRY,
                            user_data["id"],
                        ),
                    )
                    updated = cur.fetchone()
                    if updated:
                        user_data = serialize_record(dict(updated))
                        user_data.pop("password_hash", None)
        finally:
            conn.close()
    return user_data


def has_claimed_trial(msisdn: str) -> bool:
    if msisdn in CLAIMED_TRIALS:
        return True
    conn = get_db_conn()
    if not conn:
        return False
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM orders WHERE phone = %s AND plan_id = 'trial72h' LIMIT 1",
                (msisdn,),
            )
            if cur.fetchone():
                CLAIMED_TRIALS.add(msisdn)
                return True
            return False
    finally:
        conn.close()


def issue_session_token(phone: str, plan_id: str) -> str:
    payload = {
        "sub": phone,
        "plan": plan_id,
        "exp": datetime.now(timezone.utc) + timedelta(days=30),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def save_order(order: Dict[str, Any]) -> None:
    clean_order = serialize_record(order)
    ORDERS[clean_order["invoice_id"]] = clean_order
    ORDERS[clean_order["reference"]] = clean_order

    conn = get_db_conn()
    if not conn:
        return
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO orders (
                        invoice_id, reference, plan_id, phone, status, message,
                        mpesa_receipt, host, port, username, password, expires_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (invoice_id) DO UPDATE SET
                        status = EXCLUDED.status,
                        message = COALESCE(EXCLUDED.message, orders.message),
                        mpesa_receipt = COALESCE(EXCLUDED.mpesa_receipt, orders.mpesa_receipt),
                        expires_at = COALESCE(EXCLUDED.expires_at, orders.expires_at)
                    """,
                    (
                        clean_order["invoice_id"],
                        clean_order["reference"],
                        clean_order["plan_id"],
                        clean_order["phone"],
                        clean_order["status"],
                        clean_order.get("message"),
                        clean_order.get("mpesa_receipt"),
                        clean_order["host"],
                        int(clean_order["port"]),
                        clean_order["username"],
                        clean_order["password"],
                        clean_order.get("expires_at"),
                    ),
                )
    finally:
        conn.close()


def load_order(invoice_id: str) -> Optional[Dict[str, Any]]:
    if invoice_id in ORDERS:
        return serialize_record(ORDERS[invoice_id])

    conn = get_db_conn()
    if not conn:
        return None
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM orders WHERE invoice_id = %s OR reference = %s LIMIT 1",
                (invoice_id, invoice_id),
            )
            row = cur.fetchone()
            if not row:
                return None
            order = serialize_record(dict(row))
            ORDERS[order["invoice_id"]] = order
            ORDERS[order["reference"]] = order
            return order
    finally:
        conn.close()


def activate_order_expiry(order: Dict[str, Any]) -> None:
    plan = PLANS.get(order.get("plan_id", ""), {})
    duration_sec = int(plan.get("duration_sec", 3600))
    now = datetime.now(timezone.utc)
    expires_dt = now + timedelta(seconds=duration_sec)
    order["expires_at"] = expires_dt.isoformat()
    order["session_token"] = issue_session_token(order["phone"], order["plan_id"])

    conn = get_db_conn()
    if not conn:
        return
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO users (
                        identifier, phone, password_hash,
                        proxy_host, proxy_port, proxy_username, proxy_password, expires_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (identifier) DO UPDATE SET
                        phone = COALESCE(users.phone, EXCLUDED.phone),
                        proxy_host = EXCLUDED.proxy_host,
                        proxy_port = EXCLUDED.proxy_port,
                        proxy_username = EXCLUDED.proxy_username,
                        proxy_password = EXCLUDED.proxy_password,
                        expires_at = GREATEST(COALESCE(users.expires_at, %s), %s) + (%s || ' seconds')::interval
                    RETURNING expires_at
                    """,
                    (
                        order["phone"],
                        order["phone"],
                        "proxy_managed",
                        order["host"],
                        int(order["port"]),
                        order["username"],
                        order["password"],
                        expires_dt,
                        now,
                        now,
                        duration_sec,
                    ),
                )
                updated = cur.fetchone()
                if updated and isinstance(updated.get("expires_at"), datetime):
                    order["expires_at"] = updated["expires_at"].astimezone(timezone.utc).isoformat()
    finally:
        conn.close()


def normalize_kenya_phone(raw_phone: str) -> str:
    digits = re.sub(r"\D", "", raw_phone or "")
    if digits.startswith("0") and len(digits) == 10:
        return "254" + digits[1:]
    if digits.startswith("254") and len(digits) == 12:
        return digits
    if len(digits) == 9 and digits[0] in ("7", "1"):
        return "254" + digits
    raise HTTPException(status_code=400, detail="Invalid Kenyan phone number format.")


def generate_proxy_creds(plan_id: str) -> Dict[str, Any]:
    port_raw = os.getenv("PROXY_PORT", "3128").strip()
    try:
        port_val = int(port_raw)
    except ValueError:
        port_val = 3128

    return {
        "host": os.getenv("PROXY_HOST", "proxy.raks.local").strip(),
        "port": port_val,
        "username": f"raks_{plan_id}_{secrets.token_hex(3)}",
        "password": secrets.token_urlsafe(10),
    }


def build_payhero_headers() -> Dict[str, str]:
    auth_header = (
        os.getenv("PAYHERO_BASIC_AUTH")
        or os.getenv("PAYHERO_AUTH")
        or os.getenv("PAYHERO_API_KEY")
        or ""
    ).strip()
    if auth_header and not auth_header.lower().startswith(("basic ", "bearer ")):
        auth_header = f"Basic {auth_header}"
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if auth_header:
        headers["Authorization"] = auth_header
    return headers


def extract_payhero_status(payload: Dict[str, Any]) -> str:
    nested = payload.get("response") if isinstance(payload.get("response"), dict) else {}
    raw_status = str(
        nested.get("Status")
        or payload.get("status")
        or payload.get("Status")
        or payload.get("state")
        or ""
    ).upper()

    result_code = nested.get("ResultCode") if "ResultCode" in nested else payload.get("ResultCode")

    if raw_status in ("SUCCESS", "COMPLETED", "PAID"):
        return "PAID"
    if raw_status == "QUEUED":
        return "PENDING"
    if result_code is not None and str(result_code) == "0":
        return "PAID"
    if raw_status in ("FAILED", "CANCELLED", "CANCELED", "REJECTED", "EXPIRED") or (
        result_code is not None and str(result_code) != "0"
    ):
        return "FAILED"
    return "PENDING"


def apply_payhero_update(payload: Dict[str, Any]) -> None:
    nested = payload.get("response") if isinstance(payload.get("response"), dict) else {}
    keys = [
        nested.get("ExternalReference"),
        nested.get("CheckoutRequestID"),
        nested.get("MerchantRequestID"),
        payload.get("external_reference"),
        payload.get("CheckoutRequestID"),
        payload.get("reference"),
        payload.get("invoice_id"),
    ]
    matched_order = None
    for key in keys:
        if key:
            matched_order = load_order(str(key))
            if matched_order:
                break

    if not matched_order:
        return

    new_status = extract_payhero_status(payload)
    prev_status = matched_order.get("status")
    matched_order["status"] = new_status

    receipt = nested.get("MpesaReceiptNumber") or payload.get("mpesa_receipt") or payload.get("receipt")
    if receipt:
        matched_order["mpesa_receipt"] = str(receipt)

    desc = nested.get("ResultDesc") or payload.get("ResultDesc") or payload.get("message")
    if desc:
        matched_order["message"] = str(desc)

    if new_status == "PAID" and prev_status != "PAID":
        activate_order_expiry(matched_order)

    save_order(matched_order)


@app.get("/", response_class=HTMLResponse)
async def home():
    return HTMLResponse(content=HTML_PAGE)


@app.get("/download/apk")
async def download_apk():
    return RedirectResponse(url=APK_DOWNLOAD_URL, status_code=302)


@app.post("/api/register")
async def register_user(
    phone: str = Form(...),
    email: str = Form(...),
    username: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(""),
):
    msisdn = normalize_kenya_phone(phone)
    clean_email = email.strip().lower()
    clean_user = username.strip()

    if "@" not in clean_email or "." not in clean_email:
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    if len(clean_user) < 3:
        raise HTTPException(status_code=400, detail="Username must be at least 3 characters.")
    if len(password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")
    if confirm_password and password != confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match.")

    conn = get_db_conn()
    if not conn:
        raise HTTPException(status_code=500, detail="Database is not configured on Render.")

    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO users (identifier, phone, email, username, password_hash)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (identifier) DO UPDATE SET
                        phone = EXCLUDED.phone,
                        email = EXCLUDED.email,
                        username = EXCLUDED.username,
                        password_hash = EXCLUDED.password_hash
                    RETURNING id, identifier, phone, email, username,
                              proxy_host, proxy_port, proxy_username, proxy_password, expires_at
                    """,
                    (msisdn, msisdn, clean_email, clean_user, hash_password(password)),
                )
                row = cur.fetchone()
                if not row:
                    raise HTTPException(status_code=500, detail="Failed to create account.")
                user_data = ensure_owner_proxy_access(dict(row))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Email or username is already registered.") from exc
    finally:
        conn.close()

    token = issue_session_token(msisdn, "account")
    return JSONResponse(content={"ok": True, "token": token, "user": user_data})


@app.post("/api/login")
async def login_user(
    login_id: str = Form(...),
    password: str = Form(...),
):
    raw_id = login_id.strip()
    if not raw_id or not password:
        raise HTTPException(status_code=400, detail="Enter your phone/email/username and password.")

    candidates = [raw_id, raw_id.lower()]
    try:
        candidates.append(normalize_kenya_phone(raw_id))
    except HTTPException:
        pass

    conn = get_db_conn()
    if not conn:
        raise HTTPException(status_code=500, detail="Database is not configured on Render.")

    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM users
                WHERE identifier = ANY(%s)
                   OR phone = ANY(%s)
                   OR LOWER(email) = ANY(%s)
                   OR LOWER(username) = ANY(%s)
                LIMIT 1
                """,
                (candidates, candidates, candidates, candidates),
            )
            user_row = cur.fetchone()
    finally:
        conn.close()

    if not user_row or not verify_password(password, user_row.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Invalid phone/email/username or password.")

    user_data = ensure_owner_proxy_access(dict(user_row))
    token = issue_session_token(user_data.get("phone") or user_data["identifier"], "account")
    return JSONResponse(content={"ok": True, "token": token, "user": user_data})


@app.get("/api/me")
async def get_current_user(authorization: str = Header(default="")):
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token.")
    token = authorization.split(" ", 1)[1].strip()
    try:
        decoded = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        sub = decoded.get("sub")
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired session token.") from exc

    conn = get_db_conn()
    if not conn:
        raise HTTPException(status_code=500, detail="Database is not configured.")
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE identifier = %s OR phone = %s LIMIT 1", (sub, sub))
            row = cur.fetchone()
    finally:
        conn.close()

    if not row:
        raise HTTPException(status_code=404, detail="User not found.")

    user_data = ensure_owner_proxy_access(dict(row))
    return JSONResponse(content={"ok": True, "user": user_data})


@app.post("/checkout")
async def checkout(request: Request, plan_id: str = Form(...), phone: str = Form(...)):
    plan = PLANS.get(plan_id)
    if not plan:
        raise HTTPException(status_code=400, detail="Unsupported plan selected.")

    msisdn = normalize_kenya_phone(phone)
    reference = f"RAKS-{int(time.time())}-{secrets.token_hex(3).upper()}"
    creds = generate_proxy_creds(plan_id)

    if is_owner_account(phone=msisdn):
        order = {
            "invoice_id": reference,
            "reference": reference,
            "plan_id": "owner_unlimited",
            "phone": msisdn,
            "status": "PAID",
            "mpesa_receipt": "OWNER-BYPASS",
            "expires_at": OWNER_EXPIRY.isoformat(),
            "session_token": issue_session_token(msisdn, "owner_unlimited"),
            **creds,
        }
        save_order(order)
        conn = get_db_conn()
        if conn:
            try:
                with conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            UPDATE users
                            SET proxy_host = %s, proxy_port = %s,
                                proxy_username = %s, proxy_password = %s,
                                expires_at = %s
                            WHERE phone = %s OR identifier = %s
                            """,
                            (
                                creds["host"],
                                int(creds["port"]),
                                creds["username"],
                                creds["password"],
                                OWNER_EXPIRY,
                                msisdn,
                                msisdn,
                            ),
                        )
            finally:
                conn.close()
        return JSONResponse(content=serialize_record(order))

    if plan["amount"] == 0:
        if has_claimed_trial(msisdn):
            raise HTTPException(
                status_code=400,
                detail="Free 72-hour welcome pass has already been claimed for this number.",
            )
        CLAIMED_TRIALS.add(msisdn)
        order = {
            "invoice_id": reference,
            "reference": reference,
            "plan_id": plan_id,
            "phone": msisdn,
            "status": "PAID",
            **creds,
        }
        activate_order_expiry(order)
        save_order(order)
        return JSONResponse(content=serialize_record(order))

    payhero_url = os.getenv("PAYHERO_API_URL", "https://backend.payhero.co.ke/api/v2/payments").strip()
    channel_id_raw = os.getenv("PAYHERO_CHANNEL_ID", "").strip()
    callback_url = os.getenv("PAYHERO_CALLBACK_URL", "").strip() or f"{str(request.base_url).rstrip('/')}/callback"

    if not channel_id_raw:
        raise HTTPException(status_code=500, detail="PAYHERO_CHANNEL_ID is not configured on Render.")

    channel_val: Any = int(channel_id_raw) if channel_id_raw.isdigit() else channel_id_raw

    payload: Dict[str, Any] = {
        "amount": plan["amount"],
        "phone_number": msisdn,
        "channel_id": channel_val,
        "provider": "m-pesa",
        "external_reference": reference,
        "callback_url": callback_url,
    }

    async with httpx.AsyncClient(timeout=25.0) as client:
        resp = await client.post(payhero_url, json=payload, headers=build_payhero_headers())

    try:
        upstream_data = resp.json()
    except ValueError:
        upstream_data = {"raw": resp.text}

    if resp.status_code >= 400:
        raise HTTPException(
            status_code=resp.status_code,
            detail=f"PayHero error: {upstream_data}",
        )

    checkout_id = str(
        upstream_data.get("CheckoutRequestID")
        or upstream_data.get("invoice_id")
        or upstream_data.get("reference")
        or reference
    )

    order = {
        "invoice_id": checkout_id,
        "reference": reference,
        "plan_id": plan_id,
        "phone": msisdn,
        "status": "PENDING",
        "message": upstream_data.get("ResponseDescription") or "STK push initiated",
        **creds,
    }
    save_order(order)
    return JSONResponse(content=serialize_record(order))


@app.post("/callback")
async def payhero_callback(request: Request):
    try:
        data = await request.json()
    except ValueError:
        data = {}
    if isinstance(data, dict):
        apply_payhero_update(data)
    return JSONResponse(content={"ok": True})


@app.get("/order/{invoice_id}")
async def get_order(invoice_id: str):
    order = load_order(invoice_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    if order.get("status") == "PENDING":
        status_url = os.getenv(
            "PAYHERO_STATUS_URL",
            "https://backend.payhero.co.ke/api/v2/transaction-status",
        ).strip()
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                check_resp = await client.get(
                    status_url,
                    params={"reference": order["reference"]},
                    headers=build_payhero_headers(),
                )
            if check_resp.status_code < 400:
                status_data = check_resp.json()
                if isinstance(status_data, dict):
                    apply_payhero_update(status_data)
                    order = load_order(invoice_id) or order
        except Exception:
            pass

    return JSONResponse(content=serialize_record(order))
