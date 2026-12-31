"""Environment settings used across the API, providers and command-line tools."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def load_settings():
    load_dotenv(ROOT / ".env")


def development():
    return os.getenv("ALUMNX_ENV", "development").lower() != "production"


def use_openai():
    return os.getenv("RAG_PROVIDER", "gemini").lower() == "openai"
