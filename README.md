# 商业租赁 ERP

在自己的电脑上管理商业项目、商户、铺位和租赁合同，核对一笔应收后生成中文 PDF 收费通知单。首次安装会建立系统表单、角色和通用收费模板。第一个项目、第一份合同和第一张正式通知单都由你创建。

## 在新电脑上安装

以下步骤适用于 Intel 或 AMD 的 64 位 Windows 电脑。实际验证环境为 Windows 上的 WSL 2、Ubuntu 24.04 和 Linux 容器。首次安装需要联网下载软件。此版在本机生成的应用镜像约 5.3 GB，数据库、构建缓存和将来上传的附件还会占用额外空间。

1. **准备 Ubuntu。** 在 Windows 开始菜单搜索 PowerShell，以管理员身份打开，输入 `wsl --install -d Ubuntu-24.04`。按提示重启，从开始菜单打开 Ubuntu，设置一个 Linux 用户名和密码。已经在用 WSL 2 的电脑可以沿用现有的 Ubuntu 24.04。[微软 WSL 安装说明](https://learn.microsoft.com/zh-cn/windows/wsl/install)
2. **准备 Docker。** 可以在这个 Ubuntu 内按官方指引安装 Docker Engine 和 Compose 插件；也可以使用已配置 WSL 2 集成、对该 Ubuntu 开放的 Docker Desktop。打开 Ubuntu，分别运行 `docker info` 和 `docker compose version`。前者应显示 Server 信息，后者应显示版本号。后续所有命令都在这个 Ubuntu 中用同一用户执行。[Ubuntu 安装 Docker Engine](https://docs.docker.com/engine/install/ubuntu/) · [Docker Desktop 的 WSL 设置](https://docs.docker.com/desktop/features/wsl/)
3. **下载程序。** 用有权限的 GitHub 账号打开本仓库，点绿色 **Code → Download ZIP**。在 Windows 中解压，把包含 `install.sh` 的那层文件夹命名为 `lease-app`，放到例如 `C:\ERP\lease-app`。也可以用已经认证的 Git 客户端克隆仓库。
4. **进入程序目录并安装。** 下面的路径对应上一步的示例；若选择了其他目录，请换成自己的路径。第一次会下载 ERP、数据库、中文字体和 PDF 转换组件，等待终端显示安装完成。

```bash
cd /mnt/c/ERP/lease-app
bash install.sh
```

5. **登录。** 在同一个终端运行下面的命令，在自己屏幕上查看首次登录密码。账号是 `Administrator`。打开[本机项目选择页](http://localhost:18181/desk/mall-operations/mall-project-select)。密码在本机随机生成，建议登录后修改并保存在自己的密码管理器里。

```bash
bash manage.sh password
```

## 第一次使用

若出现 ERPNext 首次设置向导，按提示选择语言、国家、货币、时区，填写自己的公司名称、简称和财年。要保留空白系统，请跳过示例数据。向导中的“公司”是 ERPNext 的经营主体，“商业项目”是商户、铺位和收费单的归属。完成向导后，再打开上面的项目选择页。

1. 点击 **新建商业项目**，输入自己的项目名称，进入项目首页。
2. 在 **合同与档案** 中建立商户和铺位。新建租赁合同，关联商户和铺位，录入适用期间、租金、物业费、付款周期、免租条款等信息，上传自己的签署依据。可手工完成整个流程。
3. 在 **收费管理 → 项目收款设置** 填好出具单位、收款户名、开户行和账号。核对适用的合同专用收款信息。系统将这些信息写入正式单据。
4. 整份合同已经核清时，使用 **全租期应付计划** 生成并核对各期金额，再提交。只核清某一期时，进入 **单期收费核定**，填写该期费用明细、起止日、付款依据和签署原件，核对后提交。
5. 进入 **按月生成收费通知单**，选择**费用期间开始的月份**和商户。核对本次完整付款批次的金额及期限，点 **生成收费通知单 PDF**。从单据打开已归档的 PDF。同一有效批次重新出单会复用原单。生成通知单之后，实际送达和实收应单独登记、核对。

**首次出单找不到合同？** 先检查当前商业项目、费用期起始月和商户，再查看全租期计划或单期核定是否已提交。一份保存为草稿的合同还需要核对本期收费依据。出单提示缺少收款资料时，回到合同或项目收款设置补齐。

## 日常开关和备份

在 Ubuntu 中进入程序目录，按需执行其中一条命令。

| 要做什么 | 命令 | 结果 |
| --- | --- | --- |
| 查看运行状态 | `bash manage.sh status` | 查看数据库、网页、后台队列等服务 |
| 暂时停用 | `bash manage.sh stop` | 停止本实例的服务，保留数据卷 |
| 重新启动 | `bash manage.sh start` | 用原数据继续使用 |
| 保存备份 | `bash manage.sh backup` | 导出站点数据库、公开及私有附件和站点配置；终端会显示保存位置 |
| 查看初始登录密码 | `bash manage.sh password` | 显示安装时产生的值；手动改密后以新密码为准 |

数据保存在本实例专用的 Docker 卷。默认实例名为 `commercial-erp-blank`。安装用户的 Linux 私有目录 `~/.local/state/commercial-erp/commercial-erp-blank/` 存放初始凭据、端口和导出的备份；设置了 `XDG_STATE_HOME` 时，目录在该位置下面。备份与密钥须加密另存。删除 Docker 数据卷、重置 Docker 或移除 WSL 发行版都可能造成业务数据丢失。准备更新版本或换机时，先做备份，并在单独实例验证恢复结果。备份操作会保留附件和站点加密配置；请把同一批生成的文件放在一起。

**安装遇到问题。** 如果终端提示无法连接 Docker，请先启动 Docker，再检查 Ubuntu 中的 `docker info`。如果网页打不开，确认使用的是安装完成时显示的端口，用 `bash manage.sh status` 查看服务。需要换端口时，在首次安装前执行例如 `COMMERCIAL_PORT=18182 bash install.sh`。同时运行另一套独立实例时，还需更换 `COMMERCIAL_INSTANCE`；日常管理须指定同一实例名。默认网页仅供本机访问。

## 交给新电脑上的 AI 安装

把仓库下载并解压后，打开对应目录，把下面的话发给新电脑上的 AI：

> 请先阅读本仓库 README，检查本机的 WSL 2、Docker 和 Compose，再按 install.sh 安装一个独立空白实例。若默认端口已有其他服务，请选空闲端口。安装后验证健康检查和登录页能打开。请把本机访问地址、查看初始密码的方法告诉我，保留空白项目列表，供我创建自己的第一个项目。

## 可选功能和发布信息

- [AI 识别与聊天取件](optional/README.md)说明各模式的数据去向、需要的组件和管理员配置。可以在完成手工出单后按需启用。
- [版本、依赖和授权](THIRD_PARTY.md)列出应用、上游软件与分发边界。
- [安全反馈](SECURITY.md)说明如何报告问题，避免把合同、凭据和个人信息贴入公开渠道。
