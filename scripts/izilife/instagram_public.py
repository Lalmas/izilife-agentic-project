"""Collecte les images d'un post public depuis ses données Instagram officielles."""

from __future__ import annotations

import json
import re
from pathlib import Path
from tempfile import mkdtemp
from urllib.parse import urlsplit

import requests


POST_URL = re.compile(r'https://(?:www\.)?instagram\.com/p/([a-z0-9_-]{1,48})/?', re.I)
JSON_SCRIPTS = re.compile(r'<script\b[^>]*type=["\']application/json["\'][^>]*>(.*?)</script>', re.I | re.S)
EMBED_CONTEXT = re.compile(r'"contextJSON"\s*:\s*')
MAX_HTML_BYTES = 8 * 1024 * 1024
MAX_IMAGE_BYTES = 24 * 1024 * 1024


def _objects(value):
    pending = [value]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            yield node
            pending.extend(reversed(tuple(node.values())))
        elif isinstance(node, list):
            pending.extend(reversed(node))


def _page_data(html):
    for match in JSON_SCRIPTS.finditer(html):
        try:
            yield json.loads(match[1])
        except ValueError:
            continue
    for match in EMBED_CONTEXT.finditer(html):
        try:
            embedded, _ = json.JSONDecoder().raw_decode(html, match.end())
            if isinstance(embedded, str):
                yield json.loads(embedded)
        except ValueError:
            continue


def _cdn_url(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ''
        if parsed.scheme == 'https' and parsed.port in (None, 443) and not parsed.username and not parsed.password:
            if any(host == domain or host.endswith('.' + domain) for domain in ('cdninstagram.com', 'fbcdn.net')):
                return value
    except ValueError:
        pass
    return None


def _photo_variants(media):
    def area(item):
        try:
            return int(item.get('width') or item.get('config_width') or 0) * int(
                item.get('height') or item.get('config_height') or 0
            )
        except (TypeError, ValueError):
            return 0

    image_versions = media.get('image_versions2')
    candidates = image_versions.get('candidates') if isinstance(image_versions, dict) else None
    resources = media.get('display_resources')
    items = (resources if isinstance(resources, list) else []) + (candidates if isinstance(candidates, list) else [])
    urls = [
        item.get('src') or item.get('url')
        for item in sorted((item for item in items if isinstance(item, dict)), key=area, reverse=True)
    ]
    urls.append(media.get('display_url'))
    return tuple(dict.fromkeys(url for value in urls if (url := _cdn_url(value))))


def _media_slot(media):
    if not isinstance(media, dict):
        raise ValueError('Diapositive Instagram sans données média.')
    typename = str(media.get('__typename') or '').lower()
    media_type = str(media.get('media_type') or '')
    if media.get('is_video') is True or media_type == '2' or typename.endswith('graphvideo'):
        return None
    if media.get('is_video') is False or media_type == '1' or typename.endswith('graphimage'):
        variants = _photo_variants(media)
        if variants:
            return variants
    raise ValueError('Type ou URL d’origine d’une diapositive Instagram indisponible.')


def _post_media(post):
    sidecar = post.get('edge_sidecar_to_children')
    carousel = post.get('carousel_media')
    if isinstance(sidecar, dict):
        edges = sidecar.get('edges') or []
        children = [edge.get('node') if isinstance(edge, dict) else None for edge in edges]
        expected = sidecar.get('count')
    elif isinstance(carousel, list):
        children = carousel
        expected = post.get('carousel_media_count')
    elif str(post.get('__typename') or '').lower().endswith('graphsidecar') or str(post.get('media_type')) == '8':
        raise ValueError('Instagram ne donne pas les diapositives du carrousel.')
    else:
        children = [post]
        expected = 1
    if not children or (expected is not None and int(expected) != len(children)):
        raise ValueError('Liste Instagram incomplète.')
    slots = [_media_slot(child) for child in children]
    caption = post.get('caption') or {}
    if isinstance(caption, dict):
        caption = caption.get('text') or ''
    if not caption and isinstance(post.get('edge_media_to_caption'), dict):
        edges = post['edge_media_to_caption'].get('edges') or []
        if edges and isinstance(edges[0], dict):
            node = edges[0].get('node')
            caption = node.get('text') if isinstance(node, dict) else ''
    return slots, caption.strip() if isinstance(caption, str) else ''


def parse_public_post(html: str, shortcode: str):
    """Se limite au post demandé et garde la position des vidéos (None)."""
    last_error = None
    for root in _page_data(html):
        for post in _objects(root):
            if (post.get('shortcode') or post.get('code')) != shortcode:
                continue
            try:
                return _post_media(post)
            except (TypeError, ValueError) as exc:
                last_error = exc
    raise ValueError(str(last_error or 'Le HTML ne fournit pas les médias du post demandé.'))


def _get_bytes(session, url, *, limit, referer=None):
    headers = {'Accept': 'image/*' if referer else 'text/html'}
    if referer:
        headers['Referer'] = referer
    with session.get(url, headers=headers, allow_redirects=False, stream=True, timeout=(5, 12)) as response:
        if response.status_code != 200:
            raise RuntimeError(f'HTTP {response.status_code}')
        data = bytearray()
        for chunk in response.iter_content(64 * 1024):
            data.extend(chunk)
            if len(data) > limit:
                raise RuntimeError('Réponse trop volumineuse.')
        return bytes(data)


def image_file_suffix(data):
    if data.startswith(b'\xff\xd8\xff'):
        return '.jpg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return '.png'
    if data.startswith((b'GIF87a', b'GIF89a')):
        return '.gif'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return '.webp'
    return None


def _download_slots(session, slots, shortcode, url, output, positions):
    paths = []
    for position, variants in enumerate(slots, 1):
        if variants is None or (positions is not None and position not in positions):
            paths.append(None)
            continue
        error = 'Aucun fichier image valide.'
        for media_url in variants[:3]:
            try:
                data = _get_bytes(session, media_url, limit=MAX_IMAGE_BYTES, referer=url)
                suffix = image_file_suffix(data)
                if suffix:
                    path = output / f'ig_{shortcode}_{position}{suffix}'
                    path.write_bytes(data)
                    paths.append(path)
                    break
                error = 'Réponse non reconnue comme image.'
            except (requests.RequestException, RuntimeError) as exc:
                error = f'CDN inaccessible ({type(exc).__name__})' if isinstance(exc, requests.RequestException) else str(exc)
        else:
            raise RuntimeError(f'Image Instagram {position}/{len(slots)} inaccessible : {error}')
    return paths


def collect_public_images(
    url: str, output: Path, *, browser_html: str | None = None, positions: set[int] | None = None,
):
    """Essaie le document rendu, le HTML public, puis l'aperçu officiel."""
    canonical = re.split(r'[?#]', url, maxsplit=1)[0].rstrip('/') + '/'
    match = POST_URL.fullmatch(canonical)
    if not match:
        raise ValueError('Lien public Instagram non pris en charge.')
    shortcode = match[1]
    attempts = []
    if browser_html:
        attempts.append(('Playwright Instagram', None, browser_html))
    attempts.extend([
        ('HTML Instagram', canonical, None),
        ('aperçu Instagram', canonical + 'embed/captioned/', None),
    ])
    errors = []
    with requests.Session() as session:
        for name, page_url, html in attempts:
            try:
                if page_url:
                    html = _get_bytes(session, page_url, limit=MAX_HTML_BYTES).decode('utf-8', errors='replace')
                slots, caption = parse_public_post(html or '', shortcode)
                if positions and (min(positions) < 1 or max(positions) > len(slots)):
                    raise IndexError(f'Position Instagram hors carrousel (1..{len(slots)}).')
                if not any(slots):
                    return [None] * len(slots), caption
                output.mkdir(parents=True, exist_ok=True)
                folder = Path(mkdtemp(prefix='instagram-public-', dir=output))
                try:
                    return _download_slots(session, slots, shortcode, canonical, folder, positions), caption
                except RuntimeError as exc:
                    raise RuntimeError(f'{exc} — dossier de collecte : {folder}') from exc
            except requests.RequestException as exc:
                errors.append(f'{name} : accès indisponible ({type(exc).__name__})')
            except (RuntimeError, ValueError) as exc:
                errors.append(f'{name} : {exc}')
    raise RuntimeError(' | '.join(errors))
