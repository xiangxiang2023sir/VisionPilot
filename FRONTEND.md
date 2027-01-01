# VisionPilot 前端开发手册 · API v1

0.8.2 默认界面入口为 home.py。workspace_ui.py 负责画面、缩放和鼠标键盘交互，ui_art.py 提供纯 Tk 绘图图标和插画。使用 home.command 分发页面和功能选择，禁止渲染时启动任务。快捷键 F8 和红色停止按钮始终保留。界面按 Tk 缩放比例和可用窗口空间布局，模型配置使用原生输入框，密钥不作为画布文字绘制。

先运行 python -m unittest -q test_workspace，再在 Windows 100%、150% 缩放下用 Demo.bat 核对三页、缩小窗口、Tab 导航和确认框。用 Start.bat 检查真实输入、遮挡和任务中停止。模拟布局测试不能替代 Windows 实机验收。

请从 [单功能接口与词典格式](DICTIONARY.md) 开始。主界面和高级工具共享控制器，同一时间只允许一个界面消费 poll。旧接口及高级工具说明如下。

适用于 0.5.1 和 0.6.0。新界面可以先在离线模式完成设计和交互测试。真实模式仍由 Windows 后端执行任务。当前接口是进程内的 Python 对象，没有监听网络端口，也没有开放任意脚本执行。

## 先运行演示

- Windows 双击 **Demo.bat**，或在有图形环境的电脑运行 `python main.py --demo`。标题应始终显示「离线演示」。真实模式使用 **Start.bat**。
- 无图形环境运行 `python demo.py`。输出已配置应用、计算器 W004 的预览、最终状态和日志。检查 `demo=true` 和 `result.status=SUCCESS`。
- 运行 `python -m unittest -v`。模拟数据见 [demo.py](demo.py)，接口测试见 [test_pilot.py](test_pilot.py)。不需要密钥、Windows 桌面或外部依赖。

演示支持模拟截图、按钮扫描、流程预览、执行与停止、内存示教、删除和核验。计算器初始为 3，模拟了数字键、清零、加法、等号及示例按钮。记事本初始为空，支持文字输入和全选，截图以色条示意文字。模拟环境不访问真实示教目录、不打开程序、不控制鼠标键盘、不请求模型。关闭后所有模拟状态清空。演示不能验证 Windows 的焦点、DPI、遮挡或输入是否真正送达。

0.6.0 新增模拟窗口「窗口练习」和跨页示例，接口版本仍为 v1。读取 list_windows 和 list_actions 返回的实际条目，避免固定窗口数量与流程序号。预览必须展示完整的换页顺序。任务期间保持窗口选择锁定，使用 log 事件显示当前页面与句柄。不要自行刷新、激活弹窗或补发关闭动作。

## 前端改动范围

| 文件 | 职责 |
|---|---|
| main.py | 窗口布局、预览画布、人工确认、事件循环、提示及状态展示 |
| profile_ui.py | 功能列表、参数、执行预览和示教删除确认 |
| teach_ui.py | 录入框、控件选择、方式排序和结果核验 |
| trial.py | 显示练习窗口并收集真实输入事件 |
| pilot.py | API、执行预览、任务互斥、结果与日志 |
| windows_runtime.py、trial_logic.py | Windows 适配、工作线程、焦点检查和自测步骤 |
| demo.py | 可替换的演示数据与模拟桌面 |

建议前端改版在独立分支修改前四个文件，也可新增界面模块和资源。保留 `App(root, api)` 注入方式。底层控制、配置格式、身份与遮挡检查、快捷键白名单和点击阈值保持原样。界面不要调用 Win32、桌面对象、执行引擎、工作线程、私有方法或自行存取示教文件。新增能力先在接口定义和演示环境中实现。

每个进程只创建一个控制器。真机在创建首个窗口前调用 `pilot.windows()` 以设置 DPI。开发模式显式创建 `DemoPilot()`。这些接口供可信任的本机前端调用，Python 模块边界不能隔离恶意插件。若将来使用浏览器前端，需要另做受限桥接，不能把此对象直接开放给网页。

## 最小可运行示例

以下示例仅操作模拟计算器。GUI 请将循环替换为定时器，避免阻塞界面。

```python
import time
from demo import DemoPilot

api = DemoPilot()
target = api.list_windows()[0]["target"]
rows = api.list_actions()
action = next(r for r in rows if r["id"] == "profile/Calculator/W004")
draft = api.preview(target, action["id"])
print(draft["name"], draft["preview"])
# 仅模拟演示自动确认。真实界面在用户确认预览后才执行。
job = api.execute(draft["ticket"], confirmed=True)
while api.get_status()["busy"]:
    for kind, data in api.poll():
        if kind == "log":
            print(data)
    time.sleep(0.035)
print(job, api.get_status()["result"])
```

## 调用约定

从创建实例的线程发起命令、更新状态并消费事件。`stop()` 也可由其他线程调用。`list_controls()` 可能等待数秒，可在只读工作线程执行，结果回到界面线程显示。校验失败通常抛出 `core.Halt` 或 `ValueError`，文件和启动操作还可能抛出 `OSError`。在界面显示原因，避免自动重试。

| 调用 | 返回值与约束 |
|---|---|
| list_apps() | 已配置应用的 id、name 和 actions。只列出已有配置 |
| open_app(path, confirmed=True) | 用户通过文件选择器选定可信 .exe 的绝对路径后启动。稍后刷新窗口 |
| list_windows() | 列表元素包含 label 和 target。target 是原始三元组 (HWND, PID, 标题)，原样保留，不能只用标题 |
| list_actions() | 重新加载内置及本机示教。每条包含 id、app_id、app、label、titles、local、needs_text。不同软件会重复使用 W001，必须使用完整 id |
| preview(target, action_id, text='') | 返回 ticket、target、name、page、preview、steps。只在 needs_text 为真时传非空文字 |
| execute(ticket, confirmed=True) | 一次性执行刚预览的计划，返回 job 编号。未确认会拒绝 |
| capture(target) | 异步请求截图，返回 job。由 poll 取得 Frame |
| get_status() | api_version、demo、job、mode、busy、stopping、stop_requested、result。result 在完成前为 None |
| get_logs() | 最近 300 条日志副本，每条有 job、message。仅保存在内存，可能包含界面文字 |
| stop() | 请求停止。保持忙碌状态直到收到结束事件，禁止自动续跑 |
| poll() | 按顺序取出一批 (kind, data) 事件。现有主界面每 35 毫秒调用一次，空闲时返回空列表 |

预览只保留最新一份。重新预览、刷新窗口、重新加载应用或功能、启动任务都会使旧 ticket 失效。界面切换目标或修改参数后需要重新预览。确认框显示使用的原计划，关闭模态窗口或解除抓取后再切换目标窗口。每次预览最多执行一次，运行期间拒绝第二个任务。仅查询 get_status 不会消费完成事件。

### 人工示教

1. `describe_window(target)` 返回进程名、窗口类名和当前标题。标题后缀会保存到本机，允许用户检查和修改。
2. 录入框聚焦时用 `record_chord(keys, vk, state)` 解析单组按键，返回 None 时忽略。界面负责去除自动重复，失焦清除已按下集合。非 Windows 演示可另传 keysym。`describe_keys(keys)` 返回显示文字。
3. `list_controls(target, point=None)` 返回按钮编号列表、读数编号列表和推荐按钮或 None。point 为可选的屏幕物理坐标，可用 `frame.pos(area)` 获取。`anchor(target, frame, area)` 返回坐标配置。area 是客户区像素框 (左,上,右,下)，右、下边界不包含在内。
4. `preview_lesson(target, name, suffix, methods, verify='manual', result_id='', expected='')` 返回示教预览。methods 按优先级排列 1～3 项。核验可选 manual、selection、integer、plain。后两种填写读数编号和预期字符串。
5. `teach(ticket, confirmed=True, run=False)` 默认仅保存。用户明确选择「保存并测试一次」才传 run=True。返回 id 和 job，未执行时 job 为 None。调用 list_actions 刷新列表。通过 `delete_lesson(action_id, confirmed=True)` 删除经用户确认的本机记录，不能删除内置配置。

示例可在上面的模拟计算器任务结束后运行。

```python
methods = [
    {"action":"HOTKEY", "sequence":[["ESC"],["7"]], "focus":"non_edit"}
]
draft = api.preview_lesson(target, "清零后写七", "计算器", methods,
                           "integer", "CalculatorResults", "7")
print(draft["preview"])
saved = api.teach(draft["ticket"], confirmed=True)
assert saved["job"] is None
assert any(r["id"] == saved["id"] for r in api.list_actions())
```

快捷键也可与 `{"method":"uia","id":"num2Button"}` 或 anchor 返回值组合。所有备用方式必须对应同一个功能。仅在发出当前动作之前、确定首选方式不适用时才能切换。

### 其他已有操作

真机调用 `operate(mode, target, frame=..., area=..., term=..., vision=..., confirmed=True)`。move、focus、type、enter、remember 使用最近一次可操作截图和选框，focus 表示实际单击。play、pause 使用本机播放键记忆。preview、auto、identify 需要最近截图、已核对的模型参数三元组 (地址, 模型名, 密钥) 以及本次发送授权。preview 和 auto 还需搜索词。不要将密钥写入日志、配置或示例。模型操作、播放记忆删除及本地输入自测仅在真实模式提供。自测所需的练习窗口事件顺序请保留现有实现。

### 任务事件与界面状态

| kind | data 与界面处理 |
|---|---|
| log | 字符串，追加至日志 |
| profile | (engine.Result, Frame 或 None)。展示 status、message、executed、verified 和 error_code。完整状态见 [配置标准](STANDARD.md) |
| result | (Frame, 信息字典, 提示)。Frame.rect 含屏幕起点和宽高，Frame.png() 返回 PNG 字节 |
| click_preview | 与 result 同形。已点过一次，回图不能证明目标已完成 |
| playback_verified | 与 result 同形。播放器专用的延时复读通过 |
| click_pending、fail | 原因字符串。清除原选点并提示人工检查 |

保持停止入口和 F8 提示可见。除 log 外均为结束事件。PENDING 可能已经改变应用状态，禁止自动重试或补点，流程返回的待核实截图只读。演示模式仅能接收本窗口的 F8。截图、控制日志和输入内容默认留在本机，视觉任务发送前明确展示目的地址和范围。

## Windows 交接与回归

1. 先打开 Demo.bat。确认标题、模拟窗口、截图选点、W004、仅保存、执行、删除、停止和错误提示。退出重开后模拟记录消失，真实 Lessons 目录应不变。
2. 关闭演示，双击 Start.bat，复测本地自测及 [配置标准的验收表](STANDARD.md)。分别记录程序日志、实际调用次数和独立应用读数。旧示教原样加载，不需迁移。
3. 上次 MIRA 测试夹具 `driver/panel_driver.py` 限定了 work 所在文件。将 `Path(caller.f_code.co_filename).name!='main.py'` 改为 `Path(caller.f_code.co_filename).name!='windows_runtime.py'`。保留函数名 work 的过滤。启动脚本和界面入口仍为 main.py。先确认 W004 记录 5 组按键、0 次目标点击，再采信其他零输入结果。
4. 实测旧流程、拒绝重复提交、F8 前后和外部遮挡。若调整界面布局，额外检查 100% 与 150% 缩放下停止按钮、目标窗口、执行方式、预期结果与确认框均可见。
