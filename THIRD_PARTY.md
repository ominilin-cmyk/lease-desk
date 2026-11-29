# 代码来源与许可

Lease Desk 是基于 ERPNext 和 Frappe 开发的独立项目。下载源码、单独复制取件插件和分发已构建的镜像，涉及的文件和许可各有不同。

## 仓库内的源码

| 路径 | 来源和许可 |
| --- | --- |
| [商铺业务应用](mall_ops/)、[部署与维护脚本](deploy/)、[AI 转接](optional/ai/)及项目文档 | 本项目作者可授权的原创部分采用 [MIT](LICENSE)。业务应用在[包元数据](mall_ops/pyproject.toml)中声明 MIT，并在[应用包内](mall_ops/mall_ops/license.txt)附上正文。通用收费单由[模板生成代码](mall_ops/mall_ops/standard_template.py)在安装时创建。 |
| [compose.yaml](compose.yaml) | 部署编排参考 Frappe Docker 的服务布局、站点配置命令和 MariaDB 配置。Lease Desk 固定镜像摘要，通过文件传入数据库凭据，并将默认网页端口绑定在本机。参考版本为 `adb65c3e6bea083095bb88dc45f589ab37ead072`，原版权属于 Frappe Technologies Pvt. Ltd.。分发时请保留随仓的 MIT 声明。[上游服务编排](https://github.com/frappe/frappe_docker/blob/adb65c3e6bea083095bb88dc45f589ab37ead072/compose.yaml) · [数据库配置](https://github.com/frappe/frappe_docker/blob/adb65c3e6bea083095bb88dc45f589ab37ead072/overrides/compose.mariadb.yaml) · [原始许可正文](LICENSES/frappe_docker-MIT.txt) |
| [AstrBot 收费单插件](optional/astrbot_plugin_mall_notices/) | 本项目的插件负责查单、核对项目和会话授权、回传归档文件，在 AstrBot 内加载。作者将此目录单独按 **AGPL-3.0-only** 授权，复制或分发时请带上目录内的[许可正文](optional/astrbot_plugin_mall_notices/LICENSE)。插件通过网络调用的 [ERP 取件接口](mall_ops/mall_ops/astrbot_notices.py)属于业务应用。 |

## 安装时获取的组件

安装程序拉取上游镜像，并在构建时安装 PDF 工具和字体。本仓库提供源码和构建方法。若分发已构建的镜像，须按镜像实际内容保留各组件的版权、许可和通知，并为有此要求的组件提供对应版本的源码或符合许可的获取方式。

| 组件 | 用途与许可 |
| --- | --- |
| ERPNext 16.54.0、Frappe Framework 16.55.2 | ERPNext 提供业务基础，Frappe 提供表单、权限和后台任务。两者分别采用 GPLv3 和 MIT。包含 ERPNext 的组合发布须遵守适用的 GPL 条款。[ERPNext 许可](https://github.com/frappe/erpnext/blob/v16.54.0/license.txt) · [Frappe 许可](https://github.com/frappe/frappe/blob/v16.55.2/LICENSE) · [基础镜像摘要](Dockerfile) |
| MariaDB 11.8、Redis 8.6 | 数据库、缓存和任务队列。MariaDB Community Server 采用 GPLv2。Redis 8 提供 AGPLv3、RSALv2 和 SSPLv1 三种许可选择。[MariaDB](https://mariadb.com/products/community-server/) · [Redis 各版本许可](https://redis.io/legal/licenses/) · [镜像摘要](compose.yaml) |
| LibreOffice Writer、Noto CJK、Liberation Fonts | 将通知书排为中文 PDF。验证环境使用 LibreOffice 25.2.3.2。构建时安装发行版的软件包，字体与办公软件分别保留各自许可。[LibreOffice](https://www.libreoffice.org/about-us/licenses/) · [Noto CJK](https://github.com/notofonts/noto-cjk) · [Liberation Fonts](https://github.com/liberationfonts/liberation-fonts) |
| Python 文档与网络依赖 | 基础环境提供 pypdfium2、pypdf、Pillow、lxml 和 Requests，用于 PDF 读取、扫描页处理、文档与网络操作。[构建时的依赖检查](Dockerfile) · [pypdfium2 和 PDFium 的许可说明](https://github.com/pypdfium2-team/pypdfium2#licensing) |

## 按需接入的外部程序与服务

| 集成 | 随仓提供的内容及外部依赖 |
| --- | --- |
| AstrBot 与 QQ／微信 | 仓库附取件插件。AstrBot 主程序采用 AGPLv3，插件使用其运行环境中的 aiohttp 和 QQ Bot Python SDK。微信另需会话适配器和文件传输组件。部署者自行配置平台账号及权限。[AstrBot](https://github.com/AstrBotDevs/AstrBot) · [上游插件指南](https://docs.astrbot.app/dev/star/plugin-new.html) · [aiohttp](https://github.com/aio-libs/aiohttp) · [QQ Bot SDK](https://github.com/tencent-connect/botpy) · [接入说明](optional/README.md#astrbot) |
| Ollama、Qwen3.5-9B | 本仓库提供转接程序及[模型配置](optional/ai/Modelfile)。使用者另装 Ollama、下载模型。Ollama 采用 MIT，Qwen3.5-9B 的官方模型卡标明 Apache-2.0。[Ollama 许可](https://github.com/ollama/ollama/blob/main/LICENSE) · [Qwen 模型卡](https://huggingface.co/Qwen/Qwen3.5-9B) |
| GPT 订阅、在线模型 API | 订阅模式使用部署者本机已登录的兼容 Codex 客户端。在线模式调用管理员配置的 OpenAI、Gemini 或 DeepSeek API。账号、模型访问及相应条款由所选服务商提供。[实际路由](mall_ops/mall_ops/ai_models.py) · [合同文字的去向](optional/README.md#ai) |
