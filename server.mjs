import http from "node:http";

const PORT = Number(process.env.PORT || 3000);

const HTML = `<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Ondine</title>
    <meta
      name="description"
      content="Apple Liquid Glass spatial music streaming interface with interactive water-wave ripples, designed for Telegram Mini App integration."
    />
    <meta property="og:title" content="Ondine" />
    <meta
      property="og:description"
      content="Apple Liquid Glass spatial music streaming interface with interactive water-wave ripples, designed for Telegram Mini App integration."
    />
    <style>
      :root {
        color-scheme: dark;
        --bg: #070b14;
        --card: rgba(17, 25, 40, 0.78);
        --border: rgba(255, 255, 255, 0.12);
        --text: #f3f6fc;
        --muted: #9aa7bd;
        --accent: #38bdf8;
        --green: #34d399;
      }
      * { box-sizing: border-box; }
      body {
        margin: 0;
        min-height: 100vh;
        font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
        background: radial-gradient(circle at top, #12203b 0%, var(--bg) 58%);
        color: var(--text);
        display: grid;
        place-items: center;
        padding: 24px;
      }
      main {
        width: 100%;
        max-width: 680px;
        background: var(--card);
        border: 1px solid var(--border);
        border-radius: 20px;
        padding: 28px;
        backdrop-filter: blur(18px);
        box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45);
      }
      h1 {
        margin: 0 0 8px;
        font-size: 1.5rem;
        letter-spacing: -0.02em;
      }
      p {
        margin: 0 0 18px;
        color: var(--muted);
        line-height: 1.55;
      }
      .grid {
        display: grid;
        gap: 12px;
        margin-top: 16px;
      }
      .item {
        background: rgba(255, 255, 255, 0.04);
        border: 1px solid var(--border);
        border-radius: 12px;
        padding: 12px 14px;
      }
      .label {
        font-size: 0.78rem;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: var(--accent);
        margin-bottom: 6px;
        font-weight: 600;
      }
      code {
        display: block;
        font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
        font-size: 0.85rem;
        color: var(--green);
        word-break: break-word;
      }
    </style>
  </head>
  <body>
    <main>
      <h1>LakshmanMusic Telegram Bot</h1>
      <p>
        This repository runs a standalone Python Telegram Voice Chat music bot inside
        <strong>/telegram-bot</strong>. Manage it directly from Telegram or your Ubuntu EC2 server.
      </p>
      <div class="grid">
        <div class="item">
          <div class="label">In Telegram (Owner / Sudo)</div>
          <code>/update &nbsp;·&nbsp; /restart &nbsp;·&nbsp; /autoend 2m &nbsp;·&nbsp; /admin</code>
        </div>
        <div class="item">
          <div class="label">Check Live Logs (EC2)</div>
          <code>journalctl -u lakshman-bot -f</code>
        </div>
        <div class="item">
          <div class="label">Restart Service (EC2)</div>
          <code>sudo systemctl restart lakshman-bot</code>
        </div>
      </div>
    </main>
  </body>
</html>
`;

const server = http.createServer((req, res) => {
  const url = (req.url || "/").split("?")[0];
  if (url === "/health") {
    res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
    res.end(JSON.stringify({ ok: true }));
    return;
  }
  res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
  res.end(HTML);
});

server.listen(PORT, "0.0.0.0", () => {
  console.log(`Server listening on http://0.0.0.0:${PORT}`);
});
