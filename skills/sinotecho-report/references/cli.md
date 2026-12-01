# 天工报表 Python 脚本

把整个 Skill 目录交给智能体。从该目录运行下列命令，使用 Python 3.10+ 标准库。

把 [报表参数](report.md) 中的第一个示例保存为 `report.json`，替换报表名称、标题行、数据集或静态数据、纸张设置和请求 UUID。这个文件采用天工的报表参数格式。

## 登录和查询数据集

使用单位提供的安装包时，直接运行 `auth login`。浏览器打开该单位的天工 BI 站点，登录并授权 `bi.reports.write`。站点已预设或有本机授权记录时，后续命令直接使用。通用安装包首次登录用 `auth login --host <天工 BI 地址>`，成功后 Skill 会记住此地址。

```sh
python scripts/sinotecho_report_creator.py auth login
python scripts/sinotecho_report_creator.py datasets --keyword 生产
python scripts/sinotecho_report_creator.py fields --dataset-id <数据集ID>
```

终端无法打开浏览器时可用 `auth login --no-browser` 获取本机授权页面地址。远程、无桌面环境可由宿主注入 `SINOTECHO_REPORT_TOKEN`。该变量接收已授权 `bi.reports.write` 的天工 MCP 访问令牌。浏览器授权按站点保存在当前用户目录，自动续期。可用 `auth status` 查看本地授权状态，`auth logout` 撤销缓存的授权。

### 安装包默认站点

分发时，用 Java 服务同一份 `BI_PUBLIC_ORIGIN` 和 `BI_MCP_ALLOW_HTTP` 环境设置，在仓库根目录运行 `python scripts/package-report-skill.py --output sinotecho-report.zip`。安装包随同发布交付，客户端首次直接运行 `auth login`。

打包命令在 `SKILL.md` 同级生成 `site.json`。Python 和 Node.js CLI 使用同一配置，示例如下。

```json
{"origin":"https://bi.example.com"}
```

线上命令依次使用 `--host`、`SINOTECHO_REPORT_HOST`、安装包的 `site.json`、上次成功登录的站点。升级前只有一条浏览器授权记录时也可直接沿用。临时切换可传 `--host`。无预设的通用包可以登录另一个站点来更新本机默认地址。注入 `SINOTECHO_REPORT_TOKEN` 时，通过命令、环境变量或安装包明确设置令牌所属站点。

### 内网 HTTP

仅在隔离内网需要使用 HTTP 时，在 Java 服务配置 `BI_PUBLIC_ORIGIN=http://bi.intranet:8080` 和 `BI_MCP_ALLOW_HTTP=true`。使用报表 Skill 的电脑也配置同一站点，例如 PowerShell：

```powershell
$env:SINOTECHO_REPORT_HTTP_ORIGIN = 'http://bi.intranet:8080'
python scripts/sinotecho_report_creator.py auth login --host 'http://bi.intranet:8080'
```

使用按部署配置生成的安装包时，HTTP 设置随默认站点交付。通用包或临时指定其他内网 HTTP 站点时，Python 和 Node.js CLI 都需要精确匹配 `SINOTECHO_REPORT_HTTP_ORIGIN`，其中只填协议、主机和非默认端口。HTTP 连接会明文传输登录信息及令牌，公网入口使用 HTTPS。本机回环地址无需额外配置。

## 确认后正式保存

智能体或自动化环境先运行预览并显示返回的目标站点 `origin` 与报表摘要 `after`。取得用户确认后，使用原配置、同一站点和确认记录保存。确认记录存放在本机私有临时目录。

```sh
python scripts/sinotecho_report_creator.py preview --config report.json --review review.json
python scripts/sinotecho_report_creator.py --config report.json --review review.json --yes
```

保存成功会输出报表 ID、编辑地址和预览地址。交互终端可直接运行 `python scripts/sinotecho_report_creator.py --config report.json`，查看摘要后输入 `y`。如果保存结果不确定，用原配置和确认记录核验。

```sh
python scripts/sinotecho_report_creator.py verify --config report.json --review review.json
```

## 生成离线设计

使用静态明细或内联数据集的报表可在本机生成，不需要站点地址或登录。分组和图表与在线命令用同一份配置。

```sh
python scripts/sinotecho_report_creator.py compile --config report.json --output report-design.json
```

在天工报表中心选择「导入报表」并打开文件。绑定已有数据集的报表使用在线创建，到服务端校验数据集权限和字段。

## 从 Python 程序调用

将 Skill 的 `scripts` 目录加入 Python 导入路径。用 `write_config` 写入同样的天工 JSON，`compile_design` 可离线生成可导入文件。在线流程调用 `preview(config_file, review_file)` 并展示 `origin` 和 `after`，取得用户确认后再调用 `save(config_file, review_file, confirmed=True)`。管理操作另传 `manage=True`。保存结果中断时用 `verify(config_file, review_file)` 核验原请求。在线函数沿用 CLI 的站点选择顺序，也接受显式 `host`。
