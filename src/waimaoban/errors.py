"""错误类型。用户可见 message 一律简体中文。"""


class LebanError(Exception):
    """外贸伴错误基类。"""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class AuthError(LebanError):
    """未登录、登录失效或权限不足。"""

    def __init__(self, message: str, *, status_code: int = 401) -> None:
        super().__init__(message)
        self.status_code = status_code


class ConfigError(LebanError):
    """配置缺失或无效。"""


class LLMError(LebanError):
    """模型调用失败。"""

    def __init__(self, message: str, *, provider: str, retryable: bool) -> None:
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable


class ToolDeniedError(LebanError):
    """工具被护栏或审批拒绝。"""


class ApprovalTimeoutError(LebanError):
    """审批超时，按失败关闭处理。"""


class StorageError(LebanError):
    """控制面数据库错误。"""


class ChannelError(LebanError):
    """消息通道错误。"""


class ProfileError(LebanError):
    """工作台（行业包）相关错误。

    三个场景分别是：未提供工作台（缺少且无历史偏好）、工作台不存在、行业包未安装。
    """

    def __init__(
        self,
        message: str,
        *,
        code: str = "profile_error",
        status_code: int = 400,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class ProfileRequiredError(ProfileError):
    """未提供工作台且无历史偏好。"""

    def __init__(self, message: str = "请先选择工作台") -> None:
        super().__init__(message, code="profile_required", status_code=400)


class ProfileInvalidError(ProfileError):
    """工作台取值不存在。"""

    def __init__(self, message: str = "工作台不存在，请重新选择") -> None:
        super().__init__(message, code="profile_invalid", status_code=400)


class ProfileNotInstalledError(ProfileError):
    """工作台对应的行业能力包尚未安装。"""

    def __init__(self, message: str = "该工作台的行业能力包尚未安装，请先安装后使用") -> None:
        super().__init__(message, code="profile_not_installed", status_code=400)


def error_to_message(exc: Exception) -> str:
    """把异常转成可展示给用户的简体中文，不包含堆栈。"""
    if isinstance(exc, LebanError):
        return exc.message
    return "服务内部错误，请稍后重试"
