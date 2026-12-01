import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import requests
import plotly.graph_objects as go
from plotly.subplots import make_subplots

st.set_page_config(page_title="Moj Burzovni Skener v3.1", page_icon="📈", layout="wide")

GOOGLE_SHEET_CSV_URL = "https://docs.google.com/spreadsheets/d/e/2PACX-1vSjoPeOybQhBkVKtTdntLr6l5gihwf6bkHRA1CPXWNIvm6Q81UpAQ1T41PK4VIY4M7sZI1ptUXvXgoE/pub?gid=0&single=true&output=csv"

DEFAULT_PEERS = {
    "AAPL": ["MSFT", "GOOGL", "SONY", "DELL", "HPQ"],
    "MSFT": ["GOOGL", "AMZN", "ORCL", "CRM", "SAP"],
    "META": ["GOOGL", "SNAP", "PINS", "RDDT", "SPOT"],
    "SNAP": ["META", "PINS", "RDDT", "GOOGL", "SPOT"],
    "NESN.SW": ["UL", "BN.PA", "MDLZ", "KHC", "PEP"],
    "3690.HK": ["BABA", "JD", "PDD", "DASH", "GRAB"],
    "INTC": ["AMD", "NVDA", "TSM", "QCOM", "AVGO"],
    "HEN3.DE": ["PG", "UL", "RKT.L", "BEI.DE", "MMM"],
    "PYPL": ["ADYEN.AS", "XYZ", "FI", "GPN", "V"],
    "IBM": ["ACN", "ORCL", "SAP", "HPE", "CTSH"],
    "KHC": ["GIS", "MDLZ", "CAG", "CPB", "NESN.SW"],
    "NKE": ["ADS.DE", "LULU", "PUM.DE", "ONON", "UAA"],
    "CSIQ": ["FSLR", "JKS", "ENPH", "SEDG", "RUN"],
    "MCD": ["YUM", "QSR", "SBUX", "CMG", "WEN"],
    "AWR": ["AWK", "WTRG", "CWT", "SJW", "MSEX"],
    "NOW": ["CRM", "WDAY", "ORCL", "SAP", "TEAM"],
    "PZZA": ["DPZ", "YUM", "QSR", "WEN", "CMG"],
    "NOVO-B.CO": ["LLY", "NVS", "SNY", "PFE", "AZN"],
    "YPF": ["PBR", "EC", "VIST", "XOM", "CVX"]
}

@st.cache_data(ttl=60)
def ucitaj_tickere_iz_sheeta():
    try:
        df_sheet = pd.read_csv(GOOGLE_SHEET_CSV_URL)
        if not df_sheet.empty:
            stupac = df_sheet.iloc[:, 0].dropna().astype(str).str.strip().str.upper()
            lista = [t for t in stupac.tolist() if t and t != "TICKER"]
            # Ukloni duplikate uz očuvanje redoslijeda
            return list(dict.fromkeys(lista))
    except Exception:
        pass
    return list(DEFAULT_PEERS.keys())

if "tickers" not in st.session_state:
    st.session_state.tickers = ucitaj_tickere_iz_sheeta()
if "zadnja_poruka" not in st.session_state:
    st.session_state.zadnja_poruka = ""

# --- BOČNI IZBORNIK ---
with st.sidebar:
    st.header("⚙️ Postavke i Google Baza")
    if st.button("📥 Učitaj najnovije iz Google Sheetsa"):
        ucitaj_tickere_iz_sheeta.clear()
        st.session_state.tickers = ucitaj_tickere_iz_sheeta()
        st.session_state.zadnja_poruka = f"✅ Učitano {len(st.session_state.tickers)} dionica iz Google Sheetsa."
        st.rerun()

    st.caption("💡 Za trajno dodavanje ili brisanje dionica, uredi svoj Google Sheet i klikni gumb iznad.")

    with st.form("dodaj_ticker_form", clear_on_submit=True):
        novi_ticker = st.text_input("Brzi test tickera (privremeno):").upper().strip()
        dodano = st.form_submit_button("➕ Dodaj privremeno")
        if dodano and novi_ticker:
            if novi_ticker not in st.session_state.tickers:
                st.session_state.tickers.append(novi_ticker)
                st.session_state.zadnja_poruka = f"✅ Privremeno dodan: {novi_ticker}"
                st.rerun()
            else:
                st.session_state.zadnja_poruka = f"ℹ️ {novi_ticker} je već na listi."

    if st.session_state.zadnja_poruka:
        st.success(st.session_state.zadnja_poruka)

    st.divider()
    st.subheader("Parametri za DCF (Fer vrijednost)")
    discount_rate = st.slider("Očekivani godišnji prinos (%)", 6.0, 15.0, 10.0, 0.5) / 100
    terminal_mult = st.slider("Izlazni multiplikator (P/FCF za 5 god.)", 10, 25, 15, 1)
    mos_target = st.slider("Tražena margina sigurnosti (%)", 10, 40, 15, 5) / 100

    st.divider()
    ukloni = st.selectbox("Privremeno sakrij ticker:", ["Odaberi..."] + st.session_state.tickers)
    if st.button("🗑️ Sakrij") and ukloni != "Odaberi...":
        st.session_state.tickers.remove(ukloni)
        st.session_state.zadnja_poruka = f"🗑️ Sakriven: {ukloni}"
        st.rerun()

# --- POMOĆNE FUNKCIJE ---
@st.cache_data(ttl=86400)
def dohvati_tecaj(iz_valute, u_valutu):
    if not iz_valute or not u_valutu or iz_valute == u_valutu:
        return 1.0
    try:
        par = f"{iz_valute}{u_valutu}=X"
        hist = yf.Ticker(par).history(period="5d")
        if not hist.empty:
            return float(hist["Close"].iloc[-1])
    except Exception:
        pass
    return 1.0

def uzmi_stavku(df, nazivi, kolona=0):
    if df is None or df.empty or kolona >= len(df.columns):
        return None
    for naziv in nazivi:
        if naziv in df.index:
            val = df.loc[naziv].iloc[kolona]
            if pd.notna(val):
                return float(val)
    return None

def dohvati_prosjecni_fcf(cf, info_fcf):
    # Uzima prosjek zadnje 3 godine iz godišnjeg izvještaja (stabilnije od 1 kvartala)
    if cf is not None and not cf.empty:
        if "Free Cash Flow" in cf.index:
            vals = cf.loc["Free Cash Flow"].dropna().iloc[:3]
            if len(vals) > 0:
                return float(vals.mean())
        ocf_row = None
        for n in ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"]:
            if n in cf.index:
                ocf_row = cf.loc[n]
                break
        capex_row = cf.loc["Capital Expenditure"] if "Capital Expenditure" in cf.index else None
        if ocf_row is not None and capex_row is not None:
            fcf_calc = (ocf_row - capex_row.abs()).dropna().iloc[:3]
            if len(fcf_calc) > 0:
                return float(fcf_calc.mean())
    return float(info_fcf) if info_fcf else None

def izracunaj_rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    rs
