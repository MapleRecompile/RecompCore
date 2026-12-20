# S10–S12 离线复验（2026-12-20）

本页记录早期离线版本。后续结果见[浏览器功能复验](S10-S12-browser.md)，当前覆盖矩阵已改用新采集的 Chrome 数据。保留主计划中的未验收框，浏览器、完整入口修复和 Win32 L1/L2 尚未放行。

| 步骤 | Core 提交 | 已验证与边界 |
|---|---|---|
| S10.1 | c24c5c4 | 解析 guest fault 6、S3_STOP，区分目标和调用方。尚需把两端运行时事件自动交给宿主。 |
| S10.2 | ef65963 | 隔离编译、重链、清单校验和原子切换。ReBF2 9494567 增补对象缓存键。两端已接入隔离候选生成，见下文。 |
| S10.3 | cc43fa1 | 复跑器检查产物哈希、冷暖启动、超时和断言。真实游戏输入、画面和音频采样待接入。 |
| S10.4 | 9aa6d1b、fd5c5a3 | 两端夹具 fbce50d、7da216f 各验证一个锁定的 MOV/RET 入口，故障记录由夹具构造。已测试重复运行、无进展停止和失败回滚。仅夹具可用离线结果切换。 |
| S12.1–2 | 6a1e491、98562d6 | 设备缓存、合并并发、失败重试与失效。ReBF2 a47a68d 和 ReMaple 4597842 保留各自描述符生成。 |
| S12.3–4 | c35cbb2、581df55 | ReMaple a915d10、35cc956 预热格式并重建设备，图集不完整时拒绝继续。ReBF2 b6225cc 清理旧设备缓存，b041b75 接入异步预热。实际材质命中率和完整恢复尚待验证。 |
| S12.5 | dea2e61 | 模拟设备，10 代、10000 帧、20 条渲染与 10 条计算管线。ReBF2 c75f15a 测试本仓库后端。待跑真实 GPU、四组画面对照、内存与 FPS。 |
| S11.1–2 | 3c3dc2b、137918c | 静态矩阵、调用日志合并、x86 参数槽和栈检查。尚未逐项核验签名、返回和错误路径。 |
| S11.3 | 853d265、2c965b3、f6e6bbf | ReBF2 a6e5211、f6f95f7、0205626 接入 TLS、等待、部分堆与虚拟页，旧 Node 诊断快照需重新生成。9ca4889、e5f44c0 接入命名同步对象和引用计数。跨进程句柄复制和页保护未统一。 |
| S11.4–5 | 85de886、3acb8a9 | ReBF2 ea95dd5、e762a16 接入文件定位、注册表字符串、线程 COM 初始化和部分 BSTR/VARIANT。ReMaple 仍走原 C++ 路径。CRT、异常展开、重入、User32、GDI、网络和音频没有完成双端统一。 |
| S11.6 | 本报告 | 启动差异与覆盖见下。尚无全场景客户内存和逐调用对照。 |

## 复现

在 Core 目录运行，需要本地锁定 PE、游戏资源、已链接产物及 Python 依赖。安装步骤见根 README。

```sh
B=../Battlefield2_Recompile
M=../MapleStory_v083_Recompile
export PYTHONPATH="$B/tools/vendor"
mkdir -p build
sh tests/check.sh
python3 tests/consumers.py "$B" "$M" --staged
python3 tests/recover_wasm.py "$B" "$M"
python3 tools/compare_boot.py "$B" b6225cc build/boot.json
python3 tools/scene_calls.py build/boot.json docs/baselines/maple-offline-api.json >build/events.jsonl
python3 tools/api_matrix.py "$B" "$M" build/events.jsonl >build/api.jsonl
python3 tools/api_summary.py <build/api.jsonl | diff - docs/plan/api-coverage.csv
```

ReBF2 对比 b6225cc 和 e5f44c0 的 JS 宿主，共用已有 bf2fx.wasm（SHA-256 c178df38c9c62fa36b29d74f5361fad02e6d3ef02957d96f3c5a276042f391d2）。三个 DLL 返回，BF2.exe 在 CreateDevice 需要 WebGPU 时停止，ESP 为 0xeffe894。正常时钟下 QueryPerformanceCounter 分别调用 1240122 和 1903990 次。固定时钟后，两份探针 JSON 完全一致，包括寄存器、线程、145883932 步和 7883625 次调用。固定时钟仅用于行为对照。

ReMaple 使用既有 release-offline.log（SHA-256 3ea13caf7284c6eb4af78a31de4a0c8738669ad56fc690e10096c321b140c00e），S8_BOUNDARY 与日志合计均为 36332。该日志仅提供历史调用频次，本次没有重新跑游戏。

[按 DLL 汇总](api-coverage.csv) 以项目、DLL 和名称或序号为键。ReBF2 12 个模块共 1066 个静态键，含 5 个序号，观察到 128 项，其中 13 项为额外接口方法。ReMaple 14 个模块有 549 个静态键，观察到 136 项，其中 22 项仅见于日志。内部 DLL、接口方法和别名均可能在内。case_or_shim 只表示名称或声明匹配，null_shim 表示空实现。未匹配项也可能走其他分发路径。详细本地矩阵保留 unverified、stub 和 conflict 状态，不能据此推算行为覆盖率。

回退时同时恢复消费端对应的 JS、锁文件和版本固定值，再执行安装脚本。入口候选失败保留原 current 指向。不要把临时游戏数据或运行内存提交到仓库。

## 隔离候选和完整构建

[本轮 Wasm 元数据](../baselines/s10-s12.json) 记录了实际产物。ReBF2 三个文件与 S9 的 isolated.json 逐字节相同。ReMaple 目前是 474471188 字节，比原基线多 8814 字节，59 个导入与 47 个导出的顺序、种类及名称相同。期间工作树含独立的 E2 运行时变动，未隔离归因。下述音频重链对照使用同一次构建的对象。

- ReBF2 96ad7fd、5b3892b 支持读取最后一次 guest fault 6，校验锁定模块和已有指令边界，重建补充分发表及源码清单。00401000 夹具复原后 327 个清单项及清单本身逐字节匹配。完整构建使用主源码，未单独执行此夹具的 --link 路径。
- ReMaple 85d4728、0ea2a10 复用现有 Wasm Ninja 对象，重建分发表、返回点、DLL 表和 23 个音频入口。首次检测到输入变化后删除候选，按文件内容重新核验后完成重链，候选与当前主构建 SHA-256 均为 1e2e18921f5de09e21e94bbc6f23b14c746244457ea40498da0bb9ecabe24426。编译器提示 pthread 与内存增长并用可能降低 JS 性能。
- 两端均拒绝错误的 Wasm 哈希。需要实际观察到的 Wasm 哈希、对应运行日志及一个不存在的输出目录。工具仅生成候选，不更新永久清单。ReMaple 需要先完成同一份源码的 Wasm 构建。ReBF2 的 --link 会在 build/recovery-objects 保存可重用对象。

```sh
# Run in ReBF2
python3 tools/wasm_candidate.py --fixture --out build/fixture
python3 tools/wasm_candidate.py --probe "$PROBE_JSON" --module BF2.exe --wasm-sha256 "$LOADED_SHA" --out build/candidate --link

# Run in ReMaple
python3 tools/s6/wasm_candidate.py --audio-fixture --link --out build/audio-test
python3 tools/s6/wasm_candidate.py --log "$STARTUP_LOG" --wasm-sha256 "$LOADED_SHA" --out build/candidate --link
```

## GPU 复验补充

ReBF2 7334b32、0ae1585 和 b041b75 核对实际 D9WG 描述符，包括常量缓冲类型、采样器绑定、颜色输出、点图元展开及查询计数附件。bb7ef8c 按设备能力和格式隔离提示，只从当前会话已观察的程序与状态重建管线。异步预热与同步创建发生竞争、删除条目及清空设备时，旧结果均不得覆盖当前管线。尚未在浏览器内验证 CacheStorage 命中和实际收益。
