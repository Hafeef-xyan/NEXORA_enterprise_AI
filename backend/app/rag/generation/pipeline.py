from langchain_core.runnables import RunnableConfig

from app.rag.generation.answer_generator import AnswerGenerator
from app.rag.generation.context_formatter import format_context


class GenerationPipeline:

    def __init__(self, answer_generator: AnswerGenerator):
        self.answer_generator = answer_generator

    def run(self, question: str, documents: list) -> str:
        return self.answer_generator.generate(
            question=question,
            context=format_context(documents),
        )

    async def arun(
        self,
        question: str,
        documents: list,
        config: RunnableConfig | None = None,
    ) -> str:
        return await self.answer_generator.agenerate(
            question=question,
            context=format_context(documents),
            config=config,
        )
