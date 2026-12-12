import { openPdfViewer } from "./pdf-viewer";
import { escapeHtml } from "../utils/dom";

export function openTds(name: string, path: string): void {
  openPdfViewer({
    title: escapeHtml(name) + " ? TDS",
    path,
    filename: "technical-data-sheet.pdf",
    subtitle: "Technical data sheet",
  });
}
