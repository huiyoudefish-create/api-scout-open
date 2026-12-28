# API Scout · 从预期到判定

[English](README.en.md) · 源码版

同一个请求返回 HTTP 200，为什么一个用例通过，另一个失败？这个 Python/Tk 工作台把依据、断言、人工审核、执行许可和实际结果分开，让你能指出究竟哪一项与预期不符。

## 用两次练习看懂一次失败

在独立、可写的源码副本根目录操作，保留原始字节和目录结构。需要 Python 3.11 或更高版本，桌面需要 Tk。运行不依赖第三方 Python 包。以下命令依次读取合成样例、运行三项标准库检查、打开桌面。第二项含自动化的八个固定 AIR 合成用例，会使用本机回环。仅在允许该操作的环境运行。

    python -IB scout.py import tests/fixtures/air.json
    python -IB check_source.py -v
    python -IB desktop.py

1. 在空工作台主动点「五步预期练习」，选 A2。GET /demo/items 读取合成列表。
2. 阅读 S1-v1。第一条规定 HTTP 200，第二条规定 data 是数组。两项都选「文档规定」。待确认或冲突时可继续阅读，不能审核发送。
3. 选 200 和 array，核对后手动审核。审核不会发请求。
4. 单独准备，在 30 秒内亲自确认一次。仅连接程序自己的 127.0.0.1 临时端口。修改、过期或复测都要重新审核和许可。
5. 对照两行结果。A2 预期 PASS 只说明状态和类型匹配。重选 A1，HTTP 仍按文档，data 选「人工假设」并故意选 object。重新审核、准备、确认。实际为 array，预期教学 FAIL。没有证据据此判定后端缺陷、条数或库存。取消或阻塞也不能当作业务失败。

窗口内可展开报告，满 20 条须明确清空。关闭该窗口丢弃这些记录。主界面可切换中文、英文和专业视图，查看支持的详细证据和 JSON。

## 复验其他路径

- 在示例与历史中打开空气站练习，建立 V1 审核、审批合同、逐例预览确认后运行并对照报告。用 V2 练习预期值差异。通用测试项目可选库存示例、保存、预览、确认，修改预期后重新核对。独立的单次模拟和固定项目窗口保留各自的许可流程。
- 授权的本地合成 OpenAPI 或 Postman JSON 可做受限只读预览、草稿及审核。可用 scout.py 的 openapi、postman、draft-openapi、draft-postman 子命令，后接本机合成 JSON 的绝对路径。导入不会执行声明的端点。
- 下列命令演示离线比较及创建本地草稿。compare 的末项也可换为 arrays 或 missing。将 SHEET 换为草稿返回的 sheet_id。先看 show 输出，只有本人同意 V1 合同及对应预期才依次审批和确认。export 只输出数据，不发送请求。

    python -IB scout.py compare tests/fixtures/openapi_match.json air
    python -IB scout.py draft --contract tests/fixtures/air_contract_v1.json tests/fixtures/air.json
    python -IB scout.py show SHEET
    python -IB scout.py approve SHEET 1
    python -IB scout.py confirm SHEET AIR-01 1
    python -IB scout.py export SHEET 1 AIR-01

## 证据与边界

仅限合成练习。项目、草稿与历史报告可能写入本地，切勿使用真实流量、账号、密钥或业务数据。没有任意地址执行或真实模型调用，不能替代 Apifox 或 Postman。

已有一次 Windows 11 AMD64 26300.9457 源码试用记录，Python 3.14.4、Tk 8.6.15、1024×768、Tk scaling 1.33300533。记录覆盖自动化 A2、A1 和复测，另有本人手动 A2，对报告折叠、依据用语和缺项提示有改善反馈。未验证此精简目录在其他 DPI 的表现、无提示新人教学效果、独立系统资源事件或完整桌面矩阵。未提供可执行包。

个人项目，由 huiyoudefish-create 主导，使用 AI 辅助研发和复核。本公开源码按 [MIT License](LICENSE) 提供，第三方材料按各自许可，保留 [第三方声明](THIRD_PARTY_NOTICES.md)。
