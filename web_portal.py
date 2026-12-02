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
            button:hover { background: #2ea043; }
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

            function esc(val) {
                const el = document.createElement("div");
                el.textContent = val == null ? "" : String(val);
                return el.innerHTML;
            }

            function renderCreds(title, info) {
                box.innerHTML =
                    "<div style='color:#3fb950;font-weight:bold;margin-bottom:8px;'>" + esc(title) + "</div>" +
                    "Host: <code>" + esc(info.host) + "</code><br/>" +
                    "Port: <code>" + esc(info.port) + "</code><br/>" +
                    "Username: <code>" + esc(info.username) + "</code><br/>" +
                    "Password: <code>" + esc(info.password) + "</code>";
            }

            form.addEventListener("submit", async function(e) {
                e.preventDefault();
                btn.disabled = true;
                btn.innerText = "Sending Prompt...";
                box.style.display = "block";
                box.textContent = "Contacting RAKS Gateway...";

                try {
                    const formData = new URLSearchParams();
                    formData.append("plan_id", document.getElementById("plan_id").value);
                    formData.append("phone", document.getElementById("phone").value.trim());

                    const res = await fetch("/checkout", { method: "POST", body: formData });
                    const text = await res.text();
                    let data = {};
                    try {
                        data = JSON.parse(text);
                    } catch (err) {
                        box.innerHTML = "<span style='color:#f85149;'>Error: " + esc(text.slice(0, 180)) + "</span>";
                        btn.disabled = false;
                        btn.innerText = "Activate / Pay";
                        return;
                    }

                    if (!res.ok) {
                        box.innerHTML = "<span style='color:#f85149;'>Error: " + esc(data.detail || "Failed") + "</span>";
                        btn.disabled = false;
                        btn.innerText = "Activate / Pay";
                        return;
                    }

                    if (data.status === "PAID") {
                        renderCreds("Activated!", data);
                        btn.innerText = "Active";
                        return;
                    }

                    const invoiceId = data.invoice_id;
                    box.innerHTML = "Prompt sent (Ref: <code>" + esc(invoiceId) + "</code>). Enter your PIN on your phone...";

                    const poll = setInterval(async function() {
                        try {
                            const check = await fetch("/order/" + encodeURIComponent(invoiceId));
                            const info = await check.json();
                            if (info.status === "PAID") {
                                clearInterval(poll);
                                renderCreds("Payment Confirmed!", info);
                                btn.innerText = "Paid";
                            }
                        } catch (pollErr) {}
                    }, 3000);
                } catch (netErr) {
                    box.innerHTML = "<span style='color:#f85149;'>Error: " + esc(netErr.message || "Network error") + "</span>";
                    btn.disabled = false;
                    btn.innerText = "Activate / Pay";
                }
            });
        </script>
    </body>
    </html>
