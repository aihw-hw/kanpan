import streamlit as st
import pandas as pd
import akshare as ak
import time

st.set_page_config(page_title="我的专属看盘软件", layout="wide")
st.title("📈 我的专属A股看盘软件")

# 侧边栏设置
st.sidebar.header("⚙️ 设置")
default_codes = "600519,000001,300750"
stock_codes = st.sidebar.text_input("输入股票代码(用英文逗号隔开):", default_codes)
auto_refresh = st.sidebar.checkbox("开启自动刷新", value=True)
refresh_interval = st.sidebar.slider("刷新间隔(秒)", 5, 60, 10)

# 获取行情数据的函数
@st.cache_data(ttl=5) # 缓存5秒
def get_stock_data(codes):
    try:
        # 这里使用akshare获取东方财富的实时行情
        df = ak.stock_zh_a_spot_em()
        # 筛选出我们需要的股票
        code_list = [c.strip() for c in codes.split(',')]
        df = df[df['代码'].isin(code_list)]
        # 只保留需要的列
        df = df[['代码', '名称', '最新价', '涨跌幅', '涨跌额', '成交量', '成交额', '换手率', '量比', '市盈率-动态']]
        return df
    except Exception as e:
        st.error(f"获取数据失败: {e}")
        return pd.DataFrame()

# 主程序循环
if stock_codes:
    while True:
        df = get_stock_data(stock_codes)
        if not df.empty:
            # 展示数据表格
            st.dataframe(df, use_container_width=True)
            
            # 展示涨跌幅对比图
            st.subheader("📊 涨跌幅对比")
            import plotly.express as px
            fig = px.bar(df, x='名称', y='涨跌幅', color='涨跌幅', color_continuous_scale=['green', 'red'])
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.warning("未找到股票数据，请检查代码是否正确。")
            
        # 控制刷新
        if auto_refresh:
            time.sleep(refresh_interval)
            st.rerun()
        else:
            break
