# 版本、依赖与授权范围

本应用的 Python 包为 `mall_ops`，本次空白安装版的版本号为 `0.4.17.1`。实测 ERPNext 16.54.0、Frappe 16.55.2 和 LibreOffice 25.2.3.2。安装程序从公开的 ERPNext 镜像构建，具体基础镜像和摘要见 `Dockerfile`，数据库与 Redis 镜像摘要见 `compose.yaml`。镜像中还会使用 Frappe、LibreOffice、中文字体和 Python 组件，安装时按其各自的软件包提供。

| 组件 | 项目与许可入口 |
| --- | --- |
| ERPNext，基础镜像版本 v16.54.0 | [ERPNext，GPL-3.0](https://github.com/frappe/erpnext) |
| Frappe Framework | [Frappe，MIT](https://github.com/frappe/frappe) |
| MariaDB、Redis | [MariaDB 许可](https://mariadb.com/kb/en/mariadb-licenses/) · [Redis 许可](https://redis.io/legal/licenses/) |
| LibreOffice、Noto 中文字体、Liberation 字体 | [LibreOffice](https://www.libreoffice.org/about-us/licenses/) · [Noto CJK](https://github.com/notofonts/noto-cjk) · [Liberation Fonts](https://github.com/liberationfonts/liberation-fonts) |

原有 `mall_ops` 包元数据声明 MIT；上游组件、附加集成、商标和素材分别适用各自的条款。通用收费单在安装时由源码生成。当前仓库用于私有分发。对外开源前，维护者需确认自研及受托开发部分的发布权、逐项保留必要的版权声明，并为实际分发范围提供相应的许可正文；若发布预构建镜像，还应审核镜像中软件及字体的再分发义务。
