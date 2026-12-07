# Statistical Data Analysis Project Plan & Team Task Breakdown
**Project:** Phnom Penh Rental Market Statistical Inference & Predictive Modeling  
**Course:** Statistical Data Analysis (CADT)  
**Team Members (5):** Yin Sousdey (Leader), Soeurn Tola, Pa Borey, Ann Pengny, Thy Sereythi  
**Core Codebase:** `dashboard/stats_analysis.py`, `src/transform/quality_rules.py`, `tests/test_transforms.py`  
**Tools:** Python (`scipy.stats`, `pandas`, `numpy`, `statsmodels`), Plotly / Matplotlib, Jupyter Notebook / Streamlit  
**Jira Project Key (Recommended):** `PPSA` (2 Sprints — 2 Weeks per Sprint)

---

## 1. Master Statistical Hypothesis Matrix

All 5 statistical questions use a **dual-track verification approach** (Parametric Test + Non-Parametric Backup + Assumption Check + Effect Size) at significance level `α = 0.05`:

| ID | Research Question | Hypotheses (`H0` vs. `H1`) | Primary Parametric Test | Non-Parametric Backup | Assumption Check & Effect Size | Owner |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **H1** | Are Phnom Penh monthly rents normally distributed, or log-normal? | `H0`: Rent follows Normal distribution<br>`H1`: Rent is non-normal (skewed) | Shapiro-Wilk Test (`W`, `p`) on raw rent vs. `ln(rent)` | Q-Q Plot + Skewness (`g1`) & Kurtosis | Compare skewness & Shapiro `W` before vs. after `ln(rent)` | **Yin Sousdey** |
| **H2** | Is rent in Inner City Khans significantly higher than Campus/Suburban Khans? | `H0`: `μ_inner = μ_outer`<br>`H1`: `μ_inner ≠ μ_outer` | Welch's Two-Sample `t`-Test (`equal_var=False`) | Mann-Whitney `U` Test (two-sided) | Levene's variance check + Cohen's `d` / Rank-Biserial `r` | **Soeurn Tola** |
| **H3** | Does monthly rent differ significantly across Property Types? | `H0`: `μ1 = μ2 = ... = μk`<br>`H1`: At least one type differs | One-Way ANOVA (`F`, `p`) on raw & `ln(rent)` | Kruskal-Wallis `H`-Test | Levene's test, Tukey HSD / Dunn post-hoc, Eta-squared (`η²`) | **Ann Pengny** |
| **H4** | Is Affordability Tier dependent on Urban Zone? | `H0`: Urban Zone & Tier are independent<br>`H1`: They are associated | Pearson Chi-Square Test (`χ²`, `df`, `p`) | Fisher's Exact / Monte Carlo (if sparse) | Cochran's Rule (`min E >= 1`, `<=20% cells < 5`) + Cramér's `V` | **Thy Sereythi** |
| **H5** | How strongly does floor area (and property features) predict monthly rent? | `H0`: Slope `β1 = 0` (no linear link)<br>`H1`: `β1 ≠ 0` | OLS Simple & Multiple Regression (`ln(rent)`) | Spearman's Rank Correlation (`ρ`) | Pearson `r`, `R²` / Adj `R²`, Residual Q-Q, Homoscedasticity, VIF | **Pa Borey** |

---

## 2. Team Roles & Smart Task Breakdown (5 Members)

```mermaid
flowchart TB
    L["Yin Sousdey\nLeader: Univariate, 95% CI, Outliers & Normality (H1)"]
    L --> M1["Soeurn Tola\nSampling Bias & Two-Sample Tests: Welch t + Mann-Whitney (H2)"]
    L --> M2["Ann Pengny\nMulti-Group Tests: ANOVA, Kruskal-Wallis & Post-Hoc (H3)"]
    L --> M3["Thy Sereythi\nCategorical Tests: Chi-Square, Cochran Rule & Cramer's V (H4)"]
    L --> M4["Pa Borey\nCorrelation, OLS/Multiple Regression & Live Stats UI/Notebook (H5)"]
```

### 1) Yin Sousdey — Team Leader, Univariate Statistics, Outlier Rules & Normality Lead (H1)
- **Code Owned:** `compute_univariate_summary()`, `sturges_bins()`, `check_normality_and_log_transform()` in `dashboard/stats_analysis.py`, plus `detect_outliers_and_cap()` & imputation logic in `src/transform/quality_rules.py`.
- **Core Statistical Tasks:**
  - Compute full **Univariate Summary**: sample size `n`, Mean, Sample SD (`ddof=1`), 95% `t`-Confidence Interval, 5-Number Summary (`Min`, `Q1`, `Median`, `Q3`, `Max`), `IQR`, Tukey outlier fences (`Q1 - 1.5*IQR`, `Q3 + 1.5*IQR`), Skewness (`g1`), Excess Kurtosis, and Sturges' Rule bin count (`k = ceil(1 + log2(n))`).
  - Run **Shapiro-Wilk Normality Tests** and **Q-Q Plots** on raw `monthly_rent_usd` vs. `ln(monthly_rent_usd)` to scientifically prove that rental prices are right-skewed and approximate a **Log-Normal distribution**.
  - Justify our **Non-Destructive Outlier & Imputation Strategy**: explain why **Group Median** is statistically better than Mean under positive skewness, and compare `1.5 × IQR` vs. `|Z-score| > 3.0` vs. `P95` capping.
- **Smart Improvements to Add:**
  - Coordinate the Jira board (`PPSA`) and compile the final **Master Hypothesis Results Table** with clear B1–B2 interpretations (never confusing *"p < 0.05"* with *"large practical effect"*).
  - Add a clean **Outlier Impact Comparison Table** showing how Mean, SD, and 95% CI change across `All Listings` vs. `P95 Capped` vs. `Outliers Excluded`.

### 2) Soeurn Tola — Sampling Methodology, Data Bias Audit & Two-Sample Hypothesis Testing (H2)
- **Code Owned:** `run_welch_ttest_zones()` in `dashboard/stats_analysis.py` + source coverage analysis (`src/extract/scrape_portals.py`, `src/extract/load_survey.py`).
- **Core Statistical Tasks:**
  - Document **Sampling Design & Potential Bias**: secondary web listings (`Khmer24`, `Realestate.com.kh`, `IPS Cambodia`) represent convenience/portal-listed supply (often skewed toward mid/luxury units), while the primary CADT student survey represents student-budget demand. Audit sample sizes across all 14 Khans.
  - Run **Welch's Two-Sample `t`-Test** (`equal_var=False`) and **Mann-Whitney `U` Test** comparing **Inner City Khans** (`Boeng Keng Kang`, `Chamkar Mon`, `Daun Penh`, `Prampir Makara`, `Tuol Kouk`) vs. **Campus / Northern / Outer Suburb Khans**.
- **Smart Improvements to Add:**
  - Add **Levene's Test for Equality of Variances** (`scipy.stats.levene`) to prove *why* Welch's `t`-test is required instead of standard Student's `t`-test.
  - Compute **Effect Size**: **Cohen's `d`** (parametric) and **Rank-Biserial Correlation** (non-parametric) so the team reports both statistical significance (`p`) and practical dollar gap (`$`).
  - Run a **Sensitivity Test**: repeat `H2` both *with* and *without* luxury outliers (`is_outlier = False`) to prove the Inner City price premium is robust.

### 3) Ann Pengny — Multi-Group Inference: One-Way ANOVA, Kruskal-Wallis & Post-Hoc Tests (H3)
- **Code Owned:** `run_anova_property_types()` in `dashboard/stats_analysis.py`.
- **Core Statistical Tasks:**
  - Run **One-Way ANOVA** across property categories (`Student Room`, `Studio/Apartment`, `Condominium`, `Borey/House`, `Shophouse`) on both **raw monthly rent** and **log-transformed rent `ln(rent)`**.
  - Run the non-parametric **Kruskal-Wallis `H`-Test** to confirm results without normality assumptions.
  - Produce the per-category statistical summary (`n`, Mean, 95% CI half-width, Median, SD) and interpret the `F`-statistic and `H`-statistic clearly.
- **Smart Improvements to Add:**
  - Add **ANOVA Assumption Checks**: per-group Shapiro-Wilk normality check + Levene's homogeneity-of-variance check (`scipy.stats.levene`).
  - Add **Post-Hoc Pairwise Testing**: **Tukey HSD** (`scipy.stats.tukey_hsd`) on `ln(rent)` + Bonferroni-adjusted pairwise Mann-Whitney tests so the team proves *which exact property pairs* differ (not just that "some group differs").
  - Compute **Eta-squared (`η²`)** effect size to report what percentage of rent variance is explained by property type.

### 4) Thy Sereythi — Categorical Association Analysis: Chi-Square, Cochran's Rule & Cramér's V (H4)
- **Code Owned:** `run_chisquare_independence()` in `dashboard/stats_analysis.py`.
- **Core Statistical Tasks:**
  - Build observed and expected **Contingency Tables** for `urban_zone × affordability_tier` (`Budget <$300`, `Mid-Range $300–$800`, `Luxury >$800`).
  - Run **Pearson's Chi-Square Test of Independence** (`χ²`, degrees of freedom `df`, `p`-value) and calculate **Cramér's `V`** effect size (interpreting weak, moderate, or strong association).
  - Strictly check **Cochran's Expected Cell Frequency Assumption** (`min_expected >= 1.0` AND `pct_expected_below_5 <= 20.0%`).
- **Smart Improvements to Add:**
  - **Handle Sparse Cells Scientifically:** If Cochran's Rule fails because small zones (`Campus Zone` / `Northern Hub`) have expected counts `< 5`, run a clean **2×3 collapsed table** (`Inner City` vs. `Outer/Campus/Northern` × `Budget/Mid-Range/Luxury`) or **Monte Carlo / Fisher-Freeman-Halton** exact test and show *both* results to impress the lecturer!
  - Compute **Standardized Residuals** `(O - E) / sqrt(E)` to pinpoint *which specific cells* (for example, Luxury over-representation in Inner City or Budget concentration in Outer Suburbs) drive the Chi-Square significance.
  - Add a **Second Categorical Test** (e.g., `property_type × affordability_tier` or `urban_zone × has_aircon/parking`) for deeper insight.

### 5) Pa Borey — Correlation, OLS & Multiple Regression + Live Statistical App / Notebook (H5)
- **Code Owned:** `run_ols_regression()` in `dashboard/stats_analysis.py`, `test_statistical_analysis_functions()` in `tests/test_transforms.py`, and wiring statistical outputs into a reproducible **Jupyter Notebook (`notebooks/statistical_analysis.ipynb`)** and/or an interactive **"Statistical Tests" tab** in Streamlit.
- **Core Statistical Tasks:**
  - Run **Simple Linear Regression (OLS)**: `area_sqm → monthly_rent_usd`, reporting intercept (`β0`), slope (`β1` = extra `$/month` per `+1 m²`), Pearson `r`, `R²`, `p`-value, and standard error.
  - Verify all statistical functions pass automated unit tests in `tests/test_transforms.py` (`python -m pytest -q`).
- **Smart Improvements to Add:**
  - Add **Spearman's Rank Correlation (`ρ`)** alongside Pearson's `r` so the team shows both linear and monotonic correlation (important when rent is right-skewed!).
  - Build a **Multiple Linear Regression (Log-Level Model)** using `statsmodels`:
    `ln(monthly_rent_usd) ~ area_sqm + bedrooms + distance_to_cadt_km + is_inner_city + property_type`
    and report **Adjusted `R²`**, individual variable `p`-values, **VIF** (multicollinearity check), and clear percentage interpretations (e.g., *"Being in Inner City adds ~XX% to monthly rent, holding size constant"*).
  - Run **OLS Residual Diagnostics** (Residuals vs. Fitted plot, Residual Q-Q plot, Shapiro-Wilk on residuals, and Breusch-Pagan homoscedasticity check).
  - Expose all 5 live tests (`H1`–`H5`) in a reproducible notebook or dedicated Streamlit tab so the whole team can run live statistical results on the latest scraped dataset during class demo.

---

## 3. Recommended 2-Sprint Jira Plan (`PPSA` — Statistical Data Analysis)

### Sprint 1: Descriptive Stats, Normality, Core Hypothesis Tests & Baseline Validation (Weeks 1–2)
**Sprint Goal:** Run and validate all 5 baseline statistical analyses (`H1`–`H5`) on the verified live Phnom Penh dataset (0 sample rows, 0 sale-listing noise) and verify assumption checks.

| Ticket | Task / Story | Assignee | Priority | Pts | Done When... |
| :--- | :--- | :--- | :--- | :---: | :--- |
| `PPSA-1` | Set up `PPSA` Jira board, lock `H1`–`H5` hypothesis sheet & run univariate summary (`compute_univariate_summary`) | Yin Sousdey | Highest | 3 | All univariate stats (Mean, SD, 95% CI, Median, IQR, Skewness, Sturges `k`) documented on live data. |
| `PPSA-2` | Run Shapiro-Wilk normality tests & Q-Q plots (`raw` vs. `ln(rent)`) + outlier impact table | Yin Sousdey | Highest | 3 | Q-Q plots and Shapiro `W`/`p` prove right-skewed log-normal shape; outlier sensitivity table complete. |
| `PPSA-3` | Audit sampling coverage across 14 Khans & run `H2` Welch's `t`-test + Mann-Whitney `U` (Inner vs. Outer) | Soeurn Tola | Highest | 5 | `run_welch_ttest_zones()` verified; sampling bias limitations clearly documented. |
| `PPSA-4` | Run `H3` One-Way ANOVA (`raw` & `ln(rent)`) + Kruskal-Wallis across 5 property types | Ann Pengny | Highest | 5 | `run_anova_property_types()` verified; group Mean ± 95% CI summary table generated. |
| `PPSA-5` | Run `H4` Chi-Square test (`urban_zone × affordability_tier`), Cramér's `V` & Cochran's Rule check | Thy Sereythi | Highest | 5 | Observed vs. expected tables verified; Cochran assumption pass/fail recorded. |
| `PPSA-6` | Run `H5` Simple OLS regression (`area_sqm → rent`), Spearman `ρ` & verify `pytest` statistical suite | Pa Borey | Highest | 5 | OLS slope, `r`, `R²`, `ρ`, and `test_statistical_analysis_functions` all pass. |

**Sprint 1 Total:** **26 Story Points** (balanced across all 5 members)

---

### Sprint 2: Advanced Diagnostics, Post-Hoc / Multiple Regression & Final Report (Weeks 3–4)
**Sprint Goal:** Complete deeper assumption verification (Levene, Tukey HSD, standardized residuals, Cochran fallback, Multiple Regression + VIF), integrate into a clean reproducible Notebook/Tab, and rehearse the 5-member statistical defense.

| Ticket | Task / Story | Assignee | Priority | Pts | Done When... |
| :--- | :--- | :--- | :--- | :---: | :--- |
| `PPSA-7` | Add Levene variance test, Cohen's `d` / Rank-Biserial effect size & outlier sensitivity check for `H2` | Soeurn Tola | High | 5 | `H2` includes variance justification, effect size, and outlier-excluded robustness proof. |
| `PPSA-8` | Add per-group normality/Levene checks, Tukey HSD / Dunn post-hoc & Eta-squared (`η²`) for `H3` | Ann Pengny | High | 5 | Significant pairwise property differences clearly listed with adjusted `p`-values and `η²`. |
| `PPSA-9` | Add standardized residuals, sparse-cell collapsed Chi-Square / exact test & 2nd categorical test for `H4` | Thy Sereythi | High | 5 | Cochran assumption cleanly satisfied; key contributing cells highlighted in plain English. |
| `PPSA-10` | Build log-level Multiple Linear Regression (`statsmodels`), VIF check & OLS residual diagnostics for `H5` | Pa Borey | Highest | 5 | Adj `R²`, variable `p`-values, VIF `< 5`, and residual plots verified and interpreted. |
| `PPSA-11` | Integrate live `H1`–`H5` outputs into reproducible Jupyter Notebook (`notebooks/statistical_analysis.ipynb`) / Streamlit tab + unit tests | Pa Borey | High | 3 | Re-running notebook/app reproduces every number automatically from `data/powerbi/*.csv`. |
| `PPSA-12` | Compile Master Hypothesis Results Table, plain B1–B2 statistical conclusions & lead 5-member rehearsal | Yin Sousdey | Highest | 5 | Report + slides + live demo walkthrough complete; every member ready for lecturer Q&A. |

**Sprint 2 Total:** **28 Story Points** (balanced across all 5 members)

---

## 4. Presentation Day Walkthrough (5-Member Live Statistical Defense)

1. **Yin Sousdey (2.5 min) — Foundation & H1:** Presents research goals, univariate stats (Mean vs. Median, 95% CI, skewness), why Group Median & non-destructive IQR capping were chosen, and Q-Q + Shapiro-Wilk proof of log-normality (`H1`).
2. **Soeurn Tola (2 min) — Sampling & H2:** Explains secondary portal sampling vs. student survey scope, shows Levene's test, Welch's `t`-test, Mann-Whitney `U`, and Cohen's `d` comparing Inner City vs. Campus/Suburban rents (`H2`).
3. **Ann Pengny (2 min) — H3:** Presents One-Way ANOVA (`raw` vs. `ln(rent)`), Kruskal-Wallis `H`, Eta-squared (`η²`), and Tukey HSD pairwise results proving which property types truly differ in price (`H3`).
4. **Thy Sereythi (2 min) — H4:** Walks through the `urban_zone × affordability_tier` contingency table, Cochran's Rule check, Chi-Square `p`-value, Cramér's `V`, and standardized residuals showing where Budget vs. Luxury units cluster (`H4`).
5. **Pa Borey (2.5 min) — H5 & Live Verification:** Shows Simple OLS (`area_sqm → rent`), Spearman `ρ`, Multiple Log-Regression (`Adj R²`, VIF, residual checks), and runs the reproducible Notebook / `pytest` live to prove all numbers come straight from real Phnom Penh data (`H5`).
