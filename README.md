# Daily Tech Pulse · 每日技术情报

每天汇总 GitHub 趋势、AI 新闻、开发者工具和技术讨论。页面使用中文界面，保留外文原文和来源链接。

[GitHub Pages](https://yuhaven.github.io/tech-daily/) · [本地单文件](index.html)

## 阅读与操作

- **每日速览**把项目榜单与 AI、工具摘要放在同一页。窄屏先展示 4 个项目，点「查看完整榜单」可以带着周期和筛选条件继续读。
- **GitHub 趋势**默认保留来源顺序。可以切换日、周、月榜，用筛选按钮选择编程语言、按新增或累计 Star 排序。序号代表当前列表中的位置。
- **AI 前沿**和**技术与工具**默认交替展示两个来源的内容，各自保留原有顺序。可以单独看社区热议、媒体报道、Show HN 或热门讨论。
- 点标题查看详情，点外链箭头打开原文。评论数链接前往 Hacker News 讨论，有讨论编号时可用。
- 按 `/` 搜索所有周期、栏目和收藏。可用空格组合关键词，按回车打开第一条。按 Esc 返回，有搜索词时浏览器可能先清空输入框。
- 顶栏可切换中文优先、中英对照、仅原文和浅色、深色模式。未取得译文时直接显示原文。中文翻译可能出错，请以原文为准。
- 书签会在当前浏览器保存条目快照，换榜后仍可阅读。收藏、主题和语言偏好使用浏览器本地存储，不跨设备同步。清除网站数据会一并清除这些偏好。

## 本地构建

直接打开仓库中的 `index.html` 即可阅读。推荐通过同一个本地地址访问，避免浏览器对本地文件的存储和剪贴板限制。

只修改界面时，用 Python 3.12 在仓库根目录运行以下命令，无需重新采集。

```sh
python scripts/generate_site.py
python -m http.server 8123 --bind 127.0.0.1
```

打开 [本地预览](http://127.0.0.1:8123/)。构建仅依赖 Python 标准库，不访问网络。CSS、JavaScript、头像、图标和页头背景都嵌入单文件。禁用 JavaScript 时可以阅读静态链接列表。

需要更新数据时，先运行以下采集流程。这会更新仓库中的 JSON 快照。

```sh
python scripts/collect_github.py
python scripts/collect_news.py
python scripts/collect_tools.py
python scripts/generate_site.py
```

## 数据来源与时间

| 栏目 | 范围与排序 | 失败处理 |
| --- | --- | --- |
| GitHub 趋势 | GitHub Trending 日、周、月榜各取前 12 项。原始字段 `stars_today` 表示所选周期新增 Star | 改用 GitHub Search 查询期间新建仓库并按总 Star 排列，单独标明备用榜 |
| AI 社区热议 | 从 Hacker News 前 120 条中按标题筛选 AI 相关内容，按得分降序取最多 12 条 | 保留上次榜单 |
| AI 媒体报道 | 并发读取 TechCrunch、VentureBeat、The Verge、MIT Technology Review、Ars Technica 的 RSS 或 Atom。每源最多 4 条，合并去重后按发布时间取最多 10 条 | 跳过不可用的订阅，整组为空时保留上次快照 |
| 技术与工具 | Algolia 的 Show HN 和超过 100 分的 HN 讨论，各取近 30 天候选中得分最高的 12 条 | 分组保留上次数据 |

页面日期和更新时间采用最近一次成功采集的北京时间。每组数据保留采集时间，复用旧数据时在页面上方标明。新闻发布时间和采集时间分开展示。旧版快照没有分组时间时使用 `generated_at`。

每次只缓存当期项目的 GitHub 头像，无法获取时显示 GitHub 图标。公开来源内容与商标归原作者及权利人所有。

## 中文翻译与校订

翻译在生成快照时完成。阅读网页和运行 `generate_site.py` 都不会调用翻译服务。

1. 项目简介参考仓库名，新闻标题参考摘要、网址中的主题词或域名，媒体摘要参考标题。明显的双语简介会优先使用作者给出的中文。文件名、纯版本号和已有中文的内容不强制翻译。
2. 采集器尝试连接本机 `127.0.0.1:11434` 的 [Ollama Chat API](https://docs.ollama.com/api/chat)。本机默认使用已安装的 `qwen3:8b`，脚本不会自动给个人电脑安装模型。
3. 检查译文中的部分产品名、数字、币种、单位、倍率上限、否定和疑问语气。有问题的条目单独重试一次。检查只能发现部分问题，不能保证语义或事实准确。
4. 当模型不可用或译文不合格时，优先保留通过检查的缓存。默认允许把仍缺译文的公开内容交给 Google 翻译和 MyMemory，二者返回的译文也需通过检查。全部失败时页面显示原文。

无需重新采集即可更新翻译。下面的命令读写现有快照并重新生成网页，保留原始时间戳。

```sh
python scripts/translate.py
```

| 环境变量或 GitHub Actions 仓库变量 | 用途 |
| --- | --- |
| `PULSE_MODEL` | 本机默认 `qwen3:8b`，每日工作流默认 [`qwen3:4b`](https://ollama.com/library/qwen3:4b)。填 `off` 跳过模型，工作流也不会启动容器 |
| `PULSE_PUBLIC_FALLBACK` | 默认 `1`。设为 `0` 可关闭两个公共翻译接口，仅使用已配模型和缓存 |

每日工作流通过 [Ollama 容器](https://docs.ollama.com/docker) 在临时运行器上加载模型。模型准备限时 5 分钟，可能增加构建耗时。准备失败时继续采集。普通拉取请求检查不下载任何模型。

快照在 `title_zh`、`description_zh` 和 `snippet_zh` 旁记录对应的 `*_zh_source`。修订译文后把对应来源设为 `edited`，运行 `python scripts/translate.py` 同步各榜单。相同原文和上下文优先保留校订稿。自动翻译缓存带版本和引擎标识，修改翻译规则后可递增 `translation.VERSION` 让旧机器译文重新生成。

## 维护与发布

| 文件 | 职责 |
| --- | --- |
| [scripts/common.py](scripts/common.py) | HTTP 超时和重试、去重、分组回退和原子写入 |
| [scripts/translation.py](scripts/translation.py) | 按内容类型翻译、质量检查、重试与缓存 |
| [scripts/translate.py](scripts/translate.py) | 在保留快照时间的前提下重译并构建页面 |
| [scripts/generate_site.py](scripts/generate_site.py) | 校验链接、整理时间和展示字段、嵌入资源、生成静态备用列表 |
| [web/page.html](web/page.html) | 页面结构、导航、筛选器和对话框 |
| [web/reader.css](web/reader.css) | 颜色、排版、深色模式和响应式断点 |
| [web/reader.js](web/reader.js) | 浏览、筛选、搜索、收藏和键盘交互 |
| [web/ASSETS.md](web/ASSETS.md) | 图标与背景素材来源 |
| [采集与构建测试](tests/test_pipeline.py)、[翻译测试](tests/test_translation.py) | 离线回归测试 |

编辑源码后重新生成并一并提交 `index.html`。请勿直接编辑构建结果。离线测试不修改仓库快照。

```sh
python -m unittest discover -s tests -v
node --check web/reader.js
```

Node 仅用于可选的本地语法检查。[代码检查](.github/workflows/checks.yml)会在拉取请求和主分支推送时执行测试，并检查生成结果是否同步。

[每日工作流](.github/workflows/daily.yml)计划在北京时间每天 08:30 运行，也可手动触发。实际时间以任务完成为准。通过检查后采集、构建并提交快照，历史保存在 Git 中。Pages 发布目录仅包含生成的 `index.html`。构建任务上传站点产物后，独立的部署任务会等待产物可见，并在 GitHub Pages 接口短暂失败时重试。若部署失败，快照提交仍会保留；可在该次运行中选择「Re-run failed jobs」，只重试部署而不重新采集。若没有任何可用条目，构建中止并保留上次页面。

只发布已校订的快照时，在 GitHub Actions 的「Daily build & deploy」中选择 `main`，勾选「仅发布仓库里的快照」再运行。此模式跳过采集和翻译，核对构建结果与已提交的页面一致后发布，不影响次日定时更新。
