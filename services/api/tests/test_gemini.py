"""Gemini as the AI provider, with a stand-in client: tests never call Google."""
from types import SimpleNamespace as NS
import pytest
from app.core.config import get_settings
from app.competitor_watch import ai
from app.supplier_finder import ai as finder


def reply(text, finish='STOP', meta=None):
    usage = NS(prompt_token_count=100, tool_use_prompt_token_count=20, candidates_token_count=30, thoughts_token_count=5)
    return NS(text=text, usage_metadata=usage, candidates=[NS(finish_reason=NS(name=finish), grounding_metadata=meta)])


@pytest.fixture
def gemini(monkeypatch):
    s = get_settings(); calls = []
    for key, value in {'ai_provider': 'gemini', 'gemini_api_key': 'test-key', 'gemini_model': 'gemini-3.5-flash-lite', 'supplier_finder_model': ''}.items():
        monkeypatch.setattr(s, key, value)
    answers = []
    client = NS(models=NS(generate_content=lambda **kw: (calls.append(kw), answers.pop(0))[1]))
    monkeypatch.setattr(ai, '_gemini', lambda: client)
    return NS(calls=calls, answers=answers)


def test_provider_choice(monkeypatch):
    s = get_settings()
    for key, value in {'ai_provider': 'gemini', 'gemini_api_key': 'k', 'openai_api_key': 'o', 'anthropic_api_key': ''}.items(): monkeypatch.setattr(s, key, value)
    assert ai.provider() == 'gemini' and ai.model_name() == s.gemini_model
    monkeypatch.setattr(s, 'gemini_api_key', ''); assert ai.provider() is None          # named but without a key: off, never another provider
    monkeypatch.setattr(s, 'ai_provider', 'auto'); assert ai.provider() == 'openai'
    monkeypatch.setattr(s, 'openai_api_key', ''); monkeypatch.setattr(s, 'gemini_api_key', 'k'); assert ai.provider() == 'gemini'


def test_schema_has_no_references():
    assert '$ref' not in str(ai.json_schema(ai.PageFacts)) and 'label' in str(ai.json_schema(ai.PageFacts))


def test_structured_answers(gemini):
    gemini.answers += [reply('{"is_supplier": true, "business_type": "manufacturer", "summary": "Makes cups.", "supplies": ["Paper cups"], '
                             '"cities_served": ["Mumbai"], "fit": 80, "fit_reason": "Core match"}')]
    parsed, usage = finder.profile('ABC', ['Paper cups'], 'We make paper cups.')
    assert parsed.fit == 80 and usage == (120, 35)
    config = gemini.calls[0]['config']
    assert gemini.calls[0]['model'] == 'gemini-3.5-flash-lite' and config.response_mime_type == 'application/json' and config.response_json_schema
    gemini.answers += [reply('{"is_supplier": true', finish='MAX_TOKENS'), reply('not json')]
    assert finder.profile('ABC', ['Cups'], 'x')[0] is None and finder.profile('ABC', ['Cups'], 'x')[0] is None   # cut off, or unreadable


def test_supplier_search_with_google_search(gemini):
    meta = NS(web_search_queries=['paper cup manufacturers Mumbai', 'paper cups wholesale Mumbai'],
              grounding_chunks=[NS(web=NS(uri='https://example.in/a')), NS(web=NS(uri='https://example.in/a')), NS(web=NS(uri='https://example.in/b'))])
    gemini.answers += [reply('```json\n{"candidates": [{"company_name": "ABC Cups", "website": "https://abccups.in/", "city": "Mumbai", '
                             '"supplies": "Paper cups", "found_on": "https://example.in/a"}]}\n```', meta=meta)]
    found, citations, searches, usage = finder.find_candidates(['Paper cups'], 'Mumbai', '', 10, [])
    assert [c.company_name for c in found] == ['ABC Cups'] and citations == ['https://example.in/a', 'https://example.in/b'] and searches == 2
    assert gemini.calls[0]['config'].tools[0].google_search is not None
    gemini.answers += [reply('I could not find any.')]
    with pytest.raises(ValueError): finder.find_candidates(['Paper cups'], 'Mumbai', '', 10, [])


def test_provider_refusals_read_plainly():
    from app.core.ai_errors import public_error
    class ClientError(Exception): code = 429
    assert 'usage limit or credit' in public_error(ClientError("429 RESOURCE_EXHAUSTED. {'error': ...}"))
    class Denied(Exception): code = 403
    assert 'refused the API key' in public_error(Denied('PERMISSION_DENIED key AQ.Ab8RN6J_xyz'))
