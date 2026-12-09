# Segurança das referências de distribuição externa

Base 208a10f1ae24bc03d6a5c1f2732da879f65992f0. Graphify aprovado; SOURCE_COMMIT conferido e dependências Meta Ads, WhatsApp e E-mail Marketing confirmadas no código.

## Escopo e preservação

A regra de identidade de mídia gerenciada (#892) também é aplicada às integrações que distribuem conteúdo externamente, sem criar novos módulos, telas, fluxos ou permissões. URLs externas legítimas e mídia pública pertencente à empresa continuam disponíveis. Não alterar a visibilidade dos buckets, o acervo, a publicação ou as Aprovações.

- Meta Ads: conferir referências de imagem, vídeo, carrossel e anúncios extras nos rascunhos, inclusive arte herdada do Calendário, duplicação, edição da imagem de anúncio publicado e publicação. Checagem anterior ao contexto externo e à mutação do provedor. Aprovação versionada e verificação mais estrita dos assets das propostas permanecem intactas. Não altera criativos válidos ou orçamento. Google Ads SEARCH não tem campos de mídia nesse fluxo.
- WhatsApp: checagem da mídia de cabeçalho no salvamento, teste, agendamento, processamento da fila, execução e envio nativo de template. Usa erros e transições existentes, antes de enviar. Nenhuma mudança de contatos, opt-out, conteúdo ou cadência.
- E-mail Marketing: valida URLs literais gerenciadas nos campos de remetente, blocos e HTML personalizado, inclusive na saída renderizada; revisão no salvamento, pré-envio, agendamento e processamento da campanha. Não reescreve HTML, não altera links legítimos, versão aprovada, variáveis, consentimentos ou fluxo. Campanha incompatível não é enviada; pré-envio mostra impedimento. Não altera e-mails já enviados.

A auditoria agregada de produção verificou 34 ocorrências em rascunhos Meta e 1 em campanhas de e-mail, zero incompatibilidades de pasta de empresa. Não encontrou ocorrências nas mesmas famílias nas configurações do remetente e nos rascunhos WhatsApp. É contagem de referências, não de objetos únicos. Não consultamos conteúdo de arquivos nem modificamos registros.

## Limites

O controle é de referências nas famílias conhecidas da origem configurada, não privacidade de objetos públicos nem validação universal de hosts, redirecionamentos ou URLs ofuscadas. O HTML é conferido por URLs literais (inclusive entidades HTML e URLs relativas ao protocolo), sem substituir o sanitizador existente ou garantir cobertura de todas as construções CSS/HTML. Outras automações e a classificação entre originais privados e distribuição pública deliberada exigem revisão própria. Nenhuma mudança no mecanismo de fetch de URLs externas ou nos IDs remotos. Não tornar ig-media privado indiscriminadamente.

#896 já incorporada e revisão do backend publicado confirmada pelo /health. A proteção PDF por padrão depende da configuração de produção; novo upload ainda deve ser homologado. PDFs históricos migrados e homologados. Imagens e vídeos públicos permanecem no armazenamento existente; não retirar arquivos que possam estar em uso externo.

## Validação

Oito casos sintéticos novos: formatos Meta, bloqueio no salvamento/publicação e arte herdada, guardas de WhatsApp, execução da fila, e-mail em blocos/HTML e remetente, renderização legítima e campanha existente incompatível. Suite completa do backend executada com 4025 testes, 4024 aprovados, um ignorado, zero falhas. Nenhuma chamada de publicação, envio, IA, acesso a conteúdo real ou alteração de produção. Sem migration.
