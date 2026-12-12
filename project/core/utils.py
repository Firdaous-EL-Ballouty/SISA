# core/utils.py
"""
Utility functions
"""
import os
from pathlib import Path
from datetime import datetime


def ensure_directory(path: Path):
    """Create directory if it doesn't exist"""
    path.mkdir(parents=True, exist_ok=True)


def log_message(message: str, log_file: Path):
    """
    Append message to log file with timestamp
    
    Args:
        message: Message to log
        log_file: Path to log file
    """
    # Ensure log directory exists
    ensure_directory(log_file.parent)
    
    # Format message with timestamp
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    formatted_message = f"[{timestamp}] {message}\n"
    
    # Append to log file
    try:
        with open(log_file, 'a', encoding='utf-8') as f:
            f.write(formatted_message)
    except Exception as e:
        print(f"⚠️ Error writing to log file {log_file}: {e}")


def format_time(dt: datetime) -> str:
    """Format datetime as HH:MM:SS"""
    if dt is None:
        return ""
    return dt.strftime("%H:%M:%S")


def format_date(dt: datetime) -> str:
    """Format datetime as YYYY-MM-DD"""
    if dt is None:
        return ""
    return dt.strftime("%Y-%m-%d")


def safe_float(value, default: float = 0.0) -> float:
    """Safely convert value to float"""
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def safe_int(value, default: int = 0) -> int:
    """Safely convert value to integer"""
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


def truncate_string(text: str, max_length: int = 50) -> str:
    """Truncate string to maximum length"""
    if text is None:
        return ""
    if len(text) <= max_length:
        return text
    return text[:max_length-3] + "..."


def get_file_size_mb(file_path: Path) -> float:
    """Get file size in megabytes"""
    try:
        if not file_path.exists():
            return 0.0
        size_bytes = file_path.stat().st_size
        return size_bytes / (1024 * 1024)
    except Exception:
        return 0.0


def clean_filename(filename: str) -> str:
    """Remove invalid characters from filename"""
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        filename = filename.replace(char, '_')
    return filename
