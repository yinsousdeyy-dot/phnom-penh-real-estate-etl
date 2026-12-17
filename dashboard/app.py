"""Phnom Penh Rental Market Intelligence — Executive Business Dashboard (Streamlit)."""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from scipy import stats
from wordcloud import STOPWORDS, WordCloud

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.data_loader import get_powerbi_table_dict, load_warehouse_dataset
from dashboard.stats_analysis import compute_univariate_summary, run_ols_regression
from dashboard.theme import (
    AFFORDABILITY_COLORS,
    FOCAL_BLUE,
    FURNISHING_COLORS,
    MIN_SAMPLE,
    MUTED_SLATE,
    NEGATIVE_ACCENT,
    POSITIVE_ACCENT,
    PRIME_HUB_KHANS,
    PROPERTY_TYPE_COLORS,
    apply_chart_anatomy,
    inject_dashboard_css,
    render_chart_header,
    render_footer,
    render_hero_banner,
    render_kpi_row,
    render_listing_card_html,
    render_listing_grid,
)

PLOTLY_CFG = {
    "displaylogo": False,
    "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"],
}

WORDCLOUD_STOPWORDS = set(STOPWORDS) | {
    "loading", "image", "view", "all", "photos", "photo", "contact", "price",
    "rent", "for", "phnom", "penh", "cambodia", "bed", "beds", "bath", "baths",
    "bedroom", "bedrooms", "bathroom", "bathrooms", "sqm", "m2", "code", "days",
    "day", "hours", "hour", "ago", "featured", "negotiable", "available", "month",
    "monthly", "usd", "per", "unit", "room", "house", "apartment", "condo",
    "villa", "property", "sale", "listing", "new", "brand", "near", "located",
    "street", "st", "khan", "sangkat", "area", "size", "floor", "one", "two",
    "three", "four", "five",
}


@st.cache_data(ttl=300, max_entries=2)
def _cached_dataset():
    return load_warehouse_dataset()


@st.cache_data(max_entries=16, show_spinner=False)
def _build_wordcloud_image(joined_tokens: str) -> np.ndarray:
    wc = WordCloud(
        width=800,
        height=400,
        background_color="white",
        colormap="YlGnBu",
        max_words=50,
        collocations=False,
        random_state=42,
    ).generate(joined_tokens)
    return wc.to_array()


@st.cache_data(max_entries=8, show_spinner=False)
def _df_to_csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8")


def show_chart(
    fig: go.Figure,
    key: str,
    title: str,
    subtitle: str = "",
    interactive_bar: bool = True,
) -> None:
    """Render a Plotly figure inside a clean white card."""
    with st.container(border=True, key=f"pp-card-{key}"):
        render_chart_header(title, subtitle)
        cfg = PLOTLY_CFG if interactive_bar else {"displayModeBar": False}
        st.plotly_chart(fig, width="stretch", key=f"plt-{key}", config=cfg)


def _money(v: float) -> str:
    return f"${v:,.0f}"


def _clean_keywords(series: pd.Series) -> list[str]:
    text = " ".join(series.dropna().astype(str)).lower()
    return [t for t in re.findall(r"[a-z]{3,}", text) if t not in WORDCLOUD_STOPWORDS]


def main() -> None:
    st.set_page_config(
        page_title="Phnom Penh Rental Market Intelligence",
        page_icon="🏙️",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_dashboard_css()

    try:
        ds = _cached_dataset()
    except Exception as exc:
        st.error(f"Unable to load market data: {exc}")
        st.stop()

    raw_df = ds.fact_df

    # ------------------------------------------------------------------ Sidebar
    st.sidebar.header("Filters")
    prime_only = st.sidebar.toggle("★ Prime districts only", value=False)
    pricing_view = st.sidebar.radio(
        "Pricing view",
        ["All listings", "Cap top 5% luxury", "Exclude luxury outliers"],
        index=0,
    )

    all_khans = sorted(raw_df["district_khan"].dropna().unique())
    default_khans = [k for k in all_khans if k in PRIME_HUB_KHANS] if prime_only else all_khans
    sel_khans = st.sidebar.multiselect("District", all_khans, default=default_khans, key=f"khans_{prime_only}")

    all_props = sorted(raw_df["property_type"].dropna().unique())
    sel_props = st.sidebar.multiselect("Property type", all_props, default=all_props)

    all_furn = sorted(raw_df["furnishing_status"].dropna().unique())
    sel_furn = st.sidebar.multiselect("Furnishing", all_furn, default=all_furn)

    all_tiers = [t for t in ["Budget", "Mid-Range", "Luxury"] if t in raw_df["affordability_tier"].unique()]
    sel_tiers = st.sidebar.multiselect("Price tier", all_tiers, default=all_tiers)

    lo, hi = float(raw_df["monthly_rent_usd"].min()), float(raw_df["monthly_rent_usd"].max())
    if lo < hi:
        rent_range = st.sidebar.slider("Monthly rent ($)", lo, hi, (lo, hi), step=25.0)
    else:
        st.sidebar.caption(f"Monthly rent: {_money(lo)} (single price in snapshot)")
        rent_range = (lo, hi)

    st.sidebar.caption(f"Data source: {ds.source_backend}")

    df = raw_df[
        raw_df["district_khan"].isin(sel_khans)
        & raw_df["property_type"].isin(sel_props)
        & raw_df["furnishing_status"].isin(sel_furn)
        & raw_df["affordability_tier"].isin(sel_tiers)
        & raw_df["monthly_rent_usd"].between(*rent_range)
    ].copy()

    if pricing_view == "Exclude luxury outliers":
        df = df[~df["is_outlier"]].copy()
        df["active_rent_usd"] = df["monthly_rent_usd"]
        rent_axis = "Monthly rent ($)"
    elif pricing_view == "Cap top 5% luxury":
        df["active_rent_usd"] = df["monthly_rent_capped"]
        rent_axis = "Monthly rent ($, capped)"
    else:
        df["active_rent_usd"] = df["monthly_rent_usd"]
        rent_axis = "Monthly rent ($)"

    portals = ", ".join(sorted(raw_df["source_name"].dropna().unique()))
    snapshot = str(pd.to_datetime(raw_df["listing_date"]).max().date())

    render_hero_banner(len(df), int(df["district_khan"].nunique()), snapshot)

    if df.empty:
        st.warning("No listings match the current filters.")
        st.stop()

    univ = compute_univariate_summary(df["active_rent_usd"])
    city_med = float(df["active_rent_usd"].median())
    budget_pct = float((df["monthly_rent_usd"] < 300).mean() * 100)

    khan_stats = (
        df.groupby("district_khan", as_index=False)
        .agg(
            listings=("listing_hash", "count"),
            median_rent=("active_rent_usd", "median"),
            avg_ppsqm=("price_per_sqm", "mean"),
        )
        .sort_values("listings", ascending=False)
    )
    reliable = khan_stats[khan_stats["listings"] >= MIN_SAMPLE].copy()

    # ------------------------------------------------------------ KPI Strip
    render_kpi_row(
        [
            ("Active listings", f"{len(df):,}", f"{df['district_khan'].nunique()} of 14 districts", "blue"),
            ("Median rent", _money(univ["median"]) + "/mo", f"IQR {_money(univ['q1'])}–{_money(univ['q3'])}", "teal"),
            ("Average rent", _money(univ["mean"]) + "/mo", "Market mean", "blue"),
            ("Median price / m²", f"${df['price_per_sqm'].median():,.1f}", f"Avg area {df['area_sqm'].mean():,.0f} m²", "amber"),
            ("Budget share (<$300)", f"{budget_pct:.0f}%", f"{int((df['monthly_rent_usd'] < 300).sum())} listings", "teal"),
        ]
    )

    tabs = st.tabs(["Overview", "Districts", "Pricing & Size", "Map & Listings", "Data & Export"])

    # =========================================================== 1. OVERVIEW
    with tabs[0]:
        c1, c2 = st.columns([1.3, 1.0])

        ks = khan_stats.sort_values("listings", ascending=True).copy()
        ks["segment"] = np.where(ks["district_khan"].isin(PRIME_HUB_KHANS), "★ Prime hub", "Other district")
        ks["label"] = np.where(ks["district_khan"].isin(PRIME_HUB_KHANS), "★ " + ks["district_khan"], ks["district_khan"])
        fig_ov1 = px.bar(
            ks,
            x="listings",
            y="label",
            orientation="h",
            color="segment",
            text="listings",
            color_discrete_map={"★ Prime hub": FOCAL_BLUE, "Other district": MUTED_SLATE},
        )
        fig_ov1.update_traces(textposition="outside", cliponaxis=False)
        fig_ov1.update_xaxes(range=[0, float(ks["listings"].max()) * 1.16])
        apply_chart_anatomy(fig_ov1, x_title="Listings", y_title="", height=430)
        with c1:
            show_chart(fig_ov1, "ov1", title="Listings by district", subtitle="★ Highlights key commercial & residential hubs")

        pc = df["property_type"].value_counts().reset_index()
        pc.columns = ["property_type", "count"]
        fig_ov2 = px.pie(
            pc,
            names="property_type",
            values="count",
            hole=0.56,
            color="property_type",
            color_discrete_map=PROPERTY_TYPE_COLORS,
        )
        fig_ov2.update_traces(textposition="inside", textinfo="percent+label")
        apply_chart_anatomy(fig_ov2, height=430)
        with c2:
            show_chart(fig_ov2, "ov2", title="Market share by property type", subtitle="Share of active inventory")

        # Clean District Snapshot Table
        snap_tbl = khan_stats.copy()
        snap_tbl["vs. City Median"] = (snap_tbl["median_rent"] - city_med).apply(
            lambda v: f"▲ +${v:,.0f}" if v >= 0 else f"▼ -${abs(v):,.0f}"
        )
        snap_tbl["Median Rent"] = snap_tbl["median_rent"].apply(lambda v: f"${v:,.0f}")
        snap_tbl["Avg $/m²"] = snap_tbl["avg_ppsqm"].apply(lambda v: f"${v:,.1f}")
        snap_display = snap_tbl[["district_khan", "listings", "Median Rent", "Avg $/m²", "vs. City Median"]].rename(
            columns={"district_khan": "District", "listings": "Listings"}
        )
        with st.container(border=True, key="pp-card-ov3"):
            render_chart_header("District summary", f"Citywide median rent: {_money(city_med)}/mo")
            st.dataframe(snap_display, width="stretch", hide_index=True)

    # =========================================================== 2. DISTRICTS
    with tabs[1]:
        dev = reliable.copy()
        if dev.empty:
            with st.container(border=True, key="pp-card-dist1-empty"):
                render_chart_header(
                    f"Rent gap vs. city median ({_money(city_med)}/mo)",
                    f"Districts with {MIN_SAMPLE}+ listings",
                )
                st.info(f"No district has at least {MIN_SAMPLE} listings under the current filters.")
        else:
            dev["diff"] = (dev["median_rent"] - city_med).round(0)
            dev = dev.sort_values("diff")
            dev["dir"] = np.where(dev["diff"] >= 0, "▲ Above median", "▼ Below median")
            dev["lbl"] = dev["diff"].apply(lambda v: f"▲ +${v:,.0f}" if v >= 0 else f"▼ -${abs(v):,.0f}")

            fig_d1 = px.bar(
                dev,
                x="diff",
                y="district_khan",
                orientation="h",
                color="dir",
                text="lbl",
                color_discrete_map={"▲ Above median": POSITIVE_ACCENT, "▼ Below median": NEGATIVE_ACCENT},
            )
            fig_d1.add_vline(x=0, line_width=2, line_color="#0F172A")
            fig_d1.update_traces(textposition="outside", cliponaxis=False)
            min_d, max_d = min(float(dev["diff"].min()), -100.0), max(float(dev["diff"].max()), 100.0)
            fig_d1.update_xaxes(range=[min_d - max(abs(min_d) * 0.35, 160.0), max_d + max(abs(max_d) * 0.35, 160.0)])
            apply_chart_anatomy(fig_d1, x_title="Difference vs. city median ($/mo)", y_title="", height=410)
            show_chart(fig_d1, "dist1", title=f"Rent gap vs. city median ({_money(city_med)}/mo)", subtitle=f"Districts with {MIN_SAMPLE}+ listings")

        c1, c2 = st.columns(2)
        top7 = khan_stats.head(7)["district_khan"].tolist()
        grp = df[df["district_khan"].isin(top7)].groupby(["district_khan", "property_type"], as_index=False)["active_rent_usd"].median()
        fig_d2 = px.bar(
            grp,
            x="district_khan",
            y="active_rent_usd",
            color="property_type",
            barmode="group",
            color_discrete_map=PROPERTY_TYPE_COLORS,
            text_auto=".0f",
        )
        fig_d2.update_traces(textposition="outside", cliponaxis=False)
        fig_d2.update_xaxes(tickangle=-28)
        fig_d2.update_yaxes(range=[0, float(grp["active_rent_usd"].max()) * 1.18])
        apply_chart_anatomy(fig_d2, x_title="", y_title="Median rent ($)", height=400)
        with c1:
            show_chart(fig_d2, "dist2", title="Median rent by district & type", subtitle="Top 7 districts by supply")

        ct = pd.crosstab(df["district_khan"], df["furnishing_status"], normalize="index") * 100
        melt = ct.reset_index().melt(id_vars="district_khan", var_name="furnishing_status", value_name="pct")
        fig_d3 = px.bar(
            melt,
            x="district_khan",
            y="pct",
            color="furnishing_status",
            barmode="stack",
            color_discrete_map=FURNISHING_COLORS,
            category_orders={"furnishing_status": ["Unfurnished", "Semi-Furnished", "Fully Furnished"]},
        )
        fig_d3.update_xaxes(tickangle=-32)
        apply_chart_anatomy(fig_d3, x_title="", y_title="Share (%)", height=400)
        with c2:
            show_chart(fig_d3, "dist3", title="Furnishing mix by district", subtitle="Unfurnished → Semi → Fully furnished")

        mat = df.pivot_table(index="district_khan", columns="property_type", values="active_rent_usd", aggfunc="median").round(0)
        if not mat.empty:
            fig_d4 = px.imshow(mat, text_auto=True, color_continuous_scale="Blues", aspect="auto", labels={"color": "Median ($)"})
            apply_chart_anatomy(fig_d4, x_title="", y_title="", height=430, show_legend=False)
            show_chart(fig_d4, "dist4", title="Median rent matrix: district × property type", subtitle="Monthly rent ($ USD)")

    # =========================================================== 3. PRICING & SIZE
    with tabs[2]:
        rents = df["active_rent_usd"].dropna().astype(float)
        counts, edges = np.histogram(rents, bins=univ["sturges_k"])
        centers, bw = 0.5 * (edges[:-1] + edges[1:]), float(edges[1] - edges[0]) if len(edges) > 1 else 1.0
        fig_p1 = go.Figure(go.Bar(x=centers, y=counts, width=bw * 0.92, name="Listings", marker_color="#3B82F6", opacity=0.82))
        if len(rents) >= 3 and rents.nunique() > 1:
            try:
                grid = np.linspace(float(rents.min()), float(rents.max()), 200)
                fig_p1.add_trace(
                    go.Scatter(x=grid, y=stats.gaussian_kde(rents)(grid) * len(rents) * bw, mode="lines", name="Trend", line=dict(color="#1E3A8A", width=3))
                )
            except (np.linalg.LinAlgError, ValueError):
                pass
        fig_p1.add_vline(x=univ["median"], line_color="#059669", line_width=2)
        fig_p1.add_vline(x=univ["mean"], line_dash="dash", line_color="#DC2626", line_width=2)
        fig_p1.add_annotation(
            x=univ["median"], y=0.96, yref="paper", text=f"<b>Median {_money(univ['median'])}</b>",
            showarrow=False, xanchor="left", xshift=6, bgcolor="rgba(255,255,255,0.92)", bordercolor="#059669", font=dict(color="#065F46", size=11),
        )
        fig_p1.add_annotation(
            x=univ["mean"], y=0.82, yref="paper", text=f"<b>Average {_money(univ['mean'])}</b>",
            showarrow=False, xanchor="left", xshift=6, bgcolor="rgba(255,255,255,0.92)", bordercolor="#DC2626", font=dict(color="#991B1B", size=11),
        )
        apply_chart_anatomy(fig_p1, x_title=rent_axis, y_title="Listings", height=390)
        show_chart(fig_p1, "pr1", title="Monthly rent distribution", subtitle="Median vs. market average")

        c1, c2 = st.columns(2)
        t8 = khan_stats.head(8)["district_khan"].tolist()
        d8 = df[df["district_khan"].isin(t8)].copy()
        d8["grp"] = np.where(d8["district_khan"].isin(PRIME_HUB_KHANS), "★ Prime hub", "Other district")
        fig_p2 = px.box(
            d8,
            x="district_khan",
            y="active_rent_usd",
            color="grp",
            points="outliers",
            color_discrete_map={"★ Prime hub": FOCAL_BLUE, "Other district": MUTED_SLATE},
        )
        fig_p2.update_xaxes(tickangle=-28)
        apply_chart_anatomy(fig_p2, x_title="", y_title=rent_axis, height=400)
        with c1:
            show_chart(fig_p2, "pr2", title="Rent range by district", subtitle="Top 8 districts · middle 50% & high-end outliers")

        fig_p3 = px.violin(
            df,
            x="property_type",
            y="active_rent_usd",
            color="property_type",
            color_discrete_map=PROPERTY_TYPE_COLORS,
            box=True,
            points="all" if len(df) <= 500 else "outliers",
        )
        fig_p3.update_traces(spanmode="hard")
        fig_p3.update_yaxes(rangemode="nonnegative", range=[0, float(df["active_rent_usd"].max()) * 1.06])
        apply_chart_anatomy(fig_p3, x_title="", y_title=rent_axis, height=400, show_legend=False)
        with c2:
            show_chart(fig_p3, "pr3", title="Rent spread by property type", subtitle="Individual listings & price density")

        c3, c4 = st.columns(2)
        ols = run_ols_regression(df["area_sqm"], df["active_rent_usd"])
        fig_p4 = px.scatter(
            df,
            x="area_sqm",
            y="active_rent_usd",
            color="property_type",
            color_discrete_map=PROPERTY_TYPE_COLORS,
            hover_data=["district_khan", "bedrooms", "price_per_sqm"],
            opacity=0.8,
        )
        sub_sz = "Monthly rent vs. floor size"
        if ols and df["area_sqm"].nunique() > 1:
            xs = np.linspace(float(df["area_sqm"].min()), float(df["area_sqm"].max()), 100)
            fig_p4.add_trace(
                go.Scatter(x=xs, y=ols["intercept"] + ols["slope"] * xs, mode="lines", name="Trend", line=dict(color="#0F172A", width=2.2, dash="dash"))
            )
            sub_sz = f"Approx. +${ols['slope']:,.1f}/mo per additional m²" if ols["slope"] > 0 else sub_sz
        apply_chart_anatomy(fig_p4, x_title="Floor area (m²)", y_title=rent_axis, height=410)
        with c3:
            show_chart(fig_p4, "pr4", title="Floor area vs. monthly rent", subtitle=sub_sz)

        hier = df.groupby(["urban_zone", "district_khan", "property_type"], as_index=False).agg(
            listings=("listing_hash", "count"), median_rent=("active_rent_usd", "median")
        )
        fig_p5 = px.treemap(
            hier,
            path=["urban_zone", "district_khan", "property_type"],
            values="listings",
            color="median_rent",
            color_continuous_scale="Blues",
            labels={"median_rent": "Median ($)"},
        )
        apply_chart_anatomy(fig_p5, height=410, show_legend=False)
        with c4:
            show_chart(fig_p5, "pr5", title="Inventory hierarchy", subtitle="Size = supply · Shade = median rent")

    # =========================================================== 4. MAP & LISTINGS
    with tabs[3]:
        mp = df.groupby(["district_khan", "urban_zone", "latitude", "longitude"], as_index=False).agg(
            listings=("listing_hash", "count"),
            median_rent=("active_rent_usd", "median"),
            avg_ppsqm=("price_per_sqm", "mean"),
        )
        if not mp.empty:
            fig_m1 = px.scatter_map(
                mp,
                lat="latitude",
                lon="longitude",
                size="listings",
                color="median_rent",
                color_continuous_scale="YlOrRd",
                hover_name="district_khan",
                hover_data={"listings": True, "median_rent": ":.0f", "avg_ppsqm": ":.1f", "latitude": False, "longitude": False},
                labels={"median_rent": "Median ($)", "listings": "Listings", "avg_ppsqm": "Avg $/m²"},
                size_max=38,
                zoom=10.8,
                center={"lat": 11.565, "lon": 104.895},
                map_style="open-street-map",
            )
            apply_chart_anatomy(fig_m1, height=440, show_legend=False)
            show_chart(fig_m1, "map1", title="Phnom Penh rental map", subtitle="Circle size = supply · Colour = median monthly rent")

        tokens = _clean_keywords(df["amenities_text"])
        wc_col, kw_col = st.columns([1.2, 1.0])
        with wc_col:
            with st.container(border=True, key="pp-card-wc"):
                render_chart_header("Listing keywords", "Most frequent property features")
                if tokens:
                    st.image(_build_wordcloud_image(" ".join(tokens)), width="stretch")
                else:
                    st.info("No keywords for current filters.")
        with kw_col:
            top_kw = Counter(tokens).most_common(10)
            if top_kw:
                kw_df = pd.DataFrame(top_kw, columns=["keyword", "mentions"]).sort_values("mentions", ascending=True)
                fig_kw = px.bar(kw_df, x="mentions", y="keyword", orientation="h", text="mentions", color_discrete_sequence=[FOCAL_BLUE])
                fig_kw.update_traces(textposition="outside", cliponaxis=False)
                fig_kw.update_xaxes(range=[0, float(kw_df["mentions"].max()) * 1.2])
                apply_chart_anatomy(fig_kw, x_title="Mentions", y_title="", height=275, show_legend=False)
                show_chart(fig_kw, "kw", title="Top 10 listing keywords", subtitle="Feature frequency", interactive_bar=False)

        imgs = df[df["image_url"].fillna("").str.startswith(("http://", "https://"))].head(6)
        if not imgs.empty:
            render_chart_header("Featured live listings", "Recent verified properties from local portals")
            render_listing_grid(
                [
                    render_listing_card_html(
                        str(r["image_url"]),
                        str(r["listing_title"]),
                        str(r["district_khan"]),
                        str(r["property_type"]),
                        float(r["active_rent_usd"]),
                        float(r["area_sqm"]),
                        float(r["price_per_sqm"]),
                        str(r["furnishing_status"]),
                    )
                    for _, r in imgs.iterrows()
                ]
            )

    # =========================================================== 5. DATA & EXPORT
    with tabs[4]:
        tbls = get_powerbi_table_dict(ds)
        d1, d2, d3 = st.columns(3)
        d1.download_button(
            "⬇️ Filtered listings CSV",
            _df_to_csv_bytes(df),
            "phnom_penh_filtered_listings.csv",
            "text/csv",
            width="stretch",
        )
        d2.download_button(
            "⬇️ District summary CSV",
            _df_to_csv_bytes(tbls["vw_district_rent_summary"]),
            "phnom_penh_district_summary.csv",
            "text/csv",
            width="stretch",
        )
        d3.download_button(
            "⬇️ Full BI listings CSV",
            _df_to_csv_bytes(tbls["fact_rental_listings"]),
            "phnom_penh_bi_listings.csv",
            "text/csv",
            width="stretch",
        )

        biz_view = df[
            [
                "listing_title",
                "district_khan",
                "property_type",
                "furnishing_status",
                "active_rent_usd",
                "area_sqm",
                "price_per_sqm",
                "bedrooms",
                "affordability_tier",
                "source_name",
            ]
        ].rename(
            columns={
                "listing_title": "Listing",
                "district_khan": "District",
                "property_type": "Type",
                "furnishing_status": "Furnishing",
                "active_rent_usd": "Rent ($)",
                "area_sqm": "Area (m²)",
                "price_per_sqm": "$/m²",
                "bedrooms": "Beds",
                "affordability_tier": "Tier",
                "source_name": "Portal",
            }
        )
        with st.container(border=True, key="pp-card-data"):
            render_chart_header("Live rental inventory", f"{len(biz_view):,} filtered records ready for Excel or Power BI")
            st.dataframe(biz_view, width="stretch", hide_index=True)

    render_footer(portals, len(df), snapshot)


if __name__ == "__main__":
    main()
