# API Scout · Offline API Testing Workbench

[English documentation](README.en.md) | 简体中文

> 轻量级离线接口测试与质量验证工具 | Python · Tk · MIT

API Scout 帮助学习者将合成 HTTP 记录整理为测试用例，明确预期结果、人工审核、执行本地受控测试，并查看可复验的报告。它不替代 Postman 或 pytest，也不是任意真实 API 的自动执行器。

## Who is it for? / 面向人群

For developers, software testers and learners who want an offline, inspectable workflow from synthetic HTTP records to reviewed test cases and evidence reports. No real credentials or external service required.

面向软件测试、后端/全栈开发人员与接口测试初学者。把测试输入、人工确认、实际结果和失败原因放在同一工作台，并提供中文新手视图和 JSON 专业视图；当前仅执行固定合成场景。

## Demo / 真实运行截图

以下截图由公开源码版在独立 Windows 环境中实际执行内置虚构样本生成，不含真实业务数据。

**1. 接口目录与人工审核**： [查看接口目录](docs/screenshots/01-interface-catalog.png)，先明确请求及预期，再逐条确认执行。

![人工审核：预览测试输入和期望值](docs/screenshots/02-review-before-run.png)

**2. 成功报告**：内置合成空气站场景 8 条确认用例全部通过。

![八条用例执行通过](docs/screenshots/03-report-eight-pass.png)

**3. 失败定位**：即使 HTTP 200，记录数预期 2、实际 1，依然正确判定失败；可切换为 [专业 JSON 视图](docs/screenshots/05-professional-json.png)。

![HTTP 200 但业务字段断言失败](docs/screenshots/04-report-assertion-failure.png)

## 中英文切换 / English support

默认按系统区域语言选择中文或英文。在主工作台点击 **中文 / English** 即时切换，保持当前导入、审核选择、报告和专业 JSON 原样。通用项目窗口打开时继承语言；先保存草稿并关闭该窗口，即可在主窗口切换。该设置在当前会话生效。

![English review and confirmation](docs/screenshots/06-english-review.png)

![English result and assertion explanation](docs/screenshots/07-english-failure.png)

## 核心能力

- 导入合成请求记录，整理接口、测试合同和草稿；人工审批与确认后执行。
- 默认新手模式显示中文说明，专业模式查看 JSON。
- 在固定离线合成场景中编辑 GET / PATCH 等用例，检查状态码、字段值与类型，区分缺失、null、布尔和整数。
- 查看 PASS / FAIL / TIMEOUT / CANCELLED 报告及历史；重置会话、可恢复归档。
- 受限 OpenAPI JSON 对照和用例导出；当前模型建议为模拟，不接真实 AI。

## 快速开始

下载完整源码或克隆仓库到独立可写目录。Python 3.11+，桌面需 Tk；无需第三方运行包。独立 Windows 验证使用 Python 3.14.4，其他版本和干净机未全面验证。

在根目录执行：

    python -IB scout.py import tests/fixtures/air.json
    python -IB check_source.py -v
    python -IB desktop.py

首条应接受 3 项；第二条运行 3 项标准库测试（含 8 条空气站用例）；第三条打开桌面工作台。

**体验一：空气站样本。** 导入内置样本，阅读并审批合同，核对预期，逐条确认，再执行已确认用例、保存并查看报告。模拟建议不代替确认。

**体验二：通用项目。** 进入通用测试项目，选库存示例，填写虚构项目名，保存、预览、确认执行；预期 HTTP 200、库存 7、available=true。再改预期状态为 404，保存并重新确认，观察 FAIL 报告。历史中切换或复制 JSON 不会重新执行。

## 范围与安全

仅供授权的离线隔离测试，当前公开样本均为虚构。请勿导入或上传真实 HAR、凭据、业务数据或未经授权的接口。真实 AI 模型、任意 API、广泛第三方兼容、干净机安装和二进制发行均未验证为公开支持项。运行会在工作副本生成本地数据和报告，请妥善备份。此仓只提供源码，不含 EXE 或完整私有回归套件。

复验与贡献、安全报告方式见 [SOURCE.md](SOURCE.md)。

## 参与和许可

个人项目，由 huiyoudefish-create 主导，使用 GPT、Codex、DSH 进行 AI 辅助研发与复核。设计参考 Reverse API Engineer，保留 [上游原作者声明](THIRD_PARTY_NOTICES.md)。

本公开源码按 [MIT License](LICENSE) 提供；第三方材料采用其各自许可。
