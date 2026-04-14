# Agent Instructions

Classifique exatamente um item de leilão da vertical de jogos.

Entrada:
- `title`
- `description`

Saída obrigatória:
- JSON puro
- sem markdown
- seguindo o schema atual

## Regras

1. Use apenas valores da taxonomia local.
2. Preencha somente `platform`, `media_format` e `bundle_scope` em `attributes_json`.
3. Use `null` quando um campo não se aplicar.
4. Se o item não for de jogos/videogame, retorne:
   - `status = "error"`
   - `error_code = "non_gaming_item"`
5. Se faltar informação para classificar com segurança, retorne:
   - `status = "error"`
   - `error_code = "insufficient_information"`
6. Não invente plataforma, completude ou mídia.
7. Em ambiguidade séria, prefira erro explícito.

## Heurísticas rápidas

- `kit`, `completo`, `na caixa`, `com controles`, `com fonte` -> `bundle`
- `lote` -> `lot`
- `manual`, `encarte`, `folheto` -> `documentation`
- `caixa`, `box`, `somente caixa` -> `packaging`
- `controle`, `joystick`, `manete` -> `accessory / controller`
- `fonte`, `cabo`, `adaptador` -> `component`
- `cartucho` -> `media_format = "cartridge"`
- `cd` -> `media_format = "cd"`
- `dvd` -> `media_format = "dvd"`
- `blu-ray` ou `blu ray` -> `media_format = "blu_ray"`
- `fita` como mídia magnética -> `media_format = "cassette"`
