import type { MouseEvent as ReactMouseEvent } from "react";
import { ArrowRight, CheckCircle2, HeartHandshake, Megaphone, Newspaper, PenLine, Share2, ShoppingCart, Target } from "lucide-react";
import WorkKanban from "../components/shell/WorkKanban";
import MyTasksButton from "../components/shell/MyTasksButton";
import MugoNoticed from "../components/shell/MugoNoticed";
import { getActiveClientName } from "../app/activeClient";
import { getPathForRoute, type AppRoute } from "../app/routes";
import Shell from "../components/Shell";
import PageHeader from "../components/data/PageHeader";
import "../styles/process-entry.css";

type Props = {
  canView: (route: AppRoute) => boolean; onOpen: (route: AppRoute) => void;
  /** Abre um alerta da Mugô IA na empresa dele (a equipe vê alertas de todas as empresas). */
  onOpenIn?: (clientId: string, route: AppRoute) => void;
  pilotClientId?: string;
  pilotUserId?: string;
};

const ACTIONS: { title: string; description: string; route: AppRoute; icon: typeof Target }[] = [
  { title: "Planejar", description: "Definir objetivos e ações.", route: "process_planning", icon: Target },
  { title: "Criar conteúdo", description: "Produzir e publicar.", route: "process_content", icon: PenLine },
  { title: "Mídia On", description: "Crie e acompanhe campanhas de mídia paga.", route: "media", icon: Megaphone },
  { title: "Relacionamento", description: "E-mail, WhatsApp, captação e comentários.", route: "process_relationship", icon: HeartHandshake },
];

const INFORMATION: Pick<(typeof ACTIONS)[number], "title" | "route" | "icon">[] = [
  { title: "CRM", route: "process_analysis", icon: ShoppingCart },
  { title: "Clipping", route: "clipping", icon: Newspaper },
  { title: "Redes sociais", route: "process_social", icon: Share2 },
];

export default function Home({ canView, onOpen, onOpenIn, pilotClientId, pilotUserId }: Props) {
  const actions = ACTIONS.filter((action) => canView(action.route));
  const information = INFORMATION.filter((item) => canView(item.route));
  // Atalhos de aprovação ao lado do Kanban, conforme a permissão de cada pessoa.
  const approvals = [
    canView("internal_approval") ? { label: "Aprovação Interna", route: "internal_approval" as AppRoute } : null,
    canView("final_approval") ? { label: "Aprovação Final", route: "final_approval" as AppRoute } : null,
  ].filter((item): item is { label: string; route: AppRoute } => Boolean(item));

  function open(event: ReactMouseEvent<HTMLAnchorElement>, route: AppRoute) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    onOpen(route);
  }

  return <Shell title="Início" variant="editorial"><div className="ds-page processHomePage">
    <PageHeader company={getActiveClientName() || "empresa"} title="O que vamos fazer hoje?" back={false} />
    <MugoNoticed home pilotClientId={pilotClientId} pilotUserId={pilotUserId} onOpen={(clientId, route) => (onOpenIn ? onOpenIn(clientId, route) : onOpen(route))} />
    <section className="processHomeWork" aria-labelledby="home-work-title">
      <h2 id="home-work-title">Trabalho e aprovações</h2>
      {canView("my_tasks") ? <MyTasksButton showCount={false} onOpen={() => onOpen("my_tasks")} /> : null}
      <WorkKanban place="home" />
      {approvals.length ? <nav className="processApprovals" aria-label="Aprovações">
        <CheckCircle2 size={17} aria-hidden="true" />
        {approvals.map((item) => <a key={item.route} href={getPathForRoute(item.route)} onClick={(event) => open(event, item.route)}>{item.label}<ArrowRight size={15} aria-hidden="true" /></a>)}
      </nav> : null}
    </section>
    {actions.length ? <section className="processHomeSection" aria-labelledby="home-processes-title">
      <h2 id="home-processes-title">Processos operacionais</h2>
      <div className="processHomeGrid">
        {actions.map((action, index) => {
          const Icon = action.icon;
          return <a key={action.route} className="processHomeCard" data-accent={index % 4} href={getPathForRoute(action.route)} onClick={(event) => open(event, action.route)}>
            <Icon size={22} aria-hidden="true" />
            <span><strong>{action.title}</strong><small>{action.description}</small></span>
            <ArrowRight size={18} aria-hidden="true" />
          </a>;
        })}
      </div>
    </section> : null}
    {information.length ? <section className="processHomeSection" aria-labelledby="home-information-title">
      <h2 id="home-information-title">Consultar informações</h2>
      <nav className="processHomeInformation" aria-labelledby="home-information-title">
        {information.map(({ title, route, icon: Icon }) => <a key={route} href={getPathForRoute(route)} onClick={(event) => open(event, route)}>
          <Icon size={17} aria-hidden="true" />{title}<ArrowRight size={15} aria-hidden="true" />
        </a>)}
      </nav>
    </section> : null}
  </div></Shell>;
}
