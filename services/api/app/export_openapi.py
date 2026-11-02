"""Export the API contract without requiring a running server."""
import json

from app.core.config import ROOT
from app.main import app

path = ROOT / 'packages/api-client/openapi.json'
path.write_text(json.dumps(app.openapi(), indent=2) + '\n', encoding='utf-8')
print('Exported packages/api-client/openapi.json')
