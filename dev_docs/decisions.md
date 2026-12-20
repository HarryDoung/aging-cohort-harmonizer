# 决策记录（阶段 0–2）

日期：2026-12-13
状态：阶段 1、阶段 2 均已审核，`stage2-reviewed` 标签指向审核通过的阶段 2 文档提交。

## 语言

2026-12-13 更新：改用 Python 包（第一轮审核第 20 条），原来的 R 方案作废。理由：

- 盘点中标为“抽取”的代码（B01–B08、B13–B14、A01–A08、A15、A17、A18）全部是 Python，依赖 pandas、NumPy、pyreadstat。直接抽取可以省掉一轮改写成 R，以及改写后的等价性验证。
- B v1.0 的复现核查是在 Python 3.12.10 环境中完成的，回归测试可以沿用同一环境和同一批冻结输出。

最低 Python 版本、正式依赖和 R 用户支持方式已在下文确定。

## 包名

暂定 PyPI 分发名 `aging-cohort-harmonizer`，Python 导入名 `aging_cohort_harmonizer`。2026-12-13 对 PyPI 和 GitHub 的精确字符串及常见连字符/下划线变体做了公开搜索，未发现同名项目。该结果不等于名称已预留、商标可用或最终上传一定通过。发布前再次检查 PyPI 名称占用、GitHub 仓库名和相关商标。

2026-12-13 补充：改用 Python 后，名字里的 R 后缀不再适用。原 `agingharmonizeR` 只保留为历史工作名，不作为发布名。

## 许可证

暂定 GPL-3-or-later。Python 包仍可使用 GPL-3 系列许可证，但发布前需逐项核对依赖许可证和数据提供方条款。若希望允许更宽泛的下游集成，需在发布前由项目负责人决定是否改为 MIT。映射 YAML 与文档元数据拟采用 CC BY 4.0，前提是内容为本项目自己的整理，没有照搬 Gateway codebook 原文。

## Python 版本、依赖和 R 支持

最低 Python 版本暂定 3.10。阶段 4 复现环境继续支持 Python 3.12.10。运行时依赖为 `pandas`、`numpy`、`pyreadstat`、`pyyaml`，配置校验使用 `jsonschema`，测试使用 `pytest`。Parquet 输出需要可选的 `pyarrow`，不作为读取 Stata 的必需依赖。

R 支持采用 CSV、Parquet 和可选 Stata 导出，不维护 R 薄封装。这样不会引入第二套映射语义，R 用户可以用 `haven`、`arrow` 或 base R 读取输出。

## 本阶段暂定范围

目标队列为 HRS、ELSA、SHARE、CHARLS、MHAS、KLoSA。目标不是替代各队列或 Gateway 官方数据产品，而是通过本地配置驱动重复性清理、映射、波次对齐、抽样设计变量检查和覆盖报告。
