from __future__ import annotations

import sys
from pathlib import Path

from app.repositories.categorias import Categoria
from app.scrapers.normalizers import build_new_auctions_url, build_seed_url


PROJECT_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = Path(__file__).parent / "fixtures"
TEST_CATEGORIA = Categoria(
    id=1,
    source="leiloesbr",
    segmento="Games",
    nome="Video Games",
    slug="games__video-games",
    tp_hex="566964656F2047616D6573",
    enabled=True,
    priority=100,
)
TEST_SEED_URL = build_seed_url(TEST_CATEGORIA.tp_hex)
TEST_NEW_AUCTIONS_URL = build_new_auctions_url(TEST_CATEGORIA.tp_hex)

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
