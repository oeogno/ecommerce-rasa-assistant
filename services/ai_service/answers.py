"""Fallback answer construction when the LLM is unavailable."""

from __future__ import annotations

from services.graphrag.retriever import GraphRAGResult


def fallback_answer(result: GraphRAGResult, max_chars: int = 1800) -> str:
    """Turn retrieved graph facts and chunks into a readable extractive answer."""

    sections: list[str] = []
    facts_section = result.context.split("### 知识库片段", 1)[0].strip()
    if facts_section:
        sections.append(facts_section)

    if result.chunks:
        lines = ["### 知识库原文"]
        for index, chunk in enumerate(result.chunks[:2], start=1):
            text = chunk.text.strip()
            if len(text) > 600:
                text = text[:600].rstrip() + "…"
            lines.append(f"[{index}] {chunk.title} / {chunk.heading}\n{text}")
        sections.append("\n\n".join(lines))

    if not sections:
        return "抱歉，我暂时没有检索到相关的政策或订单信息。请换一种说法，或联系人工客服进一步确认。"

    body = "\n\n".join(sections)
    if len(body) > max_chars:
        body = body[:max_chars].rstrip() + "…"
    return "我暂时无法生成总结，先为你整理知识库中的相关信息：\n\n" + body
