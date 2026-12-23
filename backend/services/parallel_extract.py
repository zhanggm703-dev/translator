# Organization: zhanggaoming
"""文档并行解析：多线程加速大文档的 TextNode 提取。

PPT 按 slide 并行，Word 按段落实体组并行，Excel 按 sheet 并行。
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Callable
from loguru import logger
from document_processors.dom.text_node import TextNode


def parallel_extract_pptx(prs, target_lang: str, max_workers: int = 4) -> List[TextNode]:
    """并行提取 PPT 所有 slide 的 TextNode。

    每个 slide 独立提取，无共享状态，安全并行。
    """
    from document_processors.ppt_processor import _collect_shapes_to_translate
    from document_processors.dom.text_node import TextNode

    slides = list(prs.slides)
    if len(slides) < 4:
        # 小文档不需要并行
        return _extract_sequential(prs, target_lang, _collect_shapes_to_translate)

    all_nodes = []

    def extract_slide(slide_idx, slide):
        uid_counter = [slide_idx * 10000]
        nodes = []
        for shape in slide.shapes:
            entries = _collect_shapes_to_translate(
                shape, slide_idx, target_lang, uid_counter
            )
            for sidx, shape_obj, para_or_cell, text, uid in entries:
                node = TextNode(
                    id=uid, text=text,
                    node_type="cell" if shape_obj is None else "shape_text",
                    slide_idx=sidx,
                    extra={
                        "shape": shape_obj,
                        "para_or_cell": para_or_cell,
                        "is_cell": shape_obj is None,
                    },
                )
                nodes.append(node)
        return nodes

    with ThreadPoolExecutor(max_workers=min(max_workers, len(slides))) as executor:
        futures = {
            executor.submit(extract_slide, i, slide): i
            for i, slide in enumerate(slides)
        }
        for future in as_completed(futures):
            try:
                all_nodes.extend(future.result())
            except Exception as e:
                logger.warning(f"[Parallel] Slide 提取失败: {e}")

    # 按 slide_idx 排序保持顺序
    all_nodes.sort(key=lambda n: n.slide_idx)
    logger.info(f"[Parallel PPT] {len(slides)} slides → {len(all_nodes)} nodes ({max_workers} workers)")
    return all_nodes


def parallel_extract_word(doc, target_lang: str, max_workers: int = 2) -> List[TextNode]:
    """并行提取 Word 段落和表格的 TextNode。"""
    from services.translator import should_translate
    from document_processors.dom.text_node import TextNode

    paragraphs = list(doc.paragraphs)
    tables = list(doc.tables)

    # 分组：段落分组 + 表格单独
    chunk_size = max(20, len(paragraphs) // max_workers)
    chunks = []

    # 段落分块
    for i in range(0, len(paragraphs), chunk_size):
        chunks.append(("paras", paragraphs[i:i + chunk_size], doc, target_lang))

    # 表格
    for t in tables:
        chunks.append(("table", t, doc, target_lang))

    if len(chunks) < 3:
        return []

    all_nodes = []

    def extract_chunk(chunk):
        ctype, data, doc_ref, lang = chunk
        nodes = []
        if ctype == "paras":
            for para in data:
                text = para.text.strip()
                if text and should_translate(text, lang):
                    nodes.append(TextNode(
                        id=f"p{id(para)}", text=text,
                        node_type="run", parent_type="paragraph",
                        extra={"type": "paragraph", "ref": para, "idx": 0},
                    ))
        elif ctype == "table":
            for ri, row in enumerate(data.rows):
                for ci, cell in enumerate(row.cells):
                    text = cell.text.strip()
                    if text and should_translate(text, lang):
                        nodes.append(TextNode(
                            id=f"t{id(data)}r{ri}c{ci}", text=text,
                            node_type="cell", parent_type="table",
                            extra={"type": "cell", "ref": cell, "idx": (0, ri, ci)},
                        ))
        return nodes

    with ThreadPoolExecutor(max_workers=min(max_workers, len(chunks))) as executor:
        futures = [executor.submit(extract_chunk, c) for c in chunks]
        for f in as_completed(futures):
            try:
                all_nodes.extend(f.result())
            except Exception as e:
                logger.warning(f"[Parallel Word] 提取失败: {e}")

    logger.info(f"[Parallel Word] {len(chunks)} chunks → {len(all_nodes)} nodes")
    return all_nodes


def _extract_sequential(prs, target_lang, collect_fn) -> List[TextNode]:
    """顺序提取（小文档回退）"""
    nodes = []
    for slide_idx, slide in enumerate(prs.slides):
        uid_counter = [slide_idx * 10000]
        for shape in slide.shapes:
            entries = collect_fn(shape, slide_idx, target_lang, uid_counter)
            for sidx, shape_obj, para_or_cell, text, uid in entries:
                nodes.append(TextNode(
                    id=uid, text=text,
                    node_type="cell" if shape_obj is None else "shape_text",
                    slide_idx=sidx,
                    extra={
                        "shape": shape_obj,
                        "para_or_cell": para_or_cell,
                        "is_cell": shape_obj is None,
                    },
                ))
    return nodes
