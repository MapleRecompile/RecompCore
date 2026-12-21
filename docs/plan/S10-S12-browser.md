# S10、S12、S11 功能复验（2026-12-20）

早期复验使用 Core `a5b861a`，后续版本见下文。本轮不采集性能基线。ReBF2 主构建保持原样，ReMaple 两份候选仅用于离线对照，未替换发布产物。后续 ReMaple 场景仅连接临时的本机合成测试服。

## S10 入口恢复

Core `4198238`、`3665713`、`b2eb753`、`7c5202c`。两个项目各选一个由本地映像锁、原指令和导出符号共同确认的 MOV/RET 入口。初始 Wasm 分发器缺少此入口，执行后从 Wasm 读取实际未命中地址，再按项目格式构造诊断。完整 ReMaple 日志可读取最后一次停止的 EIP、寄存器和映像内返回地址。两端均通过以下步骤。

- 重新翻译、编译和链接，核对加载字节的 SHA-256。Chrome 同一隔离页面首次编译和复用模块各实例化一次。模拟键鼠输入、数字结果、单像素及合成音频检查通过。
- 分别注入 C++ 编译错误、未定义导出、浏览器等待超时和错误期望像素。每次均保留原指针及原清单和 Wasm 哈希，并移除失败目录。
- 修复成功后重新观察，无新增入口，无重复编译。整个版本目录只在临时夹具内持久化。退出时清理。

ReBF2 `1372a92` 使用完整 `bf2fx.wasm`。两次独立启动均在三个 DLL 返回后达到首帧，800×600 RGBA 回读摘要一致。浏览器实际加载的 Wasm 摘要为 `c178df38c9c62fa36b29d74f5361fad02e6d3ef02957d96f3c5a276042f391d2`，图像摘要为 `09ed36378a98a3a3d5fa27efa671b7761bb07bdfc495e44fd4424f5c8a1a7981`。首帧未与原生参考图比较。

后续两端游戏版本均已用实际页面回放，详见下文双轮场景。夹具的复用不代表浏览器跨页面缓存验收。

## S12 图形

Core `45253fa`、`0a4bb71`，ReBF2 `25f143e`。Chrome WebGPU 使用三个设备代次，ReMaple RGB565 与 BGRA 交替切换、尺寸变化、三角形覆盖和独立回读缓冲通过。设备主动销毁后拒绝不完整图集，完整上传后可继续计算。ReBF2 实际 D9WG 构造器配合测试着色器，写掩码 15、1、15 的回读分别为红、品红、红。另用 ReBF2 的 WebGPU 主机显式触发两次重建，核对并发恢复、画布提交及旧缓存失效。关闭过程中迟到的设备会被销毁。

尚未覆盖运行中驱动故障、全部游戏材质和长期稳定性。没有执行预热调优、性能测量或压力测试。

## S11 兼容层

Core `9dabaf3`、`ae27927`、`d2cbcbd`、`11664a3`、`8b4218a`、`5a1f277`、`a5b861a`。ReBF2 `bf65766`、`3766186`，ReMaple `7d7a772`、`3a904be`、`c5346a5`、`6903c78`。

| 场景 | 可复核结果 |
|---|---|
| ReBF2 固定时钟启动至 CreateDevice | 128 个调用键，7,883,625 次调用。逐调用核对其中 99 个接口的 86,766 次返回。返回值、ESP、寄存器、线程 ID、LastError 和所选输出缓冲区摘要相同。成功动态查找 4 次。 |
| ReMaple Chrome 离线启动 | 17 个 WZ，进入 WinMain，按预期出现离线连接错误，退出码 0。136 个调用键，36,315 次调用。570 次动态查找，271 个不同成功目标和 4 个不同缺失目标。FlsAlloc、FlsFree、FlsGetValue、FlsSetValue 各缺失 3 次。 |
| ReMaple 普通及并发 TLS | Wasm 单元分别覆盖已分配槽、无效槽、跨线程读取和 LastError。保留原有 64 槽布局。安装 Core 的新建 Wasm 构建默认开启，旧缓存和显式关闭配置保留原路径。 |

ReMaple 在既有构建对象上隔离重链。两端使用相同的带诊断启动对象，旧内核产物为 `055d163b119067272011e7bcb1fd14f8bfb2f71f70e7ada93ddf603616aa7fbf`，新内核产物为 `c999f8c4d05fa4f1664b45068be8bda9d2e04f908b2e4130cd2d6e298e3ba04a`。**严格对照未通过**。第一轮指令数为 12,076,697 和 12,076,670。复验旧、新、旧分别为 12,076,649、12,076,647、12,076,647，均为零回退。复验三次各 API 次数及动态查找结果多重集相同。相同旧产物也有波动，尚不能确定原因。保留严格比较失败和默认旧内核。

[覆盖矩阵](api-coverage.csv) 中 static 为不同静态键数。resolved 和 absent 统计不同查找目标，不当作实调。project_bindings 为 ReMaple 项目注册或别名候选。abi_conflicts 只覆盖已解析的签名。名称匹配、占位实现和成功解析不等于行为验证。早期 44 行具有显式参数槽宽度，后续增加 MinGW 交叉核对。尚未完成 L1/L2 全量签名、逐调用对照、异常展开、页面保护、CRT、User32、GDI、网络及音频的双端统一。

## 复现与回退

从 Core 目录执行。浏览器对照需要已有构建和项目锁定的本地资源。失败注入会打印预期的编译与链接错误。Maple 对照若指令数有变化则以非零退出，保留诊断结论。

```sh
B=../Battlefield2_Recompile
M=../MapleStory_v083_Recompile
export PYTHONPATH="$B/tools/vendor" PYTHONDONTWRITEBYTECODE=1
python3 tests/recover_wasm.py --failures "$B" "$M"
python3 tests/gpu_browser.py "$B" "$M"
python3 "$B/tests/core_browser.py"
python3 tests/maple_kernel.py "$M"
python3 tests/maple_kernel.py "$M" --browser
```

以下脚本仅复算早期启动子集。完整矩阵用文末的 api_ledger.py 重新生成。复算子集使用[已采集的离线计数](../baselines/maple-offline-api.json)。可设置 MAPLE_EVENTS 保存本地对照的原始计数，聚合文件以完整日志行为键、重复次数为值。

```sh
(
  set -e
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  python3 tools/compare_boot.py "$B" bf65766 "$tmp/boot.json" --audit
  python3 tools/scene_calls.py "$tmp/boot.json" docs/baselines/maple-offline-api.json > "$tmp/events"
  python3 tools/api_matrix.py "$B" "$M" "$tmp/events" > "$tmp/api"
  python3 tools/api_summary.py < "$tmp/api" | diff - docs/plan/api-coverage.csv
)
```

临时编译、页面、截图和 Chrome 配置随测试退出释放。回退时按相反顺序仅撤销上文两个消费项目的对应提交，保留其他会话的独立提交。恢复之前的 Core 锁 `317865c` 后用 tools/install.py 分别安装。已配置过 TLS 试验的构建目录需重新配置为 OFF。

### 异常采集及设备恢复复验

S10.1 使用 Core `2f0b5ea`、ReBF2 `dd76a6b` 和 ReMaple `e57be4e`。
两端的 wasm_candidate.py 支持 `--scenario`、`--step`、`--seed` 和隔离的
`--diagnostics`。通过 `tests/candidate_evidence.py`、`tests/test_diagnostics.py`
及 `tests/maple_kernel.py` 的编译检查。ReMaple 仅使用最后一次停止记录，旧版日志可能缺少线程信息。
ReBF2 探针记录已读入模块的 SHA-256。尚未验证每类跳转来源。

S12 使用 Core `04f892d`、`32367f8`，ReBF2 `303e3a7` 和 ReMaple `095190c`。
运行 `python3 tests/gpu_browser.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile`。
ReBF2 在三个设备逐次创建 D3D9 目标、清屏、呈现、逐像素读回。显式销毁后同时请求两次宿主恢复，验证每次只重建一次。
ReMaple 验证 16/32 位切换、尺寸、计算、空图集拒绝、计算初始化失败和重建时关闭。
另通过 ReBF2 的 `tests/pipeline_cache.mjs`、`tests/gpu_draw_state.mjs` 和 `tests/core_browser.py`。
未模拟驱动异常或完整实战中客户程序自行恢复纹理。回退时先撤销对应消费端提交，再按还原的版本运行 Core 安装程序。

### S11.1 逐项覆盖范围

[逐项 API 证据](api-ledger.csv) 和 [按 DLL 汇总](api-coverage.csv) 可用
`PYTHONPATH=../Battlefield2_Recompile/tools/vendor python3 -B tools/api_ledger.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile`
从本地导入表、两个启动摘要、Oman 双轮回放及 ReMaple 四转和音频回放摘要重新生成。ReBF2 启动摘要来自 `tools/compare_boot.py` 对照 `bf65766`
的 `--audit` 报告，仅保留 calls、resolutions、audited、wasm 字段。ReMaple 包括已归档的离线 Chrome 启动报告及两条游戏路线。

| 项目 | 去重后全部键 | 静态 | 完整实现已验证 | 部分验证 | 缺失 | 未验证 |
|---|---:|---:|---:|---:|---:|---:|
| ReBF2 | 1224 | 1066 | 0 | 470 | 0 | 754 |
| ReMaple | 774 | 549 | 0 | 357 | 23 | 394 |

分母按项目、大小写归一的 DLL、区分大小写的名称或序号合并。包括运行时接口及查询失败的可选项。
ReBF2 部分验证包括启动对照、链接后的独立导入检查、内核、CRT、OpenAL、窗口、Winsock、zlib 和系统接口分发测试及带返回值断言的设备测试。ReMaple 部分验证只指独立接口夹具，细节见 isolated_scope 列。缺失包括默认配置下的空实现和仅查询失败的 4 个 XP FLS 接口。
OpenProcess 可查到地址，固定版本 kit 中的处理器为空。别名、分支命中、调用次数、固定成功返回及单独列出测试路径均不能证明行为正确。
空白 ABI 字段没有可用证据。两端回放按整轮汇总，未按步骤分摊调用。ReMaple 登录、移动、背包、切图、四转技能及音频均包含在回放中，未单独采集每个步骤的调用。
按当前分母，S11.2 及后续应优先核对已观测接口，再审查剩余静态声明。尚未穷举其他场景及异常分支，暂不能可靠估算完整 L2 工期。

### S10.2 候选版本切换

Core `9558f93`，ReBF2 `4c4ae32`，ReMaple `4b3e555`。原命令仍只生成候选。
仅在提供 `--link --browser-runner <项目适配器.py> --release-root <隔离发布目录>` 时尝试安装。
`--out` 指定一个未使用路径，用其父目录暂存本次工作，须与发布目录同卷。
项目适配器从 stdin 接收含 stage、scene、seed、build 的 JSON，按各端输入协议运行实际页面，
将其结果数组作为唯一 stdout。项目适配器属于受信任的测试代码，结果字段无法独立证明浏览器运行。
先跑原失败场景，再按各端工具中的场景清单运行。拒绝未到达失败步骤、缺少冷或热启动、哈希变化、夹具和重复入口。
验证后将 verified.json 及产物一起切换到隔离路径 current，保留前版。未切换任何现有游戏构建。
`tests/test_candidate.py` 覆盖发布事务。两端 `tests/recover_wasm.py --failures` 通过，
完整新候选仍需在重链之后验证。回退时取消发布参数，继续使用原构建。

### S11.3–6 功能复验

- Core `8d1c8ad`，ReBF2 `645e9a2`，ReMaple `f36dd7e`。
  `node tests/wait.mjs` 比较事件、遗弃互斥量和信号量的 16 组 JS/Wasm 选择结果及消耗状态。
  ReBF2 的 `node tests/threads.mjs` 验证阻塞、唤醒、超时及线程错误码。
  `python3 tests/maple_kernel.py ../MapleStory_v083_Recompile --wait` 在隔离目录编译等待与 TLS 变体。
  ReMaple 的 V083_CORE_WAIT 和 V083_CORE_TLS 均默认关闭。没有将编译通过记作调度器行为回归通过。
- Core `3c27f9a`，ReBF2 `932e5f6`。同步读写、短读、EOF、输出指针、只读和零长度测试通过。
  `tools/compare_boot.py --audit` 对照 `bf65766` 的 225 次调用逐项一致，启动摘要与归档一致。
  异步重叠 I/O 未实现。ReBF2 可用 `options.coreFileIO=false` 恢复原路径。
- `python3 -B tools/maple_contracts.py ../MapleStory_v083_Recompile --report docs/baselines/maple-contracts.json`
  在私有临时目录串行提取并运行 ReMaple 13 组 Native 和 Wasm 测试，均通过。用 `--verify` 代替 `--report`
  可检查测试源码和提取函数的摘要，未对所有间接头文件和外部工具作版本封存。
  249 个候选键有局部语义证据，其中 134 个在离线启动有调用记录。测试的候选实现可能与运行时最终选择不同。
  throw 仅验证异常入口和选择分派，不覆盖真实跨帧展开。网络为脚本传输，声音为离线混音，图形、线程和宿主状态使用隔离夹具。
- 该轮安装锁为 ReBF2 Core `3c27f9a` 与 ReMaple Core `8d1c8ad`。
  可分别回退消费端提交并执行 `python3 -B tools/install.py <项目目录>`。后续清单工具无需改动消费端。

### 后续提交与复验

两个消费端的开发锁均更新至 Core `aa19e59`。未改动主构建、客体文件或已验证入口清单。

| 项目 | 版本 | 复验与边界 |
|---|---|---|
| S10.1、S10.3 | ReBF2 `871f597`，ReMaple `fc219f6`，Core `e321cd7` | ReBF2 `--entry-diagnostics --reload` 在私有 Chrome 首次启动和刷新后核对 Worker 加载字节和 800×600 首帧，均与归档一致。刷新不证明每种缓存都命中。ReMaple 在启动页面加 `?entryDiagnostics`，同一份 Wasm 字节用于哈希和编译。普通构建进入 WinMain 和预期离线连接错误，fallback 为 0。此轮没有跟踪计数，不替换此前 S11 归档。 |
| S10.2 | Core `aa19e59`，ReBF2 `61fb24a`，ReMaple `8fa6b08` | 缺失的直接后继会阻止提交。验证间接调用返回点、分发地址与符号一致、拒绝重复和乱序。ReMaple 23 个音频入口在临时目录恢复，未执行完整游戏重链。 |
| S12.1、2、4 | Core `cbaa565`、`139fcf5`，ReBF2 `988d9a7`、`bd59572` | 实际 WebGPU 像素顺序为红、品红、绿、红。相同逻辑名称、不同片元模块使用不同管线。验证跨设备模块拒绝、连续关闭、同一画布再次初始化，以及旧实例不能更改画布尺寸。Core 的缓存与消费端的程序变体测试通过。未执行性能验收。 |
| S11.1、2、5 | Core `6f768a9`、`de73c83`、`75a36f8` | 128 个 ReBF2 启动调用键中 121 个有固定栈参数数，ReMaple 为 134/136。cdecl 的参数由调用者清理，可变参数和未核实的约定不推断固定宽度。直接返回检查 93 个键、86,667 次，另核对 8 次 CRT 初始化和 2 次 LoadLibraryA 的回调返回栈、线程及返回地址。检查仅在临时 JS 副本运行。 |

S11 调用栈归档取 `tools/compare_boot.py --audit` 的 wasm、checked、deferred、resumed 字段。
栈检查仅覆盖经过 JS 入口且声明已确认的返回。它不证明返回值正确，也不涵盖全部 Wasm 快速路径。
ReMaple 的 249 个局部验证项中含受限处理器的负向测试，完整 L2 验收仍待后续游戏场景。
回退诊断时省略诊断参数，回退代码时按表中对应提交逆序恢复，再用消费端还原的 rev 安装 Core。

### S10.3 双轮游戏场景

ReBF2 `47b22b1` 提供 `tools/core_scene.py` 作为 `--browser-runner`。两个项目的项目级脚本使用实际页面的输入、帧及退出协议，返回 Core 的场景数组，不要求页面另外调用 `web/scenarios.mjs`。
在 ReBF2 下运行 `python3 -B tests/core_browser.py return-menu`，首次启动和同源刷新各完成 11 步。
两个 Worker 的 Wasm SHA-256 均为 `c178df38c9c62fa36b29d74f5361fad02e6d3ef02957d96f3c5a276042f391d2`。
两次选图、加载、返回菜单的 RGBA 摘要前缀分别为 `1189e032d0e4`、`240adbaaac11`、`b6c4a0871d0c`。
检查部署面板的固定像素、移动键的按下和释放、战斗画面变化、离线混音非零、地图 DLL 按序加载与卸载。
战斗画面会随模拟时序变化，未从画面差异推断玩家世界坐标。随机种子只设置 CRT 初值。
测试页曾因内联播放函数遗漏 PCM 依赖而静音，改成导入完整模块后两轮通过。
`tests/test_core_scene.py` 验证异常报告拒绝路径。回退时撤销该提交并取消候选发布参数。

### S11.3、S11.4 关闭对象

Core `2ebbb76`，ReBF2 `22de700`。文件、CRT 流、枚举、线程、进程及同步对象按 API 检查类型。
错误类型和重复关闭不执行写回、不删除原对象。非法 FindNext 句柄与合法枚举耗尽分开处理。
`node tests/win32.mjs`、ReBF2 的 files、installation、threads、guest_heap 均通过。
临时目录内 `tools/compare_boot.py --audit` 对照 bf65766，包括 71 次 CloseHandle 在内的 225 次调用相同，
启动和返回栈数据与 bf-startup-api.json、bf-stack.json 逐项一致。未将启动结果外推到所有游戏路径。

### S12.2–4 资源恢复与持久化

- ReBF2 `0d2f370` 扩展独立采样器、材质布局、正反模板、读写掩码和分离混合测试。
  `node tests/pipeline_cache.mjs` 通过。动态纹理替换沿用兼容的采样器与布局。
- Core `935b91c`，ReBF2 `5d83683`，ReMaple `5be7b29`。持久化提示使用独立缓存协议和着色器版本、
  格式和设备特性。任一行重复或损坏时放弃整份提示。仅核对功能，未调整或测量预热性能。
- ReMaple 保留当前图集已确认的连续内容，设备更换后先恢复前缀，再应用新数据。跳过未上传区域时拒绝绘制。
  每个 presenter 在 CPU 侧最多保留 64 MiB 图集，关闭时释放引用。Core `bd89fa0` 的 Chrome 夹具
  在两次绘制间覆盖原客户上传数据并销毁设备，拒绝有空洞的增量，随后用零新增字节恢复绘制，
  校验全部 800×600 像素以及客户帧未被覆盖。原有双端三代设备、16/32 位、尺寸变化和关闭测试同时通过。
  两端开发锁均为 `935b91c`。回退时逆序撤销上述消费端提交并重新安装还原后的 rev。

### S11.2 头文件签名复核

`python3 -B tools/win32_signatures.py /opt/homebrew/opt/mingw-w64/toolchain-i686/i686-w64-mingw32/include --verify`
使用 Apple Clang 21 的 i686 Windows GNU 目标，读取本机 MinGW 头文件并比较声明、按 4 字节对齐的参数宽度与 stdcall 修饰名。
扩展 WinINet、输入法、音频、DirectX、网络等头文件后，保留 652 个名称及 DLL 组合，应用于 846 行。输入取自项目导入清单，头文件只证明声明，不证明 DLL 导出或具体绑定。
`argument_bits` 表示各参数在栈上的占位，例如 PtInRect 的 POINT 按值占 64 位。没有将 C 可变参数推断为固定长度。
接着运行 `python3 -B tools/api_ledger.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile` 更新表格。
新声明不会提高测试覆盖等级。

唯一冲突为 ReMaple 的 mixerOpen。固定套件注册 6 槽，MinGW 声明和 ReBF2 为 5 槽。
ReMaple `ab974c9` 在媒体初始化中登记 5 槽适配器，无设备时返回 MMSYSERR_NODRIVER，保持输出参数不变。
Native 和 Wasm 的隔离 sound 测试通过。未重链主游戏或取得该接口的实际调用，所以矩阵仍显示底层 6 槽冲突和 5 槽声明。
撤销项目提交可恢复原来的未审核调用拦截。固定版本的第三方代码未修改。

### S10.1–3 ReMaple 本地场景与候选约束

ReMaple `fe890b8`、`031c32f`，ReBF2 `6287488`。两个项目安装锁均为 Core `57b1d89`。
ReMaple 的适配器为 `tools/s6/core_scene.py`，使用固定合成角色和种子 0，拒绝其他种子。
在项目目录运行 `python3 -B tests/core_browser.py audio` 和 `python3 -B tests/core_browser.py fourth-job`。
每个命令使用独立临时数据库、本机动态端口和临时 Chrome 配置，首次和刷新共用同源缓存。
每轮校验进程正常退出、登录控件、频道连接、非空 RGB565 画面以及 Worker 实际加载的 Wasm。
本次四轮 SHA-256 均为 `1e2e18921f5de09e21e94bbc6f23b14c746244457ea40498da0bb9ecabe24426`，
两条路线均首次导入 17 个资源、刷新时命中 17 个资源。

- audio 包含背包打开及关闭，要求超过或等于 10,000 个原像素恢复，服务器记录西向、东向传送。
  两轮各五次场地混音均非零。登录阶段不采样。复用去除击退干扰的合成地图，每轮恢复同一出生点。
- fourth-job 包含明珠港 104000000 的双向移动，按服务器包核对方向、姿态和横坐标变化。
  临时角色职业为 112，按 D 后服务器确认 1121000 等级 1 施放成功。仅验证这一项四转技能。
- 两端发布时均要求原异常包含 Worker 哈希。无哈希旧日志只可用于离线诊断。
  `tests/candidate_evidence.py` 复测已知目标、终止性错误与无哈希发布拒绝。
  `tests/core_diagnostic.mjs` 验证 S3_STOP、构建及有限上下文一次上传，连续记录不串行混用。
  Core 的超时夹具验证先退出并清理适配器再返回失败。未切换主游戏，未将已安装游戏回放计作完整新候选重链。
  回退时取消发布参数，逆序还原上述消费端提交并按各自 rev 重新安装。

### S10.2、S12.2 补充检查

- Core `376314c`、ReBF2 `89b547b`、ReMaple `f5c9d3c`。保留引擎模块校验，额外解析函数类型、表、内存、全局量及异常标签。
  本地模块分别读出 13/25 和 59/47 个导入/导出。ReMaple 仅允许固定长度的间接函数表扩容，类型必须相同。
  `tests/test_wasm_abi.py` 验证同名异签名、类型索引重排、共享内存、全局量可变性、表缩小和截断。
  解析器限定当前 wasm32 链接器使用的标量、引用与常量初始化格式。未覆盖 GC 递归类型。
- Core `37683e1` 的 Chrome 测试在三代真实设备上改变同一计算着色器的编译常量，读回 1、2、1。
  第二条管线使用第一条管线的自动布局绑定组时，预期的验证错误被独立作用域捕获，后续正确绑定继续绘制。

### S11.4–5 时间、文件和异常

- Core `e411ed4`、`d41b2b2`，ReBF2 `1f0a373`、`b838676`。运行 `node tests/time.mjs`、
  `node tests/win32.mjs`。客体 SYSTEMTIME、FILETIME、显式时区偏移、相对夏令时规则及跨年切换通过，
  未覆盖历史时区数据库。A/W 文件属性查询按虚拟挂载写入，未知时间写零。支持目录、64 位大小、失败时保留输出。
  原有系统时钟和文件路径可分别用 coreTime=false、coreFileIO=false 复查。时间变更后复跑固定时钟调用对照与选图，均通过。
- Core `02cf281`，运行 `python3 -B tests/unwind.py`。在临时目录提取固定版 VC8 展开实现，
  Native 和 Wasm 均通过按值和按引用两种双层注册帧测试。检查搜索、三个清理动作、捕获、析构、非易失寄存器、
  客体栈、FS 链和实际 setjmp/longjmp 落点。调度器与客体回调是测试替身，不证明游戏内跨线程展开或混合 SEH 可用。

### S10.3、S11.1 和 S11.6 单人场景调用

在 Core 目录运行 `python3 -B tools/game_calls.py ../Battlefield2_Recompile <未使用的输出文件>`。
使用 ReBF2 的现有英文离线安装与 bf2fx.wasm。回放逻辑见 ReBF2 `b9ea604`。
[双轮摘要](../baselines/bf-oman-api.json) 仅保存各轮调用计数、场景名、实际模块与画面摘要。
使用与启动对照相同的 Wasm。未提交截图、账号、游戏数据或原始报告。

- 冷启动和重载各完成 11 步。选图和加入画面摘要分别以 `1189e032d0e4` 和 `240adbaaac11` 开头。
  暂停菜单与主菜单会共享像素特征。等待暂停画面再点击退出，必须同时看到菜单且 aidll.dll 已卸载。
  两轮返回摘要均以 `5f8931f44c54` 开头。移动场景逐帧摘要可能变化，不要求不同运行完全相同。
- 两轮各记录 434 个不同接口，包括 COM 方法。与启动的 128 个接口相比多观察到 306 个。
  其中一部分已有静态导入记录。调用次数包含每轮启动，不能视为独立阶段的增量。
  早先缺少卸载事件的尝试已拒绝。实际调用不证明栈、错误码、内存及线程语义均正确。
- 两轮使用文件定位修改之前的宿主。后续 Core `b80a69e`、ReBF2 `dfbe8a8` 检查 SetFilePointer
  高位输入输出地址。越界返回 998 且不移动文件指针，合法的低位全一时清除错误码。
  `node tests/win32.mjs` 覆盖跨 4 GiB、负偏移和无效缓冲区。可用 coreFileIO=false 回退。
  文件定位改动后复跑 `compare_boot.py --audit`，225 次逐调用对照（含 2 次定位）、86,667 次直接返回检查和 10 次回调恢复与启动归档一致。
- 独立复跑同样的双轮脚本，确认 Chrome 的后台进程不再占用场景日志管道，采集器正常退出。
  两次测试均在定位改动前复制宿主脚本。复跑合计 864 条按轮区分的接口记录，归档为 868 条。
  返回菜单的画面摘要也会变化。复跑未覆盖归档，矩阵仅使用归档数据，不把动态调用集合视为固定值。

### S10 真实分发器与增量重链

- Core `3d581f4`、`d927a32`，ReBF2 `349b010`，ReMaple `2a8f674`。只保存未实现接口的标识。
  错误、调度和预算停止可记录但不进入修复。ReBF2 依据 12 个映像确定目标及跨模块调用方，最多记录 16 个返回地址。
  两项目的 `tests/candidate_chain.py` 均使用私有目录。ReBF2 先加 4 个入口，再次请求同一入口无输出，之后再加 2 个。
  ReMaple 先恢复 1 个音频入口，再恢复 22 个。验证继承集合和源清单，未重链 ReMaple 整个游戏。
- 在 ReBF2 运行 `python3 -B tests/entry_relink.py --browser`。本轮提供了临时对象缓存，使用原锁 `b80a69e`。
  首次恢复夹具后完整链接，三个 Wasm 与原构建逐字节一致。随后在 Node 人工从第二条指令 00401081 进入真实分发器，
  触发 guest fault 6。加入 00401081、83、86、89 后保留 297 个对象，只新增两个缓存条目，重新链接。
  新模块 SHA-256 为 `5c64c04829efdd4f2d344786a6fcd36e1a89cc7324d6bb130229d20e2be7c6e9`。
  导入导出及签名核对通过，连续两次运行到返回哨兵，九个寄存器与从 00401080 进入的参考路径一致。
- Chrome 冷启动和重载均核对实际加载哈希、首帧及阿曼湾 11 步。检查声音、移动、卸载地图并返回主菜单。
  此场景使用修改音频参数读取前的宿主。未观察到自然触发该入口的游戏路径，未切换发布指针。
  临时构建、对象和报告已清理。更新 ReBF2 锁到 `cad0569` 后复验诊断、后继和连续修复，未使用新锁重复完整链接。

### S11 声明、调用约定和实测边界

- Core `9d24630`、`b703cf0`、`cad0569`。新增 129 个 COM 虚表方法及 219 个固定参数 CRT 声明。
  共 1,000 个声明匹配 1,231 行。COM 同时核对接收者、槽号和实际注册的栈字数。CRT 使用 32 位 time_t，
  检查 cdecl 类型与实参占位。另标注 ReBF2 分发器使用的 ECX 接收者、x87 操作数及按值传递的字符串。
  当时归档中有调用记录的 ReBF2 434 行和 ReMaple 136 行均有约定，7 行栈字数未定。分发器标注不能证明原 DLL 的行为。
- ReBF2 `1c5934e` 按声明读取 OpenAL 和 zlib 参数。运行 `node tests/audio.mjs` 和 `node tests/codec.mjs`，
  参数读取超过测试调用提供的范围时直接失败。矩阵生成时交叉核对全部 38 个音频入口。
  固定时钟启动复验单独校验新探针哈希及调用栈，并与 `bf65766` 对照其余数据。
  13 个接口共 225 次逐调用结果，86,667 次直接返回及 10 次回调恢复均与归档相符。
  仍未完成两个项目 L1/L2 全量语义验收。回退可分别撤销音频改动和入口改动，按恢复后的锁重新安装 Core。

### S12 运行中失效与恢复

- Core `6cac373`、`174cde0`、`1c58b68`，ReMaple `969b03b`，ReBF2 `7adec35`、`c63e052`。
  运行 `python3 -B tests/gpu_browser.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile`。
  在 Chrome 真实 WebGPU 队列提交及映射期间注入设备销毁。ReMaple 最多重试一次，逐像素核对图集、混合及回读。
  连续两次失败后可发起新绘制。ReBF2 旧查询和挂起读回只失败一次，新设备读回成功。
- 三代设备、两次渲染 Worker 恢复和两次 D3D9 Reset 通过。测试经 JS COM 适配层调用，未验证游戏 x86 主动重置。
  只从仍存活的客户资源恢复，渲染目标需要重绘。没有物理驱动拔插、长时间稳定性或性能结论。
  可逆序撤销对应消费端提交恢复旧路径。

### S10.2–3 ReMaple 完整重链和线程路径

ReMaple `4cc180e`、`1ab9bd0`、`d700e99`，Core `0039b29`、`6691f73`。
在 ReMaple 运行 `python3 -B tests/entry_relink.py --browser`。仅在隔离副本删除并恢复 23 个音频入口。
重新配置临时 CMake 目录，核对编译命令、生成源码及 Ninja 依赖。共享目录的 Ninja 预演只显示检查 glob 时，
用另一个清单文件名展开实际待编译对象。本次发现 5 个过期对象，在私有目录重编，复用 1,009 个对象。
检查导入导出及类型、完整分发表和共享游戏文件摘要。未改共享目标或发布指针。

| 配置 | Wasm SHA-256 | 冷启动和重载结果 |
|---|---|---|
| 默认 | `eaa194f6436ce44f3440315680577f42665d76517e834188fc80b5155977cf23` | 音频路线 12 步通过。四转测试读取到尚未写完的移动记录，中止。 |
| 默认，修正读取后加 `--scene fourth-job` | `a0deb2a5d2af91f64ba6bd3d6c1d7eae84de354a0c61312d29a2148ac3f09c7b` | 四转路线 10 步通过。两次默认重链产物的哈希不同，分别记录。 |
| `--core-kernel` | `127e5d18bbeeebcd8410f1c79cf0432c384b66fe7089dd13c889f3c5ce61a0e1` | 同一模块音频及四转全部 22 步通过。 |

线程路径使用 `RECOMP_CORE_ROOT="$PWD/../RecompCore" RECOMP_KIT_ROOT="$PWD/tools/vendor/recomp-kit" python3 -B tests/entry_relink.py --browser --core-kernel`。
显式选择消费端套件以解析相邻的 Ghidra zlib。只在临时目录开启 V083_CORE_TLS 及 V083_CORE_WAIT。
`node tests/wait.mjs` 及 `python3 -B tests/maple_kernel.py ../MapleStory_v083_Recompile --wait` 通过。
重复句柄和超出 64 项的等待数组在消耗信号前被拒绝。场景测试覆盖登录、频道连接、明珠港双向移动、
技能 1121000、背包关闭后恢复、双向换图、音频、退出及 WZ 首次导入和刷新命中。未模拟全部线程交错。
`tests/test_movement_log.py` 按字节写入，确认只消费完整记录，错误行仍会被拒绝。
保留原有默认构建选项。音频夹具不接受发布参数，也不作为自然发生的故障日志。

### S11.2–6 设备注册、文件和 VARIANT

- Core `3c4b46a` 按固定版套件的非空注册优先级处理 DirectInput8 和 waveOut，同名空占位保留重复标记。
  6 个播放接口及 DirectInput8Create 从缺失调整为部分验证。后者复用已核验的 factory 夹具。
  运行 `python3 -B tools/maple_contracts.py ../MapleStory_v083_Recompile --suite waveout`。
  在 Native 和 Wasm 下用受控播放时钟验证 PCM8 单声道队列、回收、重置、重复关闭和错误码，不含物理设备或录音。
- Core `a4b6495` 和 ReBF2 `77ac803` 实现 SetEndOfFile。Core 的 `node tests/win32.mjs` 与消费端
  `node tests/files.mjs` 覆盖写权限、偏移、共享内容、截短后扩展、只读资源和失败不修改。只支持挂载层可写文件。
- Core `6a299a7`、ReBF2 `e2c688b`。运行 `python3 -B tests/variant_parity.py ../MapleStory_v083_Recompile`。
  60 组直接及间接复制在 ReMaple Native、Wasm 和 Core JS 比较 HRESULT、源和目标字节、分配数量、字符串内容及清理。
  前两者额外校验 ESP、返回地址和非易失寄存器。修复 JS 接受无有效堆分配的 BSTR。
  JS 单测另行验证接口引用和失败清理。未覆盖 SAFEARRAY、所有类型转换或真实 COM 回调。
  复跑 ReBF2 启动，13 个接口的 225 次对照、86,667 次直接返回及 10 次回调恢复继续匹配归档。
  回退时逆序撤销上述消费端提交并恢复对应公共模块。

### S12.1、S12.4 未返回的管线创建

Core `6691f73`、ReBF2 `9af2ae3`、ReMaple `f2da41f`。
清空、删除、同步替换或设备丢失后，旧请求立即结束，延迟成功或失败均不能改写新条目。
D3D9 可选预热被替换时正常结束。运行 `node tests/pipelines.mjs`、`node tests/variants.mjs`、
ReBF2 的 `node tests/pipeline_cache.mjs` 以及双项目 `tests/gpu_browser.py`。
Chrome 延迟交付真实计算管线，两次销毁设备后均先验证等待者退出及缓存清空，再释放旧结果。
三代设备、两次 Worker 恢复、两次客户 Reset、图集及 RGB565/BGRA 读回通过。
未测性能和长期资源增长。公共模块和两端嵌入副本需要一同回退。

### S11.1–2 ReMaple 游戏回放与虚表

ReMaple 本地提交 `1492484` 在隔离的 Worker 副本中采集，退出时发送有上限的整轮记录。
使用上文启用 Core TLS 和等待路径的同一重链产物，设置 BUILD 为其目录、OUT 为新的空目录，运行

```sh
for scene in fourth-job audio; do
    python3 -B tools/maple_calls.py ../MapleStory_v083_Recompile "$BUILD" "$scene" "$OUT/maple-$scene-api.json"
done
```

归档位于 `docs/baselines/maple-{fourth-job,audio}-api.json`。四转路线每轮五个画面检查点，音频路线每轮六个。
冷启动及重载各有 338 个调用键。校验每轮调用总数、解析记录、画面状态和跨路线 Wasm 哈希。
合并离线记录后，最初有 246 个已调用接口关联了局部行为证据。其余 94 个的核对见下文。
两项目共 774 个已调用接口均有调用约定，其中 7 个栈字数未确定。两个内部线程入口按实际注册取值，
`_ftol` 按别名目标的 x87 寄存器约定记录。未观测到 mixerOpen 调用，底层冲突保留。

MinGW i686 现有 1,063 个声明。Direct3D 8 与 9 分开编译。
`tools/maple_com.py` 对照两端一致的 kit 源文件，检查 60 个 Direct3D 8、DirectInput 和 DirectSound 方法的接收者、槽位及栈字数。
该核对仅覆盖静态注册表，未证明每个处理器的返回值、错误或线程行为。重放不切换正式版本。

### S10.2–3 已验证版本的回退和恢复

ReBF2 `8168874` 在 battle 和 return-menu 最后一个检查点附上整轮音频断言。
新发布的 verified.json 保存每个场景按冷启动、重载顺序排列的状态、画面 SHA-256 和音频标记。
两轮状态顺序必须一致。ReMaple 的 audio 每轮至少两次有声。原始画面、录音和日志不进入清单。

以下命令只用于由 promote 管理的隔离目录。ORIGINAL 为固定的原始 Wasm 路径，WASM 为包内相对路径
`web/bf2fx.wasm` 或 `v083-startup.wasm`。ACTIVE 和 PREVIOUS 为切换前、后各自的完整 Wasm SHA-256。

```sh
python3 -B -m recompcore.candidate "$ROOT" "$ORIGINAL" "$WASM" --expected "$ACTIVE" --rollback
python3 -B -m recompcore.candidate "$ROOT" "$ORIGINAL" "$WASM" --expected "$PREVIOUS" --restore "$ACTIVE"
```

每次只移动一代。与发布共用目录锁，校验原始构建、当前哈希、父版本及继承入口。保留已验证目录。
原先没有 current 链接时，退回原版会移除该链接。旧清单缺少前版证据时不能用新命令切换。
`python3 -B -m unittest discover -s tests -p test_candidate.py` 使用临时文件和模拟回放测试两种目录结构、
两次连续回退与恢复、过期请求、证据不全、伴随文件变化、竞争和替换失败。未安装或回退运行中的游戏。

### S11.2、S11.5–6 核对生成后的设备表及宏注册

ReMaple 340 个有调用记录的接口均已关联至少一项隔离检查。另有 15 个未观测到调用的接口有局部证据。
仍有 23 个缺失及 396 个未验证项。未做逐调用全状态比较，固定返回值和模拟设备只能说明夹具中的分支。

- 核对 build/wasm/generated 的 s4_d3d8.cpp、s4_dsound.cpp 和固定套件虚表。
  DirectSound 缓冲区 QueryInterface 使用项目的 buffer_query_interface。
  AddDirtyRect 关联 graphics 中的 D8 转 D9 转发检查，排除旧套件直接返回失败的对照分支。
- 用消费端 boundaries.py 展开宏，核对唯一候选、别名目标、源文件和调用约定。拒绝把多义匹配算成已验证。
- 新增 intro 夹具，提取 load_intro 和 s6_join_intro_wz，模拟资源读取、等待与关闭。
  覆盖退出中断、不等待自身、一次超时后恢复、只关闭一次、寄存器与 LastError 恢复。
- 在 Core 下运行 `python3 -B tools/maple_contracts.py ../MapleStory_v083_Recompile --report docs/baselines/maple-contracts.json`。
  15 组 Native 及 Wasm 测试通过。清单重建时通过两种预处理器复查项目依赖，包括引用的头文件、实现片段和混音器，
  另行校验提取的实现及测试本身。需保留 ReMaple 本地构建生成的源码。上述结果不表示 L1/L2 已通过。

### S12.2–4 翻译缓存和设备切换

ReBF2 `b8a6b0f`。清空着色器时取消旧读取等待，按顺序提交持久化写入，清除关联管线、布局、绑定组和变体提示。
创建中的着色器如果仍属于当前客户，会使用原始指令重新翻译。设备退出时终止旧编译 Worker，忽略其迟到的结果和错误。
模块 Worker 没有 currentScript 时使用显式翻译版本。旧版本、重复键、损坏的映射或缺失反射字段会使整份快照失效。
回退时撤销该提交，旧翻译器会根据版本选择重新生成。

在 ReBF2 逐项运行 `node tests/shader_retirement.mjs`、`pipeline_cache.mjs`、`device_lifecycle.mjs`、
`device_reset.mjs` 及 `gpu_draw_state.mjs`。存储和着色器 Worker 的延迟、失败及取消使用可控替身。
再次运行双项目 Chrome WebGPU 夹具，三代设备、两次渲染 Worker 恢复、两次客户 Reset、两次重建、
RGB565/BGRA 和计算绘制通过。尚未验证所有游戏材质和物理驱动故障，未执行性能或长时间压力测试。

### S11.2、S11.5–6 ReBF2 两种分发路径

ReBF2 `acd0f0e`，Core 下运行 `python3 -B tools/boot_evidence.py ../Battlefield2_Recompile` 比对归档。
显式传入 `--write` 可更新 bf-startup-api.json、bf-stack.json 和 bf-import-parity.json。
`node tests/import_audit.mjs` 验证单独改变寄存器、线程状态、错误、文件偏移、字节输出时能检出差异。

- 固定时钟的 Node 启动观察到 128 个接口。对照 bf65766 的 JS 分发器，按返回顺序核对 99 个接口，
  86,756 次直接返回和 10 次回调恢复。记录调用前后 CPU、线程、LastError、errno、已知参数和选定输出的摘要。
  只有完整序列摘要和计数进入归档。没有回放其他线程调度或验证所有间接写入。
- 28 个 Wasm 内部处理的接口另用两个独立虚拟机，实际导入地址及相同输入做 104 次隔离对照。
  检查通用寄存器、x87、栈清理、临界区递归、时钟高位、短读、堆和内存副作用。
  每次确认 Wasm 分支命中绑定计数器，JS 路径不增加该计数。没有逐次采集游戏内的全部调用。
- Node 在 CreateDevice 处预期停止。设备创建由 ReBF2 的 d3d9 测试覆盖，包含无效输出地址、截断参数及窗口尺寸。
  生成清单时仅在临时副本中提取 d3d9 与 input 测试的显式返回断言，同时核对虚表槽、参数数量及 i686 声明。
  不把模拟设备结果视为硬件渲染证据。回退可撤销上述消费端提交，并配套恢复原清单生成器和归档。

### S11.2–3、S11.6 内存与线程

Core `46c3145`、`7785892` 配合 ReBF2 `acd0f0e`、`58feb3c`。在 ReBF2 运行
`node tests/kernel_dispatch.mjs`，在 Core 运行 `node tests/win32.mjs` 和上述 boot_evidence 命令。
26 个接口共 58 次调用，校验实际分发栈、返回地址、线程、选定输出及错误路径。CloseHandle 与启动对照重合，
另有 25 个接口获得部分验证，其中 HeapAlloc 和 HeapFree 只在隔离测试中调用。
ReBF2 归档中实际调用的 434 项有 223 项部分验证，211 项未验证。

- 虚拟内存按 4 KiB 页记录提交状态，检查混合区间重新提交、越界与释放。旧检查点无页表时按已提交恢复。
  线性内存不能模拟页保护异常。VirtualLock 和目录变更通知仅验证不支持的返回路径。
- 线程测试检查挂起创建、手动解除挂起、切换、线程局部错误、退出、等待及栈耗尽。
  Sleep 仅检查延迟请求值。控制台与线程优先级仅验证失败分支。
- 使用 `tools/game_calls.py` 再跑阿曼湾离线局，Wasm 为
  `c178df38c9c62fa36b29d74f5361fad02e6d3ef02957d96f3c5a276042f391d2`。
  冷热两轮各通过 11 个画面检查点并回到菜单。每轮观察到 CreateThread 6 次、VirtualAlloc 12915 次、
  VirtualFree 2251 次、GetProcessAffinityMask 2 次。保留原场景基线，临时报告已删除。
  回退时配套撤销上述提交并恢复原清单，无须替换游戏构建。

### S10.1–2 候选诊断检查

Core `162f361` 在发布前检查线程、9 个寄存器、RVA、栈索引以及转移类型。S3 日志中重复的线程、
寄存器或栈字段会被拒绝。间接调用和间接跳转分别检查允许的来源，保留 S3 的调用位置与 ReBF2
故障目标的区别。两端仍由项目工具负责验证实际映像、区段和指令边界。
`tests/test_candidate.py` 与 `tests/test_diagnostics.py` 覆盖拒绝、回滚和恢复。
另用 ReBF2 现有 Wasm 在 0x401081 触发分发失败，以模拟映像描述单独验证上下文检查。
本次没有重新链接或切换已发布版本。回退可撤销该提交。

### S11.4–6 CRT 与游戏内分发

Core `cb2bc4f`，ReBF2 `7498a38`。Core 下运行 `node tests/crt.mjs` 和 boot_evidence，
ReBF2 下运行 `node tests/import_parity.mjs`、`node tests/crt_dispatch.mjs`、
`node tests/strings.mjs` 和 `node tests/files.mjs`。回退应同步恢复两端提交、清单及归档。

- 链接后的 Wasm 与 JS 独立虚拟机对照扩展至 55 个接口、324 次比较。新增的 27 个接口来自游戏回放。
- CRT 分发测试覆盖 52 个接口、131 次调用，fopen 和 sprintf 同时有启动对照。检查 cdecl 栈、
  x87 结果、极端指数、负零、舍入控制字、内存分配失败、文件写入错误与 clearerr。
  qsort 运行实际回调恢复逻辑，比较器由测试模拟。文件用内存覆盖层，未验证浏览器持久化。
  可变参数只验证列出的格式。回放中 _getpid、getenv 和 _tzset 仍缺行为验证。
- ReBF2 434 个已调用接口现有 300 个部分验证，134 个未验证。未作完整 CRT 或 L2 兼容性结论。
  Web 宿主更新后重跑阿曼湾，沿用前节 Wasm。冷热两轮各通过 11 个检查点，均记录到
  ldexp、frexp、modf、calloc、realloc、fflush、fwrite 和 qsort。临时报告已清理。

### S10.3、S11.5–6 音频、消息和设备接口

Core `0370901`、`f21b593`，ReBF2 `a8826d0`、`4f8732f`、`f08c06a`、`ee09bdf`、`f18415d`。
生成清单时复跑 boot_evidence 归档中的分发测试，另在临时副本运行 COM 测试。回退时配套恢复
Core 注册和清单、ReBF2 宿主和夹具。阿曼湾采样继续使用原版 Wasm，未切换入口或发行版本。

- OpenAL 的 25 个实调接口在 `tests/audio_dispatch.mjs` 中共调用 70 次。用内存接收器检查 PCM 副本、
  队列顺序、播放和停止、引用中的缓冲区拒绝删除、批量操作失败时状态不变及错误清除。
  单独运行 `tests/audio.mjs` 检查上下文重开、旧 ID 失效和监听器重置。当前支持单设备单上下文，
  距离模型采用 Web Audio 对应模式，尚未核对声学结果。多普勒因子仅保存和校验，不改变播放音高。
- `tests/user_dispatch.mjs` 共 52 次调用，21 个接口中 2 个已有启动对照。包含键盘队列、模拟窗口过程、
  消息过滤、光标计数、窗口标题和输出地址错误。未覆盖全部默认消息、输入法或实际鼠标锁定。
- D3D9 和 DirectInput 共 115 个方法具有虚表、参数和调用断言，包含已经在启动对照中出现的 CreateDevice。
  测试使用模拟命令接收器和枚举回调。PreLoad 的三个空处理分支继续保留为未验证。
- 归档的 434 个 ReBF2 实调接口中，385 个已部分验证，49 个未验证。完整清单的分母还包含
  静态导入和运行时查找目标。Win32、图形和音频的完整行为验收仍然开放。

使用 ReBF2 `f18415d` 的 Web 宿主与原版 Wasm 再跑阿曼湾。冷热各 11 个检查点，分别记录 88 次和 83 次播放，
均有非静音 PCM 和非零输出，AL 错误数均为零。两轮分别调用 25 个 OpenAL 接口。场景验收新增对
非正计数、无效类型及错误记录的拒绝，见 ReBF2 `tests/test_core_scene.py`。原回放基线保持不变。
核对过的 129 个 COM 槽位已补充宿主类别、线程与错误判定。等待语义按客户调用路径区分，
无法确定的条目留空。实际场景使用隔离临时目录，结束后自动删除。

### S12.2、S12.4 设备解绑与动态资源

Core `ef9ea07`、`11b8872`，ReBF2 `5de0c54`，ReMaple 本地 `4b39002`。
ReBF2 主动退出时同步解除设备绑定。设备丢失后到重新绑定前，拒绝新资源和普通管线请求，
跳过可选预热。旧设备迟到的通知不能清除新设备的条目。

`node tests/pipelines.mjs` 通过。ReBF2 的 shader_retirement、device_lifecycle、device_reset、
retired_readbacks、pipeline_cache 和 gpu_draw_state 测试通过。运行
`python3 -B tests/gpu_browser.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile`
检查三代真实 Chrome WebGPU 设备。每代都换用新的 Uniform 缓冲区、绑定组和渲染目标，
使用非零动态偏移、不同视口和裁剪区域。两种尺寸下复用同一条管线，逐像素读回验证尾像素为红、其余为蓝。
另通过两次渲染 Worker 恢复、两次客户 Reset 和 RGB565/BGRA 与计算绘制。
此处用主动销毁触发丢失，未模拟全部物理驱动故障。没有执行性能或长时间压力测试。
回退时同时恢复 Core 与两端嵌入的管线代码和对应测试。

### S10.3、S11.3–6 离线网络与压缩流

Core `ac20c3d`，ReBF2 `140dc46`、`f52816e`。使用原 Wasm 隔离回放阿曼湾，冷热各通过 11 个检查点，
各调用 19 个 Winsock 接口，播放 102 和 76 次，音频错误均为零。未改动游戏基线。

- winsock_dispatch 通过 24 个接口的 73 次调用。检查启动引用、UDP 回环、无效缓冲区、超时、
  收包和跨线程关闭。关闭时等待线程收到 10038，另一线程错误码保持不变。lan 测试另验无期限等待后收包。
  未连接外部网络，未验证真实 WebRTC、TCP 或主机 DNS。
- codec_dispatch 通过 9 个接口的 24 次调用。核对 cdecl 栈、校验和、原始及带头压缩流、
  分段输出、损坏或截断输入、重复释放。未覆盖自定义分配器。
- ReBF2 实调的 434 项中 407 项部分验证，27 项未验证。复验运行 boot_evidence 和 api_ledger。
  回退时同步恢复两端 Winsock、线程调度、夹具、分发摘要及覆盖清单。

### S10.2–3、S11.2–6、S12.4 回滚与异步错误

- Core `f784895` 为退出单设超时。两个项目均通过 `tests/recover_wasm.py --failures` 的六种回滚检查。
  新增真实 Worker 抛错、第二轮退出不返回。候选未发布，原指针和哈希不变，随后恢复及重复执行通过。
  测试使用锁定映像中提取的入口，未切换生产版本。退出超时只能判定失败，宿主仍须负责释放资源。
- Core `91acc23`、ReBF2 `0866d34`。system_dispatch 实测 11 个接口共 36 次，包含动态解析、
  进程句柄关闭、单模块回调、GUID 写入、DirectInput 根对象和 DirectSound 无设备分支。
  仅检查客户内存结构，未采集宿主进程数据。阿曼湾隔离双轮回放通过，沿用原 Wasm。
  ReBF2 的 434 个实调接口中 416 个部分验证，18 个未验证。尚未验证完整设备驱动和多模块回调。
- Core `293066d`、ReBF2 `ea24201`、ReMaple 本地 `de222da`。共享创建请求在设备失效时向绘制调用方报错，
  可选请求允许取消。两种先后顺序均验证成功、编译失败、设备失效。真实 Chrome 验证三代设备、
  两次 Worker 恢复和两次客户 Reset。混合请求的取消顺序使用模拟设备验证。
- 回退按组恢复上述提交。系统接口组还需恢复同版分发摘要和覆盖清单，设备组同步恢复两个消费端的嵌入代码。

### S10.2–3、S11.3–6、S12.4 输入、可选模块和设备等待

- Core `3f2aa09`、ReBF2 `1b2c0de`。重开带前版证据的候选时复核故障上下文与新增入口。
  阿曼湾两轮共 22 个检查点通过，均在第 705 帧转向、735 帧按下 W、765 帧释放，均有音频。
  验收拒绝倒序帧、缺失绘制、无效摘要及不完整输入。未变更发布指针或游戏 Wasm。
- Core `dd37144`、ReBF2 `5e5744b`。CRT 57 项 145 次，环境变量来自显式配置，默认空。
  TZ 仅支持固定偏移，其他情况使用浏览器日历，夏令时标记按年内冬夏偏移估计。
  最后调整线程中的 PID 和 TID 后，重验固定时钟启动及跨线程 localtime 隔离和退出清理。
  游戏回放使用调整前的线程初始化。
- 可选库 12 项共 13 次正常返回，另有异常分支检查。核对 thiscall 对象布局、内联与堆字符串所有权、
  视频不可用通知和无效句柄。语音、触觉设备及 Bink 解码仍不可用。434 项实调中 427 项部分验证，
  其余 7 项包括 4 个固定返回分支和 3 个 PreLoad。固定返回分支只记录 ABI。
- Core `ecb31d7`、ReBF2 `e2aceaa`、ReMaple 本地 `0969f90`。渲染设备退出或替换时解除尚未完成的等待。
  Chrome 夹具让提交和映射在设备丢失后不再返回，验证画面、增量图集恢复及退出时取消验证。
  三代设备、两次 Worker 恢复和两次客户 Reset 通过。尚未模拟驱动在未发出丢失信号时永久挂起。
- 回退按组恢复上述提交，设备等待需同时恢复两端嵌入代码，CRT 需同时恢复清单和分发摘要。

### S10.3、S11.3–6、S12.4 同步对象、文件与截图回收

- Core `30c777a`、ReBF2 `8d5c156`。kernel_dispatch 现含 47 个接口、143 次调用。
  两个客户线程检查递归互斥、非持有者释放、阻塞唤醒及线程退出后的遗弃状态。
  验证同名事件、信号量计数和非法输出。注册表仅用合成数据检查越界及短缓冲区。
- 内存文件覆盖创建、追加、访问权限、短读、EOF、截断和多句柄可见性。目录枚举写入失败时保留当前条目。
  检查固定 UTC 闰日、FILETIME 毫秒截断和时区跨月。尚未覆盖共享冲突、异步文件操作或完整 ANSI 代码页。
  初次对照发现空路径和创建文件时 LastError 变化，修正后 99 个接口的 86,766 次返回与原基线一致。
  阿曼湾双轮各 11 个检查点通过，两轮均有音频。新增 15 个部分验证项均来自静态导入，实调仍为 427/434。
- Core `12022f7`、ReBF2 `4b97479`。在游戏回放后另验新截图实现。replay_readbacks 检查复制、
  提交、映射和写出失败。Chrome 三代设备复验中令截图映射不返回，关闭设备后拒绝该帧且缓冲区仅销毁一次。
  回退时按组恢复两端实现和测试，文件组同步恢复分发摘要及清单。

### S11.2、S11.5–6 WinMM 注册和设备边界

- ReBF2 `530bb8b` 与 Core `efb9e7c` 覆盖 7 个静态 mixer 导入的 24 次派发。
  无混音器时检查标志、句柄、输出哨兵与 LastError。mixerClose 固定失败只计 ABI 检查。
  系统组共 18 项 60 次，实调部分验证仍为 427/434。启动 86,756 次直接返回与 10 次恢复均一致。
- ReMaple 本地 `314027a` 与 Core `b352730` 在 Native 和 Wasm 检查已分配跳板的注册替换、
  20 种 PCM 格式查询和无输入设备路径。默认 mixerOpen 为 stdcall/5，表内保留原套件的 6 槽声明。
  尚无该项游戏实调。V083_CORE_WINMM 默认关闭，11 项静态缺失仍计入分母，不访问麦克风。
- 在 Core 运行 `python3 -B tests/maple_browser.py ../MapleStory_v083_Recompile --winmm --stepped`。
  临时构建只替换测试时钟，关闭及开启均到 WinMain 后预期的离线 connection_error，
  指令数均为 12,076,701，API 计数和 570 条解析记录一致，fallback 为零。
  去掉 `--stepped` 后普通时钟严格对照失败。关、开、关分别为 12,076,625、12,076,634、
  12,076,685 条，调用和解析仍一致，差异原因未定位。保留严格判定和默认关闭配置。
- 回退时同步恢复对应两端实现、测试、注册检查和派发清单。仅停用可选设备时关闭 CMake 开关即可。

### S12.4 设备失效至替代设备就绪之间的清理

ReBF2 `ce3c83c`。旧实现等待尚未结束的 work 时无法取消检查点，旧队列也会继续请求
新设备的检查点。在 ReBF2 用 Node 分别运行 tests 下的 retired_readbacks.mjs、present_queue.mjs、
shader_retirement.mjs、replay_readbacks.mjs。前两项在修复前分别停在未完成的 await 和缺少预期拒绝，
修复后四项通过。队列按设备代次隔离，失效立即释放资源、回读等待及事件监听，重复验证时续开错误作用域。

在 Core 运行 `python3 -B tests/gpu_browser.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile`。
Chrome 中对已映射但未返回的读回和永不完成的 work 分别触发设备销毁，在调用 recover 前检查
失败响应、等待队列及设备资源引用。三代设备均通过，每代连续验证两次，托管纹理像素保持一致，
游戏端 Reset 和 Worker 恢复各两次。仅验证主动销毁与重建，不代表物理设备故障或长期资源统计。
回退时同步恢复 ReBF2 上述提交及 Core 的 gpu_browser.js。

### S11.2、S11.4、S11.6 文件复制、改名和删除

- Core `764f82e`、ReBF2 `cdeba12`。客户卷增加 CopyFileW、MoveFileA/W、DeleteFileA/W，
  只允许修改可写覆盖层。检查占用、目标冲突、目录和非法路径，复制时先读取完整来源，失败保留原目标。
  运行 Core tests/win32.mjs 及 ReBF2 tests 下的 files.mjs、effect_cache.mjs、kernel_dispatch.mjs。
  验证配置快照重载、Unicode 名称、复制内容、栈及 LastError。文件上限 16 MiB，
  未覆盖目录迁移、共享删除、完整 ANSI 代码页和元数据复制。仍保留现有文件系统持久化边界。
- 内核派发 52 项 166 次，启动 99 个接口的 86,756 次直接返回和 10 次恢复与原基线一致。
  tools/game_calls.py 使用 `c178df38c9c62fa36b29d74f5361fad02e6d3ef02957d96f3c5a276042f391d2`，
  两轮阿曼湾各通过 11 个检查点，alSourcePlay 为 82 和 78 次。五项新增导入均无实调。
- ReMaple 本地 `740196c`。io 夹具检查 CopyFileA 复制 65,547 字节及 DeleteFileW。
  首次 Wasm 运行中套件 64 KiB 局部数组耗尽默认测试栈。测试使用与项目一致的 16 MiB 栈后，
  原生与 Wasm 均通过。目标已存在且不允许覆盖时套件返回错误码 183，与预期 80 不同，
  只记部分验证。未修改固定套件或正式游戏配置。
- 回退时成组恢复 ReBF2 的文件适配和 Core 共享函数、测试、注册表与清单。
  ReMaple 夹具与 Core 的 io 栈设置和摘要同步回退。

### S10.1–3 场景完整性与初始种子

Core `39ad042`、`15b53a1`，ReBF2 `81c6fc8`，ReMaple 本地 `4163a83`。

- 两项目用各自的 bf_routes.py 和 maple_routes.py 声明顺序。新发布将 routes 写入 candidate.json，
  从故障场景开始复跑，再逐项检查其余路线。冷热两轮都必须与声明相符。重开和恢复时复查已存证据。
  测试拒绝两轮同时截短、重复或倒序，缺场景和缺前版证据。旧包沿用原校验，不补造证据。
- ReBF2 的启动和异常报告从 VM 取得初始 CRT 种子。省略 --seed 时采用观测值，显式值不得冲突。
  发布需要带种子的 Worker 记录。旧探针没有该字段时，固定时钟对照单独校验新探针默认值 1。
  tools/boot_evidence.py 复核 99 项、86,756 次直接返回和 10 次恢复。Core 61 项单测、
  tests/candidate_evidence.py 两端命令行及两项目场景适配器单测通过。
- Chrome 原版 ReBF2 启动两轮均确认种子 4294967295 和固定首帧。种子 1 的阿曼湾 return-menu
  两轮各 11 步，均有音频。两轮菜单摘要不同，选图及加载摘要一致。未要求动态场景逐像素相同。
- ReMaple 原版 `1e2e18921f5de09e21e94bbc6f23b14c746244457ea40498da0bb9ecabe24426`
  无导入跟踪标记，首次采集未得有效报告。现于启动本地服务前检查。原版关闭采集后 audio 两轮共
  12 步通过，10 次采样均有声。按前述 --audio-fixture --link --core-kernel 隔离重链后用
  tools/maple_calls.py 跑 audio。首次冷启动通过，重载等待 navigation_to_art 超时，原因未定位。
  保留 240 秒限制，超时仅记录驱动状态及最近八个进度标记。重新隔离构建
  `7917712bed7b31a4cc232e491d1adc3dbe5b16fedffe39695c6517d81087125c`
  后两轮各 6 步、338 个实调接口。未替换旧版归档或正式游戏。
- 回退时同步撤销双方场景声明、种子传递和 Core 校验。此次未以真实新缺失入口发布版本，
  未操作运行中游戏的 current 指针。

### S11.2–3、S11.6 客户线程结束与可变参数

- Core `18e27d4`、ReBF2 `4bbcce2`。普通退出和 TerminateThread 共用协作式客户线程清理。
  按目标线程 ID 清除等待、寄存器及 TEB 副本、TLS、COM 状态、strtok 游标及临时缓冲区，
  释放其递归互斥量，保留可供其他线程等待和查询的退出码。主入口不支持强制结束。
  不终止宿主线程，不模拟完整 DLL 退出回调。ReMaple 同名导入仍缺失。
- Core 的 tests/wait.mjs、tests/win32.mjs 和 ReBF2 的 tests/threads.mjs、tests/strings.mjs、
  tests/kernel_dispatch.mjs 通过。含挂起、阻塞、自终止、重复终止、回收栈槽、多个等待者和无效句柄。
  内核组 53 项 198 次，启动 99 项 86,766 次返回与基线一致。原版 Wasm 阿曼湾两轮 22 步均通过，
  均有音频、6 次 CreateThread 和退出码查询，无 TerminateThread 实调。实调部分验证仍为 427/434。
- MinGW i686 声明增至 1,072 项。编译器对照含省略号的原型和固定参数宽度，清单中
  cdecl/N+... 表示固定前缀占 N 个栈字，argument_bits 仅列该前缀，stack_words 留空。
  实调的 _snprintf、sprintf、sscanf、wsprintfA 属于此类。剩余 ___setlc_active_func、
  ___unguarded_readlc_active_add_func 和 __CxxFrameHandler3 仍不推定参数数目。
- 回退时同步恢复线程实现、内嵌副本、测试和派发摘要。声明提取、注册表与清单需一同回退。

### S11.2、S11.5–6 实调参数与返回类型

Core `4af011f`、ReBF2 `2ceed70`、ReMaple 本地 `3f0bb5a`。

- ReBF2 tests/locale_abi.py 读取本地锁定的 msvcr71.dll，验证两个区域设置访问器均不读栈参数。
  一个返回标志值，另一个返回读者计数地址。结论仅对应该映像的实际输入，不推断其他 CRT 版本。
  tests/crt_dispatch.mjs 验证地址稳定且修改计数不影响标志。CRT 组 59 项 148 次。
- ReMaple Native 和 Wasm 的 ui 夹具直接使用套件 seh.cpp 的 call_handler，经过模拟 guest_call
  传递异常记录、注册帧、上下文及零值，检查普通异常与展开分支、EAX 中的 FuncInfo。
  未验证完整异常展开。另修正 raw_name 的 ECX 接收者，补录退出函数、原子加法、两个内部
  线程入口及 Winsock 序号 115 的参数宽度。
- tools/api_ledger.py 对实调项检查调用约定、栈参数位宽和返回类型，拒绝未知或冲突记录。
  774 项中固定输入 770 项，另 4 项按 MinGW 声明核对可变参数前缀。仍有 224 项错误语义、
  294 项阻塞属性、124 项线程上下文和 221 项浏览器依赖未明确，缺项有重叠。
  64 项单测、1,072 项声明复核及固定启动对照通过。本轮未修改游戏运行时代码。
- 回退时一起恢复两端夹具、Core 提取与验收逻辑、两份基线和清单。

### S11.2、S11.5 ReMaple 设备与线程上下文

- 核对生成的 D3D8、DirectSound 工厂导出及已核对的 COM 槽位，连同 DirectInput
  的 Release 共 62 项。另为已有隔离证据的 62 项补录调用线程与返回约定。
  774 个实调接口均有调用线程标记，生成清单时检查缺项。标记表示调用入口，
  不证明回调所在线程、调度次序或跨线程恢复正确。
- 阻塞表示调用期间可能等待。Clear、DrawPrimitiveUP、Present、Surface LockRect
  可通过 triangles.hpp 的 flush 或 finish 在 Worker 等待 GPU 回执。模态框等待页面回复，
  声音通知登记与事件等待分开。CallNextHookEx 和 _beginthreadex 保留未知。
- 仍缺 100 项错误语义、172 项阻塞属性、97 项浏览器依赖，可能重叠。
  68 项单测、1,072 项声明复核和清单重建通过。仅四列变化，覆盖等级未变。
  本轮未改运行时，回退时同步恢复注册表、检查脚本、单测和清单。

### S11.2、S11.5–6 实调接口等待与错误路径

- 两项目 774 项实调记录均具备实现或候选位置、错误返回约定、线程和浏览器依赖。
  生成时拒绝实调项位置为空、仅有空处理器或字段缺失。CreateProcessA、GetDesktopWindow
  使用已验证的 startup.cpp 覆盖，保留原空注册。failure 列记录错误约定或当前实现的限制，
  不代表已逐项对照 LastError、errno 或所有失败分支。
- blocking 列中 709 项 False，42 项 True（可能等待），另 23 项以 callback 加具体入口标明
  返回依赖客户代码。这里只描述接口本身，未统计共享调度器、命令队列通用同步和系统负载。
  ReBF2 的纹理回读和配置文件保存可能等待，缓冲区锁定只返回客户地址。
  ReMaple 的消息泵、窗口过程、异常展开和 DLL 入口可重入。
- ReBF2 bf6f992 扩充 x87 非有限值、负零、区域设置和三类资源 PreLoad 测试。
  55 个链接接口 338 次对照，61 个 CRT 接口 156 次分发。启动 99 个接口
  86,756 次直接调用和 10 次恢复通过，启动及栈基线无变化。72 项单测和 1,072 项声明复核通过。
- 实调项 767 项部分验证，7 项仅有 ABI 证据，包括 3 项 PreLoad，未验证资源驻留。
  静态未实调项以及完整栈、寄存器和线程对照仍待补齐。回退时一起恢复 ReBF2 测试、
  Core 注册表、清单工具、测试、bf-import-parity.json 和 api-ledger.csv。

### S12.4 连续丢失、退出和设备申请取消

- ReBF2 的 device_lifecycle.mjs 先复现旧设备仍挂在宿主、恢复回调期间再次丢失只访问第 1 代、
  浏览器请求不返回时退出仍挂起，以及配置画布失败后仍持有设备。修复后第二次丢失会触发第 2 代重建，
  剩余回调跳过失效代。配置失败可重试，旧请求不能解绑同一画布的新宿主。
- Core 的 gpu_request.mjs 用于两端。取消只结束本地等待，迟到的设备仍须销毁。
  两项目的独立脚本均通过 sync_web.py 核对。ReMaple 的 gpu.test.mjs 注入永不结束的
  适配器和设备申请，检查 draw、compute、排队帧同步退出。Chrome 延迟返回已编译的计算管线，
  确认退出和设备销毁都无需等待其返回。
- Chrome 三代真实 WebGPU 设备中，先复现 ReBF2 表面记录从 1 增到 2，按代次重建记录后，
  每代两轮验证的句柄、表面、设备、资源、管线、等待项、模块、采样器、监听器和回读数量均一致。
  两次客户 Reset 和两次渲染 Worker 恢复通过，托管纹理回读保持一致。
  连续非主动丢失来自可控事件，真实设备使用主动销毁。未测物理驱动故障、长期内存或性能。
- 此处采用当前 Core 源码核对。未更换消费端的 third_party 依赖。ReBF2 默认锁定的
  cad0569 缺少既有的 web/crt.mjs，独立检查可用 RECOMP_CORE_ROOT 指向当前 Core。
  回退时同步还原 Core 请求模块和测试、ReBF2 宿主及检查工具、ReMaple 呈现器和测试。
- ReMaple 另用同一画布连续三代交替提交 RGB565、BGRA 并检查像素。逐代核对缓冲、
  纹理、绑定组、着色器模块、渲染管线和计算管线的创建数，验证无旧设备创建新资源，
  画布同一时刻只有一个所有者且退出已解绑。此处统计可观测的 JS 资源和创建请求，
  不推断驱动内部回收时间。S12.4 在上述非性能范围内通过。

### S10.3、S12.4 冷热回放

- 原有 Wasm 产物配合本轮浏览器脚本，串行运行两项目独立场景。ReBF2 c178df38
  的 return-menu 种子 1 两轮共 22 个检查点，两轮均检测到路线音频。
- ReMaple 1e2e1892 的 audio 种子 0 首次冷启动在登录截图后等待进图超时。
  在临时服务端发送世界列表和角色列表后分别输出固定标记，按本轮日志起点检查，
  再等待频道、淡入和地图事件。重跑通过冷、热两轮共 12 个检查点，其中 10 个带音频。
  首次超时的具体原因未确定。回退登录等待逻辑只需恢复 ReMaple tools/s6/core_scene.py。

### S12.2、S12.3 管线描述与持久化功能验收

- ReBF2 顶点流号变化时原先会创建描述完全相同的管线。缓存键和渲染描述现共用按槽位排列的
  WebGPU 布局。逐项核对步进、步长、属性位置、偏移、格式、图元、条带索引、多目标颜色顺序、
  写掩码、独立混合、深度采样器、各向异性和 LOD 范围。替换流号、纹理、缓冲和其他动态状态
  仍命中。Core 的合并请求计为一次额外未命中和一次合并，不多建条目。未测创建耗时。
- 预热协议升级到 core-pipelines-2。ReBF2 同一 JS 环境内按清单 URL 串行写入，
  同一时刻只保留一份待写快照，旧读取不能覆盖新读取。拒绝过期、重复、超限或格式错误的清单。
  译码快照版本 2 校验翻译器版本、序列化大小、结构与内容校验值，损坏项导致整份快照回退。
  校验值仅用于发现意外数据损坏。WGSL 与译码结果不绑定 GPU，依赖设备的预热清单另核对格式和特性。
- Core 下逐项运行 tests 的 pipelines、variants、warmup 和 gpu_request，ReBF2 下运行
  pipeline_cache、shader_retirement、device_reset、retired_readbacks、replay_readbacks、
  gpu_draw_state、render_queue 和 d3d9。当前 Core 的嵌入块检查通过。未切换消费端依赖锁。
- 三代 Chrome WebGPU 设备逐代验证计算着色器内容、入口点、编译常量及自动布局，回读 1、2、3、4。
  第一代向独立 CacheStorage 写入排名，第二代用新模块重建组合并验证绘制不再同步创建，
  第三代写入损坏清单后按需创建。均检查实际颜色。临时缓存与浏览器目录已清理。
  ReBF2 c178df38 离线 return-menu 种子 1 冷热两轮共 22 个检查点，两轮音频均通过。
- 回退时一起还原 Core 的 variants、测试与 ReBF2 的管线、快照、清单和测试。
  旧版本快照通过版本检查失效，无需删除用户存储。S12.5 按要求跳过。

### S10 非性能验收与 S11.2 声明补充

- S10.1 Core `0dae745` 拒绝截断和多余的寄存器、栈字。tests/candidate_evidence.py
  在两个项目对现有入口注入格式化记录，核对映像和 Wasm 的实际摘要、目标、调用方、线程、
  寄存器、栈、种子和步骤。改变步骤重报后只保留首次观测。无来源信息的分发保留 dispatch，
  不推断调用类型。旧日志缺上下文时仍可诊断，无法进入发布。
- S10.2 ReBF2 `106edbe` 以相对路径和逐文件摘要区分头文件，tests/test_object_inputs.py
  覆盖改名、嵌套、内容边界和临时目录变化。ReMaple 本地 `0f34e4e` 比较两个 CMake
  配置记录的编译器路径、标识和版本。tests/test_candidate_build.py 及临时配置核对通过，
  C 与 C++ 均为 Clang 23.0.0。此检查不识别路径和版本均相同的编译器二进制替换。
- S10.3–4 沿用上文的实际游戏冷热路线、失败场景优先顺序、两项目入口夹具与回滚测试。
  本次补测未重新构建整套游戏，未改正式发布指针。帧时间、内存性能和发布环境验收另计。
- S11.2 Core `8c2763b` 在独立于 D3D8 的翻译单元指定 D3DX_SDK_VERSION 25。
  MinGW i686 声明复核共 1,123 条，新增的 51 条 ReBF2 静态导入均保留 unverified。
  Core 73 项单测和双项目清单生成通过。回退时可分别撤销上述提交，声明与清单一同回退。

### S11.2、S11.5–6 WinMM 真实时钟输入回放与设备注册

Core `7ee1280`、`ab4e0e7`，ReMaple 本地 `02be018`。
在 Core 运行 `python3 -B tests/maple_browser.py ../MapleStory_v083_Recompile --winmm --replay-clock --audio`。
仅离线启动时在临时 Worker 的 callMain 入口记录和复用两类时钟输入。按顺序校验来源和读取次数，
页面与看门狗继续使用实时时钟。控制组、开启组、重复控制组均到达 WinMain 和预期的离线
connection_error，指令数 12,076,690，fallback 为零，API 计数和 570 条解析记录一致。
首次独立测试读取 492 次，第二次读取 494 次。此结果说明相同时钟输入下可以复现，
未证明先前独立实时时钟运行的全部差异都由时钟导致。

| 配置 | Wasm SHA-256 | 原时钟私有世界冷、热两轮 |
|---|---|---|
| 关闭 | `464e6291bb7ff9e6c7dc359e5bee3fd201641a8df543e7a9a0b422dd42198c1e` | 12 步，10 步有音频 |
| 开启 | `18b8533e84d05abb254c6b218f2ce11e9c89a7095f13ab1dcc399499d4d0f4b8` | 12 步，10 步有音频 |

- 两端设备配置的测试使用临时目录重编 startup.cpp 和 miles.cpp。重链后校验输入和加载摘要。
  临时 CMake 配置另核对新 Wasm 默认只给这两个文件加宏，旧缓存缺选项时隔离候选沿用关闭状态。
  显式设置 `-DV083_CORE_WINMM=OFF` 可回退。共享构建目录与已发布版本未切换。
- Native 和 Wasm 的 waveout 夹具核对先前已解析的 14 个空入口及 mixerOpen 的替换、
  参数、非返回通用寄存器和栈。辅助及录音设备按无设备分支验证，未使用麦克风。
  11 项静态导入在新 Wasm 默认配置计为部分验证，未新增游戏实调证据。旧产物和关闭配置仍缺这 11 项。
  ReMaple 共 368 项部分验证，394 项未验证，12 项缺失。Core 75 项单测和 1,123 条声明核对通过。

### S11.4、S11.6 英语日期时间格式

Core `3e46ff6`，ReMaple 本地 `48dadba`。Core 的 runtime/nls_datetime.hpp 与消费端同名文件逐字节核对。
[GetDateFormatA](https://learn.microsoft.com/en-us/windows/win32/api/datetimeapi/nf-datetimeapi-getdateformata)
和 [GetTimeFormatA](https://learn.microsoft.com/en-us/windows/win32/api/datetimeapi/nf-datetimeapi-gettimeformata)
接入 ReMaple 的 NLS 注册表。仅覆盖固定英语配置下常用的公历、时间和 ANSI 自定义格式。
未覆盖用户自定义区域偏好、其他语种、其他历法或全部格式组合。可定义 V083_LEGACY_DATE 回退。

- 使用 tools/maple_contracts.py 的 nls 套件在 Native、Wasm 调用已注册入口。
  验证闰日和星期、格式引号、模拟本地日期、非法时间、输出长度、短缓冲区、LastError、
  非返回寄存器和调用栈。Core 75 项单测和 1,123 条声明核对通过。
- 运行 `python3 -B tests/maple_browser.py ../MapleStory_v083_Recompile --calendar`。
  两版均开启 WinMM。旧版 18b8533e、新版 99379ec5、旧版回放均使用 486 次时钟输入，
  到达 WinMain 后的预期离线连接错误。三次均为 12,076,699 条指令，fallback 为零，
  调用计数及 570 条解析记录相同。未观察到两项新增静态导入的游戏实调。
- ReMaple 370 项部分验证、394 项未验证、10 项缺失。其中 4 项 FLS 仅见动态查找失败。
  两项目已调用的 774 项仍有 7 项仅验证 ABI，完整 L1/L2 保持开放。

### S11.3、S11.6 TLS 释放与逐调用状态

- ReMaple 本地 `ab8a5c1` 检查 TlsFree 清除两个线程的值、相邻槽不变、重复释放、越界、错误码与复用。
  system 在 Native 和 Wasm 通过。清单中 ReMaple 371 项部分验证、393 项未验证、10 项缺失。
  目标 Windows 5.1 build 2600 低于 [FlsAlloc 的最低客户端版本](https://learn.microsoft.com/en-us/windows/win32/api/fibersapi/nf-fibersapi-flsalloc)。
  四个 FLS 查找失败保留为缺失，另外核对离线启动、音频及四转共五次运行的 TLS 调用证据。
- Core 可选 TLS 内核用同一把锁保护分配、释放和读写。并发快速调用遇到争用时交回普通分发。
  Native 和 Wasm 双线程夹具在分配保留槽位后暂停，确认另一线程不能抢先写入，随后检查复用及错误码。
  保留 ReMaple 64 槽和 JS 1088 槽各自的布局。运行 node tests/win32.mjs 验证 JS 边界。
- 在 Core 运行 `python3 -B tests/maple_kernel.py ../MapleStory_v083_Recompile --wait --browser`。
  两版共用 WinMM、日期和等待配置，仅切换 TLS。初次在 WinMain 后中断，原因未确定。
  增补 Worker 错误输出后重跑，旧、新、旧在相同的 490 次时钟输入下均为 12,076,642 条指令，
  fallback 为零，API 次数和 570 条查找相同。哈希前缀为 e933e34f、e8c3b875、e933e34f。
- 加 `--tls-calls` 后在临时内核中记录 1,688 次处理函数返回，位置在跳板清栈前。
  新版 fd947020 在槽位锁内用同一个输入的 CPU 副本运行原始只读实现，1,672 次读取的八个通用寄存器及 EIP 一致。
  31 次成功读取清除了非零错误码，符合 [TlsGetValue 的成功语义](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-tlsgetvalue)。
  旧版 ec03c3f4 与新版跨启动严格比较失败，差异涉及调用前后错误码、EDI、ECX。
- 另加 `--reference-clear` 仅给临时旧版的两条读取路径加入范围内清零，旧版 f7404b5f 与新版
  只剩 29 次 ECX 差异。旧版自回放也有 29 次 ECX 差异，首处返回地址 00f38d18。
  每次调用内部均核对除 EAX 外的寄存器未改动。ECX 输入差异来源仍未确定，严格检查保留非零退出。
  未将跨启动状态一致性标为通过，生产配置保留原路径，可用 V083_CORE_TLS=OFF 关闭试验。

### S11.6 TLS 输入来源与同调用对照

Core `e35063e`。仅在临时目录插入观测代码，保留原始随机源。按以下命令分别复验。

```sh
M=../MapleStory_v083_Recompile
export RECOMP_KIT_ROOT="$PWD/$M/tools/vendor/recomp-kit"
python3 -B tests/maple_kernel.py "$M" --wait --browser --tls-paired --reference-clear
python3 -B tests/maple_kernel.py "$M" --wait --browser --tls-calls --reference-clear
```

- 第一条在临时旧版成功读取时清除 LastError，比较两个 Worker 的调用来源及结果。
  旧版 a3023ae5、新版 2ee5e0b6、旧版回放均到达预期离线错误。每轮 12,076,605 条指令，
  fallback 为零，调用次数与 570 条查找一致。两组分别核对 1,688 次返回。
  新版还在同一输入下运行旧逻辑，1,672 次读取、6 次分配、10 次写入。分配和写入使用位图副本、
  捕获写入意图和实际写后回读，不重复修改客户内存。TlsFree 在这条路线无调用，仍由独立夹具验证。
- 第二条保留逐位检查，仍失败。29 处 ECX 原始值不同，旧版自回放有相同现象。
  在两侧分别验证 ECX 等于同一线程最近一次 EncodePointer 的返回值，序号一致，调用内保持不变。
  27 次源于 00f3c0ad，另两次分别源于 00f38d7e、00f3f25c 的 POP ECX。
  第一条仅在这一字段不同、调用为 TlsGetValue、返回点与来源指令均匹配、调用序号相同且非零时
  按来源对照。此结果不能证明不同进程的原始寄存器值相同。去掉 --reference-clear 仍需考虑上节的错误码差异。
- 实时时钟复跑另有偶发顺序差异，曾在零起始序号 73 观察到 date_now 和 get_now 交错。
  试用固定步长也未消除差异，未保留该试验选项。时钟类型不一致继续判为失败，已提前报告异常以免被 C++ 终止信息覆盖。
  未切换正式内核。Core 82 项单测通过，API 清单重建及 1,123 条声明复核通过。

### S11.4 只读卷文件操作与可写目录改名

- ReMaple 本地 206ae28 接入 MoveFileW 和 SetFileTime。只读卷拒绝写入，分别验证缺失路径、
  已有目标、非法名称、指针越界、已关闭句柄和文件偏移保持。Core 比对头文件和夹具源码，
  原生与 Wasm 均通过。未验证可写句柄时间更新，两项均记为部分覆盖。静态及动态清单仍有 8 项缺失。
- tests/maple_browser.py --readonly-files 以 V083_LEGACY_READONLY_FILES=1 为对照，
  旧版 99379ec5、新版 d299eb5a、旧版回放均到达离线连接错误，各 12,076,689 条指令，
  fallback 为零，调用计数和 570 条查找无差异。这条路径没有直接调用上述接口。
- ReBF2 02e5d0e 在可写目录经调度器验证 MoveFileW 共 9 次，包含 Unicode 改名、
  共享冲突、目标存在、父目录缺失、目录目标、通配符、源和目标越界以及源已移走。
  Core 82 项单测、清单重建及 1,123 条声明核对通过。

### S11.2 和 S11.5 OpenAL 声明与上下文

- 用 `python3 -B tools/win32_signatures.py "$(em-config EMSCRIPTEN_ROOT)/system/include" --openal --verify`
  复核独立的 openal-x86.json。Clang 按 i686 Windows 目标编译 Emscripten 的 AL 和 ALC 头文件，
  校验 25 个 cdecl 原型及参数槽。注册表另核对返回类型。这些声明代表标准接口，无法证明原游戏私有 DLL 的内部行为。
- ReBF2 c957aed 用内存音频接收器运行 25 个入口、77 次调度。拒绝错误上下文后再次提交非法设备，
  首个 ALC 错误保留至读取。解绑后 alGetError 返回 0xa004，恢复时仍能读取原 AL 错误 0xa003。
- 83 项单测、1,123 条 MinGW 声明、25 条 OpenAL 声明和双项目清单复核通过。
  774 条实调记录中声明列空白从 66 降至 41。接口行为覆盖等级不变。

### S11.2、S11.5 序号导入和播放设备回调

- 注册表按 DLL 与序号查找命名原型，再核对 stdcall、返回类型和栈槽。ReMaple 五个 OLE 别名逐项检查目标，
  Winsock 同时核对按名和按序号注册的源文件、处理函数和参数数。用本地 XP 导出表复查这六项，
  在原 MinGW 复核命令末尾加 `--xp-exports ../MapleStory_v083_Recompile/tools/bin/s3/xp`，需要 pefile。
  ReBF2 的五项映射参考 [Wine DirectSound 导出表](https://raw.githubusercontent.com/wine-mirror/wine/master/dlls/dsound/dsound.spec)。
- ReBF2 c85e8ba 在进入播放设备枚举前拒绝空回调，错误值参考
  [Wine 的 DirectSoundEnumerateA 实现](https://github.com/wine-mirror/wine/blob/master/dlls/dsound/dsound_main.c)。
  system_dispatch 经 Wasm 调度三次，验证空回调、首项停止、继续到第二项、上下文、返回栈及 LastError。
  设备为模拟端点，回调由测试宿主代答。启动对照的两次调用单独保留。
- 声明提取支持 noreturn 与 stdcall 并存，补入 ExitProcess 和 ExitThread。
  实调 774 条中声明空白由 41 降至 29，接口行为等级不变。

### S11.2、S11.3 和 S11.6 原子操作

- ReBF2 b37f220 将四个已导入的 Interlocked 接口接到 Core 的 Atomics 实现。
  只接受客户内存范围内非零、按四字节对齐的地址，非法地址抛 RangeError，未模拟 Windows 异常分发。
  五组边界值覆盖 25 次实际调度，检查返回、比较失败保留原值、回绕、相邻字、栈和 LastError。
  启动对照通过。Core 在普通及共享数组另测 ExchangeAdd、子视图偏移和地址拒绝。
  ReMaple hot 原生与 Wasm 夹具复跑通过。没有验证多线程竞争下的唤醒顺序。
- 在 MinGW 复核命令后加 `--xp-exports ../MapleStory_v083_Recompile/tools/bin/s3/xp --interlocked`，
  使用 ReBF2 tools/vendor 的 pefile 和 capstone。五个内置函数仅用于编译核对参数与返回类型。
  栈参数读取位置和返回清理由本地 XP i386 导出函数独立核对，证据记录在 interlocked-x86.json。
  774 条实调记录中声明空白从 29 降至 20。85 项单测、1,128 条 MinGW 和 25 条 OpenAL 声明复核通过。

### S11.2 和 S11.4 CRT 及压缩接口

- 在 MinGW 复核命令后加 `--zlib ../Battlefield2_Recompile/generated/client/src/zlib`。
  用实际适配器所用 zlib 1.3.1 头文件按 i686 核对 9 个 cdecl 原型、56 字节 z_stream 和 14 个字段偏移。
  检查范围为适配器接口，未经原版 zlib122.dll 行为对照。
- ReBF2 fbd3297 在调用私有 Wasm 压缩模块前检查整个客户缓冲区、流结构重叠和状态标记。
  模拟坏参数后验证客户输出与流计数不变，修复参数后同一流能完整解压。9 个入口共 38 次调度。
  另复跑 tests/codec.mjs 的跨分块读写。没有增加自定义内存分配回调。
- CRT 扩展 MinGW 声明提取，加入多字节头文件。67 个入口共 169 次调度，含流表、字符表、文件模式与提交模式。
  固定单字节区域设置只覆盖 C 区域，___mb_cur_max_func 仍为未验证。
  86 项单测和双项目清单复核通过。774 条实调记录中声明空白从 20 降至 13，行为覆盖等级未变。

### S11.2、S11.4–6 CRT 退出回调表

- ReBF2 6fb309d 使用 Core 的 __dllonexit 边界。首尾均为零时可新建表，已有表须由客户堆持有。
  追加前拒绝空回调、重叠指针单元、错误长度及失效地址。分配失败保留原表，成功后旧表移出活动分配。
  为保持启动分配顺序，在堆空间不足时统一回收这些块。微型堆在两种记录方式下验证合并复用。
  诊断快照增加 retired 集合，旧快照缺少该集合时按空集合处理，尚未实测快照恢复。
- CRT 调度覆盖 68 项、182 次调用，其中 __dllonexit 12 次。启动对照含 621 次成功注册，
  比较首尾地址、回调数组和返回状态。ReMaple compat 原生与 Wasm 复跑通过，保留原项目的表扩容方式。
  这里只验证注册，未验证进程退出时执行全部回调。
- 在锁定的 MSVCR71 上检查 5 个导出的参数槽和返回，包含 operator delete 到 free 的直接跳转。
  检查首个普通返回前的栈读取，不推断参数类型或其他运行库的约定。774 条实调记录中声明空白从 13 降到 8。
  87 项单测、双项目清单和全部已记录的签名复核通过。行为覆盖等级未变。

### S11.3、S11.6 ReBF2 启动快照往返

- `python3 -B tests/bf_checkpoint.py ../Battlefield2_Recompile` 在私有临时目录中串行运行。
  当前版和上轮修改退出表前的 fbd3297 分别在 Direct3DCreate9 入口保存 V8 快照，
  随后用当前版本在新进程恢复，均到达预期的 CreateDevice requires WebGPU。退出时删除快照和临时副本。
- 首次复验发现两个 PSAPI 动态导入丢失，后续虚表分配的入口地址偏移 32 字节。
  ReBF2 78b9256 按原顺序和地址恢复动态绑定，另保存模块事件、引用计数、卸载用镜像、配置访问和累计指令数。
  探针恢复与保存使用同一 JS 分发路径。当前格式恢复后完整 CPU 摘要、调用计数、导入表、
  记录和堆顶一致。恢复时核对活动分配与空闲列表，621 个退出表旧块均保留大小及内容，且不再属于活动分配。
- 旧格式缺少这些字段。fbd3297 可恢复到相同停止原因，EIP 仍差 32 字节，导入表不同，
  累计步数、模块事件和配置访问缺少快照前历史。旧格式检查明确限制差异范围，逐字节核对其余 CPU 状态。
  未把旧快照视为完整等价，未验证进入 WebGPU 后的恢复。87 项单测、启动对照及独立分发夹具通过。

### S11.2、S11.4–6 实调接口声明与退出表复验

- ReBF2 56b50b9 用锁定的 i386 Bink 导出名核对 10 个导入的 stdcall 栈字节数，其中 3 个有场景调用。
  修饰名不提供参数类型，解码仍不可用。MSVCRT 的单参数 operator delete 经 Clang i686 MSVC 目标
  编译检查修饰名，并与调度契约匹配。未据此推断 DLL 内部行为。
- ReMaple 本地 e9cfab6 校验两个 __dllonexit 注册与实际参数读取，并核对两条 CreateThread 入口。
  退出表拒绝部分重叠和位于旧分配内部的指针单元。IO 夹具补测 cdecl 线程关闭句柄、退出码为零和创建失败回收。
  原生与 Wasm 的 io、compat 均通过。
- `python3 -B tests/maple_browser.py ../MapleStory_v083_Recompile --exit-table` 仅替换对照组的退出表函数。
  旧版 d299eb5a、新版 7db4d1dd、旧版回放都达到预期离线连接错误，各 12,076,620 条指令，
  fallback 为零，调用计数和 570 条查找无差异。错误分支由独立夹具验证。
- 88 项单测、启动对照、清单和签名复核通过。774 条实调记录声明列空白由 8 降至 0，
  清单生成会拒绝以后缺少声明来源的实调记录。767 项部分验证，7 项行为未验证。
  静态未调用项仍有未知字段，声明列有来源也不等于已逐调用核验堆栈和错误路径。

### S11.5–6 托管资源逐出与 PreLoad

- ReBF2 26c0756 接入 Core 的托管副本生命周期。依据 [PreLoad](https://learn.microsoft.com/en-us/windows/win32/api/d3d9/nf-d3d9-idirect3dresource9-preload)
  和 [EvictManagedResources](https://learn.microsoft.com/en-us/windows/win32/api/d3d9/nf-d3d9-idirect3ddevice9-evictmanagedresources)，
  逐出后保留 CPU 副本，PreLoad 或再次绑定时重建并上传。非托管资源不响应提示。
  实现保留正在绑定、锁定或仅有 GPU 写入结果的资源，不模拟显存压力或自动逐出策略。
- tests/managed_resources.mjs 按 COM 槽调用顶点缓冲区、索引缓冲区、二维纹理。
  验证锁定和设备丢失、替换设备后 Reset、重复提示、隐式恢复、字节内容、引用计数和释放。
  tools/bf_com.py 另核对内嵌模块、方法位置和参数槽。三项由仅 ABI 调整为部分覆盖。
- `python3 -B tests/gpu_browser.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile --managed`
  使用私有 Chrome 和真实 WebGPU，仅为测试设备的缓冲区添加 COPY_SRC。首次尝试在提交上传前回读失败，
  改为等 Present 提交后再用独立编码器读取。复验两次，两个 64 字节缓冲区及 4,096 个像素全部匹配，
  无验证错误。未重跑整局游戏。774 条实调记录中 770 条部分验证，4 条仅有调用边界证据。

### S11.3、S11.6 协作线程的对象唤醒

- ReBF2 `067ff03` 在事件置位、信号量释放、互斥量最终释放和线程退出时保存等待结果。
  线程恢复前重置事件或其他线程轮询均不会撤销已完成的获取。已超时的等待不会消耗迟到的信号。
  同时满足条件时按本调度器登记顺序处理。仅验证 JS 协作调度，未推断 Windows 调度顺序或 ReMaple 行为。
- Core wait、ReBF2 threads 和 kernel_dispatch 通过，内核 55 项共 244 次分发。
  启动对照覆盖 86,756 次直接返回及 10 次恢复，88 项单测通过。回退时配对恢复
  Core `00fcb0d` 与 ReBF2 `26c0756` 的对应文件。

### S11.3、S11.6 ReMaple 对象等待对照

- ReMaple `e9cfab6` 配合 Core 的 `V083_CORE_WAIT`，持有调度权的客户线程置位事件、
  最终释放互斥量或释放信号量时，立即检查相关等待，先处理已到期者。修正错误句柄、
  非法计数和失败时写回旧计数。原有命名信号量、宿主信号、定时器和退出调度仍待复核。
- `RECOMP_KIT_ROOT="$PWD/../MapleStory_v083_Recompile/tools/vendor/recomp-kit" python3 -B tests/maple_kernel.py ../MapleStory_v083_Recompile --wait --browser --compare-wait`
  在私有目录生成内核。原生和 Wasm 分别抽取原版及生成函数，用确定的时钟、线程表和客户内存复现
  置位后立即重置及释放失败写回问题，核对新版的自动和手动事件、等待全部、递归锁、遗弃锁、
  竞争获取、超时、溢出、重复句柄及错误码。另通过 JS/Wasm wait 对照及 88 项单测。
- Chrome 两组均开启 Core TLS，仅切换 WAIT。旧版 `b2116785`、新版 `527d65e5`、旧版回放
  的调用计数、动态解析和里程碑一致，均到达离线连接错误，12,076,685 条指令，fallback=0。
  本次没有重跑音频或四转路线，默认配置和覆盖表保持原状。关闭 V083_CORE_WAIT 即可回退。

### S11.3、S11.6 命名对象与浏览器回归

- ReMaple `e9cfab6` 的可选 WAIT 路径让同名事件、互斥量和信号量返回独立句柄，保留共享状态到最后一次关闭。
  错用 HeapDestroy 或 FindClose 不再删除同步对象。等待多个别名时先确认可消费的信号数，
  经不同句柄置位也会唤醒相关线程。命名映射仍沿用旧路径。回退本次改动可恢复 Core `15f46cf` 的 wait.cmake。
- `tests/maple_kernel.py ../MapleStory_v083_Recompile --wait` 抽取两侧真实 HObj 和调度函数，
  原生及 Wasm 复现旧句柄在关闭后仍可置位，验证新路径跨类型冲突、先关原句柄、重新打开、
  重复关闭、别名等待和最后释放。JS 的 `tests/wait.mjs` 和 `tests/win32.mjs` 及 88 项单测通过。
- 在 ReMaple 执行 `RECOMP_CORE_ROOT="$PWD/../RecompCore" RECOMP_KIT_ROOT="$PWD/tools/vendor/recomp-kit" python3 -B tests/entry_relink.py --browser --core-kernel`。
  私有模块 `ce3c31643d6a9807d943a677874b725b54e13d7ccbd5083c2f9e3e3575fb2ea8` 开启 TLS 和 WAIT，
  沿用构建缓存的 WINMM=OFF。音频冷、热各 6 步，四转各 5 步全部通过，含双向换图和技能 1121000。
  输入文件哈希复核通过。场景只验证行为检查点，尚未逐调用比较寄存器和客户内存。默认开关未改。

### S11.6 ReMaple 离线启动的同步对象逐调用对照

- 在 Core 执行 `RECOMP_KIT_ROOT="$PWD/../MapleStory_v083_Recompile/tools/vendor/recomp-kit" python3 -B tests/maple_kernel.py ../MapleStory_v083_Recompile --wait --browser --compare-wait`。
  ReMaple `e9cfab6` 两端保持 TLS 开启，私有内核切换 WAIT，启动时钟由旧版记录。
  测试只在临时源码中插入探针，回退可还原 Core `1539504` 的测试文件。
- 旧版 `b884a8ac`、新版 `fc0d734b`、旧版回放的导入计数、动态解析和里程碑一致。
  首次校验漏掉大写 DLL 名，随后发现子线程的直接日志不完整。改为退出时集中读取跨线程记录，
  将 22 个入口与导入计数对账。17 次 CreateEvent（A 11、W 6）和 1 次 CreateMutex
  的返回值、通用寄存器、EIP、栈帧、错误码、线程及对象字段一致。两次单对象和两次多对象等待
  在报告时均未返回，已核对线程 ID、TEB、TLS、句柄数组、等待方式和期限标志，不能计作恢复通过。
- 原始记录第 37 项（从 0 起）CreateEvent 入口 EAX 在新版和旧版回放中都与首次旧版不同。
  来源未定位。该值不是栈参数，返回时已被相同的有效句柄覆盖。单独记录这一差异，不宣称入口逐位一致。
  仅当旧版回放在相同位置复现同类差异且紧随其后的返回完全一致才通过行为检查。
  94 项单测通过，含缺失记录、错误线程、栈和句柄数组变动、错误返回及回放差异的反例。

### S11.3、S11.6 等待恢复及入口 EAX 来源

- 接续前项。临时逐指令观测定位到 nmconew 的 0x104afa64，核对导入表和生成的 boot_104a.cpp，
  确认为 GetTickCount，随后把 EAX 存在 [EBP-0x14] 并压入四个零参数，调用 CreateEventW。
  复跑上项命令（旧版 `7b9c780e`、新版 `2103e0b1`）证实来源。只允许来自 0x104afa6a
  返回点的同线程时钟值、保存的局部变量及 0x104afa7b 返回点的入口 EAX 三者相等时单列该输入差异，
  仍要求返回及其他状态匹配。替代此前只看旧版回放差异位置的判断。
- 同一命令追加 `--resume-wait`，仅在临时内核的主线程上增加四次 imports_dispatch。
  临时 CPU 副本使用受保护的 32 字节栈区，核对后恢复原字节。线程进入阻塞后由测试代码置位事件或令期限到达，
  实际调度、消费及返回由原有内核执行。单对象、任一对象、全部对象、超时分别返回 0、1、0、258。
  旧版 `0922ddc1`、新版 `5b303745` 和旧版回放均通过寄存器、返回 PC、ESP、栈及数组内容、错误码和等待状态检查。
  该组含 22 次返回及 4 次原场景未结束等待。未模拟其他工作线程在运行中发信号。95 项单测通过。
  仅改测试，恢复 Core `8f59a62` 的对应文件可回退。

### S11.3、S11.6 浏览器双线程唤醒与退出

- ReMaple `e9cfab6`。在 Core 执行 `RECOMP_KIT_ROOT="$PWD/../MapleStory_v083_Recompile/tools/vendor/recomp-kit" python3 -B tests/maple_kernel.py ../MapleStory_v083_Recompile --wait --browser --compare-wait --peer-wait`。
  仅在临时内核中用 guest_runtime_thread_create 启动一个工作线程，线程体为测试代码。
  通过 imports_dispatch 让工作线程递归获取互斥量两次，再用两个自动重置事件与主线程双向唤醒。
  主线程等待线程退出及互斥量，核对退出清理、退出码 42、WAIT_ABANDONED、接管后的递归计数 1 和最终释放。
  核对 TEB、TLS 地址隔离、LastError、通用寄存器、ESP、返回地址、栈区及句柄数组。
- 首次回放因真实线程启动轮询改变时钟调用数而失败。限测试段用实时钟后，已结束的线程仍在调度表中，
  后续时钟序列仍有差异。现在退出清理并交还调度权后仅移除测试槽，工作线程存储保留至私有 VM 退出。
  两个边界标记及测试段外的时钟输入均严格回放。未修改发布内核。
- 旧版 `8953f614`、新版 `3459b75d` 和旧版回放均通过。新增 5 次等待返回，原有 18 次创建返回和
  4 次阻塞等待不变。仅原有 GetTickCount 输入差异。97 项单测通过。仅覆盖上述线程交错，
  没有穷举调度顺序。移除 --peer-wait 可复跑原场景，回退测试可恢复 Core `7d70354`。

### S11.3、S11.6 ReMaple 新建 Wasm 配置

- ReMaple 本地提交 `506c428` 固定 Core `2e588c3`。安装 Core 后新建 Wasm 配置启用 WAIT 和 WINMM，
  TLS 仍用旧路径。未安装 Core 的独立导出、旧缓存中没有 WAIT 选项的构建及显式关闭的配置保留原路径。
  重链按缓存解析三项布尔值。可通过 `-DV083_CORE_WAIT=OFF` 关闭。若回退整个接入，恢复 ReMaple
  `e9cfab6` 的对应文件并运行 Core `python3 -B tools/install.py ../MapleStory_v083_Recompile` 恢复原固定版本。
- Core `tests/maple_kernel.py ../MapleStory_v083_Recompile --wait --browser --compare-wait --peer-wait --default-wait`
  不传入这三个 CMake 选项，检查新缓存并只在旧版对照中关闭 WAIT。旧版 `9d38ce53`、新版
  `51b10b22`、旧版回放均通过双线程唤醒及退出、导入计数和动态解析检查，仅已确认的时钟输入不同。
- ReMaple `RECOMP_CORE_ROOT="$PWD/../RecompCore" RECOMP_KIT_ROOT="$PWD/tools/vendor/recomp-kit" python3 -B tests/entry_relink.py --browser --fresh-kernel`
  私有 Wasm `d9ee0185469817b034a402603eb4b7479498e028ad5852197c53c816ca93c187` 通过 ABI 检查，
  音频冷、热各 6 步和四转冷、热各 5 步均通过。共享输入哈希一致。安装固定版本后，去掉路径覆盖，
  bootstrap 检查及 13 项 ReMaple 测试通过。Core 97 项单测及 API 清单复核通过。尚未将场景检查视为完整 API 逐调用对照。

### S11.2、S11.3、S11.6 等待实现与逐项清单

- ReMaple `506c428`。Core `python3 -B tools/maple_contracts.py ../MapleStory_v083_Recompile --suite wait`
  在临时目录执行消费端 scheduler.cmake，检查固定版本的等待源码、默认配置、提取器和测试哈希。
  使用真实等待入口读客户句柄数组，比较原版和生成版在原生、Wasm 下的返回值、LastError、句柄数组及线程 ID。
  另断言两版在重置、别名和错误路径上的已知行为差异。完整 Wasm 配置 `tests/maple_kernel.py` 的
  `--wait` 也通过。名称已由夹具解码，未验证字符转换。阻塞在此处只检查登记与信号消费，真实恢复见浏览器记录。
- `api-ledger.csv` 按绑定、调用约定及栈宽度关联 14 个新建 Core Wasm 接口，保留旧套件测试名。
  CreateSemaphoreA、ReleaseSemaphore、ResetEvent、FindClose、HeapDestroy、OpenMutexA 从未验证改为部分验证。
  六项均没有新增场景调用。ReMaple 现有 379 项部分验证、387 项未验证、8 项缺失。
  99 项单测及声明检查通过。回退可恢复 Core `f3bdaf2` 的清单、基线和测试工具，运行时不受影响。

### S11.3 关闭和等待前的类型检查

- ReMaple 本地 `00a1ae9` 固定 Core `3d895f8`。CloseHandle 拒绝堆和查找句柄，
  HeapDestroy 保留进程堆。单对象和多对象等待拒绝堆、查找、模块和映射句柄，
  先验证整个数组，防止等待任一对象时消耗排在无效类型之前的信号。
- wait 夹具原生及 Wasm 通过，覆盖进程堆及私有堆、查找和映射，未测模块句柄和分配块归属。
  复跑上文 --peer-wait --default-wait，旧版 `9d38ce53`、新版 `4e127bfa` 和旧版回放
  均通过双线程及离线启动检查。99 项单测通过。未重跑音频及四转。关闭 WAIT 可回退。

### S11.2–3、S11.6 进程堆和私有堆

- ReBF2 `c043258` 从 Core 读取进程堆标识。过大的请求、跨堆释放、页与堆块混用、
  无效标志和重复释放由 kernel_dispatch 检查。分配失败后保留低地址空间，
  合并空闲块后重新判断保留区边界。guest_heap 覆盖普通和存档模式。
  启动对照通过，内核分发 56 项、254 次调用。未实现 BF2 私有堆。
- ReMaple 固定 Core `ce0b726`。Wasm 可用 `V083_CORE_HEAP=ON`，依赖 WAIT。
  关闭 HEAP 即回退，也是默认值。正式和测试目标均使用带归属标记的内存实现。
  移动时保留标记，释放时清除。销毁只回收所属块。进程堆与 CRT 继续共享。
  `tests/maple_kernel.py ../MapleStory_v083_Recompile --heap` 比较原生与 Wasm，
  验证连续 16 次销毁重用、碎片合并、失败保留、跨堆拒绝和无 WAIT 配置拒绝。
  未覆盖创建容量限制和仅允许原址扩展的标志。
- 追加 `--browser` 对比旧版 `f6d5a6d1`、新版 `9da71e40` 和旧版回放。
  9,420 次调用一致，含 GetProcessHeap 2,180、HeapCreate 5、HeapAlloc 3,903、
  HeapFree 2,440、HeapReAlloc 116、HeapSize 776。逐项检查参数、栈、返回地址、
  线程、LastError 和返回值。启动未调用 HeapDestroy，销毁回收仅有独立测试。
- ReMaple 本地 `c8025e4`，`tests/entry_relink.py --browser --heap-kernel`
  重链 `aae47469`，音频和四转冷、热启动共 22 个检查点通过。Core 103 项单测通过。
  当前 ReBF2 部分验证 474、未验证 750，ReMaple 部分验证 379、未验证 387、缺失 8。

### S11.2、S11.4、S11.6 字节串和整数转换

- ReBF2 `4d347a0` 固定 Core `ce369c6`。strstr、strspn 和 strcspn 按原始字节定位。
  strcpy 和 strcat 写入前验证长度。_strdup 处理分配失败，_strupr 和 _strlwr
  只改变 ASCII 字母。wcstombs 和 mbstowcs 采用单字节 C 区域设置，检查截断、
  查询长度、终止符、越界和 EILSEQ。未覆盖其他代码页。
- strtol、strtoul、_strtoi64、_strtoui64、atoi、atol 使用同一整数转换函数。
  `node tests/crt.mjs` 检查 2 至 36 进制边界。运行
  `python3 -B tests/crt_integer.py ../MapleStory_v083_Recompile` 对比 Core JS
  和套件 crt_strings.cpp 的原生及 Wasm 模板，3,040 组返回位、结束位置和 errno 一致。
  模板测试使用模拟客户内存和寄存器。ReMaple 未改运行时，也未增加场景覆盖。
- ReBF2 的 CRT 分发从 68 项 182 次扩至 88 项 240 次，检查实际 EDX:EAX、
  栈、输出、线程及 errno。八组独立分发均检查非易失通用寄存器和线程。
  启动相对 `bf65766` 仍通过 86,756 次直接返回和 10 次恢复。
  `stack_checked` 保留启动计数，独立测试次数另见 evidence 或 isolated_scope。
  ReBF2 部分验证 484 项、未验证 740 项。未复跑 Oman 场景。
  回退可恢复 ReBF2 `c043258` 的 web/boot.mjs、版本文件及分发测试，
  并恢复 Core `d800481` 的清单、基线和生成工具。

### S11.2、S11.6 离线调用栈及 DLL 导出

- `python3 -B tests/maple_stack.py ../MapleStory_v083_Recompile <新文件>`
  使用临时构建目录和当前启动、NLS、音频、内核及分发代码。旧缓存启动对象没有 S8 报告，
  所以两侧均重编上述单元。基准 `f7c0ac73`、插桩 `6f0cce8d` 和时钟回放均到达
  离线连接错误界面。调用、查询、里程碑一致，fallback 为 0。
- [栈记录](../baselines/maple-stack.json) 各项依次为槽位 argc、进入次数、普通返回次数、
  清栈字节数。argc 255 表示调用方清理参数。136 项共 36,315 次进入，131 项共
  36,308 次返回核对了 ESP、EIP、原返回地址、EBX、EBP、ESI、EDI 和客户线程。
  清单 stack_checked 只计普通返回。两种 Wait 各两次、ExitProcess、RaiseException 和
  __CxxFrameHandler3 各一次未观察到普通返回。未在此报告验证其恢复或展开状态。
  仅覆盖离线启动，未验证不计入 S8 的自由运行路径。
- 从 [347 个修饰名](../baselines/msvc-imports.json) 识别 297 个标量或指针签名，
  为 296 行补充调用约定、栈宽度及返回类型。用 `tools/msvc_signatures.py` 传入两项目路径
  和 `--tool /opt/homebrew/opt/llvm/bin/llvm-undname` 复核。类按值传递、函数指针、
  fastcall 和数据导出仍需其他证据。核对生成的模块表和锁定的 PE 导出表后，
  标注 ReBF2 327 个和 ReMaple 55 个客户导出位置。14 个 COM 导出采用 combaseapi.h
  声明，12 个 Miles 导出只记录 stdcall 和栈总宽度。均未据此提升行为验证等级。
  调用约定空白剩 ReBF2 147 行、ReMaple 49 行。

### S11.4–6 Oman、数学错误及键盘

- ReBF2 `4d347a0` 两轮通过，热启动少观察到 sqrt、GetKeyboardLayout、
  GetKeyboardState、MapVirtualKeyExA 和 ToAsciiEx。无法单凭次数确定原因。
  补充 Shift、Ctrl、Caps Lock、释放和输出边界测试。Core `63c155c` 统一一元
  数学函数的域和范围错误，核对 x87 返回值、下层栈值和 errno，尚未验证 FPU 状态字。
- ReBF2 `fe225f7` [新回放](../baselines/bf-oman-replay.json) 与
  [原回放](../baselines/bf-oman-api.json) 使用同一 Wasm。冷、热各 11 步，
  两轮均覆盖原 434 个接口，五项再次出现。冷启动 114 项、热启动 118 项调用次数不同。
  选图及加载画面摘要与原记录相同，其他画面仅热启动菜单相同。未声明逐帧或逐次等价。
  api_ledger 校验两份报告的路由、Wasm 和接口集合，保留原覆盖矩阵的调用次数。
- 启动对照、94 项 CRT、21 项 User32、113 项单测及声明检查通过。ReBF2 部分验证
  490 项，未验证 734 项。回退可恢复 ReBF2 `4d347a0` 和 Core `488409b` 的相关文件。

### S11.2、S11.5–6 音频及四转的客户调用栈

- ReMaple 本地 `2b612de`，仅临时 Worker 接收栈记录。运行
  `python3 -B tests/maple_game_stack.py ../MapleStory_v083_Recompile <已有空目录>`。
  工具重链五个单元，先核对离线基准与时钟回放，再运行两个隔离世界。
  重试可在新目录后指定 `audio` 或 `fourth-job`，合并前须核对同一 Wasm 和离线报告。
- [音频](../baselines/maple-audio-stack.json) 和 [四转](../baselines/maple-fourth-job-stack.json)
  使用与离线插桩相同的 `6f0cce8d`。冷、热启动各 338 个调用键，调用、解析成功及失败
  的接口集合与对应原回放一致。22 个场景检查点通过，原始帧哈希均与历史记录不同。
  首次四转热启动两次向右按键均无移动包，原因未确定。原条件单独重跑四转，
  两轮均收到方向、位移和技能生效的服务端证据。未放宽移动验证。
- [返回检查矩阵](maple-return-checks.csv) 单独记录本轮计数。每次进入与 S8 计数核对，
  普通返回检查栈平衡、返回地址、EBX、EBP、ESI、EDI 及客户线程。
  每轮有 12 次进入未观察到普通返回，两类等待各 2 次，ExitProcess 1 次、
  ExitThread 2 次、RaiseException 2 次、__CxxFrameHandler3 2 次、__recomp_crt_thread 1 次。
  这些记录不证明等待恢复或异常展开正确。未覆盖自由运行路径和逐次输出内存对照。

### S11.2、S11.4 ReBF2 客户数据、时钟及 x87

- ReBF2 `0daf185` 固定 Core `ed60b1a`。按锁定的 13 个 i386 DLL 复核 685 个导入，
  其中 28 个位于非执行段，含 Python 类型对象、变量和 C++ 虚表。生成模块表有对应导出时
  同时检查 RVA。数据导出不填写调用约定，禁止当作实调函数，不据此推断对象布局。
- 32 位头文件验证增至 1,148 项，含 noreturn、回调指针、_setjmp3 固定前缀、
  _ftime 的 12 字节布局及 ACL 声明。MSVC 修饰名另识别 11 个二级指针或单回调签名。
- 补 _CIcosh、_CIexp、_CIsqrt、_CItanh，核对 x87 栈下层、返回值和错误。
  _ftime、_strdate、_strtime 检查时区、毫秒、年界、闰日、缓冲区保护及截断拒绝。
  独立分发覆盖 104 个 CRT 接口、280 次调用，未验证完整 DST 规则或 FPU 状态字。
  未复跑 Oman，新接入接口在原 Oman 记录中没有调用。
- 四轮游戏合计进入 521,278,784 次，334 个接口的 521,278,736 次普通返回通过检查。
  117 项 Core 单测通过。ReBF2 部分验证 500 项、未验证 724 项，ReMaple 部分验证
  379 项、未验证 387 项、缺失 8 项。排除已识别的 28 个数据导出，仍有 138 行缺少
  调用约定。回退可恢复 Core `ab04550`、ReBF2 `fe225f7` 和本地 ReMaple `c8025e4` 的相关文件。

### S11.2、S11.4 Python、VC71 和 x87 导入

- ReBF2 `3623448` 核对 dice_py.dll 版本及导出类型。用
  [Python 2.3.4 官方源码](https://www.python.org/downloads/release/python-234/)
  的 PC/pyconfig.h 与 Include 头文件验证 38 个函数和 9 个数据对象。
  复核命令为 `python3 -B tools/python_signatures.py ../Battlefield2_Recompile Python-2.3.4.tgz "$MINGW_I686_INCLUDE"`。
  可变参数仅记录固定前缀。另有 27 个 C++ 导入通过修饰名、返回路径清栈量和必要的参数读取检查。
  `tools/boot_evidence.py` 复核固定输入，包括 getloc 共享返回路径。以上静态证据不代表游戏语义已验证。
- 本地 ReMaple `b810d52` 新增 6 个别名。hot 与 registration 原生及 Wasm 测试覆盖
  57 个注册项，以及 x87 操作数顺序、栈保留、异常和转换。用 `tests/maple_stack.py`
  离线对比 1366a859 与 7a6bd35a，136 个槽、36,308 次正常返回与原记录一致，
  7 次未正常返回。新别名仅有隔离测试，未重跑游戏场景。
- Core 120 项单测通过。ReBF2 部分验证 500 项、未验证 724 项，ReMaple 部分验证
  385 项、未验证 381 项、缺失 8 项。排除已识别数据导出后，缺少调用约定的条目从 138 降到 67。
  回退可恢复 Core `5142bed`、ReBF2 `0daf185`、本地 ReMaple `2b612de` 的相关文件。

### S11.2 旧版 CRT 与客户导出

- `tools/legacy_crt.py SPECS MINGW_I686 --nm llvm-nm` 验证 Wine 10.0
  [msvcr71](https://github.com/wine-mirror/wine/blob/wine-10.0/dlls/msvcr71/msvcr71.spec)
  和 [msvcrt](https://github.com/wine-mirror/wine/blob/wine-10.0/dlls/msvcrt/msvcrt.spec)
  的固定摘要，交叉核对 MinGW i686 导入库及 5 个头文件原型。27 个符号涉及本轮 36 行，
  其中 4 行为数据。5 个内部 NLS 函数只记调用约定。swprintf 采用旧式双参数前缀。
- ReBF2 `5a23eae` 提供 i386 返回路径检查。生成 api-ledger 时验证 31 个固定映像导出，
  包括 ijl15、主程序分配器和 NMCO 调用方清栈。栈槽数不能证明参数类型，未据此补写类型或提升覆盖级别。
  缺少调用约定的行从 67 降至 6。getSoundEngine、PcFreeUnusedLibraries、PcInitModule、
  PcTermModule、IsRenderFlash 和 ReleaseFlash 仅证实无清栈的返回，仍需独立声明。
- 126 项 Core 单测和 ReBF2 两项路径测试通过。boot_evidence 复核 99 个接口、86,756 次直接调用、
  10 次恢复。覆盖状态未变。回退可恢复 Core `0abfaee` 和 ReBF2 `3623448` 的相关文件。

### S11.3、S11.6 堆原址调整

- Core `bd34d7b`、本地 ReMaple `4ab732b` 在 V083_CORE_HEAP 路径执行
  [HeapReAlloc](https://learn.microsoft.com/en-us/windows/win32/api/heapapi/nf-heapapi-heaprealloc)
  的 0x10 标志。扩展无法原址完成时在申请新块之前返回零，已有 CRT 调用仍允许移动。
- `tests/maple_kernel.py ../MapleStory_v083_Recompile --heap` 及追加 `--browser` 均通过。
  原生和 Wasm 覆盖进程堆、私有堆、邻块阻挡、对齐余量、合并扩展、清零、缩小和失败保留。
  离线 ec41b364、6a497ec8 及对照回放各 9,420 次堆调用一致，调用频次及解析无差异。
  127 项单测通过。浏览器未单独统计 0x10 的使用次数，未复跑音频及四转。
  创建容量限制仍未覆盖。关闭 V083_CORE_HEAP 可回退，默认保持关闭。
- 更新固定版本后重跑 wait 对照和候选的原生及 Wasm 测试。覆盖表和返回清单再生成无变化。

### S11.3、S11.6 固定私有堆、跨页释放和恢复

- Core `414bdb2` 对 [HeapCreate](https://learn.microsoft.com/en-us/windows/win32/api/heapapi/nf-heapapi-heapcreate)
  非零上限按 4 KiB 向上取整，预留连续区域。分配、合并、扩展及搬移不得跨区，销毁时回收整个区域。
  固定堆拒绝 512 KiB 及以上的单块请求，未模拟 Windows 在此阈值以下的元数据开销。
  可增长堆只检查初始容量是否可用，沿用已提交的共享内存，未模拟独立页提交。
  曾尝试给每个可增长堆也预留独立区域，离线启动 5 次创建参数均为 4096/0，
  与原版出现 7,232 次调用差异，故未采用。保留原始逐项对照标准。
- ReBF2 `513754e` 通过 56 个内核接口的 271 次调用。新增 V8 序列化页状态恢复、
  缺失位图的旧记录、跨页和整区撤销提交、释放后拒绝提交、非法范围不改写数据和进程堆隔离。
  未模拟页保护异常。guest_heap 的 100,000 次分配及存档恢复对照通过。
  boot_evidence 复核 99 个接口、86,756 次直接调用和 10 次恢复。
- ReMaple 本地 `488048e` 固定 Core `414bdb2`。原生和 Wasm 验证固定堆容量、
  零大小请求、相邻堆隔离、移址失败保留、整堆回收及空闲索引一致性。
  `tests/maple_kernel.py ../MapleStory_v083_Recompile --heap --browser` 对比
  ec41b364、a7004556 和原版回放，9,420 次调用逐项一致，额外跟踪私有分配地址、容量和请求大小。
  离线启动只创建可增长堆，固定上限仅在独立夹具验证。
- 在 ReMaple 将 RECOMP_CORE_ROOT 指向 Core、RECOMP_KIT_ROOT 指向项目 tools/vendor/recomp-kit，
  运行 `python3 -B tests/entry_relink.py --browser --heap-kernel`。重链 ee808b83，
  音频及四转冷、热共 22 个检查点通过。wait 两版原生和 Wasm、Core 128 项单测及 win32.mjs 通过。
  V083_CORE_HEAP 默认关闭。回退可恢复 Core `e813afa`、ReBF2 `5a23eae` 和本地 ReMaple `4ab732b`。

### S11.2、S11.3、S11.5–6 新建 Wasm 私有堆默认配置和 OLE 所有权

- 本地 ReMaple `7ac8b35` 的全新 Core Wasm 配置默认启用 HEAP、WAIT 和 WINMM，
  TLS 仍沿用旧路径。旧缓存、独立导出及新建时显式关闭 WAIT 的构建不自动开启 HEAP。
  `tests/test_scheduler_config.py` 和 `tools/s6/test_candidate_build.py` 共 7 项通过。
  回退用 `-DV083_CORE_HEAP=OFF`，已有 HEAP=ON 的缓存若要关闭 WAIT，须同时关闭 HEAP。
- Core `tests/maple_kernel.py ../MapleStory_v083_Recompile --heap` 改用全新默认配置，
  核对正式及测试目标的 memory.cpp、显式关闭的对照和非法组合。两个路径的原生和 Wasm 夹具通过。
  maple-contracts 新增 heap 组，验证固定依赖、两套生成函数体和测试源码，覆盖表关联 7 个接口。
- `tests/maple_game_stack.py` 以同一配置重编内核及内存单元。对照 ee808b83 与上一轮显式启用
  HEAP 的产物一致。检测版 18d7a351 和对照在离线启动中无调用和解析差异，136 个槽与原记录一致。
  音频、四转冷暖共 22 个检查点通过。338 个接口进入 535,356,452 次，其中 535,356,404 次
  正常返回通过栈、寄存器和线程校验。其余 48 次符合既有等待、退出、线程入口和异常清单。
  maple-return-checks 记录本轮实测次数，api-ledger 的场景频次继续采用原有未插桩记录。
- 本地 ReMaple `82bb414` 的 hot 原生及 Wasm 检查 BSTR 嵌入零、别名重分配、
  二维 SAFEARRAY 负下界、深拷贝和锁定释放。GetErrorInfo 仅验证空槽，仍未验证错误对象存储。
  ReBF2 `a1fb31c` 增加 11 次 VariantInit 和 VariantClear 调用，检查 DirectInput 最后释放时
  描述符已清空、BYREF 不转移所有权及非法输入不改写。启动 99 项对照及 Core 129 项单测通过。
  ReMaple 部分验证 387 项、未验证 379 项、缺失 8 项。整组回退可恢复 Core `6d4c2c8`、
  ReBF2 `513754e` 和本地 ReMaple `488048e` 对应文件。

### S11.2、S11.5–6 生成版 OLE、回调重入和字符串边界

- 本地 ReMaple `4c8e14d` 注册 SysAllocString 和 SafeArrayDestroy。Core 直接核对生成的
  OLE 注册表、入口策略、参数数目和固定版套件原有绑定。hot 夹具改为编译实际生成代码，
  上节的基础库夹具未覆盖项目添加的接口引用回调。VARIANT 持有接口时，先验证方法再清空描述符，
  然后调用 Release，保留重入期间写入的新值。AddRef 后续失败使用保存的对象地址回滚。
  夹具模拟客户回调，不证明真实客户代码可跨线程展开。
- 借用 WZ 字符串可以读取但不得由套件释放。对自有 BSTR 同时检查分配大小、字节长度和终止符。
  Core `be8eefd` 和 ReBF2 `9bf8f1b` 拒绝不完整的 UTF-16 终止符，保留描述符及其所有权。
  运行 `python3 -B tests/variant_parity.py ../MapleStory_v083_Recompile`，
  69 组原生、Wasm、JS 对照通过。JS 单独验证严格分配策略，再为借用样本提供显式范围。
  同宽有符号和无符号转换保留位模式，负 I2 转 UI4 验证溢出，参照
  [Wine VariantChangeType 转换分支](https://github.com/wine-mirror/wine/blob/master/dlls/oleaut32/variant.c#L206-L216)。
- `tests/maple_game_stack.py` 增加生成的 oleaut32.cpp 和来源摘要。修复后的对照 957adbbb、
  检测版 212d8cfe 离线调用与查找一致。音频及四转冷暖 22 个检查点、338 个接口，
  541,528,413 次进入和 541,528,365 次正常返回通过校验。新增两个入口仅有独立证据，
  ReMaple 部分验证 389 项、未验证 377 项、缺失 8 项。CreateErrorInfo 和 SetErrorInfo
  仍未验证，GetErrorInfo 只测空槽。130 项单测、win32.mjs 和 ReBF2 启动对照通过。
- `tools/game_calls.py` 阿曼湾冷暖两轮各 11 步、434 个接口，与原版集合一致，
  每轮均有 29 次 VariantClear 和 28 次 VariantInit。冷、热各有 113 和 120 项频次不同，
  仅选图及加载的 4 张画面摘要与原记录相同，不保证逐帧一致。回退可恢复 Core `6dd536e`、
  ReBF2 `a1fb31c` 与本地 ReMaple `82bb414` 的相关文件。

### S11.2、S11.4–6 错误对象与客户虚表

- 本地 ReMaple `0ec101c` 接入 Core `runtime/error-info.inc`，生成时注入 OLE 实现。
  清单校验生成代码与 Core 一致，核对三个入口、线程退出钩子和方法放行规则。
  [SetErrorInfo](https://learn.microsoft.com/en-us/windows/win32/api/oleauto/nf-oleauto-seterrorinfo)
  持有客户线程的引用，替换时释放前一个引用。
  [GetErrorInfo](https://learn.microsoft.com/en-us/windows/win32/api/oleauto/nf-oleauto-geterrorinfo)
  一次性转交该引用。按客户线程 ID 隔离，未实现纤程或跨单元代理。
  hot 原生及 Wasm 夹具用模拟线程和外部对象验证共用身份、8 个虚表槽、GUID、帮助上下文、
  三项 BSTR 复制、分配失败、重复替换、Release 重入和退出清理。三个入口没有实机场景调用。
  生成版 VARIANT 和 SetErrorInfo 可能回调客户 IUnknown，按名称和序号标记。
- ReBF2 `6db871c`、`39014e9` 的 `tests/system_dispatch.mjs` 经链接的客户栈核对 41 个入口、
  129 次调用。新增嵌套 STA、DxDiag 提供方及四个容器、UI4 与 BSTR 属性、D3D9 适配器、
  离线注册表和画刷句柄。DxDiag 仅比较 GUID 首字，适配器数据为模拟值。离线查询和关闭
  注册表键只核对固定失败路径，画刷在测试中手动清理，DeleteObject 仍缺失。
  未改 ReBF2 运行时，沿用上次阿曼湾记录。启动复验覆盖 99 个接口、86,756 次直接返回和 10 次恢复。
- ReMaple `tests/maple_game_stack.py` 对照版 41b5ea8b 和检测版 4f5e2a8f 的离线调用、
  解析及栈统计一致。音频、四转冷暖 22 个检查点覆盖 338 个接口，535,622,139 次进入、
  535,622,091 次正常返回，48 次差额符合既有退出、等待和异常记录。69 组 VARIANT 三端对照、
  131 项单测和 win32.mjs 通过。ReMaple 部分验证 392、未验证 374、缺失 8。
  ReBF2 的 434 个实调接口中，缺少单独行为范围记录的从 76 降到 58，仍需补足 L2。
  回退可按文件恢复 Core `953792e`、ReBF2 `9bf8f1b` 和本地 ReMaple `4c8e14d`。

### S11.2–6 ReBF2 实调范围与代码页对照

- ReBF2 `3727819` 固定 Core `0234655`。`tools/boot_evidence.py` 启动 99 个接口、
  86,756 次直接返回和 10 次恢复。链接测试新增 43 个入口。Kernel32 78 个、CRT 117 个、
  User32 28 个、系统组 42 个，分别调用 336、319、102、130 次。检查了中文目录及枚举、
  无效句柄、模拟时钟回绕、线程时间、模块解析、x87 舍入、CRT 初始化顺序、流偏移和窗口状态。
  模拟回调仅验证调用顺序和栈，未在这里运行客户初始化函数体。
- 原缺少单独行为记录的 58 个 ReBF2 实调项已逐一关联测试，将另 29 项通用说明换成实际断言范围。
  `tools/api_ledger.py` 拒绝缺少检查范围的实调项及没有明确说明的分派测试。
  434 个 ReBF2 实调项中 430 个部分验证，4 个仅检查 ABI 或不可用结果
  （两个 VoIP 方法、Bink 声音系统和 Novint AttachApplication）。340 个 ReMaple 实调项部分验证。
  固定返回、虚拟句柄、模拟资源及未覆盖的回调不能据此认定为 L2 完成。
- 共享 `coreConvertText` 接入 ReBF2，覆盖 1252、437、850 和 UTF-8，默认 ANSI 为 1252，
  默认 OEM 按项目分别为 437 和 850。参考
  [MultiByteToWideChar](https://learn.microsoft.com/en-us/windows/win32/api/stringapiset/nf-stringapiset-multibytetowidechar)
  和 [WideCharToMultiByte](https://learn.microsoft.com/en-us/windows/win32/api/stringapiset/nf-stringapiset-widechartomultibyte)
  处理计数、终止符和 UTF-8 严格模式。未实现完整最佳匹配、组合字符和其他代码页。
  `python3 -B tests/text_parity.py ../MapleStory_v083_Recompile` 的 72 组原生、Wasm、JS
  对照检查共同支持的单字节页、返回值、LastError、替代标志和目标内存，含 XP 默认 ANSI
  短缓冲区的前缀写入。UTF-8 另由 JS 与客户分派测试验证。69 组 VARIANT、win32.mjs、
  133 项单测及固定版本同步检查通过。
- 修正短缓冲区前的阿曼湾两轮均完成 11 步，各观察到 430 项。相对原回放，两轮都未观察到
  GetKeyboardLayout、GetKeyboardState、MapVirtualKeyExA 和 ToAsciiEx。冷、热分别有 114、
  116 项共同接口的调用次数不同。`round_differences` 分开列出缺失、新增、次数差及相同画面，
  `compare_rounds` 仍要求两轮的接口集合逐一匹配。
- 最终运行时首轮 22 个检查点完成，冷启动 434 个接口、热启动 430 个，同样四个键盘接口
  仅热启动缺席。共同接口频次差分别为 114、120 项。与前一版本相比，MultiByteToWideChar
  冷暖分别保持 5,298 和 5,306 次，WideCharToMultiByte 分别保持 813 和 825 次。
  ReBF2 `9dc16c9` 加入四个入口的组合调用，覆盖 Shift 和 W 交替释放、短按 Escape、
  失焦清空按键和队列及恢复焦点。该测试不证明实际游戏在每轮都进入此路径。
- 最终运行时的[第一组记录](../baselines/bf-oman-text-1.json)和[第二组记录](../baselines/bf-oman-text-2.json)
  均独立保存。第二组 22 个检查点通过，冷启动 434 项、热启动 429 项，热启动除上述四项外
  还少 sqrt。频次差 113 和 117 项，字符转换次数与第一组完全相同。两组各有选图及加载
  共 4 张画面摘要与原记录相同。与历史 `4d347a0` 相似，原因未定。未替换原有完整回放，
  不能用旧版清单通过证明本版热启动调用集合一致。S11.6 保持开放。
  回退可按文件恢复 ReBF2 `39014e9` 的运行时、测试和固定版本，并重装对应 Core，
  Core 相关文件可恢复至 `883c2c8`。

### S11.2、S11.5–6 阿曼湾按键投递与调用来源

- ReBF2 `ad6b2ff` 新增可选观测。Core 目录执行
  `python3 -B tools/game_calls.py ../Battlefield2_Recompile <新文件> --input`。
  只在独立临时副本记录场景按键、DirectInput 读取、Win32 消息、四项字符翻译和 sqrt 返回地址。
  `--sync-input` 另在脚本按下和释放按键的帧等待 DOM 事件发送确认。默认路径保留原调度。
  两种模式在写出证据后检查 W 按下与释放均被消费，拒绝只预览、重复序号或松开后才读取按下事件。
- [正常调度观测](../baselines/bf-oman-input.json) 冷暖各 11 步和 434 项，接口集合与原记录一致。
  两轮均在第 495 帧收到加入游戏的 Escape，496 帧消费按下并调用四项键盘接口，
  MapVirtualKeyExA 输入扫描码 1，ToAsciiEx 输入虚拟键 27。W 按下和释放分别在 795 和 825 帧
  送达，796 和 826 帧消费。第二次 Escape 在 856 帧读到，随后才出现来自
  `dice_py.dll+0xbd10d` 的 sqrt，冷暖各 8、12 次。两个键盘队列各写入和读取 8 项，无丢弃。
  共同接口频次不同 114、117 项。记录说明本次调用发生在哪个阶段，不能反推历史缺失的原因。
- 清单独立核验带观测的记录，保留无观测的完整回放及两组调用差异。校验输入队列、消息、
  入口次数和模块归属。在 ReBF2 运行 `node tests/input.mjs` 及 `python3 -B tests/scene_input.py`，
  覆盖短按、重复按下、16/20 字节记录、部分读取、预览、覆盖最旧事件和失焦后重新获取。
- [等待 DOM 确认](../baselines/bf-oman-input-sync.json) 使用 `--sync-input`。冷暖两轮均在
  495 帧按下、496 帧松开首次 Escape，DirectInput 分别在 496 和 497 帧才读到按下和释放，
  顺序均为先松键、后读按下。冷暖的键盘队列都写入和读取 8 项，未丢弃。两轮都只覆盖 430 项，
  缺失的恰好是上述四个翻译接口。W 在按下和松开的当帧即被读取。此时冷启动的 sqrt
  最早在第 836 帧出现，早于暂停输入，说明正常调度记录的阶段不能推广到所有运行。
- 两份证据表明，首次 Escape 在 DirectInput 消费按下事件时是否仍按住，与四个键盘入口
  是否被调用相关。队列本身没有漏记。同步对照缺少接口，不能作为完整回放验收。
  另试过等读到首次 Escape 后再松开。冷启动返回菜单，热启动在加载阶段超过 8,400 帧未进入部署，
  已终止并撤销该实验，未取得完整双轮证据。保留短按和默认调度。尚未证明能稳定复现
  全部调用，sqrt 的频次变化也未解决。回退可恢复 ReBF2 `9dc16c9`、Core `e0c87b7` 对应文件。

### S11.2、S11.3、S11.5–6 内存 DC 与 GDI 资源

- ReBF2 `ade316f` 固定 Core `588e50c`。18 个 GDI 入口经实际客户导入表调用。
  原画刷测试改用 DeleteObject，去掉手工删句柄。新增 17 个部分验证接口，ReBF2 合计
  部分验证 517、未验证 707。系统分派组 59 项、241 次调用，启动仍通过 99 个接口、
  86,756 次直接返回和 10 次恢复。正常游戏路线此前仅观察到 CreateSolidBrush。
- 按 [SelectObject](https://learn.microsoft.com/en-us/windows/win32/api/wingdi/nf-wingdi-selectobject)
  和 [DeleteObject](https://learn.microsoft.com/en-us/windows/win32/api/wingdi/nf-wingdi-deleteobject)
  的选择与释放规则，位图不能同时选入两个内存 DC。画刷、字体可以共享，已选入的自有对象
  拒绝删除。删除 DC 后仍需分别释放自有对象。ReMaple 当前套件会删除被选中的位图并解除选择，
  本轮没有更改该路径。字体仅保存 LOGFONT，未实现字形绘制。映射模式仅存取状态。
  不支持屏幕 DC、文件映射、调色板或压缩位图。
- `python3 -B tests/gdi_parity.py ../MapleStory_v083_Recompile` 对照 96 组原生、Wasm、JS
  内存布局。24/32 位、正负高度、6 种宽度和 4 种输出容量，分别检查像素指针与分配结果，
  再归一化指针比较 BITMAP、DIBSECTION 和尾部保护字节。未涵盖删除选中对象和字体编码差异。
  另测分配失败、无效尺寸、状态克隆、选择关系和重复释放。复跑 72 组代码页、69 组 VARIANT、
  138 项单测、win32.mjs 和固定版本同步检查通过。
- [GDI 版正常调度回放](../baselines/bf-oman-gdi.json) 冷暖 22 个检查点完成。只有
  CreateSolidBrush 各调用一次。冷启动第 497 帧一起读到首次 Escape 的按下与释放，覆盖 430 项，
  少前述四个键盘入口。热启动第 496、498 帧分别读到按下与释放，覆盖 434 项。
  两轮均未丢弃队列输入，W 读取在 796、826 帧。共同接口调用频次不同 113、120 项。
  对照原回放画面摘要，冷启动选图、加载、断开和热启动选图、加载相同。未通过完整双轮集合验收。
  回退可恢复 ReBF2 `ad6b2ff` 相关文件并重装固定版本，Core 回到 `fb5f086` 的相关文件。

### S11.3–6 客户临时文件、环境和进程

- Core `941a462`、ReBF2 `cbb2811`。仅在客户文件系统独占创建空文件，显式编号只生成名字。
  覆盖 A/W 重名、缺目录、零长度、无效输出不留文件、TMP 优先级、单次环境展开、
  计算机名长度和进程时间输出。A 路径沿用 UTF-8，字符串排序只测 ASCII。
  系统消息只测缺表错误，异常过滤器只测当前 TEB 存取，进程时间使用模拟时钟。
  94 个内核入口共 392 次调度，新增 13 个部分验证及 3 个仅 ABI 入口。
- ReMaple 本地 `84bed5a` 的原生和 Wasm 夹具增加 8 个入口，覆盖命令行、环境块、
  临时路径、分配失败、释放、写范围和字符串长度。GetTempPathW、lstrlenW 仅验证 kit。
  两端部分验证为 530、398 项。138 项单测、启动 99 个接口和版本同步检查通过。
- [Oman 双轮功能回放](../baselines/bf-oman-temp.json) 共 22 个检查点。冷暖各读到 8 个键盘事件，
  无丢弃，首次 Escape 在 496、498 帧分开读取。冷启动覆盖 433 项，缺 MSVCR71.dll!sqrt，
  热启动 434 项齐全。共同接口频次变化 113、120 项。选图和加载两处画面摘要均与原基线一致。
  保留原验收基线，双轮集合尚未稳定。回退可恢复 ReBF2 `ade316f` 对应文件并重装固定版本，
  Core 对应文件回到 `28f06a4`，ReMaple 测试回到 `0ec101c`。

### S11.2–6 逐页提交、环境快照、回调和异常展开

- Core `32dedb5`、ReBF2 `91fee1d`、本地 ReMaple `fc6f9ef`。
  ReMaple 的 `-DV083_CORE_VM=ON` 在 Wasm 配置中替换 VirtualAlloc 和 VirtualFree，
  使用 64 KiB 对齐的保留区域和 4 KiB 页。支持 PAGE_READWRITE，首次提交清零、重复提交保留、
  部分撤销、整块释放。不能模拟页访问异常。VirtualQuery 仍按映像和内存区间回答，
  VirtualProtect 只返回固定旧保护值，所以 VM 保持默认关闭。缓存、单独启用和关闭回退均已测试。
- 运行 `python3 -B tools/maple_contracts.py ../MapleStory_v083_Recompile --suite vm`
  和 `node tests/vm_parity.mjs | node ../Battlefield2_Recompile/tests/vm_dispatch.mjs`。
  共用 130 次分配或提交和 126 次释放或撤销，包含跨页、越界、整数溢出和重复释放。
  核对相对地址、返回值、LastError、页位图及逐字节内容。ReBF2 另核对栈、寄存器和线程。
  ReMaple 原生和 Wasm 夹具均从配置生成的处理器及私有堆提取，清单要求两端输入摘要相同。
- 更正上一轮环境证据。旧 kit 夹具验证缓存地址，实际构建的公开入口按次分配独立快照。
  environment 组从新建配置核对注册及实现，验证 A/W 生命周期、错误宽度、内部地址、重复释放、
  耗尽和恢复。io 组增加宽字符查找、文件尾短读、私有副本截断、嵌套挂起、自挂起和退出。
  模拟让出执行权时关闭线程句柄后，GetExitCodeThread 拒绝继续写入。未放开启动限制。
- i686 头文件核对 1,150 项声明，补齐两个 qsort 原型。registration 组经 VC71 别名调用
  实际 qsort，比较器在排序过程中再次排序独立数组。seh 组从嵌套异常进入 RtlUnwind，
  验证调用方记录和新建记录、目标检查点、longjmp 及记录释放。unwind 组在两个 VC8 帧间插入
  两个普通 SEH 清理帧，检查上下文、析构和落点。回调和调度使用测试替身，未证明跨线程展开。
- 默认配置重跑 `tests/maple_stack.py`，两份 Wasm 哈希及 136 个槽位、36,308 次正常返回不变。
  离线新旧 VM 配置都先保留 1 MiB，再提交 32 KiB。实测两次返回均为 0x01020000。
  回退可关闭 VM，或恢复 ReMaple `84bed5a` 对应文件并重装固定版本，ReBF2 测试恢复到
  `cbb2811`，Core 相关文件恢复到 `39b3f14`。
- `python3 -B tests/maple_vm_browser.py ../MapleStory_v083_Recompile <新报告路径>`
  生成[双版本回放记录](../baselines/maple-vm.json)。音频和四转各跑默认、候选的冷暖场景，
  每个版本通过 22 个检查点。各组 VirtualAlloc 记录及调用、解析和缺失接口集合一致。
  音频冷暖分别有 82、78 项调用次数不同，四转为 94、94 项。22 对画面哈希均不同，
  暂不能确认画面等价。场景中未观察到 VirtualFree。保留默认路径与原验收基线。

### S11.2–6 私有页属性、全局内存和剪贴板

- 两个项目固定 Core `0134875`，ReBF2 `5c63175`，ReMaple `72ea848`。
  ReMaple 默认关闭 `V083_CORE_VM`。开启后两个构建目标均生成宽接口实现。
  VirtualQuery 按提交状态与保护属性划分连续区间。VirtualProtect 先检查完整范围，
  再写入保护属性并返回首页原值。重复提交保留原值，撤销提交清除属性。
  只模拟私有保留区的元数据，未强制拦截 Wasm 读写。原 256 项之外增加 76 项页属性检查，
  Native、Wasm 与 JS 分别验证。ReBF2 直接测试保存恢复，未将两个未导入的接口计作分发覆盖。
- ReBF2 在客户进程内处理 CF_TEXT，不访问宿主剪贴板。测到 9 个链接接口共 27 次调用，
  GlobalFree 仅做 JS 测试。内核分发 94 项 394 次，系统分发 68 项 268 次。
  ReMaple 复核 10 个最终注册函数与 IO 行为，并检查来源、参数、重复注册与调用约定。
- [接口清单](api-ledger.csv) 中 ReBF2 部分验证 539 项，未验证 685 项。
  有调用记录的 434 项中 430 项部分验证。语音初始化及更新、BinkSetSoundSystem、
  触觉设备连接仅验证 ABI 和固定返回值。ReMaple 部分验证 417 项，未验证 349 项，缺失 8 项。
  实测调用的 340 项均部分验证。动态查找与实际调用分开统计。
- 如需回退，恢复 Core `35cd338`、ReBF2 `91fee1d`、ReMaple `fc6f9ef` 的对应文件，
  并按项目各自的版本固定文件重装。
- 更新[双版本回放记录](../baselines/maple-vm.json)。音频和四转冷暖启动合计 44 个检查点通过。
  两版 VirtualAlloc 记录及调用、解析、缺失集合一致。调用次数变化分别为音频 83、79 项，
  四转 93、95 项。22 对帧哈希仅音频暖启动的 field 一致，画面等价性仍未确认。
  回放未验证保护页访问异常。报告校验增加 32 位地址回绕与调用计数一致性检查。

### S11.2–6 ReBF2 注册表、内存探测与两个 CRT

- 相对 Core `c8f362e` 和 ReBF2 `5c63175`，新增部分验证 40 项。ReBF2 共 579 项部分验证、
  645 项未验证。ReMaple 未切换运行时，仍有 417 项部分验证、349 项未验证、8 项缺失。
- IsBadReadPtr、IsBadWritePtr 检查空区间、线性内存边界及跨保留页的读写权限。普通内存
  无逐页映射信息。IsDBCSLeadByte 覆盖 1252 的 256 个字节。内核分发 97 项 674 次。
- HKCU 仅在进程内创建和修改 ANSI 子键，支持默认值、REG_SZ、REG_DWORD、REG_BINARY，
  键名仅折叠 ASCII 大小写。键表随诊断快照保存，旧快照初始化为空。HKLM 保留原安装信息只读路径。
  覆盖[创建和重开](https://learn.microsoft.com/en-us/windows/win32/api/winreg/nf-winreg-regcreatekeyexa)、
  [写入权限](https://learn.microsoft.com/en-us/windows/win32/api/winreg/nf-winreg-regsetvalueexa)、
  [大小查询与短缓冲区](https://learn.microsoft.com/en-us/windows/win32/api/winreg/nf-winreg-regqueryvalueexa)、
  关闭和无效句柄。未模拟完整 Windows ACL、持久化和跨进程共享。系统分发 70 项 295 次。
- CRT 分发 150 项 527 次。覆盖旧版与 VC71 的浮点返回、字符分类、分配失败、流操作与错误状态。
  宽字符分类限 C 区域的 ASCII 范围，未核对所有数学错误的 errno。fread 的 JS 与 Wasm
  路径均检查无效流和目标溢出。55 项共 340 次对照。启动逐调用复核 99 项，直接返回 86,756 次、
  恢复返回 10 次。复跑 Core 单测、node tests/win32.mjs 及 ReBF2 的 files、installation、input 测试。
- 用 `tools/game_calls.py` 的 `--input` 采集[单人回放](../baselines/bf-oman-registry.json)。
  冷暖各通过 11 个检查点。每轮 RegOpenKeyA 5 次、RegOpenKeyExA 8 次、fopen 206 次、
  fclose 36 次、fread 3,884,188 次、fputs 与 fwrite 各 4 次，均与原记录一致。新增写入路径
  仅经隔离测试。冷启动接口集合一致，暖启动少 GetKeyboardLayout、GetKeyboardState、
  MapVirtualKeyExA 和 ToAsciiEx。首次 Escape 冷启动读到按下后才释放，暖启动在读取前释放。
  两轮各收发 8 条键盘记录且无丢弃。两轮均有 114 项频次不同，仅选图及加载画面哈希相同。
  清单生成时独立复核这组差异，保留原完整验收基线。回退时恢复本节开头两版并重装项目固定版本。

### S11.2–6 VC71 文件、时间和窗口状态

- ReBF2 `1ca2f01` 固定 Core `3adbce4`。新增 29 项 VC71 和 7 项 User32 部分验证。
  ReBF2 共 615 项部分验证、609 项未验证。User32 尚余 MessageBoxA。ReMaple 未更改版本。
  回退可恢复 ReBF2 `10f9285`、Core `7657e5a` 对应文件，再安装原固定版本。
- CRT 分发 179 项 741 次。检查 EDX:EAX、x87、errno、整数溢出、ASCII 分类、64 位
  文件定位、二进制宽字符读写、创建目录、重命名和删除。文件位置限 JS 安全整数，
  ungetwc 仅支持回退相同单元。校验 GMT 和本地时间复用、闰日、按线程分配及退出释放。
  使用 32 位 time_t，mktime 暂未支持显式 tm_isdst 覆盖。
  `python3 -B tests/crt_integer.py ../MapleStory_v083_Recompile` 直接提取套件整数模板并检查
  _atoi64、_wtoi64 注册，Native、Wasm 分别与 JS 对照 4,224 次，含 UTF-16 非 ASCII 终止符。
- User32 分发 35 项 147 次。验证 [WINDOWINFO](https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-windowinfo)
  的 60 字节布局、客户区、样式、焦点、窗口过程替换和 WM_QUIT 过滤。DestroyWindow 不再删除
  其他类型的句柄。固定虚拟桌面及版本字段，未实现完整销毁及焦点回调。SendInput 仅向客户
  队列投递支持的按键和扫描码，不访问系统输入，不支持鼠标和 Unicode 数据包。
- `python3 -B tools/compare_dispatch.py ../Battlefield2_Recompile` 使用旧版提交中的同一组
  夹具和同一 Wasm，分别运行旧版和当前 web 目录。[八组对照](../baselines/bf-dispatch-window.json)
  共 1,799 次调用，参数槽位、计数和夹具采集的轨迹摘要一致。新增接口由新版夹具单独验证。
  启动复验 99 项，86,756 次直接返回、10 次恢复返回。保留 55 项 340 次 JS/Wasm 对照。
- `tools/game_calls.py` 使用 `--input` 采集[窗口回放](../baselines/bf-oman-window.json)。
  冷暖合计 22 个检查点，创建、焦点查询、前台切换、定位、显示及更新窗口的调用次数均与基线一致。
  冷启动首次 Escape 先释放再读取，缺 GetKeyboardLayout、GetKeyboardState、MapVirtualKeyExA、
  ToAsciiEx。暖启动先读取，接口集合完整。两轮各收发 8 条按键记录，无丢弃。频次不同分别
  112 和 116 项，两轮仅选图和加载画面哈希一致。保留完整回放验收门槛。

### S11.2、S11.5–6 ReMaple 输入注册与窗口行为

- ReMaple 本地 `3aab06d` 保留现有运行时和固定版本。在 Core 运行
  `python3 -B -c "from pathlib import Path; from tools.maple_contracts import run; print(run(Path('../MapleStory_v083_Recompile').resolve(),'input'))"`。
  Native 和 Wasm 均通过。检查套件 User32 源码一致性、参数槽位、注册来源和栈指针。
  12 个窗口接口覆盖父子窗口坐标、动态显示尺寸、主窗口句柄、光标和绘制结构。
  DC 后端与显示模式由夹具模拟，不验证真实绘制。SetFocus 仅查询已存在窗口并返回主窗口。
- 测试提取浏览器输入法注册表，捕获 16 个条目，经函数指针验证开关状态、转换状态、
  结果字符串、候选窗口和组合窗口。未测试 SDL 输入框定位。ImmGetCandidateListA 固定返回零，
  仍未验证。ReMaple 新增 18 项部分验证，共 435 项，未验证 331 项，缺失 8 项。
  不将动态解析视为实际调用。回退可恢复 ReMaple `72ea848` 和 Core `43b9dd6` 的对应文件。
- ReMaple 的 test_boundary、test_bindings 共 6 项通过。额外检查的历史 S8 test_contract_matrix
  因 module-closure.json 的注册输入与当前版本不符而未通过。隔离提取改动前 `72ea848`
  同样出现 8 项失败、1 项错误，报告对应的 `ef0e074` 全部 9 项通过。未改写历史报告。

### S11.2–6 只读文件视图及离线 Winsock

Core `b561abf`，ReBF2 `b7d1c63`，ReMaple 本地夹具 `1c4139d`。回退对应文件至
Core `0b5714d`、ReBF2 `1ca2f01`（含固定版本）和 ReMaple `3aab06d`。

- [MapViewOfFile](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-mapviewoffile)
  只支持未命名只读映射。两端共用 tests/mapping_cases.json 的 22 组参数，7 组成功。
  ReBF2 客户分发与 ReMaple 原生、Wasm 夹具分别核对范围、64 KiB 对齐、读取内容及错误码。
  ReBF2 另查关闭句柄后的视图寿命、重复释放及 MEM_MAPPED。Node 单测检查合成的 4 GiB
  偏移、短读、分配失败、异常清理及序列化后视图对文件的引用。视图是独立副本，直接
  Wasm 写入无法由页元数据阻止，不保证跨视图同步。未验证恢复后文件系统对象的身份。
- [connect](https://learn.microsoft.com/en-us/windows/win32/api/winsock2/nf-winsock2-connect)
  限离线 UDP 回环。验证收发、来源过滤、断开、单向关闭和线程独立缓冲区。协议及服务
  查询仅支持固定表。ws2_32 与 wsock32 合计 62 个导入、251 次调用，核对共同接口参数宽度。
  两套 accept 和 listen 只检查失败及栈平衡，仍计未验证。不支持 TCP，未连接外部服务。
- 运行 `python3 -B tools/compare_dispatch.py ../Battlefield2_Recompile`，以 ReBF2
  `1ca2f01` 的 8 组夹具和相同 Wasm 对照新旧主机，[2,058 次调用的报告](../baselines/bf-dispatch-mapping.json)一致。
  新用例另由 tools/boot_evidence.py 验证，Kernel32 100 项 783 次，固定启动 99 个接口
  共 86,766 次直接及恢复调用。复跑 tools/api_ledger.py 后 ReBF2 部分验证 652 项
  （新增 37），未验证 572 项。ReMaple 仍为 435 项部分验证、331 项未验证、8 项缺失。
  Core Python 测试 160 项通过。ReMaple 仅改测试，未变更运行时或重写历史 S8 报告。
- `tools/game_calls.py --input` 的[离线回放](../baselines/bf-oman-mapping.json)通过冷暖
  22 个检查点。与 bf-oman-api.json 相同 Wasm，两轮各 434 个调用键，均无增减。
  键盘各投递和读取 8 条，无丢弃。各轮实际调用 WS2_32 的 19 项，未触发旧版表或文件映射。
  两轮分别有 113、120 项频次变化，包括 select、recvfrom 和错误码存取。两轮均仅选图和
  加载画面摘要与基线相同，未证明全场景逐调用或像素一致。S11.6 保持开放。

### S11.2–6 标准句柄、控制台和外部输入等待

Core `04741c6`，ReBF2 `91842ec`。回退至 Core `766fa2d` 和 ReBF2 `b7d1c63` 的对应文件及固定版本。

- ReBF2 在客户进程内维护标准输入、输出和错误句柄。输出和错误共享字节屏幕及模式。
  测试分配、重复分配、[释放](https://learn.microsoft.com/en-us/windows/console/freeconsole)、
  重建、旧句柄、标题、[相对窗口坐标](https://learn.microsoft.com/en-us/windows/console/setconsolewindowinfo)、
  光标跟随、调整尺寸、跨行写入、截断及 WriteFile 滚屏。序列化往返验证共享状态及队列。
- [ReadConsoleInputA](https://learn.microsoft.com/en-us/windows/console/readconsoleinput)
  在队列为空时挂起客户线程。按下和松开各产生一条 20 字节记录。另一线程关闭输入时，
  等待方收到错误 6，关闭方 LastError 保持不变。只测试客户键盘事件，未连接主机终端。
  初始屏幕 80×25，最多 4,194,304 格，队列最多 4,096 条。代码页固定 1252，按键字符
  限 ASCII，未支持控制事件回调、鼠标记录、可见控制台窗口或 ReadFile 行编辑。
- 在 Core 执行 `python3 -B tools/compare_dispatch.py ../Battlefield2_Recompile`。
  旧夹具现接收全部 22 组映射输入，先核对 Core `766fa2d` 冻结的 8 组报告摘要，
  再用相同夹具和 Wasm 核对新主机。[2,345 次调用一致](../baselines/bf-dispatch-console.json)。
  新版 Kernel32 109 项 827 次，启动对照 99 项共 86,766 次。ReBF2 部分验证增至
  662 项，未验证 562 项。Core Python 161 项、Node win32、ReBF2 input、threads、
  files、offline 和固定版本检查通过。本轮没有重新采集浏览器场景或修改 ReMaple。

### S11.2、S11.4–6 英语区域设置与隔离测试的声明检查

Core `6ac6885`，ReBF2 `cad527b`，ReMaple 本地 `f5990d5`。回退对应文件至 Core
`38e89ea`、ReBF2 `91842ec`（含固定版本）和 ReMaple `1c4139d`。

- [GetLocaleInfoA](https://learn.microsoft.com/en-us/windows/win32/api/winnls/nf-winnls-getlocaleinfoa)
  与 W 版覆盖 41 个字段。ReBF2 默认 en-US，ReMaple 默认 en-GB。用 Core Node 测试
  对照 JS 与 C++ 表的字段、数值和错误。ReMaple 注册表经原生、Wasm 分别检查，含启动
  清单、参数槽、调用前后的栈、寄存器和 LastError。检查长度探测、短缓冲区保持原值、
  CP1252 英镑、十六进制语言 ID 及 DWORD 返回的 ANSI 4 字节和宽字符 2 单元。
- [CompareString](https://learn.microsoft.com/en-us/windows/win32/api/stringapiset/nf-stringapiset-comparestringw)
  支持显式长度、负长度、内嵌空字符及忽略大小写。ReMaple W 版保留 UTF-16 高字节，
  LCMapStringA 检查原地转换和部分重叠。比较局限于英语和 CP1252 大小写，未实现完整
  语言排序、排序键和其他区域。默认线程区域固定。ReBF2 只接入实际导入的 A 版查询与比较。
- `python3 -B tools/compare_dispatch.py ../Battlefield2_Recompile` 用上一版 8 组夹具验证
  [2,389 次调用一致](../baselines/bf-dispatch-locale.json)。新版 Kernel32 111 项 863 次，
  固定启动 99 项 86,766 次。Core Python 163 项和 Node win32、ReBF2 files、input、
  threads、固定版本检查、ReMaple boundary 和 bindings 6 项通过。未重建整套 Maple 客户端，
  未重跑浏览器场景。既有场景记录不能证明新增路径已在游戏中执行。
- `tools/api_ledger.py` 现对全部部分验证项检查声明、参数宽度、返回、错误、线程、
  浏览器依赖、阻塞、实现位置和测试范围。配置文件写入、文件系统访问按可能等待标记，
  回调另列。ReBF2 部分验证 664 项，其中 234 项仅隔离验证，未验证 560 项。ReMaple
  部分验证 444 项，其中 104 项仅隔离验证，未验证 322 项、缺失 8 项。

### S11.2–6 客户进程、工作线程退出与离线对话框

Core `4e95d03`，ReBF2 `f7a9eb0`，ReMaple 本地 `5e1ee6e`。可分别回退到
`e88a935`、`cad527b`（含固定版本）及 `f5990d5` 的对应文件。

- 两端仅支持当前客户进程。记录请求的访问掩码和继承标记，检查 XP 的
  [查询权限](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getexitcodeprocess)、
  STILL_ACTIVE、伪句柄、关闭后重用、无效输出缓冲区和终止权限。没有子进程继承或宿主进程访问。
  ReBF2 旧快照中无访问掩码的进程句柄沿用旧权限。ExitProcess 和 TerminateProcess 由两个独立
  Wasm 夹具从导入入口执行至主循环停止，核对栈和退出码。
- ReMaple 的启动分发接入进程句柄关闭，IO 夹具测试句柄表及原套件退出函数。模拟调度器和退出
  跳转点。TerminateThread 仅支持当前工作线程伪句柄，拒绝主线程和跨线程终止。
  [控制处理函数](https://learn.microsoft.com/en-us/windows/console/setconsolectrlhandler)只验证注册、移除、
  重复项和忽略标志，不投递控制事件。ReBF2 未附加控制台时保留原有失败路径。
- MessageBoxA 和 ReMaple 的 W 版离线选择默认按钮。测试 7 种按钮组、无效默认位置、空字符串指针
  和越界地址。ReBF2 记录选择，可用 onMessageBox 读取消息。
  [FatalAppExitA](https://learn.microsoft.com/en-us/windows/win32/api/errhandlingapi/nf-errhandlingapi-fatalappexita)
  使用有界诊断并按退出码 1 结束客户运行，未实现交互窗口。
- 原生和 Wasm 的 io、nls 夹具、ReMaple 启动单元 Wasm 语法检查及 6 项边界和绑定测试通过。
  未重新链接或回放完整 ReMaple。Core Python 165 项与 Node win32 通过。ReBF2 files、threads、
  input、offline、固定版本检查通过。旧版 [8 组 2,425 次调用](../baselines/bf-dispatch-process.json)
  一致。新版 Kernel32 113 项 878 次，User32 36 项 178 次，系统分发 71 项 299 次。
- ReBF2 用 core_scene.run 复验 startup，种子 1。冷暖启动各 310 个调用键，三个 DLL 返回，
  两轮 800×600 RGBA 首帧均为 `09ed36378a98a3a3d5fa27efa671b7761bb07bdfc495e44fd4424f5c8a1a7981`。
  未触发此次新增的退出、状态查询、控制处理或对话框路径。
- ReBF2 部分验证 668 项，未验证 556 项。ReMaple 部分验证 452 项，未验证 318 项。
  4 个静态空处理函数已有受限实现。剩余 4 个缺失项均为 XP 动态 FLS 探测，保留缺失记录。

### S11.2–6 PE32 映像资源

- Core `60d1a4d`，ReBF2 `702b877`，ReMaple 本地 `a5a836f`。上轮分别为 `68a098f`、`f7a9eb0`、`5e1ee6e`。
- ReBF2 从固定映像核对 5 个资源目录，在 Wasm 内存核验 7 份图标、图标组和版本数据摘要。
  [新旧分派对照](../baselines/bf-dispatch-resources.json)覆盖 8 组 2,475 次共同调用。新增资源路径另行验证。
- JS 与 ReMaple 原生及 Wasm 测试共用合成 PE32，检查名称、数字 ID、语言选择、损坏目录和失效句柄。
  [FindResourceW](https://learn.microsoft.com/en-us/windows/win32/api/libloaderapi/nf-libloaderapi-findresourcew) 返回映像内条目。
  ReBF2 的 [FreeResource](https://learn.microsoft.com/en-us/windows/win32/api/libloaderapi/nf-libloaderapi-freeresource) 返回 FALSE，数据随模块卸载失效。
- 只折叠 ASCII 大小写。默认按中性、项目语言（美式或英式英语）、首个可用项选择，ReMaple 指定非零语言时仅精确匹配。未覆盖外部 MUI。
- 两项目各增加 6 项隔离验证，本轮未重跑完整浏览器场景。ReBF2 部分验证 674 项，未验证 550 项。
  ReMaple 部分验证 458 项，未验证 312 项，另有 4 项 XP 可选 FLS 探测缺失。

### S11.2–6 注册表、系统环境与文件完成状态

- Core `d124e60`，ReBF2 `1cabbf1`，ReMaple 本地 `e3d92f0`。上轮分别为 `06a8ebd`、`702b877`、`a5a836f`。
- ReMaple 新增 13 项隔离验证。原生和 Wasm 执行启动白名单及注册表注册函数，核对参数数量、句柄、跨 A/W 默认值、UTF-16 字节数、短缓冲和越界写入。使用内存注册表，未验证持久化和访问控制。
  同轮核对环境变量读写、系统和临时目录、宽字符长度、XP 内存布局及英式控制台代码页 850。
- ReBF2 新增 1 项隔离验证。以独立偏移读写覆盖层文件，保留文件指针，检查事件、EOF、追加和错误返回。
  [GetOverlappedResult](https://learn.microsoft.com/en-us/windows/win32/api/ioapiset/nf-ioapiset-getoverlappedresult) 读取立即完成的结果。
  外部挂起请求轮询返回 996，等待返回 50，尚未支持异步排队。
- [新旧分派对照](../baselines/bf-dispatch-overlapped.json)覆盖 8 组 2,573 次共同调用，另有 33 次新增文件分派检查。
  未复跑完整浏览器场景。ReBF2 部分验证 675 项，未验证 549 项。ReMaple 部分验证 471 项，未验证 299 项，另有 4 项可选 FLS 缺失。

### S11.2、S11.5、S11.6 Winsock 回环与多缓冲区收发

- Core `d2c3d41`，ReBF2 `48d9405`，ReMaple 本地 `aa8a003`。上轮分别为 `013dae0`、`1cabbf1`、`e3d92f0`。
- ReBF2 的 WS2_32 与 WSOCK32 各增加 listen 和 [accept](https://learn.microsoft.com/en-us/windows/win32/api/winsock2/nf-winsock2-accept) 的回环验证。
  覆盖队列满、地址缓冲区重试、连接建立前后的就绪状态、跨缓冲区边界收发、半关闭与清理。
  仅在客户进程内配对，空队列返回 WSAEWOULDBLOCK，未实现阻塞 accept 或外部 TCP 监听。
- ReMaple 原生与 Wasm 使用模拟传输，新增 13 项隔离验证。检查注册表项、启动白名单、按客户线程隔离的错误码和查询结果、离线主机和服务、字节序、FIONREAD、默认 TCP 提供程序及原有连接限制。
  [WSARecv](https://learn.microsoft.com/en-us/windows/win32/api/winsock2/nf-winsock2-wsarecv) 和 [WSASend](https://learn.microsoft.com/en-us/windows/win32/api/winsock2/nf-winsock2-wsasend) 只覆盖同步路径，每次最多处理 1,024 个描述符和 64 KiB，拒绝重叠请求和完成回调。
- [新旧分派对照](../baselines/bf-dispatch-winsock.json)覆盖 8 组 2,606 次共同调用。Winsock 分派从 251 次增加至 361 次。
  未复跑完整浏览器场景。ReBF2 部分验证 679 项，未验证 545 项。ReMaple 部分验证 484 项，未验证 286 项，另有 4 项可选 FLS 缺失。

### S11.2、S11.4、S11.6 CRT 别名与日期格式化

- Core `eb38ee0`，ReBF2 `dd17b5a`，ReMaple 本地 `387d031`。上轮分别为 `4939d59`、`48d9405`、`aa8a003`。
- ReMaple 新增 22 项隔离验证。14 项通过实际别名调用字符串和数学函数，核对 cdecl 栈、保留寄存器、x87 返回、边界及模拟 errno。
  8 项文件接口分开验证别名注册和处理函数，在临时文件上检查短读、二进制写入、定位、清除 EOF 和错误、关闭后访问。
  测试使用 C 区域设置和模拟的文件路径映射。
- ReBF2 新增 5 项隔离验证。检查英文星期与月份的分配释放、[日期格式化](https://learn.microsoft.com/en-us/cpp/c-runtime-library/reference/strftime-wcsftime-strftime-l-wcsftime-l)的字段和缓冲区，以及 strerror 的线程隔离与退出清理。
  未覆盖时区格式符、自定义区域数据和所有错误消息。
- [新旧分派对照](../baselines/bf-dispatch-crt.json)覆盖 8 组 2,716 次共同调用。CRT 分派从 741 次增至 757 次。
  未复跑完整浏览器场景。ReBF2 部分验证 684 项，未验证 540 项。ReMaple 部分验证 506 项，未验证 264 项，另有 4 项 XP 可选 FLS 缺失。

### S11.2、S11.4–6 客户 DLL 导出与声明检查

- ReBF2 `27e2d10` 通过真实 IAT 隔离调用已链接的客户 DLL。[验证记录](../baselines/bf-guest-calls.json)覆盖 MSVCP71 的 157 项和 D3DX9_25 的 24 项，含辅助调用共 333 和 53 次。分别用 1 和 4096 步预算执行，固定测试时钟，比较寄存器、LastError 和工作区摘要，并检查导入槽、栈哨兵、保留寄存器和线程。
- VC7 用例覆盖窄宽字符串、复数、流及锁。4 个流构造函数的实际出栈比修饰名多一字，账本单列虚基类构造标志。补齐 BF2 的 I64 整数格式化，检查有符号最小值、无符号跨字取参、后续参数和截断。CRT 分派从 757 增至 759 次。
- D3DX 覆盖向量、矩阵、包围体、半精度、着色器常量表和 COM 对象。图像信息读取仍受限于缺失的 `_setjmp3`，未计入。未验证渲染结果。
- [新旧分派对照](../baselines/bf-dispatch-guest.json)以 ReBF2 `dd17b5a` 和 Core `8e09f6a` 为参照，8 组 2,732 次共同调用一致。新增 181 项仅计隔离部分验证，未复跑完整浏览器场景。ReBF2 部分验证 865 项，未验证 359 项。ReMaple 部分验证 506 项，未验证 264 项，另有 4 项 XP 可选 FLS 缺失。

### S11.2–4、S11.6 客户内存、CRT 跳转与图像读取

- ReBF2 `0f9c044` 验证 Memory.dll 的分配、逆序释放、最大分配限制设置和重置。通过独立导出读回每块大小和限制值。固定返回的统计接口不计入覆盖。CRT 检查数组释放、对齐分配、溢出、无效对齐、普通 x86 帧的 `_setjmp3` 和 `longjmp`。跨 SEH 链的展开与自定义展开参数仍不支持。
- [客户 DLL 调用](../baselines/bf-guest-calls.json)在原有 Wasm 上验证 BMP 和 DDS 元数据，另含 4 项 Memory.dll、157 项 VC7 和其余 24 项 D3DX。以 ReBF2 `27e2d10` 和 Core `0a8db36` 为参照，[8 组新旧分派](../baselines/bf-dispatch-jump.json)的 2,734 次共同调用一致，CRT 测试增至 782 次。
- S10 入口恢复复用到图像读取。根据重定位的 MOV 和实测分派地址补齐 3,394 个入口，D3DX9_25 额外入口共 13,109 个。隔离重链复用本地已编译模块，替换入口表并加入新翻译单元。两份变更源码也分别通过链式编译。未替换共享构建，未复跑浏览器场景。
- 隔离 Wasm SHA-256 为 `82f9cee11fb0dd9955dfb104d8521aa3dcfdf51f7bed605b561a7ff40d0a3352`。重新构建后用 `node tests/d3dx_exports.mjs 1 --png` 和 `node tests/d3dx_exports.mjs 4096 --png` 检查完整 PNG、两种截断输入和出错后重读。两轮 59 次调用的摘要均为 `a7363bbbc1ecc3dd8e26698d415e48b4e749fc2adc6bb6584b457d7e2b68f7f1`。仅验证元数据，未验证像素解码。
- ReBF2 部分验证 874 项，未验证 350 项。ReMaple 部分验证 506 项，未验证 264 项，另有 4 项 XP 可选 FLS 缺失。

### S11.2、S11.4–6 只读文件、音频与双项目复跑

ReMaple 本地提交 `1d1d738`，ReBF2 `3d5d8e9`。ReBF2 部分验证 874 项，未验证 350 项。ReMaple 部分验证 521 项，未验证 249 项，另有 4 项 XP 可选 FLS 缺失。

- ReMaple 新增 8 个只读文件接口的隔离验证。目录创建、删除和属性更改区分已存在、缺少父目录、类型错误与只读拒绝。按名称和句柄读取元数据，核对时间、64 位大小、输出边界、双开文件标识与当前位置。文件标识来自挂载路径，未模拟硬链接。
- 新增 6 个 WinMM 磁盘读取接口，验证 RIFF 和 LIST、父块范围、奇数长度填充、截断、短读、独立游标与关闭后的句柄。仅支持只读文件，不支持写入、自定义 I/O 过程或共享锁。另验证 MIDI 长消息的无效参数、准备标志、SysEx 内容和模拟 MOM_DONE 前的头部状态。io、compat、network、nls、resources 均通过原生和 Wasm 测试。新增的 15 项均不计入真实场景调用。
- ReMaple 以 `--readonly-files` 隔离重链并回放时钟。对照、当前、重复对照三次均进入 WinMain 和离线连接提示，fallback 为 0，调用与解析记录无差异。
- ReBF2 沿用本地 `c178df38` 构建。独立 Chrome 冷启动和重载的 800×600 首帧均为 `09ed36378a98`。两次离线回归各通过冷暖两轮 11 步，均完成选图、加入、出生、转身、移动、断开和返回菜单。未替换原覆盖基线。
- [常规回放](../baselines/bf-oman-0f9c044.json)冷启动 434 项，重载 430 项。重载缺少 GetKeyboardLayout、GetKeyboardState、MapVirtualKeyExA 和 ToAsciiEx。与原归档相比，冷暖分别有 114 和 116 项调用频次不同。
- [输入跟踪回放](../baselines/bf-oman-route-checks.json)两轮均为 430 项，都少上述 4 项。首次 Escape 在第 495 帧按下、496 帧松开，冷暖分别在 497、498 帧才消费按下。两轮均读完 8 个键盘事件，无丢弃。W 按下和释放的读取帧分别为 796/826 和 781/811。新增校验将键盘记录与动作帧交叉核对，并留存音频非零样本、播放与错误数、绘制计数和地图模块装卸顺序。此记录不证明新旧调用集合完全相同。
- [ReMaple 新旧场景记录](../baselines/maple-file-scenes.json)由 `python3 -B tests/maple_file_routes.py ../MapleStory_v083_Recompile <未使用的输出文件>` 生成。对照版用 `V083_LEGACY_READONLY_FILES=1` 回退，当前版启用只读文件及 MMIO。两个版本各自通过音频、双向传送、背包开关、左右移动和技能 1121000。各有冷暖共 22 个检查点，音频路线各有 10 处非静音。仅离线启动回放时钟。私有世界中音频路线 12 对画面摘要均不同，四转路线 10 对中 2 对相同。已验证场景动作和服务端事件，未证明像素一致或新增接口在游戏中实际触发。

### S11.2、S11.5–6 位图文字与媒体注册

- Core `c711b50`、ReBF2 `781a30c` 新增 GetTextMetrics、GetCharacterPlacement、GetGlyphOutline 和 ExtTextOut 的 A/W 分派。选定的 LOGFONT 控制位图尺寸，使用自带 5×7 字形。检查 ANSI、UTF-16、字距、定位、输出边界、裁剪和当前位置。仅限 MM_TEXT、未旋转的等宽位图。非 ASCII 回退为问号。未覆盖真实字体轮廓、复杂排版、字形抗锯齿和字体语言能力查询。
- `node tests/win32.mjs` 在恢复句柄后逐一对照 95 个可打印 ASCII 字符的掩码和两种 DIB 写入结果。ReBF2 的 `node tests/system_dispatch.mjs` 检查实际客户调用、返回值和寄存器。系统组从 71 项 299 次增至 79 项 377 次。以 ReBF2 `3d5d8e9` 和 Core `9095182` 的冻结夹具[对照 8 组分派](../baselines/bf-dispatch-pair.json)，2,757 次共同调用一致。可通过恢复旧版 boot.mjs 和配套 Core 引用回退。
- ReMaple 本地 `18d0a49` 通过真实注册表查找 9 个接口并核对参数数目。原生和 Wasm 均验证矩形重叠复制、反向缩放、ANSI 字体参数、模拟宽字符绘制、默认声音设备枚举和 ACM 驱动、格式回调。未改变 ReMaple 运行时。
- 本轮 17 项仅计隔离测试。未复跑完整游戏场景。ReBF2 部分验证 882 项、未验证 342 项。ReMaple 部分验证 530 项、未验证 240 项，另有 4 项 XP 可选 FLS 缺失。

### S11.2、S11.5–6 内嵌 CPython 导出

- ReBF2 `5a3b681` 的 `node tests/python_exports.mjs` 通过客户 IAT 验证 dice_py.dll 的 38 个函数和 9 个数据导出。每轮执行 145 次导入调用，另用 PyErr_Fetch 和 PyObject_Str 各一次核对异常内容。使用内存脚本，关闭 site 加载。
- 覆盖 CPython 2.3.4 初始化、退出、容器、绑定方法、模块和 METH_O 回调。区分正常返回的负一与转换失败，检查 x87 负零、异常清除和恢复。三个可变参数函数各测试一个附加字。五个类型、两个标志、None 和 RuntimeError 单独核对地址和内容，不计入栈检查。
- 在 Core 运行 `python3 -B tools/bf_guest_calls.py ../Battlefield2_Recompile`，对照步长 1 和 4096 的[调用记录](../baselines/bf-guest-calls.json)。47 项仅计隔离验证，未运行完整游戏或性能测试。ReBF2 部分验证 929 项、未验证 295 项。ReMaple 部分验证 530 项、未验证 240 项，另有 4 项 XP 可选 FLS 缺失。

### S11.2、S11.4–6 正则、VC7 流和 D3DX 编译

- ReBF2 `aeca1b2` 新增 58 项客户导入检查。运行 `python3 -B tools/bf_guest_calls.py ../Battlefield2_Recompile` 对照步长 1 和 4096 的[调用记录](../baselines/bf-guest-calls.json)。五组共 282 个函数，每轮含辅助调用共 703 次。运行时未变，回退时一并还原两端测试、基线和账本。
- PCRE 的 7 项覆盖两种构造、偏移匹配、捕获文本和区间、无匹配、重置复用和析构。VC7 新增 17 项，检查虚基类参数、宽字符流、窄字符流操纵器回调、状态、区域设置和字符分类引用计数。memory.dll 核对版本字符串，另有 9 个发布版固定返回或空操作只记 ABI，仍未验证功能。
- D3DX 新增 24 项。汇编成功时逐字核对 VS 1.1 指令，效果编译器核对描述符，语法错误检查诊断缓冲和释放。另 22 项仅验证失败路径的 HRESULT 和输出区，未验证渲染。由宿主接管的 D3DXCreateEffect 和 D3DXLoadSurfaceFromSurface 未计入。
- 新增 49 项部分验证。ReBF2 部分验证 978 项、未验证 246 项。ReMaple 部分验证 530 项、未验证 240 项，另有 4 项 XP 可选 FLS 缺失。未复跑完整浏览器场景或性能测试。

### S11.2、S11.4、S11.6 英文 XP 字符分类、时间和路径

- ReMaple 本地 `38d6f88` 通过启动白名单和项目注册表接入 10 个接口。GetStringTypeA 和 GetStringTypeExA 检查 CP1252 全部字节、含终止符的长度、重叠和无效参数，仅处理 CT_CTYPE1。GetTimeZoneInformation 和 FileTimeToLocalFileTime 延续虚拟机 UTC 设定，覆盖 172 字节结构、重叠复制和写入边界。未模拟夏令时。
- Core 和消费端共同使用 `runtime/xp_path.hpp`，测试时逐字节核对文件。处理盘符、UNC、点段、文件名、空格和反斜杠，不访问宿主文件。[PathRemoveBackslashW](https://learn.microsoft.com/en-us/windows/win32/api/shlwapi/nf-shlwapi-pathremovebackslashw) 检查返回地址和盘符根目录。[StrToIntExW](https://learn.microsoft.com/en-us/windows/win32/api/shlwapi/nf-shlwapi-strtointexw) 检查十进制、十六进制和低 32 位。六个入口均限制在 260 个 UTF-16 单元以内，含终止符。未覆盖设备路径和长路径。
- `python3 -B tools/maple_contracts.py ../MapleStory_v083_Recompile --suite nls --suite compat --suite network --suite resources` 对应四组原生与 Wasm 测试通过。两个启动编译单元通过 Wasm 语法检查。Core 187 项单测和 ReMaple 4 项边界测试通过。历史 S8 的 test_contract_matrix 9 项未通过，改动前的 `18d0a49` 已有 11 份注册输入与 module-closure.json 哈希不同，保留原报告。
- 仅新增隔离验证，未复跑浏览器全场景或性能测试。ReMaple 部分验证 540 项、未验证 230 项，另有 4 项 XP 可选 FLS 缺失。ReBF2 保持 `aeca1b2`。回退时一并还原 ReMaple 注册、白名单、Core 头文件、测试和账本。

### S11.3–4、S11.6 命名映射、事件和线程退出

- Core `cfd051a`、ReMaple 本地 `1d247a1`。WZ 只读映射通过共享引用分别保留句柄和视图。A/W 同名打开返回不同句柄，保留首次创建的长度。关闭最后一个句柄后仍可通过存活视图重新打开。最后一个引用释放后用 fstat 验证底层文件已关闭。FlushViewOfFile 仅检查只读视图范围，拒绝填充区、失效地址和溢出，无写回。测试覆盖 ASCII 跨宽度和 UTF-16 中文名。未实现继承、访问控制、一般文件写映射和跨类型全局名称冲突。
- 新建 Core Wasm 配置下的 OpenEventW 复用事件引用，检查错误类型、关闭顺序、等待和唤醒。测试使用已解码的名称。GetExitCodeThread 检查真实线程句柄、输出地址范围和让出执行权后句柄有效性。模拟结束和关闭时机，未覆盖复制的当前线程伪句柄。回退时恢复 ReMaple `38d6f88` 的相关文件和旧 Core 引用 `0134875`。
- `tools/maple_contracts.py` 的 io、wait、heap、vm、compat、network 套件通过原生和 Wasm 验证。wait 对比原内核和生成内核。启动、WZ 映射和新生成的内核均通过 Wasm 语法检查。Core 189 项单测和 ReMaple 4 项边界测试通过。未改历史 S8 报告，未运行性能或完整浏览器场景。
- 本轮 5 项仅计隔离验证。ReMaple 部分验证 545 项、未验证 225 项，另有 4 项 XP 可选 FLS 缺失。ReBF2 维持 `aeca1b2`，部分验证 978 项、未验证 246 项。

### S11.2、S11.5–6 窗口消息和音频设备

- ReMaple 本地 `e6e674d` 新增 7 个 User32 入口，共用 Core 的 `runtime/guest_windows.hpp`。通过现有窗口表查找控件、读取标题和调整层叠顺序。MoveWindow 在独立的客户栈帧里调用 SetWindowPos，核对负坐标、重绘、回调消息和原参数。BringWindowToTop 只改变客户层叠顺序。标题长度沿用客户默认过程的 UTF-8 字节和 UTF-16 单元计数。
- UI 夹具验证 25 个入口，包括窗口枚举期间销毁后续窗口、提前终止、父窗口隐藏、焦点变更、同步文本转换、异步指针拒绝、消息筛选和退出。修正 GetActiveWindow、GetForegroundWindow 和 SetFocus 的位置，采用后注册的 VCL 实现。计入新增部分验证的有 22 项。模拟窗口过程、输入泵和时钟，未验证浏览器的真实异步等待。
- 新建 Wasm 配置启用 V083_CORE_WINMM 时，通过 `runtime/wave-device.cmake` 为现有 PCM 句柄表接入 waveOutGetID。检查唯一设备、输出边界和关闭后查询。9 个混音器、辅助设备及 MCI 入口只检验栈、固定返回和输出保护，仍列为未验证。关闭选项可恢复原 waveOut 注册表。
- ui、waveout、compat、network 的原生和 Wasm 夹具通过，Core 192 项单测、ReMaple 4 项边界测试和启动单元 Wasm 语法检查通过。未改历史 S8 报告，未跑完整浏览器或性能测试。ReMaple 部分验证 568 项、未验证 202 项、XP 可选缺失 4 项。ReBF2 保持 `aeca1b2`。回退时同步还原 ReMaple `1d247a1` 和 Core `3ac983b` 对应文件。

### S11.3–6 客户 OLE 内存与流

- ReMaple `296f59a` 在 continue_startup 下接入 9 个导入。OleInitialize 和 OleUninitialize 与 COM 共用 STA 计数。任务内存使用客户堆，覆盖 [CoTaskMemRealloc](https://learn.microsoft.com/en-us/windows/win32/api/combaseapi/nf-combaseapi-cotaskmemrealloc) 失败保留、空指针和零长度释放。[OleRun](https://learn.microsoft.com/en-us/windows/win32/api/ole2/nf-ole2-olerun) 经客户虚表查询 IRunnableObject，验证接口缺失以及 Run 返回失败后释放。
- [CreateStreamOnHGlobal](https://learn.microsoft.com/en-us/windows/win32/api/combaseapi/nf-combaseapi-createstreamonhglobal)、GetHGlobalFromStream 和 GlobalSize 复用剪贴板内存表。仅支持新建或可移动块，每块一个根流，克隆共享内容且独立定位。位置与大小限 32 位，CopyTo 仅支持本地流，区域锁返回失败，直接模式没有事务。验证 14 个虚表槽的参数字数、短读、越界、锁定期间扩容失败和最后一次释放。
- ole 原生与 Wasm 测试使用模拟堆、回调和跳板。registration、io、compat、network 双端复测通过。Core 194 项单测、ReMaple 4 项边界测试、启动和剪贴板单元 Wasm 语法检查通过。未跑完整浏览器和性能测试。ReMaple 577 项部分验证、193 项未验证、4 项可选缺失。ReBF2 保持 `aeca1b2`。回退时同步还原到 ReMaple `e6e674d` 和 Core `a40f164` 对应文件。

### S11.2、S11.4–6 旧版 CRT 的格式化和内存管理

- ReBF2 `9cf27af` 的分派器接入 printf、fprintf、vfprintf 和旧式 swprintf。后者按 VC71 的两个固定参数解析。验证 UTF-8 字节数、UTF-16 终止符、64 位 va_list 参数、嵌入零、负数补零、文件位置和关闭后的 errno。标准输出沿用跟踪通道，未验证真实终端。字符转换仍限现有格式化器的格式子集。
- ReMaple `502699f` 的 continue_startup 新接入 8 个别名。连同已注册入口共新增 12 项部分验证，包括两个 DLL 各自的 sprintf、_onexit，以及 VC71 的 _snprintf、_vsnprintf、fprintf、sscanf、getenv、realloc、标量和数组 delete。验证实际 VC8 函数和别名注册，I/O 测试检查返回地址、ESP 和被调用方保留寄存器。环境、堆与回调使用测试替身，显式调用 cexit 检查逆序，未验证进程退出。
- Core 196 项单测、ReMaple 4 项边界测试、启动单元 Wasm 语法检查、registration 和 io 等原生与 Wasm 用例、ReBF2 formatter 和 strings 测试通过。双项目账本复核通过，其中 ReBF2 CRT 分派覆盖 194 个接口、793 次调用。未跑浏览器与性能测试。回退基线为 Core `e529535`、ReBF2 `aeca1b2`、ReMaple `296f59a`。

### S11.2、S11.3、S11.5、S11.6 本地 Winsock 与事件

- ReMaple `7f836c4` 在 continue_startup 下接入 15 个入口。TCP 支持本地监听、积压队列、接受连接、缓冲区背压和半关闭，UDP 支持本地报文、来源地址、窥读与截断。地址仅限 IPv4 回环与通配绑定，缓冲区选项只约束本地通道。本地收发按非阻塞处理，不开放主机监听或 UDP 外发。原有外部 TCP 通道仍走既有地址限制。
- 手动复位事件接入客户内核等待。检查等待任一或全部事件、超时切片、事件清除、连接失败错误槽、半关闭后不重复通知。仅支持由 WSACreateEvent 创建的事件，不支持警报式等待或完成例程。本地 [WSARecv](https://learn.microsoft.com/en-us/windows/win32/api/winsock2/nf-winsock2-wsarecv) 和 WSASend 使用事件通知，[WSAGetOverlappedResult](https://learn.microsoft.com/en-us/windows/win32/api/winsock2/nf-winsock2-wsagetoverlappedresult) 覆盖未完成、等待中完成和结果读取。关闭套接字取消挂起请求。外部 TCP 仅支持同步收发。
- 原生与 Wasm 的 network、compat 通过。网络测试使用实际 Wasm 后端逻辑和模拟传输、事件表与调度器，检查 ESP、返回地址及保留寄存器。另通过原生和 Wasm 的 Winsock 编译单元语法检查、启动单元 Wasm 语法检查、Core 198 项单测、ReMaple 4 项边界测试与双项目账本复核。ws2_32.dll 在 ReMaple 的 44 项及 ReBF2 的 29 项均为部分验证。未跑完整浏览器与性能测试。回退到 Core `5d0ede1` 和 ReMaple `502699f` 对应文件，ReBF2 保持 `9cf27af`。

### S11.2、S11.4、S11.6 只读文件、控制台与宽字符路径

- ReMaple `ed89390` 增加 16 个处理函数并验证已有 GetPrivateProfileStringW，共 17 项部分验证。OpenFile 和 _lopen 以 CreateFileA 只读句柄接入 ReadFile 与 CloseHandle。覆盖 OFSTRUCT 重开、存在性检查、名称过长、关闭后访问和写入被拒绝时的文件大小、内容、游标及错误码。只读挂载拒绝截断和刷新。[GetTempFileNameA](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-gettempfilenamea) 仅支持调用方指定非零编号，不创建文件。
- 控制台使用客户标准句柄，WriteFile 只接受同步标准输出和错误输出。WriteConsoleW 按 UTF-16 单元返回长度。容量与卷信息沿用模拟 FAT32 参数。检查指定客户目录、文件存在性、INI 枚举、短缓冲区、整数默认值和 [UrlEscapeW](https://learn.microsoft.com/en-us/windows/win32/api/shlwapi/nf-shlwapi-urlescapew) 的空格、查询、百分号、路径段及 UTF-8 转义。未覆盖全部 Shell 标志或真实终端模式。
- io 使用临时文件和模拟导入分派，调用真实文件、标准句柄和 INI 处理函数。io、registration、compat、network、nls、resources 原生和 Wasm 测试、Core 200 项单测、ReMaple 4 项边界测试、启动单元 Wasm 语法检查与双项目账本复核通过。未跑完整浏览器或性能测试。定义 V083_LEGACY_READONLY_FILES 可关闭这组路由。回退到 Core `f129be0` 和 ReMaple `7f836c4`，ReBF2 保持 `9cf27af`。

### S11.2、S11.5、S11.6 PCM 混音与 Miles 栈检查

- ReMaple `d164f7d` 在 V083_CORE_WINMM 下启用 7 个 mixer 入口，提供一个 PCM 波形源和一个扬声器目标。源、目标的统一音量和静音与通道音量叠加。关闭选项保留原无驱动响应。未接入物理混音设备或回调。
- i686 MinGW 静态检查结构和常量。原生与 Wasm waveout 测试覆盖注册顺序、句柄、查询、设置、错误和关闭复位，通过模拟主机检查播放增益。两种配置的 miles.cpp 均通过 Wasm 语法检查。未做浏览器实机音频或性能测试。
- 核对固定版本 mss32.dll 的 12 个导出后缀与返回清栈量，逐一比对其中 11 个入口的 13 个直接调用点。quick_shutdown 没有直接调用点。栈槽无法证明参数类型或运行行为，12 项均保留未验证。
- Core 201 项单测与账本复验通过。ReMaple 部分验证增至 628，未验证降至 142。回退时将 Core 和 ReMaple 本批变更分别还原至 `c532837`、`ed89390`，ReBF2 保持 `9cf27af`。

### S11.2–S11.6 标准句柄、扩展模块加载和诊断

- ReMaple `eccb48a` 将 GetStdHandle、SetStdHandle 接到三个独立的进程槽。未重定向的槽沿用原句柄查询。验证置空、原始句柄值、无效选择器、原句柄保留和重置。未替换 CRT 已缓存的流。
- LoadLibraryExA/W 复用 XP 模块检查和原加载器，范围限已映射或已支持的模块、空文件句柄、零标志、260 个单元内终止的名称。验证引用增减、边界截断和错误返回。隔离测试模拟挂接，真实 DLL 入口可重入。原 GetStdHandle 场景计数来自历史基线，本次未复跑浏览器。
- 以模拟映像和跳板验证 IsBadCodePtr，在日志入口捕获 OutputDebugStringA。IsDebuggerPresent 固定返回假，仅计 ABI。原生及 Wasm compat、network，Wasm 启动单元语法检查、202 项 Core 单测及双项目账本通过。ReMaple 未验证降至 137。未运行性能测试。
- 回退时将本批 Core 与 ReMaple 变更分别还原到 `0b46fa9` 和 `d164f7d`。ReBF2 保持 `9cf27af`。

### S11.2–S11.6 手动完成端口和 CRT 数据导入

- ReMaple `5a27034` 使用客户事件等待手动投递的完成包。队列先进先出，后等待的线程先唤醒，已分派的包不会被轮询抢走。等待前释放锁，关闭端口时唤醒等待者并回收内部事件。原生和 Wasm I/O 测试使用实际事件创建、置位和关闭函数与模拟调度，覆盖超时、嵌套等待、关闭、无效输出和旧句柄。未实现异步文件关联和并发度限制，关闭时返回 735，不模拟旧版 XP 无限等待行为。
- ReBF2 `e30d37c` 对同一 DLL 的导入者共享标志，分开 MSVCR71 与 MSVCRT 的 _adjust_fdiv。初始化 _iob 的前三个标准流字段，_fileno 拒绝流内部地址。链接 Wasm 验证 17 个 IAT 位置、命令行和 argv、20 个槽的空间及前三个描述符。四个数据项单独记录，无函数调用或清栈计数。
- 205 项 Core 单测、Maple 启动单元 Wasm 语法检查、双项目账本和分派复验通过。原 BF2 分派基线未变化。未跑浏览器场景或性能测试。回退时分别还原到 Core `d153d1e`、ReMaple `eccb48a`、ReBF2 `9cf27af`。

### S11.2、S11.4、S11.6 VC71 时区、错误表与字符串

- ReBF2 `2c3a554` 将五个数据导入改为进程内存，保留旧跳板的编号空位。共核对 22 个 CRT 导入位置。_tzset 刷新秒偏移、夏令时标志与两个固定地址的名称缓冲。支持固定 TZ，默认时区以一月、七月偏移估算，不解析完整夏令时规则。
- 锁定版 MSVCR71 的 43 个错误和越界回退文本与客户 _sys_errlist、strerror 一致。perror 通过已有 stderr 追踪通道输出，覆盖空、非空和 NULL 前缀及 errno 保留。
- 锁定版 MSVCP71 的 12 个调用点核对五个内部 NLS 入口的调用方清栈量。覆盖英语 CP1252 和 UTF-16 的比较、单字符大小写转换、CT_CTYPE1、重叠和短缓冲区。未覆盖排序键、多字节代码页和完整语言排序。
- 206 项单测、Core CRT 和 Win32 JS 测试、双项目账本通过。BF2 CRT 分派覆盖 200 个入口、829 次调用，其余原有分派轨迹不变。未复跑浏览器、旧检查点恢复或性能测试。回退到 Core `e8ff0f8`、ReBF2 `e30d37c`，ReMaple 保持 `5a27034`。

### S11.2–S11.6 VC71 线程、锁和 CRT 退出

- ReBF2 `cc42ceb` 在客户协作调度器上运行 _beginthread 和 _beginthreadex。检查入口栈、参数、暂停创建、模拟恢复、退出码、自动关闭和显式关闭。_endthread 只支持工作线程，未实现安全属性。编号锁支持递归、跨线程等待和退出释放。非持有者解锁设置 EPERM。测试使用真实调度器，工作线程体由测试分步模拟。
- _cexit 逆序调用注册函数后刷新流，Core 独立测试覆盖回调中继续注册。两个 CRT 的 exit、快速 _exit 和无界面 abort 通过链接 Wasm 执行循环验证。MSVCRT 不消耗 VC71 注册项。未实现信号处理、完整终止表或退出回调中的阻塞切换。_c_exit 保留 ABI 证据。_HUGE 对照锁定版 DLL 的双精度正无穷位型，CRT 数据导入位置增至 23 个。
- 206 项单测、Core CRT 和 Win32 JS 测试、双项目账本通过。CRT 分派覆盖 211 个入口、860 次调用。未跑浏览器、旧检查点恢复或性能测试。回退到 Core `0255a53`、ReBF2 `2c3a554`，ReMaple 保持 `5a27034`。

### S11.2、S11.4–S11.6 VC71 异常对象、内存回调和终止

- ReBF2 `e231927` 的 11 个对象和回调入口通过链接 Wasm 测试。锁定版 MSVCR71 的虚表第二槽指向 what，向量析构使用 12 字节元素。验证直接与间接构造、借用与深复制、虚调用、标量和数组释放、type_info 缓存名释放，以及 ECX、ESP、返回地址与保留寄存器。分配失败回调覆盖注册、撤销和模拟返回。未实现 RTTI 查找、抛出展开或自动重试分配。
- 两个 CRT 的 terminate、_purecall 和 VC71 的 _amsg_exit、_assert 通过实际执行循环验证退出码和跳过正常清理。仅覆盖无自定义处理器的无界面路径。VC71 断言附带表达式、文件名和行号，字符串截取前 256 字节。
- 208 项单测、Core CRT 和 Win32 JS 测试、双项目账本复验通过。常规 CRT 分派覆盖 217 项、866 次调用，对象套件另计。未复跑浏览器、旧检查点或性能测试。回退到 Core `6b6fb05`、ReBF2 `cc42ceb`，ReMaple 保持 `5a27034`。

### S11.2、S11.5、S11.6 SEH3 筛选与跨帧清理

- ReBF2 `b62869f` 将未处理异常筛选器移至进程共享区。测试主线程安装、工作线程调用及恢复，兼容旧检查点的 TEB 存储位置。核对锁定版 VC71 的异常记录模板和默认筛选器委托。
- 链接 Wasm 通过 10 个入口，含原 SetUnhandledExceptionFilter 和 9 个新增部分验证项。模拟客户筛选和清理函数体，检查内外层顺序、作用域发布、EBP、ESP、FS 链、异常指针和落点。两版 CRT 的 __CxxFrameHandler 从 EAX 读取 FuncInfo，支持清理表和无捕获搜索。未捕获的 VC71 异常通过实际执行循环退出。
- 未覆盖类型化捕获、重新抛出、回调内嵌套抛出、完整 CPU 上下文和自定义信号处理器。遇到 C++ 捕获表会明确报错。210 项单测、Core SEH、CRT、Win32 JS 测试及双项目账本复验通过。仅单测检查旧筛选器迁移，未加载完整旧检查点，未跑浏览器或性能测试。回退到 Core `2c179e4`、ReBF2 `e231927`，ReMaple 保持 `5a27034`。

### S11.5、S11.6 VC71 类型化捕获

- ReBF2 `3caed12` 核对锁定版 MSVCP71 的处理入口、EBP−16 保存的 ESP 和 catch-all 表。两个 CRT 入口各新增 6 组链接 Wasm 用例，模拟客户跳板和函数体，覆盖同名异址类型、引用、值、虚基调整、复制构造、类型或限定符不匹配时回退外层。核对跨帧清理顺序、析构 this 指针、ESP、EBP 和返回落点。
- 只支持由当前分派器发起的单次抛出，捕获槽限于保存的 ESP 和注册记录前的局部区。未覆盖重新抛出、嵌套抛出和目标帧 EBX、ESI、EDI 的恢复。真实 DLL 仅静态核对，未执行游戏异常路径。
- 210 项单测、Core SEH、CRT、Win32 JS 测试、同步检查和双项目账本复验通过。已有部分验证项加深，未验证仍为 ReBF2 190 项、ReMaple 134 项。未跑浏览器、旧检查点或性能测试。回退到 Core `70cc5a2`、ReBF2 `b62869f`，ReMaple 保持 `5a27034`。

### S11.2、S11.5、S11.6 VC71 文件扫描、文本模式与输出缓冲

- ReBF2 `1f9b2cf` 接入共享的 fscanf 和 sscanf 解析器，检查字段宽度、抑制赋值、扫描集、整数、浮点、%n、失配、物理文件位置和 EOF。_setmode 覆盖文件描述符、CRLF 转换和模式错误，setvbuf 覆盖客户缓冲、内部缓冲、无缓冲、奇数尺寸、定位及退出刷写。
- 静态核对锁定 VC71 的默认排序代码页、单字节宽度和快速退出参数。链接测试对比 _c_exit 保留回调和待写数据、_cexit 调用回调并刷写。上述三个入口和三个文件入口共新增 6 项部分验证。CRT 分派 221 个入口、903 次调用，210 项单测、Core CRT、SEH、Win32 JS、同步检查和双项目账本通过。未验证剩 ReBF2 184 项、ReMaple 134 项，另有 4 项可选 FLS 缺失。
- 范围限客户文件与 C locale。未覆盖标准控制台描述符切换、输入缓冲预读、宽字符扫描及完整本地化。内部缓冲上限 16 MiB，与文件覆盖层一致。未跑浏览器、旧检查点或性能测试。回退到 Core `ceae054`、ReBF2 `3caed12`，ReMaple 保持 `5a27034`。

### S11.2–4、S11.6 客户工作目录、只读属性与变更通知

- ReBF2 `90ee89d` 将 _chdir、_getcwd、Win32 路径解析和文件覆盖层接到同一进程工作目录。_chmod 覆盖只读标记、拒绝写入与删除、恢复、复制和属性枚举。_tempnam 验证候选名分配、冲突跳过和不创建文件。临时名序号、工作目录随新检查点保存。
- FindFirstChangeNotificationA 原先固定失败。现在由客户目录、文件创建删除、移动复制、大小、写入和属性变更触发。验证非递归与子目录筛选、重复等待、重置、错误句柄和关闭。主线程重置通知后，被唤醒工作线程仍取得成功和原 LastError。未监听宿主文件、访问时间或安全描述符变更。
- 新增 5 项部分验证。Kernel 122 个入口 1043 次调用，CRT 224 个入口 929 次调用。210 项单测、文件层、Core 等待、CRT、Win32、同步检查和双项目账本通过。未验证剩 ReBF2 179 项、ReMaple 134 项，另有 4 项可选 FLS 缺失。
- 未覆盖分盘工作目录、只读属性跨会话持久化或完整检查点恢复。历史阿曼湾冷暖日志各调用 84 次通知创建，本次未重跑浏览器场景或性能测试。回退到 Core `b20c8c4`、ReBF2 `1f9b2cf`，ReMaple 保持 `5a27034`。

### S11.2、S11.5、S11.6 Novint 参数与向量

- ReBF2 `1eea220` 通过链接 Wasm 的 thiscall 入口验证 67 个方法、252 次调用。4 个向量方法覆盖引用返回、赋值、隐藏输出、别名、归一化和零向量。Constant、ControlBox 和 Envelope 的 26 个参数方法覆盖字段类型、大小写、标量、数组边界及输出方向。部分 GetVar 只检查名字，继承的 forceScale 与 manualStart 引用会写回对象。
- 另 37 个重载在锁定 DLL 中只有 XOR AL,AL 和 RET。逐个核对指令、方法名单和栈清理，再用已知与未知字段确认返回失败且不改对象或输出。只对这些有原库证据的拒绝路径计部分验证。所有入口均检查线程、ESP、保留寄存器、LastError 和返回地址。
- 212 项单测、Core 两种内存的 JS 用例、同步检查和双项目账本复验通过。未验证剩 ReBF2 112 项、ReMaple 134 项，另有 4 项可选 FLS 缺失。未覆盖构造与虚表分派、真实设备、x87 精度完全一致或游戏场景。数组负索引安全拒绝。未跑性能测试。回退到 Core `06fe039`、ReBF2 `90ee89d`，ReMaple 保持 `5a27034`。

### S11.2、S11.5、S11.6 Novint 参数对象与虚表

- ReBF2 `8a76d52` 通过链接 Wasm 验证 12 个新增入口、48 次直接调用，另从客户虚表调用名称、类型、描述表、参数读写、命令及删除入口。对照锁定 DLL 的直线构造指令，按字节核对 Constant、ControlBox、Envelope 的 32、288、64 字节布局和填充区。虚表指针按目标核对，每类验证第 0–41 槽，转发包装指向对应类型入口。
- 验证默认名和独立名称所有权、字段描述表、标量转换、双精度数组文本首项、按索引命令、分隔符修改、单个和数组释放。Core 另验逆序析构、保留存储及越界拒绝。描述表为只读用途，未实现其虚调用、基类析构后的虚调用、自定义子类、完整命令语法或第 42–43 槽的设备效果创建。
- 213 项单测、Core JS、同步检查和双项目账本通过。ReBF2 剩 100 项未验证，ReMaple 剩 134 项未验证及 4 项可选 FLS 缺失。未跑浏览器、实体设备或性能测试。回退到 Core `b4cfada`、ReBF2 `1eea220`，ReMaple 保持 `5a27034`。

### S11.2、S11.3、S11.5、S11.6 Novint 设备输入与效果创建

- ReBF2 `f612313` 将 Haptics 的 IAT 项改为进程共享数据，保留后续入口编号。链接 Wasm 核对 BF2.exe 导入地址，测试默认无设备和两台模拟设备。覆盖应用数据复制、枚举、重复选择、位置、按钮边沿、鼠标来源、设备移除和释放。锁定 DLL 静态核对字段偏移和 14 个入口的栈清理。
- 通过客户栈、设备和虚表第 42、43 槽创建效果。可选 hapticDevices 提供采样数据和效果工厂，工厂持有返回的客户接口，缺失时保留输出。默认无驱动、不产生力反馈。未验证真实设备、客户效果接口后续调用、完整检查点迁移或浏览器场景。
- 14 个方法共 39 次直接调用，另核对 1 个数据导出。Novint 静态 96 项现均有部分证据。新增设备选项只改变测试入口源码摘要，原有 703 次导出调用结果一致。214 项单测、Core JS、同步及双项目账本通过。未验证剩 ReBF2 85 项、ReMaple 134 项，另有 4 项可选 FLS 缺失。未跑性能测试。回退到 Core `a13c7f3`、ReBF2 `8a76d52`，ReMaple 保持 `5a27034`。

### S11.2、S11.4–6 MSVCP71 文件流、数据与异常

- ReBF2 `ca31941` 补齐剩余 32 个 MSVCP71 导入的部分证据。新增 21 个常规入口、9 项数据绑定与 2 个抛出异常的入口。常规测试累计 195 个入口、464 次调用。覆盖递归锁、facet 注册、两个 BF2 格式回调、二进制文件往返、流缓冲区增长和定位。istrstream 析构使用手工布局，未验证完整构造链。
- 异常搜索和展开仅对指向已绑定 CRT __CxxFrameHandler 槽的指定 VC71 跳板直接分派。其余保留原路径。独立验证 bad_alloc 与 out_of_range 的类型、消息、顶层过滤和退出码，未穷举 catch 和展开路径。
- 两种步长（1、4096）报告一致，216 项单测、Core JS、同步和双项目账本通过。ReBF2 剩 53 项未验证，ReMaple 剩 134 项未验证和 4 项可选 FLS 缺失。未重跑浏览器或性能测试。回退到 Core `a995a99`、ReBF2 `f612313`，ReMaple 保持 `5a27034`。

### S11.2–6 客户进程、Shell、位图字体和 D3DX 分派

- ReBF2 `ba8c925` 新增 9 个系统接口、36 次调用。客户令牌不持有特权，覆盖关闭、权限检查、LUID 查询、前态长度和未分配结果。三个进程启动接口仅验证拒绝路径，不调用宿主。位图字体不支持复杂排版和轮廓，核对无效 DC、查询和输出保留。
- SHFileOperationW 复用虚拟卷的共享与路径检查。验证单文件中文路径、复制、移动、改名、删除、冲突和拒绝多文件列表。未实现目录树、交互确认、回收站和覆盖选项。
- 更正此前按 JS 分支判断的两个 D3DX 导入。FX 构建的所有相关 IAT 槽均指向 D3DX9_25 客户导出。步长 1 和 4096 下核对空设备和空表面的 HRESULT、输出区及寄存器，未验证成功渲染或其他构建的宿主回退。
- 218 项单测、Core JS、同步及双项目账本通过。ReBF2 剩 42 项未验证，ReMaple 剩 134 项未验证及 4 项可选 FLS 缺失。未复跑浏览器或性能测试。回退到 Core `8a229fc`、ReBF2 `ca31941`，ReMaple 保持 `5a27034`。

### S11.2–6 AVI 写入、时间区域数据和数学回调

- ReBF2 `62b7bb0` 增加 8 个 AVI 入口的 26 次调用。单个自底向上的 BI_RGB 视频流，24/32 位，追加一帧后生成完整 RIFF 和 idx1。使用虚拟卷 16 MiB 限制，写入时阻止覆盖和删除，最后一个流引用释放后关闭文件。仅支持无界面 DIB 透传，不支持其他压缩、音轨或录制中存档恢复。
- `node tests/system_dispatch.mjs --avi` 的客户文件直接通过管道交给 FFmpeg。两帧 2×2 BGR24 像素逐字节匹配，行填充正确。Core 另验 32 位帧、写入失败后重试、容量边界和引用释放。未复跑实际游戏录制场景。
- VC71 增加 16 次 CRT 调用。_Gettnames 提供独立英文 C 时间快照，_Strftime 校验快照存活和内容。未实现任意区域数据。__setusermatherr 登记和清除客户 cdecl 回调，模拟 sqrt、pow、log、exp 异常响应，检查参数、返回值、errno 和 x87 栈。Core 另验嵌套记录。未覆盖内联数学指令或下溢。
- 218 项单测、Core JS、同步和双项目账本通过。ReBF2 剩 32 项未验证，ReMaple 剩 134 项未验证及 4 项可选 FLS 缺失。未跑浏览器或性能测试。回退到 Core `0c0e8f4`、ReBF2 `ba8c925`，ReMaple 保持 `5a27034`。

### S11.2–6 ReMaple 离线 WinINet

- ReMaple 本地 `9e76143` 在继续启动模式注册 24 个入口，与 Core 的 `runtime/offline_internet.hpp` 逐字节对照。默认资源表为空，未登记的请求失败。仅显式注入内存响应，未接入真实 HTTP、FTP、DNS、登录或持久化。
- 原生与 Wasm 测试使用项目实际启动白名单、注册表、x86 栈和访存函数。覆盖 ANSI 和宽字符入口的 ASCII 子集、会话和子句柄关闭、二进制短读、EOF、定位、状态和长度查询、分段提交与字节核对。回调只交换指针，限制零上下文。Cookie 存储和 FTP 下载到只读卷只验失败。没有在游戏中观测到这些入口，均为隔离部分证据。
- 兼容性与网络测试因白名单变化重跑，原生及 Wasm 均通过。两套 Wasm 配置的 startup.cpp 语法检查、220 项单测及双项目账本通过。ReMaple 未验证 110 项，另有 4 项可选 FLS 缺失。ReBF2 保持 `62b7bb0`，未验证 32 项。未跑浏览器或性能测试。回退到 Core `5495f7f`、ReMaple `5a27034`。

### S11.2–6 客户描述符、进程边界、区域与回环

- ReMaple 本地 `54d892c` 在继续启动模式注册 21 个入口。新测试与 WinINet 测试共用实际注册表和白名单的提取逻辑、x86 栈与寄存器检查。另复验现有 FormatMessageA 缺少插入参数的失败路径。合计新增 21 项部分证据，AdjustTokenPrivileges 仅核对无效句柄和 ABI，保留未验证。
- SID 分配与释放、绝对安全描述符、空与缺席 SACL、显式 SID 新建 ACL、拒绝项排序、审计项及本地 LUID。未实现旧 ACL 合并或真实令牌。快照访问和子进程启动沿用拒绝策略，只验失败。枚举两个英文区域，模拟回调提前终止和继续。FormatMessageW 仅支持部分英文系统消息。
- ICMP 仅模拟客户 IPv4 回环，核对 32 位响应布局、重叠缓冲、无负载、失效句柄和非回环拒绝。不使用宿主网络或查询宿主进程。
- policy、registration、compat、internet、network 原生与 Wasm 测试、两套启动语法检查、223 项单测及双项目账本通过。ReMaple 剩 89 项未验证及 4 项可选 FLS 缺失，ReBF2 保持 `62b7bb0`，剩 32 项未验证。未跑浏览器和性能测试。回退到 Core `cb0b66b`、ReMaple `9e76143`。

### S11.2、S11.5–6 WZ 类工厂和 PCOM

- [导出测试基线](../baselines/maple-exports.json) 覆盖 7 个 DLL 的 DllCanUnloadNow 和 DllGetClassObject。原生和 Wasm 运行已翻译入口，逐条对照重定位后的指令字节，核对栈、寄存器和输出边界。覆盖 15 个类、32 次模拟 QueryInterface、未知类、空输出和三种模块锁计数。使用模拟工厂、时钟和预设模块状态，未验证完整初始化。
- 从调用方核对 4 个 PCOM 入口的参数数目和 cdecl 清栈。PcRootNameSpace 验证设置、重复设置、读取、清空和引用计数。PcCreateObject、PcSerializeObject、PcSerializeString 仅验证失败路径。
- 226 项单测和双项目账本通过。ReMaple 新增 18 项部分验证，累计 699 项，剩 71 项未验证、4 项可选 FLS 缺失。ReBF2 保持 1192 项部分验证、32 项未验证。未跑浏览器和性能测试。回退到 Core `1cc3cac`，项目保持 ReMaple `54d892c`、ReBF2 `62b7bb0`。

### S11.2、S11.5–6 Miles Quick 音频接口

- [Miles 基线](../baselines/maple-miles.json) 记录原生和 Wasm 各 48 次调用，覆盖 12 个 mss32.dll 导出。复用 WZ 测试的翻译代码提取和临时编译流程。执行时核对重定位后的指令字节、返回地址、栈平衡、非易失寄存器、嵌套计数与锁计数。
- 模拟底层设备、文件类型和分配器。验证禁止启动、驱动失败、重复启动、内存不足、调用方缓冲区所有权、状态转换、音量、播放前和播放中定位、时长、停止、手动卸载、关机时自动卸载和短路径规范化。只验证隔离路径，不涉及真实 PCM、设备等待、异步播放结束回调或浏览器音频。
- 229 项单测和双项目账本通过。ReMaple 711 项部分验证、59 项未验证、4 项可选 FLS 缺失。ReBF2 1192 项部分验证、32 项未验证。未跑性能测试。回退到 Core `5759849`，项目保持 ReMaple `54d892c`、ReBF2 `62b7bb0`。

### S11.2、S11.5–6 NMCO 和 IJL 导出

- [辅助模块基线](../baselines/maple-aux.json) 在原生和 Wasm 各执行 31 次翻译入口。逐条比对重定位后的指令，检查普通返回、cdecl 调用方清栈、stdcall 被调方清栈、非易失寄存器及 SEH 链恢复。
- 8 个 nmcogame.dll 入口覆盖四参数转发和回调结果、释放钩子、配置选项、地区表查找与切换、回调清空、短 ASCII 地址转换。使用单线程、模拟原子操作和本地查找表，验证每次退出均解锁。未测试并发、地址持久化或外部服务。
- 4 个 ijl15.dll 入口覆盖默认参数、两处分配失败、正常与部分初始化后的释放，以及空输入输出下两种模式返回 -8。第二处分配失败仍保留函数表，显式 ijlFree 后模拟分配器无存活块。未验证像素编解码，使用模拟 CPU 选择和分配器。
- 232 项单测和双项目账本通过。ReMaple 部分验证 723 项、未验证 47 项、可选 FLS 缺失 4 项。ReBF2 部分验证 1192 项、未验证 32 项。未跑浏览器及性能测试。回退到 Core `f044fbc`，ReMaple `54d892c`、ReBF2 `62b7bb0` 保持不变。

### S11.2、S11.5–6 Flash 控制流与 ZLZ 过滤器

- [Flash 基线](../baselines/maple-flash.json) 覆盖 5 个入口，原生和 Wasm 各 17 次。核对 Gr2D_DX8 的解析顺序与调用点。两个零参数入口以等效 cdecl/0 表示，无法从普通 RET 区分 stdcall/0。验证设备转交、空输入、影片或视图缺失、模拟加载、绘制范围、帧推进阈值、最后一帧的状态和释放。模拟影片对象，不验证 SWF 解码和像素。
- [ZLZ 基线](../baselines/maple-filters.json) 覆盖 3 个导出。每个后端测试 10 次压缩流创建、8 次解压流创建、18 次关闭，核对等级截断、长度边界、虚析构、锁计数和对象池复用。使用预填充对象池、单处理器锁、模拟 zlib 初始化和结束，不验证数据压缩与解压。
- 共用翻译代码读取器增加源文件前缀参数，原有三个基线只有测试代码哈希变化。239 项单测和双项目账本通过。ReMaple 部分验证 731 项、未验证 39 项、可选 FLS 缺失 4 项。ReBF2 部分验证 1192 项、未验证 32 项。未跑浏览器和性能测试。回退到 Core `baeb4ea`，ReMaple `54d892c` 和 ReBF2 `62b7bb0` 保持不变。

### S11.2、S11.4–6 旧版 CRT 运行时

- ReMaple `125a89e` 的继续启动路径新增 8 个直接注册和 VC71 exit 别名。[共享实现](../../runtime/guest_crt.hpp) 覆盖 i386 div_t 商和余数、默认 C 区域的 _mbsstr、两套 CRT 的 type_info 缓存释放、默认 terminate 与 _purecall。除零和有符号溢出拒绝执行，未模拟算术异常。未覆盖多字节代码页和自定义终止处理程序。
- legacy 夹具使用实际注册表与白名单，检查参数、寄存器、边界和模拟 ExitProcess(3)。registration 与 io 核对 VC71 exit 绑定、退出回调逆序清空和退出码传递。未在游戏进程触发异常退出。
- legacy、io、registration、policy、internet、compat、network 原生和 Wasm 测试、双端启动语法、242 项单测及双项目账本通过。ReMaple 部分验证 740 项、未验证 30 项、可选 FLS 缺失 4 项。ReBF2 部分验证 1192 项、未验证 32 项。未跑浏览器及性能测试。回退到 Core `60ead5a` 和 ReMaple `54d892c`，ReBF2 保持 `62b7bb0`。

### S11.2、S11.4–6 CRT 数据导入与 VC71 抛出入口

- ReMaple `df3b0c8` 注册两个独立的 _adjust_fdiv 标志，VC71 _iob 使用 20 个 32 字节记录，前三项由现有 CRT 文件表初始化。__iob_func 优先返回加载器已绑定的 VC71 表。slots 原生和 Wasm 测试使用真实数据注册、分配和 IAT 写入分支，模拟堆和内存代次，验证分配失败、重复导入、读写隔离、标准流身份和重建。未验证扩展槽的动态文件分配。
- VC71 _CxxThrowException 复用两参数 VC8 入口。registration、throw、unwind 验证别名、重抛选择、清理回调和落点。未验证 WzFlashRenderer 的 VC71 完整异常链，__CxxFrameHandler 仍未验证。
- `python3 -B tests/maple_crt_boot.py ../MapleStory_v083_Recompile` 使用独立目录编译启动、CRT、音频和剪贴板等变更单元，复用已有 Wasm 构建其余对象。离线浏览器启动到预期的 connection_error，退出码 0，fallback=0。Wasm `9807d55b6f5303077332f9356a027aee2d80a66a2c7c736f7b8edb2c5dc088a4`。未重跑在线场景或性能测试。
- 双端启动语法检查、245 项单测和双项目账本通过。ReMaple 部分验证 744 项、未验证 26 项、可选 FLS 缺失 4 项。ReBF2 部分验证 1192 项、未验证 32 项。回退到 Core `039cbae` 和 ReMaple `125a89e`，ReBF2 保持 `62b7bb0`。

### S11.2、S11.5–6 位图资源与软件 GDI

- ReMaple `6300583` 在 continue_startup 下提供 LoadBitmapA。bitmap 双端夹具通过实际注册表加载合成 PE32 主程序和附加模块内的 32 位 DIB，覆盖数字、#编号、混合大小写名称、损坏资源、无效模块和分配失败。未提供 OEM 位图。
- 校验 imports_init 注册顺序，GetStockObject 以最后生效的 GDI 实现为准。检查画笔和画刷身份、对象释放，以及内存 DC 的 BitBlt 复制、裁剪、同 DC、PATCOPY、SRCINVERT 和失败路径。使用模拟堆和窗口，未覆盖真实窗口绘制或全部光栅操作。
- bitmap、ui、policy、legacy、internet、compat、network 原生和 Wasm 夹具、启动语法检查、248 项单测及双项目账本通过。离线浏览器到预期 connection_error，fallback=0，Wasm `931578c314e5f04f7c407645bd17af179f574c198de1a2db83bb049df8e75042`。未重跑在线或性能场景。
- ReMaple 部分验证 747 项、未验证 23 项、可选 FLS 缺失 4 项。ReBF2 部分验证 1192 项、未验证 32 项。回退到 Core `fe8f3bd` 和 ReMaple `df3b0c8`，ReBF2 保持 `62b7bb0`。

### S11.2–4、S11.6 客户进程令牌与跨项目用例

- ReMaple `f471c71` 用空权限令牌替代 OpenProcessToken 固定拒绝路径。只接受当前进程或具备查询权限的客户进程句柄。令牌权限仅限查询和调整，关闭走 CloseHandle，启动时重置。AdjustTokenPrivileges 对非空请求返回成功并设置 ERROR_NOT_ALL_ASSIGNED。没有宿主令牌、真实授权或跨进程身份。
- `tests/token_cases.json` 提供 9 组输入与预期值。ReMaple policy 原生及 Wasm、ReBF2 已链接 Wasm 的 `tests/token_dispatch.mjs` 逐组检查结果、LastError、前态长度、缓冲区哨兵和关闭后失效。BF2 检查线程、返回地址、栈和非易失寄存器，Maple 夹具检查处理器入口栈与非易失寄存器。compat 和 io 另测无效输出、进程权限与句柄类型隔离。
- 启动语法、248 项单测、双项目账本与隔离离线启动通过。ReMaple Wasm `daa64abcad6ea0a78864a04e0fb8e2bb366f9a68ec69c4a9309c1117547d2aec` 到预期 connection_error，fallback=0。未复跑在线、性能场景或完整新旧版本对照。现有场景调用计数保留原基线。
- ReMaple 部分验证 748 项、未验证 22 项、可选 FLS 缺失 4 项。ReBF2 部分验证 1192 项、未验证 32 项。回退到 Core `78c479e` 和 ReMaple `6300583`，ReBF2 保持 `62b7bb0`。

### S11.2、S11.5–6 ReBF2 离线语音对象和 Bink 声音后端

- ReBF2 `6567f48` 按客户对象跟踪构造、初始化失败、更新、关闭、销毁及地址复用，拒绝无效 this。BinkSetSoundSystem 区分回调缺失和声音后端不可用，不调用客户音频函数。打开影片后错误更新为解码器不可用。此版本没有导入 BinkGetError，夹具直接检查该处理器与借用字符串。未实现语音通话、视频解码或声音播放。
- [离线回放](../baselines/bf-oman-offline-services.json)使用 `python3 -B tools/game_calls.py` 的独立临时浏览器。冷启动及重载均通过 11 个检查点，各创建和销毁两个语音对象，分别调用 Update 1073 和 1067 次，各调用 Initialize 1 次、BinkSetSoundSystem 5 次。相对 bf-oman-api，冷启动 434 个调用键无增减，重载 430 个，少 GetKeyboardLayout、GetKeyboardState、MapVirtualKeyExA、ToAsciiEx，与 bf-oman-0f9c044 的重载差异相同。两轮各有 3 个画面哈希相同，未判定整轮逐帧一致。未运行性能测试。
- 历史分派夹具 `3d5d8e9` 在 FindFirstChangeNotificationA 预期 50，当前版本返回 3。[旧启动归档](../baselines/bf-stack-bf65766.json)对应的 `bf65766` 与当前启动逐调用对照在索引 85187 的 CreateDirectoryW 首次出现差异，原因待查。保留原归档，不能据新结果断言与上述版本等价。
- 本轮以改动前的 ReBF2 `62b7bb0` 为对照，用 Core `002e4ab` 已归档的 8 组结果锁定参考摘要。运行 `tools/compare_dispatch.py`，[3094 次共同调用](../baselines/bf-dispatch-offline.json)一致。启动审计的临时返回地址避开客户析构入口，`tools/boot_evidence.py` [校验 86756 次直接及 10 次恢复调用](../baselines/bf-stack.json)，99 项启动接口，停止于预期 WebGPU 设备创建边界。扩充后的 optional 夹具覆盖 12 项、22 次调用。客户导出夹具只有测试入口源码摘要变化。
- 249 项单测及双项目 API 账本通过。ReBF2 部分验证 1195 项、未验证 29 项，ReMaple 部分验证 748 项、未验证 22 项、可选 FLS 缺失 4 项。两项目 774 个实调项均有部分证据，未作完整 L1/L2 结论。回退到 Core `002e4ab`、ReBF2 `62b7bb0`，ReMaple 保持 `f471c71`。

### S11.2、S11.4、S11.6 目录差异归因与键盘翻译对照

- 用 `python3 -B tools/compare_boot.py ../Battlefield2_Recompile bf65766 <输出文件> --directory-delta` 复查[目录差异](../baselines/bf-directory-delta.json)。旧版和当前版各自匹配此前固定的启动摘要。第三份临时副本只在 CreateDirectoryW 使用旧版路径解析，86,766 次调用均与旧版一致。正常 `--audit` 仍要求逐调用完全相同，复跑与 `62b7bb0` 的严格对照通过。
- 7 处差异中，索引 85187 的空字符串现在按工作目录处理，索引 85190–85194 的 5 个扩展路径前缀解析到已有目录。六次返回从 1 变成 0，LastError 为 183。85188 为根路径，只有入参 LastError 从 2 变成 183，返回及出参错误一致。上述归因只解释两版差异，不证明 Windows 对空字符串的错误码，也未把旧路径恢复到运行时。
- ReBF2 `803c522` 修复 CRT 分派变化后失效的输入观察点。仅在临时回放副本中用 `python3 -B tools/game_calls.py ../Battlefield2_Recompile <未使用的输出文件> --two-frame-join` 做[两帧 Escape 试验](../baselines/bf-oman-join-two.json)。保留 DOM 确认和默认单帧路线，另给试验加入部署超时。冷暖两轮均在 495 帧按下、496 帧读取、497 帧松开。两轮各覆盖 434 项、11 个检查点，W 的按下与释放分别在 795 和 825 帧读取。相较 bf-oman-api，调用频次分别有 114 和 119 项不同，各有 loading、selection 两个画面摘要相同。
- 9 份带输入跟踪的归档共 18 轮。按事件先后区分同一帧内的读取和松开。首次读取 Escape 时仍按住的 11 轮均调用 GetKeyboardLayout、GetKeyboardState、MapVirtualKeyExA 和 ToAsciiEx，已经松开的 7 轮均未调用，队列无丢弃。该关联无法代替未跟踪场次的事件证据，也不保证以后每轮调度都相同。
- 清单新增实调接口行为检查，只有 ABI 或仅列出测试名称的记录不能通过。256 项单测、ReBF2 input.mjs 和 scene_input.py 通过。未做性能测试。回退到 Core `d22a75d`、ReBF2 `6567f48`，ReMaple 保持 `f471c71`。

### S11.2–3、S11.5–6 ReMaple 任务内存和 PCOM 生命周期

- `tools/api_ledger.py` 复用项目生成的 x86 翻译块，从锁定的 PE 文件核对导出、调用点及执行指令字节。夹具校验返回地址、栈平衡、栈哨兵、非易失寄存器、异常链和锁状态。原生和 Wasm 分别执行 205 次导出调用，断言通过且报告相同。镜像和提取源码仅存在于临时目录。
- [ZtlTaskMem](../baselines/maple-taskmem.json) 分配 89 次、释放 93 次、重分配 15 次。验证四种小块容量、空闲链复用、首池耗尽、空指针释放、原址缩小、零大小保留指针，以及普通和按位取反的大小头。扩容逐字节检查旧数据，模拟底层堆及无竞争锁，未覆盖内存耗尽、异常展开和多线程争用。
- [PCOM](../baselines/maple-pcom.json) 初始化 3 次、清理 3 次、终止 2 次。覆盖模块路径查询失败、仅文件名、重复初始化、空桶、模拟 DllCanUnloadNow 返回 S_FALSE 时保留库并恢复引用计数，以及递归锁下清理和根对象 Release。未加载或卸载真实 DLL。调用点没有传栈参数，普通 RET 无法区分 cdecl/0 与 stdcall/0，账本用 cdecl/0 等价表示。清理和终止的返回值在所测调用点被忽略。
- 这些导出在历史场景仅有动态解析记录。另查到 nmconew.dll 的 NMCO_MemoryFree 导出地址 0x1049f600 未在当前生成的 dispatch.cpp 注册，未沿用 nmcogame.dll 的同名实现证据。
- 259 项单测、双项目账本通过。ReMaple 部分验证 754 项、未验证 16 项、可选 FLS 缺失 4 项；ReBF2 部分验证 1195 项、未验证 29 项。未改运行时或重跑浏览器、性能任务。回退到 Core `ceb2425`，ReBF2 保持 `803c522`，ReMaple 保持 `f471c71`。

### S11.2、S11.3、S11.6 客户进程诊断

- ReBF2 `f038634` 新增 32 次隔离调用。IsBadCodePtr 检查导入槽、镜像范围和虚拟页执行权限，未细分 PE 节或指令边界。EmptyWorkingSet 检查进程权限，仅丢弃可重建的客户文件读取缓存，保留偏移和修改内容。
- MiniDumpWriteDump 只向空白可写客户内存文件写入模拟 XP 系统、进程及模块信息，仅支持标志为零且无回调的路径，不含线程上下文或内存快照。用 i686 MinGW 头核对布局和签名。
- [新旧对照](../baselines/bf-dispatch-diagnostics.json) 的 8 组原有用例共 3103 次调用一致。启动对照及 260 项单测通过。新增接口无历史场景调用，本轮未重跑浏览器或性能任务。ReBF2 1198 项部分验证、26 项未验证，ReMaple 754 项部分验证、16 项未验证、4 项可选缺失。回退到 Core `4ae59fc`、ReBF2 `803c522`，ReMaple 保持 `f471c71`。

### S11.3、S11.6 临界区与同步对象

- ReBF2 `896e309` 将 JS 分派的临界区初始化、进入、尝试进入、离开、删除及事件置位、复位、互斥量和信号量释放接入 Core 的 web/win32.mjs。客户调度器负责阻塞和通知。保留原 Wasm 快速路径。补回上轮遗漏的执行页判断和模块转储生成器，sync_web.py 已检查生成内容一致。
- [原有 8 组对照](../baselines/bf-dispatch-sync.json) 3137 次调用一致。新增 8 次客户分派调用覆盖两个线程的递归持锁、部分释放、等待恢复、最终交接及 LastError。4 个静态导入同时保留 JS/Wasm 对照。TryEnterCriticalSection 仅在 Core JS 测试覆盖，未计为 BF2 导入。另测无效范围、非持有者释放、模块名 UTF-16 和执行页撤销。
- 启动对照、双项目账本、260 项单测及 node tests/win32.mjs 通过。未复跑浏览器或性能任务。回退到 Core `9695798`、ReBF2 `f038634`，ReMaple 保持 `f471c71`。

### S11.3、S11.4、S11.6 线程句柄与退出清理

- ReBF2 `3436d80` 接入 web/win32.mjs 的 coreKernelHandles。迁移 OpenProcess、CreateThread、ResumeThread、TerminateThread、GetExitCodeThread、GetThreadTimes、GetProcessTimes、三种命名同步对象的创建及两种等待入口。coreCleanupThread 统一线程服务退出、CRT 与 Winsock 线程缓冲释放和互斥量遗弃。调度器仍由项目持有。
- [8 组旧用例](../baselines/bf-dispatch-handles.json) 3145 次调用一致。另增 12 次分派调用，验证关闭最后一个句柄后任务继续运行、重复关闭不减引用、错误类型与截断输出。GetThreadTimes 新增线程句柄检查，GetProcessTimes 要求进程查询权限。时间仍取模拟运行时钟。ResumeThread 和 WaitForMultipleObjects 在 Core JS 测试覆盖，未计入 BF2 导入。
- 260 项单测、node tests/win32.mjs、node tests/wait.mjs、启动对照和双项目账本通过。未重跑浏览器或性能任务。回退到 Core `aba63f2`、ReBF2 `896e309`，ReMaple 保持 `f471c71`。

### S11.2、S11.5、S11.6 会话数据保护

- ReBF2 `7ad6096` 将已有 sessionProtection 移到 Core web/win32.mjs，保持原有导出。CryptProtectData、CryptUnprotectData 仅支持同一虚拟机内的 WebCrypto 会话数据，不兼容 Windows DPAPI 记录，不持久化密钥。注册表校验两个描述指针的方向，补充 mixerClose 的非阻塞分类和 fastcall 栈检查。
- 通过实际 Wasm 导入和异步 execute 返回进行 9 次合成数据调用。检查二进制和空输入、UTF-16 描述、附加数据、无效地址、拒绝提示及不支持的标志、LocalFree 重复释放、调用线程、寄存器和栈。未记录随机密文。两次结果摘要一致。[8 组旧用例](../baselines/bf-dispatch-session.json) 3157 次调用一致。
- 262 项单测、session_protection.mjs、win32.mjs、启动对照和双项目账本通过。ReBF2 1200 项部分验证、24 项未验证，ReMaple 754 项部分验证、16 项未验证、4 项可选缺失。未复跑浏览器或性能任务。回退到 Core `ba1f730`、ReBF2 `3436d80`，ReMaple 保持 `f471c71`。

### S11.4、S11.6 CRT 文件流

- ReBF2 `7b6ca11` 通过 Core web/crt.mjs 统一 fopen、_wfopen、getc、fgetc、fgets、fread、ungetc、fgetwc、fputwc、ungetwc、ftell、fseek、fgetpos、fsetpos 和 rewind 的文件流逻辑。保留项目文件系统、地址分配与刷新入口。内联读取也使用相同的文本转换和回推状态。
- 支持一次单字节替换回推，扫描预读保留未消费字节，定位成功清除回推。宽字符仅测二进制小端单元，ungetwc 仍要求与原内容相符。fgets 在读取前校验目标容量。追加写在实际写入时取文件末尾，区分只读文件和只读模式。负偏移导致 fseek 失败时沿用旧路径的 errno 行为。
- [8 组对照](../baselines/bf-dispatch-stream.json) 3166 次原调用一致。另增 39 次分派调用，覆盖交替追加、只读拒绝、无效范围、关闭后访问和位置溢出。启动对照、双项目账本、262 项单测、node tests/crt.mjs 及 node tests/win32.mjs 通过。未重跑浏览器或性能任务。回退到 Core `a2ca5fa`、ReBF2 `7ad6096`，ReMaple 保持 `f471c71`。

### S11.3、S11.4、S11.6 文件共享权限

- ReBF2 `ff0ca18` 先修正并发打开和映射用例的共享参数，显式允许读写，旧运行时的 kernel 报告与 Core `81e2c45` 完全相同。[8 组对照](../baselines/bf-dispatch-sharing.json) 使用该提交作为旧版，3205 次调用一致。
- ReBF2 `0d91fbc` 将 CreateFileA/W 迁入 coreOpenFile。与 fopen、_wfopen 共用双向共享检查。CRT 默认允许读写共享。按底层文件对象匹配路径别名，在截断前拒绝冲突。仅覆盖客户文件的打开行为，未放宽已有的移动和删除限制。
- 9216 组访问和共享掩码组合及跨 CRT/Win32 打开测试通过。新增 26 次客户分派调用，覆盖 A/W 别名、元数据查询、独占、拒绝截断时内容和通知不变、关闭后重开。启动对照、双项目账本、262 项单测、node tests/win32.mjs 和 node tests/crt.mjs 通过。未复跑浏览器或性能任务。回退到 Core `81e2c45`、ReBF2 `7b6ca11`，ReMaple 保持 `f471c71`。

### S11.2、S11.5、S11.6 无 MCI 设备时的 WinMM 命令

- ReMaple `d06e950` 在 V083_CORE_WINMM 启用时为 mciSendCommandA 注册 4 参数处理函数。MCI_SYSINFO 支持查询已安装及打开的设备数，MCI_CLOSE 支持关闭全部空设备。PCM 播放通道不作为 MCI 设备发布。未实现媒体播放和通知，关闭适配时沿用旧实现。
- 用 i686 MinGW 核对结构、常量和参数。原生与 Wasm 分别执行 14 次新命令，检查覆盖已解析的分派槽、寄存器和栈、输出保护字节、越界及互斥标志。262 项单测及双项目账本通过。ReMaple 755 项部分验证、15 项未验证、4 项可选缺失。auxGetNumDevs 仍仅有固定返回值。未复跑浏览器或性能任务。回退到 Core `4066b9e`、ReMaple `f471c71`，ReBF2 保持 `0d91fbc`。

### S11.2、S11.5、S11.6 ReMaple 顶层异常过滤器

- ReMaple `ee4d820` 接入 runtime/guest_filters.hpp，SetUnhandledExceptionFilter 交换进程级回调，UnhandledExceptionFilter 调用已安装的回调。继续启动模式下注册 VC7.1 __CppXcptFilter，非 C++ 异常返回继续搜索。沿用 ReBF2 的无界面处理方式，缺省、递归进入及无效结果均返回执行处理程序。
- 从启动注册表提取 3 项入口，在原生及 Wasm 上验证回调参数、过滤器替换、递归保护、恢复执行及模拟非局部跳转后原深度再次调用。客户回调由测试模拟，未验证跨线程异常或真实游戏异常落点。原有 RtlUnwind 用例仍通过。
- 重新运行启动策略变化影响的 8 组原生与 Wasm 测试，检查启动文件 Wasm 语法。263 项单测和双项目账本通过，ReMaple 757 项部分验证、13 项未验证、4 项可选缺失。未复跑浏览器或性能任务。回退到 Core `6700e22`、ReMaple `d06e950`，ReBF2 保持 `0d91fbc`。

### S11.2、S11.5、S11.6 VC7.1 异常展开与成对回放

- ReMaple `0cc5a8b` 把 msvcr71.dll 的 __CxxFrameHandler 接到已注册的 VC8 __CxxFrameHandler3。仅对 msvcr71.dll 和 msvcrt.dll 忽略 DLL 名大小写，导出名仍精确匹配。原生和 Wasm 检查注册、EAX 中的 FuncInfo、值和引用捕获以及混合 SEH 清理。记录与客户回调由测试构造，尚未在游戏中观察到 VC7.1 入口。
- 用同一批对象分别链接对照和插桩版本。离线回放核对时钟输入、调用与解析，36,317 次导入中新增 LookupPrivilegeValueA 和 AdjustTokenPrivileges 各一次。音频、四转冷暖启动每次均调用 340 个接口，两版的调用、解析、缺失名单分别一致，未要求游戏中调用次数或帧哈希逐项相同。四转对照组首次热启动在技能场景中断，原因未确定，按相同条件重跑冷暖均通过。
- 后续可用 `python3 -B tests/maple_game_stack.py ../MapleStory_v083_Recompile 空目录 --paired` 同时采集两版。账本核对两侧 Wasm 哈希、栈返回，以及上述两项权限调用在五次启动中各出现一次。266 项单测及双项目账本通过。未做性能测试。回退到 Core `d32bbd6`、ReMaple `ee4d820`，ReBF2 保持 `0d91fbc`。

### S11.2、S11.3、S11.6 ReBF2 进程与线程优先级

- ReBF2 `5936d2a` 支持 6 个进程优先级类别、7 个线程相对级别。进程状态由同一进程的句柄共享，线程状态跟随任务。检查设置与查询权限、伪句柄、无效值、挂起、切换、退出和关闭。仅保存客户状态，不改变调度顺序或宿主优先级。
- 两个设置入口各执行 13 次。两个查询入口未列入静态导入，直接测试慢速分派，不计入覆盖分母。检查优先级字段序列化、旧存档默认值和无效值，未做整份存档恢复。未复跑 Oman，原场景次数仅说明曾调用 SetThreadPriority。
- 线程测试、267 项 Core 单测和双项目账本通过。重新采集客户导出证据，仅测试辅助文件哈希变化。未跑性能任务。回退到 Core `88d3524`、ReBF2 `0d91fbc`，ReMaple 保持 `0cc5a8b`。

### S11.2、S11.5、S11.6 ReMaple 输入法候选列表

- ReMaple `d85798c` 在收到 SDL 候选事件时复制当前页，用现有 ANSI 转换生成客户 CANDIDATELIST。ImmGetCandidateListA 支持第 0 个列表的长度查询、偏移、选择项、字符串及末尾填充。未收到候选数据时仍返回 0。系统继续拥有候选面板。
- 原生与 Wasm 使用同一组已注册入口和模拟候选数据，检查上下文隔离、短缓冲区不写入、无效地址、换页、关闭后迟到事件、提交及取消。原生 SDL 和 Wasm 输入法文件均通过编译器语法检查。浏览器未接入系统候选数据，未验证真实输入法面板；旧场景只记录动态解析。
- 267 项单测和双项目账本通过。未跑性能任务。回退到 Core `23967ef`、ReMaple `0cc5a8b`，ReBF2 保持 `5936d2a`。

### S11.2、S11.5、S11.6 ReMaple SEH3

- ReMaple `f7139d9` 在继续启动模式下注册 msvcr71.dll 和 msvcrt.dll 的 _except_handler3。两者使用相同的四参数 cdecl 处理程序。检查作用域父链，在客户 EBP 下调用过滤器，按内到外顺序退出 finally，并经现有 SEH 分派器转移到保存的检查点。
- 原生和 Wasm 验证两个注册入口、异常指针对、继续搜索、负值过滤结果、两层清理顺序、重复展开以及跨内层注册记录的跳转。使用合成记录和模拟客户函数。负值过滤器返回继续执行的处置码，现有外层分派器仍会终止该路径。未在真实游戏中触发，未验证清理时再次抛出异常。
- 受影响的原生与 Wasm 测试、启动文件语法检查、268 项单测及双项目账本通过。未跑性能任务。回退到 Core `996af75`、ReMaple `d85798c`，ReBF2 保持 `5936d2a`。

### S11.2、S11.4、S11.5、S11.6 VC7.1 错误退出和分配回调

- ReBF2 `b6aa16e` 与 ReMaple `cd8066e` 的 __security_error_handler 沿用各自的默认致命错误退出策略，客户进程退出码为 3。第二参数视为不透明客户数据。BF2 检查诊断、参数、栈和跳过正常退出回调，ReMaple 模拟 ExitProcess 并检查缺少出口时的拒绝路径。未验证自定义错误处理或原版 CRT 的具体诊断文本。
- ReMaple 继续启动模式下注册 VC7.1 的 _callnewh 和对应的处理函数设置入口。原生与 Wasm 检查空处理函数、替换、清除、重装、零和最大无符号长度、零和非零返回值。回调为模拟函数，未触发真实内存耗尽。
- 268 项单测、BF2 的 227 个 CRT 接口、受影响的原生与 Wasm 套件和双项目账本通过。新增三项均为独立证据，未跑游戏场景或性能测试。回退到 Core `fe5949a`、ReBF2 `5936d2a`、ReMaple `f7139d9`。

### S11.2、S11.5、S11.6 ReBF2 缺少 Bink 解码器时的调用

- ReBF2 `38bfe6b` 在打开失败后检查 CopyToBuffer、DoFrame、GetSummary、NextFrame、Pause 和 Wait 的空句柄与未知句柄，区分 OpenDirectSound 的默认设备与客户接口。检查错误字符串地址复用、客户栈、寄存器、输出区域不变及无新增视频事件。另测空地址、越界和未终止的路径。没有解码器或播放成功证据。栈宽取自固定 DLL 的导出表，返回类型参考 [Bink 接口声明](https://github.com/TheSuperHackers/bink-sdk-stub/blob/master/bink.h)及[旧版声明](https://github.com/osfarrapos/spree/blob/master/project2/Library/BinkSDK/bink.h)，错误文本属于本项目。
- [默认回放](../baselines/bf-oman-bink.json)和[同步输入](../baselines/bf-oman-bink-input.json)冷暖均通过 11 个检查点。各轮 Open 16 次、Close 8 次、SetSoundSystem 5 次、SetThreadPriority 5 次。新增 7 个入口只在独立测试中调用。与 bf-oman-api 相比四轮均少 4 个键盘转换接口，未增加接口，帧哈希和频次有差异。同步输入两轮各读取全部 8 次入队事件，Escape 首次读取时已释放，未观察到键盘转换。
- 本轮额外的两帧 Escape 试验在冷启动部署前超时，原因未确认，不计为通过。未改动既有两帧归档或超时条件。270 项单测和双项目账本通过。未做性能测量。回退到 Core `fca69f3`、ReBF2 `b6aa16e`，ReMaple 保持 `cd8066e`。

### S11.2、S11.5、S11.6 ReBF2 纹理图集与音频引擎导出

- ReBF2 `3c5f7a0` 对照 RendDX9 的导入槽、导出 RVA、fastcall 声明与实际栈清理。纹理图集配置对象覆盖两个独立实例、内联和堆路径、末尾分隔符、源缓冲区覆盖与虚析构。图集工厂覆盖空设备和两个对象共享同一 COM 设备，检查尺寸、引用计数和交错释放。使用真实引用计数分派，未绘制图像。
- BF2Audio 的 getSoundEngine 由启动路径动态解析。独立调用 7 次，核对同一对象、标量读写、上下限和恢复。使用零参数 cdecl 调用，原始源代码约定仍无法由 plain RET 唯一确定。未验证声音播放及分配失败。
- 31 次图集和 20 次音频相关调用在步长 1 与 4096 下的跟踪摘要分别一致。272 项单测和双项目账本通过，未测性能。回退到 Core `e05188c`、ReBF2 `38bfe6b`。ReMaple 本地 `cd8066e` 与公开 `49f2eaa` 的文件树一致。

### S11.2、S11.5、S11.6 ReBF2 渲染初始化

- ReBF2 `f5bae95` 在私有 Wasm 实例调用实际 RendDX9.initDll。模拟类管理器及各子系统启动，核对 19 个服务名和查询次序、4 次注册与启动次序。服务齐全时 AL 为 1，全部缺失或缺 FileManager 时为 0。验证一个 cdecl 栈参数的调用方式，未据此推断其他版本的签名。未启动真实渲染设备。
- 两种执行步长的跟踪摘要一致。273 项单测及双项目账本通过。未做性能测量。回退到 Core `a7edb80`、ReBF2 `3c5f7a0`，ReMaple 公开版保持 `49f2eaa`。

### S11.4–5 VC71 分配异常和 NMCO 动态调用

- ReMaple 本地 623dc2a，公开 main be78cf6，文件树一致。ReBF2 f5bae95 未改。回退基点为 Core d9e149e、ReMaple 本地 cd8066e 或公开 49f2eaa。
- VC71 的 _Nomemory 复用固定版本 CRT 的 bad_alloc，原生及 Wasm 验证抛出边界、异常类型、基类及派生类复制、16 个槽位耗尽、释放复用和内存重建。模拟分配器及抛出边界，未覆盖真实内存耗尽后的完整展开。
- 从 nmcogame 的回调槽调用 nmconew 的 NMCO_CallNMFunc，核对四个参数、寄存器、栈、释放锁及返回零。仅模拟锁与处理器查找失败。NMCO_MemoryFree 尚无对应译码入口。两个动态接口均未计入场景调用。
- 离线回放曾在第 56 个时钟事件失配，原配置重试通过。参考 b93a62b7dc0f、栈检查 a18c70453b6d，音频及四转冷暖各 340 个接口，调用、解析和缺失清单一致，四次栈检查错误计数均为零。未测性能。

### S11.2、S11.5 NMCO 动态释放入口

- ReMaple 本地 06f3eef，公开 main 281c72c，文件树相同。新增 NMCO_MemoryFree 和三个直接调用目标。以 S9 的 DLL 上限 21000 单独生成 nmconew 模块，4859 个入口，无失败或陷阱。默认上限 240 不足以覆盖整个调用链。
- 通过原有 nmcogame 回调进入新译码，核对单个 32 位参数、调用者清栈、非易失寄存器、SEH 链、两层锁、指针表移动和释放次数。原生和 Wasm 各 9 次调用、3231 条指令，覆盖空指针、未知指针、重复释放和五个登记指针。管理器预初始化，锁、内存移动及堆服务由测试模拟。
- 276 项单测及双项目账本通过。现有浏览器场景仅解析该符号，未重新生成整套客户端或计入场景调用。未测性能。回退到 Core eb14126、ReMaple 本地 623dc2a 或公开 be78cf6，ReBF2 f5bae95 未改。

### S11.2、S11.6 动态查找次数回归

- 对音频及四转的冷暖配对报告逐个核对符号查找次数。四组参考与栈检查报告均为 293 个符号查找成功共 2408 次，4 个 XP 可选 FLS 符号查找失败共 12 次。普通调用保留清单与各自计数校验，避免把轮询次数差异当成查找差异。
- 拒绝重复的 Maple Kernel32 账本行、未登记的 FLS 场景和布尔计数。276 项单测及双项目账本通过。复核已保存的配对报告，未重跑浏览器。回退基点 Core 267b3d9。

### S11.5–6 MessageBeep 与混音器

- ReMaple 本地 6a146b4，公开 main 40e69fe。使用自制单声道 24 kHz 提示音，复用 DirectSound 声道池，关闭时先停止并释放声道。无输出或声道耗尽返回 FALSE 和 ERROR_NOT_READY。未复现系统主题音或验证硬件播放。
- UI 原生和 Wasm 分别验证四种提示、默认音、无输出、声道不足、复用及重复关闭。另用项目离线混音器渲染至 48 kHz，核对双声道、非静音、无削波及正常结束或主动停止后的静音。
- 离线时钟顺序曾在候选和参考复跑各失配一次。栈回放只对两种时钟读取顺序冲突允许最多两次新 Worker 重试，仍须从头匹配同一条完整记录。参考 3e182cdd5d15、栈检查 7e2cae3ef266。音频与四转冷暖各 340 个接口，查找次数相符，栈错误为零。各组仅解析 MessageBeep 9 次，无场景调用。
- 回退到 Core e318db1、ReMaple 本地 06f3eef 或公开 281c72c。ReBF2 f5bae95 未改，未测性能。

### S11.2、S11.3、S11.5–6 ReBF2 混音器、优先级及 Final 内存导出

- ReBF2 3c0c5b0 将 7 个 WinMM mixer 接口接入当前客户 OpenAL 上下文。53 次分派覆盖独立句柄、重复关闭、上下文销毁及重建、单条扬声器线路、音量和静音读写、无设备、短缓冲区、参数及标志错误。主音量乘以监听器增益。模拟 Web Audio 输出，未改宿主音量，不支持回调、多线路及独立左右声道。保留未选择上下文时的原失败路径。
- 同步 ReBF2 5936d2a 的客户优先级状态至 Core。旧共享基线的测试预期 SetThreadPriority 失败，与当前实现冲突。保留该归档，新增 `python3 -B tools/compare_dispatch.py ../Battlefield2_Recompile --mixer` 用改动前 f5bae95 和 Core c5221d1 已存 8 组测试摘要校验。[3281 次共同调用](../baselines/bf-dispatch-mixer.json)一致，新增混音器用例单列。
- ReBF2 260bc49 对照锁定 Memory.dll 的 9 个 Final 导出。用 `tools.bf_memory_final.collect(bf, maple)` 调用本地 Unicorn 执行原版 i386，每个入口 3 组初始寄存器，带参数入口使用空、有效和范围外指针。原版只读返回地址。账本用[合成寄存器记录](../baselines/bf-memory-final.json)复跑步长 1 和 4096 的 Wasm，检查 IAT、寄存器、返回地址、栈、输入区、DLL 映像、线程和错误槽。仅验证原版已关闭统计和通知时的零值或直接返回，未验 EFLAGS 或调试构建功能。
- 283 项单测、Core win32、ReBF2 audio、双项目账本通过。未跑性能任务或重放 Oman。回退到 Core c5221d1 和 ReBF2 f5bae95，Maple 公开 main 40e69fe 未改。

### S11.2、S11.3、S11.5–6 最后四个未验证项

- ReBF2 4c6c7e3 与 ReMaple 804a3ce（本地 cb15cb3）分别验证 IsDebuggerPresent。返回值反映客户调试观察者的连接状态，不检查宿主调试器。联测 OutputDebugStringA、重复连接、断开与重连、寄存器副本和 LastError。ReBF2 的独立测试含 5 次查询、4 次输出和 2 次事件，旧 8 组共 3,281 次调用仍与参考一致。
- ReMaple 的 AttachThreadInput 联测 GetFocus、SetFocus，覆盖三线程传递共享、断开、退出、按键重置和无效参数。由窗口或待处理消息推断队列是否存在，仅模拟单桌面和单焦点。auxGetNumDevs 联测 auxGetDevCapsA、auxGetVolume、auxSetVolume，覆盖客户 PCM 混音源的能力、统一增益和参数错误，不改宿主音量。
- 这四项均为独立验证。账本生成前拒绝未验证和非预期缺失，仅允许已检查 XP 配置及 TLS 回退的四个 FLS 查询缺失。回退可分别恢复 Core 9a93282、ReBF2 260bc49、ReMaple 40e69fe（本地 6a146b4）。未运行性能测试。
- Maple 离线对照及音频、四转各两次冷热回放通过，正式报告每组 340 个接口，调用与查询集合和原基线一致，栈检查未报告错误。首次四转冷启动打印 341 个接口，热启动超时，未写出完整报告，无法定位额外接口。重跑时两份 Wasm 哈希、源文件指纹及离线栈报告与首轮一致。共 1,994 项部分验证，776 项有场景调用，1,218 项仅有场景外证据。S11.2–6 的完整行为验收仍在进行。

### S11.2 双项目签名及重复注册

- 对 270 个同 DLL 同名接口交叉核对调用约定、栈字数、参数宽度序列及返回类型。可变参数保留固定前缀。允许 WINBOOL 与 BOOL 等价，只有 msvcr71、msvcrt 的 __CxxFrameHandler 和 _except_handler3 可将 32 位异常处置枚举与 int 对照。线程、阻塞与回调语义仍按项目分别验收。
- 固定版 kit 的字面注册和 DX 表共 12 组重复。SHGetFolderPathA 同一处理器登记两次，DirectInput 两项和 waveOut 九项由已知处理器接替空入口，其中 7 项出现在本轮账本。生成时逐项检查来源、顺序、次数、调用约定、参数数量和最终处理器，未知重复或冲突会失败。288 项单测与双项目账本通过。消费端版本同上，回退 Core 1db19ce。

### S11.2、S11.6 ReBF2 Oman 返回检查

- ReBF2 4c6c7e3 的两轮离线回放均完成冷、热启动和返回菜单。首轮只观察分派，次轮在私有副本追踪回调恢复，初始化链末尾使用临时返回地址并在恢复时还原。接口清单、分派类别和直接返回栈变化一致。不同回放的帧哈希与调用次数存在变化，未据此认定画面或逐调用行为相同。
- [第二轮原始记录](../baselines/bf-oman-stack.json)及[返回表](bf-return-checks.csv)覆盖 434 个接口。冷、热两次分别检查 1,768,874 和 2,471,586 次直接返回，核对 2,318 和 2,298 次回调返回的线程、目标地址和栈指针。357 项有直接返回，9 项有回调恢复，其中 4 项兼有两类。其余 72 项由 Wasm 内部分派，按浏览器绑定编号关联同一 Wasm 的独立寄存器测试，覆盖实际使用的 44 种分派。表内 wasm 列为调用计数，不是逐次栈观测。
- 两项目返回表按 DLL、名称或序号、调用约定和栈字数与 776 项实调记录核对。另检查 420 项 ReMaple 项目注册、别名及跳板的唯一性。注册表包含 32 个数据导出和 18 个可变参数入口，前者无调用约定，后者保留固定前缀。XP 环境未解析的 4 个可选 FLS 入口保留缺失标记。S11.2 验收通过，仍需单独验证 S11.3–6。
- 重采使用 `python3 -B tools/oman_stacks.py ../Battlefield2_Recompile 新报告路径`，复核后更新归档。运行 `python3 -B tools/api_ledger.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile` 重放 Wasm 独立测试并生成两份返回表。Core 回退至 0359d23，消费端无变更。未运行性能任务。

### S11.3、S11.6 共享 TLS 与线程局部错误码

- ReMaple bcbeecb（本地 4a63a15）在安装 Core 的全新 Wasm 构建中启用 TLS。旧缓存、显式关闭、新建后再次配置、重新开启均经私有 CMake 测试。手动回退用 `-DV083_CORE_TLS=OFF`。固定 Core cfd051a3 的 TLS 实现与当前一致。
- 运行 `python3 -B tests/maple_kernel.py ../MapleStory_v083_Recompile --wait --browser --tls-policy`。启用共享等待、私有堆和 WinMM。原版 6100982b、仅清零版 4f4cf6a8、共享版 97cc68bd 和原版自回放在相同时钟输入下完成，12,076,677 条指令，fallback 为零，API 次数与 570 条查找一致。轮询曾改变时钟调用顺序，完整重启相关 Worker，保持时钟记录不变。两个对照各 1,688 次返回，29 个 ECX 按 EncodePointer 来源配对。原版与仅清零版有 314 个调用后错误码差异，283 个调用前错误码及 202 个 EDI 差异均匹配同线程此前清零的错误码对。该值匹配不能证明每次 EDI 写入来源。共享版 1,672 次读取中 31 次清除非零错误码。
- 共享 21 步用例在 JS 和双线程原生、Wasm 上核对槽位与错误码。提取实际 __thread 单元及 6 个公开处理器，同时验证普通与并发读写、满槽、回收和竞争回退。音频和四转各两轮 340 个接口，清单、查找结果及栈检查通过。对照前一版四次回放的调用次数分别有 85、79、93、94 项变化，22 对帧哈希仅 1 对相同，未证实画面等价。两份新链接之间分配和写入次数一致，读取与保存恢复错误码的次数变化相同。
- 298 项 Core 单测、7 项消费端构建测试和账本通过。未做性能测试。回退 Core ba03079、ReMaple 804a3ce（本地 cb15cb3）。

### S11.3 双项目 Kernel32 基础状态验收

- ReBF2 cd4bb1f 从 Core 的 web/kernel.mjs 同步句柄表、序号、堆及线程 TEB 偏移 52 的错误码访问。结合原有 TLS、虚拟内存及同步模块验证别名、快照恢复、互斥量遗弃和线程隔离。启动对照 86,756 次直接返回及 10 次回调恢复一致。
- ReMaple ebb714e（本地 a2616d3）在共享等待表中保留运行线程的内部引用。关闭原句柄后仍可通过副本挂起、恢复和等待，退出码 259 也可判断完成。验证启动失败回收、退出前关闭、重复关闭、无效句柄、递归互斥、超时、等待全部及事件和信号量反序到达。ReBF2 按等待登记顺序，ReMaple 按调度表顺序，未承诺 Windows 调度顺序。DuplicateHandle 覆盖同进程、不可继承、同权限的当前线程、真实线程和三种同步对象，未覆盖文件复制。线程优先级限普通值。
- 新建 Core 构建同时启用 WAIT 和 HEAP 时默认跟踪虚拟页。预留按 64 KiB 对齐，页大小 4 KiB，初始保护支持 PAGE_READWRITE。VirtualProtect 和 VirtualQuery 维护页元数据，无硬件访问陷阱或 VirtualLock。离线开关对照 7009c304 与 c8fbb2c5 及原版自回放均执行 12,076,672 条指令，无 fallback，570 条查找和 API 次数一致。实际在 0x01020000 预留 1 MiB 后提交 32 KiB。
- 使用 tools/check_kernel.py 串行检查 JS、原生和 Wasm，含两种 TLS 容量（1088 和 64）、线程错误码、堆及虚拟页。ReBF2 隔离检查覆盖 127 个 Kernel32 接口、1,130 次分派。共享内存用例核对 130 次分配、126 次释放和 76 项页元数据。
- ReMaple 首轮离线时钟输入在第 94 项不匹配，重新采集后完成。音频、四转各冷暖两轮每轮 340 个接口，动态查找一致，栈检查无错误。每轮复制一次线程句柄，关闭次数相对上版增加一次。插桩前后 TLS 分配和写入次数不变，读取与 GetLastError、SetLastError 次数变化相同。与上版未插桩结果相比，各轮有 85、81、96、95 个接口的次数变化，22 对帧哈希均不同，画面等价性尚未确认。
- 未执行性能任务。ReMaple 可用 -DV083_CORE_VM=OFF 关闭页跟踪，用 -DV083_CORE_HEAP=OFF -DV083_CORE_WAIT=OFF 回退堆、等待及线程别名，用 -DV083_CORE_TLS=OFF 回退 TLS。整组回退至 Core 9b58c34、ReBF2 4c6c7e3、ReMaple bcbeecb（本地 4a63a15）。
- 补跑 tests/maple_kernel.py 的 --heap 和 --wait --browser --compare-wait --peer-wait。新旧堆原生和 Wasm 对照通过。cd521c38、8f32d883 与旧版自回放均通过线程交接、递归持锁后的互斥量遗弃和退出检查，12,076,732 条指令，零 fallback，141 个接口调用次数与 570 条查找一致。
- ReBF2 Oman 冷暖启动均返回菜单，各覆盖 434 个接口。2,323 和 2,303 次重定向均已恢复。299 项 Core 单测、7 项消费端测试、网页同步及 API 账本检查通过。

### S11.4 文件、时间、注册表与 CRT

- ReMaple 5f69a65（本地 d78f818）启用 Core 同步读取、文件定位和 ANSI 注册表适配。拆分 64 位偏移时只对高位作符号扩展。验证 4 GiB 边界、负偏移、返回 0xffffffff 但操作成功、无效指针、短读与 EOF。偏移限两端可精确表示的范围。异步读取返回 50。注册表沿用套件存储和持久化机制，continue_startup 下检查 6 个 ANSI 入口，拒绝重复关闭和无效范围。未模拟完整 ACL。可用 `-DV083_CORE_FILES=OFF -DV083_CORE_REGISTRY=OFF` 回退这两组新路径，既有宽字符和枚举适配保留。
- ReBF2 82ad065 使用共享系统时钟、CRT 字节操作和字符串模块。修复 HKCU 空子键和保留参数的处理。两项目共用 12 组定位和 21 步 HKCU 输入，核对句柄生命周期、大小探测、缓冲区、类型、长度和错误。BF2 同时检查线程、栈、非易失寄存器与 LastError。核心时间用例覆盖计数器回绕、FILETIME、闰日、时区切换、32 位时间和每次时钟读取次数。Maple 窗口计时器验证回绕、跨线程、重复投递合并、回调、取消和区间限制。
- `python3 -B tools/check_services.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile --group services` 串行检查两端。8 套 Maple 原生和 Wasm 测试均通过，含路径、字符转换、计时器、CRT 和文件映射。跨 JS、原生和 Wasm 核对 72 组代码页用例，原生与 Wasm 各 4,224 组整数转换。ReBF2 冻结分派 8 组 3,281 次调用匹配，旧版启动 86,756 次直接返回和 10 次恢复匹配。
- `python3 -B tests/maple_files_browser.py ../MapleStory_v083_Recompile` 比较关闭两项开关的旧路径、新路径和旧路径自回放。首次对照的 17 条 WIN32_FIND_DATAA 摘要不同，固定 MEMFS 新建时间仍有差异。记录对照端实际读取的 atime、mtime、ctime 各 17 次并按顺序回放，保留完整目录结构检查。[结果](../baselines/maple-files-pair.json)覆盖 24 个接口、811 次调用，返回值、LastError、线程、栈清理、非易失寄存器检查和 22,610 字节缓冲区摘要均匹配。依赖文件状态输入相同，不能据此推断独立挂载的时间戳相同。离线未实调 ReadFile，相关证据来自隔离读写测试。
- 回放的第二组独立时钟曾在第 105 项分叉。两组现在复用第一轮完整记录，未跳过时钟种类、调用次数或查找校验。音频与四转冷暖共四轮各 340 个接口，与上版相比 84、79、88、96 个接口次数变化，注册表和文件定位次数稳定。22 对帧摘要仅 1 对相同，场景断言通过，画面等价仍待验证。
- [计数差异](call-differences.csv)从未插桩和栈探针两份数据生成，保留每个变化接口的原始次数、探针次数和差值。ReBF2 区分 JS 直接分派及恢复与 Wasm 内部分派，ReMaple 记录 Wasm 入口次数，不推算入口内部的 JS 调用。轮询次数变化不构成性能结论。回退至 Core f0f130a、ReBF2 cd4bb1f、ReMaple ebb714e。

### S11.5–6 复杂兼容性、Worker 边界和实际场景差异

- `python3 -B tools/check_services.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile --group interop` 包含 ole、throw、unwind、seh、ui、gdi、network、waveout、sound 九套原生和 Wasm 对照。69 组 VARIANT、96 组 DIB 布局同时与 JS 核对。覆盖范围仍以 [API 账本](api-ledger.csv) 的 isolated_scope 为准。此前的生成版 OLE、异常帧、PCOM 和双线程唤醒记录分别说明回调、对象引用及挂起恢复边界。隔离测试中的模拟回调不能证明所有游戏调用点都可重入。
- ReBF2 bcbad06 在页面环境拒绝同步游戏运行及归档等待，ReMaple da79199（本地 68929bd）在创建套接字代理前拒绝页面环境。tests/worker_boundary.mjs 验证 Worker 入口、页面误调用和跨线程握手。实际 transport 在子线程等待，父线程下一次事件循环完成打开、接收和关闭，检查接收字节和哨兵。另跑 Maple 两组网络测试共 5 项，BF2 线程让出、归档读取及回退。该边界检查不覆盖所有浏览器、外部服务器或驱动内部行为。
- 默认 ReBF2 Oman 冷暖均覆盖 434 项和 11 个场景检查点，2,345 与 2,308 次回调跳转均恢复。未插桩与插桩之间 BF2 冷暖各 120、117 个接口次数变化，Maple 音频冷暖 78、76 个，四转冷暖 91、96 个，离线无计数变化。tools/api_ledger.py 核对清单和栈记录，缺失的调用不会被计作普通次数波动。
- BF2 的 SystemParametersInfoA 原隔离用例只测 SPI_GETWORKAREA 失败。用 `python3 -B tools/compare_boot.py ../Battlefield2_Recompile 62b7bb0 <报告路径> --parameters-delta` 复核冻结版、现版本及虚拟桌面路径。新路径只存储客户程序自己的设置，不改宿主机辅助功能、不写注册表或广播通知。记录 [9 次真实调用](../baselines/bf-parameters.json)，包括筛选键、切换键、粘滞键、鼠标轨迹、屏保查询及前台锁定超时。86,766 次调用顺序相同，默认路径仍严格匹配冻结版。
- 试验路径的 747 处差异中，9 次调用从失败改为成功，部分后续设置调用还带有不同的 EAX、ZF、PF。随后一次 strstr 只改变入口 EAX。最后一次设置调用保留 LastError 6，旧路径写入 50，后续 737 次调用的入口和出口都保留该差异。其余 CPU 字节、线程、阻塞状态、CRT 错误码和纳入审计的缓冲区摘要一致。设置结构的具体差异另列在报告中。原有严格 --audit 仍独立运行。
- ReBF2 27f1985 通过 `--core-system-parameters` 开启新路径。默认关闭，去掉参数即可回退。运行 `python3 -B tools/oman_stacks.py ../Battlefield2_Recompile <新文件> --parameters`，在私有副本对每次返回断言成功。[独立冷暖记录](../baselines/bf-oman-parameters.json) 各有 9 次设置调用，参数清理均为 16 字节，连同返回地址栈指针共前移 20 字节，434 个接口无增减，2,303 和 2,345 次跳转均正常恢复。与默认探针对照，分别有 121 和 120 个接口次数变化，画面哈希匹配 3/11 和 2/11，尚未证明画面等价。S11.5、S11.6 保持开放。未做性能测试。

### S11.5 项目调用范围与 S11.6 成对证据（2026-12-21）

ReBF2 be1ad99 的普通分派、Wasm 队列、AVI 和 VARIANT 使用相同的 COM 对象表。查询接口时先读完整 IID，释放最后一份引用时先移除对象。修复绑定替换和批量解绑在析构回调后覆盖新绑定的问题。测试覆盖同址重建、过期指针、父接口、输出重叠、循环继承、计数溢出和回调再次绑定。回退 ReBF2 到 27f1985 时应同步回退 Core 到 ea181c3。

- `python3 -B tools/compare_com.py ../Battlefield2_Recompile` 使用 27f1985 的测试宿主和同一 Wasm。[16 次 DirectInput/OLE 调用](../baselines/bf-com-lifetime.json)逐次核对返回值、CPU、栈、线程、LastError、所选客户内存及引用计数。其中 3 次由析构回调嵌套调用，夹具显式保存和恢复外层 CPU。另 14 次图形调用核对返回值、对象和引用计数，其中 4 次直接进入队列适配器。修复前会失效的重入用例单独断言新行为。
- `python3 -B tools/check_services.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile` 串行通过。interop 组包含 16 套 Maple 原生及 Wasm 检查、69 组 VARIANT、96 组 DIB、COM、异常、Worker、线程和归档等待检查。与 BF2 启动对照、输入和网络等分派测试合用，覆盖两个项目已调用的 User32 77 项、GDI32 18 项、Winsock2 35 项和 WinMM 9 项。按 [isolated_scope](api-ledger.csv) 界定 S11.5 已验收行为。无设备、断网和未支持的参数仍按记录的失败路径处理。虚拟桌面设置继续显式启用。L2 全面验收另列。
- ReBF2 [严格启动对照](../baselines/bf-stack.json)以 62b7bb0 为参照，86,756 次直接返回和 10 次恢复一致。[八组旧分派](../baselines/bf-dispatch-mixer.json)以 f5bae95 为参照，3,281 次一致。Oman 冷暖各完成 11 个场景检查点，434 个接口，各 2,298 次跳转全部恢复。相对未插桩记录，冷暖各有 111、118 个接口调用次数变化。与上轮默认栈探针相比，画面哈希分别匹配 2/11、3/11。场景通过，画面等价性未确认。
- `python3 -B tests/maple_files_browser.py ../MapleStory_v083_Recompile` 对照禁用文件及注册表开关的版本、当前版和对照版自回放。三轮均到达预期离线连接错误，fallback 为零，139 个调用键次数与 570 条动态查找一致。[逐调用记录](../baselines/maple-files-pair.json)由 24 项扩至 50 项，新增离线 User32 和 Winsock 全部 26 项。875 次返回的顺序、线程、栈变化、结果、错误码和选定缓冲区摘要相同，非易失寄存器检查通过，累计检查 23,451 字节。这里比较文件和注册表切换对窗口及网络的影响。未切换网络后端或重新运行在线游戏。
- `python3 -B tools/api_ledger.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile` 同步生成[分组索引](paired-coverage.csv)、[接口账本](api-ledger.csv)及[场景次数变化](call-differences.csv)。索引只纳入上述 BF2 启动、八组分派和 Maple 文件回放中可按接口精确匹配的正计数。BF2 为 268/434，Maple 为 50/342。每组列出样本来源及次数，另列不在这三份报告内的接口。独立 COM、线程、其他历史对照及单侧栈检查不重复计入。该索引不衡量 L2 完成度。
- S11.6 仍需补充分组对照，尤其是 Maple 在线的绘图和音频，以及 BF2 进入游戏后的图形调用。当前场景栈记录无法逐项还原客户内存和寄存器。保留原设置路径及现有回退开关。未运行性能任务。

### S11.6 图形、输入和链接分派（2026-12-21）

ReBF2 be1ad99 使用同一份已链接 Wasm。Oman 冷暖启动的场景检查点与返回表见上节。以下补充隔离对照，避免把游戏中的调用次数当成逐调用一致的证据。

- `python3 -B tools/compare_graphics.py ../Battlefield2_Recompile` 在临时目录解出 27f1985 的 D3D9、设备重置、托管资源及 DirectInput 四套用例，依次载入该版和当前版网页代码。测试使用真实 hostSlow、Wasm 寄存器及调用栈，资源和输入对象使用夹具的有界内存，以保留缓冲区越界检查。每次核对入参、返回值、ESP、非易失寄存器、线程 ID、LastError、CPU 和栈摘要、资源内存摘要和对象引用。2,436、25、76、60 次正常返回一致。另有 10 次直接队列调用对照适配器结果、资源内存和引用状态，未执行队列外层 Wasm 调度。异常断言单独运行，不计入返回。见[四组摘要及接口计数](../baselines/bf-graphics-pair.json)。
- `python3 -B tools/compare_dispatch.py ../Battlefield2_Recompile --mixer` 在 f5bae95 与当前版分别重放 8 组 3,281 次调用及 55 个入口的 340 次 JS 与 Wasm 双路径比较。链接路径同时校验命中计数、CPU、客户缓冲区、文件位置、堆、线程及错误码。[分派报告](../baselines/bf-dispatch-mixer.json)的 linked 键和[启动证据](../baselines/bf-import-parity.json)必须相符。
- [分组索引](paired-coverage.csv)现在覆盖 ReBF2 434/434 个实调接口。四套图形与输入夹具补入 117 项，链接对照补入其余 49 项。不同输入、不同分支和不同调用点仍以各自报告为限。若出现回归，可退回 27f1985 的网页实现。未改变消费者默认开关。

### S11.6 ReMaple 音频及四转双版本回放（2026-12-21）

ReMaple 本地 68929bd 与远端 da79199 的树相同。使用现有构建对象，在独立目录编译两组运行时并重链。对照组关闭 V083_CORE_FILES 和 V083_CORE_REGISTRY，当前组使用默认配置。两个开关一起改变，不能把观察到的每处差异都归因于其中一个开关。两版离线启动和旧版自回放均到达预期连接错误，139 个调用键次数和 570 次查找一致，fallback 为零。

在 RecompCore 运行 `python3 -B tests/maple_media.py ../MapleStory_v083_Recompile <空目录>`，再执行 `python3 -B tools/maple_media_pair.py <同一目录> --write`。本机隔离世界依次重放两版的音频和四转，分别完成冷暖启动、登入、背包开关、双向传送、移动和技能 1121000。两版实际 Wasm 哈希、探针摘要、每轮原始记录摘要及场景帧比较见[对照报告](../baselines/maple-media-pair.json)。逐场景数组依次为旧版和新版的调用次数、正常返回次数、样本数及差异字段计数，每一对都按旧版在前排列。

| 场景 | 共同样本数 | 样本一致接口 | 样本有差异 | 无正常返回 | 调用次数不同 |
|---|---:|---:|---:|---:|---:|
| 音频冷启动 | 1017 | 325 | 11 | 4 | 79 |
| 音频热启动 | 1017 | 323 | 13 | 4 | 87 |
| 四转冷启动 | 1020 | 325 | 11 | 4 | 94 |
| 四转热启动 | 1020 | 328 | 8 | 4 | 91 |

每轮两版各 340 个接口。所有正常返回均检查 ESP、返回地址、EBX、EBP、ESI、EDI 及线程保持。每个跳板最多取前四次正常返回，按入口和次序比较线程、栈变化、EAX、LastError 和指定缓冲区摘要。样本不保证输入相同。四轮各 54 个 GDI、DirectSound 及 WinMM 接口中 50 个样本一致。22 对帧哈希只匹配 1 对，场景断言通过，未证实逐像素等价。

[逐项差异](media-differences.csv)列出调用数变化、字段变化和无正常返回的接口。空字段表示只有次数变化。重新生成账本会复核输入摘要、场景清单、计数、异常退出和样本范围。

- 四轮首次 RegCloseKey 的返回均由 0 变为 6，其余三次为 0。reg_close_checked 在句柄既非根键也不在表中时返回 6，重复关闭已有隔离断言。探针未保存实参，无法判定是哪一类无效句柄。保留 `-DV083_CORE_REGISTRY=OFF` 及 `-DV083_CORE_FILES=OFF` 回退方式，不据此更改消费者默认配置。
- GetObjectA、CreateDIBSection 和 GetCurrentPosition 的输出摘要有变化，分别涉及可能包含指针的结构、位图地址和播放游标。timeGetTime、GetTickCount、EncodePointer 和 lstrcpyA 的返回也有变化。未固定在线时钟、地址及播放位置，不能据此判定输出等价。原图形、音频、计时和 CRT 处理路径保留。
- WaitForSingleObject、MsgWaitForMultipleObjects、Sleep、GetKeyState、ImmNotifyIME、WSAGetLastError 和 recv 存在线程、返回、错误码或样本数变化。异步消息与网络到达次序未锁定，保留原等待、窗口和网络实现。ExitThread、ExitProcess、__CxxFrameHandler3 和 __recomp_crt_thread 没有正常返回，按既有退出与展开检查处理，不计作返回一致。
- [分组索引](paired-coverage.csv)中 world 只纳入各有记录的场景都取得一致样本的接口。另有文件离线对照，因而 RegCloseKey、timeGetTime 和 WSAGetLastError 仍有 files 证据。ReMaple 326/342 个实调接口有至少一组一致样本，其余 12 个有差异、4 个无正常返回。差异仍完整保留。双项目回归与差异报告已完成，未据此认定所有接口全面兼容。未跑性能测试。两项目的临时世界、浏览器、构建和样本目录均已清理。

### Maple L2 复核 12 个差异接口与 4 个无正常返回入口（2026-12-21）

使用 ReMaple 68929bd 现有运行时与生成规则，在临时目录编译探针。未修改游戏代码、生产构建、默认开关或既有差异表。[16 项复核表](maple-l2.csv)按版本列出场景计数。controlled_cases 是同一场固定输入测试的观测数，不能按两版相加。

1. `python3 -B tools/maple_l2.py ../MapleStory_v083_Recompile` 从真实处理函数的独立测试中提取顺序记录，逐条比较原生与 Wasm。两次运行均得到相同的 [651 条观测摘要](../baselines/maple-l2.json)。另跑旧版和 Core 等待实现的原生及 Wasm 测试，检查超时、无效句柄、立即成功、挂起与唤醒。
2. `python3 -B tests/maple_l2_world.py ../MapleStory_v083_Recompile <空目录>` 依次运行关闭文件及注册表开关的对照版和默认版。音频与四转各冷暖两轮，共八轮，每轮 340 个接口。离线启动三次均至预期连接错误，fallback 为零。用 `python3 -B tools/maple_l2_evidence.py <同一目录> --write` 保存[场景证据](../baselines/maple-l2-world.json)，去掉 --write 复核同一批采集结果。临时世界与原始数据复核后已删除。
3. `python3 -B tools/api_ledger.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile` 将 16 项与原始配对缺口、契约和场景探针指纹核对。每轮核对调用数、正常返回数、栈清理、非易失寄存器、线程及既有异常退出清单。JSON 每行依次记录进入、返回、规则通过、失败、未分类、LastError 变化、空注册表键、位图布局摘要或双游标查询次数。RegCloseKey 仅作旁证，首次调用的键非零，是否仍有效尚未确定。

| 接口 | 本轮可确认的行为与边界 |
|---|---|
| CreateDIBSection、GetObjectA | 各 118 次。校验分配范围、页对齐、宽高、行跨度、位深及返回的像素地址与所属位图一致。排除地址字段后，两版各路线的布局摘要一致。独立用例覆盖短输出、错误地址和 24 字节结构尾部哨兵。 |
| IDirectSoundBuffer::GetCurrentPosition | 249,062 次查询均在对应缓冲区范围内或合法停止边界。245,460 次同时请求双游标，核对 10 毫秒写入提前量、块对齐与环形回绕。单输出只检查请求的游标。另测无效对象及两个输出均为空。 |
| EncodePointer、lstrcpyA | 每进程按本地随机值核对编码公式，再比较五组解码结果。真实场景 72 次重复输入结果一致，96 次首次输入作为观察起点。192 次字符串复制均返回目标地址且逐字节含终止符一致，另测空串、空目标、越界及缺失终止符。 |
| GetTickCount、Sleep | 时间读取 422,211 次、休眠 88,712 次，均保持调用前错误码。独立时钟检查轮询、截止时间、零时长、帧让出及恢复。浏览器绝对时间没有锁定。 |
| WaitForSingleObject、MsgWaitForMultipleObjects | 普通返回均符合等待结果范围。八轮另有 16 次单对象等待未在原栈直接返回，与线程退出记录一致。独立测试覆盖对象优先、消息掩码和等待全部。 |
| GetKeyState、ImmNotifyIME、recv | 分别检查 22、24、1,127 次返回，覆盖按键结果范围、布尔值、接收长度和输出边界。固定输入检查 256 个键的按下与释放、越界键、输入法提交及取消、无效操作、网络阻塞、窥读、短读、EOF 和错误。未覆盖切换键锁定状态或全部网络时序。 |
| ExitProcess、ExitThread | 分别进入 8、16 次，正常返回均为零。独立测试通过跳转落点核对进程码 25、子线程码 57 和同步线程码 61。 |
| __recomp_crt_thread、__CxxFrameHandler3 | 分别进入 8、16 次，正常返回均为零。独立检查两种线程入口的退出码、描述符释放及句柄关闭，以及异常匹配、展开和分派。真实场景只核对控制流计数，未把异常分派模拟为常规返回。 |

共 1,012,931 次正常返回满足所列条件，零违规。原始[配对索引](paired-coverage.csv)仍保留 326/342 项一致样本，另 16 项在本表单独说明。各项规则只证明对应行为，未据此消除潜在的输入顺序差异、宣称所有分支等价或通过整个 S11 的 L1/L2 发布验收。未运行性能测试。

### L1/L2 发布复核

[L1/L2 分组结果](release-coverage.csv)按项目和 DLL 汇总。L1 的 1,994 项包括 32 个数据导出。静态导入、动态解析和实调三列有交集。ReBF2 的 1,224 项含 4 个动态目标，ReMaple 的 770 项含 293 个动态目标。另有 4 个 XP FLS 可选探测，五个场景均预期缺失。22 个套件空入口前均有项目绑定。无参普通 RET 只能证明所测调用方式，例如 getSoundEngine 的 cdecl/0，无法据此确定原始源码声明。

- ReBF2 在 `c496a91` 核对 12 个映像均无静态 TLS，再测试 DisableThreadLibraryCalls 的启动、重复调用、无效与已卸载句柄。当前加载器不派发线程通知。启动对照 86,756 次直接返回和 10 次恢复均通过。浏览器冷、热两轮均完成选图、加入、断开和返回菜单。[返回表](bf-return-checks.csv)覆盖 434 项，保留[调用次数差异](call-differences.csv)。
- [链接测试](../baselines/bf-release-exports.json)逐项比较步长 1 和 4096。覆盖 29 个数值、图形、正则、内存和音频入口，以及 VC7 的 23 个异常入口、96 个边界用例对应的接口、31 个流与区域设置接口、4 个锁接口。异常用例核对类型、异常记录、原对象和进程退出。锁测试让第二个客户线程在临界区阻塞，核对唤醒后的栈、所有权和最终释放。
- ReMaple 的 wvsprintfA 增加空输出、未知格式、末尾百分号和边界字节。复用上节 16 项场景记录，保持 326 项配对和 16 项专项复核分列。

#### 最后 44 项的验收范围

`tools/release_gate.py` 在上述项目和已声明行为范围内通过。42 个静态导入和 2 个动态目标均由隔离夹具调用，未将它们计入场景实调总数。原有的 776 个实调接口仍逐项核对返回记录。

| 项目 | 数量 | 用例与通过条件 |
| --- | ---: | --- |
| ReBF2 VC7 字符串 | 20 | [首次分配失败](../../tests/allocator_paths.mjs)进入原模块 catch，按实际长度重试。核对容量、内容、终止符、源数据和栈。仅测试一次拒绝，未模拟持续耗尽。 |
| ReBF2 流、缓冲区和 facet | 7 | 同一夹具确认不可继续的 bad_alloc 类型、异常记录和未捕获退出码。 |
| ReBF2 Memory 和 TextureAtlas | 3 | 同一夹具确认工厂或分配函数返回 NULL。[CRT 两条路径](../../tests/crt_refusal.mjs)均返回 NULL 并设置 ENOMEM。 |
| ReBF2 VC7 其他边界 | 12 | [边界用例](../../tests/vc7_boundaries.mjs)验证空缓冲区 badbit、失败流回调、合法索引边界、别名、内嵌 NUL、定制 ctype 与引用寿命。[清理回调](../../tests/vc7_unwind.mjs)在两次栈展开清理前、中、后观测到 0、1、1、0。 |
| ReMaple 任务分配器 | 2 | [原生和 Wasm](../../tests/maple_taskmem.cpp)向实际生成代码返回 NULL。首次扩池、直接分配、重分配增长分别向 SEH 派发一次 0xc0000005，参数指明写入地址零。后两例核对原块和堆状态。测试在派发处截获异常，未声明应用层恢复。 |

ReBF2 `8b41b91` 的两个 catch 返回地址位于已链接块之前，适配器核对模块基址和指令字节后恢复三个寄存器。当前支持范围限于固定映像、协作式调度和受测的 C++ 清理回调。ReMaple 远端 `3795519` 在生成器和已生成单元中同步处理两个分配结果写入点。未改变全局空页策略。

本次 ReBF2 的[默认单帧回放](../baselines/bf-oman-single.json)冷、热均完成 11 个检查点，各覆盖 430 项，与此前单帧 Bink 场景集合一致。未采到 GetKeyboardLayout、GetKeyboardState、MapVirtualKeyExA 和 ToAsciiEx。默认场景不记录按键时序，不据此推断原因。

另用 `python3 -B tools/oman_stacks.py ../Battlefield2_Recompile <新文件> --two-frame-join` 在临时副本中同步按键。[冷、热两轮](../baselines/bf-oman-stack.json)都在第 510 帧按下 Escape，第 512 帧松开。冷启动第 510 帧、热启动第 511 帧读到按下状态，均触发全部四个转换入口，无队列丢弃。两轮各核对 434 项，完整返回表取自这两轮。对照未插桩场景，冷、热分别有 111 和 112 项频次差异。保留完整差异，未要求调用次数一致。

[待测项](release-open.csv)只列明确的错误路径缺口。发布检查另行核对 44 项测试结果、绑定、调用约定和采样记录。账本的 partial 表示仅对所列行为有证据。离线失败入口、没有缓冲丢失的音频后端、新建音频设备的初始化、共享 COM 释放逻辑和光标计数器均保留原有限制。未验证完整在线功能、物理设备恢复、各设备析构细节或宿主光标可见性。

从 RecompCore 根目录串行复核，不含性能任务。默认检查只读，明确缺口仍存在时返回非零。刷新报告不会批准发布。若 L1 指纹变化，先核对具体目标、调用场景、绑定及 ABI。

```sh
PYTHONPATH=../Battlefield2_Recompile/tools/vendor python3 -B tools/api_ledger.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile
python3 -B tools/release_gate.py --write
python3 -B -m unittest discover -s tests
python3 -B tools/release_gate.py
```
