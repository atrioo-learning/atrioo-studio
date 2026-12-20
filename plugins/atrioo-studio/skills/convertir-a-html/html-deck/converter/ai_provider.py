"""Where the converter's AI requests go. Standard library only.

The chat (web/chat.py) and the AI step (converter/ai_enhance.py) build one Messages API body; this
module sends it to one of three platforms, chosen by environment variables:

    HD_AI_PROVIDER=anthropic   Claude API (default). ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN.
                               Anthropic stores the data in the United States.
    HD_AI_PROVIDER=bedrock     Claude in Amazon Bedrock (bedrock-mantle endpoint), in the AWS region
                               HD_AI_REGION or AWS_REGION (for example eu-west-1, Ireland).
                               AWS_BEARER_TOKEN_BEDROCK = an Amazon Bedrock API key.
    HD_AI_PROVIDER=vertex      Claude on Google Cloud (Google managed, Vertex AI / Agent Platform).
                               HD_GCP_PROJECT = project id; HD_AI_REGION = eu (default: EU multi-region),
                               us, global or a region. Token: GOOGLE_ACCESS_TOKEN, or `gcloud auth
                               print-access-token` is run.

On Bedrock and Google Cloud the cloud provider processes the data in the region chosen; they take the
same request body except for the model (an "anthropic." prefix on Bedrock, in the URL on Google Cloud),
and neither takes server-side fallbacks nor the Message Batches API. HD_AI_BASE_URL replaces the host
(tests, proxies). HD_AI_MODEL sets the model for both the chat and the AI step.
"""
import json
import os
import subprocess

API_VERSION = '2026-10-21'
FALLBACK_BETA = 'server-side-fallback-2026-07-01'
DEFAULT_MODEL = 'claude-opus-5-5'
PROVIDERS = ('anthropic', 'bedrock', 'vertex')


class ProviderError(Exception):
    """Configuration missing or wrong: a message for the person running the tool."""


def name():
    p = os.environ.get('HD_AI_PROVIDER', 'anthropic').strip().lower() or 'anthropic'
    if p not in PROVIDERS:
        raise ProviderError(f'HD_AI_PROVIDER="{p}" no es válido: usa anthropic, bedrock o vertex.')
    return p


def region():
    p = name()
    if p == 'bedrock':
        return os.environ.get('HD_AI_REGION') or os.environ.get('AWS_REGION') or os.environ.get('AWS_DEFAULT_REGION') or ''
    if p == 'vertex':
        return os.environ.get('HD_AI_REGION') or 'eu'
    return ''


def model(default=DEFAULT_MODEL):
    return os.environ.get('HD_AI_MODEL') or default


def supports_batch():
    return name() == 'anthropic'


def info():
    """For the web app: which platform and where the data is processed, in plain Spanish."""
    p, r = name(), region()
    if p == 'bedrock':
        where = f'Amazon Bedrock (AWS), región {r or "sin definir"}' + (', en Europa' if r.startswith('eu-') else '')
    elif p == 'vertex':
        where = 'Google Cloud (Vertex AI), ' + {'eu': 'dentro de la Unión Europea', 'us': 'en EE. UU.',
                                                 'global': 'en cualquier región'}.get(r, f'región {r}')
    else:
        where = 'Anthropic (API de Claude); los datos se guardan en EE. UU.'
    return {'provider': p, 'region': r, 'where': where, 'ready': not missing()}


def missing():
    """What is missing to call the platform ('' when it is ready)."""
    p = name()
    if p == 'anthropic':
        if not (os.environ.get('ANTHROPIC_API_KEY') or os.environ.get('ANTHROPIC_AUTH_TOKEN')):
            return 'ANTHROPIC_API_KEY o ANTHROPIC_AUTH_TOKEN'
    elif p == 'bedrock':
        need = [v for v, ok in (('AWS_BEARER_TOKEN_BEDROCK', os.environ.get('AWS_BEARER_TOKEN_BEDROCK')),
                                ('HD_AI_REGION o AWS_REGION', region())) if not ok]
        return ', '.join(need)
    elif p == 'vertex':
        if not os.environ.get('HD_GCP_PROJECT'):
            return 'HD_GCP_PROJECT'
    return ''


def _google_token():
    tok = os.environ.get('GOOGLE_ACCESS_TOKEN')
    if tok:
        return tok
    try:
        out = subprocess.run(['gcloud', 'auth', 'print-access-token'], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise ProviderError('No hay token de Google Cloud: define GOOGLE_ACCESS_TOKEN o instala gcloud y ejecuta `gcloud auth login`.')
    if out.returncode or not out.stdout.strip():
        raise ProviderError('gcloud no ha dado un token: ejecuta `gcloud auth login`. ' + out.stderr.strip()[:200])
    return out.stdout.strip()


def _host(default):
    return (os.environ.get('HD_AI_BASE_URL') or default).rstrip('/')


def anthropic_url(path='/v1/messages'):
    return (os.environ.get('ANTHROPIC_BASE_URL') or 'https://api.anthropic.com').rstrip('/') + path


def anthropic_headers():
    if os.environ.get('ANTHROPIC_API_KEY'):
        return {'x-api-key': os.environ['ANTHROPIC_API_KEY']}
    if os.environ.get('ANTHROPIC_AUTH_TOKEN'):
        return {'Authorization': 'Bearer ' + os.environ['ANTHROPIC_AUTH_TOKEN']}
    raise ProviderError('No hay credenciales de Claude: define ANTHROPIC_API_KEY o ANTHROPIC_AUTH_TOKEN '
                        '(tras `ant auth login`: export ANTHROPIC_AUTH_TOKEN=$(ant auth print-credentials --access-token)).')


def prepare(body):
    """(url, headers, data) for one Messages API request on the configured platform. The body is the
    Claude API one; "fallbacks" is dropped where the platform does not take it."""
    p, body = name(), dict(body)
    miss = missing()
    if miss:
        raise ProviderError(f'No hay credenciales para la IA ({p}): falta configurar {miss}.')
    headers = {'content-type': 'application/json'}
    stream = bool(body.get('stream'))
    if p == 'anthropic':
        url = anthropic_url()
        headers.update({'anthropic-version': API_VERSION, **anthropic_headers()})
        if 'fallbacks' in body:
            headers['anthropic-beta'] = FALLBACK_BETA
    else:
        body.pop('fallbacks', None)
        m = body.get('model') or model()
        if p == 'bedrock':
            r = region()
            url = _host(f'https://bedrock-mantle.{r}.api.aws') + '/anthropic/v1/messages'
            body['model'] = m if m.startswith(('anthropic.', 'arn:', 'eu.', 'us.', 'global.', 'apac.', 'jp.', 'au.')) else 'anthropic.' + m
            headers.update({'anthropic-version': API_VERSION,
                            'Authorization': 'Bearer ' + os.environ['AWS_BEARER_TOKEN_BEDROCK']})
        else:  # vertex
            loc, proj = region(), os.environ['HD_GCP_PROJECT']
            host = ('https://aiplatform.googleapis.com' if loc == 'global' else
                    f'https://aiplatform.{loc}.rep.googleapis.com' if loc in ('eu', 'us') else
                    f'https://{loc}-aiplatform.googleapis.com')
            body.pop('model', None)
            body['anthropic_version'] = API_VERSION
            url = (_host(host) + f'/v1/projects/{proj}/locations/{loc}/publishers/anthropic/models/{m}:'
                   + ('streamRawPredict' if stream else 'rawPredict'))
            headers['Authorization'] = 'Bearer ' + _google_token()
    return url, headers, json.dumps(body).encode('utf-8')
