from enum import Enum
from typing import Annotated
from uuid import UUID

# 必须从 pydantic 导入 Field，使用 sqlmodel 的 Field 会导致 description 丢失
from pydantic import Field, field_validator, model_validator

from src.schemas.public.mixin import CamelCaseRespMixin, TimeStampRespMixin
from src.schemas.public.validators import reject_explicit_none
from src.schemas.task import DependencyType


class RunStatusEnum(str, Enum):
    """优化任务的运行状态"""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"


class TaskMode(int, Enum):
    """一个施工工序的可能策略：普通、加速、低碳、加速且低碳"""

    NORMAL = 0
    ACCELERATED = 1
    LOW_CARBON = 2
    ACCELERATED_LOW_CARBON = 3


class RunModelVersion:
    """优化模型版本号。

    决策变量编码或目标值口径发生变化时递增。不同版本的 Pareto 解目标值不可比，
    运行列表与运行级读取接口按当前版本过滤，合并解集时拒绝旧版本运行。
    """

    # 连续变量决策 + 评估入口截断的旧口径，版本号引入前的历史运行
    LEGACY = 1
    # 整数决策变量 + 加速工期取整
    INTEGER_SEARCH = 2
    # 施工模式成本与碳排按数学模型重标定：加速直接成本曲线、低碳系数、
    # 每日管理运营费、机械设备碳排调整系数
    MODE_COST_CARBON = 3

    CURRENT = MODE_COST_CARBON


class ConstraintFields:
    """资源约束字段定义命名空间（仅约束 + 中文 description）。"""

    ResourceId = Annotated[int, Field(ge=0, description="资源ID")]
    MaxUsage = Annotated[float, Field(ge=0, description="资源最大日使用量")]
    Description = Annotated[str, Field(description="备注")]


class RunConfigFields:
    """优化运行配置字段定义命名空间（仅约束 + 中文 description）。"""

    Name = Annotated[str, Field(max_length=100, description="运行标签")]
    PopSize = Annotated[int, Field(ge=1, description="种群大小")]
    MaxGen = Annotated[int, Field(ge=1, description="最大代数")]
    Irr = Annotated[float, Field(ge=0.0, le=10, description="名义年利率")]
    AcceleratedRatio = Annotated[
        float,
        Field(ge=0.1, le=1.0, description="加速工期比例，加速施工时工期乘以此比例"),
    ]
    MaxOffset = Annotated[int, Field(ge=0, description="任务开始时间最大偏移量（天）")]
    UsageType = Annotated[str, Field(description="使用类型: ACTUAL=实际, PLANNED=计划")]
    AccelEmissionFactor = Annotated[
        float,
        Field(
            ge=1.0,
            le=2.0,
            description="加速施工的机械碳排调整系数 μ，机械碳排乘以此系数",
        ),
    ]
    LowCarbonCostRate = Annotated[
        float,
        Field(
            ge=0.0,
            le=0.4,
            description=(
                "低碳施工的直接成本增加系数 λ；直接成本乘 1+λ，机械碳排同时按 2.5λ 折减"
            ),
        ),
    ]
    CalibrationDurationDrop = Annotated[
        float,
        Field(
            gt=0.0,
            lt=1.0,
            description=(
                "标定点的工期缩短比例 r，与直接成本增加比例共同确定加速成本曲线"
            ),
        ),
    ]
    CalibrationCostRise = Annotated[
        float,
        Field(
            gt=0.0,
            le=1.0,
            description=(
                "标定点的直接成本增加比例 p，与工期缩短比例共同确定加速成本曲线"
            ),
        ),
    ]


class ResourceConstraintCreateBase(CamelCaseRespMixin):
    """资源约束严格字段（required），供 Violation 与 Update 共享。"""

    resource_id: ConstraintFields.ResourceId
    max_usage: ConstraintFields.MaxUsage
    description: ConstraintFields.Description


class ResourceConstraintCreate(ResourceConstraintCreateBase):
    """用户输入的资源约束（POST /constraints）。"""

    resource_id: ConstraintFields.ResourceId
    max_usage: Annotated[ConstraintFields.MaxUsage, Field(default=100)]
    description: Annotated[ConstraintFields.Description, Field(default="")]


class ResourceConstraintUpdate(CamelCaseRespMixin):
    """部分更新资源约束（PUT /constraints/{id}）。

    NOT NULL 字段（max_usage / description）使用
    ``Annotated[Alias, Field(default=None)]``，
    ``reject_explicit_none`` 在显式 null 时返回 422。
    ``resource_id`` 不出现在 Update 中：
    约束对 (project_id, resource_id) 唯一，调整资源应通过删除+新建实现。
    """

    max_usage: Annotated[ConstraintFields.MaxUsage, Field(default=None)]
    description: Annotated[ConstraintFields.Description, Field(default=None)]

    @field_validator("max_usage", "description", mode="before")
    @classmethod
    def validate_not_null_fields(cls, value: object, info):
        """拒绝数据库非空字段收到显式 null。"""
        return reject_explicit_none(value, info)


class ResourceConstraintViolation(CamelCaseRespMixin):
    """返回的资源约束违反情况。

    此 schema 不继承 ResourceConstraintCreateBase，因为它的 description 有默认值
    （Numpy 化 consumer 不传递 description），且需独立维护 real_usage / overage 约束。
    """

    resource_id: ConstraintFields.ResourceId
    max_usage: ConstraintFields.MaxUsage
    description: Annotated[ConstraintFields.Description, Field(default="")]
    real_usage: float = Field(ge=0, description="实际最大日使用量")
    overage: float = Field(ge=0, description="资源超出量")


class RunConfig(CamelCaseRespMixin):
    """用户输入的优化配置（POST /optimize）。"""

    name: RunConfigFields.Name | None = Field(
        default=None, description="运行标签（可选，如「串行 #1」）"
    )
    pop_size: Annotated[RunConfigFields.PopSize, Field(default=100)]
    max_gen: Annotated[RunConfigFields.MaxGen, Field(default=100)]
    irr: Annotated[RunConfigFields.Irr, Field(default=0.05)]
    accelerated_ratio: Annotated[RunConfigFields.AcceleratedRatio, Field(default=0.8)]
    max_offset: Annotated[RunConfigFields.MaxOffset, Field(default=3)]
    # 计划阶段做优化：默认按 PLANNED 用量口径
    usage_type: Annotated[RunConfigFields.UsageType, Field(default="PLANNED")]
    # 施工模式系数（碳排放优化前可调）
    accel_emission_factor: Annotated[
        RunConfigFields.AccelEmissionFactor, Field(default=1.2)
    ]
    low_carbon_cost_rate: Annotated[
        RunConfigFields.LowCarbonCostRate, Field(default=0.1)
    ]
    calibration_duration_drop: Annotated[
        RunConfigFields.CalibrationDurationDrop, Field(default=0.1)
    ]
    calibration_cost_rise: Annotated[
        RunConfigFields.CalibrationCostRise, Field(default=0.05)
    ]

    @model_validator(mode="after")
    def validate_calibration(self):
        """标定点必须给出正的成本曲线截距。"""
        duration_drop = self.calibration_duration_drop
        cost_rise = self.calibration_cost_rise
        if cost_rise * (1 - duration_drop) / duration_drop >= 1:
            raise ValueError(
                "标定参数不成立：直接成本增加比例需小于 r/(1-r)，"
                "保证加速成本曲线的截距为正"
            )
        return self


class MergeOptimizeRequest(CamelCaseRespMixin):
    """合并多个优化运行结果（POST /optimize/merge）。

    参与合并的运行须属于同一项目且均为 SUCCESS；
    各运行所覆盖的任务 id 集合必须一致，否则返回 422。
    """

    run_ids: Annotated[
        list[UUID],
        Field(
            min_length=1,
            max_length=50,
            description="要合并的优化运行 ID 列表（非空，去重后计算）",
        ),
    ]


class RunResp(CamelCaseRespMixin, TimeStampRespMixin):
    """一个优化任务的进行状态"""

    id: UUID
    name: RunConfigFields.Name | None = Field(
        default=None, description="运行标签（可选）"
    )
    curr_gen: int = Field(ge=0, description="当前迭代次数")
    max_gen: RunConfigFields.MaxGen
    status: RunStatusEnum = Field(description="运行状态")
    error_msg: str = Field(default="", description="错误信息，仅在失败时有值")
    model_version: int = Field(
        ge=1, description="生成该运行的优化模型版本，不同版本的结果不可比"
    )
    accelerated_ratio: RunConfigFields.AcceleratedRatio
    max_offset: RunConfigFields.MaxOffset
    usage_type: RunConfigFields.UsageType
    accel_emission_factor: RunConfigFields.AccelEmissionFactor
    low_carbon_cost_rate: RunConfigFields.LowCarbonCostRate
    calibration_duration_drop: RunConfigFields.CalibrationDurationDrop
    calibration_cost_rise: RunConfigFields.CalibrationCostRise


class RunCreateResp(CamelCaseRespMixin):
    """POST /optimize 的响应，立即返回 run_id 和初始状态"""

    run_id: UUID
    status: RunStatusEnum


class RunUpdate(CamelCaseRespMixin):
    """部分更新优化运行（PUT /optimize/{id}，目前仅支持改名）。

    ``name`` 对应的 DB 列可空，显式 null 表示清空标签。
    """

    name: RunConfigFields.Name | None = Field(
        default=None, description="运行标签（传 null 清空）"
    )


class TaskSnapshot(CamelCaseRespMixin):
    """优化运行创建时持久化的任务快照（用于解的回放与对比）"""

    id: int = Field(description="任务ID")
    code: str = Field(description="任务编码")
    name: str = Field(description="任务名称")
    duration: float = Field(description="工期（天）")


class DependencySnapshot(CamelCaseRespMixin):
    """优化运行创建时持久化的依赖关系快照"""

    task_id: int = Field(description="当前任务ID")
    predecessor_id: int = Field(description="前置任务ID")
    type: DependencyType = Field(description="依赖类型：FS/SS/FF")
    lag: int = Field(
        default=0,
        description="滞后天数（正数延迟，负数提前/重叠）；旧快照缺省为 0",
    )


class RunTaskSnapshotResp(CamelCaseRespMixin):
    """GET /optimize/{id}/tasks 的响应：运行所覆盖的任务与依赖快照"""

    tasks: list[TaskSnapshot] = Field(description="任务快照列表")
    dependencies: list[DependencySnapshot] = Field(description="依赖关系快照列表")


class TaskStrategy(CamelCaseRespMixin):
    """优化结果中，一个工序采取的施工策略和施工开始时间"""

    task_id: int = Field(description="工序ID")
    mode: TaskMode = Field(description="执行策略模式")
    start: int = Field(
        ge=0,
        description="开始时间（向上取整为天数，与 nsga2_optimizer 内 math.ceil 一致）",
    )


class ResourceConstraintResp(CamelCaseRespMixin, TimeStampRespMixin):
    """资源约束响应，包含 ID 和时间戳"""

    id: int = Field(description="约束ID")
    resource_id: ConstraintFields.ResourceId
    max_usage: ConstraintFields.MaxUsage
    description: ConstraintFields.Description


class OptimizeSolution(CamelCaseRespMixin):
    """NSGA2 优化得到的一个解"""

    id: int = Field(ge=0, description="解ID")
    run_id: UUID = Field(description="对应的优化任务运行ID")
    strategies: list[TaskStrategy] = Field(description="各任务的执行策略")
    cost: float = Field(description="现值成本")
    emission: float = Field(description="碳排放（kgCO2e，可为负）")
    duration: float = Field(description="总工期")
    violations: list[ResourceConstraintViolation] = Field(description="资源限制违反量")
    peak_personnel: int = Field(description="峰值施工人数")
    housing_rooms: int = Field(description="临时用房间数")
