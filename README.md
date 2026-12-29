# AgentDuo

AgentDuo 在 Mac 上运行 **Codex** 和 **Antigravity**。点图标选择参与者，默认由 Codex 执行、Antigravity 只读复核。直接描述任务目标即可，在手机上也能切换执行人。

[安装与启动](#安装与启动) · [第一次提问](#第一次提问) · [连接手机](#连接手机) · [完整使用说明](./使用说明.md) · [对照测试](./benchmarks/README.md)

## 开始前需要什么

- **系统**要求 macOS 13 或更高版本，可在 Intel 或 Apple 芯片的 Mac 上构建。
- **从源码运行**需要 Apple 命令行工具和 Python 3.9 或更高版本。源码版使用 `/usr/bin/python3`，无需额外安装 Python 包。
- **使用模型**需要能连接相应服务，并在本机登录对应的命令行工具（CLI）。AgentDuo 复用各 CLI 的账号和额度，无需单独注册或在应用内填写 API Key。两个原生桌面应用都可以不装。

| 本机已就绪的 CLI | 可以做什么 |
| --- | --- |
| 都没有 | 查看内置协作示例、阅读和导出已有的本机对话 |
| 只有 `codex` 或 `agy` | 在模型面板取消勾选另一方，保留一个图标即为单聊 |
| 两者都有 | 选中两个图标，点「只读评审」即可对调角色 |

## 安装与启动

### 1. 从源码构建

如果还没有 [Apple 命令行工具](https://developer.apple.com/documentation/xcode/installing-the-command-line-tools/)，先在终端执行 `xcode-select --install`，等待安装完成。然后运行以下命令。

```sh
/usr/bin/python3 --version
git clone https://github.com/AG-Menglei/AgentDuo.git
cd AgentDuo
./build.sh
open ./AgentDuo.app
```

源码版会从同级的 `src/`、`ui/` 和 `bin/` 加载资源，请保留整个项目目录。此时就可以点左下角的 **「查看协作示例」**，无需登录，也不会消耗模型额度。

**已有 DMG 测试包？** 选择与芯片匹配的版本（Apple 芯片为 `arm64`，Intel 为 `x86_64`），将应用拖到「应用程序」即可跳过编译。仍需安装 Python 3.9+ 和要使用的 CLI。测试包采用临时签名，未经 Apple 公证。详见[打包与安装说明](./使用说明.md#生成-apple-芯片测试包)。

### 2. 安装并登录要使用的 CLI

按需安装一项或两项。仓库和 DMG 均不附带第三方 CLI。已安装的工具可以直接检查登录状态。若安装后提示找不到命令，请按安装程序提示更新 `PATH`，或重新打开终端。

**[Codex CLI](https://github.com/openai/codex#quickstart)**

```sh
curl -fsSL https://chatgpt.com/codex/install.sh | sh
codex login
codex login status
```

**[Antigravity CLI](https://antigravity.google/docs/getting-started/)**（命令为 `agy`）

```sh
curl -fsSL https://antigravity.google/cli/install.sh | bash
agy login
agy login --status
```

按提示在浏览器中完成授权，回到 AgentDuo，点击左下角 **「本机连接」** 旁的刷新按钮。也可以在项目根目录运行 `./duo check`。其中 `ready` 表示已登录，`login` 表示需要登录，`unavailable` 表示未找到 CLI 或检测失败。

## 第一次提问

> [!IMPORTANT]
> 新建双人任务默认使用 **指定执行人** 和 **完全访问**。首次确认后，仅执行人可在沙盒外执行命令、联网、部署和修改项目外文件，命令不逐条审批。评审人始终只读。第一次试用可切换到 **只读分析**。

1. 在「新建任务」底部打开模型面板。点 AI 图标选择参与者，勾选表示已加入，至少保留一个。点「只读评审」可将该 AI 设为唯一执行人。模型与思考强度可以分别调整。
2. 如果要分析代码，点击输入框左下角的文件夹按钮选择项目，可多选。主文件夹决定左侧历史分组。也可以用回形针附加 UTF-8 文本文件，每次合计最多 8 MiB。普通问答可以跳过这一步。
3. 如果希望双方各给一个独立方案，选择「只读分析」和「并行」，试试下面这个问题。

   > 为一个能统计字数、删除空行的工具取一个四字以内的中文名。请各提一个方案，指出对方方案可能造成的误解，最后只推荐一个名字并说明理由。

4. 按 **Enter** 发送，**Shift + Enter** 换行。在「全部讨论」查看实时进度和双方发言，在「交付结果」查看最终回答和验收意见。

「指定执行人」按计划、只读质疑、执行交付、独立验收的顺序运行。两位参与者通常调用 4 次，需修订时增加 2 次。追问记住上次选择。单聊只调用 1 次。

### 如何选择执行方式

| 任务 | 推荐设置 | 实际行为 |
| --- | --- | --- |
| 解释代码、简单问答 | 单聊 + 只读分析 | 仅所选 Agent 作答 |
| 对比方案、审查项目 | 双方协作 + 只读分析 + 并行 | 双方在提案、质疑和回应阶段并行，交付与验收依次执行 |
| 开发功能、运行测试 | 指定执行人 + 项目内编辑 | 只有执行人可编辑选中的目录，其他参与者只读 |
| 部署 | 指定执行人 + 完全访问 | 直接写「将这个版本部署到测试环境并验证健康检查」，无需在问题中指定 AI |

旧会话保留原执行方式。希望限制写入时，在输入框下方切换到「指定执行人」。原来的「并行」和「串行」仍可用于双方独立提案，完全访问下两者都会授权双方。运行中调整执行方式或权限在下轮生效。

### 也可以从终端发起

在源码根目录执行。以下命令会实际调用模型，生成的对话也能在桌面应用里查看。

```sh
# 只问 Codex
printf '%s' '解释一下单元测试与集成测试的区别。' | ./duo run --participants codex

# 选 Codex 执行，Antigravity 只读复核。换成 --executor agy 即可互换角色
printf '%s' '补上空输入的回归测试并运行测试。' | ./duo run --executor codex --folder . --edit

# 让双方只读审查当前项目，由 Antigravity 主持
printf '%s' '审查 Markdown 导出的实现，找出两个值得补充的边界测试。' | ./duo run --participants both --lead agy --folder . --discuss --schedule parallel
```

### 从 Codex 交接已有对话

可选的 [`$duo-handoff` 技能](./skills/duo-handoff/SKILL.md) 可以把当前 Codex 对话交给双方继续处理。需要保留源码目录，并在本机登录两个 CLI。在仓库根目录运行以下命令，将技能链接到 Codex 的用户技能目录。

```sh
skills_dir="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$skills_dir"
if [ ! -e "$skills_dir/duo-handoff" ] && [ ! -L "$skills_dir/duo-handoff" ]; then
  ln -s "$PWD/skills/duo-handoff" "$skills_dir/duo-handoff"
fi
```

在原 Codex 对话中输入 `$duo-handoff 只预览，不发送` 可查看消息数量和大小。要继续开发，输入 `$duo-handoff 由 Codex 主持，双方串行继续完成当前项目，允许项目内编辑`。新任务会出现在 AgentDuo，原聊天保持独立。

**交接会把当前对话的可见文字原样发给双方**，其中可能含有敏感信息。图片仅保留引用，工具日志不随附。找不到对应的本机会话记录或原文超过 8 MiB 时会停止交接。命令行任务没有桌面审批弹窗。

## 连接手机

iPhone 客户端和手机浏览器通过 Tailscale 私网和 HTTPS 连接 Mac，无需另租服务器。Mac 保持唤醒并运行 AgentDuo，模型、项目和任务都在 Mac 上。

1. Mac 和手机用同一账号连接 Tailscale，在管理后台启用 MagicDNS 和 [HTTPS 证书](https://tailscale.com/docs/how-to/set-up-https-certificates)。首次签发时设备的完整域名会进入公开证书透明日志。
2. 在 Mac 侧栏点「连接手机」→「开启手机连接」，核对设备名称和 Tailscale 地址，在自己的手机旁点「允许连接」。
3. 用手机相机扫描二维码，或用 Safari 打开显示的 HTTPS 地址。可从分享菜单添加到主屏幕。也可以用 Xcode [安装 iPhone 开发版](./使用说明.md#安装-iphone-开发版)。已授权设备打开 AgentDuo 无需 Face ID、密码或配对码。
4. iPhone 开发版 1.1 启动时先显示「选择 Mac」，上次成功连接的 Mac 排在最前。即使它离线，也能点另一台设备或点「＋」粘贴新地址。每台 Mac 都需要单独开启连接并授权。
5. 新建任务或追问。点模型按钮打开设置，点图标选人，点「只读评审」切换执行人。手机从选中的 Mac 加载会话界面，网页更新后重新打开即可。原生启动页需要更新 iPhone 客户端。

**只授权你信任的手机。** 已授权设备能读取全部会话及文本附件，也能自行开启「完全访问」。首次授权参与者后，完全访问下的命令不再逐条审批。关闭手机连接或退出应用会清除设备授权。详见[权限、多台 Mac 和故障排查](./使用说明.md#用手机控制-mac)。

## 历史记录与导出

- 点击右上角 **「导出 Markdown」**，选择文件名和保存位置。导出范围是该对话已保存的全部轮次，包含单聊和文本附件，不附加工具日志或原始通信。
- 对话以明文保存在 `~/Library/Application Support/AgentDuo/tasks/`。点击「会话记录」可以在 Finder 中定位文件。
- 本轮问题和附件会原样发送给选中的 CLI。切换参与者时，先前单聊的原文默认不会补发。如需共享，可在发送前勾选补发选项。发送或分享前请检查敏感信息。

## 常见问题

**终端能运行 CLI，应用却显示「不可用」？**

用 `command -v codex` 或 `command -v agy` 查看安装位置。终端和图形应用的搜索路径可能不同。请确保 CLI 位于 `~/.local/bin`、`/opt/homebrew/bin`、`/usr/local/bin` 或应用的 `PATH` 中，再刷新连接。旧项目目录中的 `bin/agy` 只供那份源码使用，新克隆的仓库需要单独安装 Antigravity CLI。

**Codex 提示 `already has an active writer`？**

原生客户端可能仍占用同一会话。先结束该会话的其他操作，待客户端释放会话后再重试。只想回看讨论时，直接在 AgentDuo 的历史记录中查看即可。

更多用法见[完整使用说明](./使用说明.md)，包括命令行发起任务、多文件夹、命令审批、模型选择和本地打包。
