import os
import requests
import feedparser
from datetime import datetime, timezone

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

ACCOUNT_BALANCE = 10.0
MAX_RISK_PERCENT = 0.015  # 1.5% = 0.15$
LEVERAGE = 5

def calculate_ema(prices, period):
    if len(prices) < period:
        return sum(prices) / len(prices)
    multiplier = 2 / (period + 1)
    ema = sum(prices[:period]) / period
    for price in prices[period:]:
        ema = (price - ema) * multiplier + ema
    return ema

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

def calculate_macd(closes):
    ema12 = calculate_ema(closes, 12)
    ema26 = calculate_ema(closes, 26)
    macd_line = ema12 - ema26
    # حساب خط الإشارة التقريبي من آخر 9 قيم
    macd_series = []
    for i in range(max(26, len(closes) - 15), len(closes) + 1):
        sub = closes[:i]
        macd_series.append(calculate_ema(sub, 12) - calculate_ema(sub, 26))
    signal_line = calculate_ema(macd_series, 9)
    return macd_line, signal_line

def calculate_atr(highs, lows, closes, period=14):
    if len(closes) < period + 1:
        return (highs[-1] - lows[-1])
    trs = []
    for i in range(1, len(closes)):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1])
        )
        trs.append(tr)
    return sum(trs[-period:]) / period

def get_candles(base_okx, inst_id, bar, limit):
    url = base_okx + f"candles?instId={inst_id}&bar={bar}&limit={limit}"
    res = requests.get(url, timeout=10).json()
    candles = res.get("data", [])
    if not candles:
        return None
    candles = list(reversed(candles))
    highs = [float(c[2]) for c in candles]
    lows = [float(c[3]) for c in candles]
    closes = [float(c[4]) for c in candles]
    volumes = [float(c[5]) for c in candles]
    return highs, lows, closes, volumes

def analyze_market():
    base_okx = "https://www.okx." + "com/api/v5/market/"
    url = base_okx + "tickers?instType=SWAP"
    res = requests.get(url, timeout=10).json()
    tickers = res.get("data", [])
    
    usdt_pairs = [t for t in tickers if t["instId"].endswith("-USDT-SWAP")]
    top_pairs = sorted(usdt_pairs, key=lambda x: float(x.get("volCcy24h", 0)), reverse=True)[:20]
    
    btc_price = next((float(t["last"]) for t in usdt_pairs if t["instId"] == "BTC-USDT-SWAP"), 0)
    btc_data = get_candles(base_okx, "BTC-USDT-SWAP", "4H", 210)
    btc_trend = "صاعد 🟢" if (btc_data and btc_data[2][-1] > calculate_ema(btc_data[2], 200)) else "هابط 🔴"
    
    opportunities = []
    
    for pair in top_pairs:
        inst_id = pair["instId"]
        clean_symbol = inst_id.replace("-USDT-SWAP", "USDT")
        price = float(pair["last"])
        
        # 1. فحص الاتجاه العام على فريم 4 ساعات (EMA 200)
        data_4h = get_candles(base_okx, inst_id, "4H", 210)
        if not data_4h or len(data_4h[2]) < 200:
            continue
        ema200_4h = calculate_ema(data_4h[2], 200)
        is_uptrend = price > ema200_4h
        
        # 2. فحص نقطة الدخول الدقيقة على فريم الساعة (1H)
        data_1h = get_candles(base_okx, inst_id, "1H", 50)
        if not data_1h:
            continue
        highs, lows, closes, volumes = data_1h
        
        rsi = calculate_rsi(closes)
        macd_line, signal_line = calculate_macd(closes)
        atr = calculate_atr(highs, lows, closes)
        avg_vol = sum(volumes[-10:-1]) / 9
        vol_spike = volumes[-1] > (avg_vol * 1.1)
        
        # شروط الشراء المؤسسي (Long)
        if is_uptrend and rsi <= 38 and macd_line > signal_line:
            score = 85 + (7 if vol_spike else 0)
            sl = round(price - (1.5 * atr), 4)
            tp = round(price + (3.0 * atr), 4)
            opportunities.append((
                score,
                f"🟢 *شراء مؤسسي (Long):* `{clean_symbol}` | الثقة: `{score}%`\n"
                f"   💵 الدخول: `{price}$` | RSI: `{rsi}` | الاتجاه 4H: صاعد\n"
                f"   🎯 الهدف (2R): `{tp}$` | 🛑 الوقف (ATR): `{sl}$`"
            ))
            
        # شروط البيع المؤسسي (Short)
        elif (not is_uptrend) and rsi >= 62 and macd_line < signal_line:
            score = 85 + (7 if vol_spike else 0)
            sl = round(price + (1.5 * atr), 4)
            tp = round(price - (3.0 * atr), 4)
            opportunities.append((
                score,
                f"🔴 *بيع مؤسسي (Short):* `{clean_symbol}` | الثقة: `{score}%`\n"
                f"   💵 الدخول: `{price}$` | RSI: `{rsi}` | الاتجاه 4H: هابط\n"
                f"   🎯 الهدف (2R): `{tp}$` | 🛑 الوقف (ATR): `{sl}$`"
            ))
            
    # ترتيب الفرص حسب أعلى درجة ثقة
    opportunities.sort(key=lambda x: x[0], reverse=True)
    return btc_price, btc_trend, [op[1] for op in opportunities]

def get_latest_news():
    rss_url = "https://cointelegraph." + "com/rss"
    feed = feedparser.parse(rss_url)
    news_items = []
    for entry in feed.entries[:3]:
        news_items.append(f"• [{entry.title}]({entry.link})")
    return "\n".join(news_items) if news_items else "لا توجد أخبار عاجلة حالياً."

def send_telegram_report():
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    max_loss = round(ACCOUNT_BALANCE * MAX_RISK_PERCENT, 2)
    margin = round(ACCOUNT_BALANCE * 0.30, 2)
    
    try:
        btc_price, btc_trend, opps = analyze_market()
        news = get_latest_news()
        
        opps_text = "\n\n".join(opps[:2]) if opps else "🛡️ *لا توجد فرصة تطابق شروط التأكيد الثلاثي هذه الساعة.* حماية رأس المال أولوية."
        
        message = (
            f"🏛️ *تقرير المحلل المؤسسي (Quantum V8.0)*\n"
            f"🕒 التوقيت: `{now_str}`\n"
            f"₿ البيتكوين: `{btc_price}$` (الاتجاه العام: {btc_trend})\n\n"
            f"🎯 *أقوى الفرص المؤكدة (تنفيذ Bybit):*\n{opps_text}\n\n"
            f"⚖️ *بروتوكول إدارة المخاطر الصارم:*\n"
            f"• الهامش: `{margin}$` | الرافعة: `{LEVERAGE}x` | أقصى خسارة: `{max_loss}$` (1.5%)\n"
            f"• الحد اليومي: صفقتان كحد أقصى في اليوم\n\n"
            f"📰 *رادار الأخبار الساعية:*\n{news}"
        )
        
        tg_url = "https://api.telegram." + f"org/bot{TELEGRAM_TOKEN}/sendMessage"
        payload = {
            "chat_id": CHAT_ID,
            "text": message,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True
        }
        requests.post(tg_url, json=payload, timeout=15)
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    send_telegram_report()
