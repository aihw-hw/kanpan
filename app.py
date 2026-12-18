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
    # 创建自选股缓存表
    c.execute('''CREATE TABLE IF NOT EXISTS watchlist_cache 
                 (code TEXT, data TEXT, timestamp TEXT)''')
    # 创建异动池缓存表
    c.execute('''CREATE TABLE IF NOT EXISTS pool_cache 
                 (pool_type TEXT, date TEXT, data TEXT, timestamp TEXT)''')
    conn.commit()
    conn.close()

init_db()

# 从数据库读取缓存
def get_cache(table, key_col, key_val, max_age_minutes=5):
    conn = sqlite3.connect('stock_data.db')
    c = conn.cursor()
    c.execute(f"SELECT data, timestamp FROM {table} WHERE {key_col}=?", (key_val,))
    row = c.fetchone()
    conn.close()
    
    if row:
        data_str, timestamp_str = row
        timestamp = datetime.strptime(timestamp_str, '%Y-%m-%d %H:%M:%S')
        if datetime.now() - timestamp < timedelta(minutes=max_age_minutes):
            return pd.read_json(data_str)
    return None

# 写入数据库缓存
def set_cache(table, key_col, key_val, df):
    conn = sqlite3.connect('stock_data.db')
    c = conn.cursor()
    data_str = df.to_json()
    timestamp_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    # 先删除旧数据
    c.execute(f"DELETE FROM {table} WHERE {key_col}=?", (key_val,))
    # 插入新数据
    c.execute(f"INSERT INTO {table} ({key_col}, data, timestamp) VALUES (?, ?, ?)", 
              (key_val, data_str, timestamp_str))
    conn.commit()
    conn.close()

# 侧边栏设置
with st.sidebar:
    st.header("⚙️ 监控设置")
    stock_input = st.text_area("输入自选股代码(用英文逗号隔开):", "600519,000001,300750", height=100)
    
    st.divider()
    # 彻底取消自动刷新，改为手动触发
    manual_refresh = st.button("🔄 手动获取最新数据", use_container_width=True, type="primary")
    
    st.divider()
    st.success("✅ 终极防封版：采用 SQLite 本地数据库缓存，5分钟内不重复请求服务器！")
    st.info("💡 提示：想看最新数据时，手动点击上面的按钮即可。")

# 【核心修复】：使用 stock_bid_ask_em 接口获取单只股票实时盘口数据
def get_watchlist_data(codes):
    code_list = [c.strip() for c in codes.split(',') if c.strip()]
    df_list = []
    
    for code in code_list:
        # 1. 先尝试从数据库读取缓存（5分钟内有效）
        df = get_cache('watchlist_cache', 'code', code, max_age_minutes=5)
        
        if df is None:
            # 2. 缓存失效，从服务器拉取（使用正确的单只股票接口）
            try:
                # 使用 stock_bid_ask_em 接口，支持 symbol 参数
                df = ak.stock_bid_ask_em(symbol=code)
                
                # 将返回的键值对格式转换为单行 DataFrame
                # 接口返回的是 item 和 value 两列，需要转置
                df = df.set_index('item').T
                
                # 添加股票代码列
                df['代码'] = code
                
                # 3. 写入数据库缓存
                set_cache('watchlist_cache', 'code', code, df)
            except Exception as e:
                st.error(f"获取 {code} 数据失败: {e}")
                continue
        
        if not df.empty:
            df_list.append(df)
    
    if df_list:
        # 合并所有股票数据
        result_df = pd.concat(df_list, ignore_index=True)
        # 调整列顺序，把代码和名称放前面
        cols = ['代码', '名称'] + [c for c in result_df.columns if c not in ['代码', '名称']]
        result_df = result_df[[c for c in cols if c in result_df.columns]]
        return result_df
    return pd.DataFrame()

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
            set_cache('pool_cache', 'pool_type', cache_key, df)
        except Exception as e:
            st.warning(f"获取{pool_type}失败: {e}")
            return pd.DataFrame()
    
    return df

# 主逻辑
if manual_refresh or 'df_spot' not in st.session_state:
    today_str = datetime.now().strftime('%Y%m%d')
    
    # 1. 展示自选股
    st.subheader("🎯 自选股实时监控")
    with st.spinner("正在获取数据..."):
        df_spot = get_watchlist_data(stock_input)
    
    if not df_spot.empty:
        # 选择要显示的列（stock_bid_ask_em 返回的列名）
        show_cols = ['代码', '名称', '最新', '涨幅', '涨跌', '总手', '金额', '换手', '量比', '最高', '最低', '今开', '昨收']
        show_cols = [col for col in show_cols if col in df_spot.columns]
        st.dataframe(df_spot[show_cols], use_container_width=True, hide_index=True)
        st.session_state['df_spot'] = df_spot
    else:
        st.info("未找到自选股数据，请检查代码或等待限流解除。")

    st.divider()

    # 2. 展示四大异动池
    st.subheader("🔥 全市场四大异动池")
    
    tab1, tab2, tab3, tab4 = st.tabs(["🔴 涨停池", "🟢 跌停池", "💥 炸板池", "🚀 强势股池"])
    
    with tab1:
        df_zt = get_pool_data("涨停池", today_str)
        if not df_zt.empty:
            st.metric(label="今日涨停家数", value=f"{len(df_zt)} 只")
            zt_cols = ['代码', '名称', '连板数', '封板资金', '最新价', '涨跌幅', '换手率', '流通市值', '所属行业']
            zt_cols = [col for col in zt_cols if col in df_zt.columns]
            st.dataframe(df_zt[zt_cols].sort_values(by='连板数', ascending=False), use_container_width=True, hide_index=True)
        else:
            st.warning("暂无涨停数据（非交易时段或接口限流）")
            
    with tab2:
        df_dt = get_pool_data("跌停池", today_str)
        if not df_dt.empty:
            st.metric(label="今日跌停家数", value=f"{len(df_dt)} 只")
            st.dataframe(df_dt, use_container_width=True, hide_index=True)
        else:
            st.info("暂无跌停数据")
            
    with tab3:
        df_zb = get_pool_data("炸板池", today_str)
        if not df_zb.empty:
            st.metric(label="今日炸板家数", value=f"{len(df_zb)} 只")
            st.dataframe(df_zb, use_container_width=True, hide_index=True)
        else:
            st.info("暂无炸板数据")
            
    with tab4:
        df_qs = get_pool_data("强势股池", today_str)
        if not df_qs.empty:
            st.metric(label="今日强势股数量", value=f"{len(df_qs)} 只")
            st.dataframe(df_qs, use_container_width=True, hide_index=True)
        else:
            st.info("暂无强势股数据")

# 彻底取消自动刷新逻辑
