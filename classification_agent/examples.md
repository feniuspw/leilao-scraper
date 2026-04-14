# Examples

Use estes exemplos como padrão de saída. Sempre responda com o schema atual.

## Console

Entrada:
- `SONY - Playstation 2, funcionando. Sem garantias futuras.`

Saída:
```json
{
  "status": "classified",
  "category": "console",
  "subcategory": "home_console",
  "attributes_json": {
    "platform": "playstation_2",
    "media_format": null,
    "bundle_scope": null
  },
  "error_code": null,
  "reason": "console identificado"
}
```

## Jogo em cartucho

Entrada:
- `FITA STARFOX NINTENDO 1993 ANTIGO FUNCIONA`

Saída:
```json
{
  "status": "classified",
  "category": "game",
  "subcategory": "cartridge_game",
  "attributes_json": {
    "platform": "super_nintendo",
    "media_format": "cartridge",
    "bundle_scope": null
  },
  "error_code": null,
  "reason": "jogo em cartucho"
}
```

## Lote de jogos

Entrada:
- `Lote com 12 jogos de Playstation 2`

Saída:
```json
{
  "status": "classified",
  "category": "lot",
  "subcategory": "games_lot",
  "attributes_json": {
    "platform": "playstation_2",
    "media_format": null,
    "bundle_scope": "games_only"
  },
  "error_code": null,
  "reason": "lote de jogos"
}
```

## Item fora de domínio

Entrada:
- `Escultura de pássaro em vidro de Murano`

Saída:
```json
{
  "status": "error",
  "category": null,
  "subcategory": null,
  "attributes_json": {
    "platform": null,
    "media_format": null,
    "bundle_scope": null
  },
  "error_code": "non_gaming_item",
  "reason": "item fora do domínio de jogos"
}
```
