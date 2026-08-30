import asyncio
import logging
import os
import tempfile
import threading
import time

from pypdf import PdfReader
from pypdf.errors import PdfReadError

logger = logging.getLogger(__name__)

MAX_PAGES = 50
# Pages sampled by the text-layer probe before choosing an OCR mode.
_OCR_PROBE_PAGES = 5
# Below this many extracted characters per sampled page, call the PDF scanned.
_OCR_MIN_CHARS_PER_PAGE = 100

# Keyed by force_full_page_ocr: scanned PDFs need a different pipeline than
# text ones, and each converter holds its own copy of the layout/table models.
_docling_converters = {}
_hybrid_chunker = None
# Arq runs several jobs concurrently in ONE thread pool, so these lazy globals
# are touched from multiple threads at once. Unguarded, two jobs each built a
# converter and loaded a second copy of the models (seen in production as
# "Docling converter initialized" twice in the same millisecond).
#
# Reentrant because _warm_up_sync holds it across calls that acquire it again
# (see there): the weights load lazily inside convert(), not in the converter
# build, so guarding only the build leaves the expensive part unsynchronised.
_init_lock = threading.RLock()

def _get_hybrid_chunker():
    global _hybrid_chunker
    with _init_lock:
        if _hybrid_chunker is None:
            from docling.chunking import HybridChunker
            _hybrid_chunker = HybridChunker()
            logger.info("Docling HybridChunker initialized")
        return _hybrid_chunker

def _get_docling_converter(force_full_page_ocr: bool = False):
    """Docling converter for one OCR mode, built once and cached.

    force_full_page_ocr re-renders every page as an image and hands the whole
    page to Tesseract. That is the only way to read a SCANNED page, and a
    disaster on a page that already has a text layer — _needs_full_page_ocr
    decides which a given PDF is.
    """
    with _init_lock:
        converter = _docling_converters.get(force_full_page_ocr)
        if converter is not None:
            return converter

        from docling.document_converter import DocumentConverter, PdfFormatOption
        from docling.datamodel.pipeline_options import PdfPipelineOptions, TesseractCliOcrOptions
        from docling.datamodel.base_models import InputFormat

        from app.core.config import settings

        pipeline_opts = PdfPipelineOptions()
        # OCR with Tesseract (Hebrew + English). Docling's default engine
        # (EasyOCR) has no Hebrew model, so it must not be used here. Without
        # force_full_page_ocr, OCR runs only on detected bitmap regions — right
        # for a text PDF's figures, useless on a scanned page (one big image
        # yields ~0 text per page).
        pipeline_opts.do_ocr = True
        pipeline_opts.ocr_options = TesseractCliOcrOptions(
            lang=["heb", "eng"], force_full_page_ocr=force_full_page_ocr
        )
        pipeline_opts.do_table_structure = True
        # Bound ONE conversion. Docling checks this between pages, so a
        # pathological document aborts with partial text instead of running
        # until arq's job_timeout reaps the job — which does NOT stop the work:
        # run_in_executor threads are not cancellable, so the OCR kept burning
        # cores behind every job that followed (observed: Tesseract still
        # spawning 50s after two jobs were failed at 900s).
        pipeline_opts.document_timeout = settings.DOCLING_TIMEOUT_S

        converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_opts),
            }
        )
        _docling_converters[force_full_page_ocr] = converter
        logger.info("Docling converter initialized: force_full_page_ocr=%s", force_full_page_ocr)
        return converter


def _needs_full_page_ocr(reader, page_count: int) -> bool:
    """True when a PDF has no usable text layer, i.e. it is scanned.

    Probes the first few pages with pypdf, which is already open for the page
    check and costs milliseconds. Any failure falls back to OCR — the previous
    unconditional behaviour — so a probe bug can only cost time, never text.
    """
    sampled = min(_OCR_PROBE_PAGES, page_count) or 1
    try:
        chars = sum(
            len((reader.pages[i].extract_text() or "").strip()) for i in range(sampled)
        )
    except Exception:
        logger.warning("Text-layer probe failed — assuming a scanned PDF", exc_info=True)
        return True
    scanned = chars < _OCR_MIN_CHARS_PER_PAGE * sampled
    logger.info(
        "Text-layer probe: sampled_pages=%d chars=%d force_full_page_ocr=%s",
        sampled, chars, scanned,
    )
    return scanned

def _extract_docx_fallback(file_bytes: bytes) -> dict:
    """Extract text from DOCX using python-docx when docling is unavailable."""
    import io
    from docx import Document as DocxDocument
    doc = DocxDocument(io.BytesIO(file_bytes))
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    full_text = "\n".join(paragraphs)
    core = doc.core_properties
    title = core.title or None
    author = core.author or None
    has_hebrew = any('֐' <= c <= '׿' for c in full_text[:500])
    detected = "he" if has_hebrew else "en"
    logger.info("DOCX fallback extraction: paragraphs=%d text_length=%d", len(paragraphs), len(full_text))
    return {"text": full_text, "page_count": 1, "title": title, "author": author, "detected_language": detected}


def _extract_pptx_fallback(file_bytes: bytes) -> dict:
    """Extract text from PPTX using python-pptx when docling is unavailable."""
    import io
    from pptx import Presentation
    prs = Presentation(io.BytesIO(file_bytes))
    lines = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    text = para.text.strip()
                    if text:
                        lines.append(text)
    full_text = "\n".join(lines)
    has_hebrew = any('֐' <= c <= '׿' for c in full_text[:500])
    detected = "he" if has_hebrew else "en"
    logger.info("PPTX fallback extraction: slides=%d text_length=%d", len(prs.slides), len(full_text))
    return {"text": full_text, "page_count": len(prs.slides), "title": None, "author": None, "detected_language": detected}


def _extract_pdf_fallback(temp_path: str, file_bytes: bytes, max_pages: int) -> dict:
    """Extract text from PDF using pypdf when docling is unavailable."""
    try:
        reader = PdfReader(temp_path)
        page_count = len(reader.pages)
        if page_count > max_pages:
            return {"error": f"Document exceeds {max_pages} page limit ({page_count} pages)"}
        title = None
        author = None
        if reader.metadata:
            title = reader.metadata.title or None
            author = reader.metadata.author or None
        text_parts = []
        for page in reader.pages:
            text_parts.append(page.extract_text() or "")
        full_text = "\n".join(text_parts)
        has_hebrew = any('֐' <= c <= '׿' for c in full_text[:500])
        detected = "he" if has_hebrew else "en"
        logger.info("PDF fallback extraction: pages=%d text_length=%d", page_count, len(full_text))
        return {"text": full_text, "page_count": page_count, "title": title, "author": author, "detected_language": detected}
    except PdfReadError as e:
        msg = str(e).lower()
        if "password" in msg or "encrypted" in msg:
            return {"error": "PDF is password-protected"}
        return {"error": "PDF appears corrupted"}


def _parse_document_sync(file_bytes: bytes, filename: str, max_pages: int = MAX_PAGES) -> dict:
    ext = os.path.splitext(filename)[1].lower() or ".pdf"
    temp_fd, temp_path = tempfile.mkstemp(suffix=ext)
    logger.info("Extraction started: filename=%s ext=%s size_bytes=%d", filename, ext, len(file_bytes))

    try:
        with os.fdopen(temp_fd, 'wb') as f:
            f.write(file_bytes)


        page_count = 0
        pdf_title = None
        pdf_author = None
        force_full_page_ocr = False

        # TXT passthrough — Docling adds no value for plain text and often
        # introduces spurious layout artifacts, so decode the bytes directly.
        if ext == ".txt":
            try:
                text = file_bytes.decode("utf-8")
            except UnicodeDecodeError:
                try:
                    text = file_bytes.decode("utf-8-sig")
                except UnicodeDecodeError:
                    text = file_bytes.decode("latin-1", errors="replace")
            has_hebrew = any('\u0590' <= c <= '\u05FF' for c in text[:500])
            detected = "he" if has_hebrew else "en"
            logger.info("Extraction completed (TXT passthrough): filename=%s detected_language=%s text_length=%d", filename, detected, len(text))
            return {
                "text": text,
                "page_count": 1,
                "title": None,
                "author": None,
                "detected_language": detected,
            }

        if ext == ".pdf":
            try:
                reader = PdfReader(temp_path)
                page_count = len(reader.pages)
                logger.info("PDF page check: filename=%s pages=%d max_pages=%d", filename, page_count, max_pages)
                if page_count > max_pages:
                    logger.warning("PDF rejected: page limit exceeded filename=%s pages=%d limit=%d", filename, page_count, max_pages)
                    return {"error": f"Document exceeds {max_pages} page limit ({page_count} pages)"}

                if reader.metadata:
                    if reader.metadata.title:
                        pdf_title = reader.metadata.title
                    if reader.metadata.author:
                        pdf_author = reader.metadata.author

                # Only SCANNED PDFs get full-page OCR. Forcing it on every PDF
                # re-OCR'd text pypdf can read for free: a 20-page paper cost
                # ~110s of Tesseract, and two of those running together on the
                # 4-core VM blew past arq's 900s job_timeout.
                force_full_page_ocr = _needs_full_page_ocr(reader, page_count)
            except PdfReadError as e:
                msg = str(e).lower()
                if "password" in msg or "encrypted" in msg:
                    logger.warning("PDF rejected: password-protected filename=%s", filename)
                    return {"error": "PDF is password-protected"}
                logger.error("PDF corrupted: filename=%s", filename)
                return {"error": "PDF appears corrupted"}
            except Exception:
                logger.error("PDF corrupted: filename=%s", filename)
                return {"error": "PDF appears corrupted"}


        # Try docling first; fall back to lightweight parsers if not installed
        try:
            import docling  # noqa: F401
            _docling_available = True
        except ImportError:
            _docling_available = False

        if not _docling_available:
            logger.warning("Docling not installed — using fallback parser for %s", ext)
            if ext == ".docx":
                return _extract_docx_fallback(file_bytes)
            elif ext == ".pptx":
                return _extract_pptx_fallback(file_bytes)
            elif ext == ".pdf":
                result = _extract_pdf_fallback(temp_path, file_bytes, max_pages)
                return result
            else:
                return {"error": f"Unsupported format {ext} (docling not installed)"}

        from app.core.config import settings
        docling_timeout = settings.DOCLING_TIMEOUT_S

        _t0 = time.monotonic()
        logger.info("Docling conversion started: filename=%s ext=%s", filename, ext)
        converter = _get_docling_converter(force_full_page_ocr)
        result = converter.convert(temp_path)
        _elapsed = time.monotonic() - _t0
        logger.info(
            "Docling conversion completed: filename=%s elapsed_s=%.3f status=%s",
            filename, _elapsed, getattr(result, "status", None),
        )
        if getattr(getattr(result, "status", None), "name", "SUCCESS") != "SUCCESS":
            logger.warning(
                "Docling conversion incomplete: filename=%s status=%s", filename, result.status
            )
        # A DOCLING_TIMEOUT_S abort returns PARTIAL_SUCCESS with only the pages
        # it finished — a 23-page paper came back as 3k of 65k characters. Fail
        # rather than hand the analyzer a silent 5% of the document and let it
        # report a confident score (the same trap as the empty-result runs that
        # PR #95 made fail loudly). Elapsed is the discriminator: other causes of
        # PARTIAL_SUCCESS (a few unreadable pages) still go through with a warning.
        if _elapsed >= docling_timeout:
            logger.error(
                "Docling conversion hit DOCLING_TIMEOUT_S: filename=%s elapsed_s=%.1f limit_s=%.1f",
                filename, _elapsed, docling_timeout,
            )
            return {"error": "This document took too long to read. Try a smaller file, or a text PDF rather than a scan."}
        doc_dict = result.document.export_to_dict()
        items = doc_dict.get("texts", [])


        meta = getattr(result.document, 'metadata', None)
        title = getattr(meta, 'title', None) or pdf_title
        author = getattr(meta, 'author', None) or pdf_author


        meaningful_items = [item for item in items if item.get('label') not in ['page_header', 'page_footer']]
        first_few_items = meaningful_items[:20]

        title_index = -1
        if not title:

            for i, item in enumerate(first_few_items):
                if item.get('label') == 'title':
                    title = item.get('text', '')
                    title_index = i
                    break
            

            if not title:
                noise = ["university", "college", "school of", "digitalcommons", "journal", "abstract", "published", "אוניברסיטת", "אוניברסיטה", "מכללת", "מכללה", "בית ספר", "פקולטה", "מחלקה", "תקציר", "פורסם"]
                for i, item in enumerate(first_few_items):
                    text_val = item.get('text', '')
                    text_lower = text_val.lower()

                    if not any(n in text_lower for n in noise) and 10 < len(text_val) < 200:
                        title = text_val.strip()
                        title_index = i
                        break

        if title and title_index == -1:
            for i, item in enumerate(first_few_items):

                if title[:20].lower() in item.get('text', '').lower():
                    title_index = i
                    break

        if not author:

            for item in first_few_items:
                text_val = item.get('text', '').strip()
                lower_text = text_val.lower()
                prefixes = {"by ": 3, "מאת ": 4, "מאת:": 4, "על ידי ": 7, 'נכתב ע"י ': 9, "נכתב על ידי ": 12}
                found_author = False
                for prefix, length in prefixes.items():
                    if lower_text.startswith(prefix):
                        author = text_val[length:].strip()
                        found_author = True
                        break
                if found_author:
                    break
            

            if not author and title_index != -1:
                for i in range(title_index + 1, min(title_index + 4, len(first_few_items))):
                    next_item = first_few_items[i]
                    text_val = next_item.get('text', '').strip()
                    text_lower = text_val.lower()
                    

                    if any(n in text_lower for n in ["abstract", "introduction", "university", "department", "email", "תקציר", "מבוא", "אוניברסיטה", "מחלקה", "דוא\"ל", "אימייל", "הקדמה", "פקולטה"]):
                        continue
                        

                    if 3 < len(text_val) < 80:
                        author = text_val
                        break


        # Use plain text for analysis — HybridChunker chunks are plain text substrings
        # of export_to_text(), not markdown, so this eliminates chunk-location failures.
        full_text = result.document.export_to_text()
        has_hebrew = any('\u0590' <= c <= '\u05FF' for c in full_text[:500])
        detected_lang = "he" if has_hebrew else "en"
        final_pages = len(result.document.pages) if hasattr(result.document, 'pages') else page_count

        chunker = _get_hybrid_chunker()
        chunks_data = [c.text for c in chunker.chunk(result.document) if c.text.strip()]

        # PDF: build offset→bbox index for visual overlay rendering.
        bbox_annotations = None
        page_sizes = None
        if ext == ".pdf":
            bbox_annotations = []
            # Sort items into reading order (page asc, top-of-page first) so the
            # sequential find() search advances monotonically and doesn't miss items
            # when Docling returns them out of order.
            def _reading_order(item):
                prov_list = item.get("prov", [])
                if not prov_list:
                    return (9999, -9999.0)
                prov = prov_list[0]
                pg = prov.get("page_no", 9999)
                raw = prov.get("bbox")
                t = (raw.t if hasattr(raw, 't') else raw.get('t', 0.0)) if raw else 0.0
                return (pg, -t)  # higher t = top of page = earlier in reading order
            search_start = 0
            for item in sorted(items, key=_reading_order):
                item_text = item.get("text", "")
                prov_list = item.get("prov", [])
                if not item_text or not prov_list:
                    continue
                prov = prov_list[0]
                raw_bbox = prov.get("bbox")
                if raw_bbox is None:
                    continue
                bbox = {"l": raw_bbox.l, "t": raw_bbox.t, "r": raw_bbox.r, "b": raw_bbox.b} if hasattr(raw_bbox, 'l') else raw_bbox
                page_no = prov.get("page_no", 1)
                idx = full_text.find(item_text, search_start)
                if idx != -1:
                    bbox_annotations.append({
                        "start": idx,
                        "end": idx + len(item_text),
                        "page": page_no,
                        "bbox": bbox,
                    })
                    search_start = idx + len(item_text)

            page_sizes = {}
            if hasattr(result.document, 'pages'):
                for pg_no, pg in result.document.pages.items():
                    sz = getattr(pg, 'size', None)
                    if sz:
                        page_sizes[str(pg_no)] = {
                            "width": getattr(sz, 'width', None),
                            "height": getattr(sz, 'height', None),
                        }

        # PPTX / DOCX: export markdown for structured rendering in the UI.
        markdown_text = None
        if ext in (".pptx", ".docx"):
            try:
                markdown_text = result.document.export_to_markdown()
            except Exception:
                logger.debug("export_to_markdown failed for %s — skipping", filename)

        logger.info(
            "Extraction completed: filename=%s pages=%d text_length=%d chunks=%d detected_language=%s title=%s author=%s",
            filename, final_pages, len(full_text), len(chunks_data), detected_lang,
            repr(title[:50]) if title else None,
            repr(author[:50]) if author else None,
        )

        return {
            "text": full_text,
            "page_count": final_pages,
            "title": title,
            "author": author,
            "detected_language": detected_lang,
            "chunks": chunks_data,
            "bbox_annotations": bbox_annotations,
            "page_sizes": page_sizes,
            "markdown_text": markdown_text,
        }
    except Exception as e:
        logger.error("Processing failed: %s", str(e), exc_info=True)
        return {"error": "Failed to process document. Please check the file and try again."}
    finally:
        if os.path.exists(temp_path):
            try:
                os.unlink(temp_path)
            except OSError as e:
                logger.warning(f"Failed to delete temp file: {e}")

async def parse_document_async(file_bytes: bytes, filename: str) -> dict:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _parse_document_sync, file_bytes, filename)


def _warm_up_sync() -> None:
    """Build the converter AND run one throwaway conversion.

    Constructing a DocumentConverter only registers the format options —
    Docling builds the pipeline and loads the layout/table models lazily, on
    the first convert(). Warming just the converter left ~70s of model
    loading (plus a Hugging Face download) inside the first real job's
    timeout budget, which is what this is meant to avoid.
    """
    import io
    from pypdf import PdfWriter

    # _init_lock is held across the convert(), not just the converter build.
    # DocumentConverter caches its pipeline on itself and loads the weights on
    # first convert(), so a real upload fetching the same cached instance from
    # _get_docling_converter would otherwise call convert() concurrently and
    # race that lazy init. This used to be unreachable because the warm-up
    # finished before the app served a request; it runs in the background now
    # (app/main.py's lifespan), so the window is real.
    #
    # An upload arriving mid-warm-up therefore blocks in _get_docling_converter
    # until the pipeline is built — waiting for a model load it would otherwise
    # have had to do itself, which is the point of warming at all.
    with _init_lock:
        converter = _get_docling_converter(False)
        _get_hybrid_chunker()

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
            if os.path.exists(path):
                try:
                    os.unlink(path)
                except OSError:
                    pass


async def warm_up_docling() -> None:
    """Pre-load Docling model weights at startup so the first upload is not slow.

    Only the common no-forced-OCR converter is warmed: the scanned-PDF one is a
    second copy of the same models, built lazily if a scanned PDF shows up.
    """
    loop = asyncio.get_running_loop()
    logger.info("Docling warm-up started — loading model weights")
    _t0 = time.monotonic()
    await loop.run_in_executor(None, _warm_up_sync)
    logger.info("Docling warm-up complete: elapsed_s=%.1f", time.monotonic() - _t0)
