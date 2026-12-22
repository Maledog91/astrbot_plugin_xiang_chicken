<div align="center">
  <img src="https://raw.githubusercontent.com/Maledog91/astrbot_plugin_xiang_chicken/main/logo.png" width="160" alt="小祥找鸡 Logo" style="border-radius: 20px;">
  <h1>小祥找鸡 (AstrBot 识图找人插件)</h1>
  
  <p>基于 AstrBot 与 SerpApi (Google Lens) 的识图找人插件。</p>
  <p>支持识别图片中的 X 账号、核对原博主、Kemono 反查与 FxTwitter 看图。</p>

  <br>

  <!-- 徽章墙 -->
  <p>
    <a href="https://github.com/AstrBotDevs/AstrBot" target="_blank"><img src="https://img.shields.io/badge/AstrBot-Plugin-orange?style=flat-square" alt="AstrBot"></a>
    <a href="https://www.python.org/" target="_blank"><img src="https://img.shields.io/badge/Python-3.10+-blue?style=flat-square&logo=python&logoColor=white" alt="Python"></a>
    <a href="https://serpapi.com/" target="_blank"><img src="https://img.shields.io/badge/SerpApi-Google%20Lens-yellow?style=flat-square" alt="SerpApi"></a>
    <a href="https://github.com/Maledog91/astrbot_plugin_xiang_chicken/releases" target="_blank"><img src="https://img.shields.io/badge/Version-v1.0.2-green?style=flat-square" alt="Version"></a>
    <a href="./LICENSE" target="_blank"><img src="https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square" alt="License"></a>
    <a href="https://github.com/Maledog91/astrbot_plugin_xiang_chicken/issues" target="_blank"><img src="https://img.shields.io/badge/Status-Beta-yellow?style=flat-square" alt="Status"></a>
  </p>

  <br>

  <!-- 快捷导航 -->
  <p>
    <a href="#-项目简介">项目简介</a> ·
    <a href="#-功能特性">功能特性</a> ·
    <a href="#-安装与使用方法">安装与使用方法</a> ·
    <a href="#-配置说明">配置说明</a> ·
    <a href="#-核心依赖与资源">核心依赖</a> ·
    <a href="#-重要注意事项">注意事项</a> ·
    <a href="#-开源协议">开源协议</a>
  </p>
</div>

---

## 📖 项目简介

**小祥找鸡** 是一个运行在 AstrBot 上的识图找人插件。引用一张包含人物的图片，插件会通过 SerpApi 提供的 Google Lens 结果提取候选 X 账号，并尽可能追溯到原博主。

只依赖 Lens 结果很容易被高仿号、搬运转推和无关结果误导。本插件增加了 X 原帖核对、近期媒体比对、图片哈希核对与 RT 证据统计：优先选择能对应到原帖的账号；原帖较老、近期媒体里找不到时，再用多个 `RT @某人` 线索兜底；实在无法确认时会把候选列出来，而不是硬猜。

## ✨ 功能特性

- 🔍 **多源候选提取**：支持 X 直发、`(@xxx)` 括号、`x.com/...` 链接、`RT @xxx` 等来源；只使用精准/视觉匹配结果，不启用噪声较大的“全部”结果或额外网页搜索。
- 🧾 **原博主核对**：
  - 优先查 Lens 结果中的推文链接；没有链接时，翻候选账号近期媒体，结合标题标签和图片哈希寻找同图。
  - 综合发布时间、证据数量、粉丝数和直发标记排序；转发会尽量追到原博主。
  - 原帖太老、近期媒体找不到时，统计多个 `RT @某人` 作为原推兜底；只有证据明确领先时才采用。
  - 多个候选仍无法确认时，会列出候选项并提示手动核对。
- 🌐 **FxTwitter 网络容错**：账号与媒体查询带超时、重试、直连回退和 Jina 代理兜底，并对账号信息做短期缓存，减少 X 接口偶发失败。
- 🖼️ **看图**：
  - 识图成功后，可在时效内引用结果消息发送看图指令，抓取该账号近期媒体中最多 10 张图片。
  - 图片获取有 FxTwitter API → fxtwitter media.xml → Nitter RSS 的多级回退。
  - 发送时优先使用本地路径；失败会压缩后改用 base64 重试。临时文件会延迟清理。
  - 发送成功后可按设置自动撤回。
- 📚 **Kemono 反查**：遇到 Kemono 链接时会尝试查找关联 X 账号；只在 Lens 步骤没有得到有效候选时作为补充，不干扰正常识图结果。
- 🤖 **AI 人格化拦截**：白嫖、已阅、超时、冷却等场景的拦截提示会交给当前 AstrBot 对话模型，按已配置的人格生成；提示词可在后台修改。
- 🛡️ **权限与控制**：支持群白名单、禁用找鸡/看图的群、找鸡冷却、看图时效和一次查看等限制，减少重复索取和刷屏。

## 🚀 安装与使用方法

### 第一步：安装插件

在 AstrBot WebUI 的插件管理中点击“从 URL 安装”，填入本仓库地址：

`https://github.com/Maledog91/astrbot_plugin_xiang_chicken`

等待拉取完成并重载插件。依赖只有 `aiohttp` 和 `Pillow`，`requirements.txt` 已声明。

### 第二步：配置 SerpApi API Key

1. 前往 [SerpApi](https://serpapi.com/) 注册账号，获取 API Key（有免费额度）。
2. 在 AstrBot 后台 → 插件管理 → 小祥找鸡 → 配置。
3. 将 Key 填入 `SerpApi API Key`。

没有 Key 无法完成 Google Lens 识图；其他功能也可能受到影响。

### 第三步：网络与代理

- 查号主要依赖 SerpApi，正常访问其服务即可。
- 原帖核对和看图会访问 FxTwitter；如果所在网络无法直接访问 X/FxTwitter，建议开启代理。
- 看图功能需要能够下载 X 图片，未开启代理时可能表现为超时或图片获取失败。
- SerpApi 或 X 接口偶尔不稳定，插件会尝试重试或备用地址，但仍可能失败，稍后再试即可。

### 第四步：使用指令

默认指令如下：

- **识图找人**：引用一张图片，发送 `小祥找鸡`。
- **看图**：发起识图的人，在时效内引用返回结果的消息，发送 `小祥看图`。

## 🧩 配置说明

- **SerpApi API Key**：必填，用于 Google Lens 识图。
- **是否开启看图**：开启后才能使用看图功能。
- **看图自动撤回(秒)**：发送后自动撤回消息的时间；设为 `0` 可关闭撤回。
- **找鸡冷却时间(秒)**：同一用户短时间重复识图的冷却。
- **群聊白名单 / 禁用群**：控制哪些群可以使用找鸡功能。
- **禁用看图群**：单独禁止看图功能的群。
- **AI 提示词**：白嫖、已阅、超时、冷却、禁用群、未开看图、未引用等场景的提示文本。

## 🔗 核心依赖与资源

| 资源 | 说明 |
| :--- | :--- |
| [SerpApi](https://serpapi.com/) | Google Lens 识图结果来源，需要自己的 API Key |
| [FxTwitter API](https://api.fxtwitter.com) | 获取 X 账号资料、推文与媒体 |
| [Kemono](https://kemono.su) | 部分链接下的 X 账号反查来源 |
| [AstrBot 官方文档](https://docs.astrbot.app) | 机器人框架使用与配置指南 |
| [Pillow](https://python-pillow.org/) | 图片下载后的压缩与发送前处理 |

## ⚠️ 重要注意事项

> 1. **识图有误差**：Google Lens 给出的候选不一定 100% 对应真人；插件会尽量核对并列出候选，请自行确认，开发者不承担认错人的责任。
> 2. **网络环境**：Google Lens、FxTwitter、Kemono 都是第三方服务，访问情况受网络和代理影响。图片相关功能可能需要代理；错误提示中的连接失败不一定是插件逻辑问题。
> 3. **额度与风控**：SerpApi 有调用配额，X/FxTwitter 也有访问限制。请合理设置冷却和看图频率，避免无意义消耗或触发风控。
> 4. **第三方接口变化**：X、FxTwitter、Kemono 的接口和访问策略可能变化；插件已有超时、重试和备用通道，但不能保证长期不变。
> 5. **隐私与合规**：本插件仅用于查询图片中的公开账号线索，请遵守当地法律法规与平台规则，不要用于骚扰、跟踪或侵犯他人隐私。

## 💬 反馈与致谢

遇到 Bug 欢迎前往 [Issues](https://github.com/Maledog91/astrbot_plugin_xiang_chicken/issues) 反馈。

这个插件是个人业余项目，维护精力有限，更新随缘，不保证实时响应。

特别感谢 **路过の复读姬** 和 **谷Eileen** 提供的技术与灵感支持；也感谢 SerpApi、FxTwitter、Kemono 等第三方服务。

## 📝 更新日志

### v1.0.2 (2026-12-22)
- **原博主核对与 RT 兜底**：增加推文/近期媒体核对、图片哈希比对；原帖较旧时用多个 `RT @某人` 证据兜底，多候选无法确认时输出候选。
- **FxTwitter 容错**：增加超时、重试、直连/Jina 回退和短期缓存。
- **看图发送修复**：`file://` 发送失败时压缩后 base64 重试；补充 FxTwitter → media.xml → Nitter 的图片源回退。
- **文档与元数据**：README、metadata 按开源仓库格式整理；补充依赖声明。

### v1.0.1 (优化版)
- **移除高频词反推**：解决 Google 强搜抓取大量无关号/高仿号干扰最终结果的问题。
- **重构提取逻辑**：拉黑 TheFap 等干扰站，直发优先，RT 仅作兜底。
- **修复权限冲突**：解决“自己看过了”被误判为“白嫖”的问题。
- **动态头像适配**：合并转发时自动获取当前机器人头像与昵称。
- **AI 提示词优化**：默认文案更贴合专属人格，并加入防 AI 拒答拦截。

### v1.0 (初版发布)
- 支持多源账号提取与 Kemono 深度反查。
- 支持智能高频词反推。
- 接入大模型动态生成拒绝文案。
- 推特看图功能上线（限制近期 10 张），支持自动撤回。
- 完善冷却与权限控制。

## 📄 开源协议

[MIT License](./LICENSE)

> ⚠️ **免责声明与使用限制**
> 
> 1. 本插件 **仅供小范围个人学习与技术交流**，严禁用于任何商业用途、倒卖或大规模公开滥用。
> 2. 使用本插件产生的一切 **法律后果** 与连带责任（包括但不限于因滥用导致的法律纠纷、以及 QQ 账号被风控、封禁、群聊被解散等），均由使用者自行承担。作者不对任何因使用或滥用本插件而引起的任何直接或间接的损失负责。

*PS：以上部分内容由 DeepSeek 生成，我又懒得拢了。*
