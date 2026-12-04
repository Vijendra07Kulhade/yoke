"""Offline retrieval/context/citation exercise with synthetic Markdown notes."""

import json
from pathlib import Path

from yoke.context.builder import ContextBuilder
from yoke.core.contracts import ModelRequest, ModelResponse
from yoke.knowledge import MarkdownKnowledgeStore
from yoke.providers.fake import FakeProvider
from yoke.runtime.runner import TurnRunner


def main() -> int:
    question = "Explain Ollama provider architecture, tool policies, and session persistence."
    store = MarkdownKnowledgeStore(Path(__file__).parent / "knowledge_vault")
    request = ModelRequest.from_prompt(question)
    builder = ContextBuilder(knowledge_store=store).for_turn(request)
    print("Question: " + question)
    for hit in builder.knowledge:
        print("Retrieved: " + json.dumps(hit.to_dict()))
    # Scripted generation verifies the plumbing, not live model citation quality.
    answer = (
        "Ollama normalizes model responses; the shared runner dispatches tools "
        "[Ollama provider architecture.md]. Tool policy enforces the workspace "
        "boundary [Tool policies.md]. Completed turns are saved in private local "
        "JSON files [Session persistence.md]."
    )
    provider = FakeProvider([ModelResponse(answer, "scripted", "fake")])
    result = TurnRunner(provider, context_builder=builder).run(request)
    expected = {"Ollama provider architecture.md", "Tool policies.md", "Session persistence.md"}
    if {hit.path for hit in builder.knowledge} != expected or result.exit_status != 0:
        raise RuntimeError("Knowledge exercise did not retrieve the expected evidence.")
    for hit in builder.knowledge:
        if (
            hit.path not in answer
            or json.dumps(hit.excerpt, ensure_ascii=False)
            not in provider.requests[0].messages[-1].content
        ):
            raise RuntimeError("Knowledge evidence or citation was missing.")
    print("Scripted answer: " + answer)
    print("No live model was called. Check relevance and citation correctness with your model.")
    return result.exit_status


if __name__ == "__main__":
    raise SystemExit(main())
