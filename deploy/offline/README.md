# Ko-wiki 内网试点分发套件

本目录从 [SanChiaki/Ko-wiki](https://github.com/SanChiaki/Ko-wiki) 的单个 Git 提交生成。`REVISION` 为完整提交号，`manifest.json` 提供文件摘要。`source/` 是对应的应用、协议、示例与文档子集。技能目录链接已展开为普通文件。`batch.py` 与源码命令 `python -m kowiki batch` 使用同一套实现。

- `blank/` 只含 `project.yaml` 和 `draft.yaml`。既无项目历史，也无站点定义、决策、模板或已批准经验。
- `source/` 内有库自带的示例、回归用例和教学材料。正式学习进程只读取通用协议和分配给它的业务资料。请勿把分发目录作为语料库。不要开启 `--demo`。
- `requirements.lock`、`wheels/`、`ops/wheel-digests.json` 对应 CPython 3.12 的离线依赖。没有打包 Python、企业模型、服务证书、第三方工程工具、Office、字体或系统软件。
- `manifest.json` 便于检查解压是否完整。先从经批准的独立渠道校对压缩包 SHA-256，再运行包内脚本。
- `run.py` 只做分发检查与离线安装。使用有 `venv` 和 `ensurepip` 的 CPython 3.12，工作目录请放在分发目录外。解压后不要往本目录写密钥、虚拟环境、草稿或业务资料。

```sh
cd ko-runtime
python3.12 -I -B run.py verify
python3.12 -I -B run.py install "$HOME/ko-venv"
"$HOME/ko-venv/bin/python" -I -B batch.py --help
```

只有明确运行 `batch.py learn` 和 `batch.py propose` 才会向指定的推理端点发送数据。`batch.py prepare` 在本地为每个项目单独建空项目与资料快照，`freeze` 核实引用并保存候选，`combine` 按分组从原快照重新构造依据。输出一律需要复核，绝不自动发布。`check-split` 可由留出集保管人本地核对训练与验收的项目编号及完整文件摘要。

解压后的 `GUIDE.md` 提供完整部署流程。程序的权威入口是 `source/` 下的 `python -m kowiki --help`。其他业务可直接指定另一交付目标，不需要载入站点样例。

`ops/` 为单机 Linux 内网试点示例。域名和证书路径只作占位。服务默认不选模型，限回环。多用户访问先按手册配置专用账户、受管 TLS 入口与个人凭证。
