import streamlit as st
import akshare as ak
import pandas as pd
from datetime import datetime, timedelta
import sqlite3
import os

# 页面配置：全屏宽屏
st.set_page_config(page_title="专属A股量化看盘软件", page_icon="📈", layout="wide", initial_sidebar_state="expanded")

# 隐藏多余元素
st.markdown("""
    <style>
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    [data-testid="stSidebar"] { min-width: 300px; max-width: 300px; }
    </style>
    """, unsafe_allow_html=True)

st.title("📈 我的专属A股量化看盘软件")
st.markdown("### 包含自选股监控与全市场四大异动池（涨停/跌停/炸板/强势）")

# 初始化数据库
def init_db():
    conn = sqlite3.connect('stock_data.db')
    c = conn.cursor()
    # 创建全量行情缓存表（只存一份最新的全市场数据）
    c.execute('''CREATE TABLE IF NOT EXISTS spot_cache 
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT, timestamp TEXT)''')
    # 创建异动池缓存表
    c.execute('''CREATE TABLE IF NOT EXISTS pool_cache 
                 (pool_type TEXT, date TEXT, data TEXT, timestamp TEXT)''')
    conn.commit()
    conn.close()

init_db()

# 从数据库读取缓存（增加了防崩溃保护）
def get_cache(table, key_col=None, key_val=None, max_age_minutes=5):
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
                # 尝试解析 JSON，如果失败则返回 None
                return pd.read_json(data_str)
    except Exception as e:
        # 如果读取或解析出错，返回 None，让程序去服务器重新拉取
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
        # 全量数据只保留最新的一份
        c.execute(f"DELETE FROM {table}")
        c.execute(f"INSERT INTO {table} (data, timestamp) VALUES (?, ?)", 
                  (data_str, timestamp_str))
    
    conn.commit()
    conn.close()

# 侧边栏设置
with st.sidebar:
    st.header("⚙️ 监控设置")
    stock_input = st.text_area("输入自选股代码(用英文逗号隔开):", "600519,000001,300750", height=100)
    
    st.divider()
    manual_refresh = st.button("🔄 手动获取最新数据", use_container_width=True, type="primary")
    
    st.divider()
    st.success("✅ 终极稳定版：全量拉取+本地筛选，5分钟缓存，彻底告别限流！")
    st.info("💡 提示：想看最新数据时，手动点击上面的按钮即可。")

# 【核心优化】：获取全量行情并筛选自选股
def get_watchlist_data(codes):
    # 1. 先尝试从数据库读取全量缓存（5分钟内有效）
    df_all = get_cache('spot_cache', max_age_minutes=5)
    
    if df_all is None:
        # 2. 缓存失效，从服务器拉取全量数据
        try:
            with st.spinner("正在从服务器拉取全市场数据..."):
                df_all = ak.stock_zh_a_spot_em()
            # 3. 写入数据库缓存
            set_cache('spot_cache', df_all)
        except Exception as e:
            st.error(f"获取全市场数据失败: {e}")
            return pd.DataFrame()
    
    # 4. 从全量数据中筛选出自选股
    code_list = [c.strip() for c in codes.split(',') if c.strip()]
    df_watchlist = df_all[df_all['代码'].isin(code_list)]
    
    return df_watchlist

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
                df = ak.stock_dt_pool_em(date=date_str)
            elif pool_type == "炸板池":
                df = ak.stock_zb_pool_em(date=date_str)
            elif pool_type == "强势股池":
                df = ak.stock_gp_zt_pool_em(date=date_str)
            else:
                return pd.DataFrame()
            
            # 3. 写入数据库缓存
            set_cache('pool_cache', df, 'pool_type', cache_key)
        except Exception as e:
            st.warning(f"获取{pool_type}失败: {e}")
            return pd.DataFrame()
    
    return df

# 定义一个通用的显示函数，确保代码和名称在最前面
def display_pool(df, pool_name):
    if not df.empty:
        # 智能识别名称列（兼容不同接口可能返回的列名）
        name_col = '名称' if '名称' in df.columns else ('股票名称' if '股票名称' in df.columns else None)
        code_col = '代码' if '代码' in df.columns else ('股票代码' if '股票代码' in df.columns else None)
        
        # 重新排列列顺序，把代码和名称放最前面，接着是连板数、涨跌幅等核心指标
        preferred_cols = [code_col, name_col, '连板数', '涨跌幅', '最新价', '换手率', '流通市值', '所属行业']
        # 过滤掉不存在的列
        show_cols = [col for col in preferred_cols if col in df.columns and col is not None]
        
        # 如果还有其他列，也加在后面
        other_cols = [col for col in df.columns if col not in show_cols]
        final_cols = show_cols + other_cols
        
        st.dataframe(df[final_cols], use_container_width=True, hide_index=True)
    else:
        st.info(f"暂无{pool_name}数据")

# 主逻辑
if manual_refresh or 'df_spot' not in st.session_state:
    today_str = datetime.now().strftime('%Y%m%d')
    
    # 1. 展示自选股
    st.subheader("🎯 自选股实时监控")
    df_spot = get_watchlist_data(stock_input)
    
    if not df_spot.empty:
        show_cols = ['代码', '名称', '最新价', '涨跌幅', '涨跌额', '成交量', '成交额', '换手率', '量比', '市盈率-动态']
        show_cols = [col for col in show_cols if col in df_spot.columns]
        st.dataframe(df_spot[show_cols], use_container_width=True, hide_index=True)
        st.session_state['df_spot'] = df_spot
    else:
        st.info("未找到自选股数据，请检查代码是否正确。")

    st.divider()

    # 2. 展示四大异动池
    st.subheader("🔥 全市场四大异动池")
    
    tab1, tab2, tab3, tab4 = st.tabs(["🔴 涨停池", "🟢 跌停池", "💥 炸板池", "🚀 强势股池"])
    
    with tab1:
        df_zt = get_pool_data("涨停池", today_str)
        if not df_zt.empty:
            st.metric(label="今日涨停家数", value=f"{len(df_zt)} 只")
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
