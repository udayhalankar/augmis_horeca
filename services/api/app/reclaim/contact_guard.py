"""Finds contact details hidden in free text (phone numbers, emails, links, messaging apps), so requesters and providers
cannot exchange them before a provider is chosen. Strict on purpose: a false alarm costs a rewording, a miss costs trust."""
import re

DIGIT_RUN = re.compile(r'(?:\d[\s.\-()/+_,*#]*){6,}')
WORD_DIGITS = re.compile(r'\b(?:(?:zero|oh|one|two|three|four|five|six|seven|eight|nine|double|triple)\b[\s,.\-]*){4,}', re.I)
EMAIL = re.compile(r'@|\bat\s*the\s*rate\b|\b(?:g\s*mail|gmail|yahoo|hotmail|outlook|rediff(?:mail)?|icloud|proton\s*mail)\b|\bdot\s*(?:com|in|net|org)\b', re.I)
LINK = re.compile(r'https?:|www\.|\b[\w-]+\.(?:com|in|net|org|co|me|io|app|link)\b|wa\.me|t\.me|bit\.ly', re.I)
APPS = re.compile(r'\b(?:whats\s*app|whatsapp|watsapp|telegram|insta(?:gram)?|facebook|fb|signal|skype|snapchat|messenger|imo)\b', re.I)
ASKS = re.compile(r'\b(?:call|ring|ping|message|msg|text|contact|dm)\s+(?:me|us)\b|\b(?:my|our)\s+(?:number|no\.?|mobile|cell|phone|email|id)\b|\b(?:mob|ph|cell)\.?\s*no\b', re.I)
DIGIT_WORD = re.compile(r'\b(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)\b', re.I)
MAX_DIGITS = 6   # e.g. "108 names, 11 kg flowers" uses 5; a phone number needs 10
CHECKS = ((DIGIT_RUN, 'a phone number'), (WORD_DIGITS, 'a number spelled out'), (EMAIL, 'an email address'), (LINK, 'a website link'),
          (APPS, 'a messaging app'), (ASKS, 'a request to contact you directly'))


# Dates, times, rupee amounts and degrees that look like web addresses (B.Com, M.Com) are not contact details; they are removed before checking.
ALLOWED = re.compile(r'\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b|\b\d{1,2}[:.]\d{2}\s*(?:am|pm)?\b|(?:₹|\brs\.?|\binr)\s*[\d,]+(?:\.\d+)?|\b[BM]\.\s?Com\b', re.I)


def contact_in(text: str) -> str | None:
    """What kind of contact detail the text seems to contain, or None."""
    clean = ALLOWED.sub(' ', text or '')
    for pattern, what in CHECKS:
        if pattern.search(clean): return what
    # A number split into small pieces with words between them: count every digit (in any script) and digit word in the note.
    if len(re.findall(r'\d', clean)) + len(DIGIT_WORD.findall(clean)) > MAX_DIGITS: return 'a phone number split into pieces'
    return None
