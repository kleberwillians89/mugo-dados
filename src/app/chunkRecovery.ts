const RETRY_KEY = "mugoverso:chunk-reload-attempted";
export const VERSION_UPDATE_EVENT = "mugoverso:version-update-required";

let userEdited = false;
let installed = false;

export function isDynamicImportError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error || "");
  return /failed to fetch dynamically imported module|error loading dynamically imported module|importing a module script failed|loading chunk [\d]+ failed/i.test(message);
}

export function hasUnsavedBrowserWork(): boolean {
  // Drafts can be restored programmatically without an input event. Be
  // conservative whenever an editable surface is mounted.
  return userEdited || Boolean(document.querySelector('[data-unsaved="true"], [data-dirty="true"], textarea, select, input:not([type="hidden"]):not([type="button"]):not([type="submit"]):not([type="reset"]), [contenteditable="true"]'));
}

function notifyVersionUpdate(error: unknown) {
  window.dispatchEvent(new CustomEvent(VERSION_UPDATE_EVENT, { detail: { error } }));
}

export function handlePreloadFailure(error: unknown, reload = () => window.location.reload()): "reloaded" | "prompted" {
  const key = RETRY_KEY;
  let alreadyRetried = true;
  try { alreadyRetried = sessionStorage.getItem(key) === "1"; } catch { /* no reliable retry guard */ }
  if (!alreadyRetried && !hasUnsavedBrowserWork()) {
    try {
      sessionStorage.setItem(key, "1");
      reload();
      return "reloaded";
    } catch { /* require explicit user action */ }
  }
  notifyVersionUpdate(error);
  return "prompted";
}

export function installChunkRecovery() {
  if (installed) return;
  installed = true;
  const markEdited = (event: Event) => {
    const target = event.target;
    if (target instanceof HTMLInputElement && ["search", "button", "submit", "reset"].includes(target.type)) return;
    if (target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement || (target instanceof HTMLElement && target.isContentEditable)) {
      userEdited = true;
    }
  };
  document.addEventListener("input", markEdited, true);
  document.addEventListener("change", markEdited, true);
  window.addEventListener("vite:preloadError", ((event: Event & { payload?: unknown }) => {
    if (handlePreloadFailure(event.payload) === "reloaded") event.preventDefault();
  }) as EventListener);
}

export function requestVersionUpdate() {
  if (hasUnsavedBrowserWork() && !window.confirm("Pode haver alterações não salvas. Atualizar mesmo assim?")) return;
  window.location.reload();
}

export function resetChunkRecoveryForTests() {
  userEdited = false;
  installed = false;
}
