import hashlib
import hmac
import html
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from urllib.parse import quote

import httpx
import jwt
from fastapi import FastAPI, Form, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    psycopg2 = None
    RealDictCursor = None

app = FastAPI(title="RAKS Private Proxy Gateway")

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
JWT_SECRET = os.getenv("JWT_SECRET", "raks_secret_key_2026_998877")
SQUID_SYNC_SECRET = os.getenv("SQUID_SYNC_SECRET", "raks_sync_secret_2026_998877").strip()
SQUID_SYNC_PORT = int(os.getenv("SQUID_SYNC_PORT", "9000").strip() or "9000")
APK_DOWNLOAD_URL = os.getenv(
    "APK_DOWNLOAD_URL",
    "https://github.com/Night-vogue/raks-proxy-gateway/releases/latest/download/RAKS-Ghost-Proxy-v1.0.apk",
).strip()

OWNER_PHONES = {"254726226606"}
OWNER_EMAILS = {"johnstoneimbaro004@gmail.com", "johnsonraks@gmail.com"}
OWNER_USERNAMES = {"ghost._.kernel"}
OWNER_EXPIRY = datetime(2099, 12, 31, 23, 59, 59, tzinfo=timezone.utc)

ORDERS: Dict[str, Dict[str, Any]] = {}
CLAIMED_TRIALS: set[str] = set()

HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "content-encoding",
    "content-length",
}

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
    <title>RAKS VPN &amp; Proxy</title>
    <style>
        :root {
            --bg: #0b0f19;
            --card: #111827;
            --border: #1f2937;
            --text: #f3f4f6;
            --muted: #9ca3af;
            --blue: #2563eb;
            --green: #16a34a;
            --red: #dc2626;
        }
        * { box-sizing: border-box; }
        body {
            font-family: system-ui, -apple-system, sans-serif;
            background: var(--bg);
            color: var(--text);
            margin: 0;
            padding: 16px;
            display: flex;
            justify-content: center;
        }
        .app-shell {
            width: 100%;
            max-width: 520px;
            background: var(--card);
            border: 1px solid var(--border);
            border-radius: 14px;
            overflow: hidden;
            box-shadow: 0 12px 32px rgba(0,0,0,0.45);
        }
        .topbar {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 14px 16px;
            background: #0f172a;
            border-bottom: 1px solid var(--border);
        }
        .brand { font-weight: 800; font-size: 1.05rem; color: #60a5fa; letter-spacing: 0.3px; }
        .subbrand { font-size: 0.72rem; color: var(--muted); }
        .apk-hero-wrap {
            padding: 12px 16px;
            background: #0b1222;
            border-bottom: 1px solid var(--border);
        }
        .apk-hero-btn {
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            width: 100%;
            padding: 15px 16px;
            border-radius: 11px;
            background: linear-gradient(135deg, #1d4ed8, #0284c7);
            border: 1px solid #60a5fa;
            color: #ffffff;
            text-decoration: none;
            box-shadow: 0 8px 20px rgba(37, 99, 235, 0.35);
            transition: transform 0.12s ease, filter 0.12s ease;
        }
        .apk-hero-btn:hover {
            filter: brightness(1.08);
            transform: translateY(-1px);
        }
        .apk-hero-title {
            font-size: 1.04rem;
            font-weight: 800;
            letter-spacing: 0.2px;
        }
        .apk-hero-sub {
            font-size: 0.76rem;
            color: #dbeafe;
            margin-top: 3px;
            font-weight: 600;
        }
        .web-connected-banner {
            display: none;
            padding: 10px 16px;
            background: rgba(22, 163, 74, 0.16);
            border-bottom: 1px solid rgba(74, 222, 128, 0.45);
            color: #4ade80;
            font-size: 0.8rem;
            font-weight: 700;
            text-align: center;
        }
        .account-bar {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 8px;
            padding: 10px 16px;
            background: #0d1322;
            border-bottom: 1px solid var(--border);
            font-size: 0.82rem;
        }
        .nav-tabs {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            background: #0f172a;
            border-bottom: 1px solid var(--border);
        }
        .nav-tab {
            padding: 12px 4px;
            text-align: center;
            font-size: 0.82rem;
            font-weight: 700;
            color: var(--muted);
            background: transparent;
            border: none;
            border-bottom: 3px solid transparent;
            cursor: pointer;
        }
        .nav-tab.active {
            color: #60a5fa;
            border-bottom-color: #3b82f6;
            background: rgba(59,130,246,0.08);
        }
        .tab-pane { display: none; padding: 18px 16px; }
        .tab-pane.active { display: block; }
        .section-box {
            background: #0b0f19;
            border: 1px solid var(--border);
            border-radius: 10px;
            padding: 14px;
            margin-bottom: 14px;
        }
        label { display: block; margin: 10px 0 5px; font-size: 0.84rem; color: var(--muted); font-weight: 600; }
        select, input[type="text"], input[type="email"], input[type="password"] {
            width: 100%;
            padding: 11px 12px;
            border-radius: 8px;
            border: 1px solid #374151;
            background: #111827;
            color: #fff;
            font-size: 0.94rem;
        }
        .pw-wrap { position: relative; display: flex; align-items: center; }
        .pw-wrap input { padding-right: 42px; }
        .eye-btn {
            position: absolute; right: 8px; background: transparent; border: none;
            color: var(--muted); cursor: pointer; padding: 6px;
        }
        .btn {
            width: 100%;
            padding: 12px 14px;
            border: none;
            border-radius: 8px;
            font-weight: 700;
            font-size: 0.94rem;
            cursor: pointer;
            color: #fff;
            margin-top: 12px;
            display: inline-block;
            text-align: center;
            text-decoration: none;
        }
        .btn-blue { background: var(--blue); }
        .btn-green { background: var(--green); }
        .btn-red { background: var(--red); }
        .btn-dark { background: #1f2937; border: 1px solid #374151; color: #e5e7eb; }
        .btn-sm { width: auto; margin-top: 0; padding: 6px 10px; font-size: 0.78rem; }
        .btn:disabled { opacity: 0.6; cursor: not-allowed; }
        .auth-subtabs { display: flex; gap: 8px; margin-bottom: 12px; }
        .auth-subtab {
            flex: 1; padding: 9px; border-radius: 8px; border: 1px solid #374151;
            background: #1f2937; color: var(--muted); font-weight: 700; cursor: pointer;
        }
        .auth-subtab.active { background: var(--blue); color: #fff; border-color: #60a5fa; }
        .stat-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin: 10px 0; }
        .stat-card {
            background: #111827; border: 1px solid var(--border); border-radius: 8px;
            padding: 10px; text-align: center;
        }
        .stat-val { font-size: 1.05rem; font-weight: 800; color: #4ade80; }
        .stat-lbl { font-size: 0.74rem; color: var(--muted); margin-top: 2px; }
        canvas {
            width: 100%; height: 110px; background: #090d16;
            border: 1px solid var(--border); border-radius: 8px; display: block; margin-top: 8px;
        }
        .switch-row {
            display: flex; justify-content: space-between; align-items: center;
            padding: 8px 0; font-size: 0.9rem;
        }
        code { color: #79c0ff; font-weight: 700; word-break: break-all; }
        pre {
            background: #111827; border: 1px solid var(--border); padding: 10px;
            border-radius: 6px; overflow-x: auto; font-size: 0.76rem; color: #d1d5db;
        }
        .status-msg {
            margin-top: 12px; padding: 12px; border-radius: 8px;
            background: #0b0f19; border: 1px solid #374151; font-size: 0.86rem; line-height: 1.5;
        }
    </style>
</head>
<body>
<div class="app-shell">
    <div class="topbar">
        <div>
            <div class="brand">RAKS VPN &amp; Proxy</div>
            <div class="subbrand">JOHNSTONE RAKS.GHOST KERNEL • Global Gateway</div>
        </div>
    </div>

    <div class="apk-hero-wrap">
        <a href="/download/apk" class="apk-hero-btn">
            <span class="apk-hero-title">&#11015; DOWNLOAD ANDROID APP (APK)</span>
            <span class="apk-hero-sub">Full Device-Wide VPN Tunnel &bull; Tap to Install</span>
        </a>
    </div>

    <div id="webConnectedBanner" class="web-connected-banner"></div>

    <div class="account-bar">
        <span id="tvAccountHeader" style="color:#93c5fd;font-weight:600;">Not signed in</span>
        <div style="display:flex;gap:6px;">
            <button type="button" id="btnTopLogin" class="btn btn-blue btn-sm" onclick="openAuthModal('login')">Log In</button>
            <button type="button" id="btnTopSignup" class="btn btn-green btn-sm" onclick="openAuthModal('signup')">Sign Up</button>
            <button type="button" id="btnTopSync" class="btn btn-dark btn-sm" style="display:none;" onclick="syncFromServer(false)">Sync</button>
            <button type="button" id="btnTopLogout" class="btn btn-red btn-sm" style="display:none;" onclick="logoutUser()">Log Out</button>
        </div>
    </div>

    <div class="nav-tabs">
        <button type="button" class="nav-tab active" id="tabBtn0" onclick="switchTab(0)">Buy Proxy</button>
        <button type="button" class="nav-tab" id="tabBtn1" onclick="switchTab(1)">My Proxy</button>
        <button type="button" class="nav-tab" id="tabBtn2" onclick="switchTab(2)">Settings</button>
        <button type="button" class="nav-tab" id="tabBtn3" onclick="switchTab(3)">Help</button>
    </div>

    <!-- TAB 1: BUY PROXY -->
    <div class="tab-pane active" id="tab0">
        <div id="authGateBox" class="section-box">
            <div style="color:#60a5fa;font-weight:800;font-size:1.05rem;">Sign In Required</div>
            <p style="color:var(--muted);font-size:0.86rem;margin:8px 0 14px;">
                Log in or create an account with your Phone Number, Email, or Username to unlock global locations, auto-connect VPN, and plan activation.
            </p>
            <div class="auth-subtabs">
                <button type="button" class="auth-subtab active" id="subLoginBtn" onclick="switchAuthForm('login')">Log In</button>
                <button type="button" class="auth-subtab" id="subSignupBtn" onclick="switchAuthForm('signup')">Sign Up</button>
            </div>

            <form id="loginForm">
                <label>Phone Number, Email, or Username</label>
                <input type="text" id="login_id" placeholder="07..., email, or username" required />
                <label>Password</label>
                <div class="pw-wrap">
                    <input type="password" id="login_password" placeholder="Enter password" required />
                    <button type="button" class="eye-btn" onclick="togglePw('login_password')">👁</button>
                </div>
                <button type="submit" class="btn btn-blue" id="loginBtn">Log In &amp; Auto-Connect</button>
            </form>

            <form id="signupForm" style="display:none;">
                <label>Phone Number (07... or 01...)</label>
                <input type="text" id="reg_phone" placeholder="e.g. 0712345678" required />
                <label>Email Address</label>
                <input type="email" id="reg_email" placeholder="you@example.com" required />
                <label>Username</label>
                <input type="text" id="reg_username" placeholder="Choose a username" minlength="3" required />
                <label>Password</label>
                <div class="pw-wrap">
                    <input type="password" id="reg_password" placeholder="Min 6 characters" minlength="6" required />
                    <button type="button" class="eye-btn" onclick="togglePw('reg_password')">👁</button>
                </div>
                <label>Confirm Password</label>
                <div class="pw-wrap">
                    <input type="password" id="reg_confirm_password" placeholder="Re-enter password" minlength="6" required />
                    <button type="button" class="eye-btn" onclick="togglePw('reg_confirm_password')">👁</button>
                </div>
                <button type="submit" class="btn btn-green" id="regBtn">Create Account &amp; Auto-Connect</button>
            </form>
            <div id="authErrorBox" class="status-msg" style="display:none;color:#f87171;"></div>
        </div>

        <div id="buyFormCard" class="section-box" style="display:none;">
            <form id="payForm">
                <label>Select Pass Plan</label>
                <select id="plan_id" required>
                    <option value="trial72h">🎁 Free 72-Hour Welcome Pass — KES 0 (New User)</option>
                    <option value="24h">24-Hour Daily Pass — KES 30</option>
                    <option value="7d" selected>7-Day Weekly Pass — KES 200</option>
                    <option value="30d">30-Day Monthly Pass — KES 500</option>
                </select>

                <label>Select Global Server Location</label>
                <select id="spinnerLocationBuy"></select>

                <label>Mobile Money / Banking Number</label>
                <input type="text" id="phone" placeholder="e.g. 0712345678 or 2547..." required />

                <button type="submit" class="btn btn-green" id="btnPay">Activate &amp; Auto-Connect</button>
            </form>
            <div id="tvStatus" class="status-msg" style="display:none;"></div>
        </div>
    </div>

    <!-- TAB 2: MY PROXY, VPN & LIVE GRAPH -->
    <div class="tab-pane" id="tab1">
        <div class="section-box">
            <div style="display:flex;justify-content:space-between;align-items:center;">
                <span style="font-size:0.84rem;color:var(--muted);font-weight:700;">VPN / PROXY TUNNEL STATE</span>
                <span id="tvVpnState" style="font-weight:800;font-size:0.86rem;color:#f87171;">DISCONNECTED</span>
            </div>

            <label>Active Node Location (Instant Switch)</label>
            <select id="spinnerLocationActive"></select>

            <button type="button" id="btnToggleVpn" class="btn btn-green" onclick="toggleVpnConnection()">Connect VPN Now</button>

            <div id="webTunnelBox" style="display:none;margin-top:12px;padding-top:12px;border-top:1px solid var(--border);">
                <label style="margin-top:0;">Web Browser Proxy Tunnel (Browse via Active Node)</label>
                <div style="display:flex;gap:6px;">
                    <input type="text" id="tunnelUrlInput" value="https://api.ipify.org?format=json" placeholder="https://example.com" />
                    <button type="button" class="btn btn-blue btn-sm" onclick="openProxiedUrl()">Go</button>
                </div>
                <div style="font-size:0.76rem;color:var(--muted);margin-top:5px;">
                    Opens sites routed directly through your active proxy server on both phone &amp; laptop.
                </div>
            </div>
        </div>

        <div class="section-box">
            <div style="font-size:0.84rem;color:var(--muted);font-weight:700;">LIVE TRAFFIC &amp; DATA MONITOR</div>
            <div class="stat-grid">
                <div class="stat-card">
                    <div class="stat-val" id="tvLiveRate">0.0 KB/s</div>
                    <div class="stat-lbl">Current Throughput</div>
                </div>
                <div class="stat-card">
                    <div class="stat-val" id="tvDataUsed" style="color:#60a5fa;">0.00 MB</div>
                    <div class="stat-lbl">Session Usage</div>
                </div>
            </div>
            <canvas id="usageCanvas" width="460" height="110"></canvas>
        </div>

        <div class="section-box">
            <div style="font-size:0.84rem;color:var(--muted);font-weight:700;margin-bottom:6px;">ACTIVE PROXY CREDENTIALS</div>
            <div id="tvSavedCredentials" style="font-size:0.86rem;line-height:1.6;">No active pass yet. Sign in or activate a plan in Buy Proxy.</div>
            <button type="button" class="btn btn-dark" onclick="copyCredentials()">Copy Proxy Details</button>

            <div id="laptopScriptsBox" style="display:none;margin-top:12px;padding-top:12px;border-top:1px solid var(--border);">
                <div style="font-size:0.84rem;color:#60a5fa;font-weight:700;margin-bottom:6px;">Laptop / Desktop 1-Click Auto-Setup</div>
                <a id="pacDownloadLink" href="/proxy.pac" download="raks-proxy.pac" class="btn btn-blue" style="margin-top:0;">&#11015; Download Auto-Proxy Script (raks-proxy.pac)</a>
                <a id="winBatLink" href="/laptop-connect.bat" download="RAKS-Laptop-Connect.bat" class="btn btn-dark">&#11015; Download Windows 1-Click Connect (.BAT)</a>
                <pre id="curlPreview"></pre>
            </div>
        </div>
    </div>

    <!-- TAB 3: SETTINGS -->
    <div class="tab-pane" id="tab2">
        <div class="section-box">
            <label>Gateway Server URL</label>
            <input type="text" id="etServerUrl" />

            <div class="switch-row" style="margin-top:10px;">
                <span>Auto-Connect &amp; Switch to My Proxy on Login/Pay</span>
                <input type="checkbox" id="switchAutoSwitch" checked style="width:20px;height:20px;" />
            </div>

            <button type="button" class="btn btn-blue" onclick="saveSettings()">Save Settings</button>
            <button type="button" class="btn btn-dark" onclick="resetUsageCounter()">Reset Usage Counter</button>
        </div>
    </div>

    <!-- TAB 4: HELP -->
    <div class="tab-pane" id="tab3">
        <div class="section-box" style="font-size:0.86rem;line-height:1.6;color:#d1d5db;">
            <div style="font-weight:800;color:#60a5fa;font-size:0.98rem;margin-bottom:8px;">
                1. Phone &amp; Web Browser Quick Guide
            </div>
            <ol style="padding-left:18px;margin:0 0 10px;">
                <li><strong>Sign In or Create Account:</strong> Log in on the <strong>Buy Proxy</strong> tab using your phone number, email, or username.</li>
                <li><strong>Activate a Pass:</strong> Choose a pass (such as the Free 72-Hour Welcome Pass or M-Pesa pass) and select your preferred server location.</li>
                <li><strong>Browse via Web Tunnel (No Extra Setup):</strong> Open <strong>My Proxy</strong>, tap <strong>Connect VPN Now</strong>, type any website URL into the <em>Web Browser Proxy Tunnel</em> box, and tap <strong>Go</strong>.</li>
                <li><strong>Full Device Protection (Android App):</strong> Tap <strong>&#11015; DOWNLOAD ANDROID APP (APK)</strong> at the top of the page, install the app, sign in with the same account, and tap <strong>Connect</strong>.</li>
            </ol>
        </div>

        <div class="section-box" style="font-size:0.86rem;line-height:1.6;color:#d1d5db;">
            <div style="font-weight:800;color:#60a5fa;font-size:0.98rem;margin-bottom:8px;">
                2. Laptop / PC Setup &amp; Sign-In Steps
            </div>
            <ol style="padding-left:18px;margin:0 0 10px;">
                <li><strong>Copy Your Proxy Credentials:</strong> Open <strong>My Proxy</strong> and click <strong>Copy Proxy Details</strong> (keep your <strong>Username</strong> and <strong>Password</strong> ready).</li>
                <li><strong>Run One-Click Connector:</strong> Click <strong>Download Windows 1-Click Connect (.BAT)</strong> and run the file (click <em>More info &rarr; Run anyway</em> if Windows Defender prompts).</li>
                <li><strong>Sign In When Browser Prompts:</strong> When Chrome or Edge pops up a <em>Sign in</em> box for your proxy host/port, paste your <strong>Proxy Username</strong> and <strong>Proxy Password</strong> from <strong>My Proxy</strong> and click <strong>Sign in</strong>.</li>
                <li><strong>How to Turn Off PC Proxy Later:</strong> Open Windows <strong>Settings &rarr; Network &amp; internet &rarr; Proxy</strong>, click <strong>Edit</strong> next to <em>Use a proxy server</em>, toggle it <strong>Off</strong>, and click <strong>Save</strong>.</li>
            </ol>
        </div>

        <div class="section-box" style="font-size:0.86rem;line-height:1.7;color:#d1d5db;">
            <div style="font-weight:800;color:#4ade80;font-size:0.98rem;margin-bottom:6px;">
                3. Customer Support &amp; Direct Contact
            </div>
            <p style="margin:0 0 8px;color:var(--muted);">Need help with payments, activation, or custom setups? Reach out directly:</p>
            <div><strong>Phone / WhatsApp:</strong> <a href="https://wa.me/254726226606" target="_blank" rel="noopener noreferrer" style="color:#60a5fa;font-weight:700;">0726226606 (+254 726 226 606)</a></div>
            <div><strong>Instagram:</strong> <a href="https://instagram.com/ghost._.kernel" target="_blank" rel="noopener noreferrer" style="color:#60a5fa;font-weight:700;">@ghost._.kernel</a></div>
            <div><strong>Email:</strong> <a href="mailto:johnsonraks@gmail.com" style="color:#60a5fa;font-weight:700;">johnsonraks@gmail.com</a></div>
        </div>
    </div>
</div>

<script>
const GLOBAL_LOCATIONS = [
    "🇺🇸 USA - New York (Ultra-Fast Business Hub)",
    "🇺🇸 USA - Ashburn (Fastest Online Deals Node)",
    "🇬🇧 UK - London (High-Speed Finance & Commerce)",
    "🇩🇪 Germany - Frankfurt (EU Core Backbone)",
    "🇳🇱 Netherlands - Amsterdam (Low-Latency EU)",
    "🇸🇬 Singapore - Jurong (Asia Business Hub)",
    "🇦🇪 UAE - Dubai (Middle East Commerce)",
    "🇨🇦 Canada - Toronto (North America Fast)",
    "🇺🇸 USA - Los Angeles", "🇺🇸 USA - Chicago", "🇺🇸 USA - Dallas",
    "🇺🇸 USA - Miami", "🇺🇸 USA - Seattle", "🇺🇸 USA - Atlanta",
    "🇬🇧 UK - Manchester", "🇩🇪 Germany - Berlin", "🇫🇷 France - Paris",
    "🇳🇱 Netherlands - Rotterdam", "🇨🇭 Switzerland - Zurich", "🇸🇪 Sweden - Stockholm",
    "🇯🇵 Japan - Tokyo", "🇰🇷 South Korea - Seoul", "🇭🇰 Hong Kong - Central",
    "🇦🇺 Australia - Sydney", "🇮🇳 India - Mumbai", "🇿🇦 South Africa - Johannesburg",
    "🇳🇬 Nigeria - Lagos", "🇰🇪 Kenya - Nairobi", "🇰🇪 Kenya - Mombasa"
];

let state = {
    baseUrl: window.location.origin,
    token: localStorage.getItem("raks_token") || "",
    user: null,
    locationIndex: parseInt(localStorage.getItem("raks_loc_idx") || "0", 10) || 0,
    autoSwitch: localStorage.getItem("raks_auto_switch") !== "false",
    vpnConnected: false,
    bytesUsed: parseInt(localStorage.getItem("raks_bytes_used") || "0", 10) || 0,
    pendingBytes: 0,
    samples: new Array(30).fill(0)
};

function esc(v) {
    const d = document.createElement("div");
    d.textContent = v == null ? "" : String(v);
    return d.innerHTML;
}

function isOwner(u) {
    if (!u) return false;
    const ph = String(u.phone || "").replace(/\D/g, "");
    const em = String(u.email || "").toLowerCase();
    const un = String(u.username || "").toLowerCase();
    return ph === "254726226606" || em === "johnstoneimbaro004@gmail.com" || em === "johnsonraks@gmail.com" || un === "ghost._.kernel";
}

function togglePw(id) {
    const el = document.getElementById(id);
    el.type = el.type === "password" ? "text" : "password";
}

function switchTab(idx) {
    for (let i = 0; i < 4; i++) {
        document.getElementById("tab" + i).classList.toggle("active", i === idx);
        document.getElementById("tabBtn" + i).classList.toggle("active", i === idx);
    }
}

function switchAuthForm(mode) {
    document.getElementById("subLoginBtn").classList.toggle("active", mode === "login");
    document.getElementById("subSignupBtn").classList.toggle("active", mode === "signup");
    document.getElementById("loginForm").style.display = mode === "login" ? "block" : "none";
    document.getElementById("signupForm").style.display = mode === "signup" ? "block" : "none";
    document.getElementById("authErrorBox").style.display = "none";
}

function openAuthModal(mode) {
    switchTab(0);
    switchAuthForm(mode);
}

function initLocations() {
    const selBuy = document.getElementById("spinnerLocationBuy");
    const selAct = document.getElementById("spinnerLocationActive");
    selBuy.innerHTML = "";
    selAct.innerHTML = "";
    GLOBAL_LOCATIONS.forEach((loc, idx) => {
        selBuy.add(new Option(loc, idx));
        selAct.add(new Option(loc, idx));
    });
    if (state.locationIndex >= GLOBAL_LOCATIONS.length) state.locationIndex = 0;
    selBuy.value = state.locationIndex;
    selAct.value = state.locationIndex;

    selBuy.addEventListener("change", () => {
        state.locationIndex = parseInt(selBuy.value, 10);
        selAct.value = state.locationIndex;
        localStorage.setItem("raks_loc_idx", state.locationIndex);
        renderCredentialsBox();
    });
    selAct.addEventListener("change", () => {
        state.locationIndex = parseInt(selAct.value, 10);
        selBuy.value = state.locationIndex;
        localStorage.setItem("raks_loc_idx", state.locationIndex);
        renderCredentialsBox();
        if (state.vpnConnected) {
            updateVpnUi();
        }
    });
}

function updatePayButtonText() {
    const btn = document.getElementById("btnPay");
    const plan = document.getElementById("plan_id").value;
    if (isOwner(state.user)) {
        btn.textContent = "Activate Owner Unlimited Pass (Free)";
    } else if (plan === "trial72h") {
        btn.textContent = "Activate Free 72h Welcome Pass & Connect";
    } else {
        const prices = { "24h": 30, "7d": 200, "30d": 500 };
        btn.textContent = "Pay KES " + (prices[plan] || 30) + " & Auto-Connect";
    }
}

function renderCredentialsBox() {
    const u = state.user;
    const credBox = document.getElementById("tvSavedCredentials");
    const lapBox = document.getElementById("laptopScriptsBox");
    if (!u || !u.proxy_host || !u.proxy_username) {
        credBox.innerHTML = "No active pass yet. Sign in or activate a plan in <strong>Buy Proxy</strong>.";
        lapBox.style.display = "none";
        return;
    }
    const loc = GLOBAL_LOCATIONS[state.locationIndex] || GLOBAL_LOCATIONS[0];
    const badge = isOwner(u) ? "Owner Unlimited Pass (2099)" : "Active Proxy Pass";
    credBox.innerHTML =
        "Plan: <code>" + esc(badge) + "</code><br/>" +
        "Location: <code>" + esc(loc) + "</code><br/>" +
        "Host: <code>" + esc(u.proxy_host) + "</code><br/>" +
        "Port: <code>" + esc(u.proxy_port || 3128) + "</code><br/>" +
        "Username: <code>" + esc(u.proxy_username) + "</code><br/>" +
        "Password: <code>" + esc(u.proxy_password) + "</code>" +
        (u.expires_at ? "<br/>Expires (UTC): <code>" + esc(u.expires_at) + "</code>" : "");

    lapBox.style.display = "block";
    const h = encodeURIComponent(u.proxy_host);
    const p = encodeURIComponent(u.proxy_port || 3128);
    const usr = encodeURIComponent(u.proxy_username);
    const pwd = encodeURIComponent(u.proxy_password);
    document.getElementById("pacDownloadLink").href = "/proxy.pac?host=" + h + "&port=" + p;
    document.getElementById("winBatLink").href = "/laptop-connect.bat?host=" + h + "&port=" + p + "&user=" + usr + "&pass=" + pwd;
    document.getElementById("curlPreview").textContent =
        "curl -x http://" + u.proxy_username + ":" + u.proxy_password + "@" + u.proxy_host + ":" + (u.proxy_port || 3128) + " https://api.ipify.org";
}

function updateVpnUi() {
    const st = document.getElementById("tvVpnState");
    const btn = document.getElementById("btnToggleVpn");
    const tunnelBox = document.getElementById("webTunnelBox");
    const topBanner = document.getElementById("webConnectedBanner");
    const loc = GLOBAL_LOCATIONS[state.locationIndex] || GLOBAL_LOCATIONS[0];

    if (state.vpnConnected && state.user && state.user.proxy_host) {
        st.textContent = "CONNECTED (" + loc + ")";
        st.style.color = "#22c55e";
        btn.textContent = "Disconnect VPN";
        btn.className = "btn btn-red";
        tunnelBox.style.display = "block";
        topBanner.style.display = "block";
        topBanner.textContent = "● WEB PROXY CONNECTED (" + loc + ") — Use Web Tunnel or install APK for system VPN";
    } else {
        st.textContent = "DISCONNECTED";
        st.style.color = "#f87171";
        btn.textContent = "Connect VPN Now";
        btn.className = "btn btn-green";
        tunnelBox.style.display = "none";
        topBanner.style.display = "none";
        topBanner.textContent = "";
    }
}

function toggleVpnConnection() {
    if (!state.token || !state.user) {
        alert("Please log in or create an account first.");
        switchTab(0);
        return;
    }
    if (!state.user.proxy_host || !state.user.proxy_username) {
        alert("Activate a pass first in Buy Proxy.");
        switchTab(0);
        return;
    }
    state.vpnConnected = !state.vpnConnected;
    updateVpnUi();
}

async function openProxiedUrl() {
    if (!state.token) return;
    let target = document.getElementById("tunnelUrlInput").value.trim();
    if (!target.startsWith("http://") && !target.startsWith("https://")) {
        target = "https://" + target;
    }
    const loc = encodeURIComponent(GLOBAL_LOCATIONS[state.locationIndex] || GLOBAL_LOCATIONS[0]);
    const browseUrl = "/browse?url=" + encodeURIComponent(target) + "&token=" + encodeURIComponent(state.token) + "&location=" + loc;
    const win = window.open("", "_blank");
    try {
        const res = await fetch(browseUrl);
        const rawBytes = (await res.arrayBuffer()).byteLength;
        state.pendingBytes += Math.max(rawBytes, 256);
        state.bytesUsed += Math.max(rawBytes, 256);
        localStorage.setItem("raks_bytes_used", String(state.bytesUsed));
        if (win) {
            win.location.href = browseUrl;
        }
    } catch (e) {
        if (win) {
            win.location.href = browseUrl;
        }
    }
}

function applySession(token, userObj, autoConnectNow) {
    if (token) {
        state.token = token;
        localStorage.setItem("raks_token", token);
    }
    state.user = userObj;

    const label = userObj.username || userObj.phone || userObj.email || "Member";
    const ownerTag = isOwner(userObj) ? " [OWNER • UNLIMITED]" : "";
    document.getElementById("tvAccountHeader").textContent = "Signed in as " + label + ownerTag;
    document.getElementById("tvAccountHeader").style.color = "#4ade80";

    document.getElementById("btnTopLogin").style.display = "none";
    document.getElementById("btnTopSignup").style.display = "none";
    document.getElementById("btnTopSync").style.display = "inline-block";
    document.getElementById("btnTopLogout").style.display = "inline-block";

    document.getElementById("authGateBox").style.display = "none";
    document.getElementById("buyFormCard").style.display = "block";
    if (userObj.phone) document.getElementById("phone").value = userObj.phone;

    updatePayButtonText();
    renderCredentialsBox();

    if (userObj.proxy_host && userObj.proxy_username && (autoConnectNow || state.autoSwitch)) {
        state.vpnConnected = true;
        updateVpnUi();
        if (state.autoSwitch) {
            switchTab(1);
        }
    }
}

function logoutUser() {
    localStorage.removeItem("raks_token");
    state.token = "";
    state.user = null;
    state.vpnConnected = false;

    document.getElementById("tvAccountHeader").textContent = "Not signed in";
    document.getElementById("tvAccountHeader").style.color = "#93c5fd";
    document.getElementById("btnTopLogin").style.display = "inline-block";
    document.getElementById("btnTopSignup").style.display = "inline-block";
    document.getElementById("btnTopSync").style.display = "none";
    document.getElementById("btnTopLogout").style.display = "none";

    document.getElementById("authGateBox").style.display = "block";
    document.getElementById("buyFormCard").style.display = "none";
    updateVpnUi();
    renderCredentialsBox();
    switchTab(0);
}

async function syncFromServer(silent) {
    if (!state.token) return;
    try {
        const res = await fetch(state.baseUrl + "/api/me", {
            headers: { "Authorization": "Bearer " + state.token }
        });
        if (!res.ok) {
            if (res.status === 401) logoutUser();
            return;
        }
        const data = await res.json();
        if (data.user) {
            applySession(state.token, data.user, true);
            if (!silent) alert("Synced active proxy & settings!");
        }
    } catch (e) {}
}

function copyCredentials() {
    const txt = document.getElementById("tvSavedCredentials").innerText;
    navigator.clipboard?.writeText(txt);
    alert("Proxy credentials copied!");
}

function saveSettings() {
    const url = document.getElementById("etServerUrl").value.trim().replace(/\/+$/, "");
    if (url.startsWith("http")) {
        state.baseUrl = url;
        localStorage.setItem("raks_base_url", url);
    }
    state.autoSwitch = document.getElementById("switchAutoSwitch").checked;
    localStorage.setItem("raks_auto_switch", String(state.autoSwitch));
    alert("Settings saved!");
}

function resetUsageCounter() {
    state.bytesUsed = 0;
    state.pendingBytes = 0;
    state.samples = new Array(30).fill(0);
    localStorage.setItem("raks_bytes_used", "0");
    drawGraph();
    document.getElementById("tvDataUsed").textContent = "0.00 MB";
    document.getElementById("tvLiveRate").textContent = "0.0 KB/s";
}

function drawGraph() {
    const canvas = document.getElementById("usageCanvas");
    const ctx = canvas.getContext("2d");
    const w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    ctx.strokeStyle = "#1f2937";
    ctx.lineWidth = 1;
    for (let y = 25; y < h; y += 28) {
        ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
    }

    const maxVal = Math.max(10, ...state.samples);
    ctx.strokeStyle = "#22c55e";
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    state.samples.forEach((v, idx) => {
        const x = (idx / (state.samples.length - 1)) * w;
        const y = h - 8 - ((v / maxVal) * (h - 18));
        if (idx === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.stroke();
}

setInterval(() => {
    const kbps = state.vpnConnected ? +(state.pendingBytes / 1024).toFixed(1) : 0;
    state.pendingBytes = 0;
    state.samples.push(kbps);
    state.samples.shift();
    document.getElementById("tvLiveRate").textContent = kbps.toFixed(1) + " KB/s";
    document.getElementById("tvDataUsed").textContent = (state.bytesUsed / (1024 * 1024)).toFixed(2) + " MB";
    drawGraph();
}, 1000);

document.getElementById("plan_id").addEventListener("change", updatePayButtonText);

document.getElementById("loginForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errBox = document.getElementById("authErrorBox");
    const btn = document.getElementById("loginBtn");
    btn.disabled = true; btn.textContent = "Signing In...";
    errBox.style.display = "none";
    try {
        const body = new URLSearchParams();
        body.append("login_id", document.getElementById("login_id").value.trim());
        body.append("password", document.getElementById("login_password").value);
        const res = await fetch(state.baseUrl + "/api/login", { method: "POST", body });
        const data = await res.json();
        if (!res.ok) {
            errBox.textContent = data.detail || "Login failed";
            errBox.style.display = "block";
        } else {
            applySession(data.token, data.user, true);
        }
    } catch (err) {
        errBox.textContent = err.message;
        errBox.style.display = "block";
    } finally {
        btn.disabled = false; btn.textContent = "Log In & Auto-Connect";
    }
});

document.getElementById("signupForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errBox = document.getElementById("authErrorBox");
    const btn = document.getElementById("regBtn");
    const pw = document.getElementById("reg_password").value;
    const cpw = document.getElementById("reg_confirm_password").value;
    if (pw !== cpw) {
        errBox.textContent = "Passwords do not match.";
        errBox.style.display = "block";
        return;
    }
    btn.disabled = true; btn.textContent = "Creating Account...";
    errBox.style.display = "none";
    try {
        const body = new URLSearchParams();
        body.append("phone", document.getElementById("reg_phone").value.trim());
        body.append("email", document.getElementById("reg_email").value.trim());
        body.append("username", document.getElementById("reg_username").value.trim());
        body.append("password", pw);
        body.append("confirm_password", cpw);
        const res = await fetch(state.baseUrl + "/api/register", { method: "POST", body });
        const data = await res.json();
        if (!res.ok) {
            errBox.textContent = data.detail || "Registration failed";
            errBox.style.display = "block";
        } else {
            applySession(data.token, data.user, true);
        }
    } catch (err) {
        errBox.textContent = err.message;
        errBox.style.display = "block";
    } finally {
        btn.disabled = false; btn.textContent = "Create Account & Auto-Connect";
    }
});

document.getElementById("payForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const stBox = document.getElementById("tvStatus");
    const btn = document.getElementById("btnPay");
    const planId = document.getElementById("plan_id").value;
    const cleanPhone = document.getElementById("phone").value.replace(/\D/g, "");
    const selectedLoc = GLOBAL_LOCATIONS[state.locationIndex] || GLOBAL_LOCATIONS[0];

    btn.disabled = true; btn.textContent = "Activating...";
    stBox.style.display = "block"; stBox.textContent = "Provisioning proxy node...";

    try {
        const body = new URLSearchParams();
        body.append("plan_id", planId);
        body.append("phone", cleanPhone);
        body.append("location", selectedLoc);
        const res = await fetch(state.baseUrl + "/checkout", { method: "POST", body });
        const data = await res.json();
        if (!res.ok) {
            stBox.innerHTML = "<span style='color:#f87171;'>Error: " + esc(data.detail || "Failed") + "</span>";
            btn.disabled = false; updatePayButtonText();
            return;
        }
        if (data.status === "PAID") {
            state.user = Object.assign({}, state.user || {}, {
                proxy_host: data.host,
                proxy_port: data.port,
                proxy_username: data.username,
                proxy_password: data.password,
                expires_at: data.expires_at
            });
            stBox.innerHTML = "<span style='color:#4ade80;font-weight:700;'>Activated! Connecting VPN...</span>";
            btn.disabled = false; updatePayButtonText();
            applySession(state.token, state.user, true);
            return;
        }
        const invoiceId = data.invoice_id || data.reference;
        stBox.innerHTML = "Prompt sent (Ref: <code>" + esc(invoiceId) + "</code>). Enter PIN on phone...";
        let tries = 0;
        const timer = setInterval(async () => {
            tries += 1;
            const chk = await fetch(state.baseUrl + "/order/" + encodeURIComponent(invoiceId));
            const info = await chk.json();
            if (info.status === "PAID") {
                clearInterval(timer);
                state.user = Object.assign({}, state.user || {}, {
                    proxy_host: info.host,
                    proxy_port: info.port,
                    proxy_username: info.username,
                    proxy_password: info.password,
                    expires_at: info.expires_at
                });
                stBox.innerHTML = "<span style='color:#4ade80;font-weight:700;'>Payment Confirmed!</span>";
                btn.disabled = false; updatePayButtonText();
                applySession(state.token, state.user, true);
            } else if (info.status === "FAILED") {
                clearInterval(timer);
                stBox.innerHTML = "<span style='color:#f87171;'>Payment failed: " + esc(info.message || "Cancelled or declined") + "</span>";
                btn.disabled = false; updatePayButtonText();
            } else if (tries >= 40) {
                clearInterval(timer);
                stBox.textContent = "Confirmation timed out.";
                btn.disabled = false; updatePayButtonText();
            }
        }, 3000);
    } catch (err) {
        stBox.textContent = err.message;
        btn.disabled = false; updatePayButtonText();
    }
});

// Boot
state.baseUrl = localStorage.getItem("raks_base_url") || window.location.origin;
document.getElementById("etServerUrl").value = state.baseUrl;
document.getElementById("switchAutoSwitch").checked = state.autoSwitch;
initLocations();
drawGraph();
if (state.token) {
    syncFromServer(true);
}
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


def sync_user_to_squid(host: str, username: str, password: str) -> bool:
    if not host or not username or not password:
        return False
    payload = json.dumps({"username": username, "password": password}).encode("utf-8")
    sig = hmac.new(SQUID_SYNC_SECRET.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    url = f"http://{host}:{SQUID_SYNC_PORT}/sync-user"
    try:
        with httpx.Client(timeout=6.0) as client:
            resp = client.post(
                url,
                content=payload,
                headers={"Content-Type": "application/json", "X-Raks-Sig": sig},
            )
            return resp.status_code == 200
    except Exception:
        return False


def generate_proxy_creds(plan_id: str, sync_now: bool = True) -> Dict[str, Any]:
    port_raw = os.getenv("PROXY_PORT", "3128").strip()
    try:
        port_val = int(port_raw)
    except ValueError:
        port_val = 3128

    creds = {
        "host": os.getenv("PROXY_HOST", "13.48.59.154").strip(),
        "port": port_val,
        "username": f"raks_{plan_id}_{secrets.token_hex(3)}",
        "password": secrets.token_urlsafe(10),
    }
    if sync_now:
        sync_user_to_squid(creds["host"], creds["username"], creds["password"])
    return creds


def ensure_owner_proxy_access(user_row: Dict[str, Any]) -> Dict[str, Any]:
    user_data = serialize_record(dict(user_row))
    user_data.pop("password_hash", None)

    if not is_owner_account(
        phone=user_data.get("phone") or user_data.get("identifier"),
        email=user_data.get("email"),
        username=user_data.get("username"),
    ):
        return user_data

    if user_data.get("proxy_host") and user_data.get("proxy_username") and user_data.get("proxy_password"):
        sync_user_to_squid(
            user_data["proxy_host"],
            user_data["proxy_username"],
            user_data["proxy_password"],
        )
        return user_data

    creds = generate_proxy_creds("owner", sync_now=True)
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
    else:
        user_data.update(
            {
                "proxy_host": creds["host"],
                "proxy_port": creds["port"],
                "proxy_username": creds["username"],
                "proxy_password": creds["password"],
                "expires_at": OWNER_EXPIRY.isoformat(),
            }
        )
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

    sync_user_to_squid(order["host"], order["username"], order["password"])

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


@app.get("/proxy.pac", response_class=PlainTextResponse)
async def proxy_pac(
    host: str = Query(default="13.48.59.154"),
    port: int = Query(default=3128),
):
    safe_host = re.sub(r"[^A-Za-z0-9.\-]", "", host) or "13.48.59.154"
    safe_port = int(port) if 1 <= int(port) <= 65535 else 3128
    pac_script = (
        "function FindProxyForURL(url, host) {\n"
        f'  return "PROXY {safe_host}:{safe_port}; DIRECT";\n'
        "}\n"
    )
    return PlainTextResponse(
        content=pac_script,
        media_type="application/x-ns-proxy-autoconfig",
        headers={"Content-Disposition": 'attachment; filename="raks-proxy.pac"'},
    )


@app.get("/laptop-connect.bat", response_class=PlainTextResponse)
async def laptop_connect_bat(
    host: str = Query(default="13.48.59.154"),
    port: int = Query(default=3128),
    user: str = Query(default=""),
    pass_word: str = Query(default="", alias="pass"),
):
    safe_host = re.sub(r"[^A-Za-z0-9.\-]", "", host) or "13.48.59.154"
    safe_port = int(port) if 1 <= int(port) <= 65535 else 3128
    safe_user = re.sub(r"[\r\n\"&|<>^]", "", user)
    safe_pass = re.sub(r"[\r\n\"&|<>^]", "", pass_word)
    bat = (
        "@echo off\r\n"
        "title RAKS VPN & Proxy - Laptop Auto-Connector\r\n"
        f'reg add "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings" /v ProxyEnable /t REG_DWORD /d 1 /f\r\n'
        f'reg add "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings" /v ProxyServer /t REG_SZ /d "{safe_host}:{safe_port}" /f\r\n'
        f"netsh winhttp set proxy {safe_host}:{safe_port}\r\n"
        "echo.\r\n"
        f"echo RAKS Proxy Connected -> {safe_host}:{safe_port}\r\n"
        f"echo Proxy Username: {safe_user}\r\n"
        f"echo Proxy Password: {safe_pass}\r\n"
        "echo When prompted by your browser, enter the username and password above.\r\n"
        "pause\r\n"
    )
    return PlainTextResponse(
        content=bat,
        headers={"Content-Disposition": 'attachment; filename="RAKS-Laptop-Connect.bat"'},
    )


@app.get("/browse")
async def web_proxy_browse(
    url: str = Query(...),
    token: str = Query(...),
    location: str = Query(default=""),
):
    try:
        decoded = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        sub = decoded.get("sub")
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired session token.") from exc

    if not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="URL must start with http:// or https://")

    proxy_url = None
    conn = get_db_conn()
    if conn:
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM users WHERE identifier = %s OR phone = %s LIMIT 1", (sub, sub))
                row = cur.fetchone()
                if row and row.get("proxy_host") and row.get("proxy_username") and row.get("proxy_password"):
                    exp = row.get("expires_at")
                    if isinstance(exp, datetime) and exp < datetime.now(timezone.utc):
                        raise HTTPException(status_code=403, detail="Your proxy pass has expired. Renew in Buy Proxy.")
                    sync_user_to_squid(row["proxy_host"], row["proxy_username"], row["proxy_password"])
                    proxy_url = (
                        f"http://{quote(row['proxy_username'])}:{quote(row['proxy_password'])}"
                        f"@{row['proxy_host']}:{row.get('proxy_port') or 3128}"
                    )
        finally:
            conn.close()

    if not proxy_url:
        raise HTTPException(status_code=403, detail="No active proxy credentials found for this account.")

    try:
        async with httpx.AsyncClient(proxy=proxy_url, timeout=20.0, follow_redirects=True) as client:
            upstream = await client.get(url, headers={"User-Agent": "Mozilla/5.0 RAKS-Gateway/1.0"})
        ctype = upstream.headers.get("content-type", "text/html; charset=utf-8")
        safe_headers = {
            k: v
            for k, v in upstream.headers.items()
            if k.lower() not in HOP_BY_HOP_HEADERS and k.lower() != "content-type"
        }
        if location:
            safe_headers["X-Raks-Location"] = quote(location[:120], safe=" -_()")
        return Response(
            content=upstream.content,
            status_code=upstream.status_code,
            media_type=ctype,
            headers=safe_headers,
        )
    except Exception as exc:
        return HTMLResponse(
            content=(
                "<h3>Proxy Tunnel Connection Error</h3>"
                f"<p>Could not reach <code>{html.escape(url)}</code> via proxy: {html.escape(str(exc))}</p>"
            ),
            status_code=502,
        )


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
    if len(clean_user) < 3 or not re.match(r"^[A-Za-z0-9_.-]+$", clean_user):
        raise HTTPException(
            status_code=400,
            detail="Username must be at least 3 characters (letters, numbers, ., _, -).",
        )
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
                    SELECT id, phone, email, username FROM users
                    WHERE LOWER(email) = %s OR LOWER(username) = %s
                    """,
                    (clean_email, clean_user.lower()),
                )
                for conflict in cur.fetchall():
                    if conflict.get("phone") != msisdn:
                        if (conflict.get("email") or "").lower() == clean_email:
                            raise HTTPException(status_code=400, detail="Email is already registered to another account.")
                        if (conflict.get("username") or "").lower() == clean_user.lower():
                            raise HTTPException(status_code=400, detail="Username is already taken.")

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
        raise HTTPException(status_code=400, detail=f"Registration error: {exc}") from exc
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
async def checkout(
    request: Request,
    plan_id: str = Form(...),
    phone: str = Form(...),
    location: str = Form(default=""),
):
    plan = PLANS.get(plan_id)
    if not plan:
        raise HTTPException(status_code=400, detail="Unsupported plan selected.")

    msisdn = normalize_kenya_phone(phone)
    reference = f"RAKS-{int(time.time())}-{secrets.token_hex(3).upper()}"

    if is_owner_account(phone=msisdn):
        existing_creds: Optional[Dict[str, Any]] = None
        conn = get_db_conn()
        if conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT * FROM users WHERE phone = %s OR identifier = %s LIMIT 1",
                        (msisdn, msisdn),
                    )
                    row = cur.fetchone()
                    if row and row.get("proxy_host") and row.get("proxy_username") and row.get("proxy_password"):
                        existing_creds = {
                            "host": row["proxy_host"],
                            "port": int(row.get("proxy_port") or 3128),
                            "username": row["proxy_username"],
                            "password": row["proxy_password"],
                        }
                        sync_user_to_squid(
                            existing_creds["host"],
                            existing_creds["username"],
                            existing_creds["password"],
                        )
            finally:
                conn.close()

        creds = existing_creds or generate_proxy_creds("owner", sync_now=True)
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

    creds = generate_proxy_creds(plan_id, sync_now=(plan["amount"] == 0))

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
