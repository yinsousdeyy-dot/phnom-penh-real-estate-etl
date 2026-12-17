# Data Visualization Project Plan & Team Task Breakdown
**Project:** Phnom Penh Rental Market Intelligence — Executive BI Dashboard  
**Course:** Data Visualization (CADT — Lecturer: Sam Sreyleak)  
**Tools:** Streamlit, Plotly, WordCloud, Power BI Desktop, Python (`pandas`, `scipy`)  
**Target Audience:** Lecturers, classmates, CADT students, and non-technical real estate decision-makers (clear B1–B2 English, clean color theory, zero visual clutter)  
**Jira Project Key (Recommended):** `PPDV` (2 Sprints — 2 Weeks per Sprint)

---

## 1. Visual Design Principles & Color Theory (Our Core Standards)

Every chart in Streamlit (`dashboard/app.py`, `dashboard/theme.py`) and Power BI follows strict visual design rules verified by automated WCAG contrast tests (`tests/test_transforms.py`):

| Design Rule | Implementation in This Project | Why It Matters |
| :--- | :--- | :--- |
| **Fixed Hue per Category** | Condominium (`#1D4ED8`), Borey/House (`#0F766E`), Studio/Apartment (`#D97706`), Student Room (`#16A34A`), Shophouse (`#7C3AED`) | Viewers learn the color once and recognize each property type across all 5 tabs. |
| **Analogous Scale (Ordered)** | Furnishing: Unfurnished (`#3B82F6`) → Semi-Furnished (`#0891B2`) → Fully Furnished (`#059669`) | Smooth visual progression from less furnished to fully furnished. |
| **Focal vs. Muted Hierarchy** | Focal Royal Blue (`#1D4ED8`) for `★ Prime hubs` / CADT Focal Khans vs. Muted Slate (`#64748B`) for other districts | Draws attention immediately to the most important districts without clutter. |
| **Diverging + Non-Color Symbols** | Above median: Red `▲` (`#DC2626`) vs. Below median: Teal `▼` (`#0D9488`) | Safe for colorblind viewers because shape (`▲`/`▼`) reinforces color. |
| **WCAG Contrast Compliance** | Chart colors `>= 3:1` on white; body text & hero gradient `>= 4.5:1` (tested in `pytest`) | Easy to read on classroom projectors, laptops, and phones. |
| **Statistical Honesty** | `MIN_SAMPLE = 5` rule on district gap charts + non-destructive outlier toggle (`All` / `Cap top 5%` / `Exclude outliers`) | Prevents 1-listing districts or luxury villas from misleading the audience. |

---

## 2. Team Roles & Smart Task Breakdown (6 Members)

```mermaid
flowchart TB
    L["Yin Sousdey\nViz Lead, Theme, Color Theory & Storytelling"]
    L --> T1["Soeurn Tola\nTab 1 Overview & Tab 2 Districts"]
    L --> T2["Ann Pengny\nTab 3 Pricing, Distributions & Hierarchy"]
    L --> T3["You Chehnintchesda\nTab 4 Map, Word Cloud & Listing Cards"]
    L --> T4["Thy Sereythi\nPower BI Desktop + Tab 5 Data & Export"]
    L --> T5["Pa Borey\nStreamlit Cloud Hosting, Data Loader & UI QA"]
```

### 1) Yin Sousdey — Visualization Lead, Design System & Storytelling Architect
- **Files Owned:** `dashboard/theme.py`, `tests/test_transforms.py` (WCAG contrast & UI tests), overall layout of `dashboard/app.py`.
- **Core Responsibilities:**
  - Own the **Design System & Color Theory** (color tokens, typography, white-card layout, Hero Banner, 5-card KPI strip, and `apply_chart_anatomy()` to prevent overlapping titles, legends, and axes).
  - Lead the **Data Storytelling Flow** so the 5 tabs answer a clear sequence of business questions (*Big Picture → District Comparison → Price & Size Drivers → Location & Features → Downloadable Evidence*).
  - Review every teammate's charts to ensure plain, B1–B2 readable titles, subtitles, and axis labels.
- **Smart Improvements to Add:**
  - Add a compact **3-Bullet Executive Key Takeaways** strip at the top of `Overview` (auto-calculated from filtered data) so lecturers and non-technical users understand the main finding in 5 seconds.
  - Prepare the **Color Theory & Accessibility Defense Slide** showing exact contrast ratios (`>= 3:1` charts, `>= 4.5:1` text) and `test_palette_contrast_meets_wcag` passing.

### 2) Soeurn Tola — Tab 1 (`Overview`) & Tab 2 (`Districts`) Comparison Specialist
- **Files Owned:** `dashboard/app.py` (Tab 1 `Overview` & Tab 2 `Districts`).
- **Charts & Visuals Owned:**
  1. **Horizontal Bar Chart:** Listings by district (`★ Prime hub` in Focal Blue vs. Muted Slate).
  2. **Donut Chart:** Market share by property type (fixed categorical palette).
  3. **District Summary Table:** Clean table with Listings, Median Rent, Avg `$/m²`, and `▲`/`▼` vs. City Median.
  4. **Diverging Bar Chart:** Rent gap vs. city median (honest `MIN_SAMPLE >= 5` filter).
  5. **Grouped Bar Chart:** Median rent by district & property type (Top 7 districts).
  6. **100% Stacked Bar Chart:** Furnishing mix by district (analogous Blue → Teal → Emerald).
  7. **Heatmap Matrix:** District × Property Type median monthly rent (`$ USD`).
- **Smart Improvements to Add:**
  - Add a **CADT Campus Zone Toggle** (using `CADT_FOCAL_KHANS`: Chroy Changvar, Russey Keo, Tuol Kouk, Sen Sok) right next to `★ Prime districts only` so CADT students can compare campus-area districts vs. Inner City in one click.
  - Show sample size `(n = ...)` inside hover tooltips on District charts so viewers always see how many listings back each median.

### 3) Ann Pengny — Tab 3 (`Pricing & Size`) Distribution, Outlier & Hierarchy Analyst
- **Files Owned:** `dashboard/app.py` (Tab 3 `Pricing & Size`) & visual integration with `dashboard/stats_analysis.py`.
- **Charts & Visuals Owned:**
  1. **Histogram + KDE Trend Curve:** Monthly rent distribution using **Sturges' Rule** bins, with **Median** (solid green) vs. **Average** (dashed red) vertical lines showing right-skewed rent prices.
  2. **Box Plot:** Rent range & luxury outliers across the Top 8 districts.
  3. **Violin Plot:** Rent density + individual listing dots by property type (`spanmode="hard"`).
  4. **Scatter Plot + OLS Trendline:** Floor area (`m²`) vs. Monthly rent (`$`) with dynamic slope subtitle (`+$X/mo per additional m²`).
  5. **Treemap:** 3-level inventory hierarchy (`Urban Zone → District → Property Type`; size = supply, shade = median rent).
- **Smart Improvements to Add:**
  - Highlight the **Pricing View Switcher** (`All listings` vs. `Cap top 5% luxury` vs. `Exclude luxury outliers`) with a clear visual note showing how extreme luxury listings pull the Average far above the Median.
  - Display simple correlation clarity (`r` and `R²` in plain English, e.g., *"Floor size explains XX% of rent differences"*) on the Scatter Plot card to connect Data Visualization with Statistical Data Analysis.

### 4) You Chehnintchesda — Tab 4 (`Map & Listings`) Geospatial, Text Mining & Listing Card Designer
- **Files Owned:** `dashboard/app.py` (Tab 4 `Map & Listings`) & card helpers (`render_listing_card_html`, `render_listing_grid`) in `dashboard/theme.py`.
- **Charts & Visuals Owned:**
  1. **Interactive Phnom Penh Rental Bubble Map (`px.scatter_map`):** Plots all Khans on OpenStreetMap using WGS84 centroids — circle size = supply, warm sequential scale (`YlOrRd`) = median rent, clean hover metrics.
  2. **Keyword Word Cloud + Top 10 Feature Bar Chart:** Visualizes scrubbed `amenities_text` using custom domain stopwords (`WORDCLOUD_STOPWORDS`), pairing a quick visual Word Cloud with an accurate horizontal frequency bar chart.
  3. **Featured Live Listing Cards:** 3-column responsive photo card grid showing real scraped rental thumbnails, HTML-escaped titles, district, property type, furnishing, monthly rent, floor area, and `$/m²`.
- **Smart Improvements to Add:**
  - Add a **CADT Campus Reference Pin** (Prek Leap / Chroy Changvar) on the Phnom Penh map so students and lecturers can immediately judge distance from campus to affordable bubbles.
  - Add a simple **Card Sort Selector** above Featured Listings (`Lowest Rent`, `Best Value $/m²`, `Largest Area`) and a clean fallback placeholder if an external image fails to load.
  - Refine `WORDCLOUD_STOPWORDS` to remove remaining non-meaningful listing numbers/codes so only real housing features (`elevator`, `balcony`, `pool`, `security`, `parking`, `wifi`) stand out.

### 5) Thy Sereythi — Power BI Desktop Specialist & Tab 5 (`Data & Export`) Owner
- **Files Owned:** Power BI Desktop report (`phnom_penh_rental.pbix`), `data/powerbi/*.csv` Star Schema handoff, and `dashboard/app.py` (Tab 5 `Data & Export`).
- **Core Responsibilities:**
  - Build a clean **Power BI Desktop Executive Report** connected to the 7 relational Star Schema files in `data/powerbi/` (or live PostgreSQL `mart.*` via `viz_reader`).
  - Configure clean `1:*` Star Schema relationships (`dim_location`, `dim_property_type`, `dim_date`, `dim_source` → `fact_rental_listings`) in Power BI Model View.
  - Apply the **exact same color palette** from `dashboard/theme.py` inside a custom Power BI JSON theme so Streamlit and Power BI look like one cohesive product.
  - Own **Tab 5 (`Data & Export`)** in Streamlit: 3 one-click CSV download buttons (`Filtered listings`, `District summary`, `Full BI listings`) and clean business-formatted inventory table.
- **Smart Improvements to Add:**
  - Create clean **DAX Measures** in Power BI: `Median Monthly Rent`, `Avg $/m²`, `Budget Supply Share (<$300)`, `Luxury Outlier Count`, and `Gap vs. Benchmark Median`.
  - Add a **1-page Power BI Executive Summary** with slicers (District, Property Type, Price Tier) to demonstrate cross-filtering alongside the live Streamlit web app.

### 6) Pa Borey — Deployment, Data Connection, Responsiveness & UI QA Engineer
- **Files Owned:** `streamlit_app.py`, `.streamlit/config.toml`, `dashboard/data_loader.py`, live hosting & visual QA.
- **Core Responsibilities:**
  - Maintain smooth **Streamlit Community Cloud** deployment (`streamlit_app.py`) and local Ubuntu Server dashboard hosting (`:8501`).
  - Manage `dashboard/data_loader.py` so the app switches cleanly between PostgreSQL Warehouse and `data/powerbi/*.csv` snapshots with fast `@st.cache_data(ttl=300)` performance.
  - Run full **Interactive UI & Edge-Case QA** across desktop, projector (`1280×720` / `1920×1080`), and mobile widths.
- **Smart Improvements to Add:**
  - Stress-test every sidebar filter edge case (e.g., selecting 1 district with 1 listing, moving the rent slider to a narrow range, toggling `Exclude luxury outliers`, empty filter results) to guarantee zero Plotly/SciPy runtime crashes during live grading.
  - Add a clean **Data Source & Snapshot Status Badge** in the sidebar (showing snapshot date, total verified listings, and active backend) and export crisp high-DPI screenshots of all 5 tabs for the final report and presentation slides.

---

## 3. Chart-to-Question Storytelling Map (For Lecturer Review)

| Business / Student Question | Dashboard Tab | Chart Type | Responsible Member |
| :--- | :--- | :--- | :--- |
| Where is rental supply concentrated across Phnom Penh? | Overview | Horizontal Bar Chart (Focal vs. Muted) | Soeurn Tola |
| What property types dominate the active market? | Overview | Donut Chart (Fixed Hue) | Soeurn Tola |
| Which districts are cheaper or pricier than the city median? | Districts | Diverging Bar Chart (`MIN_SAMPLE >= 5`) | Soeurn Tola |
| How do rents vary by district and property type together? | Districts | Grouped Bar + Heatmap Matrix | Soeurn Tola |
| Which districts offer mostly furnished vs. unfurnished units? | Districts | 100% Stacked Bar Chart (Analogous) | Soeurn Tola |
| Is the market skewed by luxury outliers? | Pricing & Size | Histogram + KDE (Median vs. Mean) & Box Plot | Ann Pengny |
| How wide is the price spread within each property type? | Pricing & Size | Violin Plot with Individual Points | Ann Pengny |
| How much does extra floor area increase monthly rent? | Pricing & Size | Scatter Plot + OLS Trendline | Ann Pengny |
| How is inventory structured from urban zone down to property type? | Pricing & Size | 3-Level Treemap | Ann Pengny |
| Where are affordable vs. expensive districts located geographically? | Map & Listings | OpenStreetMap Bubble Map + CADT Pin | You Chehnintchesda |
| What amenities and features appear most in rental posts? | Map & Listings | Word Cloud + Top 10 Bar Chart | You Chehnintchesda |
| What do real verified listings actually look like? | Map & Listings | 3-Column Photo Listing Card Grid | You Chehnintchesda |
| How can analysts explore and export the Star Schema data? | Data & Export / Power BI | CSV Export + Table + Power BI `.pbix` | Thy Sereythi |

---

## 4. Recommended 2-Sprint Jira Plan (`PPDV` — Data Visualization)

### Sprint 1: Design System, Core Charts & Visual Accuracy (Weeks 1–2)
**Sprint Goal:** Lock in WCAG-compliant color theory, clean layout, all 5 Streamlit tabs working cleanly on verified live data, and Star Schema imported into Power BI.

| Ticket | Task / Story | Assignee | Priority | Pts | Done When... |
| :--- | :--- | :--- | :--- | :---: | :--- |
| `PPDV-1` | Finalize color theory palette, WCAG contrast rules & `apply_chart_anatomy` in `theme.py` | Yin Sousdey | Highest | 3 | `test_palette_contrast_meets_wcag` passes; zero overlapping chart labels/legends. |
| `PPDV-2` | Build & refine Tab 1 (`Overview`) bar, donut & district summary table | Soeurn Tola | Highest | 3 | Focal Blue highlights Prime hubs; table displays formatted `▲`/`▼` city median gap. |
| `PPDV-3` | Build & refine Tab 2 (`Districts`) diverging bar, grouped bar, 100% stacked bar & heatmap | Soeurn Tola | High | 5 | `MIN_SAMPLE >= 5` rule applied; furnishing uses analogous Blue→Teal→Emerald scale. |
| `PPDV-4` | Build & refine Tab 3 (`Pricing & Size`) Sturges histogram+KDE, box plot, violin, scatter+OLS & treemap | Ann Pengny | Highest | 5 | All 5 charts respond dynamically to outlier toggle (`All` / `Cap 5%` / `Exclude`). |
| `PPDV-5` | Build & refine Tab 4 (`Map & Listings`) bubble map, Word Cloud + Top 10 bar & listing cards | You Chehnintchesda | Highest | 5 | Map centers cleanly on Phnom Penh; Word Cloud stopwords cleaned; photo cards escaped safely. |
| `PPDV-6` | Import 7 Star Schema CSVs into Power BI Desktop, configure `1:*` relationships & custom color theme | Thy Sereythi | High | 5 | Model view verified cleanly; Power BI theme matches Streamlit hex tokens. |
| `PPDV-7` | Verify `data_loader.py` fallback, `.streamlit/config.toml` & deploy baseline app on Streamlit Cloud | Pa Borey | Highest | 3 | Live public URL loads quickly (`@st.cache_data`) with zero missing-file errors. |

### Sprint 2: Visual Enhancements, UX Polish, Power BI Report & Presentation (Weeks 3–4)
**Sprint Goal:** Add high-value interactive enhancements (Executive Takeaways, CADT Campus Pin/Toggle, Card Sorting, DAX Power BI report), pass full UI edge-case QA, and deliver a polished visual storytelling demo.

| Ticket | Task / Story | Assignee | Priority | Pts | Done When... |
| :--- | :--- | :--- | :--- | :---: | :--- |
| `PPDV-8` | Add dynamic 3-bullet Executive Key Takeaways card & review plain B1–B2 wording across all 5 tabs | Yin Sousdey | High | 3 | Non-technical viewer understands top insights in 5 seconds; zero jargon errors. |
| `PPDV-9` | Add `CADT Campus Zone` quick filter & sample-size `(n=...)` hover tooltips on Tabs 1–2 | Soeurn Tola | Medium | 3 | 1-click toggle compares Chroy Changvar, Russey Keo, Tuol Kouk & Sen Sok clearly. |
| `PPDV-10` | Add plain-English `r` / `R²` insight subtitle on Scatter Plot & outlier impact comparison note | Ann Pengny | Medium | 3 | Scatter subtitle explains size-to-rent relationship clearly for both Viz & Stats lecturers. |
| `PPDV-11` | Add CADT Campus map marker, Featured Listing sort selector (`Lowest Rent` / `Best $/m²`) & image fallback | You Chehnintchesda | High | 5 | Campus pin visible on map; cards sort smoothly and handle broken remote thumbnails gracefully. |
| `PPDV-12` | Build Power BI Executive Summary page with DAX measures & verify Tab 5 CSV exports in Streamlit | Thy Sereythi | Highest | 5 | Power BI slicers cross-filter cleanly; all 3 Streamlit CSV downloads match expected schemas. |
| `PPDV-13` | Run full edge-case QA (1-row filter, empty filter, mobile/projector screen check) & capture high-res screenshots | Pa Borey | Highest | 5 | Zero runtime errors under every filter test; crisp screenshots ready for slides/report. |
| `PPDV-14` | Lead full 6-member presentation rehearsal & compile final Data Visualization report/slides | Yin Sousdey | Highest | 3 | Every member completes their 2-minute live walkthrough smoothly within time limit. |

---

## 5. Presentation Day Walkthrough (6-Member Live Demo Flow)
1. **Yin Sousdey (2 min):** Introduces the problem, Hero/KPI overview, and explains our **Color Theory & WCAG Accessibility** choices.
2. **Soeurn Tola (2 min):** Walks through **Overview & Districts** tabs (supply hubs, diverging rent gaps, `MIN_SAMPLE >= 5` honesty rule, furnishing mix, heatmap).
3. **Ann Pengny (2 min):** Walks through **Pricing & Size** (right-skewed Median vs. Mean histogram, outlier toggle impact, box/violin spreads, floor-area regression, treemap).
4. **You Chehnintchesda (2 min):** Walks through **Map & Listings** (Phnom Penh geographic clusters + CADT pin, Word Cloud + Top 10 feature bar chart, live verified photo cards).
5. **Thy Sereythi (2 min):** Shows **Data & Export** tab and switches to the live **Power BI Desktop** Star Schema model & interactive report.
6. **Pa Borey (1.5 min):** Demonstrates the live **Streamlit Community Cloud** URL, instant filtering responsiveness, and wraps up with key takeaways for CADT students and renters.
