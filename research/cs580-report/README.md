# CS 580 final report

课程 final report 的 LaTeX 源文件，格式是课程模板的 Springer LNCS（`llncs.cls`，需要 TeX 发行版里自带，MiKTeX / TeX Live 都有）。Overleaf 项目里是同一套文件，主文档是 `main.tex`。

## 文件

- `main.tex`：完整版（所有图，18 页），也是 Overleaf 上的主文档。
- `main-submission.tex`：短版，和 `main.tex` 共用全部章节，只是去掉 `\iffull ... \fi` 包住的内容。**目前超过 8 页，定稿后还要压。**
- `sections/`：每节一个文件。完整版独有的图和段落写在 `\iffull ... \fi` 里。
- `figures/*.tex`：pgfplots 代码，由 `make_figures.py` 生成，不要手改。
- `make_figures.py`：从分析输出里解析数字并生成全部图。

## 编译

```bash
pdflatex main.tex && pdflatex main.tex      # 完整版
pdflatex main-submission.tex                # 短版
python make_figures.py                      # 数据变了之后重新生成图
```

## 数字从哪来

图和正文的数字都来自 `research/data/review-2026-11-26/` 下的文本输出，正文引用的数必须能在这些文件里找到：

| 文件 | 内容 | 生成脚本 |
|---|---|---|
| `local.txt` | 本地 vLLM 各模型（Qwen3 四档、三对微调模型），两个视角 | `local.py` |
| `frontier.txt` | Gemini（完整记录 / 只给行动 / Percival 视角）、GPT、Claude、Jev | `frontier.py` |
| `views.txt` | 两个视角下规模斜率 | `views_check.py` |
| `quest3_jev.txt` | 第 3 轮准确率随规模的斜率、Jev 十人局花费 | `quest3_and_jev.py` |
| `story.txt` | 旧口径评分，只用其中 Gemini 对 Qwen3-32B 的配对差 | `story.py` |

原始回执：组员本地跑的在 `research/data/role-runs/`，API 跑的在 `research/data/frontier-runs/`，任务文件在 `research/data/role-tasks-frontier/`。`research/data/` 默认被 git 忽略，这几个目录是 `git add -f` 加进来的。

## 已经定下的口径

- 指标只报**阵营准确率**，只看**第 1–3 轮**；基线只用**随机**一条（六人局 55.6%，十人局 52.0%），不放「全猜好人」。
- 主实验全部用 **spectator view**，Percival view 只作为第 5 节的补充结果，两个视角不横向比较。
- Qwen3 统一用组员本地 vLLM 的结果（开 thinking）。微调模型的三对比较里 Qwen3 关了 thinking。
- 行动与发言的结论写成「行动带来一部分提升，加上发言提升更大」。
- 区间包含 0 的比较一律写 no detectable difference。
- log loss（Percival 认梅林概率）已从报告里删掉，脚本 `logloss.py` 还留着。

## 还没做完的

- 短版压回 8 页（不含参考文献）。
- 模板要求写的是 11pt，但 LNCS 默认 10pt；没有改模板的字号和页边距。
- 参考文献里 von Stengel & Koller (1997) 的 DOI 没有加。
