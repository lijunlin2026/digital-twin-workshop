# 环境安装与部署说明（A 角色）



> 目标：**所有东西都装在 D 盘**，不污染系统盘；5 台电脑装完效果一致。

> 下面每个命令都可以直接复制，装完照着"验证清单"逐条打勾。



---



## 0. 机器要求



| 项 | 要求 |

|---|---|

| 系统 | Windows 10 / 11 64 位 |

| 内存 | 8 GB 以上（4 GB 也能跑，只是 tkinter 会慢一点） |

| 磁盘 | D 盘至少留 3 GB |

| 网络 | 只有装包时需要联网；演示时可以完全离线（本机 broker） |



---



## 1. 需要装什么（清单）



| # | 软件 | 版本 | 作用 | 装在 D 盘的位置 | 是否必须 |

|---|---|---|---|---|---|

| 1 | Python | 3.10 ~ 3.12（你已装 3.12） | 跑所有代码 | `D:\Python312`（已装好） | 必须 |

| 2 | 项目 Python 库 | ezdxf / numpy / paho-mqtt / pillow | 读 DXF、算矩阵、通信、画图 | `D:\Capstone_GroupX\.venv` | 必须 |

| 3 | Mosquitto | 2.0.x | MQTT 消息服务器（消息总线） | `D:\Mosquitto` | 必须 |

| 4 | VS Code | 最新 | 写代码 + 断点调试 | `D:\Program Files\Microsoft VS Code` | 强烈建议 |

| 5 | MQTTX | 最新 | 可视化收发 MQTT 消息，联调神器 | `D:\MQTTX` | 建议 |

| 6 | Git | 最新 | 版本管理、团队共享代码 | `D:\Git` | 可选 |

| 7 | AutoCAD / 浩辰CAD | 任意 | B 角色画车间图纸 | 你机器上已有 | B 必须 |

| 8 | OBS / Win+G | — | 录答辩演示视频（网络挂了兜底） | — | 建议 |



> **不需要装的东西**：不需要数据库、不需要 Web 服务器、不需要 Node.js、不需要 Docker。

> 这套方案故意做成"单机零依赖"，就是为了答辩现场不出意外。



---



## 2. D 盘目录规划（照这个结构放，路径别带空格）

```
D:\
├─ Python312\                    ← 已存在，保持不动
├─ Capstone_GroupX\              ← 项目根目录（与 GitHub 仓库同名）
│   ├─ .venv\                    ← 虚拟环境（python -m venv 生成，别手动改）
│   ├─ CAD_Models\               ← 图纸：DWG / DXF / PDF
│   ├─ Python_Scripts\           ← 全部 .py 脚本（含 parts\、tests\）
│   ├─ Output_Data\              ← JSON / CSV / PNG；build\ 是地图运行时输出
│   ├─ Documentation\            ← README、PromptLog、WBS 图、各说明文档
│   └─ start_mqtt.cmd / start_demo.cmd
├─ Mosquitto\                    ← MQTT broker
└─ tools\                        ← 可选：MQTTX、Git 等
```


---



## 3. 安装步骤



### 3.1 Python 库（项目虚拟环境）



```powershell

cd D:\Capstone_GroupX

python -m venv .venv

.\.venv\Scripts\activate

python -m pip install -U pip

pip install -r requirements.txt

```



验证：



```powershell

python -c "import ezdxf, numpy, paho.mqtt.client, PIL; print('deps OK')"

```



> 为什么要 venv：库只装在这个文件夹，5 台机器互不干扰；以后 `pip list` 就是作业的依赖清单，

> 写进报告"环境说明"里很加分。



### 3.2 Mosquitto（重点，2.0 有个坑）



1. 到 <https://mosquitto.org/download/> 下载 **win64 安装包**。

2. 安装时把路径改成 `D:\Mosquitto`，勾选 **Install as a service**（开机自启）。

3. **必须改配置**：Mosquitto 2.0 默认**禁止匿名连接**，不改的话客户端会被踢掉，

   现象是"连接被拒绝 / rc=5"，很容易误以为是代码问题。



用记事本打开 `D:\Mosquitto\mosquitto.conf`，确认有这三行（没有就加到文件末尾）：



```conf

listener 1883 127.0.0.1

allow_anonymous true

persistence false

```



4. 重启服务让配置生效：



```powershell

net stop mosquitto

net start mosquitto

```



5. 不想装服务 / 没管理员权限时的**替代方案**（答辩现场很实用）：

   项目根目录已经带了一份 `mosquitto_local.conf`，直接前台运行：



```powershell

D:\Mosquitto\mosquitto.exe -c D:\Capstone_GroupX\mosquitto_local.conf -v

```



### 3.3 VS Code（可选但建议）



1. 装 VS Code 时选 `D:\Program Files\Microsoft VS Code`。

2. 装两个扩展：**Python**（微软官方）、**Chinese (Simplified) Language Pack**。

3. `Ctrl+Shift+P` → `Python: Select Interpreter` → 选 `D:\Capstone_GroupX\.venv\Scripts\python.exe`。

   选对了以后 VS Code 里 `import ezdxf` 才不会飘红。



### 3.4 让同组同学连你的 broker（局域网联调，可选）



如果想让 B/C/D/E 在**不同电脑**上联调，只有 A 的电脑跑 broker：



1. `mosquitto.conf` 里改成 `listener 1883 0.0.0.0`（监听所有网卡）。

2. 防火墙放行 1883：

   ```powershell

   New-NetFirewallRule -DisplayName "MQTT 1883" -Direction Inbound -Protocol TCP -LocalPort 1883 -Action Allow

   ```

3. 其他人把 `Python_Scripts/config.py` 里的 `MQTT_HOST` 改成 A 的局域网 IP（`ipconfig` 查），

   **不要**写 `127.0.0.1`。

4. 验证：在别人机器上 `python Python_Scripts\mqtt_client.py --selftest`，通过就说明通了。



> 现场没有路由器时，用手机热点组网也可以，注意热点网段里 IP 会变。



---



## 4. 验证清单（装完逐条打勾）



| # | 命令（在 `D:\Capstone_GroupX`，已激活 venv） | 期望结果 | ✅ |

|---|---|---|---|

| 1 | `python -c "import ezdxf, numpy, paho.mqtt.client, PIL; print('OK')"` | 输出 `OK` | ☐ |

| 2 | `python Python_Scripts\make_sample_dxf.py` | `[OK] 已生成示例图纸: D:\Capstone_GroupX\CAD_Models/workshop.dxf` | ☐ |

| 3 | `python Python_Scripts\grid_map.py` | `[OK] 栅格地图已生成`，可通行占比约 31% | ☐ |

| 4 | `python Python_Scripts/tests/test_offline.py` | `16 通过 / 0 失败` | ☐ |

| 5 | `net start mosquitto`（或手动前台运行） | 服务已启动 / 打印监听 1883 | ☐ |

| 6 | `python Python_Scripts\mqtt_client.py --selftest` | `[selftest] 通过：... 延迟 x ms` | ☐ |

| 7 | `python Python_Scripts\run_demo.py` | 弹出仪表板，右上角"已连接"，点地图车会动 | ☐ |



---



## 5. 把环境复制给组员（最省时间的做法）



1. 把 `D:\Capstone_GroupX` 整个文件夹打包成 zip，**先删掉 `.venv` 和 `Output_Data\build`**（占空间且不可移植）。

2. 组员解压到自己的 `D:\Capstone_GroupX`。

3. 组员各自执行 3.1 的两条命令（建自己的 venv）。

4. 组员各自装 Mosquitto（每个人本地跑 broker 最稳，不必依赖网络）。



> 千万不要把 `.venv` 拷给别人：里面写死了绝对路径，换台机器会报

> "Fatal error in launcher" 或者找不到 python。



---



## 6. 常见安装错误



| 报错 | 原因 | 解决 |

|---|---|---|

| `'python' 不是内部或外部命令` | 没勾 Add to PATH | 用 `D:\Python312\python.exe` 全路径，或重装勾选 |

| `pip` 下载卡住 / 超时 | 网络到 pypi 慢 | `pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple` |

| `Cannot open D:\...\.venv\Scripts\activate` | 执行策略限制 | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` 后重开终端 |

| MQTT 连接被拒 `rc=5` | Mosquitto 2.0 默认禁匿名 | 配置 `allow_anonymous true` 后重启服务 |

| `net start mosquitto` 拒绝访问 | 没用管理员 | 右键 PowerShell → 以管理员身份运行 |

| tkinter 报 `No module named _tkinter` | 装 Python 时没勾 tcl/tk | 重新运行安装包 → Modify → 勾上 tcl/tk |

| 端口 1883 被占用 | 已经有一个 broker 在跑 | 正常现象，直接 `--selftest` 试；或 `netstat -ano | findstr 1883` 查 PID |



---



## 7. 彻底重来（环境搞乱了怎么办）



```powershell

cd D:\Capstone_GroupX

rmdir /s /q .venv          # 删虚拟环境

rmdir /s /q Output_Data\build   # 删地图产物

python -m venv .venv && .\.venv\Scripts\activate

pip install -r requirements.txt

python Python_Scripts\grid_map.py

```



10 分钟就能恢复，所以**大胆试**，别怕把环境搞坏。

