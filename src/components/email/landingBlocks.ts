export const LABELS = {
  title: "Título", text: "Texto", image: "Imagem", button: "Botão",
  form: "Formulário", whatsapp: "WhatsApp", pix: "Pix",
};
export type Kind = keyof typeof LABELS;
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

