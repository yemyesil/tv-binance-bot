import os, json
from flask import Flask, request, jsonify
from binance.client import Client
from binance.exceptions import BinanceAPIException

app = Flask(__name__)

API_KEY     = os.environ.get("BINANCE_API_KEY", "")
API_SECRET  = os.environ.get("BINANCE_API_SECRET", "")
TESTNET     = os.environ.get("TESTNET", "false").lower() == "true"
DEFAULT_LEV = int(os.environ.get("LEVERAGE", "5"))

if not API_KEY or not API_SECRET:
    print("⚠️  BINANCE_API_KEY / BINANCE_API_SECRET boş! ENV eklenmeli.")

client = Client(API_KEY, API_SECRET, testnet=TESTNET)

@app.get("/health")
def health():
    return jsonify({"ok": True, "testnet": TESTNET})

def _ensure_leverage(symbol, lev):
    try:
        client.futures_change_leverage(symbol=symbol, leverage=lev)
    except BinanceAPIException as e:
        # Leverage zaten aynıysa ya da izin yoksa, devam edelim
        print(f"leverage warn: {e.message}")

def _notional_to_qty(symbol, usdt):
    # Basit dönüştürme: son fiyatı çekip yaklaşık miktar hesapla
    price = float(client.futures_symbol_ticker(symbol=symbol)["price"])
    if price <= 0:
        raise ValueError("Geçersiz fiyat")
    qty = round(usdt / price, 6)  # 6 ondalık yeterli
    return max(qty, 0.0001)

@app.post("/webhook")
def webhook():
    try:
        data = request.get_json(force=True, silent=False)
    except Exception:
        return jsonify({"ok": False, "error": "invalid_json"}), 400

    # Beklenen alanlar
    action      = str(data.get("action", "")).upper()
    symbol      = str(data.get("symbol") or data.get("pair") or "BTCUSDT").upper()
    order_type  = str(data.get("order_type", "market")).upper()  # MARKET/LIMIT
    leverage    = int(data.get("leverage", DEFAULT_LEV))
    # miktar: qty_usdt veya amount (USDT)
    usdt_amt    = data.get("qty_usdt", data.get("amount", 5))

    if not action.startswith("ENTER-"):
        return jsonify({"ok": False, "error": "unknown_action"}), 400

    side = "BUY" if "LONG" in action else "SELL" if "SHORT" in action else None
    if side is None:
        return jsonify({"ok": False, "error": "action_needs_LONG_or_SHORT"}), 400

    try:
        _ensure_leverage(symbol, leverage)
        qty = _notional_to_qty(symbol, float(usdt_amt))

        order_kwargs = dict(
            symbol=symbol,
            side=side,
            type=order_type,   # MARKET
            quantity=qty
        )
        res = client.futures_create_order(**order_kwargs)
        return jsonify({"ok": True, "placed": res})
    except BinanceAPIException as e:
        return jsonify({"ok": False, "binance_error": e.message}), 400
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400

if __name__ == "__main__":
    # Lokal çalıştırma için:
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
