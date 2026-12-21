# v1.0 非性能发布复验

## 构建与发布包

在独立检出中固定 [Core 3c7801b](https://github.com/MapleRecompile/RecompCore/actions/runs/50792216440) 和 recomp-kit `4a7da07447e59f02491484c17e4b35543f50f3dd`。Core 的独立检查通过 328 项 Python 单测、CPU、最小 PE → Wasm、JS 和 Chrome 示例。对需要消费者或标准输入的 JS 驱动，独立检查只做语法检查，由相应驱动执行集成测试。分别用 `tools/install.py` 从下表旧版本升级、回退、再次升级、重复安装，核对加载路径和提交。构建时取消 `RECOMP_CORE_ROOT` 覆盖。

| 项目及 CI | 原 Core | 独立构建 Wasm SHA-256 | 本机 ZIP SHA-256 |
|---|---|---|---|
| [ReBF2 5acd707](https://github.com/MapleRecompile/ReBF2/actions/runs/50794994953) | c711b50 | `6a011a280812ff6eb9238c965d673dc5b470f36806322118bfe4838cf8db8e13` | `d5050e527238cef2749dc281ac91970ef60f6c602abe83bf5fd944db4d992865` |
| [ReMaple 932f39a](https://github.com/MapleRecompile/ReMaple/actions/runs/50795425778) | cfd051a | `67c21840718355b4175fb7b1de10ec2f2709dcea1db577014d94e175a20e62ee` | `45e33a9c526e5e6dc513e0a697d2e6f0c4670d250cee5e1e0cf8ee066b237c33` |

两端均用 `./build.sh wasm`，本地提供锁定依赖。ReBF2 解压后检查空资源目录、缺资源提示、Wasm 校验和及导出、12 个模块布局、初始化、流、编解码和本地联机。ReMaple 使用 `rehearsal` 版本，核对异常入口及符号、归档清单、哈希、启动器、隔离、拒绝和重连、Chrome 资源选择、共享音频内存和 Wasm 启动。上述哈希对应注入前的本机产物，不用于替代远端构建摘要。

`tests/consumers.py` 通过。Maple 另过 6 项源码检查、9 项打包测试、41 项 S8.5 测试和 85 项 Node 测试。独立目录缺少 S8 归档而跳过的 12 项已补跑，其中闭包和 UTF-8 写入两项必须匹配 `a5f5fca` 的历史宿主。S11 插入的注册行不继承 S8 坐标，原 77 行继续核对旧摘要。CMake 在 macOS 会将 /private/tmp 写作 /tmp，重链前验证缓存目录同一性，两个新配置的 1,102 条编译命令在替换构建目录后匹配。实际重链仍检查脏对象、源码和编译器。

## WebGPU

在 Core 目录运行下列测试。BF 和 MAPLE 分别指向项目检出目录。

```sh
python3 -B tests/gpu_browser.py "$BF" "$MAPLE"
python3 -B tests/gpu_browser.py "$BF" "$MAPLE" --managed
python3 -B tests/gpu_browser.py "$BF" "$MAPLE" --matrix
python3 -B tests/gpu_browser.py "$BF" "$MAPLE" --soak
```

真实 Chrome WebGPU，默认用例覆盖三代设备、两次 Worker 恢复、两次客户机重置和两次重建。托管资源检查两个缓冲区及 4,096 个纹素。持续测试在同一页面运行约 20 分钟，每种模式新建设备，分别从禁用、冷启动、已绘制及显式预热状态开始。冷启动后允许正常复用。每种模式 300 轮，轮间等待一秒。逐轮检查待处理任务及缓存条目，关闭后检查解绑。

- ReMaple 的实际呈现器交替绘制 3×2 RGB565、7×3 BGRA、17×4 RGB565、3×2 BGRA，4,800 帧逐像素对照 CPU，另有 1,200 轮图块计算。
- ReBF2 的 D9WG 管线用红、绿、红、首次蓝色材质切换，4,800 次检查每个输出通道。另用完整游戏关闭渲染管线缓存，冷启动和重新加载的 800×600 首帧均与既有基线 `09ed36378a98a3a3d5fa27efa671b7761bb07bdfc495e44fd4424f5c8a1a7981` 一致。
- 四配置逐像素测试使用可重复的渲染输入。整局动态场景另按项目检查点验收。未采集性能数据，未运行性能比较。

## S10 复现

只在一次性检出中操作。先用本地锁定镜像、分析文件及离线场景依赖运行 `tests/recover_wasm.py --failures "$BF" "$MAPLE"` 和 `tests/candidate_evidence.py "$BF" "$MAPLE"`。两项目的 PE 重译、重链、浏览器复跑、幂等及编译、链接、超时、画面、Worker、关闭六类失败回滚均通过。连续修复测试 ReBF2 先增 4 项再增 2 项，ReMaple 先增 1 项再增 22 项，恢复 169,443 个入口。重复诊断、版本和错误分类检查通过。

以下用全新隔离发布根目录，保持原始构建与发布目录分离。ReBF2 在临时 Worker 副本里模拟 PUSH EBP 后进入第二条指令。ReMaple 在一次性检出的 `generated/v083/src/boot_009f.cpp` 中，紧接 `009f19f2 MOV EAX,0xae7d3f` 插入 `c->eip = 0x009f19f2u; recomp_jump(c, 0x009f19f7u); return;`，再运行 `./build.sh wasm`。这样浏览器必须分发到原本没有独立入口的第二条指令。注入版不打包。保留 Worker 上报的摘要、寄存器和调用现场，绝不把音频夹具标记为可发布候选。

```sh
# CORE、BF、MAPLE、D 均为绝对路径，D 为新建空目录
cd "$CORE"
python3 -B tests/release_probe.py bf "$BF" "$D/bf.json"
python3 -B tests/release_probe.py maple "$MAPLE" "$D/maple.stop"
cd "$BF"
python3 -B tools/wasm_candidate.py --probe "$D/bf.json" --wasm-sha256 "$(shasum -a 256 build/web/bf2fx.wasm | cut -d ' ' -f1)" --scenario startup --seed 1 --diagnostics "$D/bf-faults" --out "$D/bf-stage" --link --browser-runner tools/core_scene.py --release-root "$D/bf-releases"
node tests/entry_relink.mjs "$D/bf-releases/current/web/bf2fx.wasm" restored
cd "$MAPLE"
python3 -B tools/s6/wasm_candidate.py --log "$D/maple.stop" --wasm-sha256 "$(shasum -a 256 build/wasm/bin/v083-startup.wasm | cut -d ' ' -f1)" --scenario startup --seed 0 --diagnostics "$D/maple-faults" --out "$D/maple-stage" --link --browser-runner tools/s6/core_scene.py --release-root "$D/maple-releases"
cd "$CORE"
python3 -B tests/release_cycle.py "$BF" "$D/bf-releases"
python3 -B tests/release_cycle.py "$MAPLE" "$D/maple-releases"
```

## 整体结果

- [ReBF2 记录](../baselines/bf-release-replay.json)包括 4 个新增入口，启动、菜单、加载、部署、战斗和返回菜单共 68 个检查点。第二条指令恢复后两次执行均与函数起点的寄存器结果一致。早期部署检查误要求菜单 DLL 继续驻留，另一次重载在菜单前超时，均未安装候选。[最终回放工具 6be2d45](https://github.com/MapleRecompile/ReBF2/actions/runs/50804827671) 按实际点击坐标、模块加载和卸载记录验证，私有回放逐帧确认 DOM 事件送达。完整重跑通过。复验工具修订不改变表中的 Wasm 或打包输入。
- [ReMaple 记录](../baselines/maple-release-replay.json)包括 1 个新增入口，启动、登录、港口移动、背包、换图、四转和音频共 58 个检查点。重链复用了 1,015 个对象。记录里的源摘要属于注入跳转后的诊断构建。
- 两端都通过项目 CLI 在隔离发布根安装候选。对已安装文件的私有副本验证拒绝过期回退、回退到原版、拒绝被改写的候选及恢复合法候选。再次提交原始浏览器故障时，两端均在重链前拒绝旧摘要，已验证清单未变。没有把注入产物推给用户。
- [WebGPU 测试结果](../baselines/gpu-release.json)与上述游戏检查点分开保存。游戏动态场景按状态、指定图像特征、输入及音频验收，动画和采样时刻可能不同，未要求每对动态帧摘要相同。

本地环境为 macOS、Emscripten 6.0.0、Python 3.14.0、Node 25.6.0。远端构建由仓库工作流负责。ReBF2 的 main 推送触发 Release，ReMaple 的 main 推送触发 Nightly，Stable 不在本次流程内。
