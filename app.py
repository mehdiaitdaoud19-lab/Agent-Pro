import os
import requests
import feedparser
from datetime import datetime, timezone

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

ACCOUNT_BALANCE = 10.0
MAX_RISK_PERCENT = 0.015  # 1.5% = 0.15$
LEVERAGE = 5

def calculate_rsi(closes, period=14):
    if len(closes) < period + 1:
        return 50.0
    gains, losses = [], []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0))
        losses.append(max(-diff, 0))
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100 - (100 / (1 + rs)), 2)

def get_market_opportunities():
    base_okx = "https://www.okx." + "com/api/v5/market/"
    url = base_okx + "tickers?instType=SWAP"
    res = requests.get(url, timeout=10).json()
    tickers = res.get("data", [])
    
    usdt_pairs = [t for t in tickers if t["instId"].endswith("-USDT-SWAP")]
    top_pairs = sorted(usdt_pairs, key=lambda x: float(x.get("volCcy24h", 0)), reverse=True)[:15]
    
    btc_price = next((float(t["last"]) for t in usdt_pairs if t["instId"] == "BTC-USDT-SWAP"), 0)
    opportunities = []
    
    for pair in top_pairs:
        inst_id = pair["instId"]
        clean_symbol = inst_id.replace("-USDT-SWAP", "USDT")
        price = float(pair["last"])
        
        kline_url = base_okx + f"candles?instId={inst_id}&bar=1H&limit=30"
        kline_res = requests.get(kline_url, timeout=10).json()
        candles = kline_res.get("data", [])
        if not candles:
            continue
            
        closes = [float(c[4]) for c in reversed(candles)]
        rsi = calculate_rsi(closes)
        
        if rsi <= 30:
            sl = round(price * 0.99, 4)
            tp = round(price * 1.025, 4)
            opportunities.append(f"🟢 *شراء (Long):* `{clean_symbol}` | السعر: `{price}$` | RSI: `{rsi}`\n   🎯 هدف: `{tp}$` | 🛑 وقف: `{sl}$`")
        elif rsi >= 70:
            sl = round(price * 1.01, 4)
            tp = round(price * 0.975, 4)
            opportunities.append(f"🔴 *بيع (Short):* `{clean_symbol}` | السعر: `{price}$` | RSI: `{rsi}`\n   🎯 هدف: `{tp}$` | 🛑 وقف: `{sl}$`")
            
    return btc_price, opportunities

def get_latest_news():
    rss_url = "https://cointelegraph." + "com/rss"
    feed = feedparser.parse(rss_url)
    news_items = []
    for entry in feed.entries[:3]:
        title = entry.title
        link = entry.link
        news_items.append(f"• [{title}]({link})")
    return "\n".join(news_items) if news_items else "لا توجد أخبار عاجلة حالياً."

def send_telegram_report():
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    max_loss = round(ACCOUNT_BALANCE * MAX_RISK_PERCENT, 2)
    margin = round(ACCOUNT_BALANCE * 0.30, 2)
    
    try:
        btc_price, opps = get_market_opportunities()
        news = get_latest_news()
        
        opps_text = "\n\n".join(opps[:2]) if opps else "⏳ لا توجد عملة وصلت لمناطق التشبع (RSI 30/70) هذه الساعة. السوق تحت المراقبة."
        
        message = (
            f"📊 *التقرير الساعي للوكيل الكمي (V7.0)*\n"
            f"🕒 التوقيت: `{now_str}`\n"
            f"₿ سعر البيتكوين: `{btc_price}$`\n\n"
            f"🎯 *الفرص المستخرجة (فريم الساعة - تنفيذ Bybit):*\n{opps_text}\n\n"
            f"🛡️ *إعدادات الدخول الثابتة:*\n"
            f"• الهامش: `{margin}$` | الرافعة: `{LEVERAGE}x` | أقصى خسارة: `{max_loss}$`\n\n"
            f"📰 *أبرز أخبار الساعة:*\n{news}"
        )
        
        tg_url = "https://api.telegram." + f"org/bot{TELEGRAM_TOKEN}/sendMessage"
        payload = {
            "chat_id": CHAT_ID,
            "text": message,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True
        }
        requests.post(tg_url, json=payload, timeout=10)
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    send_telegram_report()
