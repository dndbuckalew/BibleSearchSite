export type DownloadPreference = "downloads" | "prompt";

type PdfSection = { heading: string; text: string };
type PdfDefinition = {
  info: { title: string };
  pageSize: "A4";
  pageMargins: [number, number, number, number];
  defaultStyle: { fontSize: number; lineHeight: number };
  content: Array<{ text: string; fontSize?: number; bold?: boolean; margin?: [number, number, number, number] }>;
};

type SavePicker = (options: {
  suggestedName: string;
  types: Array<{ description: string; accept: Record<string, string[]> }>;
}) => Promise<{ createWritable(): Promise<{ write(data: Blob): Promise<void>; close(): Promise<void>; abort(): Promise<void> }> }>;

const filename = "bta-scripture-results.pdf";

export function resultsPdfDefinition(question: string, sections: PdfSection[]): PdfDefinition {
  return {
    info: { title: "Bible Therapy Assistant - Scripture results" },
    pageSize: "A4",
    pageMargins: [48, 48, 48, 48],
    defaultStyle: { fontSize: 12, lineHeight: 1.25 },
    content: [
      { text: "Bible Therapy Assistant", fontSize: 21, bold: true, margin: [0, 0, 0, 12] },
      ...[{ heading: "Your question", text: question }, ...sections].flatMap(({ heading, text }) => [
        { text: heading, fontSize: 14, bold: true, margin: [0, 12, 0, 4] as [number, number, number, number] },
        { text },
      ]),
    ],
  };
}

export async function createResultsPdf(question: string, sections: PdfSection[]): Promise<Blob> {
  const [{ default: pdfMake }, { default: fonts }] = await Promise.all([
    import("pdfmake/build/pdfmake"), import("pdfmake/build/vfs_fonts"),
  ]);
  pdfMake.addVirtualFileSystem(fonts);
  return pdfMake.createPdf(resultsPdfDefinition(question, sections)).getBlob();
}

export async function saveResultsPdf(
  question: string, sections: PdfSection[], preference: DownloadPreference,
): Promise<"saved" | "downloaded" | "cancelled"> {
  const picker = (window as Window & { showSaveFilePicker?: SavePicker }).showSaveFilePicker;
  if (preference === "prompt" && typeof picker === "function") {
    let handle: Awaited<ReturnType<SavePicker>>;
    try {
      // Call before loading the PDF generator so the click still authorizes the picker.
      handle = await picker.call(window, {
        suggestedName: filename,
        types: [{ description: "PDF document", accept: { "application/pdf": [".pdf"] } }],
      });
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") return "cancelled";
      throw error;
    }
    const blob = await createResultsPdf(question, sections);
    const writer = await handle.createWritable();
    try {
      await writer.write(blob);
      await writer.close();
    } catch (error) {
      await writer.abort().catch(() => {});
      throw error;
    }
    return "saved";
  }

  const blob = await createResultsPdf(question, sections);
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  try {
    link.click();
  } finally {
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
  }
  return "downloaded";
}
