import enum
from typing import Annotated

# 必须从 pydantic 导入 Field，使用 sqlmodel 的 Field 会导致 description 丢失
from pydantic import Field, field_validator

from src.schemas.public.mixin import CamelCaseRespMixin, TimeStampRespMixin
from src.schemas.public.validators import reject_explicit_none
from src.schemas.tag import TagResp


class DependencyType(str, enum.Enum):
    """任务依赖关系类型"""

    FS = "FS"  # Finish-to-Start (完成-开始)
    SS = "SS"  # Start-to-Start (开始-开始)
    FF = "FF"  # Finish-to-Finish (完成-完成)


def validate_window_days(v: list[int] | None) -> list[int] | None:
    """校验验收窗口：严格递增的正整数列表。"""
    if v is None:
        return None
    if not v:
        raise ValueError("验收窗口不能为空列表，清除窗口请传 null")
    if any(w < 1 for w in v):
        raise ValueError("验收窗口必须为正整数（项目第几天）")
    if v != sorted(set(v)):
        raise ValueError("验收窗口必须严格递增且不重复")
    return v


# =============================================================================
# 错误响应 Schema
# =============================================================================


class ErrorDetailResp(CamelCaseRespMixin):
    """通用错误详情响应 Schema"""

    detail: str = Field(description="错误详情信息")


class ValidationErrorItem(CamelCaseRespMixin):
    """FastAPI 验证错误详情项"""

    loc: list[str] = Field(description="错误位置路径")
    msg: str = Field(description="错误消息")
    type: str = Field(description="错误类型")


class ValidationErrorResp(CamelCaseRespMixin):
    """FastAPI 验证错误响应 Schema"""

    detail: list[ValidationErrorItem] = Field(description="验证错误详情列表")


# =============================================================================
# 任务 Schema
# =============================================================================


class TaskBaseFields:
    """任务字段定义命名空间"""

    # 这里只定义字段约束，不允许写 `| None` 或 `default = ...`
    Name = Annotated[str, Field(max_length=100, min_length=1, description="任务名称")]
    Duration = Annotated[
        float, Field(ge=0.5, multiple_of=0.5, description="工期（天），最小0.5天")
    ]
    Code = Annotated[
        str,
        Field(min_length=1, max_length=20, description="工序编码（自定义，如 TC-001）"),
    ]
    SortOrder = Annotated[int, Field(description="排序号（越小越靠前）")]
    Description = Annotated[str, Field(max_length=500, description="任务详细描述")]
    Category = Annotated[
        str,
        Field(
            max_length=50,
            description=(
                "工序类别（自由文本，如：基础、主体、二次结构、装修）；"
                "同一类别、填写了工程量的不同楼栋共享单位工程量强度估计"
            ),
        ),
    ]
    Quantity = Annotated[
        float,
        Field(
            ge=0,
            description=(
                "分阶段工程量 Q（m³/m²/延米）；为空时按关联楼栋建筑面积"
                "×每平米含量系数折算"
            ),
        ),
    ]
    QuantityUnit = Annotated[
        str,
        Field(max_length=20, description="工程量单位（如：m³、m²、延米）"),
    ]
    AreaFactor = Annotated[
        float,
        Field(
            ge=0,
            description=(
                "每平方米含量系数 α（未填分阶段工程量时，工程量 = 楼栋建筑面积 × 系数）"
            ),
        ),
    ]
    Completed = Annotated[float, Field(ge=0.0, le=1.0, description="完成度 0-1")]
    # 实际工序与计划工序共用的验收窗口定义；nullability/default 由各使用处补充
    WindowDays = Annotated[
        list[int],
        Field(
            description=(
                "验收窗口日（项目第几天，严格递增）；空/null 表示普通工序；"
                "设置后工序开始时间取依赖推导结果之后的首个窗口日，"
                "且不参与加速与开始偏移"
            )
        ),
    ]


class TaskBase(CamelCaseRespMixin):
    """任务基础 Schema - 只包含共用且无默认值的字段"""

    name: TaskBaseFields.Name
    duration: TaskBaseFields.Duration


class TaskCreate(TaskBase):
    """创建任务请求 Schema - 继承 TaskBase，编码必填自定义，其余带默认值"""

    code: TaskBaseFields.Code
    description: TaskBaseFields.Description = ""
    category: TaskBaseFields.Category = ""
    quantity: TaskBaseFields.Quantity | None = Field(default=None)
    quantity_unit: TaskBaseFields.QuantityUnit = ""
    area_factor: TaskBaseFields.AreaFactor | None = Field(default=None)
    completed: TaskBaseFields.Completed = 0.0
    sort_order: TaskBaseFields.SortOrder = 0
    predecessor_ids: list[int] | None = Field(
        default=None, description="前置任务ID列表"
    )
    block_ids: list[int] | None = Field(
        default=None, description="关联区块ID列表（可多选）"
    )
    building_id: int | None = Field(default=None, description="关联楼栋ID（可选）")
    window_days: TaskBaseFields.WindowDays | None = Field(default=None)

    @field_validator("code")
    @classmethod
    def validate_code_not_blank(cls, v: str) -> str:
        """去除首尾空白，禁止纯空白编码。"""
        v = v.strip()
        if not v:
            raise ValueError("工序编码不能为空")
        return v

    @field_validator("window_days")
    @classmethod
    def validate_window_days_field(cls, v: list[int] | None) -> list[int] | None:
        """校验验收窗口。"""
        return validate_window_days(v)


class TaskUpdate(CamelCaseRespMixin):
    """更新任务请求 Schema。

    NOT NULL 字段（code/name/duration/completed）使用
    ``Annotated[Alias, Field(default=None)]``：
    - OpenAPI 渲染为 ``default: null`` + ``type: string/number``（不暴露 null 选项）。
    - 前端"省略"→ 不写字段，dump 时该字段不出现在 exclude_unset 结果中；
    - 前端"显式 null"→ ``reject_explicit_none`` 校验器抛 422。
    DB nullable 字段（description）保留 ``T | None = Field(default=None)``：
    - OpenAPI 渲染 ``anyOf [..., {type: null}]``；
    - 前端"显式 null"→ 走 ``exclude_unset`` 保留 ``None``，写入 DB 为 SQL NULL。
    """

    # NOT NULL 数据库字段：不允许显式传 null
    code: Annotated[TaskBaseFields.Code, Field(default=None)]
    name: Annotated[TaskBaseFields.Name, Field(default=None)]
    duration: Annotated[TaskBaseFields.Duration, Field(default=None)]
    category: Annotated[TaskBaseFields.Category, Field(default=None)]
    quantity_unit: Annotated[TaskBaseFields.QuantityUnit, Field(default=None)]
    completed: Annotated[TaskBaseFields.Completed, Field(default=None)]
    sort_order: Annotated[TaskBaseFields.SortOrder, Field(default=None)]

    # DB nullable 字段：可显式传 null 表示清空
    description: TaskBaseFields.Description | None = Field(default=None)
    block_ids: list[int] | None = Field(
        default=None, description="关联区块ID列表（空数组清空关联）"
    )
    building_id: int | None = Field(
        default=None, description="关联楼栋ID（null 解除关联）"
    )
    quantity: TaskBaseFields.Quantity | None = Field(
        default=None, description="分阶段工程量（null 清空）"
    )
    area_factor: TaskBaseFields.AreaFactor | None = Field(
        default=None, description="每平方米含量系数（null 清空）"
    )
    window_days: TaskBaseFields.WindowDays | None = Field(default=None)

    @field_validator(
        "code",
        "name",
        "duration",
        "category",
        "quantity_unit",
        "completed",
        "sort_order",
        mode="before",
    )
    @classmethod
    def validate_not_null_fields(cls, value: object, info):
        """拒绝数据库非空字段收到显式 null；编码去首尾空白。"""
        value = reject_explicit_none(value, info)
        if info.field_name == "code" and isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("工序编码不能为空")
        return value

    @field_validator("window_days")
    @classmethod
    def validate_window_days_field(cls, v: list[int] | None) -> list[int] | None:
        """校验验收窗口。"""
        return validate_window_days(v)


class TaskSummary(CamelCaseRespMixin):
    """任务摘要 Schema（用于依赖选择列表）"""

    id: int = Field(description="任务ID")
    code: str = Field(description="任务编码")
    name: str = Field(description="任务名称")
    duration: float = Field(description="工期（天）")


class TaskDependencyInfo(CamelCaseRespMixin):
    """任务依赖信息 Schema - 所有字段 required（无 default）"""

    id: int = Field(description="前置任务ID")
    code: str = Field(description="前置任务编码")
    name: str = Field(description="前置任务名称")
    type: DependencyType = Field(description="依赖类型")
    lag: int = Field(description="滞后天数：正数延迟，负数提前/重叠")


class TaskResp(TaskBase, TimeStampRespMixin):
    """任务响应 Schema（单条接口 get/create/update）。

    不含关键路径标记：isCritical 只在列表接口（TaskWithTagsResp）计算并返回。
    """

    id: int = Field(description="任务ID")
    code: str = Field(description="任务编码，如 TC-001")
    description: str = Field(description="任务详细描述")
    category: str = Field(description="工序类别")
    quantity: float | None = Field(description="分阶段工程量")
    quantity_unit: str = Field(description="工程量单位")
    area_factor: float | None = Field(description="每平方米含量系数")
    completed: float = Field(description="完成度 0-1")
    sort_order: int = Field(description="排序号（越小越靠前）")
    block_ids: list[int] = Field(default_factory=list, description="关联区块ID列表")
    building_id: int | None = Field(description="关联楼栋ID（未关联为 null）")
    window_days: TaskBaseFields.WindowDays | None = Field(default=None)

    predecessors: list[TaskDependencyInfo] = Field(description="前置任务依赖列表")


class TaskWithTagsResp(TaskResp):
    """任务列表响应（list_tasks）。

    继承单条响应字段，并补充：
    - ``is_critical``：关键路径标记，由列表接口一次性计算（必填）；
    - ``tags``：直接挂载到该任务的标签（includeTags=true 时填充）。
    """

    is_critical: bool = Field(description="是否为关键路径（列表接口计算）")
    tags: list[TagResp] = Field(
        default_factory=list, description="直接挂载到该任务的标签"
    )


class AddPredecessorRequest(CamelCaseRespMixin):
    """添加前置依赖请求 Schema"""

    predecessor_id: int = Field(description="前置任务ID")
    type: DependencyType | None = Field(
        default=DependencyType.FS, description="依赖类型"
    )
    lag: int = Field(default=0, description="滞后天数：正数延迟，负数表示允许提前/重叠")


class TaskDependencyUpdate(CamelCaseRespMixin):
    """更新前置依赖请求 Schema（PUT 部分更新）。

    type / lag 为 NOT NULL 数据库字段，使用 ``Annotated[T, Field(default=None)]``：
    - 前端"省略"→ 不写字段，dump 时该字段不出现在 exclude_unset 结果中；
    - 前端"显式 null"→ 类型不匹配抛 422。
    """

    type: Annotated[DependencyType, Field(default=None, description="依赖类型")]
    lag: Annotated[int, Field(default=None, description="滞后天数，可为负数")]


class ScheduleStats(CamelCaseRespMixin):
    """进度统计 Schema"""

    total_tasks: int = Field(ge=0, description="总任务数")
    total_duration: float = Field(ge=0, description="总工期（天）")
    critical_duration: float = Field(ge=0, description="关键路径工期（天）")


__all__ = [
    "DependencyType",
    # 错误响应 Schema
    "ErrorDetailResp",
    "ValidationErrorItem",
    "ValidationErrorResp",
    # 任务 Schema
    "TaskBase",
    "TaskCreate",
    "TaskUpdate",
    "TaskResp",
    "TaskWithTagsResp",
    "TaskSummary",
    "TaskDependencyInfo",
    "AddPredecessorRequest",
    "TaskDependencyUpdate",
    "ScheduleStats",
]
