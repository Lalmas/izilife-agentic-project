#!/usr/bin/env python3
"""Création de lieux, équipements et Pages depuis le Web, sans API Google Places."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, unquote, urlsplit

import requests

from location_package import VERSION, approved_package, issues, izilife_post
from createur_lieux import canonical_city_slug, get_curate_file, set_current_env
from google_hours_agent import accept_consent, normalize_identity, read_current_hours
from core.place_resolution import MapsNameResolver

GEOCODER = "https://data.geopf.fr/geocodage/search"
MAP_HOSTS = {"www.google.com", "google.com", "maps.google.com", "www.google.fr", "google.fr", "maps.google.fr"}
LABELS = {
    "theatre": "performing_arts_theater", "salle de concert": "concert_hall",
    "salle de spectacles": "event_venue", "musee": "museum", "bibliotheque": "library",
    "parc": "park", "jardin": "garden", "boulangerie": "bakery", "librairie": "book_store",
    "cinema": "movie_theater", "pizzeria": "pizza_restaurant", "stade": "stadium",
    "restaurant francais": "french_restaurant", "restaurant italien": "italian_restaurant",
    "restaurant japonais": "japanese_restaurant", "restaurant chinois": "chinese_restaurant",
    "association": "association_or_organization", "association ou organisation": "association_or_organization",
    "organisme a but non lucratif": "non_profit_organization", "club de sport": "sports_club",
    "club sportif": "sports_club", "organisateur d evenements": "event_planner",
    "toilettes publiques": "public_bathroom", "point de vue": "scenic_spot",
    "terrain de basket ball": "basketball_court", "terrain de football": "soccer_field",
    "court de tennis": "tennis_court", "parking a velos": "bicycle_parking",
    "borne de recharge de vehicules electriques": "electric_vehicle_charging_station",
}

TARGETS = {"LIEU", "EQUIPMENT", "PAGE"}


def target(value):
    kind = (value or "").strip().upper()
    if kind in {"EQUIPEMENT", "ÉQUIPEMENT"}:
        kind = "EQUIPMENT"
    if kind not in TARGETS:
        raise ValueError("CIBLE obligatoire parmi LIEU, EQUIPMENT et PAGE")
    return kind


def slug(value):
    ascii_text = unicodedata.normalize("NFKD", value.lower().replace("œ", "oe")).encode("ascii", "ignore").decode()
    return re.sub("[^a-z0-9]+", "-", ascii_text).strip("-")


def maps_url(url):
    try:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.username or parts.password or parts.port not in (443, None):
            return False
        return (parts.hostname == "maps.app.goo.gl" or
                (parts.hostname == "goo.gl" and parts.path.startswith("/maps/")) or
                (parts.hostname in MAP_HOSTS and (parts.path.startswith("/maps") or parts.hostname.startswith("maps."))))
    except ValueError:
        return False


def explicit_id(url):
    # Pas de CID, de feature ID hexadécimal ni du premier ChIJ trouvé ailleurs dans la page.
    parts = urlsplit(url)
    params = parse_qs(parts.query)
    ids = params.get("query_place_id", []) + params.get("place_id", [])
    ids += re.findall(r"!1s(ChIJ[\w-]{10,})(?=!|$)", unquote(parts.path))
    ids = {x for x in ids if re.fullmatch(r"[a-zA-Z0-9_-]{10,255}", x)}
    if len(ids) > 1:
        raise ValueError("Identifiants Google contradictoires")
    return next(iter(ids), "")


def coordinates(lat, lon):
    if lat in (None, "") and lon in (None, ""):
        return None
    if lat in (None, "") or lon in (None, ""):
        raise ValueError("Compléter la paire latitude / longitude")
    point = tuple(float(str(x).replace(",", ".")) for x in (lat, lon))
    if not (-90 <= point[0] <= 90 and -180 <= point[1] <= 180 and any(point)):
        raise ValueError("Coordonnées invalides")
    return point


def distance(a, b):
    return math.hypot((a[0]-b[0])*111320, (a[1]-b[1])*111320*math.cos(math.radians(a[0])))


def street_key(address):
    key = normalize_identity(address)
    for short, full in (("av", "avenue"), ("bd", "boulevard"), ("r", "rue"), ("pl", "place")):
        key = re.sub(r"\b" + short + r"\b", full, key)
    return key


def geocode(address, city, zip_code, get=None):
    """N'accepte qu'une adresse BAN unique dans la commune, jamais un centre-ville."""
    params = {"q": f"{address} {zip_code} {city.replace('-', ' ')}", "index": "address", "limit": 5}
    response = (get or requests.get)(GEOCODER, params=params, timeout=12)
    response.raise_for_status()
    matches = set()
    for feature in response.json().get("features", []):
        p = feature.get("properties", {})
        if slug(p.get("city", "")) != slug(city) or (zip_code and str(p.get("postcode")) != zip_code):
            continue
        if p.get("type") != "housenumber" or street_key(p.get("name", "")) != street_key(address):
            continue
        if float(p.get("score", 0)) < .75:
            continue
        lon, lat = feature["geometry"]["coordinates"][:2]
        matches.add(coordinates(lat, lon))
    return next(iter(matches)) if len(matches) == 1 else None


def field(panel, selector, attribute=None):
    item = panel.locator(selector).first
    if not item.count():
        return ""
    return ((item.get_attribute(attribute) if attribute else item.inner_text()) or "").strip()


def open_listing(page, row):
    name, city, url = row.get("nom", ""), row.get("ville", ""), row.get("url_maps", "")
    if url and not maps_url(url):
        raise ValueError("URL Google Maps attendue")
    if not url and not name:
        raise ValueError("Nom ou URL Maps requis")
    query = quote_plus(" ".join(filter(None, [name, row.get("adresse"), city.replace("-", " ")])))
    target = url or "https://www.google.com/maps/search/?api=1&query=" + query
    if not url and row.get("google_place_id"):
        target += "&query_place_id=" + quote_plus(row["google_place_id"])
    page.goto(target, wait_until="domcontentloaded", timeout=35000)
    accept_consent(page)
    for attempt in range(2):
        try:
            page.locator("h1.DUwDvf, a.hfpxzc").first.wait_for(state="visible", timeout=7500)
        except Exception:
            pass
        if page.locator("h1.DUwDvf").count():
            return
        if not name or not maps_url(page.url):
            raise ValueError("Fiche Maps absente ou redirection non reconnue")
        cards = page.locator("a.hfpxzc").evaluate_all("els => els.map(a => [a.ariaLabel, a.href])")
        choices = {href for label, href in cards if label and slug(label) == slug(name) and maps_url(href)}
        if len(choices) > 1:
            raise ValueError("Homonymes Maps, préciser URL_MAPS")
        if len(choices) == 1:
            page.goto(choices.pop(), wait_until="domcontentloaded", timeout=30000)
            page.locator("h1.DUwDvf").first.wait_for(state="visible", timeout=9000)
            return
        if attempt or url:
            break
        # Une recherche Web peut retrouver la fiche. Ne jamais importer un extrait de résultat.
        page.goto("https://www.google.com/search?hl=fr&q=" + query + "+google+maps",
                  wait_until="domcontentloaded", timeout=30000)
        accept_consent(page)
        links = page.locator('a[href*="/maps/place/"]').evaluate_all("els => els.map(a => a.href)")
        choices = {href for href in links if maps_url(href) and
                   slug(name) == slug(unquote(urlsplit(href).path.split("/maps/place/")[1].split("/")[0]))}
        if len(choices) != 1:
            break
        page.goto(choices.pop(), wait_until="domcontentloaded", timeout=30000)
    raise ValueError("Aucune fiche Maps certaine, fournir URL_MAPS")


def collect(page, row):
    open_listing(page, row)
    # Le titre peut précéder de plusieurs secondes l'URL de la fiche et ses coordonnées.
    if "/maps/place/" not in page.url:
        try:
            page.wait_for_url("**/maps/place/**", timeout=5500, wait_until="commit")
        except Exception:
            pass
    if not maps_url(page.url):
        raise ValueError("Redirection hors Maps")
    panel = page.locator('[role="main"]').filter(has=page.locator("h1.DUwDvf"))
    if panel.count() != 1:
        raise ValueError("Panneau d'établissement ambigu")
    panel = panel.first
    name = field(panel, "h1.DUwDvf")
    if not name or (row.get("nom") and not MapsNameResolver.names_are_compatible(row["nom"], name)):
        raise ValueError(f"Nom Maps différent ({name})")
    address = field(panel, "[data-item-id='address']", "aria-label") or field(panel, "[data-item-id='address']")
    address = re.sub(r"^Adresse\s*:\s*", "", address, flags=re.I)
    body = panel.inner_text()
    if re.search(r"(?:fermé (?:définitivement|temporairement)|(?:définitivement|temporairement) fermé|permanently closed|temporarily closed)", body, re.I):
        raise ValueError("Établissement signalé fermé, à vérifier")
    current = page.url
    point = re.findall(r"!3d(-?\d+(?:\.\d+)?)!4d(-?\d+(?:\.\d+)?)", unquote(current))
    phone = field(panel, '[data-item-id^="phone:tel:"]', "data-item-id").removeprefix("phone:tel:")
    site = field(panel, '[data-item-id="authority"]', "href")
    info = {"name": name, "address": address, "url": current, "phone": phone,
            "site": site if urlsplit(site).scheme in {"http","https"} else "",
            "category": field(panel, "button.DkEaL, button[jsaction*='category']"),
            "point": coordinates(*point[0]) if "/maps/place/" in current and len(set(point)) == 1 else None,
            "google_id": explicit_id(current)}
    if not info["google_id"]:
        pids = panel.locator("[data-pid]").evaluate_all("els => els.map(e => e.dataset.pid)")
        ids = {v for v in pids if v and re.fullmatch(r"ChIJ[\w-]{10,}", v)}
        if len(ids) == 1:
            info["google_id"] = ids.pop()
    try:
        info["days"] = read_current_hours(page, name, body, strict=True)["days"]
    except Exception as exc:
        info["hours_warning"] = str(exc)[:180]
    return info

def build(row, info, geocoder=geocode):
    kind = target(row.get("cible"))
    warnings = []
    raw = info["address"]
    match = re.search(r"\b(\d{5})\s+([^,\n]+)", raw)
    city = canonical_city_slug(row.get("ville") or (slug(match[2]) if match else ""))
    if not city or (match and slug(city) != slug(canonical_city_slug(slug(match[2])))):
        raise ValueError(f"Commune absente ou différente ({raw})")
    if raw and not match and slug(city) not in slug(raw) and not row.get("url_maps"):
        raise ValueError("Commune non confirmée par la fiche")
    if not raw and not row.get("url_maps") and not row.get("google_place_id"):
        raise ValueError("Localisation non confirmée, préciser URL_MAPS")
    zip_code = row.get("code_postal") or (match[1] if match else "")
    if match and zip_code != match[1]:
        raise ValueError("Code postal contradictoire")
    street = raw[:match.start()].strip(", ") if match else raw
    address = row.get("adresse") or street
    if row.get("adresse") and street and street_key(street) != street_key(address):
        raise ValueError(f"Adresse différente ({street})")
    ids = {x for x in [row.get("google_place_id"), info.get("google_id"), explicit_id(row.get("url_maps", ""))] if x}
    if len(ids) > 1:
        raise ValueError("Google Place ID différent de la fiche")
    if ids and not re.fullmatch(r"[a-zA-Z0-9_-]{10,255}", next(iter(ids))):
        raise ValueError("Google Place ID invalide, laisser vide si inconnu")
    manual = coordinates(row.get("latitude"), row.get("longitude"))
    point = manual or info.get("point")
    evidence = "saisie" if manual else "maps"
    if manual and info.get("point") and distance(manual, info["point"]) > 200:
        raise ValueError("Position fournie à plus de 200 m du point Maps")
    if not point and address:
        try:
            point = geocoder(address, city, zip_code)
            evidence = "IGN"
        except (ValueError, KeyError, TypeError, requests.RequestException):
            warnings.append("Géoplateforme indisponible")
    if not point:
        warnings.append("Coordonnées à compléter")
    category = row.get("category_string_id", "")
    if row.get("category_is_search_family", "").casefold() in {"1","oui","true","yes"}:
        category = ""
    label = normalize_identity(info.get("category", ""))
    ref = row.get("string_id") or slug(info["name"])
    obj = {"kind": kind, "source_kind": "maps", "string_id": ref, "name": info["name"], "address": address,
           "city_ref": city, "zip_code": zip_code, "source_url": info["url"],
           "review_status": "approved", "google_place_id": next(iter(ids), None),
           "category_label": LABELS.get(label, label), "category_ref": category,
           "latitude": point[0] if point else None, "longitude": point[1] if point else None,
           "coordinate_status": "verified" if point else "missing",
           "coordinate_evidence": evidence if point else ""}
    if info.get("phone"):
        obj["phone_number"] = info["phone"]
    if info.get("site"):
        obj["url_website"] = info["site"]
    if row.get("description"):
        obj["description"] = row["description"]
    if kind == "PAGE":
        if row.get("in_on_place_ref"):
            raise ValueError("IN_ON_PLACE_REF ne s’applique pas à une Page")
        obj["username"] = obj["string_id"] = row.get("username") or ref
        if row.get("email"):
            obj["email"] = row["email"]
        links = [info.get("site")] + [row.get(f"lien_{i}") for i in range(1, 9)]
        obj["links"] = list(dict.fromkeys(url for url in links if url))
        return obj, warnings
    if row.get("in_on_place_ref"):
        obj["in_on_place_ref"] = row["in_on_place_ref"]
    if kind == "EQUIPMENT":
        parent = row.get("in_on_place_ref")
        obj.update(internal_id=ref, scope_type="PLACE" if parent else "CITY", scope_ref=parent or city,
                   preserve_existing=True)
    elif info.get("days"):
        obj["days"] = info["days"]
    else:
        warnings.append(info.get("hours_warning") or "Horaires absents ou incomplets")
    return obj, warnings


def pending(sheet):
    rows = sheet.iter_rows(values_only=True)
    headers = [str(x or "").strip().lower() for x in next(rows, [])]
    if not {"nom","url_maps","url"} & set(headers):
        raise ValueError("En-tête NOM ou URL_MAPS introuvable")
    for number, values in enumerate(rows, 2):
        row = {k: str(v).strip() for k,v in zip(headers,values) if k and v is not None}
        if row.get("statut", "").lower() not in ("", "pending", "retry", "error"):
            continue
        if not row.get("url_maps") and maps_url(row.get("url", "")):
            row["url_maps"] = row["url"]
        if row.get("nom") or row.get("url_maps"):
            yield number, row


def send(obj, env, apply, post=izilife_post):
    kind = target(obj.get("kind"))
    package = {"schema_version": VERSION, "objects": [obj]}
    errors = issues(package)
    if errors or obj.get("review_status") != "approved":
        raise ValueError(", ".join(errors) or "Fiche non approuvée")
    response = post("/scraper/agentApplyLocationPackage", {
        "payload": json.dumps(approved_package(package), ensure_ascii=False),
        "dry_run": "0" if apply else "1",
    }, env, timeout=90)
    if not response.get("success") or response.get("dry_run") != (not apply):
        raise RuntimeError(response.get("error") or "Réponse BO non confirmée")
    results = response.get("results" if apply else "plan")
    if not results or len(results) != 1 or (apply and not (results[0].get("id") or results[0].get("equipment_id") or results[0].get("page_id"))):
        raise RuntimeError("Identifiant ou plan BO absent")
    expected = {"PLACE", "SHOP"} if kind == "LIEU" else {kind}
    if results[0].get("kind") not in expected:
        raise RuntimeError("Type BO différent de la cible demandée, vérifier la fiche")
    return results[0]


def save(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--file", type=Path)
    source.add_argument("--zone", help="Classeur curate_places.xlsx de la zone")
    parser.add_argument("--sheet", default="Lieux")
    parser.add_argument("--env", choices=["local","staging","prod"], default="local")
    parser.add_argument("--out", type=Path, required=True, help="Paquet JSON et rapport séparé")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true", help="Contrôler le paquet dans le BO sans écriture")
    mode.add_argument("--apply", action="store_true", help="Envoyer les lignes exploitables au BO")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--cible", "--kind", type=target, choices=sorted(TARGETS))
    for key, dest in [("city","ville"), ("name","nom"), ("url","url_maps"), ("username","username"),
                      ("category","category_string_id"), ("latitude","latitude"), ("longitude","longitude"),
                      ("google-place-id","google_place_id"), ("address","adresse")]:
        parser.add_argument("--" + key, dest=dest, default="")
    args = parser.parse_args()
    if args.out.suffix.lower() != ".json":
        parser.error("--out doit être un fichier .json")
    if args.file and args.file.suffix.lower() not in {".xlsx", ".xlsm"}:
        parser.error("--file attend un classeur .xlsx ou .xlsm")
    if args.zone or args.file:
        if any((args.nom, args.url_maps, args.cible, args.username, args.category_string_id, args.latitude,
                args.longitude, args.google_place_id, args.adresse)):
            parser.error("Avec un classeur, renseigner les identifiants et coordonnées sur chaque ligne")
        import openpyxl
        set_current_env(args.env)
        book = openpyxl.load_workbook(args.file or get_curate_file(args.zone), read_only=True, data_only=True)
        try:
            rows = list(pending(book[args.sheet]))
        finally:
            book.close()
    else:
        if not args.cible:
            parser.error("--cible obligatoire parmi LIEU, EQUIPMENT et PAGE")
        if args.username and args.cible != "PAGE":
            parser.error("--username est réservé à PAGE")
        if not args.nom and not args.url_maps:
            parser.error("Indiquer --name, --url, --zone ou --file")
        rows = [(1, {k:v for k,v in vars(args).items() if isinstance(v,str) and v})]
    if not rows:
        parser.error("Aucune ligne à traiter")
    if args.plan or args.apply:
        from location_package import load_env
        load_env()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    report = args.out.with_suffix(".report.json")
    package = {"schema_version": VERSION, "objects": []}
    log = []
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=args.headless)
        context = browser.new_context(locale="fr-FR", timezone_id="Europe/Paris")
        for number, row in rows:
            row["ville"] = row.get("ville") or args.ville
            entry = {"row":number, "input":row, "status":"review", "environment":args.env}
            log.append(entry)
            page = context.new_page()
            page.set_default_timeout(5000)
            try:
                row["cible"] = target(row.get("cible"))
                info = collect(page, row)
                entry["source"] = info
                obj, entry["warnings"] = build(row, info)
                errors = issues({"schema_version":VERSION, "objects":[obj]})
                if errors:
                    entry["draft"] = obj
                    raise ValueError(", ".join(errors))
                if any((o["kind"], o["string_id"]) == (obj["kind"], obj["string_id"]) for o in package["objects"]):
                    entry["draft"] = obj
                    raise ValueError("Référence déjà présente dans ce lot, vérifier les doublons")
                package["objects"].append(obj)
                save(args.out, package)
                if args.apply or args.plan:
                    entry["status"] = "sending" if args.apply else "plan"
                    save(report, log)
                    result = send(obj, args.env, args.apply)
                    entry["result"] = result
                    entry["status"] = ("existing" if result.get("skipped") else
                                       "created" if result.get("created") else "planned" if args.plan else "processed")
                else:
                    entry["status"] = "ready"
            except Exception as exc:
                if entry["status"] in {"sending", "plan"}:
                    entry["draft"] = package["objects"].pop()
                    save(args.out, package)
                entry["error"] = str(exc)[:500]
                entry["status"] = "review"
            finally:
                save(report, log)
                page.close()
            print(number, entry["status"], entry.get("error", ""), flush=True)
        browser.close()
    save(args.out, package)
    if any(entry["status"] == "review" for entry in log):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
