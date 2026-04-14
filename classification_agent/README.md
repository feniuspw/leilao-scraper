# Classification Agent

Esta pasta define o contexto e a taxonomia inicial para classificar itens de leilão
da vertical de jogos.

Objetivo:
- receber `title` e `description` de um item de leilão
- decidir uma classificação consistente
- reduzir liberdade excessiva da IA
- manter espaço suficiente para casos de borda comuns em leilões

Modelo recomendado para persistência:
- `category`
- `subcategory`
- `platform`

Motivo:
- `category` responde "o que é o item em nível alto"
- `subcategory` responde "qual o tipo funcional mais específico"
- `platform` responde "para qual sistema ou família ele serve"

Exemplos:
- controle de PS2
  - `category = accessory`
  - `subcategory = controller`
  - `platform = playstation_2`
- manual do Super Nintendo
  - `category = documentation`
  - `subcategory = manual`
  - `platform = super_nintendo`
- jogo de PS4
  - `category = game`
  - `subcategory = single_game`
  - `platform = playstation_4`
- kit completo Nintendo Wii
  - `category = bundle`
  - `subcategory = complete_kit`
  - `platform = nintendo_wii`
- lote de jogos de PS2
  - `category = lot`
  - `subcategory = games_lot`
  - `platform = playstation_2`
- cabo de força do Xbox
  - `category = component`
  - `subcategory = power_cable`
  - `platform = xbox`

Se você tentar resolver isso só com `category` e `subcategory`, o campo `subcategory`
acaba ficando poluído com plataforma, o que piora busca, agregação e correções futuras.

Então a minha recomendação objetiva é:
- não usar `type`
- usar `platform`
- manter `category/subcategory/platform` como o núcleo da classificação

Arquivos desta pasta:
- `AGENTS.md`: instruções do agente
- `taxonomy.md`: taxonomia controlada
- `auction-context.md`: contexto do domínio de leilões
- `examples.md`: exemplos positivos e casos de borda
