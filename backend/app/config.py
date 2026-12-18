import os
from dotenv import load_dotenv

load_dotenv()

# OpenAI (Whisper only)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

# Claude (LLM feedback)
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-haiku-5-5")
