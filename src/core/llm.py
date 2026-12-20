from llama_index.llms.openai_like import OpenAILike
from src.core import config
from src.core.logger import get_logger

log = get_logger("llm")
_llms: dict = {}


def get_llm(max_tokens: int | None = None) -> OpenAILike:
    """One client per answer-length cap. None = no cap (owner); demo passes DEMO_MAX_TOKENS."""
    if max_tokens not in _llms:
        _llms[max_tokens] = OpenAILike(
            model=config.DEEPSEEK_MODEL,
            api_base=config.DEEPSEEK_BASE_URL,
            api_key=config.DEEPSEEK_API_KEY,
            is_chat_model=True,
            context_window=65536,
            max_tokens=max_tokens,
        )
        log.info(f"LLM initialized — model={config.DEEPSEEK_MODEL} base={config.DEEPSEEK_BASE_URL} max_tokens={max_tokens}")
    return _llms[max_tokens]
