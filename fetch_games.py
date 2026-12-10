import json
from datetime import datetime, timezone

import requests

def parse_iso_date(value):
    # Epic timestamps use a 'Z' suffix, which datetime.fromisoformat
    # only understands natively on Python 3.11+.
    if not isinstance(value, str):
        return None
    if not value:
        return None
    try:
        if value.endswith(('Z', 'z')):
            value = value[:-1] + '+00:00'
        dt = datetime.fromisoformat(value)
    except (ValueError, TypeError, AttributeError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt

def pick_image(game):
    # Prefer wide banner art; fall back to the first image that has a URL.
    if not isinstance(game, dict):
        return None
    images = game.get('keyImages')
    if not isinstance(images, list):
        return None
    dict_images = [img for img in images if isinstance(img, dict)]
    ordered = ([img for img in dict_images if img.get('type') == 'OfferImageWide'] +
               [img for img in dict_images if img.get('type') != 'OfferImageWide'])
    for img in ordered:
        url = img.get('url')
        if isinstance(url, str) and url:
            return url
    return None

def fetch_free_games():
    # Epic's internal public endpoint for store promotions

    url = "https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions"

    response = requests.get(url, timeout=30)
    response.raise_for_status()

    data = response.json()

    # Traverse the envelope safely; fail before any write if it is
    # missing or malformed so the existing games.json stays untouched.
    level = data
    for key in ('data', 'Catalog', 'searchStore'):
        if not isinstance(level, dict) or not isinstance(level.get(key), dict):
            raise RuntimeError(
                "unexpected Epic payload envelope: missing or invalid '%s'" % key
            )
        level = level[key]
    elements = level.get('elements')
    if not isinstance(elements, list):
        raise RuntimeError(
            "unexpected Epic payload envelope: 'elements' is not a list"
        )

    now = datetime.now(timezone.utc)
    free_games = []
    skipped = 0

    print("Elements seen: %d" % len(elements))

    for game in elements:
        if not isinstance(game, dict):
            print("Skipping element: expected dict, got %s" % type(game).__name__)
            skipped += 1
            continue

        price_obj = game.get('price')
        if not isinstance(price_obj, dict):
            print("Skipping element: missing or invalid 'price'")
            skipped += 1
            continue
        total_price = price_obj.get('totalPrice')
        if not isinstance(total_price, dict):
            print("Skipping element: missing or invalid 'totalPrice'")
            skipped += 1
            continue

        # discountPrice == 0 means it is currently 100% off. Accept only
        # a real number equal to 0 (reject bool, strings, and None).
        discount_price = total_price.get('discountPrice')
        if isinstance(discount_price, bool) or not isinstance(discount_price, (int, float)) or discount_price != 0:
            skipped += 1
            continue

        title = game.get('title')
        if not isinstance(title, str) or not title.strip():
            print("Skipping element: missing or empty 'title'")
            skipped += 1
            continue

        description = game.get('description')
        if not isinstance(description, str):
            description = ''

        # Only accept a promotion whose own start/end dates cover "right now"
        # so past or upcoming offers never leak into the site data. When
        # several windows are active, the latest end date wins regardless
        # of the order Epic returns them in.
        ends = []
        promotions = game.get('promotions')
        if isinstance(promotions, dict):
            windows = promotions.get('promotionalOffers')
            if isinstance(windows, list):
                for window in windows:
                    if not isinstance(window, dict):
                        print("Skipping promotion window: expected dict")
                        continue
                    offers = window.get('promotionalOffers')
                    if not isinstance(offers, list):
                        print("Skipping promotion window: 'promotionalOffers' is not a list")
                        continue
                    for offer in offers:
                        if not isinstance(offer, dict):
                            print("Skipping promotion offer: expected dict")
                            continue
                        start = parse_iso_date(offer.get('startDate'))
                        end = parse_iso_date(offer.get('endDate'))
                        if start and end and start <= now < end:
                            ends.append(end)

        active_end = max(ends) if ends else None

        if active_end is None:
            skipped += 1
            continue

        free_games.append({
            "title": title,
            "description": description,
            "image": pick_image(game),
            "expiryDate": active_end.isoformat().replace('+00:00', 'Z')
        })

    print("Games written: %d" % len(free_games))
    print("Skipped: %d" % skipped)

    if not free_games:
        raise SystemExit("no free games found; refusing to overwrite games.json")

    #put data to json file to update static site
    with open('games.json', 'w') as f:
        json.dump(free_games, f, indent=4)

if __name__ == "__main__":
    fetch_free_games()
