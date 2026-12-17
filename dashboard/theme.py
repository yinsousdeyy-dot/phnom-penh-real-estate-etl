"""Clean business design system for Phnom Penh Rental Market Intelligence.

Deliberate Colour Theory:
  - Fixed Hue per property type across every view
  - Analogous Blue -> Blue-Green -> Emerald for furnishing tiers
  - High-saturation Royal Blue for focal central districts vs. contrast-safe Slate
  - Diverging Red (▲ above median) vs. Teal (▼ below median) with non-color symbols
All chart colours >= 3:1 contrast on white; all text >= 4.5:1.
"""

from __future__ import annotations

import html

import plotly.graph_objects as go
import streamlit as st

# ---------------------------------------------------------------------------
# Colour tokens (WCAG-verified)
# ---------------------------------------------------------------------------
PROPERTY_TYPE_COLORS = {
    "Condominium": "#1D4ED8",       # Royal blue
    "Borey/House": "#0F766E",       # Deep teal
    "Studio/Apartment": "#D97706",  # Warm amber
    "Student Room": "#16A34A",      # Emerald green
    "Shophouse": "#7C3AED",         # Violet
}

FURNISHING_COLORS = {               # Analogous: blue -> blue-green -> emerald
    "Unfurnished": "#3B82F6",
    "Semi-Furnished": "#0891B2",
    "Fully Furnished": "#059669",
}

AFFORDABILITY_COLORS = {            # Ordered: green -> blue -> red
    "Budget": "#16A34A",
    "Mid-Range": "#2563EB",
    "Luxury": "#DC2626",
}

PRIME_HUB_KHANS = {"Boeng Keng Kang", "Chamkar Mon", "Tuol Kouk", "Sen Sok", "Chroy Changvar"}
CADT_FOCAL_KHANS = {"Chroy Changvar", "Russey Keo", "Tuol Kouk", "Sen Sok"}

FOCAL_BLUE = "#1D4ED8"
MUTED_SLATE = "#64748B"
POSITIVE_ACCENT = "#DC2626"         # Above city median (▲)
NEGATIVE_ACCENT = "#0D9488"         # Below city median (▼)

TEXT_INK = "#0F172A"
TEXT_MUTED = "#475569"
NAVY = "#0B1F4B"

MIN_SAMPLE = 5


def contrast_ratio(fg_hex: str, bg_hex: str = "#FFFFFF") -> float:
    """Return WCAG 2.x contrast ratio between two #RRGGBB hex colours."""

    def _lin(channel: int) -> float:
        c = channel / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    def _lum(hex_color: str) -> float:
        h = hex_color.lstrip("#")
        r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
        return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)

    l1, l2 = _lum(fg_hex), _lum(bg_hex)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


# ---------------------------------------------------------------------------
# Minimal Executive CSS (zero blank lines inside <style> so Markdown never splits it)
# ---------------------------------------------------------------------------
_CSS = """<style>
:root {
  color-scheme: light;
  --pp-navy: #0B1F4B;
  --pp-blue: #1D4ED8;
  --pp-teal: #0D9488;
  --pp-amber: #D97706;
  --pp-red: #DC2626;
  --pp-ink: #0F172A;
  --pp-muted: #475569;
  --pp-bg: #F4F7FB;
  --pp-surface: #FFFFFF;
  --pp-line: #E2E8F0;
  --pp-radius: 14px;
  --pp-shadow: 0 1px 2px rgba(15,23,42,.05), 0 8px 20px -12px rgba(15,23,42,.18);
}
html, body, .stApp { font-family: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif; }
.stApp { background: var(--pp-bg); }
.block-container { max-width: 1360px; padding-top: 1rem; padding-bottom: 2.5rem; }
h1, h2, h3, h4 { letter-spacing: -0.015em; text-wrap: balance; color: var(--pp-ink); }
.pp-hero a, article.pp-listing-card a, .pp-chart-head a,
[data-testid="stMarkdownContainer"] article [data-testid="stHeaderActionElements"],
[data-testid="stMarkdownContainer"] header [data-testid="stHeaderActionElements"] { display: none !important; }
section[data-testid="stSidebar"] { background: #FFFFFF; border-inline-end: 1px solid var(--pp-line); }
section[data-testid="stSidebar"] .block-container { padding-top: 1.2rem; }
.pp-hero {
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 1rem;
  background: linear-gradient(135deg, #0B1F4B 0%, #1E3A8A 60%, #0F766E 100%);
  color: #FFFFFF; border-radius: 16px; padding: 1.2rem 1.55rem; margin-bottom: 1rem;
  box-shadow: var(--pp-shadow);
}
.pp-hero-text h1 { margin: 0; font-size: clamp(1.4rem, 2.2vw, 1.9rem); line-height: 1.2; color: #FFFFFF; }
.pp-hero-text p { margin: .25rem 0 0; font-size: .92rem; color: #E2E8F0; }
.pp-pill-row { display: flex; flex-wrap: wrap; gap: .45rem; }
.pp-pill {
  display: inline-flex; align-items: center; gap: .35rem; padding: .28rem .75rem; border-radius: 999px;
  background: rgba(255,255,255,.15); border: 1px solid rgba(255,255,255,.42);
  color: #FFFFFF; font-size: .82rem; font-weight: 600;
}
.pp-kpi-grid { display: grid; gap: .65rem; grid-template-columns: repeat(5, minmax(0, 1fr)); margin: 0 0 1.1rem; align-items: stretch; }
.pp-listing-grid { display: grid; gap: .9rem; grid-template-columns: repeat(3, minmax(0, 1fr)); margin: .5rem 0 1rem; align-items: stretch; }
@media (max-width: 600px) { .pp-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 620px) { .pp-listing-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 440px) { .pp-listing-grid { grid-template-columns: 1fr; } }
article.pp-kpi {
  display: flex; flex-direction: column; min-inline-size: 0; background: var(--pp-surface);
  border-radius: var(--pp-radius); border: 1px solid var(--pp-line);
  border-block-start: 4px solid var(--pp-blue); padding: .75rem .8rem; box-shadow: var(--pp-shadow);
}
article.pp-kpi.tone-teal { border-block-start-color: var(--pp-teal); }
article.pp-kpi.tone-amber { border-block-start-color: var(--pp-amber); }
article.pp-kpi.tone-red { border-block-start-color: var(--pp-red); }
article.pp-kpi > p.pp-kpi-label { margin: 0; font-size: .72rem; font-weight: 650; color: var(--pp-muted); text-transform: uppercase; letter-spacing: .03em; }
article.pp-kpi > p.pp-kpi-value { margin: .2rem 0 .18rem; font-size: clamp(1.1rem, 1.75vw, 1.65rem); font-weight: 750; line-height: 1.15; color: var(--pp-ink); font-variant-numeric: tabular-nums; }
article.pp-kpi > p.pp-kpi-hint { margin: auto 0 0; font-size: .74rem; color: var(--pp-muted); }
[class*="st-key-pp-card"] {
  background: var(--pp-surface); border: 1px solid var(--pp-line) !important;
  border-radius: var(--pp-radius) !important; box-shadow: var(--pp-shadow);
  padding: .75rem .85rem .45rem;
}
.pp-chart-head { margin: 0 0 .25rem; padding: 0 .2rem; }
.pp-chart-head .pp-chart-title { margin: 0; font-size: 1rem; font-weight: 750; line-height: 1.3; color: var(--pp-ink); }
.pp-chart-head .pp-chart-sub { margin: .14rem 0 0; font-size: .82rem; color: var(--pp-muted); }
article.pp-listing-card {
  container-type: inline-size; display: flex; flex-direction: column;
  background: var(--pp-surface); border: 1px solid var(--pp-line);
  border-radius: var(--pp-radius); overflow: hidden; box-shadow: var(--pp-shadow);
}
article.pp-listing-card > img {
  display: block; inline-size: 100%; aspect-ratio: 16 / 10; object-fit: cover;
  border-block-end: 1px solid var(--pp-line);
}
article.pp-listing-card > p.pp-listing-title {
  margin: .65rem .9rem .25rem; font-size: .9rem; font-weight: 700; line-height: 1.35; color: var(--pp-ink);
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; line-clamp: 2; overflow: clip;
}
article.pp-listing-card > p.pp-listing-meta { margin: 0 .9rem .5rem; font-size: .82rem; color: var(--pp-muted); }
article.pp-listing-card > footer {
  margin: auto .9rem .8rem; padding-top: .45rem; border-top: 1px solid var(--pp-line);
  font-size: .86rem; font-weight: 750; color: var(--pp-blue);
}
[data-testid="stTabs"] [role="tablist"],
div[data-baseweb="tab-list"] {
  gap: .35rem !important; background: #FFFFFF !important; padding: .38rem !important;
  border-radius: 14px !important; border: 1px solid var(--pp-line) !important;
  box-shadow: var(--pp-shadow); flex-wrap: wrap !important;
}
[data-testid="stTabs"] button[role="tab"],
button[data-baseweb="tab"] {
  min-block-size: 40px !important; padding: .35rem 1rem !important; border-radius: 10px !important;
}
[data-testid="stTabs"] button[role="tab"] p,
button[data-baseweb="tab"] p { font-weight: 650 !important; font-size: .92rem !important; margin: 0 !important; }
.pp-footer {
  margin-top: 1.4rem; padding-top: .75rem; border-top: 1px solid var(--pp-line);
  font-size: .8rem; color: var(--pp-muted); display: flex; justify-content: space-between; flex-wrap: wrap; gap: .5rem;
}
@media (prefers-reduced-motion: no-preference) {
  article.pp-listing-card { transition: transform .18s ease, box-shadow .18s ease; }
  article.pp-listing-card:hover { transform: translateY(-2px); }
}
:where(button, a, [role="tab"], input, [data-baseweb="select"]):focus-visible { outline: 3px solid var(--pp-blue); outline-offset: 2px; }
@media (forced-colors: active) {
  .pp-hero, .pp-pill, article.pp-listing-card, article.pp-kpi,
  [class*="st-key-pp-card"], [data-testid="stTabs"] [role="tablist"] {
    border: 1px solid CanvasText !important; background: Canvas !important; color: CanvasText !important; forced-color-adjust: auto;
  }
  .pp-hero-text h1, .pp-hero-text p { color: CanvasText !important; }
}
</style>"""


def inject_dashboard_css() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Clean Business Components (HTML-escaped)
# ---------------------------------------------------------------------------
def render_hero_banner(total_rows: int, khan_count: int, snapshot: str = "") -> None:
    snap_pill = f'<span class="pp-pill">Updated {html.escape(snapshot)}</span>' if snapshot else ""
    st.markdown(
        f'<header class="pp-hero" aria-label="Phnom Penh Rental Market Overview">'
        f'<div class="pp-hero-text"><h1>Phnom Penh Rental Market</h1>'
        f'<p>Live residential rent pricing, supply, and neighborhood benchmarks</p></div>'
        f'<div class="pp-pill-row"><span class="pp-pill">{total_rows:,} Listings</span>'
        f'<span class="pp-pill">{khan_count} Districts</span>{snap_pill}</div></header>',
        unsafe_allow_html=True,
    )


def render_kpi_row(items: list[tuple[str, str, str, str]]) -> None:
    """5 balanced KPI cards in one horizontal row."""
    cards = "".join(
        f'<article class="pp-kpi tone-{html.escape(tone)}">'
        f'<p class="pp-kpi-label">{html.escape(label)}</p>'
        f'<p class="pp-kpi-value">{html.escape(value)}</p>'
        f'<p class="pp-kpi-hint">{html.escape(hint)}</p></article>'
        for label, value, hint, tone in items
    )
    st.markdown(f'<section class="pp-kpi-grid" aria-label="Key market metrics">{cards}</section>', unsafe_allow_html=True)


def render_chart_header(title: str, subtitle: str = "") -> None:
    sub_html = f'<p class="pp-chart-sub">{html.escape(subtitle)}</p>' if subtitle else ""
    st.markdown(
        f'<div class="pp-chart-head"><p class="pp-chart-title">{html.escape(title)}</p>{sub_html}</div>',
        unsafe_allow_html=True,
    )


def render_listing_card_html(
    image_url: str,
    title: str,
    khan: str,
    prop_type: str,
    rent_usd: float,
    area_sqm: float,
    ppsqm: float,
    furnishing: str,
) -> str:
    """Semantic <article class='pp-listing-card'> with <img> directly inside <article>."""
    safe_url = html.escape(image_url, quote=True)
    safe_title = html.escape(title.strip())
    safe_alt = html.escape(f"{prop_type} rental in {khan}, Phnom Penh")
    return (
        f'<article class="pp-listing-card"><img src="{safe_url}" alt="{safe_alt}" '
        f'loading="lazy" decoding="async" referrerpolicy="no-referrer" '
        f'onerror="this.style.display=\'none\'" />'
        f'<p class="pp-listing-title">{safe_title}</p>'
        f'<p class="pp-listing-meta">{html.escape(khan)} · {html.escape(prop_type)} · {html.escape(furnishing)}</p>'
        f"<footer>${rent_usd:,.0f}/mo · {area_sqm:,.0f} m² (${ppsqm:,.1f}/m²)</footer></article>"
    )


def render_listing_grid(cards_html: list[str]) -> None:
    st.markdown(f'<section class="pp-listing-grid" aria-label="Featured listings">{"".join(cards_html)}</section>', unsafe_allow_html=True)


def render_footer(portals_str: str, total_rows: int, snapshot: str) -> None:
    st.markdown(
        f'<footer class="pp-footer"><span>Market Sources: {html.escape(portals_str)}</span>'
        f'<span>{total_rows:,} verified listings · Snapshot {html.escape(snapshot)}</span></footer>',
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Plotly Chart Styling (explicit empty title, cleared unused axis titles, top legend)
# ---------------------------------------------------------------------------
def apply_chart_anatomy(
    fig: go.Figure,
    x_title: str = "",
    y_title: str = "",
    height: int = 390,
    show_legend: bool = True,
) -> go.Figure:
    """Consistent Plotly chart layout with zero title/modebar or legend/axis collisions."""
    top_margin = 48 if show_legend else 20
    fig.update_layout(
        title={"text": ""},
        template="plotly_white",
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        height=height,
        margin=dict(l=52, r=24, t=top_margin, b=66),
        showlegend=show_legend,
        bargap=0.22,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0,
            title_text="",
            font=dict(size=12, color=TEXT_INK),
        ),
        font=dict(family="Inter, Segoe UI, Arial, sans-serif", size=12, color=TEXT_INK),
        hoverlabel=dict(bgcolor="#FFFFFF", bordercolor=FOCAL_BLUE, font=dict(color=TEXT_INK, size=12)),
    )
    axis = dict(
        showgrid=True,
        gridcolor="#E2E8F0",
        linecolor=MUTED_SLATE,
        zeroline=False,
        ticks="outside",
        tickcolor="#CBD5E1",
        automargin=True,
    )
    fig.update_xaxes(title_text=x_title, title_font=dict(color=TEXT_INK, size=12), **axis)
    fig.update_yaxes(title_text=y_title, title_font=dict(color=TEXT_INK, size=12), **axis)
    return fig
