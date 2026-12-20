# 阶段 2 检索记录

检索日期：2026-12-13。检索只用于名称查重和相关工具边界，不代表名称已预留，也不是系统综述。搜索结果没有打开或处理任何受限微数据。

## 包名查重

| 查询 | 平台 | 结果 | 决定 |
|---|---|---|---|
| `aging-cohort-harmonizer` | PyPI 精确项目页/搜索 | 未发现同名命中 | 暂定 PyPI 分发名 |
| `aging_cohort_harmonizer` | PyPI 精确项目页/搜索 | 未发现同名命中 | 作为导入名候选 |
| `aging-cohort-harmonizer` | GitHub 仓库搜索 | 未发现同名命中 | 暂定仓库名候选 |
| `aging_cohort_harmonizer` | GitHub 仓库搜索 | 未发现同名命中 | 暂定导入名候选 |
| `agingharmonizeR` | CRAN、PyPI、GitHub 的阶段 0 精确搜索 | 未发现同名项目，但 Python 发布名不再采用 | 仅保留为历史工作名 |

检索限制：PyPI/GitHub 的占用状态可能变化，搜索结果不等于注册、商标或上传许可。发布前重新检查项目名和商标。

## Python 工具检索

| 查询 | 命中/代表结果 | 与本项目关系 |
|---|---|---|
| `site:pypi.org/project aging harmonization` | `pyaging`、`biomapper` 等，未发现覆盖 HRS/ELSA/SHARE/CHARLS/MHAS/KLoSA 的调查 ETL 工具 | `pyaging` 面向衰老时钟，不是调查变量统一编码；`biomapper` 面向生物实体/临床测量跨队列映射，不能替代本项目的波次、缺失码和抽样设计流程。 |
| `site:pypi.org/project cohort harmonizer` | `cohorts`、`cohortmatch` 等，未发现本项目目标队列的配置驱动工具 | 结果多为队列管理或匹配，不是老龄调查的可审计变量映射。 |
| `site:github.com aging harmonization Python HRS ELSA SHARE CHARLS` | `aging-survival-ml-code`、`ic-environment-dfs-analysis` 等研究复现仓库 | 这些仓库提供某篇研究的分析代码或 harmonization 文档，不是可安装、可扩展的六队列通用工具。 |
| `site:github.com cohort harmonization survey Python` | 未发现与本项目完整范围相同的工具 | 搜索不足以证明不存在同类工具，后续投稿前应再查 GitHub、PyPI 和文献。 |

## 官方和相邻项目

- Gateway 的 Harmonized 数据把多项老龄研究的变量尽量定义为可比的研究就绪变量，并提供 codebook/创建代码。它是本工具的外部定义参照，不是本工具要重新分发的数据源。<https://g2aging.org/harmonized-data/overview>
- `retroharmonize` 是 R 的事后调查 harmonization 包，处理元数据、变量名、标签、缺失和转换记录。本项目使用 Python，并针对六个目标队列补充波次、ID、PSU 和可复现 profile。
- RAND HRS、easySHARE 和 `harmonydata` 分别聚焦 HRS 派生产品、SHARE 简化数据集和调查题项匹配，边界不同于本项目的个体级长表 ETL。

## 阶段 2 的增量价值判断

“R 原生”不再作为贡献点。暂定可检验的增量是：

1. Python 配置驱动地覆盖 HRS、ELSA、SHARE、CHARLS、MHAS、KLoSA 六项老龄队列。
2. 缺失值统一时保留缺失原因，区分结构性未采集、拒答和不知道。
3. 生成队列前缀 ID、SHARE `country|hhid`、波次家庭键，并检查 PSU 与层的嵌套关系。
4. 用 profile 重现 B/A1 的已用规则，而不是强行只保留一种“标准”定义。
5. 输出变量覆盖矩阵、来源列和质量报告，供阶段 4 复现验证。

这些是设计假设，需通过阶段 3 合成测试和阶段 4 与冻结数据的逐变量比对验证。
