import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import requests
import plotly.graph_objects as go

st.set_page_config(page_title="Moj Burzovni Skener v2.0", page_icon="📈", layout="wide")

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
if "zadnja_poruka" not in st.session_state:
    st.session_state.zadnja_poruka = ""

# --- BOČNI IZBORNIK ---
with st.sidebar:
    st.header("⚙️ Postavke i Baza")
    with st.form("dodaj_ticker_form", clear_on_submit=True):
        novi_ticker = st.text_input("Dodaj novi ticker (npr. CSIQ, TSLA):").upper().strip()
        dodano = st.form_submit_button("➕ Dodaj u bazu")
        if dodano and novi_ticker:
            if novi_ticker not in st.session_state.tickers:
                st.session_state.tickers.append(novi_ticker)
                st.session_state.zadnja_poruka = f"✅ Dodan ticker: {novi_ticker}"
                st.rerun()
            else:
                st.session_state.zadnja_poruka = f"ℹ️ {novi_ticker} je već u bazi."

    if st.session_state.zadnja_poruka:
        st.success(st.session_state.zadnja_poruka)

    st.divider()
    st.subheader("Parametri za DCF (Fer vrijednost)")
    discount_rate = st.slider("Očekivani godišnji prinos (%)", 6.0, 15.0, 10.0, 0.5) / 100
    terminal_mult = st.slider("Izlazni multiplikator (P/FCF za 5 god.)", 10, 25, 15, 1)

    st.divider()
    ukloni = st.selectbox("Ukloni ticker iz baze:", ["Odaberi..."] + st.session_state.tickers)
    if st.button("🗑️ Ukloni") and ukloni != "Odaberi...":
        st.session_state.tickers.remove(ukloni)
        st.session_state.zadnja_poruka = f"🗑️ Uklonjen ticker: {ukloni}"
        st.rerun()

# --- POMOĆNA FUNKCIJA ZA KONVERZIJU VALUTA ---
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

# --- SEC EDGAR 10+ GODINA PODATAKA (ZA AMERIČKE DIONICE) ---
@st.cache_data(ttl=86400)
def dohvati_sec_cik_mapu():
    headers = {"User-Agent": "BurzaSkenerApp/2.0 (osobni.skener@gmail.com)"}
    try:
        r = requests.get("https://www.sec.gov/files/company_tickers.json", headers=headers, timeout=10)
        if r.status_code == 200:
            data = r.json()
            return {v["ticker"].upper(): str(v["cik_str"]).zfill(10) for v in data.values()}
    except Exception:
        pass
    return {}

@st.cache_data(ttl=86400)
def dohvati_sec_10g(symbol):
    cik_mapa = dohvati_sec_cik_mapu()
    cik = cik_mapa.get(symbol.upper())
    if not cik:
        return None

    headers = {"User-Agent": "BurzaSkenerApp/2.0 (osobni.skener@gmail.com)"}
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    try:
        r = requests.get(url, headers=headers, timeout=12)
        if r.status_code != 200:
            return None
        facts = r.json().get("facts", {}).get("us-gaap", {})

        def izvuci_godisnje(tagovi):
            rez = {}
            for tag in tagovi:
                if tag in facts:
                    jedinice = facts[tag].get("units", {}).get("USD", [])
                    for item in jedinice:
                        if item.get("form") == "10-K" and item.get("val") is not None:
                            start = item.get("start", "")
                            end = item.get("end", "")
                            if start and end:
                                try:
                                    dani = (pd.to_datetime(end) - pd.to_datetime(start)).days
                                    if 330 <= dani <= 385:
                                        god = int(end[:4])
                                        rez[god] = item["val"] / 1e9
                                except Exception:
                                    pass
            return rez

        prihodi = izvuci_godisnje([
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "Revenues",
            "SalesRevenueNet",
            "RevenueFromContractWithCustomerIncludingAssessedTax"
        ])
        dobit = izvuci_godisnje(["NetIncomeLoss"])
        op_cf = izvuci_godisnje(["NetCashProvidedByUsedInOperatingActivities"])
        capex = izvuci_godisnje(["PaymentsToAcquirePropertyPlantAndEquipment"])

        sve_godine = sorted(set(prihodi.keys()) | set(dobit.keys()))
        if len(sve_godine) < 5:
            return None

        sve_godine = sve_godine[-12:]  # Zadnjih do 12 godina
        rows = []
        for g in sve_godine:
            fcf_val = None
            if g in op_cf and g in capex:
                fcf_val = op_cf[g] - capex[g]
            rows.append({
                "Godina": g,
                "Prihodi (Mrd)": prihodi.get(g),
                "Neto Dobit (Mrd)": dobit.get(g),
                "FCF (Mrd)": fcf_val
            })
        return pd.DataFrame(rows)
    except Exception:
        return None

# --- GLAVNI DOHVAT PODATAKA I DCF ---
@st.cache_data(ttl=3600)
def dohvati_podatke(symbol, r_rate, t_mult):
    try:
        t = yf.Ticker(symbol)
        info = t.info
        cijena = info.get("currentPrice") or info.get("regularMarketPrice")
        if not cijena:
            hist = t.history(period="5d")
            cijena = float(hist["Close"].iloc[-1]) if not hist.empty else None

        naziv = info.get("shortName", symbol)
        valuta = info.get("currency", "USD")
        fin_valuta = info.get("financialCurrency", valuta)
        tecaj = dohvati_tecaj(fin_valuta, valuta)

        pe = info.get("trailingPE")
        fcf = info.get("freeCashflow")
        shares = info.get("sharesOutstanding")
        cash = (info.get("totalCash") or 0) * tecaj
        debt = (info.get("totalDebt") or 0) * tecaj
        rev_growth = info.get("revenueGrowth")
        op_margin = info.get("operatingMargins")
        debt_to_eq = info.get("debtToEquity")
        current_ratio = info.get("currentRatio")
        roe = info.get("returnOnEquity")
        mcap = info.get("marketCap")

        # Ako FCF fali u info, probaj iz cashflow tablice
        if not fcf:
            cf = t.cashflow
            if not cf.empty and "Free Cash Flow" in cf.index:
                fcf = float(cf.loc["Free Cash Flow"].dropna().iloc[0])

        fcf_konv = fcf * tecaj if fcf else None

        # 1. DCF izračun fer vrijednosti
        fer_vrijednost = None
        margin_of_safety = None
        if fcf_konv and fcf_konv > 0 and shares and shares > 0:
            g = rev_growth if (rev_growth is not None and rev_growth > 0) else 0.05
            g = min(max(g, 0.02), 0.15)

            pv_fcf = 0
            proj_fcf = fcf_konv
            for godina in range(1, 6):
                proj_fcf = proj_fcf * (1 + g)
                pv_fcf += proj_fcf / ((1 + r_rate) ** godina)

            terminal_val = (proj_fcf * t_mult) / ((1 + r_rate) ** 5)
            enterprise_val = pv_fcf + terminal_val
            equity_val = enterprise_val + cash - debt

            # Zaštita od nerealnog duga kod specifičnih stranih izvještaja
            if equity_val > 0:
                fer_vrijednost = equity_val / shares
                if cijena and fer_vrijednost > 0:
                    margin_of_safety = ((fer_vrijednost - cijena) / fer_vrijednost) * 100

        # 2. Stroža ocjena financijske sigurnosti (0 do 5)
        sigurnost = 0
        if fcf_konv and fcf_konv > 0: sigurnost += 1
        if op_margin and op_margin > 0.10: sigurnost += 1
        if debt_to_eq is not None and debt_to_eq < 150: sigurnost += 1
        if current_ratio and current_ratio > 1.0: sigurnost += 1
        if rev_growth and rev_growth > 0: sigurnost += 1

        # 3. Signal (stroži kriterij za zelenu priliku)
        profitabilna = op_margin is not None and op_margin > 0.05
        if margin_of_safety is not None and margin_of_safety >= 15 and sigurnost >= 4 and profitabilna:
            signal = "🟢 PRILIKA (Kvalitetna & Jeftina)"
        elif margin_of_safety is not None and margin_of_safety >= 15 and sigurnost == 3 and profitabilna:
            signal = "🟡 PRILIKA (Umjeren rizik)"
        elif margin_of_safety is not None and margin_of_safety > 0 and sigurnost >= 3:
            signal = "🟡 FER / PRATITI"
        elif sigurnost <= 2 or not profitabilna:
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

st.title("📈 Moj Burzovni Skener v2.0")
st.caption("DCF fer vrijednost, strogi filter kvalitete, 10+ godina SEC izvještaja i usporedba s 5 konkurenata.")

tab1, tab2, tab3 = st.tabs(["📊 Glavni Skener", "📅 Kronologija (10+ god.) & Korelacija", "⚔️ Usporedba s 5 Konkurenata"])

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
        if "Podcijenjenost (%)" in df.columns:
            df = df.sort_values(by="Podcijenjenost (%)", ascending=False, na_position="last")

        st.dataframe(
            df[["Ticker", "Naziv", "Valuta", "Cijena", "Fer vrijednost (DCF)", "Podcijenjenost (%)", "Sigurnost (0-5)", "Signal", "P/E", "Rast prihoda (%)", "Op. marža (%)"]],
            use_container_width=True,
            hide_index=True
        )
        st.info("💡 **Zelena prilika (🟢)** sada zahtijeva najmanje 15% podcijenjenosti, sigurnost 4 ili 5 te operativnu maržu veću od 5%.")

# --- TAB 2: KRONOLOGIJA (10+ GODINA) I KORELACIJA ---
with tab2:
    odabrani = st.selectbox("Odaberi dionicu za kronološki pregled:", st.session_state.tickers, key="kron_select")
    if odabrani:
        t = yf.Ticker(odabrani)
        sec_df = dohvati_sec_10g(odabrani)
        hist = t.history(period="10y")

        if sec_df is not None and not sec_df.empty:
            st.success(f"🏛️ Prikazani su službeni **SEC EDGAR** godišnji izvještaji ({len(sec_df)} godina povijesti).")
            godine = sec_df["Godina"].astype(str).tolist()
            prihodi = sec_df["Prihodi (Mrd)"].fillna(0).tolist()
            dobit = sec_df["Neto Dobit (Mrd)"].fillna(0).tolist()
            fcf_list = sec_df["FCF (Mrd)"].fillna(0).tolist()
            df_za_kor = sec_df.copy()
        else:
            st.info("ℹ️ Za ovu (ne-američku) dionicu prikazuju se podaci s Yahoo Financea (4–5 godina).")
            fin = t.financials
            cf = t.cashflow
            if not fin.empty:
                godine_int = [col.year for col in fin.columns][::-1]
                godine = [str(g) for g in godine_int]
                prihodi = (fin.loc["Total Revenue"].values[::-1] / 1e9) if "Total Revenue" in fin.index else [0]*len(godine)
                dobit = (fin.loc["Net Income"].values[::-1] / 1e9) if "Net Income" in fin.index else [0]*len(godine)
                fcf_list = (cf.loc["Free Cash Flow"].values[::-1] / 1e9) if (not cf.empty and "Free Cash Flow" in cf.index) else [0]*len(godine)
                df_za_kor = pd.DataFrame({"Godina": godine_int, "Prihodi (Mrd)": prihodi, "Neto Dobit (Mrd)": dobit})
            else:
                godine, prihodi, dobit, fcf_list, df_za_kor = [], [], [], [], pd.DataFrame()

        if godine:
            fig = go.Figure()
            fig.add_trace(go.Bar(x=godine, y=prihodi, name="Prihodi (Mrd)", marker_color="#1f77b4"))
            fig.add_trace(go.Bar(x=godine, y=dobit, name="Neto Dobit (Mrd)", marker_color="#2ca02c"))
            fig.add_trace(go.Bar(x=godine, y=fcf_list, name="Slobodni novčani tok - FCF (Mrd)", marker_color="#ff7f0e"))
            fig.update_layout(title=f"{odabrani} — Kretanje poslovanja po godinama (u milijardama)", barmode="group", height=400)
            st.plotly_chart(fig, use_container_width=True)

            # Izračun korelacije prihoda i godišnje cijene dionice
            if not hist.empty and not df_za_kor.empty:
                hist_god = hist["Close"].resample("YE").last()
                cijene_po_god = {d.year: val for d, val in hist_god.items()}
                df_za_kor["Cijena"] = df_za_kor["Godina"].map(cijene_po_god)
                valid = df_za_kor.dropna(subset=["Prihodi (Mrd)", "Cijena"])

                if len(valid) >= 3:
                    kor = valid["Prihodi (Mrd)"].corr(valid["Cijena"])
                    rast_prihoda_uk = ((valid["Prihodi (Mrd)"].iloc[-1] / valid["Prihodi (Mrd)"].iloc[0]) - 1) * 100 if valid["Prihodi (Mrd)"].iloc[0] > 0 else 0
                    rast_cijene_uk = ((valid["Cijena"].iloc[-1] / valid["Cijena"].iloc[0]) - 1) * 100 if valid["Cijena"].iloc[0] > 0 else 0

                    c1, c2, c3 = st.columns(3)
                    c1.metric("Korelacija Prihoda i Cijene", f"{kor:.2f}")
                    c2.metric("Promjena Prihoda u periodu", f"{rast_prihoda_uk:+.1f}%")
                    c3.metric("Promjena Cijene u periodu", f"{rast_cijene_uk:+.1f}%")

                    if rast_prihoda_uk > 20 and rast_cijene_uk < 0:
                        st.success("🔎 **DIVERGENCIJA (Zanimljivo za kupnju):** Poslovanje i prihodi značajno rastu kroz godine, ali je cijena dionice pala.")
                    elif kor > 0.7:
                        st.info("📈 **Visoka pozitivna korelacija:** Cijena dionice vjerno prati rast poslovanja.")
                    elif kor < 0.2:
                        st.warning("⚠️ **Slaba ili negativna korelacija:** Cijena na burzi trenutno se odvojila od temeljnih prihoda — provjeri marže i dug.")

            if not hist.empty:
                fig_price = go.Figure()
                fig_price.add_trace(go.Scatter(x=hist.index, y=hist["Close"], mode="lines", name="Cijena dionice", line=dict(color="#9467bd", width=2)))
                fig_price.update_layout(title=f"{odabrani} — Kretanje cijene na burzi (zadnjih 10 godina)", height=350)
                st.plotly_chart(fig_price, use_container_width=True)
        else:
            st.warning("Financijski izvještaji trenutno nisu dostupni za ovaj ticker.")

# --- TAB 3: USPOREDBA S 5 KONKURENATA ---
with tab3:
    odabrani_peer = st.selectbox("Odaberi firmu za usporedbu s konkurencijom:", st.session_state.tickers, key="peer_select")
    konkurenti = DEFAULT_PEERS.get(odabrani_peer, [])
    custom_peers = st.text_input("Konkurenti (odvojeni zarezom - možeš ih promijeniti):", value=", ".join(konkurenti))

    if st.button("⚔️ Usporedi sa sektorom"):
        lista_za_usporedbu = [odabrani_peer] + [x.strip().upper() for x in custom_peers.split(",") if x.strip()]
        podaci_peer = [dohvati_podatke(s, discount_rate, terminal_mult) for s in lista_za_usporedbu]
        df_peer = pd.DataFrame(podaci_peer)

        st.dataframe(
            df_peer[["Ticker", "Naziv", "Cijena", "Market Cap (Mrd)", "P/E", "Rast prihoda (%)", "Op. marža (%)", "ROE (%)", "Dug/Kapital (%)", "Sigurnost (0-5)"]],
            use_container_width=True,
            hide_index=True
        )

        if "Op. marža (%)" in df_peer.columns:
            fig_comp = go.Figure(go.Bar(
                x=df_peer["Ticker"],
                y=df_peer["Op. marža (%)"],
                marker_color=["#ff4b4b" if x == odabrani_peer else "#4b8bff" for x in df_peer["Ticker"]]
            ))
            fig_comp.update_layout(title="Usporedba profitabilnosti (Operativna marža %)", height=350)
            st.plotly_chart(fig_comp, use_container_width=True)
