<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>RAKS Private Proxy Gateway</title>
    <style>
        body { font-family: system-ui, sans-serif; background: #0d1117; color: #e6edf3; display: flex; justify-content: center; padding: 40px 16px; }
        .card { background: #161b22; border: 1px solid #30363d; border-radius: 12px; max-width: 420px; width: 100%; padding: 28px; }
        h1 { font-size: 1.4rem; margin-top: 0; color: #58a6ff; }
        label { display: block; margin: 14px 0 6px; font-size: 0.9rem; color: #8b949e; }
        select, input { width: 100%; padding: 12px; border-radius: 8px; border: 1px solid #30363d; background: #0d1117; color: #fff; box-sizing: border-box; font-size: 1rem; }
        button { width: 100%; margin-top: 20px; padding: 14px; border: none; border-radius: 8px; background: #238636; color: #fff; font-weight: 700; font-size: 1rem; cursor: pointer; }
        button:hover:not(:disabled) { background: #2ea043; }
        button:disabled { opacity: 0.65; cursor: not-allowed; }
        .box { margin-top: 20px; padding: 14px; background: #0d1117; border: 1px solid #30363d; border-radius: 8px; font-size: 0.9rem; display: none; line-height: 1.6; }
        code { color: #79c0ff; font-weight: bold; }
    </style>
</head>
<body>
    <div class="card">
        <h1>RAKS VPN &amp; Proxy</h1>
        <p style="color:#8b949e;font-size:0.9rem;">Instant dedicated proxy credentials delivered via Mobile Money prompt.</p>
        <form id="payForm">
            <label>Select Plan</label>
            <select id="plan_id" required>
                <option value="trial72h">Free 72-Hour Welcome Pass &mdash; KES 0</option>
                <option value="24h">24-Hour Daily Pass &mdash; KES 30</option>
                <option value="7d" selected>7-Day Weekly Pass &mdash; KES 200</option>
                <option value="30d">30-Day Monthly Pass &mdash; KES 500</option>
            </select>
            <label>Mobile Money Number (07... or 01...)</label>
            <input type="text" id="phone" placeholder="e.g. 0700000000" required />
            <button type="submit" id="btn">Activate / Pay</button>
        </form>
        <div class="box" id="statusBox"></div>
    </div>

    <script>
        const form = document.getElementById("payForm");
        const box = document.getElementById("statusBox");
        const btn = document.getElementById("btn");
        let activePoll = null;

        function esc(val) {
            const el = document.createElement("div");
            el.textContent = val == null ? "" : String(val);
            return el.innerHTML;
        }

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
            box.innerHTML =
                "<div style='color:#3fb950;font-weight:bold;margin-bottom:8px;'>" + esc(title) + "</div>" +
                "Host: <code>" + esc(info.host) + "</code><br/>" +
                "Port: <code>" + esc(info.port) + "</code><br/>" +
                "Username: <code>" + esc(info.username) + "</code><br/>" +
                "Password: <code>" + esc(info.password) + "</code>";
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
</html>
