from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
import re
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit


BASE_URL = "https://leiloesbr.com.br/"


def build_seed_url(tp_hex: str) -> str:
    return f"{BASE_URL}busca_andamento.asp?pesquisa=&gbl=0&tp=|{tp_hex}|"


def build_new_auctions_url(tp_hex: str) -> str:
    return (
        f"{BASE_URL}busca_andamento.asp"
        f"?op=9&pesquisa=&ga=*&uf=*&v=126&b=0&tp=|{tp_hex}|"
    )


def compute_content_hash(
    price: Decimal | None,
    bid_count: int | None,
    state: str | None,
) -> str:
    payload = f"{price if price is not None else ''}|{bid_count if bid_count is not None else ''}|{state or ''}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def normalize_detail_url(url: str, *, base_url: str = BASE_URL) -> str:
    return urljoin(base_url, url.strip())


def parse_white_label_detail(url: str, *, base_url: str = BASE_URL) -> tuple[str, str, str]:
    absolute = normalize_detail_url(url, base_url=base_url)
    split = urlsplit(absolute)
    query = parse_qs(split.query)
    values = query.get("t")
    if not values:
        raise ValueError(f"missing detail payload in url: {url!r}")

    parts = values[0].split("|")
    if len(parts) != 4:
        raise ValueError(f"invalid detail payload in url: {url!r}")

    _, auction_house_url, auction_id, item_id = parts
    auction_house_split = urlsplit(auction_house_url)
    auction_house_base = urlunsplit(
        ("https", auction_house_split.netloc, "", "", "")
    ).rstrip("/")
    final_item_url = f"{auction_house_base}/peca.asp?Id={item_id}"
    return auction_id, item_id, final_item_url


def parse_price(value: str) -> Decimal:
    cleaned = value.replace("R$", "").replace(".", "").replace("\xa0", " ").strip()
    normalized = cleaned.replace(" ", "").replace(",", ".")
    return Decimal(normalized)


def parse_schedule_info(value: str) -> tuple[date, str, str]:
    parts = [part.strip() for part in value.split(" - ")]
    if len(parts) != 3:
        raise ValueError(f"invalid schedule info: {value!r}")
    day, month, year = [int(part) for part in parts[0].split("/")]
    return date(year, month, day), parts[1], parts[2]


def parse_bid_count(value: str) -> int:
    match = re.search(r"(\d+)", value)
    if match is None:
        raise ValueError(f"invalid bid count: {value!r}")
    return int(match.group(1))


def normalize_page_url(url: str, *, base_url: str = BASE_URL) -> str:
    absolute = urljoin(base_url, url.strip())
    split = urlsplit(absolute)
    query = parse_qs(split.query, keep_blank_values=True)
    normalized_query = urlencode(sorted(query.items()), doseq=True)
    return urlunsplit((split.scheme, split.netloc, split.path, normalized_query, ""))


def page_number_from_url(url: str) -> int:
    split = urlsplit(url)
    query = parse_qs(split.query)
    values = query.get("pag")
    if not values:
        return 1
    try:
        return int(values[0])
    except ValueError:
        return 1
