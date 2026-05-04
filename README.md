# Audit PDF Renderer

A small Express + Puppeteer service that renders Christian Web Developer audit reports as branded PDFs.

n8n posts JSON audit data → service renders Handlebars templates → Puppeteer outputs PDF.

---

## Architecture

```
n8n workflow
   │ POST /render { audit_id, business_name, ... }
   ▼
PDF renderer (this container)
   │ Handlebars: data → HTML
   │ Puppeteer: HTML → PDF
   ▼
/data/audits/<audit_id>.pdf
```

---

## Files

```
pdf_renderer/
├── server.js              ← Express service
├── package.json           ← deps: express, handlebars, puppeteer
├── Dockerfile             ← builds the container
├── templates/
│   └── master.hbs         ← top-level template, includes all 7 page partials
└── partials/
    ├── css.hbs            ← all shared CSS (single source of truth)
    ├── cover.hbs          ← page 1: cover
    ├── exec_summary.hbs   ← page 2: executive summary
    ├── performance.hbs    ← page 3: performance metrics
    ├── seo.hbs            ← page 4: SEO & visibility
    ├── security.hbs       ← page 5: security & technical health
    ├── fixes.hbs          ← page 6: three priority fixes
    └── closing.hbs        ← page 7: closing + Bill Hall card
```

---

## Deploy on the VPS

### 1. Copy files to the VPS

```bash
# From your local machine, scp the renderer directory
scp -r pdf_renderer/ root@your-vps:/root/

# Or git clone if you've put it in a repo
ssh root@your-vps
cd /root && git clone <your-repo-url> pdf_renderer
```

### 2. Build the Docker image

```bash
cd /root/pdf_renderer
docker build -t audit-pdf-renderer:latest .
```

This downloads the Puppeteer base image (~600MB, includes Chromium) and installs the three Node deps. First build takes 2-3 minutes; subsequent builds are fast due to layer caching.

### 3. Run the container on the same Docker network as n8n

```bash
docker run -d \
  --name pdf-renderer \
  --network root_default \
  --restart unless-stopped \
  -v audit_pdfs:/data/audits \
  -e RENDERER_SHARED_SECRET='<generate-with-openssl-rand-base64-32>' \
  audit-pdf-renderer:latest
```

The `audit_pdfs` named volume persists rendered PDFs across container restarts. The shared secret prevents random callers from hitting the renderer (only n8n should know it).

**No port mapping** — the renderer is reachable from other containers via the Docker network as `pdf-renderer:4000`.

### 4. Verify

```bash
docker logs pdf-renderer
# Should see: "Templates loaded." and "PDF renderer listening on port 4000"

# From n8n container, verify connectivity
docker exec root-n8n-1 curl -s http://pdf-renderer:4000/health
# Should return: {"ok":true}
```

---

## API

### `POST /render`

Renders a PDF from audit data.

**Headers:**
- `Content-Type: application/json`
- `x-renderer-secret: <RENDERER_SHARED_SECRET>` (if configured)

**Body:** the structured report data — see `templates/exec_summary.hbs` for the field shape. Required: `audit_id`, `business_name`, `first_name`, `website_url`, `overall_health`, `whats_working[]`, `whats_needs_attention[]`, `fix_1`, `fix_2`, `fix_3`, plus the per-section data objects (`performance`, `seo`, `security`).

**Response:**
```json
{
  "success": true,
  "pdf_path": "/data/audits/abc123.pdf",
  "bytes": 271531,
  "audit_id": "abc123"
}
```

### `GET /audits/:id`

Streams the rendered PDF back to the caller. Used by n8n's audit-send workflow to attach the PDF to the email.

### `GET /health`

Returns `{"ok": true}` — for n8n connectivity checks.

---

## Testing locally before n8n integration

There's a `test_render.py` (Python) that uses the same templates with mock data. Useful for iterating on the design without touching n8n.

```bash
# On a machine with Python + Playwright installed:
cd pdf_renderer
python3 test_render.py
# Output: /tmp/test_audit.pdf
```

To test the running container directly:

```bash
# Inside the n8n container or any other container on root_default:
curl -X POST http://pdf-renderer:4000/render \
  -H "Content-Type: application/json" \
  -H "x-renderer-secret: YOUR_SECRET" \
  -d @sample_audit_data.json
```

---

## Troubleshooting

**Container fails to start with "Failed to launch the browser process"**
- Puppeteer's bundled Chromium needs `--no-sandbox` (already set in server.js)
- If on a constrained VPS, may also need `--disable-dev-shm-usage` (also set)
- Check `docker logs pdf-renderer` for the specific error

**Renders are blank or missing fonts**
- Container needs network access to fetch Google Fonts
- Verify with: `docker exec pdf-renderer curl -s https://fonts.googleapis.com -o /dev/null -w "%{http_code}\n"`
- Should return `200`

**Renders take 30+ seconds**
- Check VPS RAM — Puppeteer + Chromium needs ~300MB free
- If swap is enabled and being used, render time balloons
- Solution: bump VPS RAM or reduce concurrent renders

**PDFs save to /data/audits/ but n8n can't access them**
- The `audit_pdfs` volume is a Docker-managed volume — only the renderer container has direct filesystem access
- n8n should fetch PDFs via `GET /audits/:id` instead of trying to read from disk
- Or share the volume between renderer and n8n containers if you really need direct file access

---

## Performance characteristics

- Single render: ~3-5 seconds wall-clock on a modest VPS (2 CPU, 4GB RAM)
- Memory footprint: ~250MB idle, ~500MB during a render
- Output size: ~250-350KB per audit PDF
- Concurrent renders: don't run more than 2 in parallel on a small VPS

For your expected volume (handful of audits per week), this is wildly over-provisioned. Don't worry about scaling.
