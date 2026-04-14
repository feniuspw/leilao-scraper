from __future__ import annotations

from pathlib import Path


def build_classification_prompt(*, agent_dir: str | Path, title: str, description: str | None) -> str:
    agent_dir_path = Path(agent_dir)
    description_text = description or ""
    taxonomy_path = agent_dir_path / "taxonomy.md"
    examples_path = agent_dir_path / "examples.md"
    taxonomy = taxonomy_path.read_text(encoding="utf-8") if taxonomy_path.exists() else ""
    examples = examples_path.read_text(encoding="utf-8") if examples_path.exists() else ""
    return (
        "Classifique exatamente um item de leilão da vertical de jogos.\n\n"
        "Regras obrigatórias:\n"
        "- responda com JSON puro, sem markdown\n"
        "- siga estritamente o schema fornecido\n"
        "- `category` e `subcategory` devem vir da taxonomia local\n"
        "- use apenas categorias e subcategorias previstas na taxonomia local\n"
        "- use apenas estes campos estruturais em `attributes_json`: "
        "`platform`, `media_format`, `bundle_scope`\n"
        "- se um campo não se aplicar, retorne `null`\n"
        "- não escreva texto livre em `attributes_json`\n"
        "- se a plataforma for identificável, grave em `attributes_json.platform`\n"
        '- se o item não for de jogos ou videogame, retorne `status = "error"` e '
        '`error_code = "non_gaming_item"`\n'
        '- se a informação for insuficiente para uma classificação segura, retorne '
        '`status = "error"` e `error_code = "insufficient_information"`\n'
        "- não invente dados\n\n"
        "Taxonomia local:\n"
        f"{taxonomy}\n\n"
        "Exemplos válidos:\n"
        f"{examples}\n\n"
        "Antes de responder, cheque se a combinação categoria/subcategoria é válida.\n\n"
        f"Campos do item:\n- title: {title!r}\n- description: {description_text!r}\n"
    )


def build_batch_classification_prompt(*, agent_dir: str | Path, items: list[dict[str, str | int | None]]) -> str:
    agent_dir_path = Path(agent_dir)
    taxonomy_path = agent_dir_path / "taxonomy.md"
    examples_path = agent_dir_path / "examples.md"
    taxonomy = taxonomy_path.read_text(encoding="utf-8") if taxonomy_path.exists() else ""
    examples = examples_path.read_text(encoding="utf-8") if examples_path.exists() else ""
    item_lines = []
    for item in items:
        item_lines.append(
            f"- item_db_id: {item['item_db_id']}\n"
            f"  title: {item['title']!r}\n"
            f"  description: {((item.get('description') or ''))!r}"
        )
    count = len(items)
    return (
        "Classifique itens de leilão da vertical de jogos.\n\n"
        f"Você receberá exatamente {count} itens e deve retornar exatamente {count} classificações.\n"
        "Cada classificação deve corresponder a um item de entrada e repetir o mesmo `item_db_id`.\n\n"
        "Regras obrigatórias:\n"
        "- responda com JSON puro, sem markdown\n"
        "- responda com um array JSON, nunca com objeto único\n"
        f"- o array final deve ter exatamente {count} objetos\n"
        "- cada objeto deve conter: `item_db_id`, `status`, `category`, `subcategory`, `attributes_json`, `error_code`, `reason`\n"
        "- não omita nenhum item\n"
        "- não duplique nenhum item\n"
        "- não altere `item_db_id`\n"
        "- siga estritamente o schema de classificação já usado no projeto\n"
        "- `category` e `subcategory` devem vir da taxonomia local\n"
        "- use apenas estes campos estruturais em `attributes_json`: `platform`, `media_format`, `bundle_scope`\n"
        "- se um campo não se aplicar, retorne `null`\n"
        "- não escreva texto livre em `attributes_json`\n"
        "- se a plataforma for identificável, grave em `attributes_json.platform`\n"
        '- se o item não for de jogos ou videogame, retorne `status = "error"` e `error_code = "non_gaming_item"`\n'
        '- se a informação for insuficiente para uma classificação segura, retorne `status = "error"` e `error_code = "insufficient_information"`\n'
        "- não invente dados\n\n"
        "Taxonomia local:\n"
        f"{taxonomy}\n\n"
        "Exemplos válidos:\n"
        f"{examples}\n\n"
        "Antes de responder, cheque se a combinação categoria/subcategoria é válida para cada item.\n\n"
        "Itens para classificar:\n"
        f"{chr(10).join(item_lines)}\n"
    )
