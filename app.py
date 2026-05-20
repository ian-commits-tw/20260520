import streamlit as st
import pandas as pd
import yfinance as yf
from streamlit_gsheets import GSheetsConnection

st.set_page_config(page_title="資產管理系統", layout="wide")
st.title("💼 個人資產管理系統")

# ==========================================
# 🚨 請在下方引號內填入您的 Google Sheet 網址 🚨
# ==========================================
SPREADSHEET_URL = "https://docs.google.com/spreadsheets/d/1ORGgzpiVq9tAQHNf5tEaIIza2d9MdZOU91dreAHwR18/edit?usp=drivesdk"

# ==========================================
# 1. 連結 Google Sheets
# ==========================================
try:
    conn = st.connection("gsheets", type=GSheetsConnection)
    # 讀取現有資料 (加入 spreadsheet 參數)
    df = conn.read(spreadsheet=SPREADSHEET_URL)
except Exception as e:
    st.error(f"❌ 無法連結到 Google Sheets，請檢查憑證或網址是否正確。")
    st.info("💡 請確認您的 `app.py` 內是否已填入正確的 SPREADSHEET_URL，且專案的 .streamlit/secrets.toml 設定正確。")
    st.exception(e)
    st.stop()

# 確保必要的欄位存在，初始化資料結構
if df.empty or len(df.columns) == 0:
    df = pd.DataFrame(columns=["日期", "投資項目_台積電", "現金_新台幣", "負債_信用卡"])

# ==========================================
# 2. 功能：新增投資項目 (側邊欄)
# ==========================================
st.sidebar.header("➕ 新增資產/負債項目")
with st.sidebar.form("add_item_form"):
    new_item_name = st.text_input("項目名稱 (例如: 鴻海, 美金, 房貸)").strip()
    item_type = st.selectbox("項目類別", ["投資項目 (股票/ETF)", "現金資產", "負債項目"])
    submit_new_item = st.form_submit_button("新增項目")

    if submit_new_item:
        if new_item_name:
            # 根據類別加上前綴，方便後續分類
            prefix = "投資項目_" if item_type == "投資項目 (股票/ETF)" else "現金_" if item_type == "現金資產" else "負債_"
            full_column_name = f"{prefix}{new_item_name}"
            
            if full_column_name in df.columns:
                st.sidebar.warning(f"⚠️ 項目「{new_item_name}」已經存在囉！")
            else:
                # 幫資料表加上新的一欄，初始值給 0
                df[full_column_name] = 0
                try:
                    conn.update(spreadsheet=SPREADSHEET_URL, data=df)
                    st.sidebar.success(f"🎉 成功新增項目：{new_item_name}")
                    st.sidebar.caption("系統正在重新載入網頁...")
                    st.rerun()  # 重新整理網頁以載入新欄位
                except Exception as e:
                    st.sidebar.error(f"同步到 Google Sheets 失敗: {e}")
        else:
            st.sidebar.error("❌ 請輸入項目名稱")

# ==========================================
# 3. 欄位分類與解析
# ==========================================
# 分類找出目前表格內有的欄位（過濾掉空白或非預期欄位）
crypto_stock_cols = [col for col in df.columns if str(col).startswith("投資項目_")]
cash_cols = [col for col in df.columns if str(col).startswith("現金_")]
debt_cols = [col for col in df.columns if str(col).startswith("負債_")]

# 取得最新的一筆紀錄作為預設值，如果沒資料就給 0
last_row = df.iloc[-1] if len(df) > 0 else pd.Series(0, index=df.columns)

# ==========================================
# 4. 主頁面：編輯資產與負債
# ==========================================
st.subheader("📝 編輯今日資產與負債數值")
col1, col2 = st.columns(2)

# --- 左側：現金與負債 (可直接在表格內點擊修改金額) ---
with col1:
    st.markdown("### 💵 現金與負債明細 (可直接修改金額)")
    
    # 建立一個暫時的 DataFrame 供使用者編輯
    editable_data = []
    for col in cash_cols:
        editable_data.append({"項目": col.replace("現金_", ""), "類別": "現金資產", "金額": float(last_row.get(col, 0))})
    for col in debt_cols:
        editable_data.append({"項目": col.replace("負債_", ""), "類別": "負債項目", "金額": float(last_row.get(col, 0))})
    
    if len(editable_data) == 0:
        st.info("💡 目前沒有現金或負債項目，請先利用左側側邊欄新增項目。")
        edit_df = pd.DataFrame(columns=["項目", "類別", "金額"])
    else:
        edit_df = pd.DataFrame(editable_data)
    
    # 使用 st.data_editor 讓使用者能直接在網頁上改數字
    edited_df = st.data_editor(
        edit_df, 
        column_config={"金額": st.column_config.NumberColumn("金額 (元)", format="$%d")},
        disabled=["項目", "類別"],
        key="asset_editor",
        use_container_width=True
    )

# --- 右側：投資項目 (輸入庫存數量，系統自動查股價) ---
with col2:
    st.markdown("### 📈 投資項目明細 (請輸入庫存持股數)")
    stock_quantities = {}
    stock_values = {}
    
    if len(crypto_stock_cols) == 0:
        st.info("💡 目前沒有投資項目，請先利用左側側邊欄新增項目。")
    
    for col in crypto_stock_cols:
        item_name = col.replace("投資項目_", "")
        # 讓使用者輸入持股數量
        qty = st.number_input(f"{item_name} (持股數量)", min_value=0.0, value=float(last_row.get(col, 0)), step=1.0)
        stock_quantities[col] = qty
        
        # 嘗試用 yfinance 抓取即時股價 (假設項目名稱輸入的是股票代號如 2330.TW 或 AAPL)
        try:
            if qty > 0:
                ticker = yf.Ticker(item_name)
                # 取得最新收盤價
                price = ticker.history(period="1d")["Close"].iloc[-1]
                stock_values[item_name] = qty * price
                st.caption(f"💡 目前估算股價: {price:.2f} | 當前市值: {qty * price:,.2f}")
            else:
                stock_values[item_name] = 0.0
        except:
            # 如果抓不到股價（例如名稱不是標準代號），則將數量直接當作總價值
            stock_values[item_name] = qty
            if qty > 0:
                st.caption("⚠️ 無法獲取即時股價，將直接以數量作為金額計算")

# ==========================================
# 5. 計算總資產與淨資產
# ==========================================
# 從可編輯表格中篩選出新的現金與負債總額
if not edited_df.empty:
    total_cash = edited_df[edited_df["類別"] == "現金資產"]["金額"].sum()
    total_debt = edited_df[edited_df["類別"] == "負債項目"]["金額"].sum()
else:
    total_cash = 0
    total_debt = 0

total_investment = sum(stock_values.values())
net_worth = (total_cash + total_investment) - total_debt

st.hr()
st.subheader("📊 今日資產看板")
m_col1, m_col2, m_col3, m_col4 = st.columns(4)
m_col1.metric("💵 總現金資產", f"${total_cash:,.2f}")
m_col2.metric("📈 總投資市值", f"${total_investment:,.2f}")
m_col3.metric("🚨 總負債內容", f"${total_debt:,.2f}", delta_color="inverse")
m_col4.metric("💎 今日淨資產", f"${net_worth:,.2f}")

# ==========================================
# 6. 儲存紀錄到 Google Sheets
# ==========================================
st.divider()
if st.button("🚀 紀錄今日淨資產點並同步到雲端", type="primary", use_container_width=True):
    # 建立新的一行數據
    new_record = {"日期": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S")}
    
    # 寫入編輯後的現金資料
    if not edited_df.empty:
        for _, row in edited_df.iterrows():
            prefix = "現金_" if row["類別"] == "現金資產" else "負債_"
            new_record[f"{prefix}{row['項目']}"] = row["金額"]
        
    # 寫入投資項目的數量
    for col, qty in stock_quantities.items():
        new_record[col] = qty
        
    # 將新紀錄轉為 DataFrame 並與舊資料合併
    new_row_df = pd.DataFrame([new_record])
    df = pd.concat([df, new_row_df], ignore_index=True)
    
    try:
        conn.update(spreadsheet=SPREADSHEET_URL, data=df)
        st.success("🎉 成功將今日資產數據同步寫入 Google Sheet 試算表！")
    except Exception as e:
        st.error(f"❌ 寫入 Google Sheets 失敗: {e}")
