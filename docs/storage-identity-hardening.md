# Proteção do armazenamento — identidade dos arquivos internos

Diretriz aprovada: manter Biblioteca e Aprovações como estão, inclusive alimentação automática do conhecimento da marca, estrutura comercial, UX e fluxos. Somente segurança. Base 40f3756cf3a2b860a4f059dcb9dc6a754468fba5, Graphify e SOURCE_COMMIT conferidos. Dependências verificadas no código.

## Auditoria de metadados (somente leitura)

- ig-media: público, 713 objetos (272 studio-art, 24 studio-library, 36 creators, 381 outros). email-marketing-images: público, 1 objeto. studio-assets: privado, vazio.
- RLS ativo em storage.objects e storage.buckets; as políticas existentes de storage são restritivas para gravação direta em email-marketing-images. Não há políticas permissivas de objetos no catálogo consultado. Bucket público não exige autorização do usuário para download pela URL.
- studio_library e studio_references: RLS ativo, sem SELECT anon/authenticated. studio_assets e studio_calendar_item_assets protegidos pela guarda 000221.
- 12/12 IDs de empresas seguem a convenção segura de pastas. 23/23 registros arquivo da Biblioteca possuem URL no origin padrão do projeto, bucket ig-media, pasta exata da empresa e nome simples compatível. Consultas agregadas, sem baixar arquivos ou inspecionar seu conteúdo.

## Correção preparatória

O reconhecimento anterior de arquivos da Biblioteca e de artes de Referências usava substring da URL. O novo validador puro compara HTTPS, origin configurado em SUPABASE_URL, bucket IG_MEDIA_BUCKET, prefixo de serviço, identificador exato do tenant e nome simples. Rejeita redirecionamentos embutidos, caminhos ambíguos, credenciais, parâmetros, fragmentos e URLs de outros projetos. Não normaliza IDs distintos para a mesma pasta ao assinar uploads nesses dois serviços. Não exige UUID no nome dos arquivos legados. Configuração ausente falha fechada. Links externos legítimos continuam sendo links.

A leitura automática da Biblioteca valida novamente a identidade e usa somente a URL canônica, sem seguir redirects, aceitando HTTP 200 e mantendo limite de bytes. O fluxo de conhecimento não muda. O mesmo validador utilizado pela Biblioteca já é consumido por email_brand_look. Não muda URLs persistidas, arquivos existentes, publicadores, chamadas de IA, interface, aprovações, ou contratos.

## Limite e continuidade

Esta correção NÃO torna privados os objetos do bucket público. Quem já possui uma URL pública ainda pode acessá-la. Não alterar public=true no bucket compartilhado nem mover arquivos antes de homologar todos os consumidores: Biblioteca (inclusive Drive/Canva e leitura automática), Referências, artes e prévias de Aprovações, logo de relatório, E-mail Marketing (imagens já enviadas), importação e publicação Meta/Google/Instagram e demais referências ao bucket. Separar origem privada de distribuição pública deliberada; usar acesso assinado temporário/autorizado no consumo e publicação controlada quando necessário. Links assinados são credenciais de posse até expirar; não gravá-los como referência permanente. Revisar integridade de referências de artes, upload e demais origens em etapa própria. Confirmar todos os fluxos em homologação antes de revogar o acesso público antigo, com plano de reversão e preservação integral do acervo. Nenhum bucket, política, arquivo, linha de cliente ou configuração alterado remotamente. Nenhuma migration ou ativação.

## Validação

Seis novos testes de unidade e integração simulada (origem/tenant/bucket, links legítimos, gravação e leitura recusadas, IDs ambíguos e leitura sem redirect/limite). Onze testes pytest de Referências executados separadamente; suíte completa unittest executada antes da publicação. Sem rede externa nas simulações e sem consumo de IA.
