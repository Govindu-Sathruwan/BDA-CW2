import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st
from azure.cosmos import CosmosClient

st.set_page_config(page_title="GlobalMart Electronics Dashboard", layout="wide")
st.markdown(
    """
    <style>
    [data-testid="stAppViewContainer"] {
        background:
            linear-gradient(rgba(5, 12, 24, 0.42), rgba(5, 12, 24, 0.52)),
            url("https://img.magnific.com/free-vector/abstract-big-data-digital-technology-background-design_1017-22920.jpg?semt=ais_hybrid&w=740&q=80");
        background-size: cover;
        background-position: center;
        background-attachment: fixed;
    }
    [data-testid="stSidebar"] {
        background-color: rgba(5, 12, 24, 0.68);
    }
    </style>
    """,
    unsafe_allow_html=True,
)
st.title("GlobalMart Electronics Sales — Serving Dashboard")

@st.cache_data(ttl=300)
def load_cosmos_data():
    endpoint = os.environ.get("COSMOS_ENDPOINT")
    key = os.environ.get("COSMOS_KEY")
    if not endpoint or not key:
        raise RuntimeError(
            "COSMOS_ENDPOINT and COSMOS_KEY must be set as environment variables."
        )

    client = CosmosClient(endpoint, credential=key)
    container = client.get_database_client("globalmart_db").get_container_client("products_odd")
    query = "SELECT c.id, c.product_id, c.category, c.primary_metric, c.secondary_metric, c.target_label FROM c"
    items = list(container.query_items(query=query, enable_cross_partition_query=True))
    return pd.DataFrame(items)

@st.cache_data(ttl=300)
def load_gold_parquet_data():
    gold_dir = Path(__file__).resolve().parent / "gold_data"
    parquet_files = sorted(gold_dir.glob("*.parquet"))
    if not parquet_files:
        raise FileNotFoundError(f"No Gold Parquet files found in {gold_dir}.")

    gold_df = pd.concat(
        [pd.read_parquet(path) for path in parquet_files],
        ignore_index=True,
    )
    column_mapping = {
        "avg_price_usd": "primary_metric",
        "avg_satisfaction_1_to_5": "secondary_metric",
        "positive_purchase_intent_rate": "target_label",
    }
    gold_df = gold_df.rename(columns=column_mapping)
    required_columns = {
        "category",
        "product_id",
        "primary_metric",
        "secondary_metric",
        "target_label",
        "record_count",
    }
    missing_columns = required_columns.difference(gold_df.columns)
    if missing_columns:
        raise ValueError(
            "Gold Parquet data is missing required columns: "
            + ", ".join(sorted(missing_columns))
        )

    gold_df = gold_df.drop_duplicates(subset=["category", "product_id"])
    gold_df["id"] = gold_df["product_id"].astype(str)
    return gold_df

def weighted_average(data, metric):
    valid = data.dropna(subset=[metric, "record_count"])
    total_weight = valid["record_count"].sum()
    if total_weight <= 0:
        return float("nan")
    return float((valid[metric] * valid["record_count"]).sum() / total_weight)

cosmos_error = None
try:
    df = load_cosmos_data()
    is_gold_data = False
    data_source = "Live data served from Azure Cosmos DB (globalmart_db / products_odd)"
except Exception as exc:
    cosmos_error = exc
    try:
        df = load_gold_parquet_data()
        is_gold_data = True
        data_source = "Exported Gold Parquet Data"
    except Exception as parquet_exc:
        st.error("Unable to load data from Cosmos DB or the Gold Parquet backup.")
        st.caption(f"Cosmos DB: {cosmos_error}")
        st.caption(f"Gold Parquet: {parquet_exc}")
        st.stop()

st.caption(data_source)
if is_gold_data:
    st.warning("Cosmos DB is unavailable; displaying the exported Gold Parquet backup.")

if not df.empty:
    df["primary_metric"] = pd.to_numeric(df["primary_metric"], errors="coerce")
    df["secondary_metric"] = pd.to_numeric(df["secondary_metric"], errors="coerce")
    df["target_label"] = pd.to_numeric(df["target_label"], errors="coerce")
    df["category"] = df["category"].fillna("Unknown").astype(str)
    df["product_id"] = df["product_id"].fillna("Unknown").astype(str)
    if "record_count" in df:
        df["record_count"] = pd.to_numeric(
            df["record_count"], errors="coerce"
        ).fillna(1)
    else:
        df["record_count"] = 1

if df.empty:
    st.warning(f"No records found in {data_source}.")
    st.stop()

# Sidebar filters
st.sidebar.header("Filters")
categories = ["All"] + sorted(df["category"].dropna().unique().tolist())
selected_cat = st.sidebar.selectbox("Category", categories, key="category_filter")

valid_satisfaction = df["secondary_metric"].dropna()
if valid_satisfaction.empty:
    st.error("No valid satisfaction values are available.")
    st.stop()

min_sat = max(1.0, float(valid_satisfaction.min()))
max_sat = min(5.0, float(valid_satisfaction.max()))
if min_sat == max_sat:
    sat_range = (min_sat, max_sat)
else:
    sat_range = st.sidebar.slider(
        "Customer Satisfaction (1–5)",
        min_value=min_sat,
        max_value=max_sat,
        value=(min_sat, max_sat),
        step=0.1,
        key="satisfaction_filter",
    )

def reset_filters():
    st.session_state.category_filter = "All"
    st.session_state.satisfaction_filter = (min_sat, max_sat)
    st.session_state.product_search = ""
    st.session_state.intent_filter = "All"

search_term = st.sidebar.text_input(
    "Search product ID",
    placeholder="e.g. P10001",
    key="product_search",
)

if is_gold_data:
    intent_option = "All"
    st.sidebar.caption(
        "The Gold export contains aggregated intent rates, not binary labels."
    )
else:
    intent_option = st.sidebar.selectbox(
        "Purchase Intent",
        ["All", "Purchase", "No purchase"],
        key="intent_filter",
    )

st.sidebar.button("Reset filters", on_click=reset_filters)

if st.sidebar.button("Refresh data"):
    load_cosmos_data.clear()
    load_gold_parquet_data.clear()
    st.rerun()

filtered_df = df.copy()
if selected_cat != "All":
    filtered_df = filtered_df[filtered_df["category"] == selected_cat]
filtered_df = filtered_df[
    filtered_df["secondary_metric"].notna() &
    (filtered_df["secondary_metric"] >= sat_range[0]) &
    (filtered_df["secondary_metric"] <= sat_range[1])
]
if search_term:
    filtered_df = filtered_df[
        filtered_df["product_id"].str.contains(search_term.strip(), case=False, na=False)
    ]

intent_chart_df = filtered_df.copy()
if intent_option != "All":
    intent_value = 1 if intent_option == "Purchase" else 0
    filtered_df = filtered_df[filtered_df["target_label"] == intent_value]

# KPI Row
col1, col2, col3, col4 = st.columns(4)
col1.metric("Records Shown", f"{len(filtered_df):,}")
valid_prices = filtered_df["primary_metric"].dropna()
valid_ratings = filtered_df["secondary_metric"].dropna()
valid_intent = filtered_df["target_label"].dropna()
average_price = weighted_average(filtered_df, "primary_metric")
average_satisfaction = weighted_average(filtered_df, "secondary_metric")
purchase_intent_rate = weighted_average(filtered_df, "target_label")
col2.metric(
    "Avg Price (USD)",
    f"${average_price:,.2f}" if not valid_prices.empty else "N/A",
)
col3.metric(
    "Avg Satisfaction",
    f"{average_satisfaction:.2f} / 5" if not valid_ratings.empty else "N/A",
)
col4.metric(
    "Purchase Intent Rate",
    f"{purchase_intent_rate * 100:.1f}%" if not valid_intent.empty else "N/A",
)

st.divider()

if filtered_df.empty:
    st.info("No records match the selected filters.")
    st.stop()

# Charts
c1, c2 = st.columns(2)
with c1:
    st.subheader("Average Price by Category")
    bar_df = (
        filtered_df.dropna(subset=["primary_metric"])
        .assign(weighted_price=lambda data: data["primary_metric"] * data["record_count"])
        .groupby("category", as_index=False)
        .agg(
            weighted_price=("weighted_price", "sum"),
            record_count=("record_count", "sum"),
        )
        .assign(primary_metric=lambda data: data["weighted_price"] / data["record_count"])
        .sort_values("primary_metric", ascending=False)
    )
    fig_bar = px.bar(bar_df, x="category", y="primary_metric", color="category",
                     labels={"primary_metric": "Avg Price (USD)", "category": "Category"},
                     template="plotly_white")
    fig_bar.update_layout(showlegend=False, xaxis_tickangle=-30)
    fig_bar.update_traces(
        hovertemplate="Category: %{x}<br>Avg price: $%{y:,.2f}<extra></extra>"
    )
    st.plotly_chart(fig_bar, use_container_width=True, key="price_by_category")

with c2:
    st.subheader("Price vs. Customer Satisfaction")
    intent_field_label = "Purchase Intent Rate" if is_gold_data else "Purchase Intent"
    fig_scatter = px.scatter(
        filtered_df, x="primary_metric", y="secondary_metric", color="category",
        hover_data=["product_id", "target_label"],
        labels={
            "primary_metric": "Price (USD)",
            "secondary_metric": "Satisfaction (1–5)",
            "target_label": intent_field_label,
        },
        template="plotly_white",
        opacity=0.75,
    )
    fig_scatter.update_layout(legend_title_text="Category")
    fig_scatter.update_traces(
        hovertemplate=(
            "Product: %{customdata[0]}<br>"
            "Price: $%{x:,.2f}<br>"
            "Satisfaction: %{y:.1f}<br>"
            "Purchase Intent: %{customdata[1]}"
            "<extra></extra>"
        )
    )
    st.plotly_chart(fig_scatter, use_container_width=True, key="price_satisfaction")

st.divider()
st.subheader("Customer Satisfaction Distribution")
st.caption(
    "Distribution of the selected records on the 1–5 satisfaction scale. "
    "The sidebar satisfaction range also filters this chart."
)
if is_gold_data:
    st.caption("Gold rows are category-product aggregates; this shows product-level mean satisfaction.")
fig_satisfaction = px.histogram(
    filtered_df.dropna(subset=["secondary_metric"]),
    x="secondary_metric",
    color="category",
    nbins=20,
    labels={
        "secondary_metric": "Customer Satisfaction (1–5)",
        "count": "Number of records",
        "category": "Category",
    },
    template="plotly_white",
    barmode="overlay",
    opacity=0.75,
)
fig_satisfaction.update_xaxes(range=[1, 5], dtick=1)
fig_satisfaction.update_layout(
    yaxis_title="Number of products" if is_gold_data else "Number of records"
)
st.plotly_chart(
    fig_satisfaction,
    use_container_width=True,
    key="satisfaction_distribution",
)

c3, c4 = st.columns(2)
with c3:
    st.subheader("Price Distribution by Category")
    if is_gold_data:
        st.caption("Gold rows show category-product average prices.")
    price_distribution_df = filtered_df.dropna(subset=["primary_metric"])
    if price_distribution_df.empty:
        st.info("No valid prices are available for the selected filters.")
    else:
        fig_price_distribution = px.box(
            price_distribution_df,
            x="category",
            y="primary_metric",
            color="category",
            points="outliers",
            labels={
                "category": "Category",
                "primary_metric": "Price (USD)",
            },
            template="plotly_white",
        )
        fig_price_distribution.update_layout(
            showlegend=False,
            xaxis_tickangle=-30,
            yaxis_title="Price (USD)",
        )
        st.plotly_chart(
            fig_price_distribution,
            use_container_width=True,
            key="price_distribution",
        )

with c4:
    st.subheader("Purchase Intent Rate by Category")
    intent_rate_df = (
        intent_chart_df.dropna(subset=["target_label"])
        .assign(
            weighted_intent=lambda data: data["target_label"] * data["record_count"]
        )
        .groupby("category", as_index=False)
        .agg(
            weighted_intent=("weighted_intent", "sum"),
            record_count=("record_count", "sum"),
        )
        .assign(
            purchase_intent_rate=lambda data: (
                data["weighted_intent"] / data["record_count"]
            )
        )
    )
    if intent_rate_df.empty:
        st.info("No valid purchase-intent labels are available for the selected filters.")
    else:
        intent_rate_df["purchase_intent_rate"] *= 100
        fig_intent_rate = px.bar(
            intent_rate_df.sort_values("purchase_intent_rate", ascending=False),
            x="category",
            y="purchase_intent_rate",
            color="category",
            labels={
                "category": "Category",
                "purchase_intent_rate": "Purchase intent rate (%)",
            },
            template="plotly_white",
        )
        fig_intent_rate.update_layout(
            showlegend=False,
            xaxis_tickangle=-30,
            yaxis_title="Purchase intent rate (%)",
        )
        fig_intent_rate.update_yaxes(ticksuffix="%", range=[0, 100])
        st.plotly_chart(
            fig_intent_rate,
            use_container_width=True,
            key="purchase_intent_by_category",
        )

st.subheader("10 Lowest-Rated Products")
st.caption("Mean customer satisfaction per product, shown on the 1–5 scale.")
lowest_rated_df = (
    filtered_df.dropna(subset=["secondary_metric"])
    .assign(
        weighted_satisfaction=lambda data: (
            data["secondary_metric"] * data["record_count"]
        )
    )
    .groupby(["product_id", "category"], as_index=False)
    .agg(
        weighted_satisfaction=("weighted_satisfaction", "sum"),
        record_count=("record_count", "sum"),
    )
    .assign(
        mean_satisfaction=lambda data: (
            data["weighted_satisfaction"] / data["record_count"]
        )
    )
    .drop(columns=["weighted_satisfaction"])
    .sort_values(["mean_satisfaction", "product_id"], ascending=[True, True])
    .head(10)
)
if lowest_rated_df.empty:
    st.info("No rated products are available for the selected filters.")
else:
    lowest_rated_df["product_label"] = (
        lowest_rated_df["product_id"] + " (" + lowest_rated_df["category"] + ")"
    )
    fig_lowest_rated = px.bar(
        lowest_rated_df.sort_values("mean_satisfaction", ascending=True),
        x="mean_satisfaction",
        y="product_label",
        color="category",
        text="mean_satisfaction",
        orientation="h",
        hover_data={"record_count": True, "category": True, "product_id": False},
        labels={
            "mean_satisfaction": "Mean Customer Satisfaction (1–5)",
            "product_label": "Product",
            "record_count": "Records averaged",
            "category": "Category",
        },
        template="plotly_white",
    )
    fig_lowest_rated.update_traces(
        texttemplate="%{x:.1f} / 5",
        textposition="outside",
        cliponaxis=False,
    )
    fig_lowest_rated.update_xaxes(range=[0, 5], dtick=1)
    fig_lowest_rated.update_yaxes(autorange="reversed")
    st.plotly_chart(
        fig_lowest_rated,
        use_container_width=True,
        key="lowest_rated_products",
    )

# Raw data preview
st.subheader("Filtered Records")
row_unit = "products" if is_gold_data else "records"
st.caption(f"{len(filtered_df):,} {row_unit} match the current filters.")

if is_gold_data:
    display_df = filtered_df.rename(columns={
        "primary_metric": "Price (USD)",
        "secondary_metric": "Satisfaction",
        "target_label": "Purchase Intent Rate (%)",
    })
    display_df["Purchase Intent Rate (%)"] *= 100
    intent_column_config = {
        "Purchase Intent Rate (%)": st.column_config.NumberColumn(format="%.1f%%")
    }
else:
    display_df = filtered_df.rename(columns={
        "primary_metric": "Price (USD)",
        "secondary_metric": "Satisfaction",
        "target_label": "Purchase Intent",
    })
    intent_column_config = {
        "Purchase Intent": st.column_config.SelectboxColumn(
            options=[0, 1],
            format_func=lambda value: "Purchase" if value == 1 else "No purchase",
        )
    }

st.dataframe(
    display_df,
    use_container_width=True,
    hide_index=True,
    column_config={
        "Price (USD)": st.column_config.NumberColumn(format="$%.2f"),
        "Satisfaction": st.column_config.NumberColumn(format="%.1f"),
        **intent_column_config,
    },
)

csv_data = display_df.to_csv(index=False).encode("utf-8")
st.download_button(
    "Download filtered data",
    data=csv_data,
    file_name="globalmart_filtered_records.csv",
    mime="text/csv",
)