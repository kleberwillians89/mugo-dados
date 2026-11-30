import { ArrowDown, ArrowUp, Trash2 } from "lucide-react";

const LABELS = {
  title: "Título", text: "Texto", image: "Imagem", button: "Botão",
  form: "Formulário", whatsapp: "WhatsApp", pix: "Pix",
};
type Kind = keyof typeof LABELS;
export type LandingBlock = { id: string; type: Kind; text?: string; url?: string; align?: string };
export const landingBlock = (type: Kind, text = ""): LandingBlock => ({ id: crypto.randomUUID(), type, text });

function escape(value = "") {
  return value.replace(/[&<>"'{}]/g, char => `&#${char.charCodeAt(0)};`);
}

function https(value = "") {
  try {
    const url = new URL(value);
    return url.protocol === "https:" ? escape(url.href) : "";
  } catch { return ""; }
}

export function renderLandingBlocks(blocks: LandingBlock[]) {
  const content = blocks.map(block => {
    const value = escape(block.text);
    const url = https(block.url);
    const align = block.align === "left" || block.align === "right" ? block.align : "center";
    const tags: Record<Kind, string> = {
      title: `<h1>${value}</h1>`,
      text: `<p style="white-space:pre-wrap">${value}</p>`,
      image: url ? `<img src="${url}" alt="${value}">` : "",
      button: url ? `<a class="mugo-button" href="${url}">${value || "Saiba mais"}</a>` : "",
      form: "{{formulario}}", whatsapp: "{{whatsapp}}", pix: "{{pix}}",
    };
    return `<section style="margin-block:20px;text-align:${align}">${tags[block.type]}</section>`;
  }).join("");
  return `<style>.verso-landing .mugo-block{margin-inline:auto;text-align:left} .verso-landing img{height:auto}</style><main class="verso-landing" style="max-width:720px;margin:auto;padding:32px 20px">${content}</main>`;
}

export default function LandingBlockEditor({ blocks, onChange, disabled }: {
  blocks: LandingBlock[];
  onChange: (blocks: LandingBlock[]) => void;
  disabled: boolean;
}) {
  function update(id: string, patch: Partial<LandingBlock>) {
    onChange(blocks.map(block => block.id === id ? { ...block, ...patch } : block));
  }

  function move(index: number, offset: number) {
    const next = [...blocks];
    [next[index], next[index + offset]] = [next[index + offset], next[index]];
    onChange(next);
  }

  return <fieldset className="mugoLandingBlocks" disabled={disabled}>
    <legend>Monte sua página</legend>
    <div className="mugoLandingActions" aria-label="Adicionar bloco">
      {(Object.keys(LABELS) as Kind[]).map(type => <button key={type} className="ds-button" type="button"
        disabled={blocks.length >= 40} onClick={() => onChange([...blocks, landingBlock(type)])}>+ {LABELS[type]}</button>)}
    </div>
    {blocks.length === 0 && <p>Escolha um bloco acima para começar.</p>}
    <ol className="emBlockList">
      {blocks.map((block, index) => <li className="emBlock" key={block.id}>
        <div className="emBlockHead">
          <strong>{LABELS[block.type]}</strong>
          <div className="emBlockTools">
            <button type="button" aria-label={`Subir ${LABELS[block.type]}`} disabled={index === 0} onClick={() => move(index, -1)}><ArrowUp size={16} /></button>
            <button type="button" aria-label={`Descer ${LABELS[block.type]}`} disabled={index === blocks.length - 1} onClick={() => move(index, 1)}><ArrowDown size={16} /></button>
            <button type="button" aria-label={`Remover ${LABELS[block.type]}`} onClick={() => onChange(blocks.filter(item => item.id !== block.id))}><Trash2 size={16} /></button>
          </div>
        </div>
        {block.type === "text" && <label>Texto<textarea rows={3} maxLength={3000} value={block.text || ""} onChange={event => update(block.id, { text: event.target.value })} /></label>}
        {["title", "button", "image"].includes(block.type) && <label>{block.type === "image" ? "Descrição da imagem" : block.type === "button" ? "Texto do botão" : "Título"}
          <input maxLength={200} value={block.text || ""} onChange={event => update(block.id, { text: event.target.value })} /></label>}
        {(block.type === "image" || block.type === "button") && <label>{block.type === "image" ? "Link da imagem" : "Link do botão"}
          <input type="url" pattern="https://.+" maxLength={2000} placeholder="https://" value={block.url || ""} onChange={event => update(block.id, { url: event.target.value })} /></label>}
        {["title", "text", "image", "button", "whatsapp"].includes(block.type) && <label>Alinhamento
          <select value={block.align || "center"} onChange={event => update(block.id, { align: event.target.value })}>
            <option value="left">Esquerda</option><option value="center">Centro</option><option value="right">Direita</option>
          </select></label>}
        {block.type === "form" && <p>O formulário pede nome, e-mail e WhatsApp e envia os cadastros para Captação.</p>}
      </li>)}
    </ol>
  </fieldset>;
}
