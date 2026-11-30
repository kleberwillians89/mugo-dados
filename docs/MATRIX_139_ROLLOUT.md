# Regularização controlada da matriz

A migration histórica `20270126_000139_content_matrix_continuity.sql` adiciona campos e histórico de aprovação. A ausência informada no ambiente remoto deve ser reconfirmada com o preflight de leitura `supabase/preflight/20270126_000139_content_matrix_continuity.sql`, incluindo o ledger e as definições existentes. O prefixo de data pode ser compartilhado por outras migrations históricas: não deduzir a aplicação individual apenas da presença da versão no ledger.

Antes de qualquer intervenção, comparar schema, constraints, índices, políticas e privilégios efetivos com o SQL histórico, avaliar dependências e garantir backup e plano de reversão. Validar o procedimento no clone isolado de um schema representativo; uma execução sobre tabelas mínimas em PostgreSQL 17 não substitui essa validação. A definição e registro de uma correção aditiva compatível exigem revisão e autorização específicas. Não reparar ledger, reaplicar arquivos históricos indiscriminadamente nem apagar registros de aprovação.

Validação local: PostgreSQL 17.12 isolado, com migrations 000050, 000084, 000086, 000090 e 000101, mais a coluna `weeks` prevista pela 000102; uma matriz preexistente permaneceu após a 000139 e aceitou vínculo de briefing e evento de aprovação. RLS ficou habilitado e `authenticated` sem SELECT direto nos eventos. Esta amostra não reproduz todas as migrations posteriores nem comprova o schema remoto completo.

Depois de uma implantação autorizada, verificar campos, índices, RLS, privilégios e histórico de aprovação por tenant; testar envio, comentário, decisão e preservação do histórico sem disparar publicação externa. Registrar os resultados e interromper se houver divergência.
