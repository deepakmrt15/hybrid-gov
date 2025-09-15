#common.config.looging_config.py
import logging
import logging.handlers
import os

def setup_logger(name: str = "glossary_sync_service", level=logging.DEBUG) -> logging.Logger:
    """
    Sets up a rotating file logger with optional console logging.
    Args:
        name (str): Name of the logger.
        level (int): Logging level (default: DEBUG).
    Returns:
        logging.Logger: Configured logger instance.
    """
    # Determine log directory relative to util folder
    log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "log")
    os.makedirs(log_dir, exist_ok=True)

    log_file = os.path.join(log_dir, "gov-services.log")

    logger = logging.getLogger(name)
    logger.setLevel(level)

    # Remove existing handlers to prevent duplicate logs
    if logger.hasHandlers():
        logger.handlers.clear()

    # File handler with rotation at midnight and 30-day backup
    file_handler = logging.handlers.TimedRotatingFileHandler(
        log_file,
        when="midnight",
        interval=1,
        backupCount=30,
        encoding="utf-8"
    )
    file_formatter = logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s")
    file_handler.setFormatter(file_formatter)
    logger.addHandler(file_handler)

    # Console handler (optional)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(file_formatter)
    logger.addHandler(console_handler)

    # logger.debug(f"Logger initialized. Logging to: {log_file}")

    return logger

# Initialize a module-level logger for convenience
logger = setup_logger()
