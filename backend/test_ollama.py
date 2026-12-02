from app.core.config import settings
from app.llm.factory import _build_ollama

llm = _build_ollama(settings.SALES_FALLBACK_MODEL)
response = llm.invoke("Reply with exactly: Ollama is working.")

print(response.content)