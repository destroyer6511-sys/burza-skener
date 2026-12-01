import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import requests
import plotly.graph_objects as go
from plotly.subplots import make_subplots

st.set_page_config(page_title="Moj Burzovni Skener v4.2", page_icon="📈", layout="wide")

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

    st.caption("💡 Za trajne promjene uredi svoj Google Sheet i klikni gumb iznad.")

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

# --- POMOĆNE FUNKCIJE & TEHNIČKI INDIKATORI ---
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
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))

def izracunaj_mfi(df, period=14):
    tp = (df["High"] + df["Low"] + df["Close"]) / 3
    mf = tp * df["Volume"]
    pos_mf = mf.where(tp > tp.shift(1), 0.0)
    neg_mf = mf.where(tp < tp.shift(1), 0.0)
    pos_sum = pos_mf.rolling(period).sum()
    neg_sum = neg_mf.rolling(period).sum().replace(0, np.nan)
    mfr = pos_sum / neg_sum
    return 100 - (100 / (1 + mfr))

def izracunaj_macd(series):
    ema12 = series.ewm(span=12, adjust=False).mean()
    ema26 = series.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    signal = macd.ewm(span=9, adjust=False).mean()
    hist = macd - signal
    return macd, signal, hist

def dohvati_svijece(symbol, tf):
    t = yf.Ticker(symbol)
    if tf == "5m":
        df = t.history(period="5d", interval="5m")
    elif tf == "30m":
        df = t.history(period="1mo", interval="30m")
    elif tf == "1h":
        df = t.history(period="3mo", interval="1h")
    elif tf in ["6h", "12h"]:
        df_1h = t.history(period="6mo", interval="1h")
        if df_1h.empty:
            return df_1h
        pravilo = "6h" if tf == "6h" else "12h"
        df = df_1h.resample(pravilo).agg({
            "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"
        }).dropna()
    else:
        df = t.history(period="2y", interval="1d")
    return df

def izracunaj_altman_z(bs, fin, mcap_konv):
    try:
        ta = uzmi_stavku(bs, ["Total Assets"])
        tl = uzmi_stavku(bs, ["Total Liabilities Net Minority Interest", "Total Liabilities"])
        ca = uzmi_stavku(bs, ["Current Assets"])
        cl = uzmi_stavku(bs, ["Current Liabilities"])
        re = uzmi_stavku(bs, ["Retained Earnings"])
        ebit = uzmi_stavku(fin, ["EBIT", "Operating Income"])
        rev = uzmi_stavku(fin, ["Total Revenue"])

        if not ta or ta <= 0 or not tl or tl <= 0 or not mcap_konv:
            return None

        wc = (ca - cl) if (ca is not None and cl is not None) else 0
        re = re if re is not None else 0
        ebit = ebit if ebit is not None else 0
        rev = rev if rev is not None else 0

        z = 1.2 * (wc / ta) + 1.4 * (re / ta) + 3.3 * (ebit / ta) + 0.6 * (mcap_konv / tl) + 1.0 * (rev / ta)
        return round(z, 2)
    except Exception:
        return None

def izracunaj_piotroski_f(bs, fin, cf):
    try:
        if bs.empty or fin.empty or cf.empty or len(bs.columns) < 2 or len(fin.columns) < 2 or len(cf.columns) < 2:
            return None
        score, provjereno = 0, 0
        ni0, ni1 = uzmi_stavku(fin, ["Net Income"], 0), uzmi_stavku(fin, ["Net Income"], 1)
        ta0, ta1 = uzmi_stavku(bs, ["Total Assets"], 0), uzmi_stavku(bs, ["Total Assets"], 1)
        ocf0 = uzmi_stavku(cf, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"], 0)

        if ni0 is not None:
            provjereno += 1
            if ni0 > 0: score += 1
        if ocf0 is not None:
            provjereno += 1
            if ocf0 > 0: score += 1
        if ni0 is not None and ni1 is not None and ta0 and ta1:
            provjereno += 1
            if (ni0 / ta0) > (ni1 / ta1): score += 1
        if ocf0 is not None and ni0 is not None:
            provjereno += 1
            if ocf0 > ni0: score += 1

        ltd0, ltd1 = uzmi_stavku(bs, ["Long Term Debt", "Total Debt"], 0), uzmi_stavku(bs, ["Long Term Debt", "Total Debt"], 1)
        if ltd0 is not None and ltd1 is not None and ta0 and ta1:
            provjereno += 1
            if (ltd0 / ta0) <= (ltd1 / ta1): score += 1

        ca0, cl0 = uzmi_stavku(bs, ["Current Assets"], 0), uzmi_stavku(bs, ["Current Liabilities"], 0)
        ca1, cl1 = uzmi_stavku(bs, ["Current Assets"], 1), uzmi_stavku(bs, ["Current Liabilities"], 1)
        if ca0 is not None and cl0 and ca1 is not None and cl1:
            provjereno += 1
            if (ca0 / cl0) > (ca1 / cl1): score += 1

        sh0, sh1 = uzmi_stavku(bs, ["Ordinary Shares Number", "Share Issued"], 0), uzmi_stavku(bs, ["Ordinary Shares Number", "Share Issued"], 1)
        if sh0 and sh1:
            provjereno += 1
            if sh0 <= sh1 * 1.01: score += 1

        gp0, rev0 = uzmi_stavku(fin, ["Gross Profit"], 0), uzmi_stavku(fin, ["Total Revenue"], 0)
        gp1, rev1 = uzmi_stavku(fin, ["Gross Profit"], 1), uzmi_stavku(fin, ["Total Revenue"], 1)
        if gp0 is not None and rev0 and gp1 is not None and rev1:
            provjereno += 1
            if (gp0 / rev0) > (gp1 / rev1): score += 1
        if rev0 is not None and rev1 is not None and ta0 and ta1:
            provjereno += 1
            if (rev0 / ta0) > (rev1 / ta1): score += 1

        if provjereno < 5:
            return None
        return round((score / provjereno) * 9)
    except Exception:
        return None

# --- SEC EDGAR 10+ GODINA ---
@st.cache_data(ttl=86400)
def dohvati_sec_cik_mapu():
    headers = {"User-Agent": "BurzaSkenerApp/4.2 (osobni.skener@gmail.com)"}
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
    headers = {"User-Agent": "BurzaSkenerApp/4.2 (osobni.skener@gmail.com)"}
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
                    for item in facts[tag].get("units", {}).get("USD", []):
                        if item.get("form") == "10-K" and item.get("val") is not None:
                            start, end = item.get("start", ""), item.get("end", "")
                            if start and end:
                                try:
                                    dani = (pd.to_datetime(end) - pd.to_datetime(start)).days
                                    if 330 <= dani <= 385:
                                        rez[int(end[:4])] = item["val"] / 1e9
                                except Exception:
                                    pass
            return rez

        prihodi = izvuci_godisnje(["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax"])
        dobit = izvuci_godisnje(["NetIncomeLoss"])
        op_cf = izvuci_godisnje(["NetCashProvidedByUsedInOperatingActivities"])
        capex = izvuci_godisnje(["PaymentsToAcquirePropertyPlantAndEquipment"])

        sve_godine = sorted(set(prihodi.keys()) | set(dobit.keys()))
        if len(sve_godine) < 3:
            return None
        sve_godine = sve_godine[-12:]
        rows = []
        for g in sve_godine:
            fcf_val = (op_cf[g] - capex[g]) if (g in op_cf and g in capex) else None
            rows.append({"Godina": g, "Prihodi (Mrd)": prihodi.get(g), "Neto Dobit (Mrd)": dobit.get(g), "FCF (Mrd)": fcf_val})
        return pd.DataFrame(rows)
    except Exception:
        return None

# --- GLAVNI DOHVAT PODATAKA + DOUBLE-CHECK ---
@st.cache_data(ttl=3600)
def dohvati_podatke(symbol, r_rate, t_mult, mos_t):
    try:
        t = yf.Ticker(symbol)
        info = t.info
        hist_1y = t.history(period="1y")

        cijena = info.get("currentPrice") or info.get("regularMarketPrice")
        if not cijena and not hist_1y.empty:
            cijena = float(hist_1y["Close"].iloc[-1])

        naziv = info.get("shortName", symbol)
        valuta = info.get("currency", "USD")
        if valuta == "GBp" and cijena:
            cijena = cijena / 100.0
            valuta = "GBP"

        fin_valuta = info.get("financialCurrency", valuta)
        tecaj = dohvati_tecaj(fin_valuta, valuta)

        pe = info.get("trailingPE")
        shares = info.get("sharesOutstanding")
        cash = (info.get("totalCash") or 0) * tecaj
        debt = (info.get("totalDebt") or 0) * tecaj
        rev_growth = info.get("revenueGrowth")
        op_margin = info.get("operatingMargins")
        debt_to_eq = info.get("debtToEquity")
        current_ratio = info.get("currentRatio")
        mcap = info.get("marketCap")

        bs, fin, cf = t.balance_sheet, t.financials, t.cashflow

        podaci_ok = True
        razlog_bloka = ""
        status_podataka = "🟡 Djelomično (Yahoo)"

        if hist_1y.empty or not cijena:
            podaci_ok, razlog_bloka = False, "Nema cijene"
        else:
            zadnji_datum = hist_1y.index[-1].tz_localize(None)
            if (pd.Timestamp.now() - zadnji_datum).days > 14:
                podaci_ok, razlog_bloka = False, "Zastarjela cijena"

        if podaci_ok and mcap and cijena and shares:
            odstupanje = abs(mcap - (cijena * shares)) / mcap
            if odstupanje > 0.35:
                podaci_ok, razlog_bloka = False, "Neusklađen MCap/Valuta"

        fcf_raw = dohvati_prosjecni_fcf(cf, info.get("freeCashflow"))
        fcf_konv = fcf_raw * tecaj if fcf_raw else None

        sec_df = dohvati_sec_10g(symbol) if valuta == "USD" else None
        if sec_df is not None and not sec_df.empty:
            status_podataka = "✅ Provjereno (SEC+Burza)"
            sec_fcf_serija = sec_df["FCF (Mrd)"].dropna().iloc[-3:]
            if len(sec_fcf_serija) > 0:
                sec_fcf_avg = float(sec_fcf_serija.mean()) * 1e9
                if not fcf_konv or abs(fcf_konv - sec_fcf_avg) / max(abs(sec_fcf_avg), 1) > 0.25:
                    fcf_konv = sec_fcf_avg

        p_fcf = round(mcap / fcf_konv, 1) if (mcap and fcf_konv and fcf_konv > 0 and podaci_ok) else None

        roic = None
        ebit_val = uzmi_stavku(fin, ["EBIT", "Operating Income"])
        eq_val = uzmi_stavku(bs, ["Stockholders Equity", "Common Stock Equity"])
        debt_bs = uzmi_stavku(bs, ["Total Debt"]) or 0
        cash_bs = uzmi_stavku(bs, ["Cash And Cash Equivalents"]) or 0
        if ebit_val and eq_val:
            inv_cap = eq_val + debt_bs - cash_bs
            if inv_cap > 0:
                roic = round(((ebit_val * 0.79) / inv_cap) * 100, 1)

        mcap_u_fin_valuti = (mcap / tecaj) if (mcap and tecaj > 0) else mcap
        z_score = izracunaj_altman_z(bs, fin, mcap_u_fin_valuti) if podaci_ok else None
        f_score = izracunaj_piotroski_f(bs, fin, cf) if podaci_ok else None

        fer_vrijednost, potencijal, ciljana_cijena = None, None, None
        if podaci_ok and fcf_konv and fcf_konv > 0 and shares and shares > 0:
            g = rev_growth if (rev_growth is not None and rev_growth > 0) else 0.05
            g = min(max(g, 0.02), 0.15)
            pv_fcf, proj_fcf = 0, fcf_konv
            for godina in range(1, 6):
                proj_fcf *= (1 + g)
                pv_fcf += proj_fcf / ((1 + r_rate) ** godina)
            terminal_val = (proj_fcf * t_mult) / ((1 + r_rate) ** 5)
            equity_val = pv_fcf + terminal_val + cash - debt
            if equity_val > 0:
                fer_kandidat = equity_val / shares
                pot_kandidat = ((fer_kandidat - cijena) / cijena) * 100
                if -90 <= pot_kandidat <= 300:
                    fer_vrijednost = fer_kandidat
                    ciljana_cijena = fer_vrijednost * (1 - mos_t)
                    potencijal = pot_kandidat
                else:
                    podaci_ok, razlog_bloka = False, "Ekstremna DCF anomalija"

        if not podaci_ok:
            status_podataka = f"⛔ Blokirano ({razlog_bloka})"

        rsi_val, dist_sma200 = None, None
        if not hist_1y.empty and len(hist_1y) >= 20:
            rsi_series = izracunaj_rsi(hist_1y["Close"], 14)
            if pd.notna(rsi_series.iloc[-1]):
                rsi_val = round(float(rsi_series.iloc[-1]), 1)
            if len(hist_1y) >= 180:
                sma200 = float(hist_1y["Close"].rolling(min(200, len(hist_1y))).mean().iloc[-1])
                if sma200 > 0 and cijena:
                    dist_sma200 = round(((cijena - sma200) / sma200) * 100, 1)

        sigurnost = 0
        if fcf_konv and fcf_konv > 0: sigurnost += 1
        if op_margin and op_margin > 0.10: sigurnost += 1
        if debt_to_eq is not None and debt_to_eq < 150: sigurnost += 1
        if current_ratio and current_ratio > 1.0: sigurnost += 1
        if rev_growth and rev_growth > 0: sigurnost += 1

        if not podaci_ok:
            signal = "⛔ BLOKIRANO (Provjeri podatke)"
        else:
            profitabilna = op_margin is not None and op_margin > 0.05
            dobar_f = f_score is None or f_score >= 5
            jeftina = (cijena is not None and ciljana_cijena is not None and cijena <= ciljana_cijena)
            dobar_tajming = (rsi_val is not None and rsi_val <= 45) or (dist_sma200 is not None and dist_sma200 <= 0)

            if jeftina and sigurnost >= 4 and profitabilna and dobar_f and dobar_tajming:
                signal = "🔥 TOP PRILIKA (Fund. + Tehnika)"
            elif jeftina and sigurnost >= 4 and profitabilna:
                signal = "🟢 PRILIKA (Čekaj bolji RSI)"
            elif potencijal is not None and potencijal > 0 and sigurnost >= 3 and profitabilna:
                signal = "🟡 FER / PRATITI"
            elif sigurnost <= 2 or not profitabilna or (z_score is not None and z_score < 1.8):
                signal = "🔴 RIZIČNA (Slabi temelji)"
            else:
                signal = "⚪ SKUPA"

        return {
            "Ticker": symbol,
            "Naziv": naziv,
            "Podaci": status_podataka,
            "Valuta": valuta,
            "Cijena": round(cijena, 2) if cijena else None,
            "Fer (DCF)": round(fer_vrijednost, 2) if fer_vrijednost else None,
            "Cilj za ulaz": round(ciljana_cijena, 2) if ciljana_cijena else None,
            "Potencijal (%)": round(potencijal, 1) if potencijal is not None else None,
            "F-Score (0-9)": f_score,
            "Z-Score": z_score,
            "ROIC (%)": roic,
            "RSI (14)": rsi_val,
            "vs 200 SMA (%)": dist_sma200,
            "Signal": signal,
            "P/E": round(pe, 1) if pe else None,
            "P/FCF": p_fcf,
            "Op. marža (%)": round(op_margin * 100, 1) if op_margin is not None else None,
            "Market Cap (Mrd)": round(mcap / 1e9, 1) if mcap else None
        }
    except Exception:
        return {"Ticker": symbol, "Naziv": "Greška pri učitavanju", "Podaci": "⛔ Blokirano", "Signal": "⚠️ Nedostupno"}

# --- LABORATORIJ STRATEGIJA (BACKTEST 5 METODA NA SVIM DIONICAMA) ---
@st.cache_data(ttl=3600)
def pokreni_laboratorij(tickers_tuple):
    strategije = {
        "1. Duboka preprodanost (RSI < 30)": {"30d": [], "90d": []},
        "2. Panika + Volumen (RSI < 35 & MFI < 25)": {"30d": [], "90d": []},
        "3. Bollinger odbijanac (Povratak u kanal)": {"30d": [], "90d": []},
        "4. Veliki popust na trend (>15% ispod SMA200 & RSI < 35)": {"30d": [], "90d": []},
        "5. Potvrđeni preokret (RSI < 40 & MACD okreće gore)": {"30d": [], "90d": []}
    }

    for sym in tickers_tuple:
        try:
            df = yf.Ticker(sym).history(period="5y", interval="1d")
            if df.empty or len(df) < 270:
                continue

            df["RSI"] = izracunaj_rsi(df["Close"], 14)
            df["MFI"] = izracunaj_mfi(df, 14)
            df["SMA200"] = df["Close"].rolling(200).mean()
            bb_mid = df["Close"].rolling(20).mean()
            bb_std = df["Close"].rolling(20).std()
            df["BB_LOW"] = bb_mid - 2 * bb_std
            _, _, df["MACD_HIST"] = izracunaj_macd(df["Close"])

            zadnji_hit = {k: -20 for k in strategije.keys()}

            for i in range(200, len(df) - 63):
                r = df.iloc[i]
                p = df.iloc[i - 1]
                c_now = r["Close"]
                if pd.isna(c_now) or c_now <= 0:
                    continue

                ret_30 = ((df.iloc[i + 21]["Close"] - c_now) / c_now) * 100
                ret_90 = ((df.iloc[i + 63]["Close"] - c_now) / c_now) * 100

                uvjeti = {
                    "1. Duboka preprodanost (RSI < 30)": pd.notna(r["RSI"]) and r["RSI"] < 30,
                    "2. Panika + Volumen (RSI < 35 & MFI < 25)": pd.notna(r["RSI"]) and r["RSI"] < 35 and pd.notna(r["MFI"]) and r["MFI"] < 25,
                    "3. Bollinger odbijanac (Povratak u kanal)": pd.notna(p["BB_LOW"]) and pd.notna(r["BB_LOW"]) and p["Close"] < p["BB_LOW"] and r["Close"] >= r["BB_LOW"],
                    "4. Veliki popust na trend (>15% ispod SMA200 & RSI < 35)": pd.notna(r["SMA200"]) and r["Close"] < (r["SMA200"] * 0.85) and pd.notna(r["RSI"]) and r["RSI"] < 35,
                    "5. Potvrđeni preokret (RSI < 40 & MACD okreće gore)": pd.notna(r["RSI"]) and r["RSI"] < 40 and pd.notna(r["MACD_HIST"]) and pd.notna(p["MACD_HIST"]) and p["MACD_HIST"] < 0 and r["MACD_HIST"] > p["MACD_HIST"]
                }

                for naziv_s, ispunjen in uvjeti.items():
                    if ispunjen and (i - zadnji_hit[naziv_s] >= 15):
                        zadnji_hit[naziv_s] = i
                        strategije[naziv_s]["30d"].append(ret_30)
                        strategije[naziv_s]["90d"].append(ret_90)
        except Exception:
            continue

    redovi = []
    for naziv_s, res in strategije.items():
        n = len(res["30d"])
        if n > 0:
            wr30 = (sum(1 for x in res["30d"] if x > 0) / n) * 100
            avg30 = float(np.mean(res["30d"]))
            wr90 = (sum(1 for x in res["90d"] if x > 0) / n) * 100
            avg90 = float(np.mean(res["90d"]))
            redovi.append({
                "Strategija": naziv_s,
                "Broj signala (5 god.)": n,
                "Uspješnost 30d (%)": round(wr30, 1),
                "Prosj. prinos 30d (%)": round(avg30, 1),
                "Uspješnost 90d (%)": round(wr90, 1),
                "Prosj. prinos 90d (%)": round(avg90, 1)
            })
        else:
            redovi.append({
                "Strategija": naziv_s,
                "Broj signala (5 god.)": 0,
                "Uspješnost 30d (%)": None,
                "Prosj. prinos 30d (%)": None,
                "Uspješnost 90d (%)": None,
                "Prosj. prinos 90d (%)": None
            })
    return pd.DataFrame(redovi)

st.title("📈 Moj Burzovni Skener v4.2")
st.caption("Double-Check podataka | Semafor za DANAS | Laboratorij Strategija (5-godišnji test na tvojoj bazi).")

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📊 Glavni Skener",
    "🚦 Semafor za DANAS & Graf",
    "🧪 Laboratorij Strategija",
    "📅 Kronologija (10+ god.)",
    "⚔️ Usporedba s 5 Konkurenata"
])

# --- TAB 1: GLAVNI SKENER ---
with tab1:
    if st.button("🔄 Osvježi podatke s burze i Google Sheetsa"):
        st.cache_data.clear()
        st.session_state.tickers = ucitaj_tickere_iz_sheeta()
        st.rerun()

    rezultati = []
    progress = st.progress(0)
    for i, sym in enumerate(st.session_state.tickers):
        rezultati.append(dohvati_podatke(sym, discount_rate, terminal_mult, mos_target))
        progress.progress((i + 1) / len(st.session_state.tickers))
    progress.empty()

    df = pd.DataFrame(rezultati)
    if not df.empty:
        if "Potencijal (%)" in df.columns:
            df = df.sort_values(by="Potencijal (%)", ascending=False, na_position="last")

        prikaz_kolone = [c for c in [
            "Ticker", "Naziv", "Podaci", "Valuta", "Cijena", "Fer (DCF)", "Cilj za ulaz",
            "Potencijal (%)", "F-Score (0-9)", "Z-Score", "ROIC (%)", "RSI (14)",
            "vs 200 SMA (%)", "Signal"
        ] if c in df.columns]

        st.dataframe(df[prikaz_kolone], use_container_width=True, hide_index=True)

# --- TAB 2: SEMAFOR ZA DANAS + BOLLINGER + MFI + MACD ---
with tab2:
    c1, c2 = st.columns([2, 1])
    with c1:
        odabrani_teh = st.selectbox("Odaberi dionicu:", st.session_state.tickers, key="teh_select")
    with c2:
        tf_izbor = st.selectbox("Vremenski period svijeće:", ["5m", "30m", "1h", "6h", "12h", "1d"], index=5)

    if odabrani_teh:
        hist_t = dohvati_svijece(odabrani_teh, tf_izbor)
        if not hist_t.empty and len(hist_t) > 35:
            hist_t["BB_MID"] = hist_t["Close"].rolling(20).mean()
            bb_std = hist_t["Close"].rolling(20).std()
            hist_t["BB_UP"] = hist_t["BB_MID"] + 2 * bb_std
            hist_t["BB_LOW"] = hist_t["BB_MID"] - 2 * bb_std
            hist_t["RSI"] = izracunaj_rsi(hist_t["Close"], 14)
            hist_t["MFI"] = izracunaj_mfi(hist_t, 14)
            hist_t["MACD"], hist_t["MACD_SIG"], hist_t["MACD_HIST"] = izracunaj_macd(hist_t["Close"])

            zadnja = hist_t.iloc[-1]
            predzadnja = hist_t.iloc[-2]
            vrijeme_zadnje = hist_t.index[-1].strftime("%d.%m.%Y. %H:%M")

            uvjet_rsi = pd.notna(zadnja["RSI"]) and zadnja["RSI"] < 35
            uv
