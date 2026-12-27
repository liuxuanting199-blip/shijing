# 拾镜 · Shijing

拾镜是面向电商团队的短视频创作平台。用一个商品 SKU 组织素材，选择镜头、修改分镜文案，在制片看板跟踪审核和渲染进度，最后导出成片、字幕和版本记录。

[查看通勤包样片](assets/agent-demo.mp4) · [查看分镜数据](assets/demo.json) · [团队版启动脚本](team/Team.cmd)

<img src="assets/lookbook.png" alt="通勤托特包的上肩、肩带、收纳和外观四张示例图" width="320">

## 第一次运行

以下步骤适用于 Windows，建议使用 JDK 17、Maven 3.9、Python 3.13 和 Node.js 22。首次安装需要联网。先在 PowerShell 中执行

```powershell
git clone https://github.com/liuxuanting199-blip/shijing.git
cd shijing
npm ci --prefix tools/popost
```

**个人版**　双击根目录的 [Start.cmd](Start.cmd)，脚本会创建 Python 虚拟环境、安装依赖并构建 Java 服务。打开 [本地工作台](http://127.0.0.1:18280/)，从商品资产中心选择示例商品，检查分镜、标题和镜头顺序，再渲染视频。使用 [Stop.cmd](Stop.cmd) 停止。

**团队版**　启动 Docker Desktop（Linux 容器），首次运行前拉取依赖镜像。以下命令从仓库根目录执行。

```powershell
cd team
powershell -NoProfile -ExecutionPolicy Bypass -File .\init.ps1
docker compose --env-file .runtime/team.env pull mysql redis minio prometheus
.\Team.cmd
```

打开 [团队工作台](http://127.0.0.1:18380/)。初始账号保存在本机的 `team/.runtime/first-login.txt`，请勿分享该文件或整个运行目录。用 [team/Stop.cmd](team/Stop.cmd) 停止容器。团队启动入口使用模拟云端服务，本地视频合成仍由 FFmpeg 完成。

AI 分镜需要本地 Ollama 服务和模型，默认使用 `qwen3.5:4b`。如模型不可用，请先检查服务和模型名称。发布到外部平台、实际收付款需另行处理。

## 开发与测试

| 目录 | 内容 |
| --- | --- |
| [web](web/) 和 [src](src/) | 个人版 Vue 界面、Spring Boot 服务和测试 |
| [engine](engine/) | 素材选择、分镜规划、参考视频分析及合成 |
| [team](team/) | 团队版服务、制片看板、权限和交付流程 |
| [team/pipeline](team/pipeline/) | 团队版媒体处理与模型适配 |

个人版前端已附构建产物。修改后进入 `web` 执行 `npm ci` 和 `npm run build`，然后在根目录重新执行 `mvn package`。团队前端在 `team/web` 执行 `npm ci` 和 `node team-build.mjs`。

根目录运行 `mvn test`，安装引擎依赖后运行 `python -m pytest engine -q`。当前有三个分镜测试未通过，涉及不合规文案的处理、离线回退和多轮重写。部分额外验收脚本依赖本地素材和运行环境，仓库不包含私人工作数据或历史交付包。

## English

Shijing is a short-video production workspace for e-commerce teams. Organize product photos by SKU, review storyboards, render clips locally and export approved deliverables. The Windows launchers support a personal workspace and a Docker-based team edition. The team launcher simulates cloud providers. Local AI planning requires Ollama.
