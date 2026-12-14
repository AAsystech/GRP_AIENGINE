"""Run exactly one owner-authorized OpenRouter structured call with synthetic text."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from grp_app.intake_ai import build_understanding_graph
from grp_app.providers import OpenRouterClient, ProviderError
from grp_app.settings import settings


parser = argparse.ArgumentParser()
parser.add_argument('--authorize-one-call', action='store_true')
args = parser.parse_args()
if not args.authorize_one_call:
    raise SystemExit('No provider request made. Pass --authorize-one-call only for the approved single synthetic request.')
if not settings.openrouter_enabled or not settings.openrouter_api_key:
    raise SystemExit('OpenRouter is not enabled in local backend configuration.')

providers = [item.strip() for item in settings.openrouter_allowed_providers.split(',') if item.strip()]
provider = OpenRouterClient(settings.openrouter_api_key.get_secret_value(), settings.provider_timeout_seconds)
graph = build_understanding_graph(provider, settings.openrouter_extraction_model, providers)
try:
    result = graph.invoke({'text': 'Synthetic test: the public park drinking-water tap is not working.'})['result']
except ProviderError as exc:
    print({'request_sent': True, 'structured_output_valid': False,
           'provider_error_category': exc.category, 'provider_status': exc.http_status})
    raise SystemExit(1) from None

print({'request_sent': True, 'structured_output_valid': True,
       'language': result.language, 'subject_present': bool(result.subject),
       'summary_present': bool(result.summary),
       'clarification_provided': result.clarification_question is not None,
       'uncertainty_provided': result.uncertainty is not None,
       'routing': 'account_default' if not providers else 'pinned_allowlist'})
