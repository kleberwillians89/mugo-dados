# Rede Shopping — base de demonstração local

## Material preparado

A base reproduz uma organização fictícia com quatro empresas (Shopping Modelo 1–4 — Demo). A fonte editorial é o Shopping Modelo do iAgência: perfil de marca, posicionamento, tom, público, três pilares, restrições e 16 pautas fictícias. As pautas de agosto de 2026 são reaproveitadas no mês da execução, para demonstrar o calendário. São exemplos históricos adaptados, não campanhas reais; antes de uma apresentação comercial, revisar a sazonalidade.

O script `supabase/demo_seeds/rede_shopping_local.sql` usa IDs próprios e determinísticos e cria apenas a organização, quatro empresas, vínculos organizacionais, perfis, contextos, rascunhos, tarefas e eventos sintéticos. Nenhum usuário, associação de usuário, contrato comercial, integração, credencial, token, job de envio ou publicação é criado. Eventos não representam resultados de clientes reais. A base não inclui métricas externas, fotos ou dados de performance do iAgência.

## Execução segura

O seed não é uma migration. Execute somente em PostgreSQL descartável chamado `mugo_rede_shopping_demo`, previamente inicializado com as migrations do Mugoverso e os schemas de suporte. O script aborta se o nome do banco divergir ou se os IDs da demonstração já existirem. Não renomear banco existente para contornar a proteção. A operação é transacional; nenhuma conta ou acesso é concedido automaticamente.

```sh
psql -d mugo_rede_shopping_demo -v ON_ERROR_STOP=1 -f supabase/demo_seeds/rede_shopping_local.sql
```

## Validação realizada

Em PostgreSQL 17 isolado, as 220 migrations passaram em sequência com bootstrap sintético para Auth/Storage. Depois, o seed foi executado com sucesso na estrutura integral:

| Unidade | Tarefas (incluindo histórico) | Pautas em rascunho | Eventos sintéticos |
|---|---:|---:|---:|
| Modelo 1 | 36 | 16 | 28 |
| Modelo 2 | 41 | 16 | 34 |
| Modelo 3 | 46 | 16 | 39 |
| Modelo 4 | 51 | 16 | 43 |
| Total | 174 | 64 | 144 |

Zero usuários Auth, zero vínculos operacionais. O contêiner foi encerrado após o teste. A demonstração ainda não foi acessada em navegador autenticado, nem instalada em produção.

## Próximo marco

Homologar tarefas, aprovações, departamentos e Storage para o piloto comercial; preparar contas fictícias pelo Cadastro existente, em ambiente controlado, e validar o Dashboard organizacional com elas. Não ativar as flags de organização para clientes reais enquanto as operações não forem homologadas. A incorporação de indicadores consolidados de performance é uma entrega distinta. Para publicação da demo, adaptar e revisar o seed de implantação e usar autorização explícita; este seed local permanece isolado.
