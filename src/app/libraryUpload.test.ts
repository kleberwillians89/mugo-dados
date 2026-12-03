import { describe, expect, it } from "vitest";
import { libraryFileType, storageUploadError } from "./library";

describe("motivo da recusa do Storage", () => {
  it("diz o motivo em vez de só pedir para tentar de novo", () => {
    expect(storageUploadError(400, JSON.stringify({ statusCode: "415", error: "invalid_mime_type", message: "mime type application/pdf is not supported" })))
      .toContain("tipo de arquivo");
    expect(storageUploadError(413, JSON.stringify({ error: "Payload too large", message: "The object exceeded the maximum allowed size" }))).toContain("limite");
    expect(storageUploadError(400, JSON.stringify({ error: "InvalidJWT", message: "\"exp\" claim timestamp check failed (expired)" }))).toContain("expirou");
    expect(storageUploadError(500, "oops")).toContain("erro 500");
  });
});

describe("imagens na Biblioteca", () => {
  it("normaliza MIME ausente ou genérico e aliases de JPEG/PNG", () => {
    expect(libraryFileType({ name: "logo.PNG", type: "" })).toBe("image/png");
    expect(libraryFileType({ name: "foto.JPEG", type: "application/octet-stream" })).toBe("image/jpeg");
    expect(libraryFileType({ name: "foto.jpg", type: "image/pjpeg" })).toBe("image/jpeg");
    expect(libraryFileType({ name: "logo.png", type: "image/x-png" })).toBe("image/png");
    expect(libraryFileType({ name: "foto.jpg", type: "application/pdf" })).toBe("application/pdf");
    expect(libraryFileType({ name: "arquivo.exe", type: "" })).toBe("");
  });
});
