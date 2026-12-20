# 相关工具与研究（阶段 0 初步梳理）

检索日期：2026-12-12。以下是公开网页的阶段性摘要，发表前应补充系统化 PubMed、CRAN、GitHub 检索记录并核查各项目许可及具体版本。

| 项目 | 已有能力 | 面向本项目的空白或边界 | 来源 |
|---|---|---|---|
| Gateway to Global Aging Data Harmonized datasets/code | 为 HRS 国际网络中的多项老龄调查提供研究就绪的 harmonized 数据、codebook 和 Stata 创建代码，变量尽量做到跨研究相似定义。 | 属于官方变量定义和数据产品。本项目仍需准确界定增量价值，避免重复实现；初步候选是配置驱动的本地原始文件导入、缺失码追踪、ID/抽样设计校验、覆盖矩阵和可复现验证工作流。 | [Get Harmonized Data](https://g2aging.org/harmonized-data/get-data)；[Gateway FAQ](https://eol.g2aging.org/help/faqs) |
| `retroharmonize`（CRAN） | 面向事后调查数据 harmonization，支持元数据组织、变量名和值标签、类型、缺失值标准化和转换记录。 | 通用调查工具；当前公开说明未显示其内置这六项老龄队列的特定变量字典、队列波次映射和抽样设计陷阱规则。需在阶段 1/2 做实证比对。 | [CRAN 页面](https://cran.r-project.org/web/packages/retroharmonize/) |
| `harmony`（常见 R 包名） | CRAN 上的 `harmony` 是单细胞数据集成算法，用于细胞嵌入/批次整合。 | 它不处理老龄调查问卷变量、波次、缺失码或复杂抽样设计；包名本身易与本项目概念混淆，因此不建议直接命名 `harmony`。 | [CRAN harmony](https://cran.r-project.org/web/packages/harmony/)；[GitHub](https://github.com/immunogenomics/harmony) |
| RAND HRS | 提供清理、处理和纵向整合的 HRS 数据产品，含大量派生变量，降低 HRS 单队列数据整理成本。 | 聚焦 HRS 产品，不是 HRS/ELSA/SHARE/CHARLS/MHAS/KLoSA 六队列的共同变量映射工具。仍需谨慎区分 RAND 派生定义与其他队列概念可比性。 | [HRS RAND 产品页](https://hrsdata.isr.umich.edu/data-products/rand) |
| SHARE easySHARE | 将 SHARE 多波次、多国家数据整合为便于初学者使用的单一数据集，包含衍生变量和清晰缺失值分类。 | 聚焦 SHARE；并不负责将六个目标队列的原始数据按一套可审计配置映射为共同分析表。 | [SHARE easySHARE](https://share-eric.eu/data/data-set) |
| `harmonydata` | 以问卷/量表条目匹配为目标，支持从文档提取问题并匹配不同调查工具中的相似问题。 | 主要处理调查工具和题项的语义匹配，不等同于个体级纵向数据转换、波次/ID/抽样设计的本地 ETL。 | [项目网站](https://harmonydata.ac.uk/)；[GitHub](https://github.com/harmonydata/harmony) |
| SONAR（多队列 harmonization 方法） | 研究提出用语义与分布信息自动匹配异质队列中的临床变量，并在多个临床队列上验证。 | 研究场景不是六项老龄调查固定问卷的可审计、配置驱动处理工具；其自动匹配需要人工定义审查，不能直接替代明确编码规则。 | [PubMed](https://pubmed.ncbi.nlm.nih.gov/39844378/) |
| OMOP 多队列 dementia harmonization 案例 | 使用 OMOP common data model 统一荷兰痴呆队列数据，并评估联邦分析。 | 聚焦临床队列及 OMOP 语义模型，不直接覆盖老龄调查问卷、跨波次缺失码和上述六队列映射。 | [论文页面](https://www.sciencedirect.com/science/article/pii/S1532046424000790) |

## 初步研究空白（待审核）

可检验的研究贡献候选是把六项老龄队列的共同变量定义、输入文件配置、缺失原因保留、波次/标识符/抽样设计校验、合成数据测试和覆盖报告纳入一套可复现本地工作流，并用方向 B 与 A1 冻结数据及 Gateway 变量进行验证。是否构成足够创新，需待阶段 1 代码盘点和阶段 2 对 Gateway 定义的逐项对照后再判断。

## 阶段 2 对照结论

Gateway 的 Harmonized 数据已经提供跨研究的研究就绪变量和 codebook，因此本项目不把“重新命名相同变量”作为创新。阶段 2 将增量收窄为 Python 的配置驱动 ETL 与审计层。它需要在本地读取用户已经获准使用的文件，保留缺失原因，明确记录结构性未采集，生成带队列前缀的个人/家庭键，校验 SHARE 国家与家庭键以及层—PSU 嵌套关系，并通过 `B_v1`、`A1_v1` profile 复现既有分析规则。

Gateway 变量对照在 `dev_docs/variable_inventory.csv` 和 `dev_docs/design.md` 的 YAML 示例中维护。当前仍有待核实项，包括 ELSA 设计 PSU、各队列 ADL/IADL 条目和糖尿病用药/生物标志物子文件。未完成核验的字段不能被默认 profile 当作完全可比。
