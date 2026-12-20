# S10–S12 离线复验（2026-12-20）

当前是开发版本。保留主计划中的未验收框，浏览器、完整入口修复和 Win32 L1/L2 尚未放行。

| 步骤 | Core 提交 | 已验证与边界 |
|---|---|---|
| S10.1 | c24c5c4 | 解析 guest fault 6、S3_STOP，区分目标和调用方。尚需把两端运行时事件自动交给宿主。 |
| S10.2 | ef65963 | 隔离编译、重链、清单校验和原子切换。ReBF2 9494567 增补对象缓存键。全量分发表、DLL 和返回点再生成未接入。 |
| S10.3 | cc43fa1 | 复跑器检查产物哈希、冷暖启动、超时和断言。真实游戏输入、画面和音频采样待接入。 |
| S10.4 | 9aa6d1b、fd5c5a3 | 两端夹具 fbce50d、7da216f 各验证一个锁定的 MOV/RET 入口，故障记录由夹具构造。已测试重复运行、无进展停止和失败回滚。仅夹具可用离线结果切换。 |
| S12.1–2 | 6a1e491、98562d6 | 设备缓存、合并并发、失败重试与失效。ReBF2 a47a68d 和 ReMaple 4597842 保留各自描述符生成。 |
| S12.3–4 | c35cbb2、581df55 | ReMaple a915d10、35cc956 预热格式并重建设备，图集不完整时拒绝继续。ReBF2 b6225cc 清理旧设备缓存，其材质预热和完整恢复尚待验证。 |
| S12.5 | dea2e61 | 模拟设备，10 代、10000 帧、20 条渲染与 10 条计算管线。ReBF2 c75f15a 测试本仓库后端。待跑真实 GPU、四组画面对照、内存与 FPS。 |
| S11.1–2 | 3c3dc2b、137918c | 静态矩阵、调用日志合并、x86 参数槽和栈检查。尚未逐项核验签名、返回和错误路径。 |
| S11.3 | 853d265、2c965b3、f6e6bbf | ReBF2 a6e5211、f6f95f7、0205626 接入 TLS、等待、部分堆与虚拟页，旧 Node 诊断快照需重新生成。句柄复制、命名对象和页保护未统一。 |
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
python3 tools/scene_calls.py build/boot.json "$M/tools/bin/s8/release-offline.log" >build/events.jsonl
python3 tools/api_matrix.py "$B" "$M" build/events.jsonl >build/api.jsonl
python3 tools/api_summary.py <build/api.jsonl | diff - docs/plan/api-coverage.csv
```

ReBF2 对比 b6225cc 和 0205626 的 JS 宿主，共用已有 bf2fx.wasm（SHA-256 c178df38c9c62fa36b29d74f5361fad02e6d3ef02957d96f3c5a276042f391d2）。三个 DLL 返回，BF2.exe 在 CreateDevice 需要 WebGPU 时停止，ESP 为 0xeffe894。正常时钟下 QueryPerformanceCounter 分别调用 1240122 和 1903990 次。固定时钟后，两份探针 JSON 完全一致，包括寄存器、线程、145883932 步和 7883625 次调用。固定时钟仅用于行为对照。

ReMaple 使用既有 release-offline.log（SHA-256 3ea13caf7284c6eb4af78a31de4a0c8738669ad56fc690e10096c321b140c00e），S8_BOUNDARY 与日志合计均为 36332。该日志仅提供历史调用频次，本次没有重新跑游戏。

[按 DLL 汇总](api-coverage.csv) 以项目、DLL 和名称或序号为键。ReBF2 12 个模块共 1066 个静态键，含 5 个序号，观察到 128 项，其中 13 项为额外接口方法。ReMaple 14 个模块有 549 个静态键，观察到 136 项，其中 22 项仅见于日志。内部 DLL、接口方法和别名均可能在内。case_or_shim 只表示名称或声明匹配，null_shim 表示空实现。未匹配项也可能走其他分发路径。详细本地矩阵保留 unverified、stub 和 conflict 状态，不能据此推算行为覆盖率。

回退时同时恢复消费端对应的 JS、锁文件和版本固定值，再执行安装脚本。入口候选失败保留原 current 指向。不要把临时游戏数据或运行内存提交到仓库。
