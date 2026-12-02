from unittest.mock import patch

from langchain_core.runnables import RunnableLambda

from app.llm import factory


def simulate_gemini_timeout(_input):
    raise TimeoutError("Simulated Gemini timeout")


def simulate_ollama_response(_input):
    return "Ollama fallback was used."


with (
    patch.object(
        factory,
        "_build_gemini",
        return_value=RunnableLambda(simulate_gemini_timeout),
    ),
    patch.object(
        factory,
        "_build_ollama",
        return_value=RunnableLambda(simulate_ollama_response),
    ),
):
    llm = factory.get_llm("sales")
    result = llm.invoke("Test the fallback")

    print(result)