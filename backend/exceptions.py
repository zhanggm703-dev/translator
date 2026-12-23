# Organization: zhanggaoming
"""自定义异常 — instance attribute + 完整异常栈"""


class AppException(Exception):
    """应用基础异常。detail 和 status_code 是实例属性，避免多线程污染。"""

    def __init__(self, detail: str = "服务器内部错误", status_code: int = 500):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class NotFound(AppException):
    def __init__(self, detail: str = "资源不存在"):
        super().__init__(detail=detail, status_code=404)


class Unauthorized(AppException):
    def __init__(self, detail: str = "未授权"):
        super().__init__(detail=detail, status_code=401)


class Forbidden(AppException):
    def __init__(self, detail: str = "无权限"):
        super().__init__(detail=detail, status_code=403)


class BadRequest(AppException):
    def __init__(self, detail: str = "请求参数错误"):
        super().__init__(detail=detail, status_code=400)


class Conflict(AppException):
    def __init__(self, detail: str = "资源冲突"):
        super().__init__(detail=detail, status_code=409)
