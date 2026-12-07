# 知更智能体 Robinet

为技术教程核对版本与条件的免登录网页。读者可以检查某句话在目标版本是否适用，作者可以导出带原文位置、判断依据和官方来源的修订清单。

## 评委体验

1. 在首页选择「Compose 配置」。证据页会显示原句、适用环境与默认展开的官方摘录。
2. 核对 version 字段的兼容性，可以修改已填入的样例参考。点击「确认这条判断」，再点「查看报告」并导出 JSON 或 Markdown。
3. 在引文实验室校验真实引文，再改动一个实词重试。也可载入历史核验记录，逐条复核 Next.js 三条模型建议，或粘贴自己的教程。部署实时服务并配置知乎 Access Secret 后，还可在首页搜索知乎内容、选用摘要并打开原文。

页面底部可打开[产品说明计划书](web/product-plan.pdf)。[在线体验](https://burneko.github.io/Robinet/)可直接核验与导出。本次提交版将输入、核对证据和导出报告分成三个窗口。公开演示免账号使用。

## 运行与打包

从仓库根目录运行，使用 Python 3.10 或更高版本：

```sh
python3 -m http.server 8080 --bind 127.0.0.1 --directory web
```

访问 http://127.0.0.1:8080 。生成 WorkBuddy 发布包：

```sh
python3 tools/package_workbuddy.py Robinet-WorkBuddy.zip
```

静态包解压后以根目录的 index.html 为入口发布，保留同级的 product-plan.pdf。评委端资源已内嵌，无需安装依赖、登录或配置密钥。知乎站内搜索和 DeepSeek 实时核验需按[后端接入说明](docs/实时服务.md)部署 Docker 服务并在服务端配置凭据。刷新页面会清除当前核验，请先导出报告。

[产品说明书](docs/产品说明书.md)介绍入口、目标、功能和体验步骤。详细处理逻辑与来源说明见[核验机制](docs/核验机制.md)。

## 工程结构

| 路径 | 内容 |
| --- | --- |
| web/ | 可发布前端、证据快照、历史运行、产品说明计划书 |
| web/core.mjs | 陈述拆分、复核条件、报告结构和 Markdown 导出 |
| web/lab.mjs | 引文最短长度、空白归一化和逐字命中定位 |
| local/ | 独立运行的原型服务、配套前端和模拟提供方测试 |
| service/ | 同源实时服务、知乎站内搜索、DeepSeek 核验、匿名访问统计 |
| assets/ | 网页风格作品展示图、正方形知更鸟图标 |
| tools/ | 将网页和数据打包成可独立运行的静态入口 |
| tests/ | 公开版业务逻辑测试 |

公开版用浏览器规则和有日期的证据快照处理输入。local 下的原型支持实时检索：运行 python3 local/serve.py --live，在终端隐藏输入自己获授权的知乎凭据，按服务输出地址访问。前端不会接收密钥，发起实时任务才会调用外部服务。每次任务最多全网搜索、知乎搜索和直答各一次。默认保留一次免费额度，保护策略详见 local/agent.py。

## 测试与数据来源

```sh
node --test tests/core.test.mjs
python3 -m unittest discover -s local/tests
```

7 条展示陈述覆盖 Next.js、Python venv 和 Docker Compose。2026-11-26 的一批真实响应给出三条建议，记录包含证据快照来源、任务轨迹与原始响应。另有结构校验失败的早期样本。上述案例用于说明功能与失败路径，准确率需另行独立标注评测。

官方文档摘录、搜索摘要与模型产物按来源保留；每条证据的 URL、适用范围和快照时间见 web/fixtures.json 与 web/validated-run.json。代码采用 [MIT 许可证](LICENSE)，第三方材料的权利归各自权利人。

实时 DeepSeek、知乎站内搜索、可选知乎 OAuth 登录和访问统计的配置见[后端接入说明](docs/实时服务.md)。[展示图](assets/Robinet-展示图.png)可用于作品介绍。
