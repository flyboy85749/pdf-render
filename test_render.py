#!/usr/bin/env python3
"""
Local test renderer for the audit PDF.

Uses pybars3 (Handlebars in Python) to render the SAME .hbs templates
that production server.js will use, then renders to PDF via Playwright.

This validates the templates work and produces a real PDF we can review.
"""

from pybars import Compiler
from pathlib import Path
from playwright.sync_api import sync_playwright
import json
import datetime

ROOT = Path(__file__).parent
TEMPLATES_DIR = ROOT / 'templates'
PARTIALS_DIR = ROOT / 'partials'

# ----- Mock LLM output -----
MOCK = {
    'audit_id': 'test-audit-001',
    'business_name': 'Desert Bloom Family Dental',
    'first_name': 'Maria',
    'website_url': 'https://desertbloomdental.com',
    'primary_concern': 'the site not generating new patient leads',
    'primary_concern_raw': "We're not getting leads/sales from it",

    'overall_health': 'Needs Attention',
    'exec_summary_intro': "You told me your biggest concern right now is the site not generating new patient leads, and I want to address that directly. You were right to be concerned, but the cause isn't what most people would guess.",
    'exec_summary_headline': "Your site loads quickly and looks professional — those aren't the problem. The reason it isn't bringing in new patients is that it's nearly invisible to Google for the searches your future patients are actually typing. Three small but specific gaps are doing most of the damage, and they're all fixable this week.",

    'whats_working': [
        "Mobile design is clean and loads fast (1.8s LCP)",
        "HTTPS is properly configured with a valid SSL certificate",
        "Your photography and visual brand feel warm and welcoming"
    ],
    'whats_needs_attention': [
        "Your homepage has no <h1> tag — Google can't tell what the page is about",
        "You don't appear on Google Maps for \"dentist near me\" in your area",
        "WordPress and 4 plugins are running outdated versions with known vulnerabilities"
    ],

    'performance': {
        'mobile_score': 87,
        'mobile_status': 'Good',
        'mobile_status_class': 'good',
        'desktop_score': 94,
        'desktop_status': 'Good',
        'desktop_status_class': 'good',
        'lcp': '1.8s',
        'lcp_status_class': 'good',
        'cls': '0.04',
        'cls_status_class': 'good',
        'page_weight': '2.1 MB',
        'weight_status_class': 'good',
        'plain_english': "Your site loads fast — faster than most local competitors I checked. This isn't where your problem lies. The numbers above all hit Google's targets, which means visitors aren't bouncing because of slow loads. That's good news; we don't need to spend time here.",
        'top_issues': [
            "Your hero image (header.jpg) is 380KB and could be compressed to ~80KB without visible quality loss",
            "Three Google Fonts are being loaded but only two are used — drops the third for an instant ~50ms speedup",
            "No browser caching headers set on static assets — repeat visitors are re-downloading everything"
        ]
    },

    'seo': {
        'title_status': 'Generic',
        'title_status_class': 'caution',
        'title_detail': '"Home — Desert Bloom" not specific',
        'meta_status': 'Missing',
        'meta_status_class': 'alert',
        'meta_detail': 'No description on homepage',
        'h1_status': 'Missing',
        'h1_status_class': 'alert',
        'h1_detail': 'Critical for ranking',
        'alt_text_pct': 23,
        'alt_text_status_class': 'caution',
        'alt_text_detail': '17 of 22 images missing alt',
        'mobile_friendly': 'Pass',
        'mobile_friendly_status_class': 'good',
        'gbp_status': 'Incomplete',
        'gbp_status_class': 'caution',
        'gbp_detail': 'No photos, missing hours',
        'plain_english': "This is your real problem. Google needs three things to rank you for searches like 'family dentist Tucson': a clear page title that names what you do and where, an H1 heading on your homepage that does the same, and a complete Google Business Profile so you appear on the local map. You're missing all three. Once you fix them, you should start showing up for relevant searches within 2-4 weeks.",
        'local_visibility': "When I searched 'family dentist Tucson' from a fresh browser session in your zip code, you didn't appear in the top 20 results, and you weren't in Google's local map pack at all. Three of your direct competitors appear in both."
    },

    'security': {
        'https_status': 'Valid',
        'https_status_class': 'good',
        'https_detail': 'Cert expires Dec 2026',
        'ssl_grade': 'A',
        'ssl_grade_status_class': 'good',
        'ssl_grade_detail': 'Modern config, no issues',
        'malware_status': 'Clean',
        'malware_status_class': 'good',
        'malware_detail': 'No active threats found',
        'outdated_status': 'WP 6.2',
        'outdated_status_class': 'caution',
        'outdated_detail': 'Latest is 6.7 — security advisory',
        'headers_count': '2 / 6',
        'headers_status_class': 'caution',
        'blacklist_status': 'Clean',
        'blacklist_status_class': 'good',
        'blacklist_detail': 'Not on any monitored list',
        'plain_english': "Your security baseline is solid: HTTPS works, no malware, you're not on any blacklists. The one issue worth your attention is that WordPress and four plugins are running older versions, one of which has a known security advisory published. This isn't urgent today, but it's the kind of thing that becomes a problem if left for six months. Easy to fix in 30 minutes."
    },

    'fix_1': {
        'title': "Add an H1 heading to your homepage",
        'preview': "the single biggest reason you're not showing up in local searches",
        'current_state': "Your homepage has no <h1> tag. The largest text is wrapped in a <div> styled like a heading — visually it looks right, but Google reads it as just a div.",
        'what_to_do': "Edit your homepage template (likely header.php or front-page.php) and change the hero text wrapper to <h1>. The text should be specific: \"Family Dentist in Tucson, Arizona\" — name your service AND your city.",
        'why_it_matters': "The H1 is the strongest single signal you give Google about a page's topic. With one that includes 'family dentist' and 'Tucson,' you're telling Google exactly what searches to rank you for.",
        'difficulty': "Easy",
        'impact': "High"
    },
    'fix_2': {
        'title': "Complete your Google Business Profile",
        'preview': "most of your competitors have done this; you haven't",
        'current_state': "Your GBP exists but is sparse: no photos, no hours visible, only 4 reviews (your top three competitors have 80+ each). Google heavily favors complete, active profiles for local searches.",
        'what_to_do': "Go to business.google.com and claim your profile. Add 8–10 photos: exterior, waiting room, your team, treatment rooms. Set accurate hours. Write a description naming your services and area. Then ask 5 patients to leave honest reviews.",
        'why_it_matters': "The local pack (the map with three businesses above search results) drives more traffic than the rest of search combined for queries like 'dentist near me.' A complete profile is the strongest factor in showing up there.",
        'difficulty': "Easy",
        'impact': "High"
    },
    'fix_3': {
        'title': "Update WordPress core and four plugins",
        'preview': "one has a publicly known security advisory",
        'current_state': "You're running WordPress 6.2 (current is 6.7). Four plugins are also outdated. Yoast SEO 19.x specifically has a documented XSS vulnerability that's been patched in newer releases.",
        'what_to_do': "From WordPress admin → Dashboard → Updates. Back up first via UpdraftPlus or your hosting backup tool. Then run all updates. Click through homepage and contact form afterward to confirm nothing broke.",
        'why_it_matters': "Most WordPress compromises happen through known vulnerabilities in outdated software, not zero-days. Keeping core and plugins current closes the door on the cheapest, most common attacks.",
        'difficulty': "Moderate",
        'impact': "Medium"
    },

    'closing_personal_note': "I want to be straight with you: the three fixes above are well within what a self-managed site owner can do, especially the first two. If WordPress updates make you nervous, that's the one piece I'd consider getting help with — either from me or from anyone you trust. The other two are just config changes; you've got this."
}

# ----- Handlebars helpers -----
def helper_today(this):
    return datetime.datetime.now().strftime('%B %-d, %Y')

def helper_eq(this, a, b):
    return a == b

def helper_health_class(this, h):
    return {'Good': 'good', 'Fair': 'fair', 'Needs Attention': 'caution', 'Critical': 'alert'}.get(h, 'caution')

def helper_health_dots(this, h):
    levels = {'Good': 1, 'Fair': 2, 'Needs Attention': 3, 'Critical': 4}
    color_map = {'Good': 'good', 'Fair': 'caution', 'Needs Attention': 'caution', 'Critical': 'alert'}
    filled = levels.get(h, 3)
    color = color_map.get(h, 'caution')
    return [{'filled': i <= filled, 'color': color} for i in [1, 2, 3, 4]]

def helper_difficulty_class(this, d):
    return {'Easy': 'easy', 'Moderate': 'moderate', 'Needs a developer': 'hard'}.get(d, 'moderate')

def helper_impact_class(this, i):
    return {'Low': 'low', 'Medium': 'medium', 'High': 'high'}.get(i, 'medium')


def main():
    compiler = Compiler()

    # Load partials
    partials = {}
    for f in PARTIALS_DIR.glob('*.hbs'):
        name = f.stem
        partials[name] = compiler.compile(f.read_text())
        print(f'Loaded partial: {name}')

    # Compile master
    master_src = (TEMPLATES_DIR / 'master.hbs').read_text()
    master = compiler.compile(master_src)

    helpers = {
        'today': helper_today,
        'eq': helper_eq,
        'healthClass': helper_health_class,
        'healthDots': helper_health_dots,
        'difficultyClass': helper_difficulty_class,
        'impactClass': helper_impact_class,
    }

    html = master(MOCK, helpers=helpers, partials=partials)

    out_html = Path('/tmp/test_audit.html')
    out_html.write_text(html)
    print(f'\nHTML written: {out_html} ({len(html)} bytes)')

    # Render to PDF + PNG
    print('\nLaunching Playwright...')
    today = datetime.datetime.now().strftime('%B %-d, %Y')
    business_name = MOCK['business_name']

    # Header/footer templates — Playwright renders these on every PDF page.
    # To hide on cover (page 1): the template includes pageNumber span. Chromium
    # supports CSS that uses the pageNumber value via :has() or content query.
    # Pragmatic alternative: header template includes empty/transparent content
    # when on page 1 by using a wrapper script-free approach.
    # Simplest reliable approach: use @page CSS in main doc to set first page
    # margin to 0 (so header renders into hidden space) — but that's tricky.
    #
    # Cleanest workable approach: use a CSS class on the header that's conditionally
    # shown only when pageNumber is NOT 1. Since pageNumber is just text, we use
    # a counter-based approach in CSS.

    header_html = f'''
    <style>
      #header {{
        width: 100%;
        font-size: 8pt;
        color: #94A3B8;
        font-family: 'Inter', sans-serif;
        letter-spacing: 0.5px;
        padding: 0 0.85in 6pt 0.85in;
        border-bottom: 0.5pt solid #E2E8F0;
        display: flex;
        justify-content: space-between;
        align-items: flex-end;
        box-sizing: border-box;
      }}
      /* Hide on first page only */
      #header.first-page {{ visibility: hidden; }}
    </style>
    <div id="header">
      <span style="font-weight:500;">WEBSITE AUDIT &nbsp;·&nbsp; {business_name}</span>
      <span style="font-variant-numeric: tabular-nums;">page <span class="pageNumber"></span> of <span class="totalPages"></span></span>
    </div>
    <script>
      // Mark first-page header invisible
      var pn = document.querySelector('.pageNumber');
      if (pn && pn.textContent === '1') {{
        document.getElementById('header').classList.add('first-page');
      }}
    </script>'''

    footer_html = f'''
    <style>
      #footer {{
        width: 100%;
        font-size: 8pt;
        color: #94A3B8;
        font-family: 'Inter', sans-serif;
        letter-spacing: 0.5px;
        padding: 6pt 0.85in 0 0.85in;
        border-top: 0.5pt solid #E2E8F0;
        display: flex;
        justify-content: space-between;
        align-items: center;
        box-sizing: border-box;
      }}
      #footer.first-page {{ visibility: hidden; }}
    </style>
    <div id="footer">
      <span>Christian Web Developer &nbsp;·&nbsp; christianwebdeveloper.com</span>
      <span>{today}</span>
    </div>
    <script>
      var pn = document.querySelector('.pageNumber');
      if (pn && pn.textContent === '1') {{
        document.getElementById('footer').classList.add('first-page');
      }}
    </script>'''

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={'width': 850, 'height': 1100}, device_scale_factor=2)
        page = ctx.new_page()
        page.goto(f'file://{out_html}')
        page.wait_for_load_state('networkidle')
        page.wait_for_timeout(2000)  # extra time for fonts

        page.pdf(
            path='/tmp/test_audit.pdf',
            format='Letter',
            print_background=True,
            display_header_footer=True,
            header_template=header_html,
            footer_template=footer_html,
            margin={'top': '0.65in', 'right': '0', 'bottom': '0.55in', 'left': '0'},
            prefer_css_page_size=False,
        )
        page.screenshot(path='/tmp/test_audit_full.png', full_page=True)
        browser.close()

    print('PDF written: /tmp/test_audit.pdf')
    print('Preview PNG: /tmp/test_audit_full.png')


if __name__ == '__main__':
    main()
