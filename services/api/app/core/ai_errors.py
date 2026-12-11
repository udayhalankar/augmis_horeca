"""Turns AI provider errors into messages safe to show and store: never a key, or part of one."""
import re

KEY = re.compile(r'(?:sk|key)-[A-Za-z0-9_*\-]{6,}|[A-Za-z0-9_\-]{2,}\*{6,}[A-Za-z0-9_\-]*', re.I)


def public_error(e: Exception, limit: int = 300) -> str:
    text = str(e); name = type(e).__name__; status = getattr(e, 'status_code', None) or getattr(e, 'code', None)   # OpenAI/Anthropic, Google
    if name == 'AuthenticationError' or status in (401, 403) or 'invalid_api_key' in text or 'Incorrect API key' in text or 'API_KEY_INVALID' in text:
        return 'The AI provider refused the API key. Check OPENAI_API_KEY (or ANTHROPIC_API_KEY) in .env, then restart the API.'
    if name == 'RateLimitError' or status == 429 or 'RESOURCE_EXHAUSTED' in text:
        return ('The AI provider refused the request: its usage limit or credit for this API key is used up. '
                'Try again later, or check the plan and billing for the key (for Gemini: aistudio.google.com, Usage and billing).')
    return f'{name}: {KEY.sub("[key hidden]", text)[:limit]}'
