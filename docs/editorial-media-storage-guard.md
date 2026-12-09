# Segurança das referências de mídia e homologação local do Storage

Base: 1b6020f0bab6b98d10fcc1cbb8bae8e61e94411b (#891 incorporada). Graphify architecture aprovado, SOURCE_COMMIT conferido e dependências confirmadas no código. Diretriz: nenhuma mudança na UX, fluxo de Aprovações, estrutura comercial, arquivos existentes ou aprendizado da marca.

## Homologação real local do mecanismo de armazenamento privado

Na instância Supabase local do Mac (Storage API v1.54.1), foi criado um bucket privado exclusivo e efêmero, com MIME application/pdf e limite equivalente ao studio-assets. Catálogo local: nenhuma política permissiva de storage.objects. Usado apenas um PDF sintético, com credenciais locais dentro do serviço, sem imprimir valores, sem credenciais ou dados de produção.

Passaram: criação do bucket; obtenção e formato do upload assinado; upload real; recusa do endpoint público sem credencial, da leitura autenticada com chave anon e da assinatura com chave anon; leitura autenticada pelo servidor com comparação de bytes; assinatura individual e forma da resposta signedURL; leitura pelo link assinado sem sessão com comparação de bytes; assinatura em lote e forma da resposta; recusa de reutilização do token para caminho de outra empresa. API confirmou HTTP 200 nas operações autorizadas e HTTP 400 nas recusas. Remoção do único objeto sintético e do bucket exclusivo retornou HTTP 200/200.

Isso verifica o contrato real da API do Storage empregado pela #891, complementando seus testes simulados. Não constitui homologação end-to-end de navegador, login real, IA, OCR, Drive ou Canva. Não altera configuração remota nem habilita a flag PRIVATE_LIBRARY_PDF_TENANTS. Antes da ativação, confirmar o limite global de upload: a Biblioteca atualmente oferece até 500 MB, enquanto studio-assets está configurado para 200 MiB. Resolver essa diferença sem reduzir silenciosamente a capacidade existente.

## Guarda de referências

Auditoria agregada de produção (somente metadados das pautas não excluídas): 122 URLs studio-art e 3 studio-library na origem configurada, todas com pasta da empresa correspondente; 42 URLs externas/outras; nenhuma capa de Reels classificada. Nenhum conteúdo de arquivo foi lido e nenhum registro foi alterado.

Novo validador comum impede vincular a uma empresa arquivos pertencentes a outra nas famílias conhecidas do bucket gerenciado: studio-art, studio-library, studio-refs, clients, ig-publish, creator-kits; também considera a pasta hex do bucket email-marketing-images. Trata acesso direto e transformação de imagem, rejeita caminhos ambíguos e referências internas privadas/assinadas que não devem ser persistidas como links de publicação. As URLs legítimas externas (Drive, Canva etc.) e namespaces públicos compartilhados/não classificados permanecem com o comportamento existente. Não é verificação universal da titularidade de links externos, aliases de outros hosts ou origens de conteúdo.

Aplicação em criação, edição e importação de pautas, capas de Reels, novos links da Biblioteca e Referências. Upload de arte não normaliza IDs ambíguos para o mesmo diretório. Revalidação da mídia persistida imediatamente antes da publicação agendada (inclusive TikTok nesse dispatcher). No link público de Aprovação, uma referência interna incompatível não é devolvida, sem modificar o registro nem as decisões. Resposta de visualização do link de Aprovação com Cache-Control private, no-store. Nenhuma alteração na tela, no token de aprovação, na validade de 14 dias, nas notificações, na revisão ou nos status legítimos.

## Limites e critério de encerramento

Não confundir validação de referência com privacidade do objeto. Quem possui URL de arquivo público ainda pode acessá-lo fora da plataforma. Os arquivos públicos históricos não foram migrados, as URLs existentes não foram revogadas e nenhum bucket foi alterado em produção. A mesma função de upload de artes também é utilizada por Meta Creative Studio, WhatsApp Bulk e capas de Reels; conversões e publicadores dependem de URLs acessíveis às integrações. Não trocar globalmente a visibilidade de ig-media. A proteção completa requer distinguir arquivos privados de trabalho e distribuição externa deliberada, verificar consumidores e dependências, homologar com tenant fictício, migrar com backup/verificação e só então revogar origens públicas indevidas mediante autorização. E-mails enviados e links externos de Aprovação não podem quebrar. Não registrar tokens temporários em dados persistidos.

O piloto comercial continua desativado. Sem migration, novos serviços, consumo real de IA ou acesso ao conteúdo de clientes. Oito novos testes backend: validação, caminhos, upload, criação/edição/importação, carrossel/capa, Biblioteca/Referências, resposta de Aprovação e bloqueio antes do publicador. Suite completa antes de publicar.
