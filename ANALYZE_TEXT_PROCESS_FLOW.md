# Analyze Text 处理流程（2026-12-01）

依据根目录 `ANALYZE_TEXT_AI_WORKFLOW.md` 的最新产品决定，以及
`prd-v1.3-multisession.md` 的复习与记忆状态规则。该 PRD 本身主要覆盖
Daily Review；上传、准备检查和解释语言规则来自已确认的 workflow。

[查看 SVG 流程图](docs/diagrams/analyze-text-flow.svg)

```mermaid
flowchart TD
    inputText["上传或粘贴原文"] --> login{"已登录？"}
    login -->|"否"| sample["登录后上传；游客仅体验示例"]
    login -->|"是"| extract["提取正文并验证篇幅；保存原文"]
    extract --> duplicate{"命中已有同文文章？"}
    duplicate -->|"是"| reuse["复用原文章、解释和学习状态"]
    duplicate -->|"否"| quota{"今日上传名额可用？"}
    quota -->|"否"| blocked["提示每天一篇；已有阅读和复习仍可用"]
    quota -->|"是"| toggle{"开启 AI text check？"}
    toggle -->|"关闭"| program["程序分句与短句阅读分组"]
    toggle -->|"开启"| candidates["程序生成有原文范围的候选片段"]
    candidates --> model["LLM 建议正文、页面杂项、阅读分组和问题标签"]
    model --> validation{"后端校验完整覆盖、顺序、范围和分组限制"}
    validation -->|"失败"| checkError["保留原文；重试检查或关闭开关"]
    checkError --> toggle
    validation -->|"通过"| preview["展示保留内容和拟排除内容；等待用户选择"]
    preview -->|"使用检查结果"| approved["绑定账号、原文、语言、阅读模式的检查记录"]
    preview -->|"保留原文"| program
    program --> reserve["提交分析时原子占用每日上传名额"]
    approved --> reserve
    reserve --> ids["确定句子 ID、token 和原文位置"]
    ids --> analyze["整篇 AI 选知识点并生成通用解释、简单例句和锚点"]
    analyze --> validate["校验知识点、锚点；词汇 context 价值复核；语法例句解释"]
    validate -->|"失败"| analysisError["保留原文；释放名额；允许重试"]
    validate -->|"成功"| save["保存原文、检查记录、分析结果；记为今日已上传"]
    save --> study["Preview → Reading → Article Review；保存个人进度"]
    study --> daily["实际接触知识点后进入记忆排期；到期进入 Daily Review"]
    languageNote["解释使用生成时 UI 语言；切换 UI 语言不重生成已有解释"] -.-> analyze

```

## 当前实现约定

- 上传页开关 `AI text check (optional)` 默认关闭。关闭时不调用准备检查模型，
  原有知识点分析仍使用 AI；开启时每份新正文先运行一次准备检查。
- `/prepare` 生成程序候选、调用 LLM 并校验结果。模型选择候选 ID 范围，
  后端换算为精确 Unicode 字符区间，避免让模型计算字符或 UTF-16 偏移。
- 必须完整覆盖所有候选，且不重叠、不乱序、不越界。正文最多合并三个候选，
  合并长度不超过 300 字符，不跨空段；逐行模式不合并。低于 0.8 置信度的
  杂项建议保留。置信度不是准确率保证，所有排除都需在页面确认后才应用。
- 检查结果以账号、原文摘要、语言、阅读模式、prompt 版本为键保存；同文
  重试可复用结果。原文、模式或语言改变后，旧检查记录不能用于新提交。
- 检查失败明确报错，既不偷偷回退成“检查通过”，也不生成知识点或占上传
  名额。用户可重试，或返回关闭开关使用原文。
- 用户确认后，`/analyze` 使用后端检查记录里的原文片段，再创建句子 ID、
  token 和知识点锚点。原文完整保存，拟排除内容、问题标签及范围同样保存。
- 准备检查本身不占每天一篇的名额；最终分析前再次原子检查并占用名额，
  防止并发确认创建多篇。成功后计数，失败释放，不加入积分或扣费。
- 命中已有文章直接复用，不重分句，不重写 explanation/context explanation。
  新解释取生成时 UI 语言，之后切换 UI 语言不改变历史解释。
- 长文自动分批、OCR、多栏恢复及中日文注音不在本轮实现范围；检查模型
  只能标记疑似问题，不能声称恢复了输入中不存在的正文。

## 测试材料与证据

- 人工短文与预期结果：`scripts/checks/fixtures/reading_preparation.json`。
- 可直接复制粘贴的短文：
  [德语](scripts/checks/fixtures/reading_preparation/german_dialogue_and_chrome.txt)、
  [英语](scripts/checks/fixtures/reading_preparation/english_cookie_story.txt)、
  [中文](scripts/checks/fixtures/reading_preparation/chinese_short_dialogue.txt)。
- 离线校验：`scripts/checks/test_reading_preparation.py`。
- 接口与开关：`scripts/checks/test_reading_preparation_api.py`、`scripts/checks/test_text_check.mjs`。
- 真实模型初轮：`docs/guides/reading-preparation-live-initial.json`。
- 真实模型复测：`docs/guides/reading-preparation-live.json`。

真实模型复测：德语 8 个程序候选 → 4 个阅读单元，排除 3 段预期杂项；
英语 9 → 3，排除 4 段预期杂项（合为 2 个范围）；中文 8 → 4，排除 3 段。
三篇正文均保留，正文中讨论 cookie notices／网页广告的句子未误删，所有
输出片段与原文对应范围完全一致。这是小样本功能验证，不代表通用准确率。


## 验证结果

- 142 项后端回归测试、23 组前端检查、Vite 生产构建通过。
- 浏览器使用真实路由、内存数据库和已保存的真实模型样例响应，验证开启确认、
  关闭直通、保留原文、检查失败四条路径；没有写入用户账号数据。
- 高亮测试使用真实程序分词／锚点流水线，正文前含 emoji，验证 Unicode 到
  JavaScript UTF-16 的原文偏移仍正确。模型知识点选择在此测试中替换为固定
  输出，以独立验证位置，不把模型波动混入定位测试。
- 真实模型语义测试单独调用当前模型服务，报告中保留具体响应，未扣用户积分
  或占用真实账号上传额度。
