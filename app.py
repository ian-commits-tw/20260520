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
# 1. 連結 Google Sheets 與超強效防呆初始化
# ==========================================
DEFAULT_COLUMNS = ["日期", "現金_新台幣", "負債_信用卡"]

try:
    conn = st.connection("gsheets", type=GSheetsConnection)
    # 嘗試讀取資料
    df = conn.read(spreadsheet=SPREADSHEET_URL)
    
    # 如果讀出來是空的（例如只有空白列）
    if df is None or df.empty or len(df.columns) == 0:
        df = pd.DataFrame(columns=DEFAULT_COLUMNS)
except Exception as e:
    # 萬一連 read 都因為表格全空而崩潰，我們直接強制作出一個初始 DataFrame，不讓網頁掛掉
    df = pd.DataFrame(columns=DEFAULT_COLUMNS)
    # 偷偷在角落提示使用者，目前是安全暫存模式
    st.caption("ℹ️ 偵測到雲端表單為空，已自動啟動全新初始化配置。")

# 確保必要的「日期」欄位一定在最前面
if "日期" not in df.columns:
    df.insert(0, "日期", None)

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
            prefix = "投資項目_" if item_type == "投資項目 (股票/ETF)" else "現金_" if item_type == "現金資產" else "負債_"
            full_column_name = f"{prefix}{new_item_name}"
            
            if full_column_name in df.columns:
                st.sidebar.warning(f"⚠️ 項目「{new_item_name}」已經存在囉！")
            else:
                df[full_column_name] = 0
                try:
                    conn.update(spreadsheet=SPREADSHEET_URL, data=df)
                    st.sidebar.success(f"🎉 成功新增項目：{new_item_name}")
                    st.rerun()
                except Exception as e:
                    st.sidebar.error(f"同步到 Google Sheets 失敗: {e}")
        else:
            st.sidebar.error("❌ 請輸入項目名稱")

# ==========================================
# 3. 欄位分類與解析
# ==========================================
crypto_stock_cols = [col for col in df.columns if str(col).startswith("投資項目_")]
cash_cols = [col for col in df.columns if str(col).startswith("現金_")]
debt_cols = [col for col in df.columns if str(col).startswith("負債_")]

# 取得最新一筆紀錄，如果沒資料（全新表），就全給 0
if len(df) > 0 and not df.iloc[-1].isna().all():
    last_row = df.iloc[-1]
else:
    last_row = pd.Series(0, index=df.columns)

# ==========================================
# 4. 主頁面：編輯資產與負債
# ==========================================
st.subheader("📝 編輯今日資產與負債數值")
col1, col2 = st.columns(2)

# --- 左側：現金與負債 ---
with col1:
    st.markdown("### 💵 現金與負債明細 (可直接修改金額)")
    
    editable_data = []
    for col in cash_cols:
        val = last_row.get(col, 0)
        editable_data.append({"項目": col.replace("現金_", ""), "類別": "現金資產", "金額": float(val) if pd.notna(val) else 0.0})
    for col in debt_cols:
        val = last_row.get(col, 0)
        editable_data.append({"項目": col.replace("負債_", ""), "類別": "負債項目", "金額": float(val) if pd.notna(val) else 0.0})
    
    if len(editable_data) == 0:
        edit_df = pd.DataFrame(columns=["項目", "類別", "金額"])
    else:
        edit_df = pd.DataFrame(editable_data)
    
    edited_df = st.data_editor(
        edit_df, 
        column_config={"金額": st.column_config.NumberColumn("金額 (元)", format="$%d")},
        disabled=["項目", "類別"],
        key="asset_editor",
        use_container_width=True
    )

# --- 右側：投資項目 ---
with col2:
    st.markdown("### 📈 投資項目明細 (請輸入庫存持股數)")
    stock_quantities = {}
    stock_values = {}
    
    if len(crypto_stock_cols) == 0:
        st.info("💡 目前沒有投資項目，請先利用左側側邊欄新增項目。")
    
    for col in crypto_stock_cols:
        item_name = col.replace("投資項目_", "")
        val = last_row.get(col, 0)
        qty = st.number_input(f"{item_name} (持股數量)", min_value=0.0, value=float(val) if pd.notna(val) else 0.0, step=1.0)
        stock_quantities[col] = qty
        
        try:
            if qty > 0:
                ticker = yf.Ticker(item_name)
                price = ticker.history(period="1d")["Close"].iloc[-1]
                stock_values[item_name] = qty * price
                st.caption(f"💡 目前估算股價: {price:.2f} | 當前市值: {qty * price:,.2f}")
            else:
                stock_values[item_name] = 0.0
        except:
            stock_values[item_name] = qty
            if qty > 0:
                st.caption("⚠️ 無法獲取即時股價，將直接以數量作為金額計算")

# ==========================================
# 5. 計算總資產與淨資產
# ==========================================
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
    new_record = {"日期": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S")}
    
    if not edited_df.empty:
        for _, row in edited_df.iterrows():
            prefix = "現金_" if row["類別"] == "現金資產" else "負債_"
            new_record[f"{prefix}{row['項目']}"] = row["金額"]
        
    for col, qty in stock_quantities.items():
        new_record[col] = qty
        
    for col in df.columns:
        if col not in new_record:
            new_record[col] = 0
            
    new_row_df = pd.DataFrame([new_record])
    
    # 核心修正：如果原先 df 裡面什麼都沒有（或是只有一列全空），就直接讓新資料上陣
    if df.empty or (len(df) == 1 and (pd.isna(df.iloc[0]["日期"]) or df.iloc[0]["日期"] is None)):
        df_to_upload = new_row_df
    else:
        df_to_upload = pd.concat([df, new_row_df], ignore_index=True)
    
    try:
        # 強制用新整合的資料更新 Google Sheets
        conn.update(spreadsheet=SPREADSHEET_URL, data=df_to_upload)
        st.success("🎉 成功！已成功初始化您的 Google Sheet，並寫入第一筆資產紀錄囉！")
        st.balloons()
        st.rerun()
    except Exception as e:
        st.error(f"❌ 寫入 Google Sheets 失敗: {e}")

