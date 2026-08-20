from decimal import Decimal
from datetime import datetime, timedelta
from django.utils import timezone


def format_large_number(value):
    """
    Format large numbers (VND) for display
    Example: 1000000000 -> "1B VND"
    """
    if not value:
        return "N/A"
    
    value = float(value)
    
    if value >= 1_000_000_000_000:  # Trillion
        return f"{value / 1_000_000_000_000:.2f}T VND"
    elif value >= 1_000_000_000:  # Billion
        return f"{value / 1_000_000_000:.2f}B VND"
    elif value >= 1_000_000:  # Million
        return f"{value / 1_000_000:.2f}M VND"
    else:
        return f"{value:,.0f} VND"


def calculate_percentage_change(old_value, new_value):
    """
    Calculate percentage change between two values
    """
    if not old_value or old_value == 0:
        return None
    
    return ((new_value - old_value) / old_value) * 100


def get_date_range(days=30):
    """
    Get date range for queries
    Returns (from_date, to_date)
    """
    to_date = timezone.now().date()
    from_date = to_date - timedelta(days=days)
    
    return from_date, to_date


def validate_ticker(ticker):
    """
    Validate Vietnamese stock ticker format
    """
    if not ticker:
        return False
    
    ticker = ticker.upper()
    
    # VN tickers: 3-5 characters, alphanumeric
    if len(ticker) < 3 or len(ticker) > 5:
        return False
    
    if not ticker.isalnum():
        return False
    
    return True
