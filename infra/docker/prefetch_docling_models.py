"""Download Docling's model weights into the image at build time.

Docling fetches its layout and table-structure models from the Hugging Face
Hub on the first convert(). Measured in this image: 66.6s for that first
conversion with an empty cache versus 8.1s with it populated — so ~58s of a
job's timeout budget went to a download, and every cold container depended on
the Hub being reachable and not rate-limiting us (the worker logs carried
"You are sending unauthenticated requests to the HF Hub"). The VM's worker
keeps no cache volume, so it paid this on every restart.

Which models get pulled is decided by the pipeline flags below, so this
mirrors app.modules.ingestion.service._get_docling_converter. It deliberately
does NOT import that module: this step runs before the app code is COPY'd, so
a code change doesn't invalidate the layer and re-download 500MB. The OCR
options and timeouts are omitted on purpose — they don't select models, and
Tesseract's own language data is already installed via apt.

If the two ever drift, the only cost is that the missed model is fetched at
runtime, exactly as it is today.
"""
import io
import os
import tempfile

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from pypdf import PdfWriter

pipeline_opts = PdfPipelineOptions()
pipeline_opts.do_ocr = True
pipeline_opts.do_table_structure = True

converter = DocumentConverter(
    format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_opts)}
)

# Constructing the converter only registers the format options — Docling
# builds the pipeline and downloads the weights lazily, on the first
# convert(). So convert something: a blank page is enough.
writer = PdfWriter()
writer.add_blank_page(width=72, height=72)
buf = io.BytesIO()
writer.write(buf)

fd, path = tempfile.mkstemp(suffix=".pdf")
try:
    with os.fdopen(fd, "wb") as f:
        f.write(buf.getvalue())
    converter.convert(path)
finally:
    os.unlink(path)

# HybridChunker pulls a sentence-transformers tokenizer of its own (small, but
# it is one more Hub call on a cold container).
from docling.chunking import HybridChunker  # noqa: E402

HybridChunker()

print("Docling models prefetched into", os.environ.get("HF_HOME") or "~/.cache")
