import streamlit as st
import akshare as ak
import pandas as pd
from datetime import datetime, timedelta
import sqlite3
import time

# 页面配置：全屏宽屏
st.set_page_config(page_title="全市场异动池与概念统计", page_icon="🔥", layout="wide", initial_sidebar_state="expanded")

# 隐藏多余元素
st.markdown("""
    <style>
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    [data-testid="stSidebar"] { min-width: 250px; max-width: 250px; }
    </style>
    """, unsafe_allow_html=True)

st.title("🔥 全市场异动池与概念涨跌停统计")
st.markdown("### 专注涨停、跌停、炸板、强势股与概念题材深度复盘")

# 初始化数据库
def init_db():
    conn = sqlite3.connect('stock_data.db')
    c = conn.cursor()
    # 创建异动池缓存表
    c.execute('''CREATE TABLE IF NOT EXISTS pool_cache 
                 (pool_type TEXT, date TEXT, data TEXT, timestamp TEXT)''')
    # 创建概念统计缓存表
    c.execute('''CREATE TABLE IF NOT EXISTS concept_cache 
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT, timestamp TEXT)''')
    conn.commit()
    conn.close()

init_db()

# 从数据库读取缓存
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
    st.success("✅ 概念统计版：已加入全市场概念板块涨跌停统计。")
    st.info("💡 提示：首次计算概念涨跌停需要获取成分股，加载稍慢，请耐心等待。")

# 获取异动池数据
def get_pool_data(pool_type, date_str):
    cache_key = f"{pool_type}_{date_str}"
    df = get_cache('pool_cache', 'pool_type', cache_key, max_age_minutes=15)
    
    if df is None:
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
            
            set_cache('pool_cache', df, 'pool_type', cache_key)
        except Exception as e:
            st.warning(f"获取{pool_type}失败: {e}")
            return pd.DataFrame()
    
    return df

# 核心功能：统计所有概念板块的涨跌停家数
def get_concept_stats():
    # 1. 先尝试从数据库读取缓存（15分钟内有效）
    df_concept = get_cache('concept_cache', max_age_minutes=15)
    
    if df_concept is not None:
        return df_concept

    # 2. 缓存失效，开始计算
    with st.spinner("正在获取全市场股票行情及概念板块列表，请稍候..."):
        try:
            # 获取全市场实时行情（用于判断涨跌停）
            df_spot = ak.stock_zh_a_spot_em()
            # 筛选出涨停和跌停的股票
            # 主板10%，创业板/科创板20%，ST股5%。这里为了简化，用涨跌幅绝对值判断
            df_spot['涨跌幅'] = pd.to_numeric(df_spot['涨跌幅'], errors='coerce')
            zt_stocks = set(df_spot[df_spot['涨跌幅'] >= 9.9]['代码'])
            dt_stocks = set(df_spot[df_spot['涨跌幅'] <= -9.9]['代码'])
            
            # 获取所有概念板块
            df_concepts = ak.stock_board_concept_name_em()
            
            concept_stats = []
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            total_concepts = len(df_concepts)
            
            for idx, row in df_concepts.iterrows():
                concept_name = row['板块名称']
                try:
                    # 获取该概念板块的成分股
                    df_cons = ak.stock_board_concept_cons_em(symbol=concept_name)
                    cons_codes = set(df_cons['代码'])
                    
                    # 计算该概念下的涨停和跌停家数
                    zt_count = len(cons_codes.intersection(zt_stocks))
                    dt_count = len(cons_codes.intersection(dt_stocks))
                    
                    concept_stats.append({
                        '概念名称': concept_name,
                        '涨停家数': zt_count,
                        '跌停家数': dt_count
                    })
                except:
                    # 如果某个板块获取失败，跳过
                    pass
                
                # 更新进度条
                progress = (idx + 1) / total_concepts
                progress_bar.progress(progress)
                status_text.text(f"正在统计概念板块... ({idx+1}/{total_concepts}) {concept_name}")
                time.sleep(0.05) # 防止请求过快
                
            progress_bar.empty()
            status_text.empty()
            
            # 转换为 DataFrame 并按涨停家数降序排列
            df_result = pd.DataFrame(concept_stats)
            df_result = df_result.sort_values(by='涨停家数', ascending=False).reset_index(drop=True)
            
            # 写入缓存
            set_cache('concept_cache', df_result)
            
            return df_result
            
        except Exception as e:
            st.error(f"获取概念板块数据失败: {e}")
            return pd.DataFrame()

# 定义一个通用的显示函数
def display_pool(df, pool_name):
    if not df.empty:
        df_show = df.copy()
        
        for col in ['流通市值', '总市值']:
            if col in df_show.columns:
                df_show[col] = (df_show[col] / 100000000).round(2)
                df_show.rename(columns={col: f"{col}(亿)"}, inplace=True)
                
        name_col = '名称' if '名称' in df_show.columns else ('股票名称' if '股票名称' in df_show.columns else None)
        code_col = '代码' if '代码' in df_show.columns else ('股票代码' if '股票代码' in df_show.columns else None)
        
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
    
    # 使用 Tabs 区分不同模块
    tab_concept, tab1, tab2, tab3, tab4 = st.tabs(["📊 概念涨跌停统计", "🔴 涨停池", "🟢 跌停池", "💥 炸板池", "🚀 强势股池"])
    
    # 1. 概念板块统计（放在第一个 Tab）
    with tab_concept:
        st.markdown("#### 📈 全市场概念板块涨跌停家数统计（按涨停家数降序）")
        df_concept_stats = get_concept_stats()
        if not df_concept_stats.empty:
            # 横向展示，设置高度
            st.dataframe(df_concept_stats, use_container_width=True, hide_index=True, height=600)
        else:
            st.warning("暂无概念板块统计数据。")

    # 2. 涨停池
    with tab1:
        df_zt = get_pool_data("涨停池", today_str)
        if not df_zt.empty:
            st.metric(label="今日涨停家数", value=f"{len(df_zt)} 只")
            display_pool(df_zt.sort_values(by='连板数', ascending=False) if '连板数' in df_zt.columns else df_zt, "涨停池")
            
    # 3. 跌停池
    with tab2:
        df_dt = get_pool_data("跌停池", today_str)
        if not df_dt.empty:
            st.metric(label="今日跌停家数", value=f"{len(df_dt)} 只")
            display_pool(df_dt, "跌停池")
            
    # 4. 炸板池
    with tab3:
        df_zb = get_pool_data("炸板池", today_str)
        if not df_zb.empty:
            st.metric(label="今日炸板家数", value=f"{len(df_zb)} 只")
            display_pool(df_zb, "炸板池")
            
    # 5. 强势股池
    with tab4:
        df_qs = get_pool_data("强势股池", today_str)
        if not df_qs.empty:
            st.metric(label="今日强势股数量", value=f"{len(df_qs)} 只")
            display_pool(df_qs, "强势股池")
            
    st.session_state['data_loaded'] = True
