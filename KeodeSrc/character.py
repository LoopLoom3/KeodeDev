from pathlib import Path

def load_corpus(corpus_path="KeodeDev/KeodeSrc/character_corpus.md"):
    p = Path(corpus_path)
    if p.exists():
        try:
            with open(p, "r", encoding="utf-8") as f:
                return f.read().strip()
        except Exception:
            return ""
    return ""

def build_prompt(base_system_prompt, mood="neutral", energy=80, trust=50, intimacy=0, extra_context=""):
    corpus = load_corpus()
    prompt = (
        f"{base_system_prompt}\n\n"
        f"[ТЕКУЩЕЕ СОСТОЯНИЕ]\n"
        f"- Настроение: {mood}\n"
        f"- Энергия: {energy}/100\n"
        f"- Уровень доверия к собеседнику: {trust}/100\n"
        f"- Уровень близости к собеседнику: {intimacy}/100\n\n"
        f"[КОРПУС ЛИЧНОСТИ И ТЕМЫ]\n{corpus}\n"
    )
    if extra_context:
        prompt += f"\n[ДОПОЛНИТЕЛЬНЫЙ КОНТЕКСТ]\n{extra_context}\n"
    return prompt
