import streamlit as st
import yfinance as tf
import pandas as pd
import sqlite3
from datetime import datetime

# 設定網頁
st.set_page_config(page_title="極簡資產管理與趨勢系統", layout="wide")
st.title("💼 極簡資產管理與趨勢系統")
st.markdown("---")

# ==================== 1. 資料庫與 Session 初始化 ====================
DB_NAME = "assets_history.db"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS daily_net_worth (
            date TEXT PRIMARY KEY,
            net_worth REAL
        )
    ''')
    conn.commit()
    conn.close()

def save_daily_net_worth(net_worth):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    today_str = datetime.today().strftime('%Y-%m-%d')
    cursor.execute('''
        INSERT OR REPLACE INTO daily_net_worth (date, net_worth)
        VALUES (?, ?)
    ''', (today_str, net_worth))
    conn.commit()
    conn.close()

def load_history_data():
    conn = sqlite3.connect(DB_NAME)
    df = pd.read_sql_query("SELECT * FROM daily_net_worth ORDER BY date ASC", conn)
    conn.close()
    if not df.empty:
        df['date'] = pd.to_datetime(df['date'])
    return df

init_db()

# 初始化資產數據
if 'cash' not in st.session_state:
    st.session_state.cash = 100000.0
if 'debts' not in st.session_state:
    st.session_state.debts = 50000.0
if 'stocks' not in st.session_state:
    st.session_state.stocks = [
        {"ticker": "2330.TW", "type": "台股", "shares": 1000, "cost": 600.0},
        {"ticker": "AAPL", "type": "美股", "shares": 10, "cost": 170.0}
    ]

# ==================== 2. 串接即時數據函數 ====================

# 獲取股票價格
@st.cache_data(ttl=3600)
def get_stock_price(ticker):
    try:
        stock = tf.Ticker(ticker)
        price = stock.history(period="1d")['Close'].iloc[-1]
        return round(price, 2)
    except:
        return None

# 新增：獲取即時美金兌台幣匯率
@st.cache_data(ttl=3600)
def get_usd_twd_rate():
    try:
        # yfinance 上的美金/台幣外匯代碼
        forex = tf.Ticker("USDTWD=X")
        rate = forex.history(period="1d")['Close'].iloc[-1]
        return round(rate, 4)
    except:
        return 32.0  # 萬一 yfinance 異常時的備用匯率

# 取得最新即時匯率
usd_to_twd = get_usd_twd_rate()

# ==================== 3. 側邊欄：資料輸入 ====================
st.sidebar.header("⚙️ 資產配置輸入")
st.session_state.cash = st.sidebar.number_input("現金總額 (TWD)", min_value=0.0, value=st.session_state.cash, step=1000.0)
st.session_state.debts = st.sidebar.number_input("負債總額 (TWD)", min_value=0.0, value=st.session_state.debts, step=1000.0)

st.sidebar.markdown("---")
st.sidebar.subheader("📈 新增/更新股票")
stock_type = st.sidebar.selectbox("市場種類", ["台股", "美股"])
ticker_input = st.sidebar.text_input("股票代碼 (e.g. 2330.TW / TSLA)").upper().strip()
shares_input = st.sidebar.number_input("持有股數", min_value=0.0, step=1.0)
cost_input = st.sidebar.number_input("平均買入成本", min_value=0.0, step=0.1)

if st.sidebar.button("確認提交標的"):
    if ticker_input:
        existing = next((item for item in st.session_state.stocks if item['ticker'] == ticker_input), None)
        if existing:
            existing['shares'] = shares_input
            existing['cost'] = cost_input
        else:
            st.session_state.stocks.append({"ticker": ticker_input, "type": stock_type, "shares": shares_input, "cost": cost_input})
        st.rerun()

# ==================== 4. 核心數據計算 ====================
total_investment_twd = 0.0
stock_data_list = []

for stock in st.session_state.stocks:
    current_price = get_stock_price(stock['ticker']) or stock['cost']
    total_cost = stock['shares'] * stock['cost']
    total_value = stock['shares'] * current_price
    
    # 這裡直接套用最新的即時美金匯率
    total_value_twd = total_value * usd_to_twd if stock['type'] == "美股" else total_value
    
    total_investment_twd += total_value_twd
    roi = ((total_value - total_cost) / total_cost * 100) if total_cost > 0 else 0.0
    currency = "USD" if stock['type'] == "美股" else "TWD"
    
    stock_data_list.append({
        "市場": stock['type'], "代碼": stock['ticker'], "持有股數": stock['shares'],
        "成本價": f"{stock['cost']} {currency}", "現價": f"{current_price} {currency}",
        "目前市值 (TWD)": round(total_value_twd, 0), "報酬率": f"{roi:.2f}%"
    })

total_assets = st.session_state.cash + total_investment_twd
net_worth = total_assets - st.session_state.debts

# 自動將每日最新淨資產存入 SQLite 資料庫
save_daily_net_worth(net_worth)

# ==================== 5. 主畫面渲染 ====================
# 頂部小工具提示最新匯率
st.caption(f"📢 目前即時美金匯率 (yfinance): **1 USD = {usd_to_twd} TWD**")

# 三大指標
col1, col2, col3 = st.columns(3)
col1.metric(label="總資產 (TWD)", value=f"${total_assets:,.0f}")
col2.metric(label="總負債 (TWD)", value=f"${st.session_state.debts:,.0f}")
col3.metric(label="淨資產 (TWD)", value=f"${net_worth:,.0f}")

st.markdown("---")

# 📉 線性追蹤區塊 (日、月、年切換)
st.subheader("📉 淨資產線性追蹤趨勢")
history_df = load_history_data()

if not history_df.empty:
    time_unit = st.radio("選擇追蹤單位：", ["日 (Daily)", "月 (Monthly)", "年 (Yearly)"], horizontal=True)
    chart_df = history_df.copy()
    
    if "月" in time_unit:
        chart_df = chart_df.resample('M', on='date').last().reset_index()
        chart_df['顯示時間'] = chart_df['date'].dt.strftime('%Y-%m')
    elif "年" in time_unit:
        chart_df = chart_df.resample('A', on='date').last().reset_index()
        chart_df['顯示時間'] = chart_df['date'].dt.strftime('%Y')
    else:
        chart_df['顯示時間'] = chart_df['date'].dt.strftime('%Y-%m-%d')
    
    # 繪製極簡折線圖
    st.line_chart(data=chart_df, x='顯示時間', y='net_worth', use_container_width=True)
else:
    st.info("正在建立初始歷史數據，持續使用幾天後將會呈現完整的線性趨勢圖。")

st.markdown("---")

# 下方明細欄位
main_col1, main_col2 = st.columns([1, 2])
with main_col1:
    st.subheader("💵 現金與負債")
    st.table(pd.DataFrame({
        "項目": ["現金資產", "總負債"],
        "金額 (TWD)": [st.session_state.cash, st.session_state.debts]
    }))

with main_col2:
    st.subheader("📈 股票投資追蹤")
    if stock_data_list:
        st.dataframe(pd.DataFrame(stock_data_list), use_container_width=True)
    else:
        st.info("暫無股票標的。")

# 清除與重置
if st.sidebar.button("🧹 清空所有股票資料"):
    st.session_state.stocks = []
    st.rerun()
  
