import datetime as dt

import os

import pandas as pd
import requests
import streamlit as st

try:
    import akshare as ak
except Exception:
    ak = None


st.set_page_config(page_title="A-Share AI Assistant", layout="wide")

st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600&family=Space+Grotesk:wght@500;600;700&display=swap');

:root {
  --bg-1: #0b132b;
  --bg-2: #111827;
  --accent: #f59e0b;
  --accent-2: #22d3ee;
  --ink: #e2e8f0;
  --muted: #94a3b8;
  --card: rgba(15, 23, 42, 0.65);
  --card-border: rgba(148, 163, 184, 0.25);
}

html, body, [class*="css"]  {
  font-family: "DM Sans", system-ui, -apple-system, sans-serif;
  color: var(--ink);
}

.stApp {
  background: radial-gradient(900px 500px at 15% -10%, rgba(34, 211, 238, 0.18), transparent 60%),
              radial-gradient(900px 500px at 85% -10%, rgba(245, 158, 11, 0.18), transparent 55%),
              linear-gradient(180deg, var(--bg-1), var(--bg-2));
}

h1, h2, h3 {
  font-family: "Space Grotesk", system-ui, sans-serif;
  letter-spacing: 0.2px;
}

.card {
  background: var(--card);
  border: 1px solid var(--card-border);
  border-radius: 16px;
  padding: 18px 20px;
  backdrop-filter: blur(8px);
}

.card-title {
  font-size: 0.85rem;
  text-transform: uppercase;
  letter-spacing: 1.2px;
  color: var(--muted);
  margin-bottom: 8px;
}

.metric {
  font-size: 1.7rem;
  font-weight: 600;
}

.badge {
  display: inline-block;
  padding: 4px 10px;
  border-radius: 999px;
  background: rgba(245, 158, 11, 0.15);
  color: #fbbf24;
  font-size: 0.8rem;
  border: 1px solid rgba(245, 158, 11, 0.35);
}

.chat-box {
  border: 1px solid var(--card-border);
  border-radius: 14px;
  background: rgba(15, 23, 42, 0.6);
  padding: 12px 14px;
}

@media (prefers-reduced-motion: reduce) {
  * {
    animation: none !important;
    transition: none !important;
  }
}
</style>
""",
    unsafe_allow_html=True,
)


@st.cache_data(show_spinner=False)
def load_data(symbol, start_date, end_date, adjust):
    if ak is None:
        raise RuntimeError("akshare not installed")
    df = ak.stock_zh_a_hist(
        symbol=symbol,
        period="daily",
        start_date=start_date,
        end_date=end_date,
        adjust=adjust,
    )
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.rename(columns={"日期": "date", "收盘": "close", "成交量": "volume"})
    df["date"] = pd.to_datetime(df["date"])
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0)
    df = df.dropna(subset=["close"]).sort_values("date")
    return df


def compute_rsi(series, period):
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)
    avg_gain = gain.rolling(period).mean()
    avg_loss = loss.rolling(period).mean()
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    return rsi


def make_decision(short_sma, long_sma, rsi_value, volume_ratio, vol_value, vol_threshold):
    trend = 1 if short_sma > long_sma else -1
    if rsi_value < 30:
        rsi_signal = 1
    elif rsi_value > 70:
        rsi_signal = -1
    else:
        rsi_signal = 0
    if volume_ratio >= 1.5:
        volume_signal = 1
    elif volume_ratio <= 0.7:
        volume_signal = -1
    else:
        volume_signal = 0
    vol_signal = -1 if vol_value >= vol_threshold else 0
    score = trend + rsi_signal + volume_signal + vol_signal
    if score >= 2:
        return "买入"
    if score <= -2:
        return "卖出"
    return "观望"


def build_answer(question, latest, short_sma, long_sma, rsi_value, decision, volume_ratio, vol_value):
    q = question.lower()
    if "买" in question or "卖" in question or "建议" in question:
        return (
            f"当前建议是 {decision}。短期均线 {short_sma:.2f} 与长期均线 {long_sma:.2f} 的关系"
            f"决定趋势方向，RSI {rsi_value:.1f} 用于判断超买/超卖。"
        )
    if "rsi" in q or "超买" in question or "超卖" in question:
        state = "中性"
        if rsi_value < 30:
            state = "偏超卖"
        elif rsi_value > 70:
            state = "偏超买"
        return f"RSI 当前为 {rsi_value:.1f}，状态：{state}。"
    if "均线" in question or "sma" in q:
        trend = "上行" if short_sma > long_sma else "下行"
        return f"短期均线 {short_sma:.2f}，长期均线 {long_sma:.2f}，趋势判断为 {trend}。"
    if "成交量" in question or "量能" in question:
        return f"成交量相对值为 {volume_ratio:.2f}，高于 1.5 视为放量，低于 0.7 视为缩量。"
    if "波动" in question or "波动率" in question:
        return f"波动率（近20日）为 {vol_value:.2%}，越高表示短期风险更大。"
    if "风险" in question:
        return "建议结合大盘环境、成交量与回撤控制，不要仅依赖单一指标。"
    return (
        f"最新收盘 {latest:.2f}，SMA短期 {short_sma:.2f}，SMA长期 {long_sma:.2f}，"
        f"RSI {rsi_value:.1f}，综合建议 {decision}。"
    )


def call_openai(messages, model):
    try:
        import openai  # type: ignore
    except Exception as exc:
        return None, f"未安装 openai 包: {exc}"
    if not os.getenv("OPENAI_API_KEY"):
        return None, "未检测到 OPENAI_API_KEY"
    try:
        client = openai.OpenAI()
        resp = client.chat.completions.create(model=model, messages=messages)
        return resp.choices[0].message.content, None
    except Exception as exc:
        return None, f"OpenAI 调用失败: {exc}"


def call_ollama(messages, model):
    payload = {"model": model, "messages": messages, "stream": False}
    try:
        resp = requests.post("http://localhost:11434/api/chat", json=payload, timeout=30)
        if resp.status_code != 200:
            return None, f"Ollama 返回 {resp.status_code}"
        data = resp.json()
        return data.get("message", {}).get("content", ""), None
    except Exception as exc:
        return None, f"Ollama 调用失败: {exc}"


def call_zhipu(messages, model):
    api_key = os.getenv("ZHIPU_API_KEY")
    if not api_key:
        return None, "未检测到 ZHIPU_API_KEY"
    payload = {"model": model, "messages": messages}
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    try:
        resp = requests.post(
            "https://open.bigmodel.cn/api/paas/v4/chat/completions",
            json=payload,
            headers=headers,
            timeout=30,
        )
        if resp.status_code != 200:
            return None, f"智谱返回 {resp.status_code}: {resp.text}"
        data = resp.json()
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        return content, None
    except Exception as exc:
        return None, f"智谱调用失败: {exc}"


st.markdown("# A股智能分析助手")
st.markdown("用 A 股历史行情 + 技术指标，给出买卖辅助建议，并支持问答。")

with st.sidebar:
    st.markdown("## 参数")
    symbol = st.text_input("股票代码", value="000001")
    today = dt.date.today()
    start_date = st.date_input("开始日期", value=today - dt.timedelta(days=200))
    end_date = st.date_input("结束日期", value=today)
    adjust = st.selectbox("复权", options=["qfq", "hfq", ""], index=0)
    sma_short = st.number_input("SMA短期", min_value=3, max_value=60, value=10)
    sma_long = st.number_input("SMA长期", min_value=10, max_value=200, value=30)
    rsi_period = st.number_input("RSI周期", min_value=5, max_value=30, value=14)
    volume_window = st.number_input("成交量均值窗口", min_value=5, max_value=60, value=20)
    vol_window = st.number_input("波动率窗口", min_value=5, max_value=60, value=20)
    vol_threshold = st.number_input("波动率阈值(%)", min_value=1.0, max_value=10.0, value=3.0)
    limit_pct = st.selectbox("涨跌停阈值", options=[5, 10, 20], index=1)

    st.markdown("## 问答模式")
    qa_mode = st.selectbox("模式", options=["规则", "OpenAI", "Ollama", "智谱"], index=0)
    openai_model = st.text_input("OpenAI 模型", value="gpt-4o-mini")
    ollama_model = st.text_input("Ollama 模型", value="qwen2.5:7b")
    zhipu_model = st.text_input("智谱模型", value="glm-4-plus")

if ak is None:
    st.error("未安装 AkShare，请先运行: python -m pip install akshare")
    st.stop()

with st.spinner("拉取行情数据..."):
    df = load_data(
        symbol,
        start_date.strftime("%Y%m%d"),
        end_date.strftime("%Y%m%d"),
        adjust,
    )

if df.empty:
    st.warning("没有获取到数据，请检查股票代码或日期范围。")
    st.stop()

df["sma_short"] = df["close"].rolling(int(sma_short)).mean()
df["sma_long"] = df["close"].rolling(int(sma_long)).mean()
df["rsi"] = compute_rsi(df["close"], int(rsi_period))
df["returns"] = df["close"].pct_change()
df["volatility"] = df["returns"].rolling(int(vol_window)).std()
df["volume_avg"] = df["volume"].rolling(int(volume_window)).mean()
df["volume_ratio"] = df["volume"] / df["volume_avg"]

latest_row = df.dropna().iloc[-1]
latest_close = float(latest_row["close"])
short_sma = float(latest_row["sma_short"])
long_sma = float(latest_row["sma_long"])
rsi_value = float(latest_row["rsi"])
vol_value = float(latest_row["volatility"])
volume_ratio = float(latest_row["volume_ratio"])
decision = make_decision(short_sma, long_sma, rsi_value, volume_ratio, vol_value, vol_threshold / 100.0)

prev_row = df.dropna().iloc[-2]
prev_close = float(prev_row["close"])
limit_move = (latest_close - prev_close) / prev_close * 100
limit_up = limit_move >= (limit_pct - 0.2)
limit_down = limit_move <= -(limit_pct - 0.2)
if limit_up or limit_down:
    decision = "观望"

left, right = st.columns([2.2, 1.0], gap="large")

with left:
    st.markdown("### 行情与指标")
    st.line_chart(df.set_index("date")[["close", "sma_short", "sma_long"]])

    st.markdown("### 问答助手")
    if "messages" not in st.session_state:
        st.session_state.messages = []

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    user_q = st.chat_input("问我：现在适合买吗？均线走势如何？成交量如何？")
    if user_q:
        st.session_state.messages.append({"role": "user", "content": user_q})
        if qa_mode == "规则":
            answer = build_answer(
                user_q,
                latest_close,
                short_sma,
                long_sma,
                rsi_value,
                decision,
                volume_ratio,
                vol_value,
            )
        else:
            system_prompt = (
                "你是A股辅助分析助手，禁止给出确定性投资承诺，不构成投资建议。"
                "请结合给定指标回答，简洁、可操作、解释原因。"
            )
            indicator_note = (
                f"最新收盘={latest_close:.2f}, SMA短期={short_sma:.2f}, SMA长期={long_sma:.2f}, "
                f"RSI={rsi_value:.1f}, 成交量相对值={volume_ratio:.2f}, "
                f"波动率(近{int(vol_window)}日)={vol_value:.2%}, "
                f"涨跌幅={limit_move:.2f}%, 涨跌停阈值={limit_pct}%"
            )
            messages = [{"role": "system", "content": system_prompt + indicator_note}]
            messages.extend(st.session_state.messages[-6:])
            if qa_mode == "OpenAI":
                answer, err = call_openai(messages, openai_model)
            elif qa_mode == "Ollama":
                answer, err = call_ollama(messages, ollama_model)
            else:
                answer, err = call_zhipu(messages, zhipu_model)
            if err or not answer:
                answer = f"LLM 调用失败，已回退规则回答。原因：{err}"
                answer = answer + "\n\n" + build_answer(
                    user_q,
                    latest_close,
                    short_sma,
                    long_sma,
                    rsi_value,
                    decision,
                    volume_ratio,
                    vol_value,
                )
        st.session_state.messages.append({"role": "assistant", "content": answer})
        with st.chat_message("assistant"):
            st.markdown(answer)

with right:
    st.markdown("### 关键指标")
    st.markdown(
        f"""
<div class="card">
  <div class="card-title">最新收盘</div>
  <div class="metric">{latest_close:.2f}</div>
</div>
""",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"""
<div class="card">
  <div class="card-title">SMA{int(sma_short)} / SMA{int(sma_long)}</div>
  <div class="metric">{short_sma:.2f} / {long_sma:.2f}</div>
</div>
""",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"""
<div class="card">
  <div class="card-title">RSI{int(rsi_period)}</div>
  <div class="metric">{rsi_value:.1f}</div>
</div>
""",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"""
<div class="card">
  <div class="card-title">综合建议</div>
  <div class="metric">{decision}</div>
  <div class="badge">非投资建议</div>
</div>
""",
        unsafe_allow_html=True,
    )

    st.markdown("### 解释模块")
    trend_text = "短期上穿" if short_sma > long_sma else "短期下穿"
    rsi_text = "超卖" if rsi_value < 30 else ("超买" if rsi_value > 70 else "中性")
    vol_text = "高波动" if vol_value >= (vol_threshold / 100.0) else "正常波动"
    volume_text = "放量" if volume_ratio >= 1.5 else ("缩量" if volume_ratio <= 0.7 else "平量")
    limit_text = "触及涨停/跌停" if (limit_up or limit_down) else "未触及涨跌停"
    st.markdown(
        f"""
<div class="card">
  <div class="card-title">规则阈值</div>
  <div>RSI &lt; 30 / &gt; 70</div>
  <div>成交量相对值 &lt; 0.7 / &gt; 1.5</div>
  <div>波动率阈值 {vol_threshold:.1f}%</div>
  <div>涨跌停阈值 {limit_pct}%</div>
</div>
""",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"""
<div class="card">
  <div class="card-title">当前解释</div>
  <div>趋势: {trend_text}</div>
  <div>RSI: {rsi_text}</div>
  <div>成交量: {volume_text} ({volume_ratio:.2f})</div>
  <div>波动率: {vol_text} ({vol_value:.2%})</div>
  <div>涨跌停: {limit_text} ({limit_move:.2f}%)</div>
</div>
""",
        unsafe_allow_html=True,
    )

st.caption("提示：这是演示工具，仅用于辅助分析，不构成投资建议。")
