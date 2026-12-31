import re


def stage(name, model="Local", i=0, o=0, cost=0):
    return {"name": name, "model": model, "input": i, "output": o, "cost": cost}


def model_text(value):
    """Omit obvious contact details and credential-bearing links from model context."""
    value = re.sub(
        r"(?i)https?://\S+|\S+@\S+|AIza[\w-]{20,}|sk-[\w-]{16,}", "[redacted]", value
    )
    return re.sub(r"(?<!\w)\+?\d(?:[\s().-]?\d){9,14}(?!\w)", "[redacted]", value)
