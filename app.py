import io
import re
import subprocess

import pandas as pd
import plotly.express as px
import streamlit as st


# Настройки приложения

st.set_page_config(
    page_title="NYC Taxi Analytics",
    page_icon="🚕",
    layout="wide"
)

st.title("🚕 Аналитика поездок NYC Taxi")
st.caption(
    "Аналитическая панель на основе Apache Hadoop, Hive и Streamlit"
)


# Подключение к Hive через Beeline

def hive_query(sql):
    command = [
        "docker", "compose", "exec", "-T",
        "hive", "beeline",
        "-u", "jdbc:hive2://localhost:10000/default",
        "--silent=true",
        "--showHeader=true",
        "--outputformat=csv2",
        "-e", sql
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=300
    )

    if result.returncode != 0:
        raise RuntimeError(
            result.stderr or result.stdout or "Ошибка выполнения Hive-запроса"
        )

    lines = result.stdout.splitlines()

    # Ищем начало CSV, пропуская служебные сообщения Log4j.
    header_index = None

    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith(("taxi_type,", "year,")):
            header_index = i
            break

    if header_index is None:
        raise RuntimeError(
            "В выводе Beeline не найдена CSV-таблица. Вывод: "
            + result.stdout[-2000:]
        )

    csv_output = "\n".join(lines[header_index:])

    data = pd.read_csv(io.StringIO(csv_output))

    return data


# Загрузка подготовленных агрегированных таблиц

@st.cache_data(ttl=300)
def load_dashboard_data():

    overview = hive_query("""
        SELECT
            taxi_type AS taxi_type,
            total_trips AS total_trips,
            avg_fare AS avg_fare,
            avg_total AS avg_total,
            avg_tip AS avg_tip,
            avg_distance AS avg_distance,
            avg_duration AS avg_duration,
            avg_speed AS avg_speed
        FROM taxi_analytics.dashboard_overview
    """)

    monthly = hive_query("""
        SELECT
            year AS year,
            month AS month,
            taxi_type AS taxi_type,
            trips_count AS trips_count,
            avg_fare AS avg_fare,
            avg_total AS avg_total,
            avg_distance AS avg_distance,
            avg_duration AS avg_duration
        FROM taxi_analytics.dashboard_monthly
    """)

    payments = hive_query("""
        SELECT
            taxi_type AS taxi_type,
            payment_type AS payment_type,
            payments_count AS payments_count,
            avg_total AS avg_total,
            avg_tip AS avg_tip
        FROM taxi_analytics.dashboard_payments
    """)

    zones = hive_query("""
        SELECT
            taxi_type AS taxi_type,
            zone_type AS zone_type,
            zone_id AS zone_id,
            trips_count AS trips_count,
            avg_total AS avg_total
        FROM taxi_analytics.dashboard_zones
    """)

    quality = hive_query("""
        SELECT
            taxi_type AS taxi_type,
            total_trips AS total_trips,
            extreme_distance AS extreme_distance,
            extreme_duration AS extreme_duration,
            extreme_speed AS extreme_speed,
            extreme_tips AS extreme_tips,
            suspicious_dates AS suspicious_dates
        FROM taxi_analytics.dashboard_quality
    """)

    return overview, monthly, payments, zones, quality


# Вспомогательные функции

def weighted_average(data, column):
    values = data[column].dropna()

    if values.empty:
        return 0

    weights = data.loc[values.index, "total_trips"]

    if weights.sum() == 0:
        return 0

    return (values * weights).sum() / weights.sum()


def format_number(value):
    return f"{value:,.0f}".replace(",", " ")


def format_money(value):
    return f"${value:,.2f}"


# Загрузка данных
try:
    with st.spinner("Загружаем данные из Apache Hive..."):
        overview, monthly, payments, zones, quality = (
            load_dashboard_data()
        )

except Exception as error:
    st.error("Не удалось получить данные из Hive.")
    st.code(str(error))
    st.info(
        "Проверь, что Docker Desktop запущен, "
        "а контейнеры проекта работают."
    )
    st.stop()


if overview.empty:
    st.warning("Таблица dashboard_overview не содержит данных.")
    st.stop()


# Фильтр по типу такси

st.sidebar.header("Фильтры")

taxi_choice = st.sidebar.selectbox(
    "Тип такси",
    ["Все типы", "Yellow", "Green"]
)

if taxi_choice == "Все типы":
    selected_types = ["yellow", "green"]
else:
    selected_types = [taxi_choice.lower()]

overview_filtered = overview[
    overview["taxi_type"].isin(selected_types)
].copy()

monthly_filtered = monthly[
    monthly["taxi_type"].isin(selected_types)
].copy()

payments_filtered = payments[
    payments["taxi_type"].isin(selected_types)
].copy()

zones_filtered = zones[
    zones["taxi_type"].isin(selected_types)
].copy()

quality_filtered = quality[
    quality["taxi_type"].isin(selected_types)
].copy()


# Основные показатели

st.header("Основные показатели")

total_trips = overview_filtered["total_trips"].sum()

avg_fare = weighted_average(
    overview_filtered, "avg_fare"
)

avg_total = weighted_average(
    overview_filtered, "avg_total"
)

avg_distance = weighted_average(
    overview_filtered, "avg_distance"
)

avg_duration = weighted_average(
    overview_filtered, "avg_duration"
)

avg_tip = weighted_average(
    overview_filtered, "avg_tip"
)

col1, col2, col3 = st.columns(3)

col1.metric(
    "Всего поездок",
    format_number(total_trips)
)

col2.metric(
    "Средняя стоимость поездки",
    format_money(avg_total)
)

col3.metric(
    "Средняя стоимость тарифа",
    format_money(avg_fare)
)

col4, col5, col6 = st.columns(3)

col4.metric(
    "Среднее расстояние",
    f"{avg_distance:.2f} миль"
)

col5.metric(
    "Средняя длительность",
    f"{avg_duration:.2f} мин."
)

col6.metric(
    "Средние чаевые",
    format_money(avg_tip)
)


# Динамика поездок по месяцам

monthly_filtered["period"] = pd.to_datetime(
    monthly_filtered["year"].astype(str)
    + "-"
    + monthly_filtered["month"].astype(str).str.zfill(2)
    + "-01"
)

st.divider()
st.header("Динамика поездок")

col_yellow, col_green = st.columns(2)

for taxi_type, column, title in [
    ("yellow", col_yellow, "Yellow Taxi"),
    ("green", col_green, "Green Taxi")
]:
    taxi_monthly = monthly_filtered[
        monthly_filtered["taxi_type"] == taxi_type
    ].sort_values("period")

    with column:
        st.subheader(title)

        if not taxi_monthly.empty:
            fig_monthly = px.line(
                taxi_monthly,
                x="period",
                y="trips_count",
                markers=True,
                title=f"Количество поездок — {title}",
                labels={
                    "period": "Месяц",
                    "trips_count": "Количество поездок"
                }
            )

            fig_monthly.update_layout(
                yaxis_title="Количество поездок",
                xaxis_title="Месяц"
            )

            st.plotly_chart(
                fig_monthly,
                use_container_width=True
            )
        else:
            st.info("Нет данных для выбранного типа такси.")


# Сравнение средней стоимости поездки

st.header("Стоимость поездок")

fig_fare = px.bar(
    monthly_filtered,
    x="period",
    y="avg_total",
    color="taxi_type",
    barmode="group",
    title="Средняя итоговая стоимость поездки по месяцам",
    labels={
        "period": "Месяц",
        "avg_total": "Средняя стоимость, $",
        "taxi_type": "Тип такси"
    }
)

st.plotly_chart(
    fig_fare,
    use_container_width=True
)


# Пояснение об отсутствии данных Yellow Taxi
if "yellow" in selected_types:
    yellow_summer = monthly[
        (monthly["taxi_type"] == "yellow")
        & (monthly["year"] == 2025)
        & (monthly["month"].isin([6, 7]))
    ]

    if yellow_summer.empty or len(yellow_summer) < 2:
        st.info(
            "В исходном наборе данных отсутствуют записи Yellow Taxi "
            "за июнь и/или июль 2025 года. Поэтому значения на графике "
            "не отображаются — нулевые значения не подставляются."
        )


# Способы оплаты

st.divider()
st.header("Способы оплаты")

payment_names = {
    0: "Не указан",
    1: "Банковская карта",
    2: "Наличные",
    3: "Без оплаты",
    4: "Оспаривание платежа",
    5: "Код 5"
}

payments_filtered["payment_name"] = (
    payments_filtered["payment_type"]
    .map(payment_names)
    .fillna("Другой код")
)

payment_summary = (
    payments_filtered
    .groupby("payment_name", as_index=False)["payments_count"]
    .sum()
)

if not payment_summary.empty:
    fig_payment = px.pie(
        payment_summary,
        names="payment_name",
        values="payments_count",
        hole=0.45,
        title="Распределение поездок по способам оплаты"
    )

    st.plotly_chart(
        fig_payment,
        use_container_width=True
    )


# Популярные зоны высадки

st.divider()
st.header("Популярные зоны высадки")

zone_summary = zones_filtered[
    zones_filtered["zone_type"] == "dropoff"
].copy()

# Рассчитываем среднюю стоимость по зоне с учётом
# количества поездок каждого типа такси.
zone_summary["weighted_total"] = (
    zone_summary["avg_total"] * zone_summary["trips_count"]
)

zone_summary = (
    zone_summary
    .groupby("zone_id", as_index=False)
    .agg(
        weighted_total=("weighted_total", "sum"),
        trips_count=("trips_count", "sum")
    )
)

zone_summary["avg_total"] = (
    zone_summary["weighted_total"] / zone_summary["trips_count"]
)

zone_summary = zone_summary.sort_values("zone_id")
zone_summary["zone_id"] = zone_summary["zone_id"].astype(str)

if not zone_summary.empty:
    fig_zones = px.bar(
        zone_summary,
        x="zone_id",
        y="avg_total",
        title="Средняя стоимость поездки по зонам высадки",
        labels={
            "zone_id": "ID зоны высадки",
            "avg_total": "Средняя стоимость поездки, $"
        },
        hover_data={
            "trips_count": ":,",
            "avg_total": ":.2f"
        }
    )

    fig_zones.update_layout(
        xaxis_title="ID зоны высадки",
        yaxis_title="Средняя стоимость, $",
        xaxis={
            "type": "category",
            "tickmode": "array",
            "tickvals": zone_summary["zone_id"].tolist(),
            "ticktext": zone_summary["zone_id"].tolist(),
            "tickangle": -90
        },
        height=650
    )

    st.plotly_chart(
        fig_zones,
        use_container_width=True
    )
else:
    st.info("Нет данных по зонам высадки.")


# Качество данных

st.divider()
st.header("Качество данных")

quality_columns = {
    "extreme_distance": "Расстояние более 100 миль",
    "extreme_duration": "Длительность более 180 минут",
    "extreme_speed": "Скорость более 60 миль/ч",
    "extreme_tips": "Чаевые более $50",
    "suspicious_dates": "Подозрительные даты"
}

quality_chart_data = quality_filtered[
    ["taxi_type"] + list(quality_columns.keys())
].melt(
    id_vars="taxi_type",
    var_name="metric",
    value_name="records_count"
)

quality_chart_data["metric"] = (
    quality_chart_data["metric"].map(quality_columns)
)

fig_quality = px.bar(
    quality_chart_data,
    x="metric",
    y="records_count",
    color="taxi_type",
    barmode="group",
    title="Количество подозрительных записей",
    labels={
        "metric": "Тип проверки",
        "records_count": "Количество записей",
        "taxi_type": "Тип такси"
    }
)

st.plotly_chart(
    fig_quality,
    use_container_width=True
)


st.subheader("Подробные показатели качества")

quality_display = quality_filtered.rename(
    columns={
        "taxi_type": "Тип такси",
        "total_trips": "Всего поездок",
        "extreme_distance": "Расстояние > 100 миль",
        "extreme_duration": "Длительность > 180 мин.",
        "extreme_speed": "Скорость > 60 миль/ч",
        "extreme_tips": "Чаевые > $50",
        "suspicious_dates": "Подозрительные даты"
    }
)

st.dataframe(
    quality_display,
    use_container_width=True,
    hide_index=True
)


st.divider()

st.caption(
    "Проект по дисциплине «Большие данные» | "
    "Apache Hadoop • HDFS • Apache Kafka • Apache Hive • Streamlit"
)

st.caption(
    "Источник данных: NYC Taxi Trip Records, 2025–2026. "
    "Аналитика построена на подготовленных агрегированных таблицах Hive."
)
