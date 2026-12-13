import re

from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import Runnable, RunnableConfig

from app.rag.generation.prompt import ANSWER_PROMPT


NO_CONTEXT_ANSWER = (
    "I couldn't find this in the company documents you have access to."
)

# Tags that wrap untrusted text in the prompt. Removed from documents
# and questions so they cannot close a section early.
_DATA_TAG = re.compile(r"</?\s*(documents|question)\s*>", re.IGNORECASE)


def _strip_tags(value: str) -> str:
    return _DATA_TAG.sub("", value)


class AnswerGenerator:

    def __init__(self, llm: Runnable):
        self.llm = llm

        self.chain = (
            ANSWER_PROMPT
            | self.llm
            | StrOutputParser()
        )

    def _inputs(self, question: str, context: str) -> dict:
        return {
            "question": _strip_tags(question),
            "context": _strip_tags(context),
        }

    def generate(self, question: str, context: str) -> str:
        if not context.strip():
            return NO_CONTEXT_ANSWER

        return self.chain.invoke(self._inputs(question, context)).strip()

    async def agenerate(
        self,
        question: str,
        context: str,
        config: RunnableConfig | None = None,
    ) -> str:
        """config: the caller's run config, so a chat stream receives the
        answer word by word (passed explicitly: Python 3.10 async code
        does not inherit it)."""

        if not context.strip():
            return NO_CONTEXT_ANSWER

        answer = await self.chain.ainvoke(
            self._inputs(question, context),
            config=config,
        )
        return answer.strip()
