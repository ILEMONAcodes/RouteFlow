import re

# Nigerian mobile numbers: 10-digit national number starting 70x/71x/80x/81x/90x/91x.
_NATIONAL = r"[789][01]\d{8}"
_PATTERNS = (
    re.compile(rf"^\+234({_NATIONAL})$"),
    re.compile(rf"^234({_NATIONAL})$"),
    re.compile(rf"^0({_NATIONAL})$"),
)

INVALID_PHONE_MESSAGE = "Enter a valid Nigerian phone number, for example 0803 555 0142."


def normalize_phone(phone: str) -> str:
    """Return +234XXXXXXXXXX, accepting +234..., 234..., and 0803... formats."""
    cleaned = re.sub(r"[\s\-()]", "", phone.strip())
    for pattern in _PATTERNS:
        match = pattern.match(cleaned)
        if match:
            return f"+234{match.group(1)}"
    raise ValueError(INVALID_PHONE_MESSAGE)
