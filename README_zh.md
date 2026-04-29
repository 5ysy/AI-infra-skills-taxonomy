[English](README.md) | **中文**

# AI 基础设施技能分类库

一套为 AI 编程代理（OpenCode、Claude Code）打造的 AI 基础设施运维技能库。每个技能都是独立的 SKILL.md 文件，代理可直接加载并执行，辅助完成特定的 AI 基础设施运维任务。

## 为什么用技能库，而不是一个大而全的 Copilot？

AI 基础设施运维跨越多个领域 — GPU 容量规划、集群调度、训练可靠性、推理服务、SRE、成本优化和安全治理。单一的"AI 基础设施 Copilot"行不通，因为：

- 触发条件模糊不清
- 跨领域输出质量不稳定
- 上下文过广，推理不可靠
- 专家工作流无法标准化

因此，本项目将 AI 基础设施运维拆解为**离散、边界清晰的技能**，按**领域 + 动作类型**组织。每个技能具有明确的输入、结构化工作流和标准化输出。

## 分类概览（12 大类）

| # | 类别 | 说明 |
|---|------|------|
| 1 | 容量与集群管理 | GPU/CPU/存储资源池 — 供给、分配、预测 |
| 2 | 集群与调度运维 | K8s/Slurm/Ray/Volcano 调度器健康与策略 |
| 3 | 训练运行时与作业可靠性 | 训练作业启动、完成、失败处理 |
| 4 | 分布式训练与性能 | 速度、扩展性、通信优化 |
| 5 | 数据管道与数据集基础设施 | ETL、数据新鲜度、Schema 变更、质量 |
| 6 | 模型产物与注册中心运维 | 模型/检查点/镜像生命周期管理 |
| 7 | 推理服务与在线可靠性 | 延迟、吞吐、可用性、自动扩缩容 |
| 8 | 可观测性、事件与 SRE | 监控、告警、On-Call、事后复盘、SLO |
| 9 | 成本、效率与资源优化 | 成本归因、闲置回收、效率提升 |
| 10 | 安全、治理与平台赋能 | RBAC、密钥、租户隔离、合规 |
| 11 | 开发者体验与自助平台 | 作业模板、新人引导、配置检查 |
| 12 | 评测/基准测试基础设施 | 基准稳定性、评测回归、可复现性 |

## 第一批：12 个高优先级技能

这些技能面向常见的 AI 基础设施运维场景：

### 集群与容量

| 技能 | 模式 | 说明 |
|------|------|------|
| [gpu-capacity-planner](skills/gpu-capacity-planner/SKILL.md) | planner | GPU 集群扩缩容决策与容量预测 |
| [scheduler-diagnoser](skills/scheduler-diagnoser/SKILL.md) | diagnoser | 诊断作业 Pending、调度异常、队列积压 |
| [node-health-triage](skills/node-health-triage/SKILL.md) | diagnoser | 分诊 GPU 节点硬件告警、ECC/Xid 错误、驱动问题 |

### 训练

| 技能 | 模式 | 说明 |
|------|------|------|
| [training-job-debugger](skills/training-job-debugger/SKILL.md) | diagnoser | 调试训练作业失败、挂起和异常退出 |
| [oom-rootcause-analyzer](skills/oom-rootcause-analyzer/SKILL.md) | diagnoser | 深度分析 GPU/CPU OOM — 分类并排序缓解方案 |
| [distributed-training-profiler](skills/distributed-training-profiler/SKILL.md) | optimizer | 分析分布式训练瓶颈并优化吞吐量 |

### 推理

| 技能 | 模式 | 说明 |
|------|------|------|
| [serving-incident-triage](skills/serving-incident-triage/SKILL.md) | diagnoser | 推理服务事件的首响应分诊 |
| [latency-regression-analyzer](skills/latency-regression-analyzer/SKILL.md) | diagnoser | 定位推理延迟回归并建议修复/回滚 |
| [autoscaling-reviewer](skills/autoscaling-reviewer/SKILL.md) | reviewer | 审查并调优推理自动扩缩容策略 |

### SRE / 成本 / 治理

| 技能 | 模式 | 说明 |
|------|------|------|
| [ai-infra-oncall-copilot](skills/ai-infra-oncall-copilot/SKILL.md) | diagnoser | On-Call 助手 — 告警处理与事件分诊 |
| [gpu-cost-attributor](skills/gpu-cost-attributor/SKILL.md) | reporter | GPU 成本归因到团队/项目，识别浪费 |
| [access-policy-reviewer](skills/access-policy-reviewer/SKILL.md) | reviewer | 审计 RBAC 和访问策略的安全合规性 |

## 动作模式

所有技能遵循 6 种可复用的动作模式之一：

| 模式 | 用途 |
|------|------|
| `diagnoser` | 故障根因分析 |
| `reviewer` | 评估配置/方案是否合理 |
| `planner` | 资源规划与分配 |
| `optimizer` | 性能/成本优化 |
| `reporter` | 汇总、事后复盘、报告 |
| `checker` | 上线/变更/排障检查清单 |

## 技能质量标准

本项目采用接近 Superpowers 的技能质量标准：

- frontmatter 的 `description` 只描述触发条件，并以 `Use when` 开头。
- 每个技能必须包含不适用场景、结构化输入、分阶段流程、输出格式、真实示例、相关技能路由、常见误区和质量检查清单。
- 发现和建议必须有证据，并标注置信度。
- 相邻问题应路由到相关技能，而不是把单个技能扩展成大而全的 Copilot。

贡献前运行校验：

```bash
python3 scripts/validate_skills.py
python3 -m unittest tests/test_skill_quality.py
```

完整规则见 [技能质量标准](docs/skill-quality-standard.md)。

## 使用方式

### OpenCode

将技能目录复制到你的项目或代理配置中：

```bash
# 复制所有技能到你的项目
mkdir -p /path/to/your/project/.agents/skills/
cp -r skills/* /path/to/your/project/.agents/skills/

# 或复制单个技能
mkdir -p ~/.config/opencode/skills/
cp -r skills/training-job-debugger/ ~/.config/opencode/skills/
```

### 项目级 Agent Skills

对于支持项目级技能发现的代理，将技能目录复制到对应工具使用的 skills 目录。例如：

```bash
mkdir -p /path/to/your/project/.agents/skills/
cp -r skills/* /path/to/your/project/.agents/skills/
```

代理会自动发现技能，并在 `description` 字段的触发条件匹配用户请求时激活。

### 手动加载

也可以在对话中直接引用技能：

```
使用 training-job-debugger 技能分析这个作业失败：[粘贴日志]
```

## 目录结构

```
AI-infra-skills-taxonomy/
  README.md                              # 英文说明
  README_zh.md                           # 中文说明（本文件）
  CONTRIBUTING.md                        # 贡献指南
  LICENSE                                # MIT 许可证
  docs/
    roadmap.md                            # 公开扩展路线图
    skill-quality-standard.md            # 技能编写与质量标准
  scripts/
    validate_skills.py                   # 技能质量校验器
  tests/
    test_skill_quality.py                # 校验器与发布布局测试
  skills/
    gpu-capacity-planner/SKILL.md
    scheduler-diagnoser/SKILL.md
    node-health-triage/SKILL.md
    training-job-debugger/SKILL.md
    oom-rootcause-analyzer/SKILL.md
    distributed-training-profiler/SKILL.md
    serving-incident-triage/SKILL.md
    latency-regression-analyzer/SKILL.md
    autoscaling-reviewer/SKILL.md
    ai-infra-oncall-copilot/SKILL.md
    gpu-cost-attributor/SKILL.md
    access-policy-reviewer/SKILL.md
```

## 后续扩展

- **第二批（约 13 个技能）：** checkpoint-recovery-advisor、binpacking-optimizer、dataset-pipeline-debugger、model-registry-governor、incident-rootcause-writer、slo-burnrate-reviewer、idle-resource-reclaimer 等
- **第三批（约 40 个技能）：** 完成全部约 65 个技能分类
- 公开扩展方向见 [路线图](docs/roadmap.md)
- 初始公开版本之后，继续补充机器可读的技能注册表和更多示例驱动文档
