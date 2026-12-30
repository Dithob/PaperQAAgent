"use client";

import type { Citation, PaperDetail } from "../lib/types";
import { PdfReader } from "./PdfReader";
import { StructuredDocReader } from "./StructuredDocReader";

type Props = {
  paper: PaperDetail | null;
  pageNumber: number;
  setPageNumber: (page: number) => void;
  activeCitation: Citation | null;
  citedPages?: number[];
  locateSeq?: number;
};

export function DocumentViewer({
  paper,
  pageNumber,
  setPageNumber,
  activeCitation,
  citedPages = [],
  locateSeq = 0,
}: Props) {
  const format = paper?.doc_format || "pdf";

  if (!paper || format === "pdf") {
    return (
      <PdfReader
        pageNumber={pageNumber}
        setPageNumber={setPageNumber}
        paper={paper}
        citedPages={citedPages}
        activeCitation={
          activeCitation
            ? {
                chunkId: activeCitation.chunk_id,
                pageNumber: activeCitation.page_number,
                bbox: activeCitation.bbox,
              }
            : null
        }
      />
    );
  }

  return (
    <StructuredDocReader
      paper={paper}
      activeCitation={activeCitation}
      locateSeq={locateSeq}
    />
  );
}
