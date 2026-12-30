# 三个软件的安装图解（一步步照着点）

> 安装包已经帮你下载好了，在 **`D:\tools\installers`** 里，不用去网上找。
> 顺序很重要：**先装 Mosquitto（必须）→ 再装 VS Code（强烈建议）→ 最后 MQTTX（可选）**。

| 顺序 | 文件（在 D:\tools\installers 里） | 装到哪 | 大概耗时 | 必须吗 |
|---|---|---|---|---|
| 1 | `mosquitto-2.0.22-install-windows-x64.exe` | `D:\Mosquitto` | 2 分钟 | **必须**，没有它小车和界面连不上 |
| 2 | `VSCodeUserSetup-x64.exe` | `D:\Program Files\Microsoft VS Code` | 5 分钟 | 建议 |
| 3 | `MQTTX-Setup-1.13.3-x64.exe`（自己下，见第 3 节） | `D:\MQTTX` | 3 分钟 | 可选 |

---

## 1. 装 Mosquitto（MQTT 消息服务器）

### 1.1 安装

1. 打开资源管理器，进 `D:\tools\installers`
2. **双击** `mosquitto-2.0.22-install-windows-x64.exe`
3. 弹出用户账户控制 → 点 **是**
4. 点 **Next**
5. 勾 **I accept the terms** → **Next**
6. Choose Components：**全部默认勾选**（尤其 `Service`、`Broker`、`Tools`）→ **Next**
7. **Choose Install Location（关键一步）**：把框里的 `C:\Program Files\mosquitto`
   改成 **`D:\Mosquitto`** → **Install**
8. 完成后 **Finish**

> 为什么要改路径：一是你要求装 D 盘；二是路径短、没有空格，后面命令行不容易出错。

### 1.2 改配置（不做这一步，程序会一直提示"连接被拒绝"）

Mosquitto 2.0 默认**禁止匿名连接**，必须打开。

1. 右键开始菜单 → **终端（管理员）** / 或搜索 PowerShell 右键"以管理员身份运行"
2. 执行（一行一条）：

```powershell
notepad D:\Mosquitto\mosquitto.conf
```

3. 在文件**最末尾**加下面三行（`Ctrl+S` 保存）：

```conf
listener 1883 127.0.0.1
allow_anonymous true
persistence false
```

4. 回到管理员窗口，重启服务：

```powershell
net stop mosquitto
net start mosquitto
```

看到 **"Mosquitto 服务已经启动成功"** 就成了。

### 1.3 验证

```powershell
net start mosquitto
```

- 如果提示"服务已经启动"→ 正常
- 如果提示"服务名无效"→ 安装时没勾 Service，用下面的兜底方案

### 1.4 兜底方案（没有管理员权限 / 服务装不上）

项目里已经带了配置文件和启动脚本，**双击就行**：

```
D:\Capstone_GroupX\start_mqtt.cmd
```

这个黑窗口**不能关**，关掉就等于停了 MQTT。适合答辩现场临时用。
（它等价于手打：`D:\Mosquitto\mosquitto.exe -c D:\Capstone_GroupX\mosquitto_local.conf -v`）

> 如果你**已经装成了服务**（`net start mosquitto` 能用），就不用再双击它了：
> 脚本会先检查 1883 端口，发现已经在监听只提示一句"无需再次启动"然后退出，
> 不会出现"端口被占用"的报错。
>
> ⚠️ 自己新建 `.cmd` 时注意：**用记事本另存为 ANSI 编码，不要在里面写 `chcp 65001`**。
> 存成 UTF-8 再 `chcp 65001`，cmd 解析中文行会截断，现象就是"窗口一闪就没了"。

### 1.5 装完立刻验一次

```powershell
cd D:\Capstone_GroupX
.\.venv\Scripts\activate
python Python_Scripts\mqtt_client.py --selftest
```

期望输出：`[selftest] 通过：topic=dtw/selftest/hello ... 单程延迟 x ms`

---

## 2. 装 VS Code（写代码 + 调试）

### 2.1 安装

1. 双击 `D:\tools\installers\VSCodeUserSetup-x64.exe`
2. 勾 **我同意此协议** → **下一步**
3. **目标位置**：改成 `D:\Program Files\Microsoft VS Code` → **下一步**
4. 开始菜单文件夹：默认 → **下一步**
5. **附加任务（建议全勾）**：
   - ☑ 创建桌面快捷方式
   - ☑ 将"通过 Code 打开"操作添加到 Windows 资源管理器文件/目录上下文菜单
   - ☑ 将 Code 注册为受支持的文件类型的编辑器
   - ☑ **添加到 PATH**（这项最重要，勾了才能在终端用 `code .`）
6. **安装** → **完成**

### 2.2 装两个扩展（必须）

1. 打开 VS Code，点左侧**方块图标**（扩展），搜索 `Python` → 由 Microsoft 发布 → **Install**
2. 再搜 `Chinese` → Chinese (Simplified) Language Pack → **Install** → 提示重启点 **Restart**

### 2.3 打开项目并选对解释器（这一步不做，代码会飘红）

1. 菜单 **文件 → 打开文件夹** → 选 `D:\Capstone_GroupX` → 打开
2. 按 `Ctrl+Shift+P`，输入 `Python: Select Interpreter` → 回车
3. 选带 `.venv` 的那一项：`D:\Capstone_GroupX\.venv\Scripts\python.exe`
4. 验证：打开 `astar.py`，左上角/右下角应该显示 Python 3.12 ('.venv')，`import numpy` 不再有波浪线

### 2.4 在 VS Code 里跑起来

菜单 **终端 → 新建终端**（或 `` Ctrl+` ``），应该已自动激活 venv（提示符前面有 `(.venv)`）：

```powershell
python Python_Scripts\grid_map.py
python Python_Scripts\tests\test_offline.py
```

---

## 3. 装 MQTTX（可选，但强烈建议）

它是"MQTT 的微信界面"：能直接看到小车发了什么、界面下了什么，联调排错快 10 倍。

### 3.1 安装

1. 打开 <https://mqttx.app/downloads>，选 **Windows x64**（下载 `MQTTX-Setup-x.x.x-x64.exe`）
   - 也可以直接从 GitHub 下：<https://github.com/emqx/MQTTX/releases>
2. 双击安装包 → 选 **自定义安装**，目录改成 `D:\MQTTX` → 一路下一步

### 3.2 建连接

1. 打开 MQTTX → 左侧 **+ New Connection**
2. 填：
   - Name：`本机`
   - Host：选 `ws://` 不行，要选 **`mqtt://`**，地址 `127.0.0.1`，端口 `1883`
   - 用户名/密码：**留空**
3. 点右上 **Connect**，变绿即成功
4. 底部 **+ New Subscription**，Topic 填 `dtw/agv/+/state` → 确认

### 3.3 怎么用它验证

- 启动小车后，MQTTX 里会每 0.2 秒刷一条 JSON（`x`、`y`、`battery`、`status`…）
- 在仪表板点地图，你会看到 `status` 从 `idle` 变 `moving`，最后变 `arrived`
- 也可以反过来手动发指令测小车：
  Topic `dtw/agv/agv01/cmd/goal`，Payload 选 JSON，内容 `{"x": 12, "y": 7}` → 发送

---

## 4. 三件都装完的"通关检查"

```powershell
cd D:\Capstone_GroupX
.\.venv\Scripts\activate

net start mosquitto                 # ① broker 在跑
python Python_Scripts\mqtt_client.py --selftest    # ② MQTT 通
python Python_Scripts\tests\test_offline.py        # ③ 算法 16 项全过
python Python_Scripts\run_demo.py                  # ④ 出界面，点地图车会动
```

四条都通过 = 环境彻底搞定，可以开始干活了。

> 更省事的办法：直接双击 `D:\Capstone_GroupX\start_mqtt.cmd`，
> 再双击 `start_demo.cmd`，两个黑窗口 + 一个界面，就是完整的答辩现场。

---

## 5. 常见问题

| 现象 | 原因 | 解决 |
|---|---|---|
| 安装 Mosquitto 报 `Error 1920` | 服务启动失败，多半是配置写错 | 先把 mosquitto.conf 恢复默认，再按 1.2 只加三行 |
| `net start mosquitto` 报"服务名无效" | 安装时没勾 Service | 用 1.4 的 `start_mqtt.cmd` 兜底，或重装勾上 Service |
| `net start` 报"拒绝访问" | 不是管理员 | 右键 PowerShell → 以管理员身份运行 |
| 记事本保存 mosquitto.conf 提示无权限 | 目录在受保护位置 | 以管理员身份打开记事本再改 |
| MQTTX 连不上（一直 Connecting） | 用了 `ws://` 而不是 `mqtt://` | 改协议为 `mqtt://`，端口 1883 |
| VS Code 里 import 有波浪线 | 解释器选错 | `Ctrl+Shift+P` → Python: Select Interpreter → 选 `.venv` 里的 |
| `code` 命令找不到 | 安装时没勾"添加到 PATH" | 重跑安装包选 Modify 勾上，或直接用 VS Code 打开文件夹 |
| 双击 `.cmd` 后黑窗口**一闪就消失** | ① 文件行尾是 LF（Windows 需要 CRLF）② 文件存成了 UTF-8 又在里面 `chcp 65001`，cmd 解析中文行时会截断 ③ 脚本真的报错但没暂停 | 本项目的 `start_demo.cmd` / `start_mqtt.cmd` 已按 **GBK + CRLF** 存好，并加了 `pause`；自己新建 `.cmd` 时用记事本另存为 **ANSI** 编码，且不要在里面写 `chcp 65001` |
| 想自己确认 `.cmd` 为什么闪退 | 看不到报错 | 开始菜单搜 `cmd` → 把 `.cmd` 文件**拖进黑窗口**再回车，报错就留在屏幕上了 |
