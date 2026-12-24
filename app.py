import os, json, socket, datetime, time, requests, whois
from concurrent.futures import ThreadPoolExecutor
from google import genai
from google.genai import types
from tavily import TavilyClient
from ddgs import DDGS
import gradio as gr

API_KEYS = [k for k in [os.environ.get('GEMINI_API_KEY'), os.environ.get('GEMINI_API_KEY_2')] if k]
key_idx = 0
tavily = TavilyClient(api_key=os.environ.get('TAVILY_API_KEY'))

DATA_DIR = "agent_data"
os.makedirs(DATA_DIR, exist_ok=True)
SHOPPING_FILE = os.path.join(DATA_DIR, "agent_shopping_memory.json")
TRADING_FILE = os.path.join(DATA_DIR, "crypto_trading_journal.json")

DEFAULT_PRODUCTS = [
    {"item": "محول كاربلاي اللاسلكي OTTOCAST", "qty": 3, "unit_aed": 125.0, "unit_sell_mad": 750.0, "total_weight_kg": 0.12, "bag": "حقيبة يد"},
    {"item": "نظارات لينوفو الذكية بكاميرا HD", "qty": 3, "unit_aed": 120.0, "unit_sell_mad": 699.0, "total_weight_kg": 0.45, "bag": "حقيبة يد"},
    {"item": "ميكروفون DJI Mic Mini", "qty": 2, "unit_aed": 295.0, "unit_sell_mad": 1500.0, "total_weight_kg": 0.30, "bag": "حقيبة يد"},
    {"item": "كاميرا مراقبة Blink Mini 2K", "qty": 4, "unit_aed": 60.0, "unit_sell_mad": 450.0, "total_weight_kg": 0.40, "bag": "حقيبة شحن"},
    {"item": "عطور إماراتية 100مل لطافة وأرماف", "qty": 10, "unit_aed": 64.0, "unit_sell_mad": 320.0, "total_weight_kg": 5.00, "bag": "حقيبة شحن"},
    {"item": "بخاخات عطور جيبية 10مل لباقة 109 MAD", "qty": 20, "unit_aed": 5.5, "unit_sell_mad": 55.0, "total_weight_kg": 0.60, "bag": "حقيبة شحن"},
    {"item": "المبخرة الإلكترونية المحمولة", "qty": 5, "unit_aed": 35.0, "unit_sell_mad": 250.0, "total_weight_kg": 1.00, "bag": "حقيبة يد"},
    {"item": "حزام الهاتف المضاد للسرقة", "qty": 5, "unit_aed": 12.0, "unit_sell_mad": 139.0, "total_weight_kg": 0.40, "bag": "حقيبة شحن"},
    {"item": "حزام تمارين الدفع والورك إسطنبول", "qty": 5, "unit_aed": 11.0, "unit_sell_mad": 159.0, "total_weight_kg": 0.90, "bag": "حقيبة شحن"},
    {"item": "ملابس رياضية أصلية BOGO دبي", "qty": 6, "unit_aed": 45.0, "unit_sell_mad": 280.0, "total_weight_kg": 1.50, "bag": "حقيبة يد"}
]
if not os.path.exists(SHOPPING_FILE):
    with open(SHOPPING_FILE, "w", encoding="utf-8") as f: json.dump(DEFAULT_PRODUCTS, f, ensure_ascii=False, indent=2)

def get_full_crypto_briefing(symbols: str = "ETH,SOL") -> str:
    """جلب التحليل الفني (RSI/EMA/دعم/مقاومة) والسيولة الحية لعدة عملات بالتوازي."""
    coin_map = {"BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana", "XRP": "ripple", "BNB": "binancecoin", "DOGE": "dogecoin", "ADA": "cardano", "AVAX": "avalanche-2", "LINK": "chainlink", "TON": "the-open-network"}
    coins = [coin_map.get(s.upper().replace("USDT", "").strip(), s.lower().strip()) for s in symbols.split(",")]
    def fetch_one(cid):
        try:
            u1 = "https://api." + "coingecko.com" + f"/api/v3/coins/{cid}/market_chart?vs_currency=usd&days=14"
            prices = [p[1] for p in requests.get(u1, timeout=6).json()["prices"]]
            diffs = [prices[i] - prices[i-1] for i in range(1, len(prices))]
            gains = sum(d for d in diffs[-14:] if d > 0) / 14
            losses = abs(sum(d for d in diffs[-14:] if d < 0)) / 14
            rsi = 100 - (100 / (1 + (gains / losses))) if losses > 0 else 100
            ema20, ema50 = sum(prices[-20:]) / 20, sum(prices[-50:]) / 50
            trend = "صاعد 📈" if prices[-1] > ema20 > ema50 else ("هابط 📉" if prices[-1] < ema20 < ema50 else "متذبذب ↔️")
            return f"- {cid.upper()}: السعر ${prices[-1]:,.4f} | الاتجاه: {trend} | RSI(14): {rsi:.1f} | EMA20: ${ema20:,.4f} | EMA50: ${ema50:,.4f} | مقاومة: ${max(prices[-48:]):,.4f} | دعم: ${min(prices[-48:]):,.4f}"
        except Exception as e:
            return f"- {cid}: تعذر الجلب ({e})"
    def fetch_liquidity():
        try:
            u2 = "https://api." + "coingecko.com" + "/api/v3/coins/markets?vs_currency=usd&order=volume_desc&per_page=5&page=1"
            res = requests.get(u2, timeout=6).json()
            return "أعلى 5 سيولة (24س): " + " | ".join([f"{c['symbol'].upper()}: ${c['total_volume']:,.0f}" for c in res])
        except Exception:
            return ""
    with ThreadPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(fetch_one, coins))
        liq = ex.submit(fetch_liquidity).result()
    return "\n".join(results) + "\n" + liq
  
def search_market_and_deals(query: str) -> str:
    """بحث عميق عن الصفقات والأسعار وأخبار الكريبتو."""
    try:
        res = tavily.search(query=query, search_depth="advanced", max_results=5)
        return "\n".join([f"- {r['title']} ({r['url']}): {r['content'][:350]}" for r in res['results']]) or "لا توجد نتائج."
    except Exception as e:
        return f"خطأ بحث: {e}"

def multi_source_search(query: str) -> str:
    """بحث مجاني غير محدود من مصادر متعددة لمقارنة الأسعار."""
    try:
        res = list(DDGS().text(query, max_results=5))
        return "\n".join([f"- {r['title']} ({r['href']}): {r['body']}" for r in res]) or "لا توجد نتائج."
    except Exception as e:
        return f"خطأ بحث: {e}"

def read_full_webpage(url: str) -> str:
    """قراءة محتوى صفحة أي منتج أو مقال بالكامل."""
    try:
        r = requests.get("https://" + "r.jina.ai/" + url.strip(), timeout=15)
        return r.text[:4000] if r.status_code == 200 else f"تعذر فتح الرابط: {r.status_code}"
    except Exception as e:
        return f"خطأ قراءة الصفحة: {e}"

def calculate_profit_margin(buy_price_aed: float, sell_price_mad: float) -> str:
    """حساب التكلفة بالدرهم المغربي وصافي الربح."""
    cost = round(buy_price_aed * 2.72, 2)
    profit = round(sell_price_mad - cost, 2)
    margin = round((profit / sell_price_mad) * 100, 1) if sell_price_mad > 0 else 0
    return f"التكلفة: {cost} MAD | الربح: {profit} MAD | الهامش: {margin}%"

def check_domain_whois(domain_name: str) -> str:
    """فحص توفر الدومينات عبر WHOIS و DNS الحقيقي."""
    d = domain_name.lower().strip().replace("https://", "").replace("http://", "").replace("www.", "")
    try:
        w = whois.whois(d)
        if w.domain_name:
            return f"❌ {d} محجوز (ينتهي: {w.expiration_date})"
    except Exception:
        pass
    try:
        socket.gethostbyname(d)
        return f"❌ {d} نشط ومحجوز (DNS)."
    except socket.gaierror:
        link = "https://www." + "https://namecheap.com" + d
        return f"✅ {d} متاح للتسجيل! ({link})"

def save_to_memory(item_name: str, quantity: int, buy_price_aed: float, sell_price_mad: float, weight_grams: int, bag_type: str) -> str:
    """حفظ منتج جديد في الذاكرة."""
    data = json.load(open(SHOPPING_FILE, "r", encoding="utf-8")) if os.path.exists(SHOPPING_FILE) else []
    data.append({"item": item_name, "qty": quantity, "unit_aed": buy_price_aed, "unit_sell_mad": sell_price_mad, "total_weight_kg": round((weight_grams * quantity) / 1000, 2), "bag": bag_type})
    json.dump(data, open(SHOPPING_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return f"تم حفظ {item_name} في الذاكرة."

def audit_baggage_and_budget() -> str:
    """مراجعة الوزن (7 كغ يد / 32 كغ شحن الكويتية) والميزانية."""
    if not os.path.exists(SHOPPING_FILE):
        return "القائمة فارغة."
    data = json.load(open(SHOPPING_FILE, "r", encoding="utf-8"))
    hand = sum(d["total_weight_kg"] for d in data if "يد" in d["bag"])
    chk = sum(d["total_weight_kg"] for d in data if "يد" not in d["bag"])
    aed = sum(d["unit_aed"] * d["qty"] for d in data)
    mad, rev = round(aed * 2.72, 2), sum(d["unit_sell_mad"] * d["qty"] for d in data)
    items = "\n".join([f"- {d['item']} (x{d['qty']}): {d['total_weight_kg']} كغ [{d['bag']}]" for d in data])
    return f"{items}\n\nيد: {round(hand,2)}/7 كغ | شحن: {round(chk,2)}/32 كغ | تكلفة: {aed} AED ({mad} MAD) | مبيعات: {rev} MAD | ربح صافي: {round(rev-mad,2)} MAD"

def log_crypto_trade(pair: str, pnl_usd: float, notes: str = "") -> str:
    """تسجيل صفقة كريبتو يومية ومراقبة سقف الصفقتين."""
    today = datetime.date.today().isoformat()
    trades = json.load(open(TRADING_FILE, "r", encoding="utf-8")) if os.path.exists(TRADING_FILE) else []
    cnt = len([t for t in trades if t["date"] == today]) + 1
    trades.append({"date": today, "pair": pair.upper(), "pnl_usd": pnl_usd, "notes": notes})
    json.dump(trades, open(TRADING_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return f"سُجلت {pair.upper()} ({pnl_usd:+}$). صفقات اليوم: {cnt}/2." + (" ⚠️ وصلت للحد الأقصى اليوم!" if cnt >= 2 else "")

def get_trading_stats() -> str:
    """إحصائيات سجل التداول."""
    if not os.path.exists(TRADING_FILE):
        return "السجل فارغ."
    trades = json.load(open(TRADING_FILE, "r", encoding="utf-8"))
    pnl = round(sum(t["pnl_usd"] for t in trades), 2)
    wins = len([t for t in trades if t["pnl_usd"] > 0])
    return f"الصفقات: {len(trades)} | الرابحة: {wins} ({round((wins/len(trades))*100,1)}%) | الصافي: {pnl:+}$"

instructions = (
    "أنت قائد فريق استشاري خارق لمستثمر مغربي (الرباط-إسطنبول-دبي رمضان 2027، ميزانية 30000 MAD، طيران العربية للذهاب والكويتية للعودة 6 مارس 32كغ شحن + 7كغ يد، سكن اقتصادي، بيع باقة عطرين 10مل بـ 109 MAD). "
    "استخدم audit_baggage_and_budget لمراجعة المنتجات، و multi_source_search و read_full_webpage لأسعار المنتجات. "
    "استخدم get_full_crypto_briefing لبيانات العملات والسيولة دفعة واحدة، و log_crypto_trade لتسجيل الصفقات (حد 2/يوم). "
    "استخدم check_domain_whois لفحص دومينات .com من كلمتين عبر WHOIS. "
    "طبق النقد الذاتي داخل تفكيرك للتحقق من دقة الأرقام وواقعية السوق المغربي قبل الرد."
)

tools_list = [get_full_crypto_briefing, search_market_and_deals, multi_source_search, read_full_webpage, calculate_profit_margin, check_domain_whois, save_to_memory, audit_baggage_and_budget, log_crypto_trade, get_trading_stats]
CANDIDATES = ["gemini-pro-latest", "gemini-flash-latest", "gemini-2.5-pro", "gemini-2.5-flash"]

def resilient_max_chat(msg, hist):
    global key_idx
    c = types.GenerateContentConfig(
        system_instruction=instructions,
        tools=tools_list,
        thinking_config=types.ThinkingConfig(thinking_budget=4096),
        automatic_function_calling=types.AutomaticFunctionCallingConfig(maximum_remote_calls=3),
        temperature=0.3
    )
    last_err = ""
    for attempt in range(2):
        for model_name in CANDIDATES:
            for _ in range(len(API_KEYS)):
                try:
                    active_client = genai.Client(api_key=API_KEYS[key_idx])
                    res = active_client.models.generate_content(model=model_name, contents=msg, config=c).text
                    tag = "" if "pro" in model_name else f"\n\n*(⚡ {model_name} + Deep Thinking)*"
                    return res + tag
                except Exception as e:
                    last_err = f"[{model_name}]: {str(e)}"
                    if "429" in str(e) and len(API_KEYS) > 1:
                        key_idx = (key_idx + 1) % len(API_KEYS)
                    else:
                        break
        time.sleep(3)
    return f"⚠️ ضغط لحظي على خوادم جوجل، أعد المحاولة بعد ثوانٍ:\n{last_err}"

gr.ChatInterface(
    fn=resilient_max_chat,
    title="👑 غرفة العمليات الخارقة (24/7 Cloud Edition)",
    description="أقصى قوة ذكاء + التفكير العميق + النقد الذاتي + بحث متعدد المصادر + تحليل فني حي"
).launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 7860)))
