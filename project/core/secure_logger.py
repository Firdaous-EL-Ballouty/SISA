# core/secure_logger.py
"""
Secure logging with audit trail
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from datetime import datetime


class SecureLogger:
    """
    Secure logger with audit trail for security events
    """

    def __init__(self, log_dir: Path, app_name: str = "attendance"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(exist_ok=True)

        # Security audit log
        self.security_logger = self._setup_logger(
            name=f"{app_name}_security",
            filename=self.log_dir / "security_audit.log",
            level=logging.INFO
        )

        # Application log
        self.app_logger = self._setup_logger(
            name=f"{app_name}_app",
            filename=self.log_dir / "application.log",
            level=logging.INFO
        )

        # Error log
        self.error_logger = self._setup_logger(
            name=f"{app_name}_error",
            filename=self.log_dir / "errors.log",
            level=logging.ERROR
        )

    def _setup_logger(self, name: str, filename: Path, level: int) -> logging.Logger:
        """Setup rotating file logger"""
        logger = logging.getLogger(name)
        logger.setLevel(level)

        # Rotating file handler (max 10MB, keep 5 backups)
        handler = RotatingFileHandler(
            filename,
            maxBytes=10 * 1024 * 1024,  # 10MB
            backupCount=5,
            encoding='utf-8'
        )

        # Format with timestamp, level, and message
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        handler.setFormatter(formatter)

        logger.addHandler(handler)

        return logger

    def log_security_event(self, event_type: str, details: dict):
        """Log security-related events"""
        message = f"[{event_type}] " + " | ".join(
            f"{k}={v}" for k, v in details.items()
        )
        self.security_logger.info(message)

    def log_validation(self, anomaly_id: int, validator: str, action: str):
        """Log anomaly validation"""
        self.log_security_event("VALIDATION", {
            "anomaly_id": anomaly_id,
            "validator": validator,
            "action": action,
            "timestamp": datetime.now().isoformat()
        })

    def log_unknown_face(self, session_id: str, action: str, details: str = ""):
        """Log unknown face processing"""
        self.log_security_event("UNKNOWN_FACE", {
            "session_id": session_id,
            "action": action,
            "details": details
        })

    def log_student_added(self, student_name: str, source: str):
        """Log new student addition"""
        self.log_security_event("STUDENT_ADDED", {
            "student_name": student_name,
            "source": source
        })

    def log_database_operation(self, operation: str, table: str, record_count: int = 1):
        """Log database operations"""
        self.app_logger.info(f"DB: {operation} on {table} ({record_count} records)")

    def log_error(self, error_type: str, details: str, exception: Exception = None):
        """Log errors"""
        message = f"[{error_type}] {details}"
        if exception:
            message += f" | Exception: {str(exception)}"
        self.error_logger.error(message)

    def log_info(self, event_type: str, details: str):
        """Log informational events"""
        message = f"[{event_type}] {details}"
        self.app_logger.info(message)

    def log_session_start(self, session_id: str, session_type: str):
        """Log session start"""
        self.app_logger.info(f"Session started: {session_id} (Type: {session_type})")

    def log_session_end(self, session_id: str, total_students: int, present: int):
        """Log session end"""
        self.app_logger.info(
            f"Session ended: {session_id} | "
            f"Total: {total_students} | Present: {present}"
        )