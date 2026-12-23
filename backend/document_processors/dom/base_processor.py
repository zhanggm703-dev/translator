# Organization: zhanggaoming
"""BaseDocumentProcessor — 所有文档处理器的公共模板方法。

子类只需实现 _extract_nodes() 和 _restore_nodes()，
翻译管线（提取→保护→缓存→翻译→恢复→回填）由基类统一处理。
"""
from typing import List, Callable, Optional
from loguru import logger
from document_processors.dom.text_node import TextNode, DocumentNode, build_context
from services.translator import batch_translate, _build_doc_context


class BaseDocumentProcessor:
    """文档处理器基类。模板方法模式。"""

    doc_type: str = ""

    # ── 子类必须实现 ──

    def _load_document(self, input_path: str):
        """加载文档对象（python-docx Document / pptx Presentation / openpyxl Workbook）"""
        raise NotImplementedError

    def _extract_nodes(self, doc) -> List[TextNode]:
        """从文档中提取所有可翻译 TextNode"""
        raise NotImplementedError

    def _restore_nodes(self, doc, nodes: List[TextNode], fix_stats: dict):
        """将翻译后的 TextNode 回填到文档"""
        raise NotImplementedError

    def _save_document(self, doc, output_path: str):
        """保存文档"""
        raise NotImplementedError

    def _get_structure_meta(self, doc) -> dict:
        """获取文档结构元数据（页数/slide数/shape数等）"""
        return {}

    # ── 模板方法 ──

    def translate(
        self,
        input_path: str,
        output_path: str,
        source_lang: str,
        target_lang: str,
        check_paused: Optional[Callable] = None,
        on_progress: Optional[Callable] = None,
        cancel_event=None,
        user_id: int = None,
        task_id: str = None,
        on_stage: Optional[Callable] = None,
    ) -> dict:
        """执行完整的翻译流程：解析 → 提取 → 翻译 → 回填 → 保存。

        返回 fix_stats 字典。
        on_stage(stage_name) 在阶段切换时调用，用于推送前端进度。
        """
        fix_stats = {"font_replaced": 0, "font_size_adjusted": 0}

        def _stage(name):
            if on_stage:
                on_stage(name)

        # 1. 加载文档
        _stage("parsing")
        doc = self._load_document(input_path)

        # 2. 提取 TextNode
        nodes = self._extract_nodes(doc)
        if not nodes:
            self._save_document(doc, output_path)
            return fix_stats

        # 3. 构建上下文
        build_context(nodes)

        # 4. 收集待翻译文本 + 上下文映射
        texts = [n.text for n in nodes]
        doc_ctx = _build_doc_context(texts)
        contexts = {}
        for n in nodes:
            if n.context_before or n.context_after:
                contexts[n.text] = (n.context_before, n.context_after)

        # 5. 批量翻译
        _stage("translating")
        results = batch_translate(
            texts, target_lang, source_lang,
            progress_callback=on_progress,
            pause_check=check_paused,
            cancel_event=cancel_event,
            user_id=user_id,
            task_id=task_id,
            doc_context=doc_ctx,
            contexts=contexts if contexts else None,
        )

        # 6. 写回翻译结果到节点
        empty_count = 0
        for node in nodes:
            translated = results.get(node.text)
            if translated:
                node.translated = translated
            else:
                node.translated = node.text
                empty_count += 1

        if empty_count:
            logger.warning(f"[{self.doc_type}] {empty_count}/{len(nodes)} 节点翻译为空")

        # 7. 回填文档
        _stage("restoring")
        self._restore_nodes(doc, nodes, fix_stats)

        # 8. 保存
        self._save_document(doc, output_path)

        # 9. 结构校验
        _stage("validating")
        try:
            from layout import validate_document
            quality = validate_document(input_path, output_path, self.doc_type)
            fix_stats["quality_score"] = quality.get("score", 100)
            if quality.get("warnings"):
                logger.warning(
                    f"[{self.doc_type}] 质量分={quality['score']:.0f}, "
                    f"警告={len(quality['warnings'])}条: {quality['warnings'][:3]}"
                )
        except Exception as e:
            logger.debug(f"[{self.doc_type}] 质量校验跳过: {e}")

        logger.info(
            f"[{self.doc_type}] 翻译完成: {len(nodes)} 条 | "
            f"字体替换 {fix_stats['font_replaced']} 处, "
            f"字号调整 {fix_stats['font_size_adjusted']} 处"
        )
        return fix_stats
