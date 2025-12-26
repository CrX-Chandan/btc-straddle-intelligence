"""
BTC SHORT STRADDLE INTELLIGENCE SYSTEM v2.0
A professional-grade Streamlit dashboard for short straddle trading on Delta Exchange

NEW FEATURES v2.0:
- Strike-Level Deep Intelligence
- Call/Put Writer Activity Tagging
- Net Writer Dominance Classification
- Enhanced Strike Detail Panels
- Writer Activity Safety Checks
"""

import streamlit as st
from streamlit_autorefresh import st_autorefresh
import requests
import pandas as pd
import json
import math
from datetime import datetime, timedelta
from collections import defaultdict, deque
from typing import Dict, List, Optional, Tuple
import os

# ============================================================================
# PAGE CONFIGURATION
# ============================================================================

st.set_page_config(
    page_title="BTC Short Straddle Intelligence v2.0",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ============================================================================
# CONSTANTS
# ============================================================================

BASE_URL = 'https://api.india.delta.exchange'
CONFIG_FILE = 'config.json'
JOURNAL_FILE = 'trade_journal.csv'

# ============================================================================
# DEFAULT CONFIGURATION
# ============================================================================

DEFAULT_CONFIG = {
    # Refresh & Data
    'refresh_interval': 300,  # seconds
    'spot_volatility_lookback': 12,  # cycles
    'iv_history_window': 6,  # cycles
    'oi_history_window': 6,  # cycles
    'analysis_range_pct': 2.0,  # % from spot
    
    # IV Rules
    'iv_slope_threshold': 2.0,  # %
    'min_iv_percentile': 20,  # %
    'max_iv_for_short': 100,  # %
    'flat_iv_tolerance': 2.0,  # %
    'allow_flat_iv': True,
    'block_iv_expansion': True,
    
    # OI Rules
    'min_delta_oi': 5,
    'oi_flat_tolerance': 2.0,  # %
    'require_both_oi_increase': False,
    
    # Short Straddle Rules
    'enable_straddle_scanner': True,
    'min_straddle_confidence': 2.5,
    'max_position_size_pct': 100,
    'block_high_realized_vol': True,
    'block_iv_expansion_trades': True,
    'block_hedging_panic': True,
    
    # Decay Engine Rules
    'compression_threshold': 0.60,
    'confidence_aggressive': 3.0,
    'confidence_moderate': 2.0,
    'confidence_avoid': 1.0,
    'max_strikes_display': 10,
    'allow_tier3_trades': True,
    
    # Proximity Settings
    'weekend_base_proximity': 0.8,
    'weekday_base_proximity': 1.5,
    'min_proximity_floor': 0.5,
    'max_proximity_cap': 3.0,
    'tier_1_multiplier': 0.4,
    'tier_2_multiplier': 0.7,
    'tier_3_multiplier': 1.0,
    
    # Alerts & Safety
    'daily_max_trades': 5,
    'force_no_trade_mode': False,
    
    # Max Pain & Compression
    'max_pain_proximity': 600,  # $
    
    # NEW: Writer Activity Detection
    'writer_oi_threshold': 5,  # Minimum ΔOI to detect writer activity
    'premium_stability_threshold': 2.0,  # % change to consider stable
}

# ============================================================================
# SESSION STATE INITIALIZATION
# ============================================================================

def init_session_state():
    """Initialize all session state variables"""
    
    if 'initialized' not in st.session_state:
        st.session_state.initialized = True
        st.session_state.config = load_config()
        st.session_state.iv_history = deque(maxlen=st.session_state.config['iv_history_window'])
        st.session_state.oi_history = deque(maxlen=st.session_state.config['oi_history_window'])
        st.session_state.spot_price_history = deque(maxlen=st.session_state.config['spot_volatility_lookback'])
        st.session_state.previous_snapshot = {}
        st.session_state.previous_premium_snapshot = {}  # NEW: Track premium changes
        st.session_state.last_refresh = None
        st.session_state.trades_today = 0
        st.session_state.selected_expiry = None
        st.session_state.straddle_verdict = None
        st.session_state.decay_opportunities = []
        st.session_state.selected_strike_detail = None  # NEW: For strike detail panel

# ============================================================================
# CONFIGURATION MANAGEMENT
# ============================================================================

def load_config() -> Dict:
    """Load configuration from file or return defaults"""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r') as f:
                config = json.load(f)
                # Merge with defaults to handle new keys
                return {**DEFAULT_CONFIG, **config}
        except Exception as e:
            st.error(f"Error loading config: {e}")
            return DEFAULT_CONFIG.copy()
    return DEFAULT_CONFIG.copy()

def save_config(config: Dict):
    """Save configuration to file"""
    try:
        with open(CONFIG_FILE, 'w') as f:
            json.dump(config, f, indent=2)
        st.success("✅ Configuration saved successfully!")
    except Exception as e:
        st.error(f"❌ Error saving config: {e}")

# ============================================================================
# JOURNAL MANAGEMENT
# ============================================================================

def load_journal() -> pd.DataFrame:
    """Load trading journal from CSV"""
    if os.path.exists(JOURNAL_FILE):
        try:
            return pd.read_csv(JOURNAL_FILE)
        except Exception as e:
            st.error(f"Error loading journal: {e}")
            return pd.DataFrame()
    return pd.DataFrame()

def save_journal(df: pd.DataFrame):
    """Save trading journal to CSV"""
    try:
        df.to_csv(JOURNAL_FILE, index=False)
    except Exception as e:
        st.error(f"Error saving journal: {e}")

def add_journal_entry(entry: Dict):
    """Add new entry to journal"""
    df = load_journal()
    new_entry = pd.DataFrame([entry])
    df = pd.concat([df, new_entry], ignore_index=True)
    save_journal(df)
    st.success("✅ Trade logged successfully!")

# ============================================================================
# DELTA EXCHANGE API FUNCTIONS
# ============================================================================

@st.cache_data(ttl=300)
def get_spot_price() -> Optional[float]:
    """Fetch BTC spot price"""
    try:
        response = requests.get(f'{BASE_URL}/v2/tickers/BTCUSD', timeout=10)
        if response.status_code == 200:
            data = response.json()
            spot = float(data['result']['spot_price'])
            return spot
    except Exception as e:
        st.error(f"❌ Error fetching spot price: {e}")
    return None

@st.cache_data(ttl=300)
def get_perpetual_oi() -> Optional[Dict]:
    """Fetch BTC perpetual OI data"""
    try:
        response = requests.get(f'{BASE_URL}/v2/tickers/BTCUSD', timeout=10)
        if response.status_code == 200:
            data = response.json()['result']
            return {
                'oi': float(data.get('oi', 0)),
                'oi_usd': float(data.get('oi_value_usd', 0)),
                'volume': float(data.get('volume', 0))
            }
    except Exception as e:
        st.error(f"❌ Error fetching perp OI: {e}")
    return None

@st.cache_data(ttl=300)
def get_available_expiries() -> List[str]:
    """Get all available expiry dates for BTC options"""
    try:
        response = requests.get(
            f'{BASE_URL}/v2/products',
            params={'contract_types': 'call_options,put_options', 'states': 'live'},
            timeout=10
        )
        if response.status_code == 200:
            products = response.json()['result']
            
            expiry_dates = set()
            for product in products:
                if product.get('settlement_time') and product['underlying_asset']['symbol'] == 'BTC':
                    expiry_dates.add(product['settlement_time'])
            
            if not expiry_dates:
                return []
            
            sorted_expiries = sorted(expiry_dates, key=lambda x: datetime.fromisoformat(x.replace('Z', '+00:00')))
            
            # Convert to DD-MM-YYYY format
            formatted_expiries = []
            for exp in sorted_expiries:
                exp_dt = datetime.fromisoformat(exp.replace('Z', '+00:00'))
                formatted_expiries.append(exp_dt.strftime('%d-%m-%Y'))
            
            return formatted_expiries
    except Exception as e:
        st.error(f"❌ Error fetching available expiries: {e}")
    return []

@st.cache_data(ttl=300)
def fetch_options_chain(expiry_date: str, spot_price: float, range_pct: float) -> Tuple[Dict, Dict]:
    """Fetch and organize options chain data"""
    strikes_data = defaultdict(lambda: {
        'call_oi': 0,
        'put_oi': 0,
        'call_volume': 0,
        'put_volume': 0,
        'call_symbol': None,
        'put_symbol': None,
        'call_mark_iv': 0,
        'put_mark_iv': 0,
        'call_bid_iv': 0,
        'put_bid_iv': 0,
        'call_ask_iv': 0,
        'put_ask_iv': 0,
        'call_mark_price': 0,
        'put_mark_price': 0,
        'call_bid': 0,
        'call_ask': 0,
        'put_bid': 0,
        'put_ask': 0,
    })
    
    total_call_oi = 0
    total_put_oi = 0
    total_call_volume = 0
    total_put_volume = 0
    
    lower_bound = spot_price * (1 - range_pct / 100)
    upper_bound = spot_price * (1 + range_pct / 100)
    
    try:
        response = requests.get(
            f'{BASE_URL}/v2/tickers',
            params={
                'contract_types': 'call_options,put_options',
                'underlying_asset_symbols': 'BTC',
                'expiry_date': expiry_date
            },
            timeout=15
        )
        
        if response.status_code != 200:
            st.error(f"❌ Error fetching options chain: HTTP {response.status_code}")
            return {}, {}
        
        tickers = response.json()['result']
        
        for ticker in tickers:
            strike_price = ticker.get('strike_price')
            if not strike_price:
                continue
            
            strike = float(strike_price)
            
            if strike < lower_bound or strike > upper_bound:
                continue
            
            contract_type = ticker.get('contract_type')
            symbol = ticker.get('symbol')
            oi = float(ticker.get('oi', 0))
            volume = float(ticker.get('volume', 0))
            mark_price = float(ticker.get('mark_price', 0))
            
            quotes = ticker.get('quotes', {})
            mark_iv = float(quotes.get('mark_iv', 0)) if quotes.get('mark_iv') else 0
            bid_iv = float(quotes.get('bid_iv', 0)) if quotes.get('bid_iv') else 0
            ask_iv = float(quotes.get('ask_iv', 0)) if quotes.get('ask_iv') else 0
            best_bid = float(quotes.get('best_bid', 0)) if quotes.get('best_bid') else 0
            best_ask = float(quotes.get('best_ask', 0)) if quotes.get('best_ask') else 0
            
            if contract_type == 'call_options':
                strikes_data[strike]['call_oi'] = oi
                strikes_data[strike]['call_volume'] = volume
                strikes_data[strike]['call_symbol'] = symbol
                strikes_data[strike]['call_mark_iv'] = mark_iv
                strikes_data[strike]['call_bid_iv'] = bid_iv
                strikes_data[strike]['call_ask_iv'] = ask_iv
                strikes_data[strike]['call_mark_price'] = mark_price
                strikes_data[strike]['call_bid'] = best_bid
                strikes_data[strike]['call_ask'] = best_ask
                total_call_oi += oi
                total_call_volume += volume
            elif contract_type == 'put_options':
                strikes_data[strike]['put_oi'] = oi
                strikes_data[strike]['put_volume'] = volume
                strikes_data[strike]['put_symbol'] = symbol
                strikes_data[strike]['put_mark_iv'] = mark_iv
                strikes_data[strike]['put_bid_iv'] = bid_iv
                strikes_data[strike]['put_ask_iv'] = ask_iv
                strikes_data[strike]['put_mark_price'] = mark_price
                strikes_data[strike]['put_bid'] = best_bid
                strikes_data[strike]['put_ask'] = best_ask
                total_put_oi += oi
                total_put_volume += volume
        
    except Exception as e:
        st.error(f"❌ Error fetching options chain: {e}")
        return {}, {}
    
    # Calculate ΔOI and ΔPremium
    for strike in strikes_data.keys():
        if strike in st.session_state.previous_snapshot:
            prev = st.session_state.previous_snapshot[strike]
            strikes_data[strike]['delta_call_oi'] = strikes_data[strike]['call_oi'] - prev['call_oi']
            strikes_data[strike]['delta_put_oi'] = strikes_data[strike]['put_oi'] - prev['put_oi']
        else:
            strikes_data[strike]['delta_call_oi'] = 0
            strikes_data[strike]['delta_put_oi'] = 0
        
        # NEW: Calculate premium changes
        if strike in st.session_state.previous_premium_snapshot:
            prev_premium = st.session_state.previous_premium_snapshot[strike]
            
            call_premium_change = 0
            if prev_premium['call_mark_price'] > 0:
                call_premium_change = ((strikes_data[strike]['call_mark_price'] - prev_premium['call_mark_price']) / 
                                      prev_premium['call_mark_price'] * 100)
            
            put_premium_change = 0
            if prev_premium['put_mark_price'] > 0:
                put_premium_change = ((strikes_data[strike]['put_mark_price'] - prev_premium['put_mark_price']) / 
                                     prev_premium['put_mark_price'] * 100)
            
            strikes_data[strike]['delta_call_premium_pct'] = call_premium_change
            strikes_data[strike]['delta_put_premium_pct'] = put_premium_change
        else:
            strikes_data[strike]['delta_call_premium_pct'] = 0
            strikes_data[strike]['delta_put_premium_pct'] = 0
    
    # Update snapshots
    st.session_state.previous_snapshot = {
        strike: {
            'call_oi': data['call_oi'],
            'put_oi': data['put_oi'],
        }
        for strike, data in strikes_data.items()
    }
    
    st.session_state.previous_premium_snapshot = {
        strike: {
            'call_mark_price': data['call_mark_price'],
            'put_mark_price': data['put_mark_price'],
        }
        for strike, data in strikes_data.items()
    }
    
    pcr_oi = total_put_oi / total_call_oi if total_call_oi > 0 else 0
    pcr_volume = total_put_volume / total_call_volume if total_call_volume > 0 else 0
    
    return dict(strikes_data), {
        'total_call_oi': total_call_oi,
        'total_put_oi': total_put_oi,
        'total_call_volume': total_call_volume,
        'total_put_volume': total_put_volume,
        'total_oi': total_call_oi + total_put_oi,
        'pcr_oi': pcr_oi,
        'pcr_volume': pcr_volume,
        'cpr_oi': 1 / pcr_oi if pcr_oi > 0 else 0,
        'cpr_volume': 1 / pcr_volume if pcr_volume > 0 else 0
    }

# ============================================================================
# ANALYSIS FUNCTIONS
# ============================================================================

def is_weekend() -> bool:
    """Check if current day is weekend"""
    return datetime.now().weekday() >= 5

def calculate_realized_volatility() -> Optional[float]:
    """Calculate realized volatility from recent spot price movements"""
    if len(st.session_state.spot_price_history) < 3:
        return None
    
    returns = []
    prices = list(st.session_state.spot_price_history)
    for i in range(1, len(prices)):
        ret = (prices[i] - prices[i-1]) / prices[i-1]
        returns.append(ret)
    
    if not returns:
        return None
    
    mean_return = sum(returns) / len(returns)
    variance = sum((r - mean_return) ** 2 for r in returns) / len(returns)
    std_dev = math.sqrt(variance)
    
    # Annualize (assuming 5-minute intervals, 288 intervals per day)
    annualized_vol = std_dev * math.sqrt(288 * 365) * 100
    
    return annualized_vol

def get_dynamic_proximity(atm_iv: Optional[float] = None, realized_vol: Optional[float] = None) -> Dict:
    """Calculate dynamic proximity based on day type and volatility"""
    config = st.session_state.config
    
    # Base proximity from day of week
    if is_weekend():
        base_proximity = config['weekend_base_proximity']
        day_type = "Weekend"
    else:
        base_proximity = config['weekday_base_proximity']
        day_type = "Weekday"
    
    # Adjust based on realized volatility
    adjustment_factor = 1.0
    vol_regime = "NORMAL"
    
    if realized_vol is not None:
        if realized_vol < 40:
            adjustment_factor = 0.7
            vol_regime = "VERY_LOW"
        elif realized_vol < 60:
            adjustment_factor = 0.85
            vol_regime = "LOW"
        elif realized_vol < 80:
            adjustment_factor = 1.0
            vol_regime = "NORMAL"
        elif realized_vol < 100:
            adjustment_factor = 1.3
            vol_regime = "HIGH"
        elif realized_vol < 130:
            adjustment_factor = 1.6
            vol_regime = "VERY_HIGH"
        else:
            adjustment_factor = 2.0
            vol_regime = "EXTREME"
    
    # Further adjust based on ATM IV
    if atm_iv is not None:
        iv_pct = atm_iv * 100
        if iv_pct < 50:
            adjustment_factor *= 0.9
        elif iv_pct > 90:
            adjustment_factor *= 1.2
    
    # Calculate final proximity with caps
    final_proximity = base_proximity * adjustment_factor
    final_proximity = max(config['min_proximity_floor'], min(config['max_proximity_cap'], final_proximity))
    
    # Calculate tier proximities
    tier_1_proximity = final_proximity * config['tier_1_multiplier']
    tier_2_proximity = final_proximity * config['tier_2_multiplier']
    tier_3_proximity = final_proximity * config['tier_3_multiplier']
    
    return {
        'tier_1': tier_1_proximity,
        'tier_2': tier_2_proximity,
        'tier_3': tier_3_proximity,
        'base': final_proximity,
        'regime': vol_regime,
        'day_type': day_type,
        'adjustment_factor': adjustment_factor,
        'realized_vol': realized_vol,
        'atm_iv_pct': atm_iv * 100 if atm_iv else None
    }

def find_atm_strike(spot_price: float, strikes_data: Dict) -> Optional[float]:
    """Find the ATM strike closest to spot price"""
    if not strikes_data:
        return None
    
    strikes = list(strikes_data.keys())
    atm_strike = min(strikes, key=lambda x: abs(x - spot_price))
    return atm_strike

def calculate_atm_straddle_iv(strikes_data: Dict, atm_strike: float) -> Optional[Dict]:
    """Calculate ATM straddle IV"""
    if not atm_strike or atm_strike not in strikes_data:
        return None
    
    data = strikes_data[atm_strike]
    
    call_iv = data.get('call_mark_iv', 0)
    put_iv = data.get('put_mark_iv', 0)
    
    if call_iv == 0 or put_iv == 0:
        return None
    
    straddle_iv = (call_iv + put_iv) / 2
    iv_skew = call_iv - put_iv
    
    return {
        'call_iv': call_iv,
        'put_iv': put_iv,
        'straddle_iv': straddle_iv,
        'iv_skew': iv_skew,
        'strike': atm_strike
    }

def calculate_iv_slope() -> Dict:
    """Calculate IV slope from recent history"""
    if len(st.session_state.iv_history) < 2:
        return {'slope': 0, 'trend': 'insufficient_data', 'confidence': 0}
    
    n = len(st.session_state.iv_history)
    x = list(range(n))
    y = [entry['straddle_iv'] for entry in st.session_state.iv_history]
    
    x_mean = sum(x) / n
    y_mean = sum(y) / n
    
    numerator = sum((x[i] - x_mean) * (y[i] - y_mean) for i in range(n))
    denominator = sum((x[i] - x_mean) ** 2 for i in range(n))
    
    if denominator == 0:
        return {'slope': 0, 'trend': 'flat', 'confidence': 0}
    
    slope = numerator / denominator
    
    if y_mean > 0:
        slope_pct = (slope / y_mean) * 100
    else:
        slope_pct = 0
    
    config = st.session_state.config
    if abs(slope_pct) < config['iv_slope_threshold']:
        trend = 'flat'
    elif slope_pct > 0:
        trend = 'rising'
    else:
        trend = 'falling'
    
    confidence = min(n / config['iv_history_window'], 1.0)
    
    return {
        'slope': slope_pct,
        'trend': trend,
        'confidence': confidence,
        'data_points': n
    }

def calculate_oi_change() -> Dict:
    """Calculate total OI change from recent history"""
    if len(st.session_state.oi_history) < 2:
        return {'delta_oi': 0, 'delta_oi_pct': 0, 'trend': 'insufficient_data'}
    
    latest_oi = st.session_state.oi_history[-1]
    previous_oi = st.session_state.oi_history[-2]
    
    delta_oi = latest_oi - previous_oi
    delta_oi_pct = (delta_oi / previous_oi * 100) if previous_oi > 0 else 0
    
    config = st.session_state.config
    if abs(delta_oi_pct) < config['oi_flat_tolerance']:
        trend = 'flat'
    elif delta_oi > 0:
        trend = 'increasing'
    else:
        trend = 'decreasing'
    
    return {
        'delta_oi': delta_oi,
        'delta_oi_pct': delta_oi_pct,
        'trend': trend
    }

def classify_market_regime(iv_slope_data: Dict, oi_change_data: Dict) -> Dict:
    """Classify market regime based on IV trend and OI change"""
    iv_trend = iv_slope_data['trend']
    oi_trend = oi_change_data['trend']
    
    if iv_trend == 'falling' and oi_trend == 'increasing':
        return {
            'regime': 'PREMIUM_ABSORPTION',
            'description': 'IV↓ + OI↑ → Premium absorption (BEST short-vol edge)',
            'signal': 'STRONG_SELL_VOL',
            'emoji': '🟢💎',
            'confidence_boost': 2.0
        }
    elif iv_trend == 'falling' and oi_trend == 'flat':
        return {
            'regime': 'PASSIVE_DECAY',
            'description': 'IV↓ + OI flat → Passive decay (GOOD short-vol edge)',
            'signal': 'SELL_VOL',
            'emoji': '🟢',
            'confidence_boost': 1.5
        }
    elif iv_trend == 'rising' and oi_trend == 'increasing':
        return {
            'regime': 'EXPANSION_RISK',
            'description': 'IV↑ + OI↑ → Expansion risk (AVOID selling)',
            'signal': 'AVOID_SELL',
            'emoji': '🔴⚠️',
            'confidence_boost': -2.0
        }
    elif iv_trend == 'rising' and oi_trend == 'decreasing':
        return {
            'regime': 'HEDGING_PANIC',
            'description': 'IV↑ + OI↓ → Hedging panic (CAUTION)',
            'signal': 'CAUTION',
            'emoji': '🟡⚡',
            'confidence_boost': -1.0
        }
    elif iv_trend == 'falling' and oi_trend == 'decreasing':
        return {
            'regime': 'UNWINDING',
            'description': 'IV↓ + OI↓ → Position unwinding (NEUTRAL)',
            'signal': 'NEUTRAL',
            'emoji': '⚪',
            'confidence_boost': 0.5
        }
    elif iv_trend == 'rising' and oi_trend == 'flat':
        return {
            'regime': 'VOLATILITY_SPIKE',
            'description': 'IV↑ + OI flat → Volatility spike (WAIT)',
            'signal': 'WAIT',
            'emoji': '🟡',
            'confidence_boost': -0.5
        }
    elif iv_trend == 'flat' and oi_trend == 'increasing':
        return {
            'regime': 'BUILDING_POSITIONS',
            'description': 'IV flat + OI↑ → Building positions (MONITOR)',
            'signal': 'MONITOR',
            'emoji': '🔵',
            'confidence_boost': 1.0
        }
    else:
        return {
            'regime': 'NEUTRAL',
            'description': f'IV {iv_trend} + OI {oi_trend} → Mixed signals',
            'signal': 'NEUTRAL',
            'emoji': '⚪',
            'confidence_boost': 0
        }

def calculate_max_pain(strikes_data: Dict) -> Optional[float]:
    """Calculate max pain strike"""
    if not strikes_data:
        return None
    
    pain_values = {}
    strikes = sorted(strikes_data.keys())
    
    for test_strike in strikes:
        total_pain = 0
        for strike, data in strikes_data.items():
            if strike > test_strike:
                total_pain += data['call_oi'] * (strike - test_strike)
            if strike < test_strike:
                total_pain += data['put_oi'] * (test_strike - strike)
        pain_values[test_strike] = total_pain
    
    if pain_values:
        return min(pain_values, key=pain_values.get)
    return None

def get_proximity_tier(distance_from_spot_pct: float, proximity_config: Dict) -> Tuple[int, float]:
    """Determine which proximity tier a strike falls into"""
    if distance_from_spot_pct <= proximity_config['tier_1']:
        return 1, 0.5
    elif distance_from_spot_pct <= proximity_config['tier_2']:
        return 2, 0.3
    elif distance_from_spot_pct <= proximity_config['tier_3']:
        return 3, 0.1
    else:
        return 4, 0.0

def calculate_bid_ask_spread(bid: float, ask: float) -> Tuple[float, str]:
    """Calculate bid-ask spread and liquidity impression"""
    if bid == 0 or ask == 0:
        return 0.0, "No Liquidity"
    
    spread = ask - bid
    spread_pct = (spread / ask) * 100 if ask > 0 else 0
    
    if spread_pct < 1:
        impression = "Tight (Excellent)"
    elif spread_pct < 3:
        impression = "Moderate"
    elif spread_pct < 5:
        impression = "Wide"
    else:
        impression = "Very Wide (Poor)"
    
    return spread, impression

# ============================================================================
# NEW: WRITER ACTIVITY DETECTION FUNCTIONS
# ============================================================================

def classify_writer_activity(delta_oi: float, delta_premium_pct: float, side: str = 'call') -> Dict:
    """
    Classify writer/buyer activity for a specific side (call or put)
    
    Returns:
        Dict with 'activity', 'label', 'emoji', 'description'
    """
    config = st.session_state.config
    threshold = config['writer_oi_threshold']
    premium_threshold = config['premium_stability_threshold']
    
    # No significant OI change
    if abs(delta_oi) < threshold:
        return {
            'activity': 'FLAT',
            'label': 'Flat',
            'emoji': '⚪',
            'description': f'No significant {side} activity'
        }
    
    # OI Increasing
    if delta_oi > threshold:
        # Premium stable or falling = Writers active
        if delta_premium_pct <= premium_threshold:
            return {
                'activity': 'WRITER',
                'label': 'Writer Active',
                'emoji': '🟢',
                'description': f'{side.capitalize()} writers selling (OI↑, Premium stable/↓)'
            }
        # Premium rising = Buyers active
        else:
            return {
                'activity': 'BUYER',
                'label': 'Buyer Active',
                'emoji': '🔴',
                'description': f'{side.capitalize()} buyers demanding (OI↑, Premium↑)'
            }
    
    # OI Decreasing
    else:
        return {
            'activity': 'UNWINDING',
            'label': 'Unwinding',
            'emoji': '🟡',
            'description': f'{side.capitalize()} positions closing (OI↓)'
        }

def calculate_net_writer_bias(call_activity: Dict, put_activity: Dict) -> Dict:
    """
    Calculate net writer dominance across both sides
    
    Returns:
        Dict with 'bias', 'label', 'emoji', 'description', 'confidence_adjustment'
    """
    
    call_state = call_activity['activity']
    put_state = put_activity['activity']
    
    # IDEAL: Both sides writing
    if call_state == 'WRITER' and put_state == 'WRITER':
        return {
            'bias': 'BOTH_WRITING',
            'label': 'Both Sides Writing',
            'emoji': '🟢💎',
            'description': 'Ideal decay setup - writers on both sides',
            'confidence_adjustment': 0.5,
            'safety_flag': None
        }
    
    # GOOD: One side writing, other flat
    if (call_state == 'WRITER' and put_state == 'FLAT') or (put_state == 'WRITER' and call_state == 'FLAT'):
        dominant_side = 'Call' if call_state == 'WRITER' else 'Put'
        return {
            'bias': f'{dominant_side.upper()}_WRITER_DOMINANT',
            'label': f'{dominant_side} Writers Dominant',
            'emoji': '🟢',
            'description': f'{dominant_side} writers active, other side flat',
            'confidence_adjustment': 0.2,
            'safety_flag': None
        }
    
    # NEUTRAL: Both flat
    if call_state == 'FLAT' and put_state == 'FLAT':
        return {
            'bias': 'FLAT',
            'label': 'No Activity',
            'emoji': '⚪',
            'description': 'No significant writer or buyer activity',
            'confidence_adjustment': 0,
            'safety_flag': None
        }
    
    # CAUTION: Mixed activity
    if (call_state == 'WRITER' and put_state == 'BUYER') or (put_state == 'WRITER' and call_state == 'BUYER'):
        return {
            'bias': 'MIXED',
            'label': 'Mixed Activity',
            'emoji': '🟡',
            'description': 'One side writing, other side buying - directional bias',
            'confidence_adjustment': -0.2,
            'safety_flag': 'DIRECTIONAL_BIAS'
        }
    
    # WARNING: Both sides buying
    if call_state == 'BUYER' and put_state == 'BUYER':
        return {
            'bias': 'BUYERS_DOMINANT',
            'label': 'Buyers Dominant',
            'emoji': '🔴',
            'description': 'Buyers on both sides - avoid selling premium',
            'confidence_adjustment': -1.0,
            'safety_flag': 'BUYER_DOMINANCE'
        }
    
    # CAUTION: Unwinding activity
    if 'UNWINDING' in [call_state, put_state]:
        return {
            'bias': 'UNWINDING',
            'label': 'Position Unwinding',
            'emoji': '🟡',
            'description': 'Positions being closed - uncertain environment',
            'confidence_adjustment': -0.3,
            'safety_flag': 'UNWINDING'
        }
    
    # DEFAULT: Unclear
    return {
        'bias': 'UNCLEAR',
        'label': 'Unclear',
        'emoji': '⚪',
        'description': 'Mixed signals - proceed with caution',
        'confidence_adjustment': 0,
        'safety_flag': 'UNCLEAR'
    }

def analyze_strike_writer_activity(strike_data: Dict) -> Dict:
    """
    Complete writer activity analysis for a strike
    
    Returns comprehensive writer activity data
    """
    
    # Classify call side
    call_activity = classify_writer_activity(
        strike_data.get('delta_call_oi', 0),
        strike_data.get('delta_call_premium_pct', 0),
        'call'
    )
    
    # Classify put side
    put_activity = classify_writer_activity(
        strike_data.get('delta_put_oi', 0),
        strike_data.get('delta_put_premium_pct', 0),
        'put'
    )
    
    # Calculate net bias
    net_bias = calculate_net_writer_bias(call_activity, put_activity)
    
    return {
        'call_activity': call_activity,
        'put_activity': put_activity,
        'net_bias': net_bias
    }

# ============================================================================
# STRADDLE SCANNER FUNCTIONS
# ============================================================================

def calculate_straddle_confidence(
    atm_data: Dict,
    iv_slope_data: Dict,
    oi_change_data: Dict,
    regime_data: Dict,
    bid_ask_quality: Dict
) -> Tuple[float, Dict, str]:
    """
    Calculate confidence score for short straddle (0-5 scale)
    Returns: (score, breakdown, verdict)
    """
    config = st.session_state.config
    
    # Component 1: IV Behavior (-2 to +2)
    iv_slope = iv_slope_data['slope']
    if iv_slope < -5:
        iv_component = 2.0  # Strong decay
    elif iv_slope < -2:
        iv_component = 1.0  # Moderate decay
    elif iv_slope < 2:
        iv_component = 0  # Flat
    elif iv_slope < 5:
        iv_component = -1.0  # Rising
    else:
        iv_component = -2.0  # Strong rise
    
    # Component 2: OI Intent (-1 to +1.5)
    oi_trend = oi_change_data['trend']
    delta_call_oi = atm_data.get('delta_call_oi', 0)
    delta_put_oi = atm_data.get('delta_put_oi', 0)
    
    if oi_trend == 'increasing' and delta_call_oi > config['min_delta_oi'] and delta_put_oi > config['min_delta_oi']:
        oi_component = 1.5  # Active writing on both sides
    elif oi_trend == 'increasing':
        oi_component = 1.0  # General OI increase
    elif oi_trend == 'flat':
        oi_component = 0.5
    else:
        oi_component = -1.0  # Unwinding
    
    # Component 3: Premium Stability (0 to +1)
    straddle_change_pct = atm_data.get('straddle_change_pct', 0)
    if abs(straddle_change_pct) < 1:
        premium_component = 1.0  # Very stable
    elif abs(straddle_change_pct) < 3:
        premium_component = 0.5  # Moderate
    else:
        premium_component = 0  # Volatile
    
    # Component 4: Regime Alignment (-2 to +2)
    regime_component = regime_data['confidence_boost']
    
    # Component 5: Bid-Ask Quality (0 to +0.5)
    call_quality = bid_ask_quality['call']['quality']
    put_quality = bid_ask_quality['put']['quality']
    
    if call_quality == "Tight (Excellent)" and put_quality == "Tight (Excellent)":
        liquidity_component = 0.5
    elif "Moderate" in call_quality or "Moderate" in put_quality:
        liquidity_component = 0.25
    else:
        liquidity_component = 0
    
    # Calculate total score
    raw_score = (
        iv_component +
        oi_component +
        premium_component +
        regime_component +
        liquidity_component
    )
    
    final_score = max(0, min(5.0, raw_score))
    
    breakdown = {
        'iv_behavior': iv_component,
        'oi_intent': oi_component,
        'premium_stability': premium_component,
        'regime_alignment': regime_component,
        'liquidity': liquidity_component,
        'raw_score': raw_score,
        'final_score': final_score
    }
    
    # Determine verdict
    if config['force_no_trade_mode']:
        verdict = "🔴 DO NOT TRADE (Force No-Trade Mode Active)"
    elif final_score >= 4.0:
        verdict = "🟢 SHORT STRADDLE ALLOWED - High Confidence"
    elif final_score >= config['min_straddle_confidence']:
        verdict = "🟡 CAUTION - Moderate Confidence"
    else:
        verdict = "🔴 DO NOT TRADE - Low Confidence"
    
    # Apply safety blocks
    if config['block_iv_expansion_trades'] and regime_data['signal'] in ['AVOID_SELL', 'CAUTION']:
        verdict = "🔴 DO NOT TRADE (IV Expansion Block)"
    
    if config['block_high_realized_vol']:
        realized_vol = calculate_realized_volatility()
        if realized_vol and realized_vol > 100:
            verdict = "🔴 DO NOT TRADE (High Realized Vol Block)"
    
    if config['block_hedging_panic'] and regime_data['regime'] == 'HEDGING_PANIC':
        verdict = "🔴 DO NOT TRADE (Hedging Panic Block)"
    
    return final_score, breakdown, verdict

def get_position_sizing_guidance(confidence_score: float, writer_bias: Optional[Dict] = None) -> Dict:
    """
    Provide position sizing guidance based on confidence score and writer activity
    """
    config = st.session_state.config
    max_size = config['max_position_size_pct']
    
    # Base sizing on confidence
    if confidence_score >= 4.0:
        base_rating = '⭐⭐⭐⭐⭐ MAXIMUM'
        base_size_pct = max_size
        base_action = 'AGGRESSIVE SELL VOL'
        base_description = 'Highest conviction setup - full position recommended'
    elif confidence_score >= 3.5:
        base_rating = '⭐⭐⭐⭐ HIGH'
        base_size_pct = int(max_size * 0.75)
        base_action = 'SELL VOL'
        base_description = 'Strong setup - near-full position recommended'
    elif confidence_score >= 2.5:
        base_rating = '⭐⭐⭐ MODERATE'
        base_size_pct = int(max_size * 0.5)
        base_action = 'CAUTIOUS SELL VOL'
        base_description = 'Decent setup - reduced position recommended'
    elif confidence_score >= 1.5:
        base_rating = '⭐⭐ LOW'
        base_size_pct = int(max_size * 0.2)
        base_action = 'MINIMAL EXPOSURE'
        base_description = 'Weak setup - minimal position only'
    else:
        base_rating = '⭐ AVOID'
        base_size_pct = 0
        base_action = 'DO NOT TRADE'
        base_description = 'Poor setup - avoid trading'
    
    # Adjust for writer activity if provided
    if writer_bias:
        adjustment = writer_bias.get('confidence_adjustment', 0)
        adjusted_size_pct = int(base_size_pct * (1 + adjustment))
        adjusted_size_pct = max(0, min(max_size, adjusted_size_pct))
        
        # Add safety warning if needed
        safety_flag = writer_bias.get('safety_flag')
        if safety_flag == 'BUYER_DOMINANCE':
            return {
                'rating': '⭐ AVOID',
                'size': '0% - Buyer Dominance Detected',
                'size_pct': 0,
                'action': 'DO NOT TRADE',
                'description': '⚠️ High score but buyer dominance detected - AVOID',
                'safety_warning': True
            }
        elif safety_flag in ['DIRECTIONAL_BIAS', 'UNWINDING', 'UNCLEAR']:
            adjusted_size_pct = int(adjusted_size_pct * 0.5)  # Cut size in half
            return {
                'rating': base_rating,
                'size': f'{adjusted_size_pct}% (Reduced due to {safety_flag.replace("_", " ").title()})',
                'size_pct': adjusted_size_pct,
                'action': base_action,
                'description': f'{base_description} - Size reduced due to writer activity concerns',
                'safety_warning': True
            }
        
        # No safety concerns, apply normal adjustment
        return {
            'rating': base_rating,
            'size': f'{adjusted_size_pct}% of max position',
            'size_pct': adjusted_size_pct,
            'action': base_action,
            'description': base_description,
            'safety_warning': False
        }
    
    # No writer bias data, return base sizing
    return {
        'rating': base_rating,
        'size': f'{base_size_pct}% of max position' if base_size_pct > 0 else '0% - Stay out',
        'size_pct': base_size_pct,
        'action': base_action,
        'description': base_description,
        'safety_warning': False
    }

# ============================================================================
# DECAY ENGINE FUNCTIONS
# ============================================================================

def normalize_oi(oi_dict: Dict, side: str = 'call') -> Dict:
    """Normalize OI values to 0-1 range"""
    if not oi_dict:
        return {}
    
    values = [v[f'{side}_oi'] for v in oi_dict.values() if v[f'{side}_oi'] > 0]
    if not values:
        return {k: 0 for k in oi_dict.keys()}
    
    max_oi = max(values)
    if max_oi == 0:
        return {k: 0 for k in oi_dict.keys()}
    
    return {k: v[f'{side}_oi'] / max_oi for k, v in oi_dict.items()}

def calculate_compression_score(
    strike: float,
    strikes_data: Dict,
    spot_price: float,
    max_pain: Optional[float],
    call_norm: Dict,
    put_norm: Dict
) -> Dict:
    """Calculate compression score for a strike"""
    config = st.session_state.config
    data = strikes_data[strike]
    
    c_norm = call_norm.get(strike, 0)
    p_norm = put_norm.get(strike, 0)
    
    epsilon = 0.001
    
    symmetry = 1 - abs(c_norm - p_norm) / (c_norm + p_norm + epsilon)
    intensity = (c_norm + p_norm) / 2
    compression = symmetry * intensity
    
    distance_from_spot = abs(strike - spot_price) / spot_price * 100
    distance_from_max_pain = abs(strike - max_pain) if max_pain else 1000
    
    proximity_multiplier = 1.0
    
    if max_pain and distance_from_max_pain <= config['max_pain_proximity']:
        proximity_multiplier *= 1.2
    
    delta_call_oi = data.get('delta_call_oi', 0)
    delta_put_oi = data.get('delta_put_oi', 0)
    
    if delta_call_oi > config['min_delta_oi'] and delta_put_oi > config['min_delta_oi']:
        proximity_multiplier *= 1.25
    
    final_score = compression * proximity_multiplier
    
    return {
        'score': min(final_score, 1.0),
        'symmetry': symmetry,
        'intensity': intensity,
        'distance_spot_pct': distance_from_spot,
        'distance_max_pain': distance_from_max_pain,
        'delta_call_oi': delta_call_oi,
        'delta_put_oi': delta_put_oi
    }

def calculate_decay_confidence_score(
    compression_score: float,
    iv_slope_data: Dict,
    oi_change_data: Dict,
    regime_data: Dict,
    distance_from_spot: float,
    proximity_config: Dict,
    writer_bias: Optional[Dict] = None
) -> Tuple[float, Dict]:
    """
    Calculate Decay Confidence Score (0-4) with writer activity adjustment
    """
    
    # 1. Compression component (0-1.5)
    compression_component = compression_score * 1.5
    
    # 2. IV trend component (-1 to +1)
    iv_slope = iv_slope_data['slope']
    if iv_slope < -5:
        iv_component = 1.0
    elif iv_slope < -2:
        iv_component = 0.5
    elif iv_slope < 2:
        iv_component = 0
    elif iv_slope < 5:
        iv_component = -0.5
    else:
        iv_component = -1.0
    
    # 3. OI trend component (-0.5 to +1)
    oi_trend = oi_change_data['trend']
    if oi_trend == 'increasing':
        oi_component = 1.0
    elif oi_trend == 'flat':
        oi_component = 0.5
    else:
        oi_component = -0.5
    
    # 4. Regime boost (-2 to +2)
    regime_boost = regime_data['confidence_boost']
    
    # 5. Dynamic proximity component (0-0.5)
    tier, proximity_boost = get_proximity_tier(distance_from_spot, proximity_config)
    proximity_component = proximity_boost
    
    # 6. NEW: Writer activity component (-1 to +0.5)
    writer_component = 0
    if writer_bias:
        writer_component = writer_bias.get('confidence_adjustment', 0)
    
    # Calculate total score
    raw_score = (
        compression_component +
        iv_component +
        oi_component +
        regime_boost +
        proximity_component +
        writer_component
    )
    
    final_score = max(0, min(4.0, raw_score))
    
    breakdown = {
        'compression': compression_component,
        'iv_trend': iv_component,
        'oi_trend': oi_component,
        'regime_boost': regime_boost,
        'proximity': proximity_component,
        'writer_activity': writer_component,
        'proximity_tier': tier,
        'raw_score': raw_score,
        'final_score': final_score
    }
    
    return final_score, breakdown

def classify_strike(strike: float, strikes_data: Dict, compression_data: Dict, spot_price: float) -> str:
    """Classify strike based on OI characteristics"""
    config = st.session_state.config
    data = strikes_data[strike]
    comp = compression_data
    
    call_oi = data['call_oi']
    put_oi = data['put_oi']
    delta_call = data.get('delta_call_oi', 0)
    delta_put = data.get('delta_put_oi', 0)
    
    if comp['score'] >= config['compression_threshold']:
        if delta_call > config['min_delta_oi'] and delta_put > config['min_delta_oi']:
            return "🔥 ACTIVE COMPRESSION ZONE"
        return "⚡ COMPRESSION ZONE"
    
    if call_oi > put_oi * 2:
        if delta_call > config['min_delta_oi']:
            return "🟢 ACTIVE RESISTANCE"
        return "🟢 RESISTANCE"
    
    if put_oi > call_oi * 2:
        if delta_put > config['min_delta_oi']:
            return "🔴 ACTIVE SUPPORT"
        return "🔴 SUPPORT"
    
    if comp['symmetry'] > 0.7 and comp['intensity'] < 0.3:
        return "⚪ WEAK BALANCE"
    
    return "⚔️ CONTESTED"

# ============================================================================
# NEW: STRIKE DETAIL PANEL FUNCTION
# ============================================================================

def render_strike_intelligence_panel(
    strike: float,
    strike_data: Dict,
    compression_data: Dict,
    confidence_data: Dict,
    writer_activity: Dict,
    spot_price: float,
    max_pain: Optional[float],
    regime_data: Dict,
    iv_slope_data: Dict
):
    """
    Render comprehensive strike intelligence panel
    """
    
    st.markdown("---")
    st.subheader(f"🔍 Strike Intelligence: ${strike:,.0f}")
    
    # Core Metrics
    with st.expander("📊 Core Metrics", expanded=True):
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            st.metric("Strike Price", f"${strike:,.0f}")
            st.metric("Distance from Spot", f"{compression_data['distance_spot_pct']:.2f}%")
        
        with col2:
            tier_names = {1: "Tier-1 (Immediate)", 2: "Tier-2 (Primary)", 
                         3: "Tier-3 (Secondary)", 4: "Outside Zones"}
            tier = confidence_data['breakdown']['proximity_tier']
            st.metric("Proximity Tier", tier_names.get(tier, "Unknown"))
            st.metric("Compression Score", f"{compression_data['score']:.3f}")
        
        with col3:
            st.metric("Confidence Score", f"{confidence_data['score']:.2f}/4.0")
            if max_pain:
                st.metric("Distance from Max Pain", f"${compression_data['distance_max_pain']:.0f}")
        
        with col4:
            st.metric("Symmetry", f"{compression_data['symmetry']:.2f}")
            st.metric("Intensity", f"{compression_data['intensity']:.2f}")
    
    # IV Metrics
    with st.expander("📈 IV Metrics", expanded=True):
        col1, col2, col3 = st.columns(3)
        
        with col1:
            call_iv = strike_data['call_mark_iv']
            st.metric("Call IV", f"{call_iv:.4f} ({call_iv*100:.2f}%)")
            
            put_iv = strike_data['put_mark_iv']
            st.metric("Put IV", f"{put_iv:.4f} ({put_iv*100:.2f}%)")
        
        with col2:
            iv_skew = call_iv - put_iv
            st.metric("IV Skew (Call - Put)", f"{iv_skew:.4f} ({iv_skew*100:.2f}%)")
            
            st.metric("Global IV Trend", iv_slope_data['trend'].upper())
        
        with col3:
            st.metric("IV Slope", f"{iv_slope_data['slope']:+.2f}% per cycle")
            st.metric("IV Contribution to Score", f"{confidence_data['breakdown']['iv_trend']:+.2f}")
    
    # OI Metrics
    with st.expander("📊 OI Metrics", expanded=True):
        col1, col2, col3 = st.columns(3)
        
        with col1:
            st.metric("Call OI", f"{strike_data['call_oi']:,.0f}")
            st.metric("Put OI", f"{strike_data['put_oi']:,.0f}")
        
        with col2:
            st.metric("ΔCall OI", f"{strike_data.get('delta_call_oi', 0):+,.0f}")
            st.metric("ΔPut OI", f"{strike_data.get('delta_put_oi', 0):+,.0f}")
        
        with col3:
            st.metric("OI Symmetry", f"{compression_data['symmetry']:.2f}")
            st.metric("OI Contribution to Score", f"{confidence_data['breakdown']['oi_trend']:+.2f}")
    
    # Writer Activity Analysis
    with st.expander("👥 Writer Activity Analysis", expanded=True):
        col1, col2, col3 = st.columns(3)
        
        with col1:
            call_act = writer_activity['call_activity']
            st.markdown(f"**Call Side:** {call_act['emoji']} {call_act['label']}")
            st.caption(call_act['description'])
            
            delta_call_premium = strike_data.get('delta_call_premium_pct', 0)
            st.metric("ΔCall Premium", f"{delta_call_premium:+.2f}%")
        
        with col2:
            put_act = writer_activity['put_activity']
            st.markdown(f"**Put Side:** {put_act['emoji']} {put_act['label']}")
            st.caption(put_act['description'])
            
            delta_put_premium = strike_data.get('delta_put_premium_pct', 0)
            st.metric("ΔPut Premium", f"{delta_put_premium:+.2f}%")
        
        with col3:
            net_bias = writer_activity['net_bias']
            st.markdown(f"**Net Writer Bias:** {net_bias['emoji']} {net_bias['label']}")
            st.caption(net_bias['description'])
            st.metric("Writer Contribution", f"{net_bias['confidence_adjustment']:+.2f}")
    
    # Context & Regime
    with st.expander("🌍 Market Context", expanded=True):
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown(f"**Market Regime:** {regime_data['emoji']} {regime_data['regime']}")
            st.caption(regime_data['description'])
            st.metric("Regime Boost", f"{regime_data['confidence_boost']:+.2f}")
        
        with col2:
            classification = classify_strike(strike, {strike: strike_data}, compression_data, spot_price)
            st.markdown(f"**Strike Classification:** {classification}")
            
            if max_pain:
                distance_from_max_pain = abs(strike - max_pain)
                st.metric("Max Pain Distance", f"${distance_from_max_pain:.0f}")
    
    # Score Breakdown
    with st.expander("🎯 Confidence Score Breakdown", expanded=True):
        breakdown = confidence_data['breakdown']
        
        col1, col2, col3 = st.columns(3)
        
        with col1:
            st.metric("Compression", f"{breakdown['compression']:.2f}")
            st.metric("IV Trend", f"{breakdown['iv_trend']:+.2f}")
        
        with col2:
            st.metric("OI Trend", f"{breakdown['oi_trend']:+.2f}")
            st.metric("Regime Boost", f"{breakdown['regime_boost']:+.2f}")
        
        with col3:
            st.metric("Proximity", f"{breakdown['proximity']:+.2f}")
            st.metric("Writer Activity", f"{breakdown['writer_activity']:+.2f}")
        
        st.markdown("---")
        col1, col2 = st.columns(2)
        with col1:
            st.metric("Raw Score", f"{breakdown['raw_score']:+.2f}")
        with col2:
            st.metric("Final Score", f"{breakdown['final_score']:.2f}/4.0")
    
    # Position Sizing Guidance
    sizing_guidance = get_position_sizing_guidance(confidence_data['score'], writer_activity['net_bias'])
    
    with st.expander("💰 Position Sizing Guidance", expanded=True):
        if sizing_guidance.get('safety_warning'):
            st.warning(f"⚠️ {sizing_guidance['description']}")
        else:
            st.info(sizing_guidance['description'])
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown(f"**Rating:** {sizing_guidance['rating']}")
            st.markdown(f"**Suggested Size:** {sizing_guidance['size']}")
        
        with col2:
            st.markdown(f"**Action:** {sizing_guidance['action']}")
            st.markdown(f"**Size %:** {sizing_guidance['size_pct']}%")

# ============================================================================
# UI RENDER FUNCTIONS
# ============================================================================

def render_config_tab():
    """Render configuration tab"""
    st.header("⚙️ System Configuration")
    
    config = st.session_state.config
    
    # Refresh Settings
    with st.expander("🔄 Refresh & Data Settings", expanded=True):
        col1, col2 = st.columns(2)
        
        with col1:
            config['refresh_interval'] = st.number_input(
                "Refresh Interval (seconds)",
                min_value=60,
                max_value=600,
                value=config['refresh_interval'],
                step=30,
                help="How often to refresh data (5 minutes = 300 seconds)"
            )
            
            config['spot_volatility_lookback'] = st.number_input(
                "Spot Volatility Lookback (cycles)",
                min_value=5,
                max_value=20,
                value=config['spot_volatility_lookback'],
                help="Number of cycles to calculate realized volatility"
            )
        
        with col2:
            config['iv_history_window'] = st.number_input(
                "IV History Window (cycles)",
                min_value=3,
                max_value=12,
                value=config['iv_history_window'],
                help="Number of cycles to track IV history"
            )
            
            config['oi_history_window'] = st.number_input(
                "OI History Window (cycles)",
                min_value=3,
                max_value=12,
                value=config['oi_history_window'],
                help="Number of cycles to track OI history"
            )
        
        config['analysis_range_pct'] = st.slider(
            "Analysis Range (% from spot)",
            min_value=1.0,
            max_value=5.0,
            value=config['analysis_range_pct'],
            step=0.5,
            help="Strike range to analyze around spot price"
        )
    
    # IV Rules
    with st.expander("📈 IV Rules", expanded=False):
        col1, col2 = st.columns(2)
        
        with col1:
            config['iv_slope_threshold'] = st.number_input(
                "IV Slope Threshold (%)",
                min_value=0.5,
                max_value=5.0,
                value=config['iv_slope_threshold'],
                step=0.5
            )
            
            config['flat_iv_tolerance'] = st.number_input(
                "Flat IV Tolerance (%)",
                min_value=0.5,
                max_value=5.0,
                value=config['flat_iv_tolerance'],
                step=0.5
            )
        
        with col2:
            config['allow_flat_iv'] = st.checkbox(
                "Allow Flat IV",
                value=config['allow_flat_iv']
            )
            
            config['block_iv_expansion'] = st.checkbox(
                "Block IV Expansion Trades",
                value=config['block_iv_expansion']
            )
    
    # OI Rules
    with st.expander("📊 OI Rules", expanded=False):
        col1, col2 = st.columns(2)
        
        with col1:
            config['min_delta_oi'] = st.number_input(
                "Minimum ΔOI",
                min_value=1,
                max_value=20,
                value=config['min_delta_oi']
            )
        
        with col2:
            config['oi_flat_tolerance'] = st.number_input(
                "OI Flat Tolerance (%)",
                min_value=0.5,
                max_value=5.0,
                value=config['oi_flat_tolerance'],
                step=0.5
            )
    
    # Straddle Scanner Rules
    with st.expander("🔎 Straddle Scanner Rules", expanded=False):
        config['enable_straddle_scanner'] = st.checkbox(
            "Enable Straddle Scanner",
            value=config['enable_straddle_scanner']
        )
        
        col1, col2 = st.columns(2)
        
        with col1:
            config['min_straddle_confidence'] = st.slider(
                "Minimum Straddle Confidence",
                min_value=1.0,
                max_value=4.0,
                value=config['min_straddle_confidence'],
                step=0.5
            )
        
        with col2:
            config['max_position_size_pct'] = st.slider(
                "Max Position Size (%)",
                min_value=10,
                max_value=100,
                value=config['max_position_size_pct'],
                step=10
            )
        
        config['block_high_realized_vol'] = st.checkbox(
            "Block High Realized Vol Trades",
            value=config['block_high_realized_vol']
        )
        
        config['block_hedging_panic'] = st.checkbox(
            "Block Hedging Panic Trades",
            value=config['block_hedging_panic']
        )
    
    # Decay Engine Rules
    with st.expander("🎯 Decay Engine Rules", expanded=False):
        col1, col2 = st.columns(2)
        
        with col1:
            config['compression_threshold'] = st.slider(
                "Compression Threshold",
                min_value=0.3,
                max_value=0.9,
                value=config['compression_threshold'],
                step=0.05
            )
            
            config['confidence_aggressive'] = st.number_input(
                "Aggressive Confidence Threshold",
                min_value=2.0,
                max_value=4.0,
                value=config['confidence_aggressive'],
                step=0.5
            )
        
        with col2:
            config['confidence_moderate'] = st.number_input(
                "Moderate Confidence Threshold",
                min_value=1.0,
                max_value=3.0,
                value=config['confidence_moderate'],
                step=0.5
            )
            
            config['max_strikes_display'] = st.number_input(
                "Max Strikes to Display",
                min_value=5,
                max_value=20,
                value=config['max_strikes_display']
            )
    
    # Proximity Settings
    with st.expander("📍 Proximity Settings", expanded=False):
        col1, col2 = st.columns(2)
        
        with col1:
            config['weekend_base_proximity'] = st.slider(
                "Weekend Base Proximity (%)",
                min_value=0.3,
                max_value=2.0,
                value=config['weekend_base_proximity'],
                step=0.1
            )
            
            config['weekday_base_proximity'] = st.slider(
                "Weekday Base Proximity (%)",
                min_value=0.5,
                max_value=3.0,
                value=config['weekday_base_proximity'],
                step=0.1
            )
        
        with col2:
            config['tier_1_multiplier'] = st.slider(
                "Tier-1 Multiplier",
                min_value=0.2,
                max_value=0.6,
                value=config['tier_1_multiplier'],
                step=0.05
            )
            
            config['tier_2_multiplier'] = st.slider(
                "Tier-2 Multiplier",
                min_value=0.5,
                max_value=0.9,
                value=config['tier_2_multiplier'],
                step=0.05
            )
    
    # Writer Activity Settings
    with st.expander("👥 Writer Activity Detection", expanded=False):
        col1, col2 = st.columns(2)
        
        with col1:
            config['writer_oi_threshold'] = st.number_input(
                "Writer OI Threshold",
                min_value=1,
                max_value=20,
                value=config['writer_oi_threshold'],
                help="Minimum ΔOI to detect writer activity"
            )
        
        with col2:
            config['premium_stability_threshold'] = st.number_input(
                "Premium Stability Threshold (%)",
                min_value=0.5,
                max_value=5.0,
                value=config['premium_stability_threshold'],
                step=0.5,
                help="% change to consider premium stable"
            )
    
    # Safety Settings
    with st.expander("🚨 Safety & Alerts", expanded=False):
        col1, col2 = st.columns(2)
        
        with col1:
            config['daily_max_trades'] = st.number_input(
                "Daily Max Trades",
                min_value=1,
                max_value=20,
                value=config['daily_max_trades']
            )
        
        with col2:
            config['force_no_trade_mode'] = st.checkbox(
                "Force No-Trade Mode",
                value=config['force_no_trade_mode'],
                help="Override all signals and block trading"
            )
    
    # Save button
    st.markdown("---")
    col1, col2, col3 = st.columns([1, 1, 1])
    
    with col2:
        if st.button("💾 Save Configuration", use_container_width=True):
            st.session_state.config = config
            save_config(config)

def render_market_pulse_tab(spot_price, atm_strike, atm_iv_data, realized_vol, proximity_config, regime_data):
    """Render market pulse tab"""
    st.header("📊 Market Pulse")
    
    # Spot Price & ATM Info
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.metric("BTC Spot Price", f"${spot_price:,.2f}")
    
    with col2:
        if atm_strike:
            st.metric("ATM Strike", f"${atm_strike:,.0f}")
    
    with col3:
        if atm_iv_data:
            st.metric("ATM Straddle IV", f"{atm_iv_data['straddle_iv']*100:.2f}%")
    
    with col4:
        if realized_vol:
            st.metric("Realized Vol (Ann.)", f"{realized_vol:.2f}%")
    
    st.markdown("---")
    
    # Market Regime
    st.subheader(f"{regime_data['emoji']} Market Regime: {regime_data['regime']}")
    st.info(regime_data['description'])
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.metric("Signal", regime_data['signal'])
    
    with col2:
        st.metric("Confidence Boost", f"{regime_data['confidence_boost']:+.2f}")
    
    st.markdown("---")
    
    # Proximity Zones
    st.subheader("🎯 Dynamic Proximity Zones")
    
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.metric("Day Type", proximity_config['day_type'])
        st.metric("Vol Regime", proximity_config['regime'])
    
    with col2:
        st.metric("Tier-1 Zone", f"±{proximity_config['tier_1']:.2f}%")
        tier_1_dollars = spot_price * proximity_config['tier_1'] / 100
        st.caption(f"${spot_price - tier_1_dollars:,.0f} to ${spot_price + tier_1_dollars:,.0f}")
    
    with col3:
        st.metric("Tier-2 Zone", f"±{proximity_config['tier_2']:.2f}%")
        tier_2_dollars = spot_price * proximity_config['tier_2'] / 100
        st.caption(f"${spot_price - tier_2_dollars:,.0f} to ${spot_price + tier_2_dollars:,.0f}")
    
    with col4:
        st.metric("Tier-3 Zone", f"±{proximity_config['tier_3']:.2f}%")
        tier_3_dollars = spot_price * proximity_config['tier_3'] / 100
        st.caption(f"${spot_price - tier_3_dollars:,.0f} to ${spot_price + tier_3_dollars:,.0f}")

def render_straddle_scanner_tab(spot_price, atm_strike, strikes_data, totals, iv_slope_data, oi_change_data, regime_data):
    """Render straddle scanner tab"""
    st.header("🔎 Short Straddle Scanner")
    
    config = st.session_state.config
    
    if not config['enable_straddle_scanner']:
        st.warning("⚠️ Straddle Scanner is disabled in configuration")
        return
    
    if not atm_strike or atm_strike not in strikes_data:
        st.error("❌ ATM strike data not available")
        return
    
    atm_data = strikes_data[atm_strike]
    
    # Calculate straddle premium
    call_mark = atm_data['call_mark_price']
    put_mark = atm_data['put_mark_price']
    straddle_premium = call_mark + put_mark
    
    # Calculate bid-ask quality
    call_spread, call_quality = calculate_bid_ask_spread(atm_data['call_bid'], atm_data['call_ask'])
    put_spread, put_quality = calculate_bid_ask_spread(atm_data['put_bid'], atm_data['put_ask'])
    
    bid_ask_quality = {
        'call': {'spread': call_spread, 'quality': call_quality},
        'put': {'spread': put_spread, 'quality': put_quality}
    }
    
    # Calculate straddle change
    delta_call_premium = atm_data.get('delta_call_premium_pct', 0)
    delta_put_premium = atm_data.get('delta_put_premium_pct', 0)
    straddle_change_pct = (delta_call_premium + delta_put_premium) / 2
    atm_data['straddle_change_pct'] = straddle_change_pct
    
    # Calculate confidence
    confidence_score, breakdown, verdict = calculate_straddle_confidence(
        atm_data,
        iv_slope_data,
        oi_change_data,
        regime_data,
        bid_ask_quality
    )
    
    # Analyze writer activity
    writer_activity = analyze_strike_writer_activity(atm_data)
    
    # Get position sizing
    sizing_guidance = get_position_sizing_guidance(confidence_score, writer_activity['net_bias'])
    
    # Display verdict
    st.markdown(f"## {verdict}")
    
    st.markdown("---")
    
    # Confidence Score
    col1, col2, col3 = st.columns(3)
    
    with col1:
        st.metric("Confidence Score", f"{confidence_score:.2f}/5.0")
    
    with col2:
        st.metric("Position Size", sizing_guidance['size'])
    
    with col3:
        st.metric("Action", sizing_guidance['action'])
    
    st.markdown("---")
    
    # ATM Straddle Details
    st.subheader(f"📍 ATM Straddle: ${atm_strike:,.0f}")
    
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.metric("Call Premium", f"${call_mark:.2f}")
        st.metric("Put Premium", f"${put_mark:.2f}")
    
    with col2:
        st.metric("Total Premium", f"${straddle_premium:.2f}")
        st.metric("Premium Change", f"{straddle_change_pct:+.2f}%")
    
    with col3:
        st.metric("Call Spread", f"${call_spread:.2f}")
        st.caption(call_quality)
        st.metric("Put Spread", f"${put_spread:.2f}")
        st.caption(put_quality)
    
    with col4:
        st.metric("ΔCall OI", f"{atm_data.get('delta_call_oi', 0):+,.0f}")
        st.metric("ΔPut OI", f"{atm_data.get('delta_put_oi', 0):+,.0f}")
    
    st.markdown("---")
    
    # Writer Activity
    st.subheader("👥 Writer Activity Analysis")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        call_act = writer_activity['call_activity']
        st.markdown(f"**Call Side:** {call_act['emoji']} {call_act['label']}")
        st.caption(call_act['description'])
    
    with col2:
        put_act = writer_activity['put_activity']
        st.markdown(f"**Put Side:** {put_act['emoji']} {put_act['label']}")
        st.caption(put_act['description'])
    
    with col3:
        net_bias = writer_activity['net_bias']
        st.markdown(f"**Net Bias:** {net_bias['emoji']} {net_bias['label']}")
        st.caption(net_bias['description'])
    
    st.markdown("---")
    
    # Score Breakdown
    st.subheader("🎯 Confidence Score Breakdown")
    
    col1, col2, col3, col4, col5 = st.columns(5)
    
    with col1:
        st.metric("IV Behavior", f"{breakdown['iv_behavior']:+.2f}")
    
    with col2:
        st.metric("OI Intent", f"{breakdown['oi_intent']:+.2f}")
    
    with col3:
        st.metric("Premium Stability", f"{breakdown['premium_stability']:+.2f}")
    
    with col4:
        st.metric("Regime Alignment", f"{breakdown['regime_alignment']:+.2f}")
    
    with col5:
        st.metric("Liquidity", f"{breakdown['liquidity']:+.2f}")
    
    # Store verdict in session state
    st.session_state.straddle_verdict = {
        'verdict': verdict,
        'confidence_score': confidence_score,
        'sizing_guidance': sizing_guidance,
        'breakdown': breakdown,
        'writer_activity': writer_activity
    }

def render_decay_engine_tab(spot_price, strikes_data, totals, max_pain, proximity_config, iv_slope_data, oi_change_data, regime_data):
    """Render the Decay Engine tab with writer activity"""
    st.header("🎯 Decay Engine v2.0 - Writer Activity Intelligence")
    
    config = st.session_state.config
    
    # Dynamic Proximity Panel
    st.subheader("🎯 Dynamic Proximity Zones")
    
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.metric("Base Proximity", f"±{proximity_config['base']:.2f}%")
    
    with col2:
        st.metric("Tier-1 (Immediate)", f"±{proximity_config['tier_1']:.2f}%")
    
    with col3:
        st.metric("Tier-2 (Primary)", f"±{proximity_config['tier_2']:.2f}%")
    
    with col4:
        st.metric("Tier-3 (Secondary)", f"±{proximity_config['tier_3']:.2f}%")
    
    # Dollar equivalents
    tier_1_dollars = spot_price * proximity_config['tier_1'] / 100
    tier_2_dollars = spot_price * proximity_config['tier_2'] / 100
    tier_3_dollars = spot_price * proximity_config['tier_3'] / 100
    
    st.info(f"💵 **Dollar Terms:** Tier-1: ${spot_price - tier_1_dollars:,.0f} to ${spot_price + tier_1_dollars:,.0f} | "
            f"Tier-2: ${spot_price - tier_2_dollars:,.0f} to ${spot_price + tier_2_dollars:,.0f} | "
            f"Tier-3: ${spot_price - tier_3_dollars:,.0f} to ${spot_price + tier_3_dollars:,.0f}")
    
    st.markdown("---")
    
    # Calculate compression scores and writer activity
    call_norm = normalize_oi(strikes_data, 'call')
    put_norm = normalize_oi(strikes_data, 'put')
    
    compression_scores = {}
    decay_confidence_scores = {}
    writer_activities = {}
    
    for strike in strikes_data.keys():
        comp_data = calculate_compression_score(
            strike, strikes_data, spot_price, max_pain, call_norm, put_norm
        )
        compression_scores[strike] = comp_data
        
        # NEW: Analyze writer activity
        writer_activity = analyze_strike_writer_activity(strikes_data[strike])
        writer_activities[strike] = writer_activity
        
        confidence_score, breakdown = calculate_decay_confidence_score(
            comp_data['score'],
            iv_slope_data,
            oi_change_data,
            regime_data,
            comp_data['distance_spot_pct'],
            proximity_config,
            writer_activity['net_bias']
        )
        
        decay_confidence_scores[strike] = {
            'score': confidence_score,
            'breakdown': breakdown
        }
    
    # Sort by confidence score
    sorted_by_confidence = sorted(
        decay_confidence_scores.items(),
        key=lambda x: x[1]['score'],
        reverse=True
    )
    
    # Ranked Strike Table with Writer Activity
    st.subheader(f"📊 Top {config['max_strikes_display']} Decay Opportunities")
    
    # Prepare data for table
    table_data = []
    
    for strike, confidence_data in sorted_by_confidence[:config['max_strikes_display']]:
        comp_data = compression_scores[strike]
        data = strikes_data[strike]
        classification = classify_strike(strike, strikes_data, comp_data, spot_price)
        writer_activity = writer_activities[strike]
        
        confidence_score = confidence_data['score']
        breakdown = confidence_data['breakdown']
        
        sizing_guidance = get_position_sizing_guidance(confidence_score, writer_activity['net_bias'])
        
        # Determine row color
        if confidence_score >= config['confidence_aggressive']:
            row_color = "🟢"
        elif confidence_score >= config['confidence_moderate']:
            row_color = "🟡"
        else:
            row_color = "⚪"
        
        tier_names = {1: "T1", 2: "T2", 3: "T3", 4: "T4"}
        tier_name = tier_names.get(breakdown['proximity_tier'], "T4")
        
        # Calculate IV skew
        iv_skew = data['call_mark_iv'] - data['put_mark_iv']
        
        table_data.append({
            'Color': row_color,
            'Strike': f"${strike:,.0f}",
            'Classification': classification,
            'Distance %': f"{comp_data['distance_spot_pct']:.2f}%",
            'Tier': tier_name,
            'Call Writer': f"{writer_activity['call_activity']['emoji']} {writer_activity['call_activity']['label']}",
            'Put Writer': f"{writer_activity['put_activity']['emoji']} {writer_activity['put_activity']['label']}",
            'Net Bias': f"{writer_activity['net_bias']['emoji']} {writer_activity['net_bias']['label']}",
            'IV Skew': f"{iv_skew*100:+.2f}%",
            'Compression': f"{comp_data['score']:.3f}",
            'Confidence': f"{confidence_score:.2f}",
            'Size %': sizing_guidance['size_pct'],
            'Action': sizing_guidance['action']
        })
    
    # Display table
    df = pd.DataFrame(table_data)
    st.dataframe(df, use_container_width=True, hide_index=True)
    
    # Store opportunities in session state
    st.session_state.decay_opportunities = sorted_by_confidence[:config['max_strikes_display']]
    
    st.markdown("---")
    
    # Strike Detail Selection
    st.subheader("🔍 Strike Detail Analysis")
    
    strike_options = [f"${strike:,.0f}" for strike, _ in sorted_by_confidence[:config['max_strikes_display']]]
    
    selected_strike_str = st.selectbox(
        "Select Strike for Detailed Analysis",
        options=strike_options,
        key="decay_strike_detail_select"
    )
    
    if selected_strike_str:
        # Extract strike value
        selected_strike = float(selected_strike_str.replace('$', '').replace(',', ''))
        
        # Render detailed panel
        render_strike_intelligence_panel(
            selected_strike,
            strikes_data[selected_strike],
            compression_scores[selected_strike],
            decay_confidence_scores[selected_strike],
            writer_activities[selected_strike],
            spot_price,
            max_pain,
            regime_data,
            iv_slope_data
        )

def render_journal_tab():
    """Render journal tab"""
    st.header("📒 Trading Journal")
    
    # Load journal
    df = load_journal()
    
    # Add new entry form
    with st.expander("➕ Add New Trade", expanded=False):
        with st.form("new_trade_form"):
            col1, col2 = st.columns(2)
            
            with col1:
                trade_date = st.date_input("Trade Date", value=datetime.now())
                trade_type = st.selectbox("Trade Type", ["Short Straddle", "Short Strangle", "Iron Condor", "Other"])
                strike = st.number_input("Strike Price", min_value=0.0, step=100.0)
            
            with col2:
                expiry = st.date_input("Expiry Date")
                entry_premium = st.number_input("Entry Premium", min_value=0.0, step=10.0)
                quantity = st.number_input("Quantity", min_value=1, step=1)
            
            notes = st.text_area("Notes")
            
            submitted = st.form_submit_button("Add Trade")
            
            if submitted:
                entry = {
                    'trade_date': trade_date.strftime('%Y-%m-%d'),
                    'trade_type': trade_type,
                    'strike': strike,
                    'expiry': expiry.strftime('%Y-%m-%d'),
                    'entry_premium': entry_premium,
                    'quantity': quantity,
                    'notes': notes,
                    'status': 'Open'
                }
                add_journal_entry(entry)
                st.rerun()
    
    # Display journal
    if not df.empty:
        st.subheader("📋 Trade History")
        st.dataframe(df, use_container_width=True, hide_index=True)
        
        # Summary stats
        st.subheader("📊 Summary Statistics")
        
        col1, col2, col3 = st.columns(3)
        
        with col1:
            st.metric("Total Trades", len(df))
        
        with col2:
            open_trades = len(df[df['status'] == 'Open']) if 'status' in df.columns else 0
            st.metric("Open Trades", open_trades)
        
        with col3:
            if 'entry_premium' in df.columns:
                total_premium = df['entry_premium'].sum()
                st.metric("Total Premium Collected", f"${total_premium:,.2f}")
    else:
        st.info("No trades recorded yet. Add your first trade above!")

def render_review_tab():
    """Render review tab"""
    st.header("📈 Performance Review")
    
    df = load_journal()
    
    if df.empty:
        st.info("No trade data available for review. Start logging trades in the Journal tab!")
        return
    
    # Date range filter
    col1, col2 = st.columns(2)
    
    with col1:
        start_date = st.date_input("Start Date", value=datetime.now() - timedelta(days=30))
    
    with col2:
        end_date = st.date_input("End Date", value=datetime.now())
    
    # Filter data
    if 'trade_date' in df.columns:
        df['trade_date'] = pd.to_datetime(df['trade_date'])
        filtered_df = df[(df['trade_date'] >= pd.Timestamp(start_date)) & (df['trade_date'] <= pd.Timestamp(end_date))]
        
        if not filtered_df.empty:
            # Summary metrics
            col1, col2, col3, col4 = st.columns(4)
            
            with col1:
                st.metric("Trades in Period", len(filtered_df))
            
            with col2:
                if 'entry_premium' in filtered_df.columns:
                    total_premium = filtered_df['entry_premium'].sum()
                    st.metric("Total Premium", f"${total_premium:,.2f}")
            
            with col3:
                if 'trade_type' in filtered_df.columns:
                    most_common = filtered_df['trade_type'].mode()[0] if not filtered_df['trade_type'].mode().empty else "N/A"
                    st.metric("Most Common Strategy", most_common)
            
            with col4:
                if 'status' in filtered_df.columns:
                    win_rate = (len(filtered_df[filtered_df['status'] == 'Closed']) / len(filtered_df) * 100) if len(filtered_df) > 0 else 0
                    st.metric("Completion Rate", f"{win_rate:.1f}%")
            
            st.markdown("---")
            
            # Trade distribution
            if 'trade_type' in filtered_df.columns:
                st.subheader("📊 Trade Distribution")
                trade_counts = filtered_df['trade_type'].value_counts()
                st.bar_chart(trade_counts)
            
            # Detailed table
            st.subheader("📋 Detailed Trades")
            st.dataframe(filtered_df, use_container_width=True, hide_index=True)
        else:
            st.warning("No trades found in the selected date range.")
    else:
        st.error("Trade date column not found in journal data.")

# ============================================================================
# MAIN APPLICATION
# ============================================================================

def main():
    """Main application entry point"""
    
    # Initialize session state
    init_session_state()
    
    # Auto-refresh
    config = st.session_state.config
    refresh_interval = config['refresh_interval'] * 1000  # Convert to milliseconds
    st_autorefresh(interval=refresh_interval, key="data_refresh")
    
    # Sidebar
    with st.sidebar:
        st.title("🎯 BTC Short Straddle Intelligence v2.0")
        st.markdown("---")
        
        # Expiry selection
        st.subheader("📅 Expiry Selection")
        available_expiries = get_available_expiries()
        
        if available_expiries:
            if st.session_state.selected_expiry is None:
                st.session_state.selected_expiry = available_expiries[0]
            
            selected_expiry = st.selectbox(
                "Select Expiry",
                options=available_expiries,
                index=available_expiries.index(st.session_state.selected_expiry) if st.session_state.selected_expiry in available_expiries else 0,
                key="sidebar_expiry_select"
            )
            
            st.session_state.selected_expiry = selected_expiry
            
            # Show days to expiry
            try:
                expiry_dt = datetime.strptime(selected_expiry, '%d-%m-%Y')
                days_to_expiry = (expiry_dt - datetime.now()).days
                st.info(f"⏰ {days_to_expiry} days to expiry")
            except:
                pass
        else:
            st.error("❌ No expiries available")
            return
        
        st.markdown("---")
        
        # System status
        st.subheader("🔄 System Status")
        
        if st.session_state.last_refresh:
            last_refresh_str = st.session_state.last_refresh.strftime('%H:%M:%S')
            st.success(f"✅ Last refresh: {last_refresh_str}")
        else:
            st.info("⏳ Initializing...")
        
        # Data collection status
        iv_progress = len(st.session_state.iv_history) / config['iv_history_window']
        oi_progress = len(st.session_state.oi_history) / config['oi_history_window']
        spot_progress = len(st.session_state.spot_price_history) / config['spot_volatility_lookback']
        
        st.markdown(f"**IV History:** {len(st.session_state.iv_history)}/{config['iv_history_window']}")
        st.progress(iv_progress)
        
        st.markdown(f"**OI History:** {len(st.session_state.oi_history)}/{config['oi_history_window']}")
        st.progress(oi_progress)
        
        st.markdown(f"**Spot History:** {len(st.session_state.spot_price_history)}/{config['spot_volatility_lookback']}")
        st.progress(spot_progress)
        
        st.markdown("---")
        
        # Force No-Trade Mode
        if config['force_no_trade_mode']:
            st.error("🔴 FORCE NO-TRADE MODE ACTIVE")
        
        # Trades today counter
        st.markdown(f"**Trades Today:** {st.session_state.trades_today}/{config['daily_max_trades']}")
        
        st.markdown("---")
        
        # Manual refresh button
        if st.button("🔄 Refresh Now", use_container_width=True, key="sidebar_refresh_button"):
            st.cache_data.clear()
            st.rerun()
    
    # Main content
    st.title("📊 BTC Short Straddle Intelligence System v2.0")
    st.markdown(f"**Last Update:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # Fetch data
    with st.spinner("Fetching market data..."):
        spot_price = get_spot_price()
        
        if not spot_price:
            st.error("❌ Failed to fetch spot price")
            return
        
        # Store spot price in history
        st.session_state.spot_price_history.append(spot_price)
        
        perp_oi = get_perpetual_oi()
        
        strikes_data, totals = fetch_options_chain(
            st.session_state.selected_expiry,
            spot_price,
            config['analysis_range_pct']
        )
        
        if not strikes_data:
            st.error("❌ Failed to fetch options chain")
            return
        
        # Store OI in history
        st.session_state.oi_history.append(totals['total_oi'])
        
        # Calculate ATM strike and IV
        atm_strike = find_atm_strike(spot_price, strikes_data)
        atm_iv_data = calculate_atm_straddle_iv(strikes_data, atm_strike)
        
        # Store IV in history
        if atm_iv_data:
            st.session_state.iv_history.append({
                'timestamp': datetime.now().timestamp(),
                'straddle_iv': atm_iv_data['straddle_iv'],
                'call_iv': atm_iv_data['call_iv'],
                'put_iv': atm_iv_data['put_iv']
            })
        
        # Calculate realized volatility
        realized_vol = calculate_realized_volatility()
        
        # Get dynamic proximity
        atm_iv = atm_iv_data['straddle_iv'] if atm_iv_data else None
        proximity_config = get_dynamic_proximity(atm_iv, realized_vol)
        
        # Calculate IV slope and OI change
        iv_slope_data = calculate_iv_slope()
        oi_change_data = calculate_oi_change()
        
        # Classify market regime
        regime_data = classify_market_regime(iv_slope_data, oi_change_data)
        
        # Calculate max pain
        max_pain = calculate_max_pain(strikes_data)
        
        # Update last refresh
        st.session_state.last_refresh = datetime.now()
    
    # Tabs
    tabs = st.tabs([
        "⚙️ CONFIG",
        "📊 MARKET PULSE",
        "🔎 STRADDLE SCANNER",
        "🎯 DECAY ENGINE",
        "📒 JOURNAL",
        "📈 REVIEW"
    ])
    
    with tabs[0]:
        render_config_tab()
    
    with tabs[1]:
        render_market_pulse_tab(
            spot_price,
            atm_strike,
            atm_iv_data,
            realized_vol,
            proximity_config,
            regime_data
        )
    
    with tabs[2]:
        render_straddle_scanner_tab(
            spot_price,
            atm_strike,
            strikes_data,
            totals,
            iv_slope_data,
            oi_change_data,
            regime_data
        )
    
    with tabs[3]:
        render_decay_engine_tab(
            spot_price,
            strikes_data,
            totals,
            max_pain,
            proximity_config,
            iv_slope_data,
            oi_change_data,
            regime_data
        )
    
    with tabs[4]:
        render_journal_tab()
    
    with tabs[5]:
        render_review_tab()

# ============================================================================
# ENTRY POINT
# ============================================================================

if __name__ == "__main__":
    main()
