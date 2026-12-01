# 天工报表 Skill

在智能体中用自然语言、字段清单或截图创建和管理天工 BI 可编辑报表。支持明细、分组统计、图表、多工作表和打印版式。

## 安装

在支持 Agent Skills 的客户端中使用本仓库的 GitHub 地址，或使用 GitHub 的组织名与仓库名简写。

```text
npx skills add sinotecho/skills --skill sinotecho-report
```

## 首次使用

把你的天工 BI 地址告诉智能体，按提示打开浏览器登录并授权。在 Skill 目录使用命令行时，可以运行下面的命令，并将示例地址换成你的 BI 地址。登录成功后，Skill 会记住该站点。Python 命令需要 Python 3.10 或更新版本。

```sh
python scripts/sinotecho_report_creator.py auth login --host https://bi.example.com
```

可以从一句需求开始，例如“创建一份生产日报，包含生产日期、产线、班次、计划产量和实际产量，使用 A4 横向打印”。确认预览里的站点和报表内容后即可保存。

[Skill 说明](skills/sinotecho-report/SKILL.md) · [命令行和内网配置](skills/sinotecho-report/references/cli.md)
