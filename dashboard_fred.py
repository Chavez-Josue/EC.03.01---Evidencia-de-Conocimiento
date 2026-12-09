import os
from datetime import date, datetime

import matplotlib.pyplot as plt
import pandas as pd
import requests
import seaborn as sns
import streamlit as st

# ─── Configuración de página y paleta oficial del curso ────────────────
st.set_page_config(page_title="Tablero Económico FRED", layout="wide")

GRIS = "#B9C3D1"
AZUL = "#1C4C9A"
NARANJA = "#E69F00"
CIAN = "#56B4E9"
VERDE = "#009E73"
AZUL_SEC = "#0072B2"

sns.set_theme(style="whitegrid")
FRED_URL = "https://api.stlouisfed.org/fred/series/observations"


# ─── Lectura segura del token ──────────────────────────────────────────
def leer_api_key():
    try:
        if "fred_api_key" in st.secrets:
            return str(st.secrets["fred_api_key"]).strip()
    except Exception:
        pass
    if os.environ.get("FRED_API_KEY"):
        return os.environ["FRED_API_KEY"].strip()
    return None


API_KEY = leer_api_key()

if not API_KEY or API_KEY == "AQUI_VA_TU_TOKEN":
    st.error("Falta configurar la API Key de FRED en los secretos de la aplicación.")
    st.info(
        "En local: crea `.streamlit/secrets.toml` con `fred_api_key = \"tu-token\"`.\n\n"
        "En Streamlit Cloud: ve a Settings > Secrets y pega la misma línea."
    )
    st.stop()


# ─── Consulta con caché a la API de FRED ───────────────────────────────
@st.cache_data(ttl=3600, show_spinner=False)
def consultar_serie(series_id, inicio, fin, api_key):
    params = {
        "series_id": series_id,
        "api_key": api_key,
        "file_type": "json",
        "observation_start": inicio,
        "observation_end": fin,
    }
    respuesta = requests.get(FRED_URL, params=params, timeout=30)

    if respuesta.status_code == 400:
        raise ValueError(f"La API rechazó la consulta para {series_id}. Verifica el token o las fechas.")
    if respuesta.status_code == 429:
        raise PermissionError("Límite de peticiones de FRED alcanzado. Intenta de nuevo en unos minutos.")
    respuesta.raise_for_status()

    datos = respuesta.json()
    if "observations" not in datos:
        raise ValueError("La respuesta de FRED no contiene registros válidos.")

    df = pd.DataFrame(datos["observations"])[["date", "value"]]
    df["Fecha"] = pd.to_datetime(df["date"])
    faltantes = int((df["value"] == ".").sum())
    df[series_id] = pd.to_numeric(df["value"], errors="coerce")
    return df[["Fecha", series_id]], faltantes


# ─── Controles en la barra lateral (2 controles reales) ────────────────
with st.sidebar:
    st.header("Controles de filtrado")
    inicio = st.date_input("Fecha inicial", date(2000, 1, 1), min_value=date(1990, 1, 1), max_value=date.today())
    fin = st.date_input("Fecha final", date(2026, 10, 31), min_value=date(1990, 1, 2), max_value=date.today())

if inicio >= fin:
    st.error("La fecha inicial debe ser anterior a la fecha final.")
    st.stop()

with st.spinner("Consultando indicadores económicos en FRED..."):
    try:
        df_unrate, falt_unrate = consultar_serie("UNRATE", str(inicio), str(fin), API_KEY)
        df_cpi, falt_cpi = consultar_serie("CPIAUCSL", str(inicio), str(fin), API_KEY)
    except PermissionError as e:
        st.error(str(e))
        st.stop()
    except ValueError as e:
        st.warning(str(e))
        st.stop()
    except requests.exceptions.RequestException as e:
        st.error(f"No se pudo conectar con FRED: {e}")
        st.stop()

df = pd.merge(df_unrate, df_cpi, on="Fecha", how="inner")
limpio = df.dropna().sort_values("Fecha").copy()

if limpio.empty:
    st.warning("No hay datos disponibles en el rango de fechas seleccionado.")
    st.stop()

limpio["Anio"] = limpio["Fecha"].dt.year
limpio["Mes"] = limpio["Fecha"].dt.month

# Segundo control real: filtro por décadas / periodos históricos (3 a 12 grupos categóricos)
def clasificar_periodo(anio):
    if anio < 2008:
        return "2000-2007 (Pre-crisis)"
    elif anio < 2015:
        return "2008-2014 (Gran Recesión)"
    elif anio < 2020:
        return "2015-2019 (Expansión)"
    else:
        return "2020-2026 (Pandemia y Post)"

limpio["Periodo"] = limpio["Anio"].apply(clasificar_periodo)
periodos_disponibles = list(limpio["Periodo"].unique())

with st.sidebar:
    periodos_elegidos = st.multiselect(
        "Periodos económicos",
        options=periodos_disponibles,
        default=periodos_disponibles,
        help="Filtra los registros por etapa económica.",
    )
    st.divider()
    st.caption("Fuente: FRED (St. Louis Fed) · Series UNRATE y CPIAUCSL")

filtrado = limpio[limpio["Periodo"].isin(periodos_elegidos)].copy()

if filtrado.empty:
    st.warning("Selecciona al menos un periodo económico en la barra lateral para visualizar los datos.")
    st.stop()


# ─── Encabezado e Indicadores (st.metric) ──────────────────────────────
st.title("Mercado Laboral e Inflación en Estados Unidos (FRED)")
st.caption(
    f"Análisis de Desempleo (UNRATE) e Índice de Precios al Consumidor (CPIAUCSL) · "
    f"Actualizado el {datetime.now():%d/%m/%Y %H:%M}"
)

ult_u = filtrado["UNRATE"].iloc[-1]
ini_u = filtrado["UNRATE"].iloc[0]
ult_cpi = filtrado["CPIAUCSL"].iloc[-1]
ini_cpi = filtrado["CPIAUCSL"].iloc[0]

c1, c2, c3, c4 = st.columns(4)
c1.metric("Observaciones limpias", f"{len(filtrado):,}", f"{falt_unrate + falt_cpi} faltantes depurados")
c2.metric("Última tasa de desempleo", f"{ult_u:.1f} %", f"{ult_u - ini_u:+.1f} pts vs inicio", delta_color="inverse")
c3.metric("Último nivel de CPI", f"{ult_cpi:,.2f} pts", f"{(ult_cpi / ini_cpi - 1) * 100:+.1f} % acumulado")
c4.metric("Promedio de desempleo", f"{filtrado['UNRATE'].mean():.2f} %", f"Máx: {filtrado['UNRATE'].max():.1f} %")

st.divider()


# ─── Fila 1: Distribución y Comparación ────────────────────────────────
col1, col2 = st.columns(2)

with col1:
    st.subheader("El desempleo se concentra entre 3.5 % y 6 %, con picos atípicos")
    fig, ax = plt.subplots(figsize=(6, 3.6))
    sns.histplot(data=filtrado, x="UNRATE", bins=22, color=GRIS, edgecolor="white", ax=ax)
    media_u = filtrado["UNRATE"].mean()
    ax.axvline(media_u, color=AZUL, linewidth=2, linestyle="--", label=f"Promedio ({media_u:.2f} %)")
    ax.set_xlabel("Tasa de desempleo (%)")
    ax.set_ylabel("Frecuencia (meses)")
    ax.legend(frameon=False)
    st.pyplot(fig)

with col2:
    st.subheader("La Gran Recesión y la pandemia registraron el mayor desempleo medio")
    comp_periodo = filtrado.groupby("Periodo", as_index=False)["UNRATE"].mean()
    max_val = comp_periodo["UNRATE"].max()
    colores_bar = [AZUL if v == max_val else GRIS for v in comp_periodo["UNRATE"]]

    fig, ax = plt.subplots(figsize=(6, 3.6))
    ax.bar(comp_periodo["Periodo"], comp_periodo["UNRATE"], color=colores_bar)
    ax.set_xlabel("Etapa económica")
    ax.set_ylabel("Desempleo promedio (%)")
    plt.xticks(rotation=15, ha="right")
    st.pyplot(fig)


# ─── Fila 2: Relación y Evolución ──────────────────────────────────────
col3, col4 = st.columns(2)

with col3:
    st.subheader("El índice de precios siguió subiendo incluso con bajo desempleo")
    paleta_periodos = {
        "2000-2007 (Pre-crisis)": GRIS,
        "2008-2014 (Gran Recesión)": CIAN,
        "2015-2019 (Expansión)": VERDE,
        "2020-2026 (Pandemia y Post)": AZUL,
    }
    fig, ax = plt.subplots(figsize=(6, 3.6))
    for periodo, grupo in filtrado.groupby("Periodo"):
        ax.scatter(
            grupo["UNRATE"],
            grupo["CPIAUCSL"],
            label=periodo,
            color=paleta_periodos.get(periodo, NARANJA),
            alpha=0.8,
            s=38,
        )
    ax.set_xlabel("Tasa de desempleo (%)")
    ax.set_ylabel("Índice de Precios al Consumidor (puntos)")
    ax.legend(frameon=False, fontsize=8)
    st.pyplot(fig)

with col4:
    st.subheader("El CPI muestra un crecimiento continuo que se aceleró tras 2020")
    fig, ax = plt.subplots(figsize=(6, 3.6))
    ax.plot(filtrado["Fecha"], filtrado["CPIAUCSL"], color=AZUL, linewidth=2)
    ax.set_xlabel("Año de observación")
    ax.set_ylabel("Índice de Precios al Consumidor (puntos)")
    st.pyplot(fig)


# ─── Datos tabulados ───────────────────────────────────────────────────
with st.expander("Explorar tabla de datos limpios"):
    tabla = filtrado[["Fecha", "Periodo", "UNRATE", "CPIAUCSL"]].copy()
    tabla["Fecha"] = tabla["Fecha"].dt.strftime("%Y-%m-%d")
    st.dataframe(tabla, use_container_width=True)