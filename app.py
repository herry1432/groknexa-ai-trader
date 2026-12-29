import time
import os
from datetime import datetime, timezone

import pandas as pd
import requests
import streamlit as st
from paper_trading import PaperTradingAdapter
from paper_execution import execute_auto_entries

BASE_URL = "https://data-api.binance.vision"
WATCHLIST = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT"]
STARTING_BALANCE = 1000.0
MAX_OPEN_POSITIONS = 2
MAX_RISK_PER_TRADE_PERCENT = 1.0
DAILY_LOSS_LIMIT_PERCENT = 3.0
AUTO_STOP_LOSS_PERCENT = 2.0
AUTO_TAKE_PROFIT_PERCENT = 4.0


def api_error_category(error):
    """Classify common public API failures without exposing sensitive details."""
    if isinstance(error, requests.exceptions.Timeout):
        return "TIMEOUT"
    if isinstance(error, requests.exceptions.HTTPError):
        return "HTTP_ERROR"
    if isinstance(error, requests.exceptions.ConnectionError):
        return "CONNECTION_ERROR"
    if isinstance(error, ValueError):
        return "INVALID_DATA"
    if isinstance(error, requests.exceptions.RequestException):
        return "REQUEST_ERROR"
    return "UNKNOWN_ERROR"


def friendly_api_error(error, service="Market data"):
    """Return a short, user-friendly API error message."""
    messages = {
        "TIMEOUT": f"{service} request timed out. Please retry.",
        "HTTP_ERROR": f"{service} service returned an HTTP error. Please retry later.",
        "CONNECTION_ERROR": f"{service} connection failed. Check your internet and retry.",
        "INVALID_DATA": f"{service} returned invalid data. Please retry later.",
        "REQUEST_ERROR": f"{service} request failed. Please retry.",
        "UNKNOWN_ERROR": f"{service} could not be loaded. Please retry.",
    }
    return messages[api_error_category(error)]



def database_error_category(error):
    """Classify requests/httpx database failures without exposing provider details."""
    error_name = type(error).__name__
    error_module = type(error).__module__.lower()
    if isinstance(error, requests.exceptions.Timeout) or (
        "httpx" in error_module and "timeout" in error_name.lower()
    ):
        return "TIMEOUT"
    if isinstance(error, (requests.exceptions.ConnectionError, ConnectionError)) or (
        "httpx" in error_module
        and any(token in error_name.lower() for token in ("connect", "network"))
    ):
        return "CONNECTION_ERROR"
    return "DATABASE_ERROR"


def friendly_database_error(error):
    """Avoid exposing database credentials, URLs, or raw provider details."""
    category = database_error_category(error)
    if category == "TIMEOUT":
        return "Database request timed out. Please retry later."
    if category == "CONNECTION_ERROR":
        return "Database connection failed. Paper trading data may not sync until connection is restored."
    return "Database operation failed. Please check the database configuration."

def request_json(url, params=None, timeout=15):
    """Fetch JSON from an HTTP endpoint and raise a clear error for invalid JSON."""
    response = requests.get(url, params=params, timeout=timeout)
    response.raise_for_status()
    try:
        return response.json()
    except ValueError as error:
        raise ValueError("API returned invalid JSON data.") from error

st.set_page_config(page_title="GROKNEXA AI TRADER", page_icon="📈", layout="wide")
st.markdown("""
<style>
:root {
  --gx-bg: #070b14;
  --gx-panel: rgba(15, 23, 42, .88);
  --gx-border: rgba(88, 166, 255, .20);
  --gx-blue: #38bdf8;
  --gx-green: #34d399;
  --gx-muted: #94a3b8;
}
.stApp {
  background: radial-gradient(ellipse at 12% 0%, rgba(14, 116, 190, .20), transparent 34%),
              radial-gradient(ellipse at 92% 8%, rgba(16, 185, 129, .10), transparent 30%),
              linear-gradient(145deg, #070b14 0%, #0a1020 52%, #080d17 100%);
  color: #e7eefb;
}
[data-testid="stHeader"] {background: rgba(7, 11, 20, .72);}
[data-testid="stMetric"] {
  background: linear-gradient(145deg, rgba(19, 32, 54, .96), rgba(11, 19, 34, .96));
  border: 1px solid var(--gx-border); border-radius: 15px;
  padding: 16px 17px; box-shadow: 0 8px 26px rgba(0,0,0,.18);
}
[data-testid="stMetricLabel"] {color: #9fb1c9 !important; font-weight: 600;}
[data-testid="stMetricValue"] {color: #f1f7ff !important; font-weight: 750;}
[data-testid="stMetricDelta"] {font-weight: 650;}
.agent {
  background: linear-gradient(145deg, rgba(18, 32, 53, .98), rgba(10, 18, 32, .98));
  border: 1px solid var(--gx-border); border-radius: 15px;
  padding: 17px; min-height: 118px; box-shadow: 0 8px 24px rgba(0,0,0,.16);
}
.agent h4 {margin: 0 0 9px 0; color: #67e8f9; font-size: .94rem; letter-spacing: .04em;}
.small {color: var(--gx-muted); font-size: .85rem; line-height: 1.5;}
.stButton > button {
  border: 1px solid rgba(56,189,248,.42); border-radius: 11px;
  background: linear-gradient(110deg, rgba(14,116,190,.22), rgba(16,185,129,.14));
  color: #eaf6ff; font-weight: 650; transition: .18s ease;
}
.stButton > button:hover {border-color: #38bdf8; color: white; box-shadow: 0 0 18px rgba(56,189,248,.14);}
[data-testid="stDataFrame"] {border: 1px solid var(--gx-border); border-radius: 12px; overflow: hidden;}
hr {border-color: rgba(148,163,184,.16);}
h1, h2, h3 {letter-spacing: -.025em;}
@media (max-width: 640px) {
  [data-testid="stMetric"] {padding: 11px; border-radius: 12px;}
  .agent {min-height: 104px; padding: 13px;}
}
</style>
""", unsafe_allow_html=True)

st.title("📊 GROKNEXA AI TRADER")
st.caption("PRO ANALYTICS · Multi-agent crypto research · PAPER TRADING ONLY · Individual account login · No exchange account or API key required")

defaults = {
    "scan_history": [],
    "last_scan": None,
    "signals": [],
    "cash_balance": STARTING_BALANCE,
    "open_positions": [],
    "closed_trades": [],
    "next_trade_id": 1,
    "auto_trading_enabled": False,
    "daily_date": None,
    "daily_start_equity": None,
    "paper_account_loaded": False,
    "supabase_history_loaded": False,
    "close_save_unconfirmed": False,
}
for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value.copy() if isinstance(value, list) else value

# Authentication is verified with the user's access token before any service-role
# database operation. Service-role credentials remain server-side only.
supabase_client = None
supabase_error = None
auth_client = None
auth_user_id = None
try:
    from supabase import create_client

    supabase_url = st.secrets.get("SUPABASE_URL", os.getenv("SUPABASE_URL"))
    supabase_anon_key = st.secrets.get("SUPABASE_ANON_KEY", os.getenv("SUPABASE_ANON_KEY"))
    supabase_service_key = st.secrets.get(
        "SUPABASE_SERVICE_ROLE_KEY", os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    )
    if supabase_url and supabase_anon_key:
        auth_client = create_client(supabase_url, supabase_anon_key)
    if not supabase_url or not supabase_anon_key or not supabase_service_key:
        supabase_error = "Supabase configuration is incomplete. Check the three required Streamlit Secrets."
except Exception:
    supabase_error = "Supabase client could not be initialized. Check the app dependencies and Secrets."


def _response_value(response, key):
    """Read supabase-py response fields across supported response object shapes."""
    if isinstance(response, dict):
        return response.get(key)
    return getattr(response, key, None)


def _activate_authenticated_session(session):
    token = _response_value(session, "access_token")
    if not token:
        return False
    try:
        verified = auth_client.auth.get_user(token)
        user = _response_value(verified, "user")
        user_id = _response_value(user, "id") if user else None
        if not user_id:
            return False
        st.session_state.auth_access_token = token
        st.session_state.auth_user_id = str(user_id)
        st.session_state.paper_account_loaded = False
        st.session_state.supabase_history_loaded = False
        st.session_state.closed_trades = []
        st.session_state.open_positions = []
        st.session_state.cash_balance = STARTING_BALANCE
        st.session_state.next_trade_id = 1
        return True
    except Exception:
        return False


# Verify the token on every Streamlit rerun. Never trust a user-entered UID.
if auth_client is not None and st.session_state.get("auth_access_token"):
    try:
        verified = auth_client.auth.get_user(st.session_state.auth_access_token)
        verified_user = _response_value(verified, "user")
        auth_user_id = _response_value(verified_user, "id") if verified_user else None
        if auth_user_id:
            auth_user_id = str(auth_user_id)
        else:
            st.session_state.pop("auth_access_token", None)
            st.session_state.pop("auth_user_id", None)
    except Exception:
        st.session_state.pop("auth_access_token", None)
        st.session_state.pop("auth_user_id", None)

if auth_user_id:
    if st.button("Log out", key="groknexa_logout"):
        try:
            if auth_client is not None:
                auth_client.auth.sign_out()
        except Exception:
            pass
        st.session_state.pop("auth_access_token", None)
        st.session_state.pop("auth_user_id", None)
        st.session_state.paper_account_loaded = False
        st.session_state.supabase_history_loaded = False
        st.rerun()
    if supabase_service_key:
        try:
            supabase_client = create_client(supabase_url, supabase_service_key)
        except Exception:
            supabase_error = "Secure database connection could not be initialized."
else:
    st.subheader("🔐 GROKNEXA Account Login")
    st.caption("Create your own account or sign in. Each account has separate paper-trading data.")
    if not auth_client:
        st.error(supabase_error or "Supabase Auth is not configured.")
        st.info("Required Streamlit Secrets: SUPABASE_URL, SUPABASE_ANON_KEY, and SUPABASE_SERVICE_ROLE_KEY.")
        st.stop()
    login_tab, signup_tab = st.tabs(["Login", "Create account"])
    with login_tab:
        with st.form("groknexa_login_form"):
            login_email = st.text_input("Email", key="login_email")
            login_password = st.text_input("Password", type="password", key="login_password")
            login_submit = st.form_submit_button("Login", use_container_width=True)
        if login_submit:
            try:
                result = auth_client.auth.sign_in_with_password({"email": login_email.strip(), "password": login_password})
                session = _response_value(result, "session")
                if session and _activate_authenticated_session(session):
                    st.success("Login successful.")
                    st.rerun()
                else:
                    st.error("Login could not be completed. Check your email, password, and email confirmation.")
            except Exception:
                st.error("Login failed. Check your email, password, and email confirmation.")
    with signup_tab:
        with st.form("groknexa_signup_form"):
            signup_email = st.text_input("Email", key="signup_email")
            signup_password = st.text_input("Password (at least 8 characters)", type="password", key="signup_password")
            signup_confirm = st.text_input("Confirm password", type="password", key="signup_confirm_password")
            signup_submit = st.form_submit_button("Create account", use_container_width=True)
        if signup_submit:
            if not signup_email.strip() or len(signup_password) < 8:
                st.error("Enter a valid email and a password with at least 8 characters.")
            elif signup_password != signup_confirm:
                st.error("Passwords do not match.")
            else:
                try:
                    result = auth_client.auth.sign_up({"email": signup_email.strip(), "password": signup_password})
                    session = _response_value(result, "session")
                    if session and _activate_authenticated_session(session):
                        st.success("Account created and signed in.")
                        st.rerun()
                    else:
                        st.success("Account created. Check your email, confirm your address, then return here to log in.")
                except Exception:
                    st.error("Account could not be created. The email may already be registered, or Auth settings need checking.")
    st.stop()

if auth_user_id and supabase_client is None:
    st.error("Secure database is unavailable. Paper trading is paused until the database connection is restored.")
    st.stop()


def save_paper_account_state():
    """Persist paper cash, open positions and next trade ID."""
    if supabase_client is None:
        return False
    try:
        account = {
            "user_id": auth_user_id,
            "cash_balance": float(st.session_state.cash_balance),
            "open_positions": st.session_state.open_positions,
            "next_trade_id": int(st.session_state.next_trade_id),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        supabase_client.table("user_paper_accounts").upsert(
            account, on_conflict="user_id"
        ).execute()
        return True
    except Exception as error:
        st.warning("Paper account could not be saved. Please retry after checking the database connection.")
        return False


def load_paper_account_state():
    """Load the saved paper account once per browser app session."""
    if st.session_state.paper_account_loaded:
        return
    if supabase_client is None:
        st.session_state.paper_account_loaded = True
        return
    try:
        response = (
            supabase_client.table("user_paper_accounts")
            .select("*")
            .eq("user_id", auth_user_id)
            .limit(1)
            .execute()
        )
        rows = response.data or []
        if rows:
            account = rows[0]
            st.session_state.cash_balance = float(account["cash_balance"])
            st.session_state.open_positions = account["open_positions"] or []
            st.session_state.next_trade_id = int(account["next_trade_id"])
        else:
            if not save_paper_account_state():
                raise RuntimeError("Could not initialize the user's paper account.")
        st.session_state.paper_account_loaded = True
    except Exception:
        st.error("Paper account could not be loaded or initialized. Trading is paused to protect your data. Check that the reviewed database SQL has been run.")
        st.stop()


def persist_closed_trade(trade):
    """Legacy insert helper retained for diagnostics; live closes use the atomic RPC below."""
    if supabase_client is None:
        return False
    try:
        row = {
            "user_id": auth_user_id,
            "symbol": str(trade.get("symbol", "")),
            "side": str(trade.get("side", "LONG")),
            "entry_price": float(trade.get("entry_price", 0)),
            "exit_price": float(trade.get("exit_price", 0)),
            "quantity": float(trade.get("quantity", 0)),
            "pnl": float(trade.get("pnl_usdt", 0)),
            "status": "CLOSED",
            "exit_reason": str(trade.get("exit_reason", "")),
            "opened_at": trade.get("opened_at"),
            "closed_at": trade.get("closed_at"),
        }
        supabase_client.table("user_trade_history").insert(row).execute()
        return True
    except Exception:
        return False


def refresh_authoritative_account_state():
    """Reload this authenticated user's saved account and history after an idempotent retry."""
    if supabase_client is None or not auth_user_id:
        return False
    try:
        account_response = (
            supabase_client.table("user_paper_accounts")
            .select("cash_balance,open_positions,next_trade_id")
            .eq("user_id", auth_user_id).limit(1).execute()
        )
        accounts = account_response.data or []
        if not accounts:
            return False
        account = accounts[0]
        history_response = (
            supabase_client.table("user_trade_history")
            .select("*").eq("user_id", auth_user_id)
            .order("id", desc=True).limit(500).execute()
        )
        rows = history_response.data or []
        st.session_state.cash_balance = float(account["cash_balance"])
        st.session_state.open_positions = account["open_positions"] or []
        st.session_state.next_trade_id = int(account["next_trade_id"])
        st.session_state.closed_trades = [{
            "trade_id": row.get("app_trade_id") or row.get("id"),
            "symbol": row.get("symbol"), "side": row.get("side") or "LONG",
            "entry_price": float(row.get("entry_price") or 0),
            "exit_price": float(row.get("exit_price") or 0),
            "quantity": float(row.get("quantity") or 0),
            "pnl_usdt": float(row.get("pnl") or 0),
            "exit_reason": row.get("exit_reason") or "",
            "opened_at": row.get("opened_at") or "",
            "closed_at": row.get("closed_at") or "",
        } for row in rows]
        return True
    except Exception:
        return False


def load_or_create_daily_starting_equity(current_equity):
    """Get the immutable UTC-day equity baseline from Supabase for this verified user."""
    if supabase_client is None or not auth_user_id:
        raise RuntimeError("Authenticated database is unavailable.")
    risk_date = datetime.now(timezone.utc).date().isoformat()
    response = supabase_client.rpc(
        "get_or_create_daily_risk_state",
        {
            "p_user_id": str(auth_user_id),
            "p_risk_date": risk_date,
            "p_starting_equity": round(float(current_equity), 8),
        },
    ).execute()
    value = response.data
    if isinstance(value, list):
        if not value:
            raise ValueError("Daily risk RPC returned no baseline.")
        value = value[0]
    if isinstance(value, dict):
        value = value.get("get_or_create_daily_risk_state", value.get("starting_equity"))
    baseline = float(value)
    if baseline < 0:
        raise ValueError("Daily risk RPC returned an invalid baseline.")
    st.session_state.daily_date = risk_date
    st.session_state.daily_start_equity = baseline
    return baseline


def persist_close_transaction(trade, new_open_positions, new_cash_balance, next_trade_id):
    """Atomically save a close; on duplicate retry, reload DB truth instead of applying stale local state."""
    if supabase_client is None or not auth_user_id:
        return False
    result = PaperTradingAdapter(supabase_client, auth_user_id).persist_close_transaction(
        trade, new_open_positions, new_cash_balance, next_trade_id
    )
    if result in {"CLOSED", "ALREADY_CLOSED"}:
        if not refresh_authoritative_account_state():
            st.session_state.paper_account_loaded = False
            st.session_state.supabase_history_loaded = False
            st.rerun()
    elif not result:
        # A timeout may occur after the RPC committed. Reload DB truth before
        # displaying or retrying a close, and block new auto entries this scan.
        st.session_state.close_save_unconfirmed = True
        if not refresh_authoritative_account_state():
            st.session_state.paper_account_loaded = False
            st.session_state.supabase_history_loaded = False
    return result

def close_paper_position_in_state(open_positions, closed_trades, cash_balance, trade_id, exit_price, exit_reason):
    """Shared, side-effect-limited paper close routine; caller decides whether to persist."""
    position = next((p for p in open_positions if p.get("trade_id") == trade_id), None)
    if position is None:
        raise ValueError("Selected paper position was not found.")
    exit_price = float(exit_price)
    quantity = float(position.get("quantity") or 0)
    entry_price = float(position.get("entry_price") or 0)
    if exit_price <= 0 or quantity <= 0 or entry_price <= 0:
        raise ValueError("Invalid entry, quantity, or exit price.")
    pnl = (exit_price - entry_price) * quantity
    closed_trade = {
        **position,
        "exit_price": exit_price,
        "pnl_usdt": pnl,
        "exit_reason": str(exit_reason),
        "closed_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
    }
    new_open_positions = [p for p in open_positions if p.get("trade_id") != trade_id]
    new_closed_trades = list(closed_trades) + [closed_trade]
    new_cash_balance = float(cash_balance) + quantity * exit_price
    return new_open_positions, new_closed_trades, new_cash_balance, closed_trade


def is_daily_loss_locked(daily_pnl_value, loss_limit_value):
    """Return True when daily P&L reaches or exceeds the configured loss limit."""
    return float(daily_pnl_value) <= -abs(float(loss_limit_value))


def can_open_new_position(open_positions, max_positions=MAX_OPEN_POSITIONS):
    """Shared position-cap rule used by live paper-trade flows and safe tests."""
    return len(open_positions) < int(max_positions)


def paper_trade_block_reason(
    open_positions,
    daily_pnl_value,
    loss_limit_value,
    max_positions=MAX_OPEN_POSITIONS,
):
    """Shared gate used by manual trades, auto trades, and lock tests."""
    if is_daily_loss_locked(daily_pnl_value, loss_limit_value):
        return "DAILY_LOSS_LIMIT"
    if not can_open_new_position(open_positions, max_positions):
        return "MAX_OPEN_POSITIONS"
    return None


def process_sl_tp_exits(prices):
    """Persist each exit atomically before changing the visible session state."""
    closed_now = []
    for position in list(st.session_state.open_positions):
        symbol = position.get("symbol")
        price = prices.get(symbol)
        if price is None or price <= 0:
            continue
        entry = float(position.get("entry_price") or 0)
        quantity = float(position.get("quantity") or 0)
        if entry <= 0 or quantity <= 0:
            continue
        stop_price = float(position.get("stop_loss") or entry * (1 - AUTO_STOP_LOSS_PERCENT / 100))
        target_price = float(position.get("take_profit") or entry * (1 + AUTO_TAKE_PROFIT_PERCENT / 100))
        reason = "STOP LOSS" if float(price) <= stop_price else (
            "TAKE PROFIT" if float(price) >= target_price else None
        )
        if reason is None:
            position["stop_loss"] = stop_price
            position["take_profit"] = target_price
            position["mark_price"] = float(price)
            continue
        try:
            new_open, new_closed, new_cash, closed_trade = close_paper_position_in_state(
                st.session_state.open_positions,
                st.session_state.closed_trades,
                st.session_state.cash_balance,
                position["trade_id"], float(price), reason,
            )
            close_result = persist_close_transaction(
                closed_trade, new_open, new_cash, st.session_state.next_trade_id
            )
            if close_result == "ALREADY_CLOSED":
                st.info(f"{symbol}: this close was already recorded. Account refreshed from the database.")
                st.rerun()
            if not close_result:
                if st.session_state.close_save_unconfirmed:
                    st.warning(f"{symbol}: close could not be confirmed. Account was rechecked against Supabase; do not retry until the position status is verified.")
                    return closed_now
                st.error(f"{symbol}: exit could not be saved. Position remains open.")
                continue
            closed_now.append(f"{symbol}: {reason} ({closed_trade['pnl_usdt']:+.2f} USDT)")
        except Exception:
            st.error(f"{symbol}: exit could not be completed safely. Position remains open.")
    return closed_now

load_paper_account_state()

if not st.session_state.supabase_history_loaded:
    st.session_state.supabase_history_loaded = True
    if supabase_client is not None:
        try:
            response = (
                supabase_client.table("user_trade_history")
                .select("*")
                .eq("user_id", auth_user_id)
                .order("id", desc=True)
                .limit(500)
                .execute()
            )
            saved_rows = response.data or []
            st.session_state.closed_trades = [{
                "trade_id": row.get("app_trade_id") or row.get("id"),
                "symbol": row.get("symbol"),
                "side": row.get("side") or "LONG",
                "entry_price": float(row.get("entry_price") or 0),
                "exit_price": float(row.get("exit_price") or 0),
                "quantity": float(row.get("quantity") or 0),
                "pnl_usdt": float(row.get("pnl") or 0),
                "exit_reason": row.get("exit_reason") or "",
                "opened_at": row.get("opened_at") or "",
                "closed_at": row.get("closed_at") or "",
            } for row in saved_rows]
        except Exception:
            st.error("Trade history could not be loaded. Trading is paused to avoid showing incomplete account records.")
            st.stop()


@st.cache_data(ttl=30, show_spinner=False)
def get_ticker_data():
    data = request_json(f"{BASE_URL}/api/v3/ticker/24hr", timeout=15)
    df = pd.DataFrame(data)
    df = df[df["symbol"].isin(WATCHLIST)].copy()
    for col in ["lastPrice", "priceChangePercent", "quoteVolume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


@st.cache_data(ttl=30, show_spinner=False)
def get_klines(symbol, interval="15m", limit=100):
    rows = request_json(
        f"{BASE_URL}/api/v3/klines",
        params={"symbol": symbol, "interval": interval, "limit": limit},
        timeout=15,
    )
    columns = [
        "time", "open", "high", "low", "close", "volume", "close_time",
        "quote_volume", "trades", "taker_base", "taker_quote", "ignore",
    ]
    df = pd.DataFrame(rows, columns=columns)
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss.replace(0, float("nan"))
    return 100 - (100 / (1 + rs))


def analyse_symbol(symbol):
    df = get_klines(symbol)
    if len(df) < 30:
        price = float(df.close.iloc[-1]) if not df.empty else None
        return {
            "symbol": symbol, "price": price, "signal": "WAIT", "rsi": None,
            "trend": "Insufficient data", "risk": "CAUTION", "setup_status": "WAIT",
            "reason": "Not enough candles",
        }

    df["ema9"] = df.close.ewm(span=9, adjust=False).mean()
    df["ema21"] = df.close.ewm(span=21, adjust=False).mean()
    df["rsi"] = rsi(df.close)
    df["macd"] = df.close.ewm(span=12, adjust=False).mean() - df.close.ewm(
        span=26, adjust=False
    ).mean()
    df["macd_signal"] = df.macd.ewm(span=9, adjust=False).mean()
    previous_close = df.close.shift(1)
    true_range = pd.concat(
        [
            df.high - df.low,
            (df.high - previous_close).abs(),
            (df.low - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    df["atr"] = true_range.rolling(14).mean()

    last = df.iloc[-1]
    average_volume = df.volume.iloc[-21:-1].mean()
    relative_volume = last.volume / average_volume if average_volume > 0 else 0
    volume_ok = bool(relative_volume >= 1.2) if pd.notna(relative_volume) else False
    trend_up = bool(last.ema9 > last.ema21)
    momentum_ok = bool(pd.notna(last.rsi) and 50 <= last.rsi <= 70)
    macd_bullish = bool(last.macd > last.macd_signal)
    atr_percent = last.atr / last.close * 100 if last.close > 0 else float("nan")
    atr_ok = bool(pd.notna(atr_percent) and 0.2 <= atr_percent <= 5)
    one_candle_move = abs(float(last.close / df.close.iloc[-2] - 1))
    candle_move_ok = one_candle_move < 0.06
    risk = "PASS" if atr_ok and candle_move_ok else "CAUTION"
    setup_status = (
        "PASS"
        if trend_up and momentum_ok and volume_ok and macd_bullish and atr_ok and candle_move_ok
        else "WAIT"
    )
    signal = "BUY WATCH" if setup_status == "PASS" else "WAIT"
    reasons = [
        "EMA trend up" if trend_up else "EMA trend not up",
        f"RSI {last.rsi:.1f} (50-70)" if pd.notna(last.rsi) else "RSI unavailable",
        f"relative volume {relative_volume:.2f}x" if pd.notna(relative_volume) else "relative volume unavailable",
        "MACD bullish" if macd_bullish else "MACD not bullish",
        f"ATR {atr_percent:.2f}%" if pd.notna(atr_percent) else "ATR unavailable",
        "single-candle move below 6%" if candle_move_ok else "single-candle move at least 6%",
    ]
    return {
        "symbol": symbol,
        "price": float(last.close),
        "signal": signal,
        "rsi": float(last.rsi) if pd.notna(last.rsi) else None,
        "trend": "Bullish" if trend_up else "Not bullish",
        "risk": risk,
        "setup_status": setup_status,
        "reason": "; ".join(reasons),
    }


# Live public market data
st.subheader("Live market watch")
try:
    tickers = get_ticker_data()
    if tickers.empty:
        raise ValueError("No watchlist market data returned.")
    price_map = dict(zip(tickers["symbol"], tickers["lastPrice"]))
    total_market_move = tickers["priceChangePercent"].mean()
    current_prices = {
        symbol: float(price_map[symbol])
        for symbol in WATCHLIST
        if symbol in price_map and pd.notna(price_map[symbol])
    }
    market_ok = True
except Exception as error:
    tickers = pd.DataFrame()
    current_prices = {}
    market_ok = False
    st.warning(friendly_api_error(error, "Market data"))


# SL/TP exits are evaluated against freshly fetched prices when Run scan is pressed.

# Account metrics
open_market_value = sum(
    p["quantity"] * current_prices.get(p["symbol"], p["mark_price"])
    for p in st.session_state.open_positions
)
unrealized_pnl = sum(
    (current_prices.get(p["symbol"], p["mark_price"]) - p["entry_price"]) * p["quantity"]
    for p in st.session_state.open_positions
)
realized_pnl = sum(t["pnl_usdt"] for t in st.session_state.closed_trades)
equity = st.session_state.cash_balance + open_market_value

today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
daily_risk_state_available = True
daily_risk_state_error = None
try:
    daily_start_equity = load_or_create_daily_starting_equity(equity)
except Exception as error:
    daily_risk_state_available = False
    daily_risk_state_error = friendly_database_error(error)
    daily_start_equity = None

daily_closed_pnl = sum(
    t["pnl_usdt"] for t in st.session_state.closed_trades
    if str(t.get("closed_at", "")).startswith(today_utc)
)
daily_open_pnl = sum(
    (current_prices.get(p["symbol"], p["mark_price"]) - p["entry_price"]) * p["quantity"]
    for p in st.session_state.open_positions
)
daily_pnl = daily_closed_pnl + daily_open_pnl
daily_loss_limit = float(daily_start_equity or 0.0) * (
    DAILY_LOSS_LIMIT_PERCENT / 100.0
)
daily_loss_locked = daily_risk_state_available and is_daily_loss_locked(daily_pnl, daily_loss_limit)

col1, col2, col3, col4 = st.columns(4)
col1.metric("Watchlist", f"{len(current_prices)} pairs")
col2.metric("Avg. 24h change", f"{total_market_move:+.2f}%" if market_ok else "Unavailable")
col3.metric("Mode", "PAPER")
col4.metric("Account equity", f"${equity:,.2f}", f"{equity - STARTING_BALANCE:+,.2f} USDT")

if market_ok:
    market_view = tickers[
        ["symbol", "lastPrice", "priceChangePercent", "quoteVolume"]
    ].rename(columns={
        "symbol": "Pair",
        "lastPrice": "Last price (USDT)",
        "priceChangePercent": "24h change %",
        "quoteVolume": "24h volume (USDT)",
    })
    st.dataframe(market_view, use_container_width=True, hide_index=True)

st.subheader("Account overview")
a, b, c, d = st.columns(4)
a.metric("Available cash", f"${st.session_state.cash_balance:,.2f}")
b.metric("Open positions", str(len(st.session_state.open_positions)))
c.metric("Unrealized P&L", f"${unrealized_pnl:+,.2f}")
d.metric("Realized P&L", f"${realized_pnl:+,.2f}")

st.subheader("Agent pipeline")
agents = st.columns(3)
agent_info = [
    ("01 · SCANNER", "Finds price and volume setups from public market data."),
    ("02 · RISK CHECK", "Basic volatility and volume checks; not an on-chain security audit."),
    ("03 · POSITION SIZER", "Sizes a sample position using a 1% account-risk budget."),
    ("04 · EXECUTOR", "Opens and closes simulated paper positions only."),
    ("05 · LOGGER", "Records paper trades in the app and Supabase when configured."),
    ("06 · EQUITY", "Tracks simulated cash, open positions and profit/loss."),
]
for index, (name, description) in enumerate(agent_info):
    with agents[index % 3]:
        st.markdown(
            f'<div class="agent"><h4>{name}</h4><div class="small">{description}</div></div>',
            unsafe_allow_html=True,
        )


# Auto-test controls and safety status
st.divider()
st.header("🛡️ Auto Test & Safety Controls")
st.caption("Auto mode only opens virtual paper trades after you press Run scan. It does not run in the background.")
auto_button_label = (
    "🟢 TURN AUTO PAPER TRADING OFF"
    if st.session_state.auto_trading_enabled
    else "⚪ TURN AUTO PAPER TRADING ON"
)
if st.button(auto_button_label, key="auto_paper_trading_toggle", use_container_width=True):
    st.session_state.auto_trading_enabled = not st.session_state.auto_trading_enabled
    st.rerun()

safe1, safe2, safe3, safe4, safe5 = st.columns(5)
safe1.metric("Risk per trade", f"{MAX_RISK_PER_TRADE_PERCENT:.0f}% max")
safe2.metric("Daily loss limit", f"${daily_loss_limit:,.2f}")
safe3.metric("Daily P&L", f"${daily_pnl:+,.2f}")
safe4.metric("Max open positions", str(MAX_OPEN_POSITIONS))
safe5.metric("Auto mode", "ON" if st.session_state.auto_trading_enabled else "OFF")

if not daily_risk_state_available:
    st.error("DAILY RISK BASELINE UNAVAILABLE — new paper trades are locked until the database check succeeds.")
    st.caption(daily_risk_state_error or "Daily risk state could not be verified.")
elif daily_loss_locked:
    st.error("DAILY LOSS LIMIT REACHED — all new paper trades are locked until the next UTC day.")
else:
    st.success("Safety checks active. Real exchange orders are disabled.")




# Safe Daily Loss Limit test: exercises the same helper used by live paper-trade locks.
st.divider()
st.subheader("🧪 Daily Loss Limit Test")
st.caption(
    "Yeh test simulated P&L values par same safety rule check karta hai. "
    "Aapka real paper balance, open positions, trade history aur database change nahi honge."
)

if st.button("Run Daily Loss Limit Test", use_container_width=True):
    simulated_at_limit = is_daily_loss_locked(-daily_loss_limit, daily_loss_limit)
    simulated_beyond_limit = is_daily_loss_locked(
        -(daily_loss_limit + 0.01), daily_loss_limit
    )
    simulated_above_limit = not is_daily_loss_locked(
        -(daily_loss_limit - 0.01), daily_loss_limit
    )

    if simulated_at_limit and simulated_beyond_limit and simulated_above_limit:
        st.success(
            "Daily Loss Limit Test PASSED. Limit par: new trades locked. "
            "Limit se zyada loss par: locked. Limit se thora upar P&L par: trading allowed."
        )
        st.info(
            "Simulation only. Original paper account, open positions, "
            "closed trades aur database ko touch nahi kiya gaya."
        )
    else:
        st.error("Daily Loss Limit Test FAILED. Is result ko share karein.")


# Functional trade-opening gate test: same gate used by manual and auto execution.
st.divider()
st.subheader("🧪 Trade Opening Lock Test")
st.caption(
    "Yeh test wahi shared trade-opening gate check karta hai jo Manual aur Auto paper trades use karte hain. "
    "Sirf temporary sample data use hota hai; asli account, positions, history aur database change nahi hote."
)

if st.button("Run Trade Opening Lock Test", use_container_width=True):
    test_empty_positions = []
    test_at_loss_limit = paper_trade_block_reason(
        test_empty_positions, -daily_loss_limit, daily_loss_limit
    )
    test_beyond_loss_limit = paper_trade_block_reason(
        test_empty_positions, -(daily_loss_limit + 0.01), daily_loss_limit
    )
    test_below_loss_limit = paper_trade_block_reason(
        test_empty_positions, -(daily_loss_limit - 0.01), daily_loss_limit
    )
    test_position_cap = paper_trade_block_reason(
        [{"trade_id": "TEST-1"}, {"trade_id": "TEST-2"}],
        0.0,
        daily_loss_limit,
    )
    test_loss_priority = paper_trade_block_reason(
        [{"trade_id": "TEST-1"}, {"trade_id": "TEST-2"}],
        -daily_loss_limit,
        daily_loss_limit,
    )

    checks_passed = (
        test_at_loss_limit == "DAILY_LOSS_LIMIT"
        and test_beyond_loss_limit == "DAILY_LOSS_LIMIT"
        and test_below_loss_limit is None
        and test_position_cap == "MAX_OPEN_POSITIONS"
        and test_loss_priority == "DAILY_LOSS_LIMIT"
    )
    if checks_passed:
        st.success(
            "Trade Opening Lock Test PASSED. At loss limit: BLOCKED. "
            "Beyond loss limit: BLOCKED. Below loss limit: ALLOWED. "
            "At max positions: BLOCKED. Both limits active: DAILY LOSS LOCKED."
        )
        st.info(
            "Same shared gate is connected to Manual and Auto paper-trade opening. "
            "Simulation only; original paper account and database were not changed."
        )
    else:
        st.error(
            "Trade Opening Lock Test FAILED. "
            f"Results: at_limit={test_at_loss_limit}, beyond={test_beyond_loss_limit}, "
            f"below={test_below_loss_limit}, position_cap={test_position_cap}, "
            f"both_limits={test_loss_priority}."
        )


# Safe maximum-open-positions test: exercises the same helper used by live trade flows.
st.divider()
st.subheader("🧪 Maximum Open Positions Test")
st.caption(
    "Yeh test temporary sample positions par same limit rule check karta hai. "
    "Aapka asli paper account, balance, open positions, history aur database change nahi honge."
)

if st.button("Run Maximum Positions Test", use_container_width=True):
    simulated_zero_positions = []
    simulated_one_position = [{"trade_id": "TEST-1"}]
    simulated_two_positions = [
        {"trade_id": "TEST-1"},
        {"trade_id": "TEST-2"},
    ]
    simulated_three_positions = [
        {"trade_id": "TEST-1"},
        {"trade_id": "TEST-2"},
        {"trade_id": "TEST-3"},
    ]

    allowed_at_zero = can_open_new_position(simulated_zero_positions)
    allowed_at_one = can_open_new_position(simulated_one_position)
    blocked_at_two = not can_open_new_position(simulated_two_positions)
    blocked_above_two = not can_open_new_position(simulated_three_positions)

    if all([allowed_at_zero, allowed_at_one, blocked_at_two, blocked_above_two]):
        st.success(
            "Maximum Positions Test PASSED. "
            "0 positions: allowed. 1 position: allowed. "
            "2 positions: blocked. Above 2: blocked."
        )
        st.info(
            "Simulation only. Original paper account, open positions, "
            "cash balance, closed trades aur database ko touch nahi kiya gaya."
        )
    else:
        st.error("Maximum Positions Test FAILED. Is result ko share karein.")


# Step 18.3: Safe API error-handling test (simulated errors only).
st.divider()
st.subheader("🧪 API Error Handling Test")
st.caption(
    "Yeh test simulated API errors check karta hai. Koi real API request fail nahi ki jati, "
    "aur paper account, open positions, trade history ya Supabase data change nahi hota."
)

if st.button("Run API Error Handling Test", use_container_width=True):
    simulated_api_errors = [
        ("Timeout", requests.exceptions.Timeout("simulated timeout"), "TIMEOUT"),
        ("HTTP error", requests.exceptions.HTTPError("simulated HTTP error"), "HTTP_ERROR"),
        ("Connection error", requests.exceptions.ConnectionError("simulated connection error"), "CONNECTION_ERROR"),
        ("Invalid JSON/data", ValueError("simulated invalid JSON"), "INVALID_DATA"),
        ("Other request error", requests.exceptions.RequestException("simulated request error"), "REQUEST_ERROR"),
    ]
    api_test_results = []
    for test_name, simulated_error, expected_category in simulated_api_errors:
        actual_category = api_error_category(simulated_error)
        friendly_message = friendly_api_error(simulated_error, "Test API")
        api_test_results.append({
            "Test": test_name,
            "Expected": expected_category,
            "Actual": actual_category,
            "Result": "PASS" if actual_category == expected_category and bool(friendly_message) else "FAIL",
        })

    if all(item["Result"] == "PASS" for item in api_test_results):
        st.success(
            "API Error Handling Test PASSED. Timeout, HTTP error, connection error, "
            "invalid data aur request error safely identify ho gaye."
        )
        st.dataframe(pd.DataFrame(api_test_results), use_container_width=True, hide_index=True)
        st.info(
            "Simulation only. Koi live API request, paper trade, account balance, "
            "open position, trade history ya database modify nahi hua."
        )
    else:
        st.error("API Error Handling Test FAILED. Results check karein.")
        st.dataframe(pd.DataFrame(api_test_results), use_container_width=True, hide_index=True)



# Step 18.4: Simulated database connection failure test.
st.divider()
st.subheader("🧪 Database Connection Failure Test")
st.caption(
    "Yeh test sirf temporary fake database client par simulated connection failure chalata hai. "
    "Live Supabase connection, account balance, open positions, trade history aur database records ko touch nahi karta."
)

if st.button("Run Database Connection Failure Test", use_container_width=True):
    live_client_before = supabase_client
    account_snapshot_before = {
        "cash_balance": repr(st.session_state.cash_balance),
        "open_positions": repr(st.session_state.open_positions),
        "closed_trades": repr(st.session_state.closed_trades),
        "next_trade_id": repr(st.session_state.next_trade_id),
    }

    class SimulatedDatabaseQuery:
        def select(self, *_args, **_kwargs):
            return self

        def execute(self):
            raise requests.exceptions.ConnectionError("SIMULATED database connection failure")

    class SimulatedDatabaseTable:
        def select(self, *_args, **_kwargs):
            return SimulatedDatabaseQuery()

    class SimulatedDatabaseClient:
        def table(self, *_args, **_kwargs):
            return SimulatedDatabaseTable()

    simulated_client = SimulatedDatabaseClient()
    handled_safely = False
    simulated_category = None
    simulated_message = ""

    try:
        simulated_client.table("paper_account_state").select("*").execute()
    except Exception as simulated_error:
        simulated_category = database_error_category(simulated_error)
        simulated_message = friendly_database_error(simulated_error)
        handled_safely = bool(simulated_message)

    account_snapshot_after = {
        "cash_balance": repr(st.session_state.cash_balance),
        "open_positions": repr(st.session_state.open_positions),
        "closed_trades": repr(st.session_state.closed_trades),
        "next_trade_id": repr(st.session_state.next_trade_id),
    }
    live_client_unchanged = supabase_client is live_client_before
    account_unchanged = account_snapshot_before == account_snapshot_after

    if (
        handled_safely
        and simulated_category == "CONNECTION_ERROR"
        and live_client_unchanged
        and account_unchanged
    ):
        st.success(
            "Database Connection Failure Test PASSED. Simulated connection failure safely caught; "
            "user-friendly message generated; live Supabase client and paper account remained unchanged."
        )
        st.info(simulated_message)
        st.caption("Simulation only. No live database request or database write was performed.")
    else:
        st.error(
            "Database Connection Failure Test FAILED. "
            f"Category: {simulated_category}; handled: {handled_safely}; "
            f"live client unchanged: {live_client_unchanged}; account unchanged: {account_unchanged}."
        )



# Step 19.1: Simulated multi-user account isolation design test.
st.divider()
st.subheader("🧪 Multi-User Account Isolation Test (Step 19.1)")
st.info(
    "Yeh test sirf fake sample records par isolation logic demonstrate karta hai. "
    "Live login aur per-user table access alag code path mein implement kiye gaye hain; "
    "database schema aur two-user live verification abhi pending hain."
)
st.caption(
    "Test do fake users ke account aur trade records ko user_id ke zariye alag karta hai. "
    "Koi live Supabase table, account balance, open position ya trade history change nahi hoti."
)

if st.button("Run Multi-User Isolation Simulation", use_container_width=True):
    simulated_accounts = [
        {"user_id": "user_alpha", "cash_balance": 850.0, "open_positions": [{"symbol": "BTCUSDT"}]},
        {"user_id": "user_beta", "cash_balance": 1250.0, "open_positions": [{"symbol": "ETHUSDT"}]},
    ]
    simulated_trades = [
        {"user_id": "user_alpha", "symbol": "BTCUSDT", "pnl": 12.5},
        {"user_id": "user_beta", "symbol": "ETHUSDT", "pnl": -4.0},
    ]

    def simulated_account_for_user(rows, user_id):
        matches = [row for row in rows if row.get("user_id") == user_id]
        return matches[0] if len(matches) == 1 else None

    def simulated_trades_for_user(rows, user_id):
        return [row for row in rows if row.get("user_id") == user_id]

    alpha_account = simulated_account_for_user(simulated_accounts, "user_alpha")
    beta_account = simulated_account_for_user(simulated_accounts, "user_beta")
    alpha_trades = simulated_trades_for_user(simulated_trades, "user_alpha")
    beta_trades = simulated_trades_for_user(simulated_trades, "user_beta")
    unknown_account = simulated_account_for_user(simulated_accounts, "user_unknown")
    unknown_trades = simulated_trades_for_user(simulated_trades, "user_unknown")

    checks = [
        {"Check": "User Alpha receives only Alpha account", "Result": "PASS" if alpha_account and alpha_account["cash_balance"] == 850.0 else "FAIL"},
        {"Check": "User Beta receives only Beta account", "Result": "PASS" if beta_account and beta_account["cash_balance"] == 1250.0 else "FAIL"},
        {"Check": "Alpha trade history is isolated", "Result": "PASS" if len(alpha_trades) == 1 and all(t["user_id"] == "user_alpha" for t in alpha_trades) else "FAIL"},
        {"Check": "Beta trade history is isolated", "Result": "PASS" if len(beta_trades) == 1 and all(t["user_id"] == "user_beta" for t in beta_trades) else "FAIL"},
        {"Check": "Unknown user receives no account or trades", "Result": "PASS" if unknown_account is None and not unknown_trades else "FAIL"},
        {"Check": "Users have no shared trade rows", "Result": "PASS" if not ({id(t) for t in alpha_trades} & {id(t) for t in beta_trades}) else "FAIL"},
    ]
    if all(item["Result"] == "PASS" for item in checks):
        st.success(
            "Multi-User Isolation Simulation PASSED. Fake Alpha and Beta accounts and "
            "trade histories remained separate; unknown user received no records."
        )
    else:
        st.error("Multi-User Isolation Simulation FAILED. Review the checks below.")
    st.dataframe(pd.DataFrame(checks), use_container_width=True, hide_index=True)
    st.info(
        "Simulation only: no live Supabase query or write was made. Live multi-user operation "
        "still requires the new per-user tables to be created, legacy data migration to be reviewed, "
        "and testing with two real Auth users."
    )




# Step 19.2: Read-only multi-user database readiness audit.
st.divider()
st.subheader("🔎 Multi-User Database Readiness Audit (Step 19.2)")
st.caption(
    "Yeh audit sirf signed-in user ke records read karta hai. Koi account, position, "
    "trade history ya database setting change nahi hoti."
)

if st.button("Run Multi-User Database Readiness Audit", use_container_width=True):
    audit_checks = [
        {
            "Check": "Supabase Auth token verified for this session",
            "Status": "PASS" if bool(auth_user_id and st.session_state.get("auth_access_token")) else "FAIL",
            "Finding": "Current session user ID came from Supabase Auth token verification; no user-entered UID is used.",
        },
        {
            "Check": "Server-side service-role database client available",
            "Status": "PASS" if supabase_client is not None else "FAIL",
            "Finding": "Database client is initialized on the Streamlit server only; keep service-role credentials in Streamlit Secrets.",
        },
    ]

    live_account_ok = False
    live_history_ok = False
    account_rows_count = 0
    history_rows_count = 0
    account_error = None
    history_error = None

    if auth_user_id and supabase_client is not None:
        try:
            account_response = (
                supabase_client.table("user_paper_accounts")
                .select("user_id,cash_balance,open_positions,next_trade_id")
                .eq("user_id", auth_user_id)
                .limit(2)
                .execute()
            )
            account_rows = account_response.data or []
            account_rows_count = len(account_rows)
            live_account_ok = (
                account_rows_count == 1
                and str(account_rows[0].get("user_id")) == str(auth_user_id)
            )
        except Exception:
            account_error = "Could not read this user's account row. Check table setup and database access."

        try:
            history_response = (
                supabase_client.table("user_trade_history")
                .select("id,user_id")
                .eq("user_id", auth_user_id)
                .order("id", desc=True)
                .limit(500)
                .execute()
            )
            history_rows = history_response.data or []
            history_rows_count = len(history_rows)
            live_history_ok = all(
                str(row.get("user_id")) == str(auth_user_id)
                for row in history_rows
            )
        except Exception:
            history_error = "Could not read this user's trade history. Check table setup and database access."

    audit_checks.extend([
        {
            "Check": "Live per-user account table read",
            "Status": "PASS" if live_account_ok else "FAIL",
            "Finding": account_error or (
                "Exactly one account row returned for the verified user."
                if live_account_ok else f"Expected one account row; received {account_rows_count}."
            ),
        },
        {
            "Check": "Live per-user trade-history read",
            "Status": "PASS" if live_history_ok and auth_user_id and supabase_client is not None else "FAIL",
            "Finding": history_error or (
                f"Read {history_rows_count} trade-history row(s), all filtered to the verified user."
                if live_history_ok and auth_user_id and supabase_client is not None
                else "Trade-history query did not complete successfully."
            ),
        },
        {
            "Check": "Two separate real Auth users tested",
            "Status": "PENDING",
            "Finding": "Simulation passed, but a second real Auth account is still needed to verify live cross-user isolation.",
        },
    ])

    st.dataframe(pd.DataFrame(audit_checks), use_container_width=True, hide_index=True)
    passed = sum(item["Status"] == "PASS" for item in audit_checks)
    failed = sum(item["Status"] == "FAIL" for item in audit_checks)
    pending = sum(item["Status"] == "PENDING" for item in audit_checks)
    st.write(f"Audit results: {passed} PASS · {failed} FAIL · {pending} PENDING")
    if failed:
        st.error("Audit mein kuch checks fail hue. Real paper trading abhi pause rakhein aur error details share karein.")
    elif pending:
        st.warning("Current user's live database reads passed, lekin real two-user isolation abhi verify nahi hui. Paying customers onboard na karein.")
    else:
        st.success("All listed readiness checks passed.")
    st.info(
        "Read-only audit: yeh button database mein insert, update ya delete nahi karta. "
        "Service-role access server-side hota hai; real two-user isolation ke liye doosra Auth account zaroori hai."
    )


# Scanner
st.subheader("Run the agents")
left, right = st.columns([1, 3])
with left:
    run_scan = st.button("▶ Run scan", type="primary", use_container_width=True)
with right:
    st.caption("Scans six selected USDT spot pairs using 15-minute candles. BUY WATCH is a research signal, not a recommendation.")

if run_scan:
    st.session_state.close_save_unconfirmed = False
    # Bypass the 30-second market-data cache so SL/TP use a fresh ticker snapshot.
    try:
        get_ticker_data.clear()
        fresh_tickers = get_ticker_data()
        fresh_map = dict(zip(fresh_tickers["symbol"], fresh_tickers["lastPrice"]))
        fresh_prices = {
            symbol: float(fresh_map[symbol])
            for symbol in WATCHLIST
            if symbol in fresh_map and pd.notna(fresh_map[symbol])
        }
        if fresh_prices:
            current_prices.update(fresh_prices)
            triggered_exits = process_sl_tp_exits(fresh_prices)
            if triggered_exits:
                st.success("Automatic paper exits: " + " | ".join(triggered_exits))
            else:
                st.info("SL/TP check complete: no open position reached its exit price in this scan.")
        else:
            st.warning("Fresh ticker prices unavailable; SL/TP check was skipped safely.")
    except Exception:
        st.warning("Fresh price check failed; no automatic exits were processed. Please retry the scan.")

    results = []
    progress = st.progress(0)
    status = st.empty()
    for index, symbol in enumerate(WATCHLIST):
        status.write(f"Scanner + risk checker: {symbol}")
        try:
            results.append(analyse_symbol(symbol))
        except Exception:
            # Keep provider/database exception details out of the user-facing scan log.
            results.append({
                "symbol": symbol, "price": None, "signal": "ERROR", "rsi": None,
                "trend": "Unknown", "risk": "UNKNOWN", "setup_status": "WAIT",
                "reason": "Market analysis failed. Please retry the scan.",
            })
        progress.progress((index + 1) / len(WATCHLIST))
        time.sleep(0.1)

    st.session_state.last_scan = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    st.session_state.scan_history = results
    for item in results:
        if item["signal"] == "BUY WATCH":
            st.session_state.signals.append({
                "time": st.session_state.last_scan,
                **item,
                "execution": "BUY WATCH signal",
            })

    auto_opened = []
    if st.session_state.auto_trading_enabled:
        auto_before_cash = float(st.session_state.cash_balance)
        auto_before_positions = [dict(p) for p in st.session_state.open_positions]
        auto_before_next_id = int(st.session_state.next_trade_id)
        current_equity = st.session_state.cash_balance + sum(
            p["quantity"] * current_prices.get(p["symbol"], p["mark_price"])
            for p in st.session_state.open_positions
        )
        # Recalculate after SL/TP processing; a close may have changed realized P&L
        # and the authoritative account state during this same Run Scan action.
        current_daily_closed_pnl = sum(
            float(t.get("pnl_usdt") or 0)
            for t in st.session_state.closed_trades
            if str(t.get("closed_at", "")).startswith(today_utc)
        )
        current_daily_open_pnl = sum(
            (current_prices.get(p["symbol"], p["mark_price"]) - p["entry_price"]) * p["quantity"]
            for p in st.session_state.open_positions
        )
        current_daily_pnl = current_daily_closed_pnl + current_daily_open_pnl
        initial_block_reason = (
            "CLOSE_SAVE_UNCONFIRMED"
            if st.session_state.close_save_unconfirmed
            else "DAILY_RISK_STATE_UNAVAILABLE"
            if not daily_risk_state_available
            else paper_trade_block_reason(
                st.session_state.open_positions,
                current_daily_pnl,
                daily_loss_limit,
            )
        )
        if initial_block_reason == "CLOSE_SAVE_UNCONFIRMED":
            status.warning("Auto paper trading blocked: a previous close could not be confirmed. Verify the account state before retrying.")
        elif initial_block_reason == "DAILY_RISK_STATE_UNAVAILABLE":
            status.warning("Auto paper trading blocked: daily risk baseline could not be verified.")
        elif initial_block_reason == "DAILY_LOSS_LIMIT":
            status.warning("Auto test blocked: daily loss limit reached.")
        elif initial_block_reason == "MAX_OPEN_POSITIONS":
            status.warning("Auto test blocked: maximum open positions reached.")
        else:
            execution_result = execute_auto_entries(
                results=results,
                current_prices=current_prices,
                cash_balance=st.session_state.cash_balance,
                open_positions=st.session_state.open_positions,
                next_trade_id=st.session_state.next_trade_id,
                current_equity=current_equity,
                daily_pnl=current_daily_pnl,
                daily_loss_limit=daily_loss_limit,
                max_positions=MAX_OPEN_POSITIONS,
                risk_percent=MAX_RISK_PER_TRADE_PERCENT,
                stop_loss_percent=AUTO_STOP_LOSS_PERCENT,
                take_profit_percent=AUTO_TAKE_PROFIT_PERCENT,
                opened_at=datetime.now(timezone.utc).strftime(
                    "%Y-%m-%d %H:%M:%S UTC"
                ),
            )

            st.session_state.cash_balance = execution_result["cash_balance"]
            st.session_state.open_positions = execution_result["open_positions"]
            st.session_state.next_trade_id = execution_result["next_trade_id"]
            auto_opened = execution_result["opened"]

        auto_save_failed = bool(auto_opened and not save_paper_account_state())
        auto_state_refreshed = False
        if auto_save_failed:
            st.session_state.cash_balance = auto_before_cash
            st.session_state.open_positions = auto_before_positions
            st.session_state.next_trade_id = auto_before_next_id
            # A timeout can happen after the database committed the upsert.
            # Reload the user's DB state after rollback so we do not display stale state.
            auto_state_refreshed = refresh_authoritative_account_state()
            auto_opened = []

    if st.session_state.auto_trading_enabled:
        if auto_save_failed:
            if auto_state_refreshed:
                status.error("Auto trade save could not be confirmed. The account was reloaded from Supabase to show the authoritative state.")
            else:
                status.error("Auto trade save could not be confirmed and the account refresh failed. Trading is paused; refresh the app before retrying.")
        elif not daily_risk_state_available:
            status.warning("Scan completed, but auto paper trading stayed locked because the daily risk baseline could not be verified.")
        elif auto_opened:
            status.success("Scan completed. Auto paper trades opened and saved: " + ", ".join(auto_opened))
        else:
            status.success("Scan completed. No auto paper trades were opened.")
    else:
        status.success("Scan completed.")

if st.session_state.scan_history:
    st.subheader("Latest agent results")
    scan_results = pd.DataFrame(st.session_state.scan_history).rename(
        columns={"setup_status": "Setup Status"}
    )
    st.dataframe(scan_results, use_container_width=True, hide_index=True)
    st.caption(f"Last scan: {st.session_state.last_scan}")
    st.subheader("Research signal log")
    if st.session_state.signals:
        st.dataframe(pd.DataFrame(st.session_state.signals).tail(20), use_container_width=True, hide_index=True)
    else:
        st.info("No BUY WATCH setup found in the latest scan. The bot stayed out.")
else:
    st.info("Press Run scan to start the six market-analysis checks.")


# Paper trading controls
st.divider()
st.header("🧪 Paper trading simulator")
st.caption("Long-only simulation. Orders are virtual and are never sent to Binance.")

if not market_ok:
    st.warning("Trading controls are paused until live market prices are available.")
else:
    with st.form("open_paper_trade_form"):
        st.subheader("Open a virtual position")
        form_col1, form_col2, form_col3, form_col4 = st.columns(4)
        with form_col1:
            selected_symbol = st.selectbox("Trading pair", WATCHLIST)
        with form_col2:
            risk_percent = st.number_input(
                "Risk per trade (%)",
                min_value=0.25,
                max_value=MAX_RISK_PER_TRADE_PERCENT,
                value=MAX_RISK_PER_TRADE_PERCENT,
                step=0.25,
            )
        with form_col3:
            stop_percent = st.number_input("Stop Loss distance (%)", min_value=0.5, max_value=10.0, value=2.0, step=0.5)
        with form_col4:
            target_percent = st.number_input("Take Profit distance (%)", min_value=0.5, max_value=20.0, value=4.0, step=0.5)
        submit_trade = st.form_submit_button("＋ Open paper BUY", type="primary", use_container_width=True)

    if submit_trade:
        entry = current_prices.get(selected_symbol)
        trade_block_reason = (
            "DAILY_RISK_STATE_UNAVAILABLE"
            if not daily_risk_state_available
            else paper_trade_block_reason(
                st.session_state.open_positions,
                daily_pnl,
                daily_loss_limit,
            )
        )
        if trade_block_reason == "DAILY_RISK_STATE_UNAVAILABLE":
            st.error("Daily risk baseline could not be verified. New paper trades are locked until the database check succeeds.")
        elif trade_block_reason == "DAILY_LOSS_LIMIT":
            st.error("Daily loss limit reached. New paper trades are locked until the next UTC day.")
        elif trade_block_reason == "MAX_OPEN_POSITIONS":
            st.error(f"Maximum limit reached: only {MAX_OPEN_POSITIONS} open paper positions are allowed.")
        elif entry is None or entry <= 0:
            st.error("A valid live price is not available for this pair.")
        elif any(p["symbol"] == selected_symbol for p in st.session_state.open_positions):
            st.error("There is already an open paper position for this pair.")
        else:
            risk_percent = min(float(risk_percent), MAX_RISK_PER_TRADE_PERCENT)
            risk_budget = equity * (risk_percent / 100.0)
            stop_price = entry * (1 - stop_percent / 100.0)
            target_price = entry * (1 + target_percent / 100.0)
            risk_per_unit = entry - stop_price
            quantity_by_risk = risk_budget / risk_per_unit
            quantity_by_cash = st.session_state.cash_balance / entry
            quantity = min(quantity_by_risk, quantity_by_cash)
            notional = quantity * entry
            if quantity <= 0 or notional < 1:
                st.error("Not enough available paper cash to open this position.")
            else:
                trade = {
                    "trade_id": st.session_state.next_trade_id,
                    "symbol": selected_symbol,
                    "side": "LONG",
                    "entry_price": entry,
                    "mark_price": entry,
                    "quantity": quantity,
                    "notional_usdt": notional,
                    "stop_loss": stop_price,
                    "take_profit": target_price,
                    "risk_budget_usdt": risk_budget,
                    "opened_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                }
                previous_cash = float(st.session_state.cash_balance)
                previous_positions = [dict(p) for p in st.session_state.open_positions]
                previous_next_id = int(st.session_state.next_trade_id)
                st.session_state.cash_balance -= notional
                st.session_state.open_positions.append(trade)
                st.session_state.next_trade_id += 1
                if save_paper_account_state():
                    st.success(
                        f"Paper position opened and saved: {selected_symbol} at {entry:.8g} USDT. "
                        f"Position size: ${notional:,.2f}; estimated risk budget: ${risk_budget:,.2f}."
                    )
                else:
                    st.session_state.cash_balance = previous_cash
                    st.session_state.open_positions = previous_positions
                    st.session_state.next_trade_id = previous_next_id
                    refreshed_after_open_failure = refresh_authoritative_account_state()
                    if refreshed_after_open_failure:
                        st.error("Position save could not be confirmed. Account state was reloaded from Supabase; check open positions before retrying.")
                    else:
                        st.error("Position save could not be confirmed and account refresh failed. Trading is paused; refresh the app before retrying.")


# Safe SL/TP test lab: simulates exits on a copy and never changes real positions.
st.divider()
st.subheader("🧪 SL/TP Test Lab")
st.caption(
    "Ab yeh functional test hai: wahi shared paper-close routine test copy par chalti hai. "
    "Aapki asli open position, balance, history aur database change nahi honge."
)

if st.session_state.open_positions:
    test_position_id = st.selectbox(
        "Test ke liye open position select karo",
        [p["trade_id"] for p in st.session_state.open_positions],
        format_func=lambda trade_id: next(
            f'#{p["trade_id"]} · {p["symbol"]}'
            for p in st.session_state.open_positions
            if p["trade_id"] == trade_id
        ),
        key="sl_tp_test_position",
    )
    test_position = next(
        p for p in st.session_state.open_positions
        if p["trade_id"] == test_position_id
    )
    test_col1, test_col2 = st.columns(2)
    with test_col1:
        if st.button("Run Stop Loss close test", use_container_width=True):
            try:
                test_open = [dict(p) for p in st.session_state.open_positions]
                test_closed = [dict(t) for t in st.session_state.closed_trades]
                test_cash = float(st.session_state.cash_balance)
                simulated_exit = float(test_position["stop_loss"])
                result = close_paper_position_in_state(
                    test_open, test_closed, test_cash, test_position_id,
                    simulated_exit, "STOP LOSS TEST",
                )
                st.session_state["sl_tp_functional_result"] = {
                    "kind": "STOP LOSS",
                    "exit": simulated_exit,
                    "pnl": result[3]["pnl_usdt"],
                    "remaining": len(result[0]),
                    "closed_count": len(result[1]),
                    "cash_after": result[2],
                    "trade_id": test_position_id,
                }
            except Exception:
                st.session_state["sl_tp_functional_error"] = "The simulated close test failed. Please retry."
    with test_col2:
        if st.button("Run Take Profit close test", use_container_width=True):
            try:
                test_open = [dict(p) for p in st.session_state.open_positions]
                test_closed = [dict(t) for t in st.session_state.closed_trades]
                test_cash = float(st.session_state.cash_balance)
                simulated_exit = float(test_position["take_profit"])
                result = close_paper_position_in_state(
                    test_open, test_closed, test_cash, test_position_id,
                    simulated_exit, "TAKE PROFIT TEST",
                )
                st.session_state["sl_tp_functional_result"] = {
                    "kind": "TAKE PROFIT",
                    "exit": simulated_exit,
                    "pnl": result[3]["pnl_usdt"],
                    "remaining": len(result[0]),
                    "closed_count": len(result[1]),
                    "cash_after": result[2],
                    "trade_id": test_position_id,
                }
            except Exception:
                st.session_state["sl_tp_functional_error"] = "The simulated close test failed. Please retry."

    test_result = st.session_state.get("sl_tp_functional_result")
    if test_result and test_result.get("trade_id") == test_position_id:
        st.success(
            f'Functional close test passed: {test_result["kind"]}. '
            f'Simulated exit: {test_result["exit"]:.8g} USDT; '
            f'P&L: {test_result["pnl"]:+.2f} USDT. '
            f'Test copy open positions: {test_result["remaining"]}; '
            f'test copy closed trades: {test_result["closed_count"]}.'
        )
        st.info(
            "Test copy par position close hui. Live account ko touch nahi kiya; "
            "aapki asli position abhi open rehni chahiye."
        )
    if st.session_state.get("sl_tp_functional_error"):
        st.error(f'Test failed: {st.session_state["sl_tp_functional_error"]}')
else:
    st.info("SL/TP Test Lab ke liye pehle ek open paper position honi chahiye.")

# Open positions and manual close
st.subheader("Open paper positions")
if st.session_state.open_positions:
    open_rows = []
    for position in st.session_state.open_positions:
        mark = current_prices.get(position["symbol"], position["mark_price"])
        pnl = (mark - position["entry_price"]) * position["quantity"]
        open_rows.append({
            "ID": position["trade_id"],
            "Pair": position["symbol"],
            "Entry": position["entry_price"],
            "Current": mark,
            "Quantity": position["quantity"],
            "Position value": position["quantity"] * mark,
            "Stop Loss": position["stop_loss"],
            "Take Profit": position["take_profit"],
            "Unrealized P&L": pnl,
        })
    st.dataframe(pd.DataFrame(open_rows), use_container_width=True, hide_index=True)
    ids = [p["trade_id"] for p in st.session_state.open_positions]
    with st.form("close_paper_trade_form"):
        selected_trade_id = st.selectbox(
            "Select position to close",
            ids,
            format_func=lambda trade_id: next(
                f'#{p["trade_id"]} · {p["symbol"]}'
                for p in st.session_state.open_positions
                if p["trade_id"] == trade_id
            ),
        )
        close_trade = st.form_submit_button("Close selected paper position")
    if close_trade:
        position = next(p for p in st.session_state.open_positions if p["trade_id"] == selected_trade_id)
        # Manual closes must use a fresh public ticker price, not the 30-second cache.
        try:
            fresh_price_data = request_json(
                f"{BASE_URL}/api/v3/ticker/price",
                params={"symbol": position["symbol"]},
                timeout=10,
            )
            exit_price = float(fresh_price_data.get("price", 0))
            if exit_price <= 0:
                raise ValueError("Invalid fresh ticker price.")
            current_prices[position["symbol"]] = exit_price
        except Exception as price_error:
            st.error(friendly_api_error(price_error, "Fresh close price"))
            st.stop()
        new_open, new_closed, new_cash, closed_trade = close_paper_position_in_state(
            st.session_state.open_positions,
            st.session_state.closed_trades,
            st.session_state.cash_balance,
            selected_trade_id,
            exit_price,
            "MANUAL CLOSE",
        )
        st.session_state.close_save_unconfirmed = False
        close_result = persist_close_transaction(
            closed_trade, new_open, new_cash, st.session_state.next_trade_id
        )
        if close_result == "ALREADY_CLOSED":
            st.success("This position was already closed and recorded. Account refreshed from the database.")
            st.rerun()
        if close_result:
            st.success(f"Paper position closed and saved securely. P&L: {closed_trade['pnl_usdt']:+.2f} USDT")
            st.rerun()
        else:
            if st.session_state.close_save_unconfirmed:
                st.error("Close could not be confirmed. The account was rechecked against Supabase; verify the position status before trying again.")
            else:
                st.error("Close was not saved securely. Your position remains open; please retry later.")
else:
    st.info("No open paper positions.")

st.subheader("Closed trade history")
if supabase_error:
    st.warning(f"Supabase connection issue: {supabase_error}")

if st.session_state.closed_trades:
    history = pd.DataFrame(st.session_state.closed_trades)
    display_columns = [
        "trade_id", "symbol", "entry_price", "exit_price", "quantity",
        "pnl_usdt", "exit_reason", "opened_at", "closed_at",
    ]
    available_columns = [column for column in display_columns if column in history.columns]
    st.dataframe(
        history[available_columns].sort_values("trade_id", ascending=False),
        use_container_width=True,
        hide_index=True,
    )
else:
    st.info("Closed paper trades will appear here.")

# Step 19.4: Live idempotent duplicate-close verification.
st.divider()
st.subheader("🧪 Duplicate-Close Protection Test (Step 19.4)")
st.caption(
    "This test replays the RPC for an already-closed trade belonging to the signed-in user. "
    "The SQL function should return ALREADY_CLOSED before any write; the app then reloads "
    "the authoritative account and history. It never closes an open position."
)

if st.button("Run Safe Duplicate-Close Verification", key="safe_duplicate_close_test"):
    try:
        existing_rows = (
            supabase_client.table("user_trade_history")
            .select("*")
            .eq("user_id", auth_user_id)
            .not_.is_("app_trade_id", "null")
            .order("id", desc=True)
            .limit(1)
            .execute()
        ).data or []
        if not existing_rows:
            st.warning(
                "No closed trade with app_trade_id is available for this account. "
                "Use the test account that completed the recent paper BUY/CLOSE test."
            )
        else:
            row = existing_rows[0]
            trade_id = int(row["app_trade_id"])
            account_before = (
                supabase_client.table("user_paper_accounts")
                .select("cash_balance,open_positions,next_trade_id")
                .eq("user_id", auth_user_id).limit(1).execute()
            ).data or []
            history_before = (
                supabase_client.table("user_trade_history")
                .select("id")
                .eq("user_id", auth_user_id)
                .eq("app_trade_id", trade_id).execute()
            ).data or []
            replay_payload = {
                "symbol": str(row.get("symbol") or ""),
                "side": str(row.get("side") or "LONG"),
                "entry_price": float(row.get("entry_price") or 0),
                "exit_price": float(row.get("exit_price") or 0),
                "quantity": float(row.get("quantity") or 0),
                "pnl": float(row.get("pnl") or 0),
                "status": "CLOSED",
                "exit_reason": str(row.get("exit_reason") or ""),
                "opened_at": row.get("opened_at"),
                "closed_at": row.get("closed_at"),
            }
            account = account_before[0] if account_before else {}
            replay_response = supabase_client.rpc("close_user_paper_trade", {
                "p_user_id": auth_user_id,
                "p_app_trade_id": trade_id,
                "p_cash_balance": float(account.get("cash_balance") or 0),
                "p_open_positions": account.get("open_positions") or [],
                "p_next_trade_id": int(account.get("next_trade_id") or 1),
                "p_trade": replay_payload,
            }).execute()
            replay_result = replay_response.data
            if isinstance(replay_result, list) and replay_result:
                replay_result = replay_result[0]
            refreshed = (
                replay_result == "ALREADY_CLOSED"
                and refresh_authoritative_account_state()
            )
            account_after = (
                supabase_client.table("user_paper_accounts")
                .select("cash_balance,open_positions,next_trade_id")
                .eq("user_id", auth_user_id).limit(1).execute()
            ).data or []
            history_after = (
                supabase_client.table("user_trade_history")
                .select("id")
                .eq("user_id", auth_user_id)
                .eq("app_trade_id", trade_id).execute()
            ).data or []
            unchanged = account_before == account_after and len(history_before) == len(history_after) == 1
            if refreshed and unchanged:
                st.success(
                    f"Duplicate-Close Verification PASSED. RPC returned ALREADY_CLOSED; "
                    f"trade ID {trade_id} still has exactly one history row; account state unchanged and refreshed."
                )
            else:
                st.error(
                    "Duplicate-Close Verification FAILED or could not be confirmed. "
                    f"RPC result: {replay_result}; refreshed: {refreshed}; "
                    f"account/history unchanged: {unchanged}. Stop paper trading and share this message."
                )
    except Exception:
        st.error(
            "Duplicate-Close Verification could not complete. No open position was intentionally closed. "
            "Check the database connection and share this message."
        )


st.caption(
    "Important: Educational simulator only. Signals can be wrong; no guaranteed returns. "
    "Paper trades are long-only and use public market prices. Closed trade history and paper account "
    "state are saved to Supabase when secure credentials and tables are configured. "
    "Auto mode runs only when you press Run scan; it is not 24/7. "
    "These are not exchange orders and do not include trading fees, slippage or tax."
)

st.subheader("🤖 GROKNEXA Auto Scan Report")
try:
    report_url = "https://raw.githubusercontent.com/herry1432/groknexa-ai-trader/main/latest_scan.json"
    scan_data = request_json(report_url, timeout=15)
    st.json(scan_data)
except Exception:
    st.warning("Latest scan report is not available yet.")
