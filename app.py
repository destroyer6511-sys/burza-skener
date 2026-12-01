import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

st.set_page_config(page_title="Moj Burzovni Skener", page_icon="📈", layout="wide")

# Početna baza tvojih 12 dionica i njihovih 5 konkurenata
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
    "KHC": ["GIS", "K", "CAG", "CPB", "NESN.SW"],
    "NKE": ["ADS.DE", "LULU", "PUM.DE", "ONON", "UAA"]
}

if "tickers" not in st.session_state:
    st.session_state.tickers = list(DEFAULT_PEERS.keys())

# Bočni izbornik za upravljanje dionicama i parametrima
with st.sidebar:
    st.header("⚙️ Postavke i Baza")
    novi_ticker = st.text_input("Dodaj novi ticker (npr. TSLA, NVDA):").upper().strip()
    if st.button("➕ Dodaj u bazu"):
        if novi_ticker and novi_ticker not in st.session_state.tickers:
            st.session_state.tickers.append(novi_ticker)
            st.success(f"Dodan {novi_ticker}")
            st.rerun()

    st.divider()
    st.subheader("Parametri za DCF (Fer vrijednost)")
    discount_rate = st.slider("Očekivani godišnji prinos (%)", 6.0, 15.0, 10.0, 0.5) / 100
    terminal_mult = st.slider("Izlazni multiplikator (P/FCF za 5 god.)", 10, 25, 15, 1)

    st.divider()
    ukloni = st.selectbox("Ukloni ticker iz baze:", ["Odaberi..."] + st.session_state.tickers)
    if st.button("🗑️ Ukloni") and ukloni != "Odaberi...":
        st.session_state.tickers.remove(ukloni)
        st.rerun()

@st.cache_data(ttl=3600)
def dohvati_podatke(symbol, r_rate, t_mult):
    try:
        t = yf.Ticker(symbol)
        info = t.info
        cijena = info.get("currentPrice") or info.get("regularMarketPrice")
        if not cijena:
            hist = t.history(period="5d")
            cijena = hist["Close"].iloc[-1] if not hist.empty else None

        naziv = info.get("shortName", symbol)
        valuta = info.get("currency", "USD")
        pe = info.get("trailingPE")
        fwd_pe = info.get("forwardPE")
        fcf = info.get("freeCashflow")
        shares = info.get("sharesOutstanding")
        cash = info.get("totalCash", 0) or 0
        debt = info.get("totalDebt", 0) or 0
        rev_growth = info.get("revenueGrowth")
        op_margin = info.get("operatingMargins")
        debt_to_eq = info.get("debtToEquity")
        current_ratio = info.get("currentRatio")
        roe = info.get("returnOnEquity")
        mcap = info.get("marketCap")

        # 1. DCF izračun fer vrijednosti (5-godišnja projekcija FCF-a)
        fer_vrijednost = None
        margin_of_safety = None
        if fcf and fcf > 0 and shares and shares > 0:
            # Konzervativna stopa rasta (ograničena između 2% i 15%)
            g = rev_growth if (rev_growth is not None and rev_growth > 0) else 0.05
            g = min(max(g, 0.02), 0.15)

            pv_fcf = 0
            proj_fcf = fcf
            for godina in range(1, 6):
                proj_fcf = proj_fcf * (1 + g)
                pv_fcf += proj_fcf / ((1 + r_rate) ** godina)

            terminal_val = (proj_fcf * t_mult) / ((1 + r_rate) ** 5)
            enterprise_val = pv_fcf + terminal_val
            equity_val = enterprise_val + cash - debt
            fer_vrijednost = equity_val / shares

            if cijena and fer_vrijednost > 0:
                margin_of_safety = ((fer_vrijednost - cijena) / fer_vrijednost) * 100

        # 2. Ocjena financijske sigurnosti (0 do 5 bodova - filter protiv bankrota)
        sigurnost = 0
        if fcf and fcf > 0: sigurnost += 1
        if op_margin and op_margin > 0.10: sigurnost += 1
        if debt_to_eq is not None and debt_to_eq < 150: sigurnost += 1
        if current_ratio and current_ratio > 1.0: sigurnost += 1
        if rev_growth and rev_growth > 0: sigurnost += 1

        # 3. Signal
        if margin_of_safety is not None and margin_of_safety >= 15 and sigurnost >= 3:
            signal = "🟢 PRILIKA (Podcijenjena)"
        elif margin_of_safety is not None and margin_of_safety > 0 and sigurnost >= 3:
            signal = "🟡 FER / PRATITI"
        elif sigurnost <= 2:
            signal = "🔴 RIZIČNA (Slabi temelji)"
        else:
            signal = "⚪ SKUPA"

        return {
            "Ticker": symbol,
            "Naziv": naziv,
            "Valuta": valuta,
            "Cijena": round(cijena, 2) if cijena else None,
            "Fer vrijednost (DCF)": round(fer_vrijednost, 2) if fer_vrijednost else None,
            "Podcijenjenost (%)": round(margin_of_safety, 1) if margin_of_safety is not None else None,
            "Sigurnost (0-5)": sigurnost,
            "Signal": signal,
            "P/E": round(pe, 1) if pe else None,
            "Rast prihoda (%)": round(rev_growth * 100, 1) if rev_growth is not None else None,
            "Op. marža (%)": round(op_margin * 100, 1) if op_margin is not None else None,
            "Dug/Kapital (%)": round(debt_to_eq, 1) if debt_to_eq is not None else None,
            "ROE (%)": round(roe * 100, 1) if roe is not None else None,
            "Market Cap (Mrd)": round(mcap / 1e9, 1) if mcap else None
        }
    except Exception:
        return {"Ticker": symbol, "Naziv": "Greška pri učitavanju", "Signal": "⚠️ Nedostupno"}

st.title("📈 Moj Burzovni Skener & Fer Vrijednost")
st.caption("Automatska analiza podcijenjenosti (DCF), financijske sigurnosti, kronologije i konkurencije.")

tab1, tab2, tab3 = st.tabs(["📊 Glavni Skener", "📅 Kronologija i Korelacija", "⚔️ Usporedba s 5 Konkurenata"])

# --- TAB 1: GLAVNI SKENER ---
with tab1:
    if st.button("🔄 Osvježi podatke s burze"):
        st.cache_data.clear()
        st.rerun()

    rezultati = []
    progress = st.progress(0)
    for i, sym in enumerate(st.session_state.tickers):
        rezultati.append(dohvati_podatke(sym, discount_rate, terminal_mult))
        progress.progress((i + 1) / len(st.session_state.tickers))
    progress.empty()

    df = pd.DataFrame(rezultati)
    if not df.empty:
        # Sortiraj po podcijenjenosti (najveće prilike na vrhu)
        if "Podcijenjenost (%)" in df.columns:
            df = df.sort_values(by="Podcijenjenost (%)", ascending=False, na_position="last")

        st.dataframe(
            df[["Ticker", "Naziv", "Valuta", "Cijena", "Fer vrijednost (DCF)", "Podcijenjenost (%)", "Sigurnost (0-5)", "Signal", "P/E", "Rast prihoda (%)", "Op. marža (%)"]],
            use_container_width=True,
            hide_index=True
        )
        st.info("💡 **Kako čitati:** Pozitivan postotak podcijenjenosti znači da je dionica jeftinija od svoje fer vrijednosti. Sigurnost 4 ili 5 znači da firma ima zdrav keš, marže i kontroliran dug.")

# --- TAB 2: KRONOLOGIJA I KORELACIJA ---
with tab2:
    odabrani = st.selectbox("Odaberi dionicu za kronološki pregled:", st.session_state.tickers, key="kron_select")
    if odabrani:
        t = yf.Ticker(odabrani)
        fin = t.financials
        cf = t.cashflow
        hist = t.history(period="5y")

        if not fin.empty:
            godine = [col.strftime("%Y") for col in fin.columns][::-1]
            prihodi = fin.loc["Total Revenue"].values[::-1] / 1e9 if "Total Revenue" in fin.index else [0]*len(godine)
            dobit = fin.loc["Net Income"].values[::-1] / 1e9 if "Net Income" in fin.index else [0]*len(godine)
            fcf_list = cf.loc["Free Cash Flow"].values[::-1] / 1e9 if (not cf.empty and "Free Cash Flow" in cf.index) else [0]*len(godine)

            # Graf: Prihodi, Dobit, FCF
            fig = go.Figure()
            fig.add_trace(go.Bar(x=godine, y=prihodi, name="Prihodi (Mrd)", marker_color="#1f77b4"))
            fig.add_trace(go.Bar(x=godine, y=dobit, name="Neto Dobit (Mrd)", marker_color="#2ca02c"))
            fig.add_trace(go.Bar(x=godine, y=fcf_list, name="Slobodni novčani tok - FCF (Mrd)", marker_color="#ff7f0e"))
            fig.update_layout(title=f"{odabrani} — Kretanje poslovanja po godinama (u milijardama)", barmode="group", height=400)
            st.plotly_chart(fig, use_container_width=True)

            # Graf cijene dionice kroz zadnjih 5 godina
            if not hist.empty:
                fig_price = go.Figure()
                fig_price.add_trace(go.Scatter(x=hist.index, y=hist["Close"], mode="lines", name="Cijena dionice", line=dict(color="#9467bd", width=2)))
                fig_price.update_layout(title=f"{odabrani} — Kretanje cijene na burzi (zadnjih 5 godina)", height=350)
                st.plotly_chart(fig_price, use_container_width=True)

            st.caption("Usporedi gornji i donji graf: ako prihodi i FCF rastu ili su stabilni, a cijena na donjem grafu pada, stvara se prilika za kupnju.")
        else:
            st.warning("Financijski izvještaji trenutno nisu dostupni za ovaj ticker na Yahoo Finance.")

# --- TAB 3: USPOREDBA S 5 KONKURENATA ---
with tab3:
    odabrani_peer = st.selectbox("Odaberi firmu za usporedbu s konkurencijom:", st.session_state.tickers, key="peer_select")
    konkurenti = DEFAULT_PEERS.get(odabrani_peer, [])
    custom_peers = st.text_input("Konkurenti (odvojeni zarezom - možeš ih promijeniti):", value=", ".join(konkurenti))

    if st.button("⚔️ Usporedi sa sektorom"):
        lista_za_usporedbu = [odabrani_peer] + [x.strip().upper() for x in custom_peers.split(",") if x.strip()]
        podaci_peer = []
        for s in lista_za_usporedbu:
            podaci_peer.append(dohvati_podatke(s, discount_rate, terminal_mult))

        df_peer = pd.DataFrame(podaci_peer)
        st.dataframe(
            df_peer[["Ticker", "Naziv", "Cijena", "Market Cap (Mrd)", "P/E", "Rast prihoda (%)", "Op. marža (%)", "ROE (%)", "Dug/Kapital (%)", "Sigurnost (0-5)"]],
            use_container_width=True,
            hide_index=True
        )

        # Graf usporedbe operativne marže
        if "Op. marža (%)" in df_peer.columns:
            fig_comp = go.Figure(go.Bar(
                x=df_peer["Ticker"],
                y=df_peer["Op. marža (%)"],
                marker_color=["#ff4b4b" if x == odabrani_peer else "#4b8bff" for x in df_peer["Ticker"]]
            ))
            fig_comp.update_layout(title="Usporedba profitabilnosti (Operativna marža %)", height=350)
            st.plotly_chart(fig_comp, use_container_width=True)
