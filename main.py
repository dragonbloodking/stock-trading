import argparse
import csv
from datetime import datetime, timedelta
from pathlib import Path

try:
    import akshare as ak
except Exception:
    ak = None


def read_price_rows(csv_path):
    rows = []
    with open(csv_path, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for line in reader:
            if not line.get("date") or not line.get("close"):
                continue
            date = datetime.strptime(line["date"].strip(), "%Y-%m-%d").date()
            close = float(line["close"])
            volume = int(line["volume"]) if line.get("volume") else 0
            rows.append({"date": date, "close": close, "volume": volume})
    rows.sort(key=lambda r: r["date"])
    return rows


def fetch_prices_akshare(symbol, start_date, end_date, adjust):
    if ak is None:
        raise SystemExit("akshare is not installed. Run: python -m pip install akshare")
    df = ak.stock_zh_a_hist(
        symbol=symbol,
        period="daily",
        start_date=start_date,
        end_date=end_date,
        adjust=adjust,
    )
    if df is None or df.empty:
        raise SystemExit("No market data returned. Check symbol or date range.")
    df = df.rename(columns={"??": "date", "??": "close", "???": "volume"})
    rows = []
    for _, row in df.iterrows():
        rows.append(
            {
                "date": datetime.strptime(str(row["date"]), "%Y-%m-%d").date(),
                "close": float(row["close"]),
                "volume": int(row.get("volume", 0) or 0),
            }
        )
    rows.sort(key=lambda r: r["date"])
    return rows


def sma(values, period):
    if len(values) < period:
        return None
    return sum(values[-period:]) / period


def rsi(values, period):
    if len(values) < period + 1:
        return None
    gains = 0.0
    losses = 0.0
    for i in range(-period, 0):
        delta = values[i] - values[i - 1]
        if delta > 0:
            gains += delta
        else:
            losses -= delta
    avg_gain = gains / period
    avg_loss = losses / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def make_decision(short_sma, long_sma, rsi_value):
    trend = 1 if short_sma > long_sma else -1
    if rsi_value < 30:
        rsi_signal = 1
    elif rsi_value > 70:
        rsi_signal = -1
    else:
        rsi_signal = 0
    score = trend + rsi_signal
    if score >= 2:
        return "BUY"
    if score <= -2:
        return "SELL"
    return "HOLD"


def main():
    parser = argparse.ArgumentParser(description="A-share helper (offline + AkShare)")
    parser.add_argument(
        "--file",
        default="data/sample.csv",
        help="CSV path with date,close,volume columns",
    )
    parser.add_argument("--symbol", help="A-share symbol, e.g. 000001")
    parser.add_argument("--start", help="Start date YYYYMMDD")
    parser.add_argument("--end", help="End date YYYYMMDD")
    parser.add_argument(
        "--adjust",
        default="qfq",
        choices=["", "qfq", "hfq"],
        help="Adjust type: '' (none), qfq, hfq",
    )
    parser.add_argument("--sma-short", type=int, default=10, help="Short SMA period")
    parser.add_argument("--sma-long", type=int, default=30, help="Long SMA period")
    parser.add_argument("--rsi", type=int, default=14, help="RSI period")
    args = parser.parse_args()

    if args.symbol:
        today = datetime.today().date()
        default_start = (today - timedelta(days=200)).strftime("%Y%m%d")
        default_end = today.strftime("%Y%m%d")
        start_date = args.start or default_start
        end_date = args.end or default_end
        rows = fetch_prices_akshare(args.symbol, start_date, end_date, args.adjust)
    else:
        csv_path = Path(args.file)
        if not csv_path.exists():
            raise SystemExit(f"Data file not found: {csv_path}")
        rows = read_price_rows(csv_path)

    closes = [r["close"] for r in rows]
    need = max(args.sma_long, args.rsi + 1)
    if len(closes) < need:
        raise SystemExit(f"Not enough data: need {need}, got {len(closes)}")

    short_sma = sma(closes, args.sma_short)
    long_sma = sma(closes, args.sma_long)
    rsi_value = rsi(closes, args.rsi)
    decision = make_decision(short_sma, long_sma, rsi_value)

    latest = rows[-1]
    print("=== A-share Helper (AkShare ready) ===")
    print(f"Latest date: {latest['date']}")
    print(f"Latest close: {latest['close']:.2f}")
    print(f"SMA{args.sma_short}: {short_sma:.2f}")
    print(f"SMA{args.sma_long}: {long_sma:.2f}")
    print(f"RSI{args.rsi}: {rsi_value:.2f}")
    print(f"Suggestion: {decision}")
    print("Note: This demo is for learning only, not investment advice.")


if __name__ == "__main__":
    main()
