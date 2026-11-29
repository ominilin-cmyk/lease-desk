# Lease Desk

Lease Desk is a self-hosted tool for commercial property teams, built on ERPNext and Frappe. Review rent, service charges, and concessions for each payment period, then issue a Chinese PDF payment notice on your own computer. With AstrBot configured, authorized users can retrieve the archived PDF in QQ or WeChat.

Enter leases by hand or extract terms for staff to review. Run Qwen locally with Ollama, or send contract text to a configured online AI service. Billing and PDF generation work without AI.

One deployment also uses a separate WeChat extension to answer questions such as “When does this lease expire?” using lease records and archived contracts. That extension is not included in the download. [Contract Q&A and supported channels](optional/README.md#contract-qa)

**当前应用版本 0.4.17.1** · [下载此版本](https://github.com/ominilin-cmyk/lease-desk/releases/tag/v0.4.17.1) · [版本记录](CHANGELOG.md) · [业务应用 MIT](LICENSE) · [取件插件 AGPLv3 与第三方许可](THIRD_PARTY.md)

<a id="install-with-ai"></a>

## Install with AI · 用 AI 安装

Give either prompt to an AI assistant that can run commands on your computer.

把下面任意一段复制给能在你电脑上执行命令的 AI 助手。[手动安装](#install) · [从备份换机](#restore)

**English**

```text
Help me install Lease Desk on this computer: https://github.com/ominilin-cmyk/lease-desk
Read the README and use the latest release. On Windows, check WSL 2, Ubuntu, Docker and Compose,
then check for an existing Lease Desk instance and an available local port.
For a fresh installation, run the installer and verify that the site opens.
If I give you a backup folder, restore that complete backup directly into a new instance.
Keep existing instances intact. Verify the restored records and PDF attachments locally.
Give me the local URL, sign-in steps and a summary. Keep passwords and business records on this computer.
```

**中文**

```text
请帮我在这台电脑安装 Lease Desk：https://github.com/ominilin-cmyk/lease-desk
先读 README，使用最新发布版。在 Windows 上检查 WSL 2、Ubuntu、Docker 和 Compose，
再确认本机已有的 Lease Desk 实例和可用端口。
首次安装请从空白系统开始，运行安装脚本，并验证本机能打开站点。
如果我给了备份目录，就用完整备份直接恢复到新实例，保留原实例。
恢复后在本机核对已有合同、收费单和 PDF 附件。
最后告诉我本机访问地址、登录方法和验证结果。密码和业务资料只在本机处理。
```

<a id="integrations"></a>

## 从一份租约到一张收费单

新安装从空白项目开始。你可以按商业项目分别管理商户、铺位和租约。以一份虚构的季度付租合同为例，某商户应在同一批次支付 4 月至 6 月的租金和物业费，合同约定 4 月免租、物业费照收。

1. **按合同核费。** 在项目内录入两项费用，核对免租的月份和适用项目。整个租期已核清时，提交全租期应付计划。如果只核清这一季，提交这一个批次的单期收费核定。
2. **在本机出单。** 在按月出单页选商户，按费用期开始的 **4 月** 找到整个季度。核对减免后的租金、物业费和付款期限，生成中文 PDF。同一有效批次再打开时，拿到的是已经归档的那张单。[从建项目到出第一张单](#first-notice)
3. **在聊天里领回原单。** 到可领取日，在授权的 QQ 或微信会话发送 `收费单 YYYY-04`（将 YYYY 换成实际年份）。从回复中复制完整单号，再发 `收费单 完整单号`，即可领回归档的 PDF。管理员需要先在 AstrBot 安装随仓提供的取件插件，绑定项目并指定允许取件的私聊或群。QQ 需要配置官方机器人，微信还需另行提供适配器和文件传输组件。[机器人接入与试领](optional/README.md#astrbot) · [取件插件源码](optional/astrbot_plugin_mall_notices/)

## 在聊天里问合同条款

运营人员在外面接到商户电话，可以在已接入问答扩展的授权微信里直接问：“示例商户的合同什么时候到期？”也可以问履约保证金、水电费或指定期间的租金。匹配到多份合同时，先按编号选合同。答复会按可用资料标明合同台账、条款或原文页码，方便回去核对。

这条微信问答路径使用运营部署另配的业务资料插件。当前公开版随附的 AstrBot 插件支持 **QQ 和微信查找、领取收费单**；安装它不会启用条款问答。公开版也未提供 QQ 合同问答入口。[问法、资料来源与接入范围](optional/README.md#contract-qa)

## 合同录入可以选本地或在线模型

手工录入后即可核费、出 PDF。需要从合同或补充文件提取条款时，在项目首页打开 **设置 → 个人 AI 模型设置**。识别结果供录入时参考，租期、付款周期和金额仍由运营人员对照签署原件核定。

| 处理方式 | 合同文字在哪里处理 |
| --- | --- |
| 仅本地 | 用本机的 Ollama 运行 Qwen3.5-9B，转录需要识别的扫描页并提取条款。 |
| GPT 订阅 | 通过本机已登录的兼容 Codex 客户端，将待分析的合同文字发给订阅服务。 |
| 仅在线 | 将待分析的合同文字发给管理员配置的 OpenAI、Gemini 或 DeepSeek 模型。需要对应服务商的 API 密钥。 |
| 在线优先 | 先使用选定的在线模型。遇到连接超时、限流等服务不可用情况时，尝试已配置的本地 Qwen。 |

订阅和在线模式遇到需要转录的扫描页时，也要准备本地模型。实例使用者自行配置所选服务。[安装 Ollama、连接订阅或在线 API](optional/README.md#ai)

[安装一个空白系统](#install) · [出第一张收费单](#first-notice) · [启动或停止](#daily) · [完整备份](#backup) · [换电脑恢复](#restore) · [反馈问题或租赁场景](SECURITY.md)

<a id="install"></a>

## 安装一个空白系统

下面以 Intel 或 AMD 的 64 位 Windows 电脑为例。你会用到 Windows 自带的 PowerShell，以及开始菜单里的 Ubuntu。第一次安装需要联网。**如果已有备份要恢复，完成第 1～3 步就转到[换电脑](#restore)。**

1. **准备运行环境。** 如果电脑上已经能在 Ubuntu 里使用 Docker，可以直接做第 2 步。第一次接触这两个工具，请展开下面的准备说明。

   <details>
   <summary>第一次用 Windows 安装 Ubuntu 和 Docker</summary>

   在开始菜单搜索 **PowerShell**，右键选择“以管理员身份运行”，输入 `wsl --install -d Ubuntu-24.04`。按提示重启，从开始菜单打开 **Ubuntu 24.04**，创建自己的 Linux 用户名和密码。以后在这台电脑上安装、备份和恢复，都用这个 Linux 用户。[微软 WSL 安装说明](https://learn.microsoft.com/zh-cn/windows/wsl/install)

   Docker 负责把网页、数据库等服务一起运行。可以在 Windows 安装 Docker Desktop，启动后在 **Settings → Resources → WSL Integration** 为 Ubuntu 开启集成；也可以在 Ubuntu 内安装 Docker Engine 和 Compose 插件。选用其中一种方式即可。实际验证环境为 WSL 2、Ubuntu 24.04 和 Linux 容器。[Docker Desktop 设置](https://docs.docker.com/desktop/features/wsl/) · [Ubuntu 安装 Docker Engine](https://docs.docker.com/engine/install/ubuntu/)

   打开 Ubuntu，分别输入 `docker info` 和 `docker compose version`。前者应显示 **Server** 信息，后者应显示版本。程序镜像约 5.3 GB；下载和构建时还需要额外磁盘空间，之后的合同附件和备份也会占用空间。

   </details>

2. **下载程序。** 打开[此版本的发布页](https://github.com/ominilin-cmyk/lease-desk/releases/tag/v0.4.17.1)，在 **Assets** 下点 **Source code (zip)**，然后在 Windows 解压。找到**能看到 `install.sh` 的那一层文件夹**，把它命名为 `lease-app`，放到 `C:\ERP\lease-app`。后面的命令按这个位置编写。
3. **进入程序文件夹。** 在开始菜单打开 **Ubuntu**，输入下面这行。Windows 的 C 盘在 Ubuntu 里写作 `/mnt/c`。以后每次新开 Ubuntu 窗口，先用这行回到程序目录。

   ```bash
   cd /mnt/c/ERP/lease-app
   ```

4. **开始安装。** 在 Ubuntu 输入 `bash install.sh`。等终端显示“安装完成”和访问地址，再打开浏览器。首次下载中文字体和 PDF 转换组件可能需要一些时间。
5. **第一次登录。** 打开[本机项目选择页](http://localhost:18181/desk/mall-operations/mall-project-select)，账号填 `Administrator`。在 Ubuntu 输入 `bash manage.sh password`，查看这次安装为你生成的初始密码。登录后可以改密，请把新密码保存在自己的密码管理器中。

<a id="first-notice"></a>

## 从建项目到出单

1. **填公司，建项目。** 首次设置向导会让你选择语言、国家、货币、时区和财年，并填写公司名称。希望从空白开始时，跳过示例数据。完成向导后打开项目选择页，点 **新建商业项目**。这里的“公司”是经营主体，“商业项目”是你接下来要管理的商场、园区等。
2. **登记商户、铺位和合同。** 进入项目首页的 **合同与档案**，先建商户和铺位，再新建租赁合同并关联两者。上传签署原件，按原件填写租期、租金、物业费、付款周期和免租条款。使用 AI 提取条款时，也需要核对原件。
3. **填收款信息。** 在 **收费管理 → 项目收款设置** 填写出具单位、收款户名、开户行和账号。如果某份合同指定了其他收款资料，在该合同上填齐四项信息并注明出处。出单前再核对一次。
4. **核清这次该收多少。** 合同整个租期的收费规则都已核清，可以生成 **全租期应付计划**，核对后提交。若目前只核清一个付款批次，可以做 **单期收费核定**，填写该批次的费用起止日、原额、减免、付款期限和对应合同条款，再提交。
5. **生成并打开 PDF。** 在 **收费管理 → 按月生成收费通知单** 选择商户和**费用期起始月**。例如，某笔费用覆盖 4 月至 6 月，按这一批费用开始的 4 月查找。核对金额和付款期限，点击 **生成收费通知单 PDF**。同一有效批次再次点击会打开原单；整期全免时页面会提示无须付款。是否已经送达商户、是否已经到账，仍需分别核对。

<a id="daily"></a>

## 日常使用

平时直接在浏览器打开安装完成时给出的网址。以下命令都在 **Ubuntu 的程序目录**运行，每次只需选一条。

| 我想…… | 输入 | 接下来会看到什么 |
| --- | --- | --- |
| 暂时关闭 ERP | `bash manage.sh stop` | 各项服务停止，业务数据保留 |
| 继续使用 | `bash manage.sh start` | 服务启动后，在浏览器打开原来的网址 |
| 检查网页为什么打不开 | `bash manage.sh status` | 显示网页、数据库和后台任务的状态 |
| 查看安装时的初始密码 | `bash manage.sh password` | 仅在本机显示；自行改密后以新密码为准 |

<a id="backup"></a>

## 做一次完整备份

合同、收费单和附件存在运行 ERP 的电脑上。GitHub 提供程序；要保住已经录入的资料，还需要单独备份。建议在升级、换机、重装 Windows 或清理 Docker 前各做一次。

1. **选一个没人改资料的时间。** 请同事先保存并暂停录入、上传附件和出单，等后台导入完成。确认 ERP 已启动。若启用了定时发邮件或对外同步，换机前先暂停这些任务，等新机核对完再启用，以免两台电脑重复处理。换机时，把这次备份作为旧电脑最后一次录入后的副本。
2. **生成备份。** 在旧电脑的 Ubuntu 进入程序目录，运行：

   ```bash
   bash manage.sh backup
   ```

3. **把整批带走。** 命令成功后，在 Windows 上可以复制终端显示的“Windows 资源管理器地址”，粘贴到文件资源管理器的地址栏，再按回车。向上一级就能选中这次备份的整个文件夹。把这一整个文件夹加密另存到另一台设备、受控网盘或加密移动盘。复制后核对文件数量和大小。备份里有合同、附件和站点配置，请妥善保存解密密码。只在旧电脑上留一份，硬盘损坏时也会一起丢失。

<details>
<summary>怎样在 Windows 里找到备份？“Docker 卷”又是什么？</summary>

跨电脑传输时，可以用支持加密的压缩工具把整个备份目录打包，设置密码，在另一个目录试解压一次。使用允许存放业务资料的网盘或移动盘传输，把密码单独保管。换机恢复时先解压，传给安装命令的是解压后的文件夹。

脚本也会打印 Ubuntu 中的完整备份位置。如果没有看到 Windows 地址，在 Ubuntu 输入 `cd "备份位置"`，把引号内的文字换成实际路径。进入后执行 `explorer.exe .`，即可在 Windows 打开当前文件夹。

**Docker 卷**是 Docker 专门保存运行中数据的地方。默认实例名为 `commercial-erp-blank`，日常记录和附件存放在它自己的卷中。默认情况下，Ubuntu 用户的 `~/.local/state/commercial-erp/commercial-erp-blank/` 保存初始凭据和端口；导出的备份在其 `backups/` 下。`~` 是安装用户在 Linux 里的个人目录；若设置过 `XDG_STATE_HOME`，以终端实际打印的位置为准。删除数据卷、重置 Docker 或移除 Ubuntu 都可能清掉数据。

</details>

<a id="restore"></a>

## 在新电脑恢复原来的资料

**换电脑继续使用，需要这套程序和旧电脑最后一次完整备份。** 如果只想开一个新项目，就按[空白安装](#install)操作；如果想继续查看原来的合同和收费单，请按下面的顺序。

1. **在旧电脑做最后一次备份。** 按[做一次完整备份](#backup)导出。另记下一份已归档通知单的单号、金额和所属项目，方便在新机验对。备份完成后先暂停在旧机录入，避免之后补录的资料遗漏。
2. **把程序和备份分开放。** 在新电脑完成[安装说明](#install)第 1～3 步，下载与源站兼容、带恢复功能的程序。把加密传输的备份解密到仅自己可读的位置。举例来说，可以把**包含备份文件的那一层目录**放在 `C:\ERP-backups\transfer`。打开该目录应该能直接看到数据库备份、附件包、站点配置及新版生成的校验文件。请保留这些文件的原名。
3. **一次完成安装和恢复。** 打开新电脑的 Ubuntu，按下面示例执行。请使用带本节恢复命令的程序版本。如果备份放在别处，请把第二行引号内的路径换成实际位置。目标必须是新实例，**不要先运行空白安装**。

   ```bash
   cd /mnt/c/ERP/lease-app
   bash install.sh --restore "/mnt/c/ERP-backups/transfer"
   ```

4. **登录新系统。** 等终端显示安装完成，打开它给出的网址。用 `Administrator` 登录，初始密码在**新电脑**的 Ubuntu 里用 `bash manage.sh password` 查看。普通用户沿用备份时的账号资料。打开已有项目，找到第 1 步记下的合同和收费单，核对单号、金额，并实际打开原合同附件和收费单 PDF。
5. **确认后再切换。** 用日常账号登录，确认能看到获准管理的项目。在新机再运行一次 `bash manage.sh backup`，确认今后还可以继续备份。核对通过后，从新电脑开始录入，保留原备份。旧机上运行的 AstrBot、Windows 模型、订阅登录和本机 AI 转接需要另外迁移或重新配置。先用测试账户验证取件，再让商户连接新系统。[AstrBot 换机说明](optional/README.md#astrbot)

<details>
<summary>备份文件、实测范围和恢复中断后的处理</summary>

本版在同一台 Windows 电脑上，用相互独立的数据库和文件卷模拟了旧机和新机。恢复前后核对了虚构项目、签署合同、收费核定、单据金额及附件内容；管理员和普通用户均能登录，切换到另一个项目后无法读取原项目的私有 PDF。

- **新版备份**包含同一时间前缀的四件文件（数据库、公开附件包、私有附件包、站点配置），以及 `backup-checksums.json`。数据库记录了合同及单据，附件包保存原文件。默认导出的备份没有自动加密。即使管理员启用了站点自带的备份加密，随批保存的站点配置仍可能含有解密密钥，所以请把整个目录一起加密保管。校验清单用于检查复制后内容是否一致。
- **原生加密备份**也可使用上面的恢复命令。已实际验证首次开启此设置后生成备份，并用它在另一个全新实例恢复登录、金额和附件。
- **较早的备份**可能在一个目录内同时包含好几批文件。挑选同一时间前缀的四件原始文件，复制到一个单独目录再恢复。缺少任意一件或校验失败，应从旧电脑重新复制完整批次。仅恢复自己管理的同一系统的可信备份。
- **提示目标已存在**，说明该名称已用于安装。请保留现有系统，选一个新的实例名和空闲端口进行恢复，操作见下方“同一台电脑要同时保留两套系统”。
- **恢复中断**，保留完整备份，根据终端提示检查问题。尚在导入时，用原来的实例名、端口、同一批备份重跑恢复命令。避免在恢复目标上误做一次空白安装。
- **哪些设置要重配？** 数据库中的业务记录、用户和已保存的配置会随备份恢复；新站使用自己的数据库连接、网址和本机凭据。机器人取件允许名单及本机模型转接设置需要重新配置。已连接外部系统的部署，切换前请复核邮件、在线模型及其他账号设置。

</details>

## 常见问题

<details>
<summary>安装提示 Docker 连接失败，或者浏览器打不开</summary>

先启动你选择的 Docker 服务。回到安装时用的 Ubuntu，运行 `docker info`，确认能看到 Server 信息。进入程序目录后运行 `bash manage.sh status`。如果此前主动停止过，运行 `bash manage.sh start`。网址和端口以安装完成时的提示为准，默认入口只供本机访问。

</details>

<details>
<summary>已经录了合同，出单页还是找不到这一期</summary>

在项目选择页确认进入了正确的项目，在出单页核对签约商户和费用期开始的月份。查看全租期计划或单期核定是否**已提交**。系统还会核对签章依据、私有合同原件和收款信息。若合同条款或金额有变化，先完成重新核对，再生成通知单。

</details>

<details>
<summary>同一台电脑要同时保留两套系统</summary>

每套系统需要自己的实例名称和空闲端口。例如，在一个新 Ubuntu 窗口中，分别执行 `export COMMERCIAL_INSTANCE=commercial-erp-second` 和 `export COMMERCIAL_PORT=18182`，再执行本页的安装或恢复步骤。该窗口里的管理命令会指向这套实例。以后新开终端管理第二套时，先设回相同的实例名称。默认实例可以在另一个干净的终端管理。处理有业务数据的实例前，请核对名称和访问地址。

</details>

<details>
<summary>维护者使用的版本、发布检查和反馈说明</summary>

应用基于 ERPNext 和 Frappe。上游版本、依赖及授权范围见[版本说明](THIRD_PARTY.md)。发布前从待发布文件安装一个空白站点，核对业务记录为零；在单独实例用虚构合同核验出单、项目访问权限及备份恢复。扫描待上传文件和提交历史中的密钥，验收用合同、PDF、截图和日志留在仓库之外。

普通故障和私下报告安全问题的方法见[反馈说明](SECURITY.md)。

</details>
