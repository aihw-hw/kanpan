import streamlit as st
import akshare as ak
import pandas as pd
from datetime import datetime, timedelta
import sqlite3

# 页面配置：全屏宽屏
st.set_page_config(page_title="全市场异动池复盘", page_icon="🔥", layout="wide", initial_sidebar_state="expanded")

# 隐藏多余元素
st.markdown("""
    <style>
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    [data-testid="stSidebar"] { min-width: 250px; max-width: 250px; }
    </style>
    """, unsafe_allow_html=True)

st.title("🔥 全市场四大异动池复盘")
st.markdown("### 专注涨停、跌停、炸板与强势股深度复盘")

# 初始化数据库
def init_db():
    conn = sqlite3.connect('stock_data.db')
    c = conn.cursor()
    # 创建异动池缓存表
    c.execute('''CREATE TABLE IF NOT EXISTS pool_cache 
                 (pool_type TEXT, date TEXT, data TEXT, timestamp TEXT)''')
    conn.commit()
    conn.close()

init_db()

# 从数据库读取缓存（增加了防崩溃保护）
def get_cache(table, key_col=None, key_val=None, max_age_minutes=15):
    try:
        conn = sqlite3.connect('stock_data.db')
        c = conn.cursor()
        
        if key_col and key_val:
            c.execute(f"SELECT data, timestamp FROM {table} WHERE {key_col}=?", (key_val,))
        else:
            c.execute(f"SELECT data, timestamp FROM {table} ORDER BY id DESC LIMIT 1")
            
        row = c.fetchone()
        conn.close()
        
        if row:
            data_str, timestamp_str = row
            timestamp = datetime.strptime(timestamp_str, '%Y-%m-%d %H:%M:%S')
            if datetime.now() - timestamp < timedelta(minutes=max_age_minutes):
                return pd.read_json(data_str)
    except Exception as e:
        print(f"缓存读取失败，将重新获取数据: {e}")
        return None
    return None

# 写入数据库缓存
def set_cache(table, df, key_col=None, key_val=None):
    conn = sqlite3.connect('stock_data.db')
    c = conn.cursor()
    data_str = df.to_json()
    timestamp_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    
    if key_col and key_val:
        c.execute(f"DELETE FROM {table} WHERE {key_col}=?", (key_val,))
        c.execute(f"INSERT INTO {table} ({key_col}, data, timestamp) VALUES (?, ?, ?)", 
                  (key_val, data_str, timestamp_str))
    else:
        c.execute(f"DELETE FROM {table}")
        c.execute(f"INSERT INTO {table} (data, timestamp) VALUES (?, ?)", 
                  (data_str, timestamp_str))
    
    conn.commit()
    conn.close()

# 侧边栏设置
with st.sidebar:
    st.header("⚙️ 数据控制")
    manual_refresh = st.button("🔄 手动获取最新数据", use_container_width=True, type="primary")
    
    st.divider()
    st.success("✅ 极速版：使用标准换手率，15分钟本地缓存，秒级加载！")
    st.info("💡 提示：想看最新数据时，手动点击上面的按钮即可。")

# 获取异动池数据（带数据库缓存，15分钟刷新一次）
def get_pool_data(pool_type, date_str):
    # 1. 先尝试从数据库读取缓存（15分钟内有效）
    cache_key = f"{pool_type}_{date_str}"
    df = get_cache('pool_cache', 'pool_type', cache_key, max_age_minutes=15)
    
    if df is None:
        # 2. 缓存失效，从服务器拉取
        try:
            if pool_type == "涨停池":
                df = ak.stock_zt_pool_em(date=date_str)
            elif pool_type == "跌停池":
                df = ak.stock_zt_pool_dtgc_em(date=date_str)
            elif pool_type == "炸板池":
                df = ak.stock_zt_pool_zbgc_em(date=date_str)
            elif pool_type == "强势股池":
                df = ak.stock_zt_pool_strong_em(date=date_str)
            else:
                return pd.DataFrame()
            
            # 3. 写入数据库缓存
            set_cache('pool_cache', df, 'pool_type', cache_key)
        except Exception as e:
            st.warning(f"获取{pool_type}失败: {e}")
            return pd.DataFrame()
    
    return df

# 定义一个通用的显示函数，处理单位转换和列排序
def display_pool(df, pool_name):
    if not df.empty:
        # 复制一份数据进行处理，避免修改原始缓存
        df_show = df.copy()
        
        # 1. 核心需求：将“流通市值”和“总市值”从“元”转换为“亿元”
        for col in ['流通市值', '总市值']:
            if col in df_show.columns:
                # 转换为亿元，并保留两位小数
                df_show[col] = (df_show[col] / 100000000).round(2)
                # 修改列名，加上单位提示
                df_show.rename(columns={col: f"{col}(亿)"}, inplace=True)
                
        # 2. 智能识别名称列
        name_col = '名称' if '名称' in df_show.columns else ('股票名称' if '股票名称' in df_show.columns else None)
        code_col = '代码' if '代码' in df_show.columns else ('股票代码' if '股票代码' in df_show.columns else None)
        
        # 3. 重新排列列顺序，把核心指标放最前面（直接使用原生的'换手率'）
        preferred_cols = [code_col, name_col, '连板数', '涨跌幅', '最新价', '换手率', '流通市值(亿)', '总市值(亿)', '所属行业']
        show_cols = [col for col in preferred_cols if col in df_show.columns and col is not None]
        
        other_cols = [col for col in df_show.columns if col not in show_cols]
        final_cols = show_cols + other_cols
        
        st.dataframe(df_show[final_cols], use_container_width=True, hide_index=True)
    else:
        st.info(f"暂无{pool_name}数据")

# 主逻辑
if manual_refresh or 'data_loaded' not in st.session_state:
    today_str = datetime.now().strftime('%Y%m%d')
    
    # 展示四大异动池
    tab1, tab2, tab3, tab4 = st.tabs(["🔴 涨停池", "🟢 跌停池", "💥 炸板池", "🚀 强势股池"])
    
    with tab1:
        df_zt = get_pool_data("涨停池", today_str)
        if not df_zt.empty:
            st.metric(label="今日涨停家数", value=f"{len(df_zt)} 只")
            # 按连板数降序排列
            display_pool(df_zt.sort_values(by='连板数', ascending=False) if '连板数' in df_zt.columns else df_zt, "涨停池")
            
    with tab2:
        df_dt = get_pool_data("跌停池", today_str)
        if not df_dt.empty:
            st.metric(label="今日跌停家数", value=f"{len(df_dt)} 只")
            display_pool(df_dt, "跌停池")
            
    with tab3:
        df_zb = get_pool_data("炸板池", today_str)
        if not df_zb.empty:
            st.metric(label="今日炸板家数", value=f"{len(df_zb)} 只")
            display_pool(df_zb, "炸板池")
            
    with tab4:
        df_qs = get_pool_data("强势股池", today_str)
        if not df_qs.empty:
            st.metric(label="今日强势股数量", value=f"{len(df_qs)} 只")
            display_pool(df_qs, "强势股池")
            
    st.session_state['data_loaded'] = True
