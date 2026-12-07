"""Importe les publications de l’onglet Instagram, une ligne par publication.

Renseignez URL_INSTAGRAM et PAGE, avec le username iziLife, par exemple lille-addict.
POSITIONS est facultatif, par exemple 1, 2, 4. Une cellule vide garde toutes les images.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import NamedTemporaryFile, mkdtemp

import openpyxl
import requests

AGENTS = Path(__file__).resolve().parents[1]
if str(AGENTS) not in sys.path:
    sys.path.insert(0, str(AGENTS))

from agent_pages import INSTAGRAM_IMAGE_EXT, INSTAGRAM_VIDEO_EXT, submit_instagram_post
from core.paths import drive_workspace_root

SHEET = 'Instagram'
INPUTS = ('URL_INSTAGRAM', 'PAGE', 'POSITIONS')
OUTPUTS = ('STATUS', 'POST_ID', 'RESULTAT', 'ERREUR')
SKIP = {'done', 'duplicate', 'skip', 'skipped'}
URL_PATTERN = re.compile(r'https://(?:www\.)?instagram\.com/(p|reels?)/([a-z0-9_-]{1,48})/?(?:\?[^#]*)?(?:#.*)?', re.I)
DESTINATION_PATTERN = re.compile(r'(PAGE|PLACE|SHOP)(?::([^:]+)|-(\d+))', re.I)
TAG_PATTERN = re.compile(r'(PLACE|SHOP|CITY|PAGE|EVENT|EVENT_SERIE|ANNUAL_CELEBRATION|EXPERIENCE)(?::([^:]+)|-(\d+))', re.I)


def optional_id(value, heading):
    if value in ('', None):
        return None
    if not re.fullmatch(r'[1-9]\d*', str(value).strip()):
        raise ValueError(f'{heading} attend un identifiant numérique positif.')
    return int(value)


def parse_row(values):
    match = URL_PATTERN.fullmatch(str(values.get('URL_INSTAGRAM') or '').strip())
    if not match:
        raise ValueError('URL_INSTAGRAM doit être un lien HTTPS vers un post ou un reel Instagram.')
    kind, shortcode = match.groups()
    kind = 'p' if kind.lower() == 'p' else 'reel'
    payload = {'source_url': f'https://www.instagram.com/{kind}/{shortcode}/'}
    page_ref = str(values.get('PAGE') or values.get('PAGE_USERNAME') or values.get('PAGE_REF') or '').strip()
    page_ref = re.sub(r'^PAGE:', '', page_ref, flags=re.I).lstrip('@')
    if page_ref:
        if not re.fullmatch(r'[a-z0-9][a-z0-9._-]*', page_ref, re.I):
            raise ValueError('PAGE attend le username iziLife, par exemple lille-addict.')
        payload['page_ref'] = page_ref
    page_id = None if page_ref else optional_id(values.get('PAGE_ID'), 'PAGE_ID')
    city_id = optional_id(values.get('CITY_ID'), 'CITY_ID')
    if page_id:
        payload['page_id'] = page_id
    if city_id:
        payload['city_id'] = city_id
    destination = str(values.get('DESTINATION') or '').strip()
    if destination:
        target = DESTINATION_PATTERN.fullmatch(destination)
        if not target:
            raise ValueError('DESTINATION attend PAGE-123, PLACE-123, SHOP-123 ou TYPE:identifiant-public.')
        scope, public_ref, target_id = target.groups()
        scope = scope.upper()
        ref = (public_ref or target_id).strip()
        if not ref:
            raise ValueError('Référence de destination vide.')
        if not (scope == 'PAGE' and (ref == page_ref or (page_id and ref == str(page_id)))):
            payload.update(target_type=scope, target_ref=ref)
    elif not page_ref and not page_id:
        raise ValueError('Renseignez le username dans la colonne PAGE.')

    positions = set()
    raw_positions = str(values.get('POSITIONS') or '').strip()
    for token in re.split(r'[,;\s]+', raw_positions) if raw_positions else []:
        positions.add(optional_id(token, 'POSITIONS'))
    raw_tags = json.loads(values.get('TAGS_JSON') or '{}')
    if not isinstance(raw_tags, dict):
        raise ValueError('TAGS_JSON attend un objet de listes par position Instagram.')
    tags = {}
    for position, refs in raw_tags.items():
        number = optional_id(position, 'Position de TAGS_JSON')
        if not number or not isinstance(refs, list) or not all(isinstance(ref, str) and TAG_PATTERN.fullmatch(ref.strip()) for ref in refs):
            raise ValueError(f'TAGS_JSON invalide à la position {position}.')
        tags[number] = list(dict.fromkeys(ref.strip() for ref in refs))
    if positions and tags.keys() - positions:
        raise ValueError('TAGS_JSON contient une position absente de la sélection.')
    caption = str(values.get('LEGENDE') or '').strip()
    if len(caption) > 2200:
        raise ValueError('La légende ne doit pas dépasser 2 200 caractères.')
    files = json.loads(values.get('FICHIERS_JSON') or '[]')
    if not isinstance(files, list) or not all(isinstance(value, str) and value.strip() for value in files):
        raise ValueError('FICHIERS_JSON attend une liste de chemins dans l’ordre Instagram.')
    return payload, positions, tags, caption, files


def atomic_save(path, write):
    with NamedTemporaryFile(dir=path.parent, suffix=path.suffix, delete=False) as handle:
        pending = Path(handle.name)
    try:
        write(pending)
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def default_workbook(env):
    path = drive_workspace_root(env) / 'izilife' / 'instagram' / 'publications.xlsx'
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with ExitStack() as resources:
            book = openpyxl.Workbook()
            resources.callback(book.close)
            sheet = book.active
            sheet.title = SHEET
            sheet.append([*INPUTS, *OUTPUTS])
            for column, width in {'A': 58, 'B': 27, 'C': 22, 'D': 14, 'E': 13, 'F': 40, 'G': 50}.items():
                sheet.column_dimensions[column].width = width
            sheet.column_dimensions['C'].number_format = '@'
            sheet.freeze_panes = 'A2'
            atomic_save(path, book.save)
        print(f'Classeur créé — {path}')
    return path


class InstagramCollector:
    def __init__(self, resources, headless=False):
        self.resources = resources
        self.headless = headless
        self.context = None

    def __call__(self, url, output):
        try:
            from playwright.sync_api import sync_playwright
            from media_downloader import apply_stealth, download_one_url, open_igram_session
        except ImportError as exc:
            raise RuntimeError('Collecteur indisponible : Playwright est requis.') from exc
        if self.context is None:
            engine = self.resources.enter_context(sync_playwright()).chromium
            try:
                browser = engine.launch(channel='chrome', headless=self.headless)
            except Exception:
                browser = engine.launch(headless=self.headless)
            self.resources.callback(browser.close)
            self.context = browser.new_context(locale='fr-FR')
        page = self.context.new_page()
        try:
            apply_stealth(page)
            open_igram_session(page)
            metadata = {}
            media_type = 'reel' if '/reel/' in url else 'carousel'
            files = download_one_url(page, url, media_type, output, output, post_metadata=metadata, images_only=True)
            videos = set(metadata.get('video_positions', []))
            photos = iter(files)
            ordered = [None if index in videos else next(photos) for index in range(1, len(files) + len(videos) + 1)]
            return ordered, metadata.get('caption', '')
        finally:
            page.close()


def media_for_row(workbook, url, local_files, collect):
    if local_files:
        return [workbook.parent / name for name in local_files], ''
    shortcode = url.split('/')[-2]
    directory = workbook.with_suffix('.medias') / shortcode
    directory.mkdir(parents=True, exist_ok=True)
    manifest = directory / 'collection.json'
    if manifest.is_file():
        previous = json.loads(manifest.read_text(encoding='utf-8'))
        paths = [directory / name if name else None for name in previous['files']]
        if previous.get('url') == url and paths and all(path is None or path.is_file() for path in paths):
            return paths, previous.get('caption') or ''

    attempt = Path(mkdtemp(prefix='collecte-', dir=directory))
    try:
        paths, caption = collect(url, attempt)
    except Exception as exc:
        if not isinstance(exc, (ValueError, RuntimeError, OSError, requests.RequestException)) and not exc.__class__.__module__.startswith('playwright.'):
            raise
        files = [path for path in attempt.rglob('*') if path.is_file()]
        suffix = f' — fichiers partiels conservés dans {attempt}' if files else ''
        raise RuntimeError(f'{exc}{suffix}') from exc
    if not paths or any(path is not None and not path.is_file() for path in paths):
        raise RuntimeError('Aucune sélection complète récupérée. Relancez la collecte ou indiquez FICHIERS_JSON.')
    saved = {'url': url, 'caption': caption, 'files': [path.relative_to(directory).as_posix() if path else None for path in paths]}
    atomic_save(manifest, lambda path: path.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding='utf-8'))
    return paths, caption


def run(workbook, env, dry_run=False, collect_only=False, maximum=0, collect=None, submit=submit_instagram_post, headless=False):
    workbook = Path(workbook).resolve()
    with ExitStack() as resources:
        book = openpyxl.load_workbook(workbook)
        resources.callback(book.close)
        if SHEET not in book.sheetnames:
            raise ValueError(f'Onglet {SHEET} introuvable.')
        sheet = book[SHEET]
        columns = {}
        for cell in sheet[1]:
            heading = str(cell.value or '').strip().upper()
            if not heading:
                continue
            if heading in columns:
                raise ValueError(f'Colonne {heading} en double.')
            columns[heading] = cell.column
        if 'URL_INSTAGRAM' not in columns:
            raise ValueError('Colonne URL_INSTAGRAM manquante.')
        for heading in OUTPUTS:
            if heading not in columns:
                columns[heading] = sheet.max_column + 1
                sheet.cell(1, columns[heading], heading)

        collect = collect or InstagramCollector(resources, headless)
        stats = dict.fromkeys(('done', 'duplicate', 'collected', 'skipped', 'retry', 'dry_run'), 0)
        for number in range(2, sheet.max_row + 1):
            values = {heading: sheet.cell(number, column).value for heading, column in columns.items()}
            if str(values.get('STATUS') or '').strip().lower() in SKIP:
                continue
            url_cell = sheet.cell(number, columns['URL_INSTAGRAM'])
            if url_cell.hyperlink and url_cell.hyperlink.target:
                values['URL_INSTAGRAM'] = url_cell.hyperlink.target
            if not values['URL_INSTAGRAM'] and not any(values.get(field) for field in ('PAGE', 'PAGE_USERNAME', 'PAGE_REF', 'PAGE_ID', 'DESTINATION', 'FICHIERS_JSON')):
                continue
            if maximum and sum(stats.values()) >= maximum:
                break

            post_id, result, error = None, '', ''
            try:
                payload, positions, tags, caption, local_files = parse_row(values)
                if dry_run:
                    status = 'dry_run'
                    result = f"{payload['source_url']} — positions {sorted(positions) if positions else 'toutes'}"
                else:
                    paths, found_caption = media_for_row(workbook, payload['source_url'], local_files, collect)
                    indices = sorted(positions) if positions else list(range(1, len(paths) + 1))
                    if not indices or max(indices) > len(paths) or tags.keys() - set(indices):
                        raise ValueError(f'Sélection ou tags hors des {len(paths)} positions disponibles.')
                    images = [(index, paths[index - 1]) for index in indices if paths[index - 1] is not None
                              and paths[index - 1].suffix.lower() not in INSTAGRAM_VIDEO_EXT]
                    ignored = len(indices) - len(images)
                    result = f'{len(images)} image(s) retenue(s) sur {len(paths)}'
                    if ignored:
                        result += f' — {ignored} vidéo(s) ignorée(s)'
                    status = 'skipped'
                    if images:
                        selected = [path for _, path in images]
                        for path in selected:
                            if not path.is_file() or path.suffix.lower() not in INSTAGRAM_IMAGE_EXT:
                                raise ValueError(f'Image absente ou format non pris en charge : {path}')
                        if len(selected) > 20 or len({path.resolve() for path in selected}) != len(selected):
                            raise ValueError('Sélectionnez 20 images distinctes au maximum.')
                        payload['caption'] = caption or found_caption
                        if len(payload['caption']) > 2200:
                            raise ValueError('La légende collectée dépasse 2 200 caractères. Renseignez LEGENDE.')
                        payload['items'] = [{'file_index': offset, 'tag_refs': tags.get(index, [])} for offset, (index, _) in enumerate(images)]
                        result += f' — {selected[0].parent}'
                        if not payload['caption']:
                            result += ' — légende indisponible'
                        status = 'collected'
                        if not collect_only:
                            reply = submit(payload, selected, env)
                            status, post_id = ('done' if reply.get('created') else 'duplicate'), reply['post_id']
            except (ValueError, OSError, RuntimeError, requests.RequestException) as exc:
                status, error = 'retry', str(exc)
            stats[status] += 1
            if not dry_run:
                for heading, value in zip(OUTPUTS, (status, post_id, result[:32000], error[:32000])):
                    cell = sheet.cell(number, columns[heading])
                    cell.value = value
                    if isinstance(value, str):
                        cell.data_type = 's'
                atomic_save(workbook, book.save)
            print(f'[{status}] ligne {number} — {error or result}')
        return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--file', type=Path, help='Classeur à utiliser. Par défaut, publications.xlsx dans izilife/instagram sur le Drive de l’environnement.')
    parser.add_argument('--env', choices=['local', 'staging', 'prod'], required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true', help='Vérifie les lignes et laisse les fichiers intacts.')
    mode.add_argument('--collect-only', action='store_true', help='Collecte et conserve les médias pour préparer la sélection.')
    parser.add_argument('--headless', action='store_true', help='Utilise le navigateur sans fenêtre pour le cron.')
    parser.add_argument('--max', type=int, default=0, help='Nombre maximum de lignes à traiter.')
    args = parser.parse_args()
    if args.max < 0:
        parser.error('--max doit être positif ou nul.')
    try:
        if args.dry_run and not args.file:
            parser.error('--dry-run attend --file vers un classeur existant.')
        workbook = args.file or default_workbook(args.env)
        stats = run(workbook, args.env, args.dry_run, args.collect_only, args.max, headless=args.headless)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f'Import Instagram interrompu : {exc}\n')
    print(json.dumps(stats, ensure_ascii=False))
    return int(bool(stats['retry']))


if __name__ == '__main__':
    sys.exit(main())
