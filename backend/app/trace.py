# Organization: zhanggaoming
"""
全链路追踪 — contextvars 实现的请求级 trace_id
"""
import contextvars
import uuid

_trace_id_var: contextvars.ContextVar = contextvars.ContextVar("trace_id", default="")


def set_trace_id(tid: str = "") -> str:
    if not tid:
        tid = str(uuid.uuid4())
    _trace_id_var.set(tid)
    return tid


def get_trace_id() -> str:
    return _trace_id_var.get()


class trace_context:
    """上下文管理器 — 自动管理 trace_id 生命周期"""
    def __init__(self, tid: str = ""):
        self.tid = tid or str(uuid.uuid4())
        self._token = None

    def __enter__(self):
        self._token = _trace_id_var.set(self.tid)
        return self.tid

    def __exit__(self, *args):
        _trace_id_var.reset(self._token)
