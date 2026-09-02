<div align="center">
  <img src="./assets/workbench.svg" width="100%" alt="一张画着树莓派小电脑和连接线的手绘风工作台插画" />
</div>

# 嗨，我是 Zhang Wuyang 👋

📍 Moscow · 🎓 Moscow State University, Space Research Institute

[![Raspberry Pi Mastery CI](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/actions/workflows/ci.yml/badge.svg)](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/actions/workflows/ci.yml)
[![CodeQL](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/actions/workflows/codeql.yml/badge.svg)](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/actions/workflows/codeql.yml)
[![Latest release](https://img.shields.io/github/v/release/zwuyang9-commits/raspberry-pi-mastery-cn?display_name=tag&sort=semver)](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/releases/latest)

我是一名人工智能学习者，喜欢把复杂的问题拆成可以一步步复现的实践。目前专注于
**人工智能、树莓派、离线 AI 和本地化部署**，并持续整理真正运行过、值得留下来的代码与中文笔记。

I am an AI learner based in Moscow, studying at the Space Research Institute of Moscow State University.
I enjoy turning complex ideas into practical, reproducible projects, with a current focus on
**artificial intelligence, Raspberry Pi, offline AI, and local deployment**.

## 现在在做

### [raspberry-pi-mastery-cn](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn)

> 一套中文树莓派实践课程：从装好系统开始，一步步搭起离线智能中枢。

它不只记录“输入哪条命令”，也尽量说清为什么这样做、哪些坑容易遇到，以及出问题后怎么往回找。

目前已经整理出 10 个可以独立运行的模块，覆盖 GPIO 呼吸灯、DHT22/BME280 环境采集、
局域网设备 API、边缘视觉事件、本地自动化、能源调度、运行状态控制台、可校验备份、
审计查询和持久化动作队列。代码把真实硬件适配和模拟逻辑分开；没有真机验证的部分会明确标注，
不会把模拟测试写成硬件实测。

最新正式发布版是 [`v0.4.0`](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/releases/tag/v0.4.0)；
`main` 分支正在开发 `0.5.0`，已经加入跨进程文件锁、动作租约、指数退避、取消与终态归档，
并继续收紧规则、审计和备份输入的边界校验。主页上的版本徽章始终指向最新正式发布版。

**快速入口：**

- [从电脑上的模拟模式开始](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn#先在电脑上跑起来)
- [课程路线](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/blob/main/docs/CURRICULUM.md)
- [长期运行与局域网部署](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/blob/main/docs/DEPLOYMENT.md)
- [硬件与用电安全](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/blob/main/docs/SAFETY.md)
- [更新记录](https://github.com/zwuyang9-commits/raspberry-pi-mastery-cn/blob/main/CHANGELOG.md)

`Raspberry Pi` · `Linux` · `离线 AI` · `中文教程` · `可复现实践`

## 技术栈

`Python` · `FastAPI` · `pytest` · `Ruff` · `GitHub Actions` · `CodeQL` · `Linux` · `Raspberry Pi`

## 项目状态

- 自动测试、分支覆盖率、构建产物和安装冒烟由 GitHub Actions 持续验证。
- CodeQL 对提交代码执行安全分析，依赖更新由 Dependabot 跟踪。
- 局域网 API 默认仅允许本机写入；开放给其他设备前必须配置令牌。
- 硬件相关功能保留模拟入口，方便在普通电脑上复现和回归测试。
- 发布版本、部署说明和安全边界均在仓库内留有可追踪记录。

## 做东西时，我比较在意

- **先跑通，再变漂亮。** 可用比看起来厉害更重要。
- **能离线，就少一份依赖。** 本地优先，也更知道数据去了哪里。
- **步骤要能复现。** 把环境、前提和失败路径一起写下来。
- **中文技术资料也可以很扎实。** 不只做翻译，更希望把经验讲明白。

---

仓库还不多。我想先把手上的东西做实，再慢慢往这里搬。
