# security/validators.py
"""
Input validation and sanitization for local application
"""
import re
from pathlib import Path
from typing import Optional


class ValidationError(Exception):
    """Custom exception for validation errors"""
    pass


def sanitize_student_name(name: str) -> str:
    """
    Sanitize student name to prevent path traversal attacks

    Args:
        name: Raw student name input

    Returns:
        Sanitized student name

    Raises:
        ValidationError: If name contains invalid characters
    """
    name = name.strip()

    # Check if empty
    if not name:
        raise ValidationError("Student name cannot be empty")

    # Only allow: letters, numbers, underscore, hyphen, space
    if not re.match(r'^[a-zA-Z0-9_\- ]+$', name):
        raise ValidationError(
            "Student name can only contain letters, numbers, spaces, "
            "underscores, and hyphens"
        )

    # Check for path traversal attempts
    if '..' in name or '/' in name or '\\' in name:
        raise ValidationError("Invalid characters detected in student name")

    # Limit length
    if len(name) > 50:
        raise ValidationError("Student name too long (maximum 50 characters)")

    # Replace spaces with underscores for filesystem safety
    name = name.replace(' ', '_')

    return name


def sanitize_filename(filename: str) -> str:
    """
    Sanitize filename to prevent path traversal

    Args:
        filename: Raw filename input

    Returns:
        Sanitized filename

    Raises:
        ValidationError: If filename contains invalid characters
    """
    filename = filename.strip()

    if not filename:
        raise ValidationError("Filename cannot be empty")

    # Remove path separators
    filename = filename.replace('/', '_').replace('\\', '_')

    # Remove parent directory references
    filename = filename.replace('..', '_')

    # Only allow safe characters
    if not re.match(r'^[a-zA-Z0-9_\-. ]+$', filename):
        raise ValidationError(
            "Filename can only contain letters, numbers, spaces, "
            "underscores, hyphens, and dots"
        )

    # Limit length
    if len(filename) > 255:  # Filesystem limit
        raise ValidationError("Filename too long (maximum 255 characters)")

    return filename


def validate_file_path(path: Path, allowed_base: Path) -> Path:
    """
    Validate that a file path is within allowed directory

    Args:
        path: Path to validate
        allowed_base: Base directory that path must be within

    Returns:
        Resolved path

    Raises:
        ValidationError: If path escapes allowed directory
    """
    try:
        # Resolve to absolute path
        resolved_path = path.resolve()
        resolved_base = allowed_base.resolve()

        # Check if path is within allowed base
        if not str(resolved_path).startswith(str(resolved_base)):
            raise ValidationError(
                f"Path '{path}' is outside allowed directory '{allowed_base}'"
            )

        return resolved_path

    except (OSError, RuntimeError) as e:
        raise ValidationError(f"Invalid path: {e}")


def validate_positive_integer(value: str, field_name: str = "value") -> int:
    """
    Validate and convert positive integer input

    Args:
        value: String input to validate
        field_name: Name of field for error messages

    Returns:
        Validated integer

    Raises:
        ValidationError: If value is not a valid positive integer
    """
    try:
        int_value = int(value)
    except ValueError:
        raise ValidationError(f"{field_name} must be a number")

    if int_value <= 0:
        raise ValidationError(f"{field_name} must be positive")

    if int_value > 2147483647:  # Max SQLite integer
        raise ValidationError(f"{field_name} is too large")

    return int_value


def validate_text_input(
    text: str,
    field_name: str = "input",
    max_length: int = 500,
    min_length: int = 0,
    allow_empty: bool = False
) -> str:
    """
    Validate text input with length limits

    Args:
        text: Text to validate
        field_name: Name of field for error messages
        max_length: Maximum allowed length
        min_length: Minimum allowed length
        allow_empty: Whether empty string is allowed

    Returns:
        Validated text

    Raises:
        ValidationError: If text fails validation
    """
    text = text.strip()

    if not text and not allow_empty:
        raise ValidationError(f"{field_name} cannot be empty")

    if len(text) < min_length:
        raise ValidationError(
            f"{field_name} must be at least {min_length} characters"
        )

    if len(text) > max_length:
        raise ValidationError(
            f"{field_name} must be at most {max_length} characters"
        )

    # Remove null bytes (can cause issues)
    text = text.replace('\x00', '')

    return text


def validate_session_choice(choice: str) -> str:
    """
    Validate session type choice (Cours or Examen)

    Args:
        choice: User input choice

    Returns:
        "Cours" or "Examen"

    Raises:
        ValidationError: If choice is invalid
    """
    choice = choice.strip()

    if choice not in ['1', '2']:
        raise ValidationError("Choice must be 1 or 2")

    return "Cours" if choice == "1" else "Examen"


def validate_validation_status(choice: str) -> str:
    """
    Validate anomaly validation status choice

    Args:
        choice: User input choice (1-4)

    Returns:
        Status string

    Raises:
        ValidationError: If choice is invalid
    """
    status_map = {
        '1': "Validé",
        '2': "Rejeté",
        '3': "Corrigé",
        '4': "En attente"
    }
    
    if choice not in status_map:
        raise ValidationError("Choice must be between 1 and 4")
    
    return status_map[choice]


def validate_image_path(image_path: str, allowed_extensions: list = None) -> Path:
    """
    Validate image file path
    
    Args:
        image_path: Path to image file
        allowed_extensions: List of allowed extensions (default: jpg, jpeg, png)
        
    Returns:
        Validated Path object
        
    Raises:
        ValidationError: If path or extension is invalid
    """
    if allowed_extensions is None:
        allowed_extensions = ['.jpg', '.jpeg', '.png', '.gif', '.webp']
    
    try:
        path = Path(image_path)
        
        # Check extension
        if path.suffix.lower() not in allowed_extensions:
            raise ValidationError(
                f"Invalid image extension. Allowed: {', '.join(allowed_extensions)}"
            )
        
        # Check if file exists
        if not path.exists():
            raise ValidationError(f"Image file not found: {image_path}")
        
        # Check if it's actually a file
        if not path.is_file():
            raise ValidationError(f"Path is not a file: {image_path}")
        
        return path
        
    except Exception as e:
        raise ValidationError(f"Invalid image path: {e}")


def validate_file_size(file_path: Path, max_size_mb: int = 10) -> bool:
    """
    Validate file size doesn't exceed limit
    
    Args:
        file_path: Path to file
        max_size_mb: Maximum allowed size in megabytes
        
    Returns:
        True if valid
        
    Raises:
        ValidationError: If file is too large
    """
    if not file_path.exists():
        raise ValidationError(f"File not found: {file_path}")
    
    file_size_bytes = file_path.stat().st_size
    file_size_mb = file_size_bytes / (1024 * 1024)
    
    if file_size_mb > max_size_mb:
        raise ValidationError(
            f"File too large: {file_size_mb:.2f}MB (max {max_size_mb}MB)"
        )
    
    return True