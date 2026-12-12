import { createContext } from "react";
import type { AppRoute } from "../../app/routes";

/**
 * A Mugô IA está em TODAS as telas (mesmo cérebro; a tela muda o foco da ajuda). Ficam de fora só a própria Mugô IA e
 * a página "não encontrada". Tela nova entra aqui e em SCREENS (server/services/mugo_ia.py); o teste confere os dois.
 */
export const ASSIST_SCREENS: Partial<Record<AppRoute, { label: string; suggestions: string[]; button?: string }>> = {
  briefing: { label: "Briefing", suggestions: ["Monta o briefing da próxima campanha da marca", "O que não pode faltar neste briefing para a equipe executar?"] },
  redacao: { label: "Redação", suggestions: ["Escreve 3 opções de legenda para o próximo post, no tom da marca", "Revisa o texto que vou colar aqui no tom da marca"] },
  campaigns: { label: "Social Media", suggestions: ["Sugere 5 pautas para a próxima semana com base no que está funcionando", "O que os concorrentes estão postando agora?"] },
  calendar: { label: "Calendário", suggestions: ["Quais datas comerciais vêm aí e o que postar em cada uma?", "Monta a semana de posts da próxima data comercial"] },
  whatsapp: { label: "WhatsApp", button: "Criar mensagem com a Mugô IA", suggestions: ["Cria um modelo de WhatsApp para aprovar na Meta convidando a base para a próxima campanha, com botão",
    "Cria a mensagem de acesso antecipado da Black Friday com o botão do grupo"] },
  engagement: { label: "Comentários", suggestions: ["Como responder os comentários de hoje no tom da marca?", "Que dúvidas aparecem mais nos comentários e o que postar sobre elas?"] },
  email_marketing: { label: "E-mail Marketing", button: "Criar e-mail com a Mugô IA", suggestions: ["Cria um e-mail para a próxima data comercial", "Cria um e-mail para quem não compra há 90 dias"] },
  media: { label: "Mídia On", suggestions: ["Monta uma campanha de vendas na Meta com R$ 50 por dia por 14 dias", "O que os concorrentes estão anunciando agora?"] },
  planning: { label: "Planejamento", suggestions: ["Quais objetivos e fases fazem sentido para o próximo trimestre?", "O que o mercado da marca pede nos próximos 60 dias?"] },
  production: { label: "Produção", suggestions: ["Ideias de ativação para o próximo evento da marca", "Monte o briefing da próxima produção audiovisual"] },
  home: { label: "Início", suggestions: ["O que pede atenção hoje na marca?", "Por onde eu começo esta semana?"] },
  central: { label: "Dashboard", suggestions: ["Explica os resultados do mês em poucas linhas", "O que mudou em relação ao mês passado e o que fazer?"] },
  meta: { label: "Meta", suggestions: ["O que está funcionando no Instagram e nos anúncios?", "Qual conteúdo vale impulsionar agora?"] },
  google: { label: "Google", suggestions: ["De onde vem o tráfego do site nos últimos 30 dias?", "Como está o ROAS do Google este mês?"] },
  ecommerce: { label: "E-commerce", suggestions: ["Quais produtos mais venderam nos últimos 30 dias?", "Como aumentar as vendas com o que já temos?"] },
  customers: { label: "Clientes", suggestions: ["Como está a recompra dos últimos 90 dias?", "Que ação trazer quem já comprou de volta?"] },
  customer_value: { label: "Valor do cliente", suggestions: ["O que o CAC e o LTV dizem sobre a marca?", "Como aumentar o valor de cada cliente?"] },
  origins: { label: "CRM", suggestions: ["De onde vieram as vendas deste mês?", "Qual origem merece mais investimento?"] },
  crm_carts: { label: "Carrinhos", suggestions: ["Como estão os carrinhos abandonados dos últimos 30 dias?", "Escreve a mensagem de recuperação de carrinho no tom da marca"] },
  crm_flows: { label: "Fluxos", suggestions: ["Que automação falta para a marca vender mais?", "Monta um fluxo de boas-vindas"] },
  crm_segments: { label: "Segmentos", suggestions: ["Que públicos da base vale separar agora?", "O que mandar para quem não compra há 90 dias?"] },
  capture: { label: "Captação", suggestions: ["Que oferta usar para captar contatos?", "Escreve o texto de uma página de captação"] },
  ai_actions: { label: "Ações da IA", suggestions: ["Qual destas ações eu faria primeiro?"] },
  clipping: { label: "Clipping", suggestions: ["O que saiu de importante e o que a marca deve fazer?", "Transforma as tendências de agora em 5 pautas"] },
  brand_health: { label: "Saúde da marca", suggestions: ["O que o público mais elogia e mais reclama?", "Como melhorar a saúde da marca?"] },
  benchmark: { label: "Benchmarking", suggestions: ["O que os concorrentes fazem melhor do que a gente?", "Onde está a nossa oportunidade?"] },
  intelligence: { label: "Inteligência", suggestions: ["Qual é a próxima melhor decisão para a marca?"] },
  goals: { label: "Metas", suggestions: ["Vamos bater a meta do mês?", "O que precisa mudar para chegar na meta?"] },
  social_report: { label: "Relatório", suggestions: ["Resume o mês para apresentar ao cliente", "Quais são os 3 aprendizados do período?"] },
  channels: { label: "Canais", suggestions: ["Qual canal merece mais atenção agora?"] },
  tiktok: { label: "TikTok", suggestions: ["Sugere 3 ideias de vídeo para o TikTok da marca"] },
  pinterest: { label: "Pinterest", suggestions: ["Sugere pastas e pins para a marca"] },
  linkedin: { label: "LinkedIn", suggestions: ["Escreve um post para o LinkedIn da marca"] },
  internal_approval: { label: "Aprovação interna", suggestions: ["O que revisar numa peça antes de mandar ao cliente?"] },
  final_approval: { label: "Aprovação final", suggestions: ["Como pedir um ajuste de forma clara para a equipe?"] },
  library: { label: "Biblioteca", suggestions: ["Que material da marca está faltando?"] },
  tasks: { label: "Tarefas", suggestions: ["O que é prioridade nesta semana?", "Escreve uma tarefa clara para o designer"] },
  my_tasks: { label: "Minhas tarefas", suggestions: ["Me ajuda a organizar o dia"] },
  agency_tasks: { label: "Tarefas da agência", suggestions: ["Como organizar as prioridades da semana?"] },
  brand_ai: { label: "Contexto da marca", suggestions: ["O que falta contar para a IA conhecer melhor a marca?"] },
  process_planning: { label: "Planejar", suggestions: ["O que planejar primeiro para os próximos 30 dias?"] },
  process_content: { label: "Criar conteúdo", suggestions: ["Que conteúdo criar agora?"] },
  process_campaign: { label: "Lançar campanha", suggestions: ["Qual campanha faz mais sentido lançar agora?"] },
  process_analysis: { label: "Analisar", suggestions: ["Que resultado merece atenção primeiro?"] },
  process_relationship: { label: "Relacionamento", suggestions: ["Como falar com a base nesta semana?"] },
  process_social: { label: "Redes sociais", suggestions: ["Como estão as redes da marca?"] },
  automations: { label: "Automações", suggestions: ["Que automação ajudaria a equipe agora?"] },
  integrations: { label: "Integrações", suggestions: ["O que falta conectar e o que a marca ganha com isso?"] },
  integration_health: { label: "Saúde das integrações", suggestions: ["O que checar quando uma integração para de atualizar?"] },
  users: { label: "Usuários", suggestions: ["Como organizar os acessos da equipe?"] },
  companies: { label: "Empresas", suggestions: ["O que preparar ao cadastrar uma empresa nova?"] },
  plan: { label: "Plano e implantação", suggestions: ["O que falta implantar e por onde começar?"] },
  plans_admin: { label: "Planos e cobrança", suggestions: ["Como explicar os planos para um cliente?"] },
  ai_usage: { label: "Consumo de IA", suggestions: ["Como usar melhor a IA sem desperdiçar?"] },
  intel_admin: { label: "Inteligência externa", suggestions: ["Como aproveitar melhor a pesquisa externa?"] },
  creators: { label: "Criadores", suggestions: ["Que perfil de criador combina com a marca agora?", "Monta o briefing para os criadores da próxima campanha"] },
};

/** Telas que são abas de outra usam a ajuda da principal. */
export function assistScreen(route: AppRoute): AppRoute {
  return route === "approval" ? "calendar" : route === "radar" ? "clipping" : route;
}

export type AssistValue = { screen: AppRoute; canCreate: boolean } | null;
export const MugoIAAssistContext = createContext<AssistValue>(null);
