# Rede Shopping — duas unidades

## Material preparado

A organização **Rede Shopping** possui somente **Shopping 1** e **Shopping 2**. A fonte editorial é o Shopping Modelo do iAgência (agosto/2026), adaptada para demonstrar perfil de marca, contexto estratégico, público, pilares editoriais, calendário e fluxo de aprovação. As pautas são exemplos fictícios, não campanhas em andamento; revisar sazonalidade antes de uma apresentação comercial.

| Unidade | Tarefas (incluindo histórico) | Pautas em rascunho | Eventos sintéticos |
|---|---:|---:|---:|
| Shopping 1 | 36 | 16 | 28 |
| Shopping 2 | 41 | 16 | 34 |
| Total | 77 | 32 | 62 |

Não existem contas, vínculos operacionais, contratos comerciais, conexões de provedores, credenciais, envios, publicações nem indicadores de performance reais neste material.

## Infraestrutura e publicação

A pedido do responsável, não contratar outro Supabase ou serviço recorrente. A demonstração será uma organização no projeto mugo-dados existente. A carteira da organização Mugô deverá excluir os IDs da Rede Shopping. Preservar clientes e permissões atuais.

IDs reservados: `demo-rede-shopping-1`, `demo-rede-shopping-2`; organização `9e5a0000-0000-4000-8000-000000000001`. A proteção usa apenas esses dois IDs, sem afetar outros clientes, inclusive Pace. O interruptor de IA permanece desligado para esses IDs, inclusive com a IA da plataforma ligada. Os jobs revisados de aprendizado, relatórios, estratégia mensal, clipping, contexto, histórico, avisos, sincronização por conexões, saúde da marca e resumo semanal ignoram as unidades. O envio de notificação de tarefa pelo remetente compartilhado é bloqueado. Não cadastrar conexões, contatos de envio ou automações para essas unidades; as proteções desta entrega não certificam todos os fluxos operacionais nem permitem concluir que todos os custos manuais estão bloqueados.

A fundação 000228 e o Dashboard 000230 já estão na base principal. A consulta de produção (somente leitura) confirmou 12 clientes, nenhum conflito com os dois IDs/nomes ou a organização. A visibilidade segue as regras existentes: administradores globais e administradores legados de agência já têm acesso global a empresas ativas; nenhum outro vínculo será criado pelo seed. Antes da publicação, validar esse escopo com o responsável e manter a lista de organizações do piloto restrita à Rede Shopping. Não conceder acesso financeiro ou operacional adicional. Não ativar operação, first-access waiver, IA financeira ou outras flags. A #922 financeira permanece separada em draft.

Ordem: merge das proteções após CI verde; confirmar que o backend publicado e a main utilizada pelos jobs incluem a mudança; preparar transação de implantação específica para o projeto principal, com verificação de colisões e invariantes dos clientes existentes; cadastrar os dois shoppings sem contas nem integrações; ativar apenas a visão gerencial do piloto e homologar usando acessos já autorizados. A criação de usuários fictícios para o aceite completo permanece pendente. O seed local abaixo não é um script de produção.

## Execução local e validação

`supabase/demo_seeds/rede_shopping_local.sql` é um seed exclusivo de PostgreSQL descartável chamado `mugo_rede_shopping_demo`, não uma migration. O script aborta em outro banco ou se houver registros pré-existentes com os IDs reservados. Não remover nem contornar essa proteção.

```sh
psql -d mugo_rede_shopping_demo -v ON_ERROR_STOP=1 -f supabase/demo_seeds/rede_shopping_local.sql
```

Em PostgreSQL 17 isolado, as 220 migrations foram executadas com bootstrap sintético de Auth e Storage. O seed de duas unidades passou e os totais acima foram confirmados: zero usuários Auth, zero vínculos de clientes e zero conexões de integração. O contêiner de validação foi encerrado. Quatro testes específicos de proteção da demo e a suíte de interruptor de IA passaram. A prévia antiga no Mac não foi alterada e ainda contém quatro unidades sem contas de homologação. Nenhum dado foi gravado em produção.
