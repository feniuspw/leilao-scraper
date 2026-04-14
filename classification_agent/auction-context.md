# Auction Context

Leilões de jogos têm peculiaridades que afetam a classificação:

1. O título pode ser truncado na listagem, mas a página da peça costuma ter descrição melhor.
2. O vendedor pode cadastrar o item na categoria errada.
3. Pode haver lotes mistos com itens de plataformas diferentes.
4. Pode haver kits incompletos descritos como "kit", "lote" ou "console com acessórios".
5. Pode haver itens não relacionados a jogos dentro da vertical errada.
6. Marcas e plataformas aparecem misturadas:
   - "Sony Playstation 2"
   - "Nintendo Wii"
   - "Xbox com controle"
7. Muitos itens usam português informal e abreviações:
   - `PS2`, `PS3`, `SNES`, `N64`, `GC`, `Wii`, `3DS`
8. Estado de conservação não muda a classe principal:
   - funcionando
   - não testado
   - sem garantia
   - no estado
9. "Na caixa" não significa necessariamente kit completo.
10. "Lote" é um forte indício operacional e deve ser respeitado.

## Estratégia

- classifique pelo objeto principal, não pelo marketing do texto
- quando houver lote, trate como lote
- quando houver kit, decida entre `complete_kit` e `partial_kit`
- quando houver item fora de domínio, use `other / non_gaming_item`

## Casos de erro esperados

- vidro, arte, eletrônicos ou antiguidades lançados em jogos por erro humano
- acessórios genéricos sem plataforma clara
- descrições vagas como "item antigo de videogame"

Nesses casos:
- use a taxonomia mais segura
- marque `needs_review = true` quando a confiança ficar baixa
