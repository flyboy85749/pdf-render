// PDF Renderer Service
// Listens for POST /render with JSON audit data, returns PDF binary.
// Used by n8n to convert Claude's structured report into a branded PDF.

const express = require('express');
const Handlebars = require('handlebars');
const puppeteer = require('puppeteer');
const fs = require('fs/promises');
const path = require('path');

const app = express();
app.use(express.json({ limit: '5mb' }));

const PORT = process.env.PORT || 4000;
const TEMPLATES_DIR = path.join(__dirname, 'templates');
const PARTIALS_DIR = path.join(__dirname, 'partials');
const OUTPUT_DIR = process.env.OUTPUT_DIR || '/data/audits';
const SHARED_SECRET = process.env.RENDERER_SHARED_SECRET || null;

// -------- Handlebars helpers --------
Handlebars.registerHelper('today', () => {
  return new Date().toLocaleDateString('en-US', {
    month: 'long', day: 'numeric', year: 'numeric'
  });
});
Handlebars.registerHelper('eq', (a, b) => a === b);
Handlebars.registerHelper('healthClass', (h) => {
  return ({'Good':'good','Fair':'fair','Needs Attention':'caution','Critical':'alert'})[h] || 'caution';
});
Handlebars.registerHelper('healthDots', (h) => {
  const levels = {'Good':1,'Fair':2,'Needs Attention':3,'Critical':4};
  const colorMap = {'Good':'good','Fair':'caution','Needs Attention':'caution','Critical':'alert'};
  const filled = levels[h] || 3;
  const color = colorMap[h] || 'caution';
  return [1,2,3,4].map(i => ({filled: i <= filled, color}));
});
Handlebars.registerHelper('difficultyClass', (d) => {
  return ({'Easy':'easy','Moderate':'moderate','Needs a developer':'hard'})[d] || 'moderate';
});
Handlebars.registerHelper('impactClass', (i) => {
  return ({'Low':'low','Medium':'medium','High':'high'})[i] || 'medium';
});

// -------- Template loading --------
let masterTemplate = null;
async function loadTemplates() {
  const partialFiles = await fs.readdir(PARTIALS_DIR);
  for (const file of partialFiles) {
    if (!file.endsWith('.hbs')) continue;
    const name = path.basename(file, '.hbs');
    const src = await fs.readFile(path.join(PARTIALS_DIR, file), 'utf-8');
    Handlebars.registerPartial(name, src);
  }
  const masterSrc = await fs.readFile(path.join(TEMPLATES_DIR, 'master.hbs'), 'utf-8');
  masterTemplate = Handlebars.compile(masterSrc);
}

// -------- Helper: build header/footer templates --------
function buildHeaderFooter(businessName) {
  const today = new Date().toLocaleDateString('en-US', {
    month: 'long', day: 'numeric', year: 'numeric'
  });
  const headerHtml = `<div style="width:100%; font-size:8pt; color:#94A3B8; font-family:'Inter',sans-serif; letter-spacing:0.5px; padding:0 0.85in 6pt 0.85in; border-bottom:0.5pt solid #E2E8F0; display:flex; justify-content:space-between; align-items:flex-end; box-sizing:border-box;">
    <span style="font-weight:500;">WEBSITE AUDIT &nbsp;·&nbsp; ${businessName}</span>
    <span style="font-variant-numeric: tabular-nums;">page <span class="pageNumber"></span> of <span class="totalPages"></span></span>
  </div>`;
  const footerHtml = `<div style="width:100%; font-size:8pt; color:#94A3B8; font-family:'Inter',sans-serif; letter-spacing:0.5px; padding:6pt 0.85in 0 0.85in; border-top:0.5pt solid #E2E8F0; display:flex; justify-content:space-between; align-items:center; box-sizing:border-box;">
    <span>Christian Web Developer &nbsp;·&nbsp; christianwebdeveloper.com</span>
    <span>${today}</span>
  </div>`;
  return { headerHtml, footerHtml };
}

// -------- /render endpoint --------
app.post('/render', async (req, res) => {
  if (SHARED_SECRET) {
    const got = req.headers['x-renderer-secret'];
    if (got !== SHARED_SECRET) {
      return res.status(401).json({error: 'Unauthorized'});
    }
  }
  const data = req.body;
  if (!data || !data.audit_id) {
    return res.status(400).json({error: 'Missing audit_id'});
  }
  let browser;
  try {
    const html = masterTemplate(data);
    const { headerHtml, footerHtml } = buildHeaderFooter(data.business_name || 'Audit');

    browser = await puppeteer.launch({
      headless: 'new',
      args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage', '--font-render-hinting=none']
    });
    const page = await browser.newPage();
    await page.setContent(html, {waitUntil: ['networkidle0', 'domcontentloaded']});
    await page.evaluateHandle('document.fonts.ready');

    await fs.mkdir(OUTPUT_DIR, {recursive: true});
    const safeId = data.audit_id.replace(/[^a-zA-Z0-9-]/g, '_');
    const outPath = path.join(OUTPUT_DIR, `${safeId}.pdf`);

    await page.pdf({
      path: outPath,
      format: 'Letter',
      printBackground: true,
      displayHeaderFooter: true,
      headerTemplate: headerHtml,
      footerTemplate: footerHtml,
      margin: {top: '0.65in', right: '0', bottom: '0.55in', left: '0'},
      preferCSSPageSize: false
    });
    await browser.close();
    browser = null;

    const stats = await fs.stat(outPath);
    res.json({success: true, pdf_path: outPath, bytes: stats.size, audit_id: data.audit_id});
  } catch (err) {
    console.error('Render error:', err);
    if (browser) { try { await browser.close(); } catch (e) {} }
    res.status(500).json({error: err.message || 'Render failed'});
  }
});

app.get('/health', (_req, res) => res.json({ok: true}));

app.get('/audits/:id', async (req, res) => {
  const safeId = req.params.id.replace(/[^a-zA-Z0-9-]/g, '_');
  const filePath = path.join(OUTPUT_DIR, `${safeId}.pdf`);
  try {
    await fs.access(filePath);
    res.sendFile(filePath);
  } catch {
    res.status(404).json({error: 'PDF not found'});
  }
});

(async () => {
  try {
    await loadTemplates();
    console.log('Templates loaded.');
    app.listen(PORT, '0.0.0.0', () => {
      console.log(`PDF renderer listening on port ${PORT}`);
    });
  } catch (err) {
    console.error('Failed to boot:', err);
    process.exit(1);
  }
})();
