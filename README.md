# 在场 ZAICHANG · 本地票务监控台

> 等一张票，也等一场在场。

一个开箱即用的本地 Web 控制台 + FastAPI 后端：粘贴活动链接，查看场次与票档库存，
勾选想看的票档，让每个票档各自跑一个 `asyncio.Task` 守候回流；一旦可购，就按你选择的
**API 直连**或 **Playwright 浏览器**策略自动提交订单，并实时回传每一个任务的状态。

默认是**演示模式**：内置 3 个虚拟演出、动态放票剧本与本地收银台，不访问真实票务平台、
不产生真实订单，所有链路都可以在本机被完整验证。把 `.env` 里的 `TICKET_PROVIDER` 改成
`bilibili` 后切换为 **Bilibili 会员购真实接入**：加载真实活动/票档/库存、扫码登录、
Cookie 持久化，并通过 HTTP API 预下单 + 创建订单（支付需自行在官方 App 完成）。
改成 `damai` 后切换为 **大麦网监控提醒模式**：读取真实活动/场次/票档与库存，
发现可购票档后提醒并给出官方购买链接；大麦票档接口需要人工完成平台安全验证
（点击「大麦验证」打开浏览器窗口），**不自动下单**，详见第 4 节。

本次同时新增 **Windows 桌面启动**：可安装桌面/开始菜单快捷方式（默认、大麦网、B站会员购三个入口），
双击后以独立应用窗口打开、按需启动本地服务、关闭窗口即停止自己启动的服务；不想开终端时直接从桌面进入。
详见 [docs/DESKTOP.md](docs/DESKTOP.md)。

**完整安装包已就绪**：`D:\Script\runtime` 内置便携 Python 3.12、全部运行/测试依赖与离线 wheels；
浏览器使用系统 Microsoft Edge / Google Chrome（Windows 10/11 通常自带 Edge）。双击 `setup.bat` 即可离线安装快捷方式，
**不依赖外部 Python / DSH 运行时 / 联网**。
文件清单、校验与修复方式见 [docs/INSTALL_BUNDLE.md](docs/INSTALL_BUNDLE.md)。

![控制台桌面端](docs/screenshots/02-console-desktop.png)

更多截图：[访问门](docs/screenshots/01-access-gate.png) ·
[监控成交](docs/screenshots/03-monitor-success.png) ·
[浏览器下单成交](docs/screenshots/03b-browser-success.png) ·
[实名制观演人](docs/screenshots/04-real-name.png) ·
[移动端 375px](docs/screenshots/05-mobile.png) ·
[演示收银台](docs/screenshots/06-checkout.png) ·
[大麦可购提醒](docs/damai_ui_05_watch_success_1440.png) ·
[大麦验证入口](docs/damai_ui_08_verify_required_1440.png) ·
[大麦移动端](docs/damai_ui_15_mobile_watch_success_375.png)。
独立 QA 截图与逐项证据见 [docs/qa/](docs/qa/) 与 [docs/QA_REPORT.md](docs/QA_REPORT.md)；
本轮大麦/桌面独立验收见 [docs/QA_REPORT_ROUND2.md](docs/QA_REPORT_ROUND2.md)（**PASS**，62 项独立用例）。

---

## 1. 功能一览

- **顶部**：活动链接输入 + 解析按钮、演示/真实模式标签、登录态、访问密码入口、扫码登录。
- **活动信息卡**：原创主题海报 / 真实封面、实名制/非实名制标识、场次与票档统计、须知。
- **场次 / 票档卡**：`可购`、`预售中`、`已售罄`、`暂不可售` 四种状态；整卡点击或键盘选中；
  售罄与预售票档同样可以加入监控，等待回流/开售。
- **监控表单**：0.5–60s 检测频率（可快捷选 0.5/1/2/5s）、购买数量、API 直连 / 浏览器下单、
  联系人姓名/手机号（仅非实名）、已绑定观演人选择（仅实名）、预计合计、开始 / 清空。
- **每票档独立任务**：独立 `task_id`、独立 asyncio Task 与停止事件；可单任务停止、按场次停止、
  全部停止、清空记录、演示重置；实时轮询任务状态、轮询次数、最近事件、日志、订单号。
- **两种下单执行器**：`ApiOrderExecutor`（HTTP 直连）与 `BrowserOrderExecutor`（Playwright
  打开本地收银台填写并提交）；通过 `OrderExecutor` 抽象隔离，按任务选择策略。
- **实名 / 非实名分支**：非实名必须填联系人姓名 + 手机号、不发送购票人卡片；实名隐藏/忽略
  联系人，只发送所选观演人的 `buyer_info`。两条分支在数据模型、UI、校验、下单请求四层贯通。
- **扫码登录 & Cookie**：Bilibili 扫码接口生成二维码并轮询；`SESSDATA`、`bili_jct`、
  `DedeUserID` 等 Cookie 写入 `data/cookies/bilibili_cookies.json`，启动自动加载并校验；
  演示模式提供「模拟扫码并确认」。登出/失效会停止轮询中的任务并提示重新扫码。
- **大麦网真实接入（仅监控提醒）**：解析 `detail.damai.cn/item.htm?id=…` /
  `m.damai.cn/shows/item.html?itemId=…` 等链接；通过大麦公开 MTOP 接口读取真实活动、场次、
  场地、票档与库存状态；「大麦验证」打开可见浏览器，由用户人工完成平台安全验证后抓取票档；
  可购时以「已可购 / 可购提醒」卡片提示并给出官方购买链接。大麦模式免登录、无需联系人或观演人，
  **不自动提交订单、不绕过验证码/风控**。
- **桌面启动（Windows）**：`desktop.py` 一键启动 + 独立 Edge/Chrome 应用窗口；安装
  `在场 ZAICHANG`、`在场 · 大麦网`、`在场 · B站会员购` 桌面与开始菜单快捷方式；
  服务按需启动、单实例复用、窗口关闭自动停服、日志落盘；不用再开终端敲 `python run.py`。
- **稳定性**：轮询间隔 ±15% 随机抖动、库存接口异常指数退避重试、可重试下单错误上限重试、
  下单结果不明或风控时立即停止自动重试（避免重复下单）、库存不足继续守候。
- **安全**：访问密码门 + HMAC 签名令牌 + 失败限流；API 全部 `no-store`；静态页 CSP；
  HTML 动态内容全量转义；收银台使用 5 分钟一次性签名令牌；不绕过验证码、风控或限购；
  不自动支付。

---

## 2. 快速开始（Windows / 本机）

> **本目录就是完整安装包**：`runtime/` 自带便携 Python 3.12 + 全部运行/测试依赖 + 离线 wheels；
> 浏览器使用系统 Edge/Chrome（Windows 10/11 通常自带）。普通用户不需要联网安装 Python、不需要 Node.js、不需要 DSH 运行时。
> 系统要求：Windows 10/11 x64，以及 Microsoft Edge 或 Google Chrome（Windows 通常自带 Edge）。
> 自包含目录清单、离线修复、迁移与验收步骤见 **[docs/INSTALL_BUNDLE.md](docs/INSTALL_BUNDLE.md)**。

### 2.1 一键安装（普通用户，推荐）

1. 把**整个 `D:\Script` 目录**（必须包含 `runtime\`）复制/解压到本机同一磁盘位置；不要只拷 `app` 或 `web`。
2. 双击根目录的 **`setup.bat`**（或运行
   `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_bundle.ps1`）。
   脚本不联网、不需要管理员权限，会：校验内置运行时 → 运行环境自检 → 用
   `runtime\python\pythonw.exe` 创建桌面/开始菜单快捷方式 → 再次自检。
3. 双击桌面快捷方式：**`在场 ZAICHANG`**（默认入口）、**`在场 · 大麦网`**、**`在场 · B站会员购`**；
   也可以双击 `run.bat` / `run.ps1` 以控制台方式启动（同样优先使用内置 runtime）。
4. 首次打开输入访问密码。演示默认密码 **`ticket-demo`**；想修改请复制 `.env.example` 为 `.env`，
   修改 `ACCESS_PASSWORD` 后重新打开（真实模式请务必设置强密码）。
5. 不需要联网安装任何依赖。若运行环境文件损坏，可用 `scripts\setup_bundle.ps1 -RepairRuntime`
   从 `runtime\wheels` 离线重装依赖。

常用自检/卸载命令（用内置 Python）：

```powershell
cd D:\Script
.\runtime\python\python.exe scripts\check_env.py --browser
.\runtime\python\python.exe desktop.py --check
.\runtime\python\python.exe desktop.py --uninstall   # 只删 6 个快捷方式，不动 data/
.\runtime\python\python.exe -m pytest -q            # 可选：完整回归测试
```

### 2.2 开发者方式：使用已有 Python / 虚拟环境

如你已自行安装 Python 3.11+ 并希望用 venv 开发，可按传统方式安装（不会影响内置 runtime）：

```powershell
cd D:\Script

# 可选：创建虚拟环境（不使用 runtime/ 时可这样）
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 安装运行依赖
python -m pip install -r requirements.txt
# 测试依赖（跑 pytest 才需要）
python -m pip install -r requirements-dev.txt

# 自检：依赖、配置、无头浏览器
python scripts/check_env.py --browser

# 启动
python run.py

```

打开 **http://127.0.0.1:8000**。也可用 `.\.venv\Scripts\python.exe desktop.py --install` 创建
指向 venv 的快捷方式（会覆盖原指向内置 runtime 的同名快捷方式；普通用户无需这一步，直接使用 2.1 的 `setup.bat`）。

- 演示默认访问密码：**`ticket-demo`**（在 `.env` 的 `ACCESS_PASSWORD` 修改；真实模式务必修改）。
- 首次启动会自动种入演示账号「星海测试员」，可以直接开始监控，无需先扫码。
- 也可以直接打开 `http://127.0.0.1:8000/demo/detail.html?id=1001`，后端会重定向到
  `/?demo=1001` 并自动加载首个演示项目。
- 国内网络安装慢时，可加镜像：`python -m pip install -i https://mirrors.aliyun.com/pypi/simple/ -r requirements.txt`。
- 想观察浏览器下单过程：在 `.env` 设置 `BROWSER_HEADLESS=false` 后重启。

> 浏览器：完整包**默认不内置 Chromium**，直接使用系统 Edge / Chrome（Windows 10/11 通常自带 Edge）。
> 若你自行把 Playwright Chromium 装到 `runtime/browsers`，运行时会被自动优先使用；否则依次尝试本机 Edge、Chrome。
> 若三者都没有：安装 Edge/Chrome，或运行 `.\runtime\python\python.exe -m playwright install chromium`
> （需要联网），或在 `.env` 设置 `BROWSER_CHANNEL=msedge`。

### 第一次演示建议这样走

1. 选择演示项目 **《雾中灯塔》**，点击「解析链接」。
2. 点击「迷雾场 · 沉浸席 B 区」（已售罄，演示约第 2 次轮询后回流 2 张）。
3. 填写联系人姓名（如 `林小满`）与手机号（如 `13800138000`），保持频率 `1s`、数量 `1`，
   下单方式选「API 直连」，点击「开始监控」。
4. 任务面板会出现一个独立任务：第 1 次轮询售罄 → 第 2 次轮询检测到回流 → 自动下单成功，
   展示订单号与「演示订单创建成功，未发生真实支付」。
5. 再试一次「浏览器下单」：Playwright 会打开本地收银台，自动填写联系人、点击提交，
   随后任务变为已成交并展示订单号（默认无头模式，想看过程设 `BROWSER_HEADLESS=false`）。
6. 试「实名制」项目 **林间音乐会**：联系人栏自动禁用并提示留空；在「观演人」中勾选与
   购买数量一致的已绑定观演人（默认会自动选好前 N 位），再开始监控。
7. 想验证独立停止：在同一场次选两个票档（例如 1001 首日「内场 VIP 票」+「看台 B 区」），
   或选一个持续售罄的「看台 B 区 · 终章场」，点击单个任务或场次头上的「停止本场」。
8. 右上角登录态 → 退出登录，再点「扫码登录」→「模拟扫码并确认」可重新登录。
9. 演示数据被买掉后，可点任务区的「重置演示」（会清空任务并恢复初始库存）。

### 演示项目与放票剧本

演示的放票按「场次轮询次数」触发；同一个场次同时监控多个票档时，轮询会累加，因此实际
比说明略早达到。文案均已标注「演示：约第 N 次轮询后」。

| 项目 | 类型 | 场次 × 票档 | 看点 |
| --- | --- | --- | --- |
| `1001` 2027 星海音乐节 · 上海站 | 非实名 / 音乐节 | 3 × 3 | 首日看台 B 区第 3 次轮询回流 2 张；周六 VIP 第 4 次回流 1 张；周六看台 B 区第 6 次开售 4 张；周日看台 B 区持续售罄（适合测持续监控与独立停止）；其余 5 档初始可购 |
| `1002` 沉浸式悬疑话剧《雾中灯塔》 | 非实名 / 话剧 | 2 × 3 | 首场沉浸席 B 区第 2 次轮询回流（最快看到成交）；次场 A 区第 5 次回流；其余初始可购 |
| `1003` 2027 世界巡演 · 林间音乐会 | **实名制** / 音乐会 | 2 × 3 | 联系人禁用 / 留空；从已绑定的 2 位观演人（林小满 A1、周屿 A2）中选择；数量最多 2；首场林冠区第 3 次回流 2 张；其余初始可购 / 预售 |

演示链接格式：`http://127.0.0.1:8000/demo/detail.html?id=1001`，也支持
`/demo/project/1001`、任意 `http(s)` 链接 + `id=1001`（Bilibili / 大麦域名除外）。
真实模式按 `TICKET_PROVIDER` 限定域名：`bilibili` 只接受 `bilibili.com` 链接，
`damai` 只接受 `damai.cn` 链接；在错误模式下粘贴对方链接会得到明确的切换提示。

---

## 3. 切换真实 Bilibili 会员购接入

> **重要且诚实的前提**：真实模式的公开只读接口（活动信息/场次/票档/库存）与扫码登录
> 二维码生成已在编写时通过线上接口探活；**真实下单链路没有用真实账号与真实演出票验证过**
> （本项目没有也不应附带任何人的登录凭据），只通过离线 fixture、请求体分支单测与错误分类
> 单测覆盖。平台接口与风控策略可能随时变化，请先在低价/可退项目上自行评估，并自行承担
> 使用风险。

### 步骤

1. 复制 `.env.example` 为 `.env`，修改：

   ```dotenv
   TICKET_PROVIDER=bilibili
   ACCESS_PASSWORD=换成你自己的强密码
   # APP_SECRET=可留空（自动生成到 data/.app_secret）
   ```

2. 重启 `python run.py`。顶部标签会变为「Bilibili 会员购 · 真实接入」。
3. 点「扫码登录」→ 用 Bilibili 手机客户端扫码并确认。成功后：
   - 后端调用会员购购票人列表，读取该账号已绑定的观演人（实名项目需要）；
   - Cookie（`SESSDATA`、`bili_jct`、`DedeUserID` 及其他 `Set-Cookie` 字段）保存到
     `data/cookies/bilibili_cookies.json`（本机文件，请勿提交/分享；`.gitignore` 已忽略 `data/`）；
   - 重启后自动加载 Cookie 并通过 `nav` 接口校验；失效会在界面提示重新扫码。
4. 粘贴形如 `https://show.bilibili.com/platform/detail.html?id=1004542` 的链接并解析。
   支持带额外参数、分享文案、参数顺序不同、不带协议等常见格式（详见
   [docs/API_CONTRACT.md](docs/API_CONTRACT.md) 与测试）。
5. 选择票档。Bilibili 的 `预售中` 若平台标记为可点击，会被视为 `purchasable=true`，
   卡片上会标注「平台显示预售中，当前可提交订单」；`已售罄` / `不可售` 视平台标记而定。
6. 填写/选择身份信息并开始监控。下单方式在真实模式只开放 **API 直连**：
   `order/prepare` 预下单 → `order/createV2` 创建订单。创建成功后任务立即结束并展示订单号，
   请在官方 App / 网页订单中心于 15 分钟内完成支付（**本工具不自动支付**）。

### 真实模式的安全边界

- **不实现**验证码识别、滑块/人机验证绕过、`v_voucher` / `gaia_vtoken` 绕过、代理轮换、
  多账号并发、请求签名伪造或限购绕过；`ignoreRequestLimit` 不发送 `true`。
- 预下单/创建订单返回风控或安全验证（如 HTTP 412、`v_voucher`、风控文案）时，任务进入
  `failed` + `error_code=ORDER_ACTION_REQUIRED`，停止并提示手动去官方页面处理。
- `order/createV2` 一旦发出，遇到超时、5xx、非 JSON、缺少订单号等情况不会盲目重试：
  标记 `ORDER_ACTION_REQUIRED` 并提示立即到官方订单中心核对，避免重复下单。
- 库存不足/售罄会继续轮询；登录失效会停止并提示重新扫码；未知业务拒绝默认停止重试。
- 实名项目只发送所选观演人的 `buyer_info`，不填联系人；非实名项目只发送联系人字段，
  `buyer_info` 为空。
- 数量受票档 `static_limit` 与本项目 `MAX_QUANTITY=6` 的双重截断；默认单账号单任务，
  不做批量/代拍/多账号。
- **浏览器下单策略仅在演示模式开放**：真实 Bilibili 页面依赖动态 DOM / 登录 / 风控交互，
  没有稳定可靠的通用选择器；为了不交付一个“看起来能用但会误点”的真实浏览器执行器，
  真实模式仅开放经过请求体单测覆盖的 API 直连。`BrowserOrderExecutor` 本身完整实现，
  演示模式下有真实 Playwright 端到端测试。

如平台接口变更，适配层集中在 `app/providers/bilibili.py`（映射 `map_project`、
`get_inventory`、`api_place_order`）；执行器与监控调度不需要改。

---

## 4. 切换大麦网监控提醒模式（真实接入）

> **能力边界（先看这里）**：大麦网本轮实现的是 **真实活动解析 + 场次/票档库存监控 + 可购提醒**，
> **不自动下单**。大麦的票档接口由平台安全验证保护（x5 / 滑块），本项目不识别、不绕过验证码；
> 首次读取票档或验证失效时，点击页面「大麦验证」会打开一个可见浏览器窗口，请由你本人在大麦页面中
> 完成验证。大麦的下单需要登录态与额外风控参数，本项目不做大麦自动下单/自动支付，也不提供大麦收银台。
>
> 已实测（2026-12-20）：大麦公开 MTOP 活动/场次接口可用，真实活动 `1101766290954`
> 解析出 2 场、场地/限购/实名规则/海报；票档接口触达平台安全验证时只返回
> `DAMAI_VERIFICATION_REQUIRED`，不绕过；人工验证窗口的启动、等待与超时关闭已实测。
> **需要人工完成滑块的真实验证成功链路**无法由自动化代替，请以你本机实际体验为准。

### 适用场景

- 想不盯着大麦 App，也能在本地控制台看到真实活动、场次与票档状态；
- 想对某个票档持续守候回流/开售，可购时得到明显的页面提醒与官方购买链接；
- 不要求工具自动提交大麦订单、不绕过平台验证码或风控。

### 步骤

1. 复制/编辑 `.env`：

   ```dotenv
   TICKET_PROVIDER=damai
   ACCESS_PASSWORD=换成你自己的强密码
   # DAMAI_TIMEOUT_SECONDS=20
   # DAMAI_VERIFY_TIMEOUT_SECONDS=180
   ```

2. 重启 `python run.py`；或直接用桌面端「在场 · 大麦网」快捷方式（无需改 `.env`，见第 5 节）。
   顶部标签会显示「大麦网 · 监控提醒模式」，界面显示「仅监控提醒」「免登录监控」。
3. 粘贴大麦活动链接，例如
   `https://detail.damai.cn/item.htm?id=1101766290954` 或
   `https://m.damai.cn/shows/item.html?itemId=1101766290954`，点击「解析链接」。
4. 如果接口要求安全验证，页面会出现明确提示与「大麦验证」按钮：
   - 点击「大麦验证」→ 服务端打开一个可见的 Edge/Chrome 窗口并进入大麦活动页；
   - 请在该窗口中**由你本人**完成大麦滑块/安全验证、等待票档出现；验证成功后窗口会自动关闭；
   - 控制台自动重新加载活动，显示真实场次与票档。默认最多等待 180 秒
     （`DAMAI_VERIFY_TIMEOUT_SECONDS` 可调，30–600）。
   - 提示：验证页面里的登录/购买操作由你自行决定；工具只读取票档数据，不代替你登录或购买。
5. 选择场次与票档。下单方式只有「仅监控提醒」：无需登录、无需填写联系人或观演人
   （即使该活动是实名制），数量仍受该票档限购与 `MAX_QUANTITY` 约束。
6. 点击「开始监控提醒」。检测到 `purchasable` 且库存满足数量时，任务会变成
   **已可购** 并显示「可购提醒」卡片：票档、`¥价格 × 数量`、检测时间与
   **「前往大麦网购买」** 链接；不会出现订单号/「已成交」。
7. 监控过程中若大麦验证失效，任务会失败并提示 `DAMAI_VERIFICATION_REQUIRED`；点击失败卡片上的
   **「重新验证」**（或页面上的「大麦验证」）完成后，重新开始监控即可。

### 大麦模式的安全边界

- **不实现**验证码识别、滑块/人机验证自动通过、风控绕过、代理轮换、多账号或限购绕过；
  遇到 `FAIL_SYS_USER_VALIDATE` / x5 挑战只提示人工验证，不重试轰炸、不伪造 `bx-ua` 等参数。
- **不自动下单、不自动支付**：`WatchOrderExecutor` 不发任何下单请求；`api_place_order` 对
  大麦 provider 直接返回不支持。任务成功 = 发现可购票档（监控目标达成），并非已经买到票。
- 只读取公开活动/场次接口；票档 `/subpage` 数据在**你完成大麦页面验证后**由服务端读取并缓存到
  `data/damai_cache/<itemId>.json`，验证 Cookie 存到 `data/cookies/damai_cookies.json`（均已 `.gitignore`）。
- 不导入/存储大麦账号密码；不提供大麦登录。购买请前往大麦官方 App / 网页并自行登录。
- 请遵守大麦用户协议与购票规则，仅用于本人正常购票；控制检测频率，勿对平台施压。

### 离线验收 / 只读探测

```powershell
# 只读探测真实公开活动/场次（不访问票档接口、不触发验证、不登录、不下单）
.\runtime\python\python.exe scripts\live_damai_probe.py 1101766290954 --detail-only

# 尝试完整只读（票档接口需要人工验证时会退出码 2 并说明；不绕过）
.\runtime\python\python.exe scripts\live_damai_probe.py 1101766290954

# 离线验收：使用公开详情 + 合成票档 fixture，不访问网络
$env:TICKET_PROVIDER='damai'
$env:DAMAI_FIXTURE_FILE='D:\Script\tests\fixtures\damai_offline_fixture.json'
$env:DATA_DIR='D:\Script\data\damai_demo_tmp'
$env:ACCESS_PASSWORD='ticket-demo'
.\runtime\python\python.exe run.py
```

离线 fixture 是测试数据（2 场 6 票档：早鸟票 98 可购、普通票 128 缺货登记、VIP 票 228 即将开抢、
预售票 168 即将开抢、看台票 268 可购、内场票 368 缺货登记），仅用于验收 UI 与 watch 流程；
**不要**把它当成真实库存。普通使用请留空 `DAMAI_FIXTURE_FILE`。

### 已知限制

- **仅提醒，不保证买到**：大麦模式只负责盯库存并在可购时提醒，不保证有票、不保证抢到、不代替你完成购买；
  是否可购、价格、限购与最终订单以大麦官方页面为准。请看到提醒后尽快自行前往官方渠道。
- 大麦真实票档读取依赖用户人工通过验证；验证成功后的票档快照会缓存，后续监控若再次触发
  安全验证会停止该任务并要求重新验证（不会用过期缓存冒充实时库存）。
- 大麦未实现自动下单、候补、支付、通知推送（微信/邮件/Webhook）；可购提醒在控制台页面内显示。
- 大麦页面/接口/字段可能随时变化；适配层在 `app/providers/damai.py`。当前真实只读探活以
  活动 `1101766290954` 为准；票档层字段映射由离线 fixture 与单元测试覆盖。

---

## 5. 桌面启动（Windows）

不想每次开终端输入 `python run.py` 时，可安装桌面启动快捷方式。**完整安装包用户只需双击
根目录 `setup.bat`**：它用内置 `runtime\python\pythonw.exe` 创建以下 6 个快捷方式，完全离线、无需管理员权限。

```powershell
# 完整安装包一键安装（推荐）
setup.bat

# 等价的手动方式：用运行本项目的同一个 Python 安装快捷方式（桌面 + 开始菜单 Programs）
python desktop.py --install
python desktop.py --check
python desktop.py --uninstall

# 也可以直接运行 PowerShell 脚本；若 PATH 上的 Python 未安装本项目依赖，
# 请显式指定 pythonw 路径（或先激活项目虚拟环境）：
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_desktop.ps1 `
  -PythonwPath "D:\你的Python环境\pythonw.exe"
```

> 关键提示：快捷方式必须指向**装有本项目依赖的 Python 环境**。请优先用 `python desktop.py --install`
> （`python` 用你平时成功运行 `python run.py` 的那个解释器）或直接运行 `setup.bat` 使用内置 runtime；
> 本机 PATH 上的 `D:\Python312`
> 未必装了 fastapi/uvicorn。直接跑 PowerShell 脚本若只能找到没装依赖的 Python，会给出警告并
> 仍创建快捷方式，但双击会启动失败；脚本现在会**优先自动发现 `runtime\python\pythonw.exe`**，
> 也可显式传 `-PythonwPath`。安装后可用
> `python desktop.py --check` 查看当前 Python、依赖、浏览器与端口。

安装后会创建三个入口快捷方式（桌面与开始菜单 Programs 各一份，共 **6 个 `.lnk`**），双击即以
**独立应用窗口**（Edge/Chrome `--app`，专用 profile）打开控制台：

| 快捷方式 | 作用 |
| --- | --- |
| `在场 ZAICHANG` | 默认入口，沿用 `.env` 的 `TICKET_PROVIDER`（无 `.env` 时演示模式） |
| `在场 · 大麦网` | 以 `--provider damai` 打开大麦监控提醒模式（不改 `.env`） |
| `在场 · B站会员购` | 以 `--provider bilibili` 打开 Bilibili 真实接入（不改 `.env`） |

- **自动服务生命周期**：优先用 `PORT`（默认 8000）；若端口被占用或已有其它 provider 的服务，
  自动顺延寻找空闲端口。若已有**相同 provider** 的本应用在运行则直接复用（不会新起第二个、也不会在
  窗口关闭时停掉它）；否则在后台启动本地服务，**关闭应用窗口时自动优雅停服**（只停自己启动的服务）。
  使用 `pythonw.exe` 启动，日常不弹黑色控制台窗口；日志写入 `data/logs/desktop.log`。
- **快捷方式**指向当前 Python 环境的 `pythonw.exe` + 当前项目的 `desktop.py`，图标为 `web/app.ico`；
  工作目录固定在项目根。移动项目目录或更换 Python 后重新运行安装脚本即可。
- 桌面启动器不改变安全模型：仍需输入访问密码（默认 `ticket-demo`）；浏览器 profile 中的登录态
  （访问令牌）会保留在 `data/desktop_profile/`。大麦与 B 站模式各自的 Cookie/缓存仍按原规则保存。
- 卸载：`python desktop.py --uninstall` 或
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\uninstall_desktop.ps1`，
  只删除这三个 `.lnk`，不删除 `data/`。
- 高级参数：`python desktop.py --provider damai --port 8898 --data-dir D:\tmp\zc`；
  `--no-browser`（只起/复用服务并等待退出，用于自动化/排障）、`--exit-after N`（测试用）、
  `--ready-file PATH`、`--pythonw-path`（安装时覆盖 Python 可执行文件）等；完整说明、日志位置、
  生命周期与排障见 **[docs/DESKTOP.md](docs/DESKTOP.md)**。

> 说明：这是「一键快捷方式 + 独立应用窗口」，不是打包后的独立 `.exe` 安装包；Python 与依赖仍需
> 留在本机。首次双击若 Edge 提示来源/固定到任务栏等，按浏览器常规提示操作即可。

---

## 6. 架构与代码地图

```text
浏览器 / 控制台 (web/)
   │ 访问密码 -> Bearer token
   ├─ POST /api/project/load ──────────► URL 解析 (urllib.parse) ─► Provider.load_project
   │                                                               │  demo: 本地剧本
   │                                                               ├─ bilibili: getV2 映射
   │                                                               └─ damai: MTOP 详情/场次/票档 + 人工验证缓存
   ├─ POST /api/monitor/start ─────────► 校验身份/数量/重复任务 ─► MonitorManager.start
   │                                                               └─ 每个 (场次,票档) 一个 asyncio.Task
   │                                                                    │
   │                 ┌──────────────────────────────────────────────────┘
   │                 ▼
   │          Provider.get_inventory（HTTP 库存接口） ─► 不可购? 抖动等待，继续轮询
   │                 │ 可购且库存足
   │                 ▼
   │          OrderExecutor.create_order（策略隔离）
   │            ├─ ApiOrderExecutor ─► Provider.api_place_order（demo / Bilibili prepare+create）
   │            ├─ BrowserOrderExecutor ─► Playwright 打开一次性收银台，填写/勾选/提交
   │            └─ WatchOrderExecutor ─► 大麦仅监控提醒：不提交订单，生成可购提醒 + 官方链接
   │                 │
   │                 ▼
   │          结果分类 success / not_available / retryable / login_required / action_required / failed
   │                 │
   └─ GET /api/monitor/status ◄──── Task 快照（轮询次数、last_event、logs、result…）
```

```text
D:\Script
├─ app/
│  ├─ main.py                FastAPI 路由、异常处理、CSP/安全头、静态托管
│  ├─ container.py           依赖装配（Provider / 项目缓存 / Manager / Access / Cookie）
│  ├─ config.py              环境配置与 Settings 数据类
│  ├─ models.py              Pydantic 模型：Project / Session / TicketTier / 请求体等
│  ├─ url_parser.py          urllib.parse 抽 id、链接格式、provider 域名边界
│  ├─ validation.py          联系人/手机号/观演人校验
│  ├─ order_payload.py       非实名/实名身份分支（纯函数）
│  ├─ monitor.py             MonitorManager：独立任务、抖动、退避、停止、清空、日志
│  ├─ security.py            访问密码、HMAC 令牌、失败限流、一次性收银台令牌
│  ├─ cookie_store.py        Cookie 持久化（原子写入）
│  ├─ qr.py                  二维码 PNG data URI
│  ├─ providers/
│  │  ├─ base.py             TicketingProvider 抽象与 OrderRequest / OrderOutcome
│  │  ├─ demo.py             演示 Provider（活动、动态库存、登录、API/收银台下单）
│  │  ├─ demo_data.py        演示活动与剧本
│  │  ├─ bilibili.py         Bilibili 真实适配（映射、扫码、Cookie、下单、风控分类）
│  │  └─ damai.py            大麦真实适配（MTOP 签名、映射、库存提醒、人工验证）
│  └─ executors/
│     ├─ base.py             OrderExecutor 接口
│     ├─ api.py              ApiOrderExecutor
│     ├─ browser.py          BrowserOrderExecutor（Playwright）
│     ├─ watch.py            仅监控提醒执行器（大麦，不下单）
│     └─ __init__.py         执行器工厂
├─ web/                      原生前端（index / styles / app + 独立收银台 checkout）
├─ tests/                    单元、API、离线映射、浏览器 E2E 与 QA 独立测试
├─ docs/                     API 契约、安装包说明、桌面端说明、QA 报告、截图
├─ scripts/                  check_env.py、live_*_probe.py、setup_bundle.ps1、install/uninstall_desktop.ps1
├─ runtime/                  便携 Python 3.12 + 依赖 + wheels/（自包含运行环境；见 INSTALL_BUNDLE.md）
├─ setup.bat                 完整安装包一键安装（校验 → 自检 → 6 个快捷方式）
├─ requirements-lock.txt     35 个运行/测试依赖精确版本（与 runtime/wheels 匹配）
├─ release/                  可分发完整 ZIP + SHA256SUMS（可选）
├─ desktop.py                桌面启动器（独立应用窗口 / 单实例 / 服务生命周期）
├─ run.py / run.ps1 / run.bat
├─ requirements.txt / requirements-dev.txt / pytest.ini / .env.example
└─ data/                     运行时 Cookie、密钥、缓存、日志、桌面 profile（gitignore；不含在发布包）
```

### 任务状态机

`running`（监控中）→ `ordering`（下单中）→ `success` / `failed`；任意轮询阶段都可被
`stopped`。终态不会再被覆盖。关键语义：

| 情况 | 行为 |
| --- | --- |
| 售罄 / 预售中不可购 / 余票小于购买数量 | 继续轮询，`last_event` 更新 |
| 检测到 `purchasable` 且库存足够 | 进入 `ordering`，调用所选执行器 |
| 下单成功 | `success`，`result` 写入订单号/金额/方式/文案；任务结束 |
| `not_available`（库存竞争失败） | 回到 `running`，继续守候；不会累加失败次数 |
| `retryable`（如预下单超时） | 退避后重试，最多 `MAX_ORDER_ATTEMPTS`（默认 3）次；超限 `failed` |
| `login_required` | 立即 `failed` + `error_code=LOGIN_REQUIRED`，界面提示重新扫码 |
| `action_required`（风控/结果未知） | 立即停止，不自动重试；提示先核对官方订单 |
| 用户停止 | `running` 任务立即取消并 `stopped`；`ordering` 任务不强制取消，等待本次结果 |
| 登出 | 所有 `running` 任务立即 `failed(LOGIN_REQUIRED)`；`ordering` 以实际结果为准 |
| 清空（`include_running=false`） | 仅移除终态任务 |
| 清空（`include_running=true`） | 先停止并移除进行中任务；若存在 `ordering` 则整体 409 `ORDER_IN_FLIGHT` |

每个任务独立保存 `poll_count`、`order_attempts`、`last_check`、`last_ticket`、`last_event`、
最近 30 条 `logs`、`result`、`error_code`、`stop_requested`。任务只存在内存中，服务重启后
清空；演示订单记录与库存同样在内存中（Cookie 与密钥会持久化）。

### 轮询节奏

- 正常间隔：`interval_seconds × (1 ± MONITOR_JITTER)`（默认 ±15%）。
- 库存接口异常：指数退避 `max(interval,1s) × 2^(n-1)`，上限 30s，再加抖动；不设最大次数
  （平台长时间不可用时持续退避，用户可随时停止）。
- 下单可重试错误：退避后重新轮询并尝试；`MAX_ORDER_ATTEMPTS` 次后 `failed`。
- 停止响应：等待使用 `asyncio.wait_for(stop_event.wait(), timeout=delay)`，停止时立即取消
  轮询任务，不必等当前间隔结束。

### 身份分支（下单参数构造）

- 非实名（`real_name=false`，`need_contact=true`）：
  - 前端：联系人姓名、手机号必填；`attendee_ids` 不参与。
  - 后端 `normalize_contact` 校验（姓名 2–30 字；手机支持空格/连字符/`+86`，规范为 11 位）。
  - `build_order_identity` 产出 `mode="contact"`、`contact={name,mobile}`、`attendees=[]`。
  - Bilibili `createV2`：`buyer`、`tel`、`buyer_info="[]"`；`prepare` 的 `buyer_info=[]`。
  - 演示订单记录只审计 `identity_mode / contact_present / attendee_ids`，不落库明文联系人或
    Cookie；API 快照也不包含联系人/手机号。
- 实名（`real_name=true`，`need_contact=false`）：
  - 前端：联系人输入禁用留空；从 `login.user.attendees` 里选择与数量一致的观演人。
  - 后端：忽略任何联系人字段；校验观演人数量、去重、归属当前账号。
  - `build_order_identity` 产出 `mode="real_name"`、`contact=None`、`attendees=[...]`。
  - Bilibili `createV2`：`buyer_info` 为所选观演人 JSON 字符串（真实姓名字段来自
    `buyer/list`）；**不会**出现 `buyer`/`tel`。
  - 演示订单记录 `identity_mode="real_name"`、`contact_present=false`、`attendee_ids=[...]`。

### 登录与 Cookie

- 演示：首次启动自动种入 `SESSDATA=demo_sess_…`、`bili_jct=demo_csrf_…`、`DedeUserID=demo-001`；
  `POST /api/login/logout` 清 Cookie 并写 `data/demo_logged_out`，重启不会自动复活，
  重新模拟扫码才会清除标记。二维码为真实 PNG，内容为演示 URL；`simulate` 一步完成扫码确认。
- 真实：`passport-login/web/qrcode/generate` → 轮询 `.../poll`（86101 待扫码 / 86090 已扫码 /
  86038 已过期 / 0 成功），成功后合并 `Set-Cookie`、必要时跟随 crossDomain 票据 URL、
  保存 Cookie，再用 `x/web-interface/nav` 校验并获取用户信息，`buyer/list` 获取观演人。
  启动/调用 `/api/login/status` 自动读文件校验；登出清文件；`login_required` 时清缓存。
- 所有日志与 API 响应不输出 Cookie、访问令牌、收银台 token 或完整联系人信息。

### 安全设计

- 默认绑定 `127.0.0.1`；访问密码门（默认 `ticket-demo`，可用 `ACCESS_PASSWORD` 修改），
  常量时间比较，5 次失败/60s 限流（返回 429 + `Retry-After`）。
- 访问令牌：HMAC-SHA256 签名、12h 过期、`kind=access`；`Authorization: Bearer`。
  任何 401 都让前端回到访问门。非 ASCII/篡改/过期令牌统一 401/400，不产生 500。
- 收银台令牌：`kind=checkout`、5 分钟、一次性 nonce、绑定项目/场次/票档/数量/联系人/
  观演人/演示数据 generation；篡改、过期、复用、重置后旧令牌、联系人/观演人篡改都会被拒绝。
- 浏览器/API 下单都要求登录；收银台 `confirm` 再次校验库存并扣减（并发只成功一次）、
  确认前再次校验登录态。
- API 响应 `Cache-Control: no-store`；`X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、
  `Referrer-Policy: no-referrer`；页面 CSP 禁止内联脚本与 `unsafe-eval`，仅允许同源脚本、
  内联样式、`data:`/`https:` 图片（封面与二维码）、同源连接。
- 前端所有 API 文本使用转义/`textContent`，不把用户输入拼进未消毒 HTML；链接只用于解析，
  不作为可点击 `href`。
- `.env`、`data/` 已 `.gitignore`；Cookie 文件采用原子写入；`data/.app_secret` 自动生成。

---

## 7. 主要 API

完整字段、状态码、错误结构见 **[docs/API_CONTRACT.md](docs/API_CONTRACT.md)**。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/auth/password` | 校验访问密码，返回 Bearer token |
| GET | `/api/auth/session` | 校验访问令牌 |
| GET | `/api/meta` | 模式、provider、支持的下单方式、限制、演示项目 |
| GET | `/api/login/status` | 登录态、用户、观演人（大麦返回免登录访客） |
| POST | `/api/login/qrcode` | 创建登录二维码（大麦返回 422 `LOGIN_NOT_SUPPORTED`） |
| GET | `/api/login/qrcode/{qr_id}` | 轮询扫码状态 |
| POST | `/api/login/qrcode/{qr_id}/simulate` | 演示：模拟扫码/确认 |
| POST | `/api/login/logout` | 退出登录（Bilibili/演示会终止运行中任务；大麦无登录态且不停止任务） |
| POST | `/api/damai/verify` | 大麦：打开可见浏览器等待人工验证并抓取票档（需访问令牌） |
| POST | `/api/project/load` | 解析 URL 并加载活动/场次/票档 |
| POST | `/api/monitor/start` | 为每个所选票档创建独立任务 |
| POST | `/api/monitor/stop` | 按 `task_id` / `session_id` / `all` 停止 |
| GET | `/api/monitor/status` | 实时任务列表、summary、最近事件/日志/结果 |
| POST | `/api/monitor/clear` | 清空终态任务，或停止并清空 |
| POST | `/api/demo/reset` | 仅演示：清任务并恢复库存/订单序/放票计数 |
| GET | `/api/demo/checkout/context` | 演示收银台上下文（签名 token） |
| POST | `/api/demo/checkout/confirm` | 演示收银台提交订单（签名 token） |

所有受保护接口需要 `Authorization: Bearer <token>`；错误统一为
`{"error": {"code": "...", "message": "中文提示", "details": ...}}`。

> 说明：`POST /api/monitor/start` 的 `targets` 每个元素是一个 `(session_id, tier_id)`；
> 每个票档创建一个独立任务（`task_id`），`session_id` 可一次停止该场所有任务。
> 契约中「每场次独立任务」在实现中细化为「每场次 × 票档 独立任务」，更便于多票档同时守候、
> 独立停止与避免重复下单。

---

## 8. 配置

复制 `.env.example` 为 `.env`；环境变量优先于 `.env`。

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `TICKET_PROVIDER` | `demo` | `demo` 演示 / `bilibili` 真实会员购 / `damai` 大麦监控提醒（不自动下单） |
| `ACCESS_PASSWORD` | `ticket-demo` | 控制台访问密码；真实模式请改强密码 |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | 本地监听；不建议暴露公网 |
| `PUBLIC_BASE_URL` | 自动 | 浏览器收银台/示例链接使用的本机地址；端口或反代时配置 |
| `APP_SECRET` | 自动生成 | 令牌签名密钥；留空写 `data/.app_secret` |
| `DEMO_AUTO_LOGIN` | `true` | 首次启动是否自动种入演示登录 |
| `MONITOR_JITTER` | `0.15` | 轮询抖动比例（0–0.5） |
| `MONITOR_MIN_INTERVAL` / `MONITOR_MAX_INTERVAL` | `0.5` / `60` | 频率范围（秒） |
| `MAX_QUANTITY` | `6` | 单笔数量硬上限 |
| `MAX_ORDER_ATTEMPTS` | `3` | 可重试下单错误上限 |
| `BROWSER_HEADLESS` | `true` | 浏览器下单是否无头；false 可看过程 |
| `BROWSER_CHANNEL` | 自动探测 | `msedge` / `chrome` 或留空；也可安装 Playwright Chromium |
| `BROWSER_TIMEOUT_MS` | `20000` | 浏览器页面操作超时 |
| `BILIBILI_TIMEOUT_SECONDS` | `15` | 真实接口超时 |
| `DAMAI_TIMEOUT_SECONDS` | `20` | 大麦公开接口超时 |
| `DAMAI_VERIFY_TIMEOUT_SECONDS` | `180` | 大麦人工验证窗口最长等待（30–600s；前端请求超时应更长） |
| `DAMAI_FIXTURE_FILE` | 空 | 仅测试/离线验收用 fixture 路径；普通使用留空，不访问网络 |
| `CHECKOUT_TTL_SECONDS` | `300` | 演示收银台一次性令牌有效期 |
| `QR_TTL_SECONDS` | `180` | 二维码有效期（真实平台通常约 180s） |
| `TOKEN_TTL_SECONDS` | `43200` | 访问令牌有效期（12h） |
| `DATA_DIR` / `WEB_DIR` | `data` / `web` | 可选路径覆盖 |

---

## 9. 测试与验证

> 以下命令里的 `python` 在**完整安装包**中请替换为 `.\runtime\python\python.exe`（或直接使用已确认装有依赖的
> Python / 虚拟环境）；否则本机 PATH 上的 `D:\Python312` 可能缺依赖。也可以用 `.\runtime\python\python.exe -m pytest ...`。

```powershell
# 快速：单元 + API + 离线适配器 + 监控调度 + URL/安全（不启动浏览器）
python -m pytest -q -m "not e2e"

# 全量：额外包含真实 uvicorn + Playwright(Edge) 的 API/浏览器下单 E2E
python -m pytest -q

# 只跑 QA 独立验收（当前 -k "qa_" 会同时匹配 Round 1 与 Round 2 测试）
python -m pytest -q tests -m "not e2e" -k "qa_"

# QA 浏览器端到端
python -m pytest -q tests/test_qa_e2e.py tests/test_qa_e2e_checkout.py

# Round 2 QA 独立验收：大麦后端 + UI E2E + 桌面（62 项）
python -m pytest -q tests/test_qa_round2_backend.py tests/test_qa_round2_ui.py tests/test_qa_round2_desktop.py

# 真实 Bilibili 只读探测（不登录、不下单）
python scripts/live_bilibili_probe.py 1004542

# 大麦网离线测试（fixture，不访问网络）
python -m pytest -q tests/test_damai_offline.py

# 大麦网真实只读探测（detail-only 只读活动/场次，不触发票档验证；不登录、不下单）
python scripts/live_damai_probe.py 1101766290954 --detail-only

# 桌面启动器自检 / 无窗口启动（临时数据目录）
python desktop.py --check
python desktop.py --no-browser --port 8890 --data-dir D:\tmp\zc-data

# 桌面启动器单测 + 真实 Edge app 窗口 e2e（后者会短暂弹窗）
python -m pytest -q tests/test_desktop.py
$env:RUN_DESKTOP_WINDOW='1'; python -m pytest -q tests/test_desktop_e2e.py -s; Remove-Item Env:RUN_DESKTOP_WINDOW
```

测试使用 `tmp_path` 数据目录、随机本地端口与独立访问密码，不会污染根目录 `data/`；
默认 `MONITOR_JITTER=0` 以便断言稳定。真实 Bilibili 下单/扫码确认不纳入自动化（无凭据）。

<!-- TEST_RESULTS_START -->
### 9.1 最终验证结果

#### Round 2（2026-12-20：大麦监控提醒 + 桌面启动）

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 全量自动化（Round 1 既有 418 项 + 大麦离线 12 + 桌面 24 + QA Round 2 62；含真实 uvicorn/Edge E2E） | `python -m pytest -q` | **516 passed, 2 skipped, 0 failed**，155.25s（[full_pytest.log](docs/qa_round2/full_pytest.log)） |
| 非 E2E | `python -m pytest -q -m "not e2e"` | **500 passed, 1 skipped, 17 deselected**，95.58s（[not_e2e_pytest.log](docs/qa_round2/not_e2e_pytest.log)） |
| QA Round 2 独立验收（51 后端 + 4 UI E2E + 7 桌面） | `python -m pytest -q tests/test_qa_round2_backend.py tests/test_qa_round2_ui.py tests/test_qa_round2_desktop.py` | **62 passed**，62.94s；**PASS**，无阻断/功能性缺陷（[QA_REPORT_ROUND2.md](docs/QA_REPORT_ROUND2.md)） |
| 既有桌面启动器测试 | `python -m pytest -q tests/test_desktop.py` | **24 passed**，38.25s（[desktop_tests.log](docs/qa_round2/desktop_tests.log)） |
| 真实 Edge 应用窗口 E2E（开窗 / 复用开新窗 / 关窗停服） | `$env:RUN_DESKTOP_WINDOW='1'; python -m pytest -q tests/test_desktop_e2e.py -s` | **1 passed**，3.68s（[desktop_e2e_window.log](docs/qa_round2/desktop_e2e_window.log)）；普通 `pytest` 下默认 skip |
| 大麦离线适配器与 watch | `python -m pytest -q tests/test_damai_offline.py` | **12 passed**（公开详情 fixture + 合成票档；MTOP 握手/签名、风控不绕过、watch、实名豁免、验证失败） |
| 大麦真实只读探测（活动/场次） | `python scripts/live_damai_probe.py 1101766290954 --detail-only` | PASS：活动「沈阳·2027跨年演唱会《美好的时光》— 沈阳站」，2026-12-31 两场（19:30 / 22:30）、场地/地址/限购/规则解析成功 |
| 大麦票档接口真实试探（只读） | `python scripts/live_damai_probe.py 1101766290954` | 活动/场次可读；票档接口触发 `FAIL_SYS_USER_VALIDATE` → 明确提示人工验证（退出码 2），**未绕过、未重试轰炸** |
| 大麦人工验证窗口（超时路径） | `verify_in_browser`（`DAMAI_VERIFY_TIMEOUT_SECONDS=30`） | 可见 Edge 窗口成功打开并加载活动页；等待 30s 无人工验证 → `DAMAI_VERIFICATION_TIMEOUT`，随后关闭窗口、无残留；**人工完成滑块的成功链路由用户操作，自动化不替代** |
| 桌面快捷方式真实安装（Round 2 当时） | `python desktop.py --install`（当时绑定 DSH runtime Python） | 6 个 `.lnk` 写入桌面 + 开始菜单；QA 只读复核一致；**后续已由 9.4 的 `setup.bat` 重新指向内置 runtime** |
| 真实桌面快捷方式启动（lead 手工） | 双击「在场 · 大麦网.lnk」→ 窗口 `WM_CLOSE` | `/api/health` 返回 `provider=damai`；出现 Edge 窗口「在场 ZAICHANG · 票务监控台」；关窗后 8000 停止监听、启动器退出、该 profile 的 msedge 进程为 0（日志见 `data/logs/desktop.log`） |
| 环境自检 | `python scripts/check_env.py --browser` / `python desktop.py --check --provider damai` | PASS：依赖齐全、Edge 可启动、图标/脚本/端口检查通过 |

> 全量 2 个 skip 为：`test_bilibili_offline.py::test_live_public_project_readonly`（默认需 `RUN_LIVE=1`）
> 与 `test_desktop_e2e.py`（默认跳过避免弹窗；本轮已用 `RUN_DESKTOP_WINDOW=1` 单独跑过，1 passed）。
> 数字构成：既有 Round 1 **418 项全通过（零回归）** + 本轮新增 98 项 = 12 大麦离线 + 24 桌面 + 62 QA Round 2。
> 本轮 QA 未发现产品功能缺陷；其列出的文档/文案观察项（真实安装状态、Round 2 数字、快捷方式数量、不保证买到、
> `--check` Playwright 文案）均已在本次最终 README / DESKTOP.md / desktop.py 中同步。
> 文档与 `--check` 文案同步后，lead 于 2026-12-20 再次执行 `python -m pytest -q`：
> **516 passed, 2 skipped, 155.86s**（[final_full_pytest_lead.log](docs/qa_round2/final_full_pytest_lead.log)）。
> **未自动化 / 残余风险**：真实人工滑块验证成功后的真实票档抓取与监控未由自动化完成（需人工操作，不绕过）；
> QA 全程使用离线 fixture，未复验真实大麦网络；未实现大麦自动下单/支付/登录；真实快捷方式未由 QA 双击（属性只读核对 +
> 真实 Edge 窗口 e2e 已通过）；详见 [QA_REPORT_ROUND2.md](docs/QA_REPORT_ROUND2.md) §8。

#### Round 1（2026-12-19，本机 Windows / Python 3.12 / Edge 159）

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 全量自动化（单元 + API + 离线 Bilibili + QA 独立验收 + 真实 uvicorn/Edge 的 API/浏览器/UI E2E） | `python -m pytest -q` | **418 passed, 1 skipped, 0 failed**，73.52s（日志：[final_full_pytest.log](docs/qa/final_full_pytest.log)） |
| 快速（不含需浏览器的 `e2e`） | `python -m pytest -q -m "not e2e"` | **406 passed, 1 skipped, 12 deselected**，16.42s |
| QA 独立后端验收（Round 1） | `python -m pytest -q tests -m "not e2e" -k "qa_ and not round2_"` | **344 passed**，12.07s（[QA_REPORT.md](docs/QA_REPORT.md)） |
| QA 浏览器端到端（真实 uvicorn + Edge headless） | `python -m pytest -q tests/test_qa_e2e.py tests/test_qa_e2e_checkout.py` | **10 passed**，46.63s；§8 验收点 **11/11 PASS**（截图 [docs/qa/](docs/qa/)） |
| 浏览器下单 E2E（本仓库测试） | `python -m pytest -q tests/test_browser_e2e.py` | **2 passed**（非实名 + 实名 2 张；均拿到订单号；4.79s） |
| 真实 Bilibili 只读探测（不登录、不下单） | `python scripts/live_bilibili_probe.py 1004542` | PASS：真实活动/1 场次/4 票档映射成功；扫码二维码生成与 pending 轮询已线上探活；**真实登录确认/下单未用真账号验证** |
| 环境自检 | `python scripts/check_env.py --browser` | PASS：依赖齐全，Edge headless 启动成功 |

> 跳过项为 `tests/test_bilibili_offline.py::test_live_public_project_readonly`（默认需 `RUN_LIVE=1` 才访问真实平台）。
> `pytest.ini` 过滤了 httpx 0.29 在 MockTransport 测试中「每次请求传 cookies」的弃用提示；`requirements.txt` 锁定
> `httpx<1.0`，升级主版本时需按提示迁移 Cookie 传递方式。

### 9.2 覆盖范围

- **URL/Provider**：分享文本、中文标点、参数顺序/别名、无协议、路径形式、冲突 id、非法 scheme、凭据 URL、
  仿冒域名、provider 边界、超长输入；演示 3 项目载荷 9/5、6/4、6/4 与状态映射。
- **监控**：未登录/32 类启动校验原子性、每票档独立 task、按 task/session/all 停止、清空两种模式、
  `ORDER_IN_FLIGHT`、`DUPLICATE_TASK`、售罄回流（第 3 次）→ 成交且只下一单、预售第 6 次开售 qty 4、
  库存不足持续轮询、可重试错误 3 次上限、`action_required` 不重试、库存异常退避恢复、登出→
  `LOGIN_REQUIRED`、运行中/下单中登出的安全语义、日志 30 条上限、演示重置。
- **身份分支**：非实名联系人/手机号校验与规范化；实名观演人 1/1→2/2 自动选择、手动调整、恢复自动、
  数量约束；下单请求体离线断言（非实名含 `buyer`/`tel` 且 `buyer_info=[]`；实名无联系人字段、
  `buyer_info` 仅含所选观演人）。
- **收银台**：令牌签名/过期/用途/代际/篡改/复用/并发 5 次仅 1 单、联系人/数量/票档/观演人绑定、
  库存竞态不超卖、真实浏览器点击（非实名 & 实名）、失败/过期页。
- **安全**：访问门、限流、常量时间比较、非 ASCII/坏 token、无敏感信息泄露、Cookie 文件字段、
  CSP 无 `unsafe-eval`、路径遍历、XSS 四类端到端、统一错误结构、61 条畸形输入模糊测试、受控 500。
- **前端 §8**：11/11 验收点；1440/1024/768/375 无横向溢出；键盘选中票档、QR 弹窗 focus trap/Esc；
  0 未预期 console error / pageerror / CSP 违规 / 外部请求；真实模式浏览器选项禁用与演示入口隐藏。
- **Round 2 大麦（QA 独立 62 项 + 开发方 12 项）**：大麦 URL 30 例（13 合法 + 17 非法）与三 provider 边界；
  真实公开详情 fixture → 2 场 6 票档；watch 结果精确 8 键（`order_id=""`、`kind="watch"`、`purchase_url`）、
  无订单副作用、summary 7 键不变；实名活动 watch 免联系人/观演人/登录（含垃圾身份）；售罄/预售不触发、
  单任务/按场次停止；11 类启动校验；`/api/damai/verify` 鉴权/校验/fixture 422/success 透传/其它模式拒绝；
  4 种致命库存码 `failed + error_code` 不重试；MTOP token 握手、MD5 签名、`FAIL_SYS_USER_VALIDATE` 不绕过；
  浏览器人工验证窗口打开/30s 超时/关闭；UI：已可购/可购提醒/官方购买链接、无订单号/已成交/复制按钮、
  恶意 `javascript:` purchase_url 降级、409/失败卡重新验证、375px 无溢出、demo 旧订单/QR 回归。
- **Round 2 桌面（开发方 24 + 1 窗口 e2e + QA 7 项）**：`--check`（不启动服务/不建数据目录/端口顺延）、
  `--no-browser` 就绪→health→优雅退出→端口释放→ready-file/日志无密码/token；同 provider 复用且第二实例
  `owned=false` 不杀原服务；占用端口/provider 不同顺延；`--provider damai` + fixture 6 票档与 watch；
  `pythonw` 无控制台 + 日志；CTRL_BREAK 优雅停服；临时目录 6 个 `.lnk` 属性/幂等/精确卸载；
  真实 Edge app 窗口（`--app` + 独立 profile）开窗→复用开新窗→关窗→停服/端口释放/无残留；
  真实桌面 + 开始菜单 6 个快捷方式已安装并只读核对。

### 9.3 验收过程中发现并修复的问题（回归测试已固化）

| 问题 | 修复 |
| --- | --- |
| Windows 注册表把 `.js` 映射为 `text/plain`，CSP 下脚本被拒、页面停在 boot | `app/main.py` 在挂载静态目录前显式注册 `.js/.mjs/.css/.svg/.woff2/.json/.html` MIME；浏览器 E2E 通过 |
| 收银台自定义 checkbox 的原生 input 被装饰层拦截，Playwright `check()` 超时 | `BrowserOrderExecutor` 像真实用户一样点击 `label.co-attendee` 并校验 `checked`；实名浏览器下单通过 |
| QA-01：非 ASCII 令牌让 `verify_token` 抛异常并返回 500 | 拒绝非 ASCII 并捕获 base64/编码异常；统一 401 `AUTH_REQUIRED` / 400 `INVALID_CHECKOUT_TOKEN` |
| QA-02：演示模式运行中登出后任务仍能下单成功 | 登出立即将 `running` 任务置 `failed(LOGIN_REQUIRED)` 并取消轮询；`ordering` 任务以真实结果为准；Demo 下单/收银台再次校验登录态 |
| QA 观察项：Bilibili 的 venue/city/address/sale_start 与兜底 description 未统一清洗 | 全部走 `_clean_text`；`v_voucher` 无论是否有 token 一律 `action_required`，不触达 createV2 |
| QA 观察项：ASCII 尾部 `)`/`]`/`}` 被并入 URL、裸 `http://` 错误码；`/api` 404 与 500 响应头不一致 | 扩展尾随标点裁剪与裸 scheme 映射；`/api` 与未知路径统一中文 `NOT_FOUND`；中间件兜底 500 带安全头/no-store |
| 真实模式场次地点重复、刷新后任务在但活动卡消失 | 前端对相同 venue 去重；成功加载写入 `zc_last_url`，进入控制台静默恢复；显式锁定会清除 |

完整缺陷复现、PASS/FAIL 证据与残余风险见 [docs/QA_REPORT.md](docs/QA_REPORT.md)。
前端实现方的自检记录与 40 张过程截图索引见 [docs/FRONTEND_SELFTEST.md](docs/FRONTEND_SELFTEST.md)
（过程截图已不随交付目录保留，正式验收截图在 [docs/screenshots/](docs/screenshots/) 与 [docs/qa/](docs/qa/)）。

**Round 2 验收**：独立 QA 未发现阻断或功能性缺陷（62 项新增独立用例 + 全量 516 项通过）；其低优先级文档观察项
（真实快捷方式安装状态、Round 2 数字、快捷方式数量、不保证买到、`--check` Playwright 文案）已同步到
本 README、`docs/DESKTOP.md` 与 `desktop.py`。逐项 PASS/FAIL 表、14 张验收截图、5 份日志与残余风险见
[docs/QA_REPORT_ROUND2.md](docs/QA_REPORT_ROUND2.md) 与 [docs/qa_round2/](docs/qa_round2/)。

### 9.4 完整安装包（自包含 runtime）验证（2026-12-20）

为满足「拿到 `D:\Script` 就能在干净 Windows 上离线安装并运行」，本轮新增 `runtime/` 便携运行环境
与 `setup.bat` 一键安装；完整清单、迁移/修复与逐条验证见 **[docs/INSTALL_BUNDLE.md](docs/INSTALL_BUNDLE.md)**。

| 检查 | 结果 |
| --- | --- |
| `runtime/python` 便携 CPython 3.12.14 + 全部依赖（含测试依赖） | 在新路径下 imports / tkinter / Playwright + Edge 全部通过；**不再依赖 DSH runtime 或 PATH 上的 Python** |
| 离线 wheels | 35 个，54.3MB，精确匹配 `requirements-lock.txt`；`SHA256SUMS.txt` 校验；`pip --dry-run --no-index` 解析通过 |
| `setup.bat` / `scripts/setup_bundle.ps1` | PASS：`SETUP_BUNDLE_OK`；6 个快捷方式已重新指向 `D:\Script\runtime\python\pythonw.exe` |
| 真实快捷方式启动（「在场 · 大麦网」→ 关窗） | PASS：health `provider=damai`、窗口「在场 ZAICHANG · 票务监控台」、关窗后 8000 停止 / 启动器退出 / profile msedge 进程 0 |
| `run.bat` / `run.ps1` | PASS：均使用 `D:\Script\runtime\python\python.exe` 启动，health 为 demo；已清理测试进程 |
| 离线修复 `-RepairRuntime` | PASS：从 `runtime/wheels` 强制重装 35 包后 imports OK、依赖版本与锁文件一致 |
| 内置 runtime 全量回归 | **516 passed, 2 skipped**，155.22s（[final_bundle_pytest.log](docs/qa_round2/final_bundle_pytest.log)） |
| 内置 runtime 桌面窗口 e2e | **1 passed**，4.15s（[final_bundle_desktop_e2e.log](docs/qa_round2/final_bundle_desktop_e2e.log)） |

> 浏览器说明：完整包默认使用系统 Microsoft Edge / Google Chrome（Windows 10/11 通常自带 Edge），
> **不内置 Chromium**；如需完全脱离系统浏览器，可按 INSTALL_BUNDLE.md 用内置 Python 安装到 `runtime/browsers`。
> 可分发压缩包：`release/ZAICHANG_Windows_x64_complete_20261220.zip`（约 204MB，SHA-256 记录于
> `release/SHA256SUMS.txt`；不含个人 `data/`、`.env` 与缓存；已解压到干净目录冒烟通过）。

<!-- TEST_RESULTS_END -->

---

## 10. 已知限制

- **真实 Bilibili 下单未做真账号真票验证**；公开接口只读探活成功，请求体、身份分支和错误
  分类有离线测试。平台可能调整接口/风控/字段；请自行评估并在必要时更新
  `app/providers/bilibili.py`。
- 真实模式**不开放浏览器下单**（原因见 §3）；浏览器策略在演示模式完整可用并已 E2E 验证。
- **大麦网不自动下单**：仅提供活动/场次/票档读取、库存监控与可购提醒；票档接口依赖人工通过
  大麦安全验证（不绕过验证码），验证失败/过期时任务会停止并要求重新验证。真实验证成功链路
  需由用户手动完成，自动化只覆盖了接口、映射、超时/取消与离线 watch 流程。
- 大麦票档字段映射以本机探活详情与离线 fixture 为准；平台字段/接口变更可能导致加载失败，
  需更新 `app/providers/damai.py`。未实现大麦登录、自动下单、候补、支付或通知推送。
- 桌面启动为「快捷方式 + 独立浏览器应用窗口」，不是打包后的独立 `.exe`；运行依赖内置
  `runtime\python` 与系统 Edge/Chrome（Windows 10/11 通常自带），移动项目目录后需重新运行
  `setup.bat` 安装快捷方式。Windows 快捷方式功能仅 Windows 可用；macOS/Linux 仍可用 `python run.py`。
- 任务、演示库存与演示订单只在内存中；重启服务后清空任务与演示状态，Cookie 与访问密钥保留。
  暂无断点恢复、订单中心、支付自动化、通知推送（微信/邮件/Webhook）；桌面端不会在窗口关闭后
  继续保活监控（关闭窗口即停自己启动的服务，可购提醒只在页面打开时可见）。
- 同一个票档同一时间只允许一个 active 任务；不同票档可以并发（后端不做跨任务库存锁仓，
  真实场景以平台库存竞争为准）。
- 不解析短链（如 `b23.tv`），不跟随未知跳转；请粘贴最终详情页链接。
- 访问密码门 + 本机绑定是单人本地工具级防护，不是多用户/公网级认证系统；不要把服务暴露公网。
- 真实浏览器的 DOM 交互可能被平台判定为自动化行为；本项目不做任何隐藏自动化特征或绕过。

---

## 11. 常见问题

- **打不开 / 端口占用**：改 `.env` 的 `PORT`；确认 `python run.py` 窗口在运行；用
  `python scripts/check_env.py` 自检。
- **忘记访问密码**：看 `.env` 的 `ACCESS_PASSWORD`；删除/修改后重启。默认 `ticket-demo`。
- **浏览器下单失败**：先 `python scripts/check_env.py --browser`；按提示
  `playwright install chromium`，或设 `BROWSER_CHANNEL=msedge`；看后端日志与任务 `last_error`。
  无头模式失败时用 `BROWSER_HEADLESS=false` 看页面卡在哪里。
- **真实模式加载失败/返回 412/429**：平台限流或风控；稍后再试，不要高频刷新。出现
  `ORDER_ACTION_REQUIRED` 时**先到 Bilibili 订单中心核对是否已有订单**，不要立即重新开始监控。
- **扫码提示过期**：关掉弹窗重新点扫码；真实模式请确保手机与电脑网络可访问 Bilibili。
- **实名项目没有观演人**：先在 Bilibili 会员购添加观演人；退出后重新扫码/刷新登录态。
- **买了票后演示库存没恢复**：点「重置演示」；或重启服务。
- **想清空所有内容**：表单「清空」只清当前选择和联系人输入；任务区「清空记录」会先停止运行中
  的任务再清除；「重置演示」还会恢复库存。
- **大麦加载提示需要安全验证**：这是大麦票档接口的 x5/滑块验证。点击页面「大麦验证」，
  在弹出的可见浏览器窗口中**本人**完成验证并等票档出现；窗口会自动关闭并重载活动。
  验证超时（默认 180s）可调大 `DAMAI_VERIFY_TIMEOUT_SECONDS` 后重试；不要频繁刷新触发风控。
- **大麦监控中途变成「验证失效」**：点击失败卡片「重新验证」或页面「大麦验证」，完成后再开始监控。
  大麦只提醒不自动抢票，请看到提醒后尽快前往官方渠道购买；库存/规则以大麦为准。
- **大麦提示不支持自动下单/没有订单号**：这是设计边界，不是故障。大麦为「仅监控提醒」模式；
  订单号/已成交只会在演示与 Bilibili API 模式下出现。
- **桌面快捷方式打不开 / 双击没反应**：运行 `python desktop.py --check` 查看 Python、浏览器、端口与
  配置；查看 `data/logs/desktop.log`；确认快捷方式目标指向当前环境的 `pythonw.exe` 与项目根
  `desktop.py`，必要时重新运行安装脚本。详见 [docs/DESKTOP.md](docs/DESKTOP.md)。
- **桌面启动提示端口被占用**：启动器会自动顺延端口；若已有同 provider 服务则复用。想固定端口用
  `python desktop.py --port 8898`，或在 `.env` 修改 `PORT` 后重新安装/启动。

---

## 12. 合规使用声明

本项目用于**个人学习、本地自动化与自用购票辅助**。使用真实接入时请：

- 遵守 Bilibili 用户协议、会员购购票规则、大麦网用户协议与当地法律法规；仅用于本人/同行人的正常购票；
- **不得用于黄牛倒票、代拍、囤票、多账号批量抢购或任何绕过实名/限购/风控的行为**；
- 保持合理频率，不要对平台施压；因使用本工具导致的账号限制、订单问题或损失由使用者自负；
- 不自动支付；所有支付与验证码/安全验证均由本人在官方渠道完成；
- 大麦仅做活动/库存读取与可购提醒，不代登录、不代下单、不绕过平台安全验证；
- 不公开分享 Cookie、`.env`、`data/` 或访问密码。

本项目不包含、也不会添加验证码求解、风控绕过、代理池、多账号并发等能力。大麦「大麦验证」
只是把平台原生验证页面交给用户本人在可见浏览器中完成。

---

## 参考

- Bilibili 会员购公开接口的字段语义与 `prepare → createV2` 流程，参考了公开社区项目
  [abertnl/Bili-ticket-get](https://github.com/abertnl/Bili-ticket-get) 的 `app/bili/ticket.py` / `client.py`；
  本项目按自身契约重写了适配层与映射，并移除了 `ignoreRequestLimit`、风控凭据绕过等不安全做法，
  不包含任何验证码/风控绕过或批量账号逻辑。
- Bilibili 会员购网页与公开接口：`https://show.bilibili.com`、`https://passport.bilibili.com`；
  接口字段可能随平台更新而变化，请以实际响应为准。
