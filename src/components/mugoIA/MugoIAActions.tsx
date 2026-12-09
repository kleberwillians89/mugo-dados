import { mugoIAActions, type MugoIAAction as Action, type MugoIAMeta } from "../../app/studio";
import MugoIAAction from "./MugoIAAction";
import MugoIAReviewCard from "./MugoIAReviewCard";

/** As peças de uma resposta (o pacote da campanha), cada uma com o seu Criar. */
export default function MugoIAActions({ messageId, meta, canCreate, onMeta }: {
  messageId: string | null; meta?: MugoIAMeta; canCreate: boolean; onMeta: (meta: MugoIAMeta) => void;
}) {
  const actions = mugoIAActions(meta);
  const review = meta?.revisao;
  if (!actions.length && !review) return null;
  const update = (index: number, action: Action) => {
    const next = actions.map((a, i) => (i === index ? action : a));
    onMeta(meta?.acoes?.length ? { ...meta, acoes: next } : { ...meta, acao: action });
  };
  return <div className="miaCreateList">
    {review ? <MugoIAReviewCard messageId={messageId} review={review} onChange={(revisao) => onMeta({ ...meta, revisao })} /> : null}
    {actions.length > 1 ? <small className="miaCreateCount">{actions.length} peças para criar</small> : null}
    {actions.map((action, index) => <MugoIAAction key={`${index}:${action.titulo}`} messageId={messageId} item={index} action={action}
      canCreate={canCreate} onChange={(a) => update(index, a)} />)}
  </div>;
}
