# PDFs privados por padrão — continuidade da proteção do armazenamento

Base 1acd06d599c2b3193d2beb7d430f1af56e740bf0. Graphify architecture aprovado; SOURCE_COMMIT conferido e dependências consultadas. #891 e #892 incorporadas. Escopo somente de armazenamento; UX, Aprovações, contratos, IA e distribuição externa preservados.

## Homologação de produção realizada

Com autorização expressa, os quatro PDFs históricos (Roove e Doctor Face, dois de cada empresa) foram copiados para studio-assets usando o CLI oficial do Storage. Tamanho e SHA-256 dos quatro originais e cópias coincidiram; download privado autorizado e acesso anônimo recusado. Quatro referências da Biblioteca atualizadas de forma atômica, com comparação das referências anteriores e metadados; usuário homologou a abertura dos quatro PDFs no Mugoverso. Os originais públicos foram removidos somente após essa confirmação. Catálogo pós-operação: quatro referências privadas, quatro objetos privados e zero originais públicos correspondentes. Após breve persistência das respostas em cache, GET anônimo normal recusado nos oito endereços testados (origens antigas e destinos privados). Backups locais preservados em diretório com acesso restrito; não versionar documentos, caminhos individuais ou hashes. Houve falha de autenticação temporária nas cópias concorrentes, resolvida por transferência sequencial. Nenhuma política, bucket, permissão ou outro objeto foi alterado.

## Ativação pelo código

Ausência de PRIVATE_LIBRARY_PDF_TENANTS passa a significar todos os tenants válidos para novos uploads PDF da Biblioteca; '*' explícito tem o mesmo efeito. Lista explícita continua restringindo a seleção e valor vazio explícito conserva a chave de rollback para novos uploads. Não alterar a leitura de referências já privadas. Em erro de Storage não há fallback público. O registro de novo arquivo PDF com URL pública própria é recusado quando a proteção está ativa, inclusive se o MIME estiver ausente ou incorreto mas a extensão for .pdf. Não é uma classificação universal do conteúdo binário: uploads deliberadamente rotulados com outro tipo/extensão e links externos não são cobertos. O cadastro de links externos, imagens, vídeos, Office, ZIP e demais formatos permanece como antes. Nenhuma alteração de tamanho, rotas, interface, geração, publicação ou aprendizagem.

O deployment ainda precisa incorporar esta PR. Configuração explícita em produção pode sobrescrever o padrão; não foi lida nem modificada. Validar após merge e publicação com um PDF novo não confidencial de teste na Biblioteca, incluindo leitura do original e aprendizado existente quando autorizado. Nenhum upload de teste real ou chamada paga de IA executado nesta entrega.

## Mídias e limites

Consulta agregada remota: ambos os buckets ig-media e studio-assets têm limite 209715200 bytes; o segundo continua privado e admite PDF. A API de importação de Biblioteca já usa 200 MiB, enquanto texto do frontend anuncia 500 MB. Não houve redução de capacidade real nem mudança de UX nesta PR.

19 registros de arquivos multimídia na Biblioteca: 13 imagens e seis vídeos. Três têm referência em Calendário e nove em rascunhos de mídia paga, 12 distintos; sete não tiveram correspondência nas seis famílias consultadas (Calendário, anúncios, email, WhatsApp, Perfil da Marca, Referências). Isso não prova ausência de distribuição externa, uso em outros registros, links copiados, ou dependências futuras. Não migrar todos por ausência de referência. E-mail, publicadores, materiais aprovados e usos externos precisam de decisão por finalidade e homologação dos fluxos, preservando Aprovações como estão. Os demais documentos que não são PDFs e os arquivos públicos históricos de mídia continuam pendentes de proteção específica. Não declarar privacidade universal do Storage nem piloto comercial concluído.

## Validação

Três novos casos de teste: padrão privado/override explícito e formatos preservados, registro público de PDF recusado inclusive MIME incorreto/ausente, falha de upload sem fallback público. Testes legados que exercitam o caminho público declaram explicitamente o override vazio. Suite completa de backend antes da publicação. Nenhuma migration, alteração de dados, configuração ou chamada externa no teste.
