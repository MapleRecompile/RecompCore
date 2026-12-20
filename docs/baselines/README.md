# S0 · 2026-12-20 离线对照

| 快照 | 构建链 | 维护链 | 运行时与归属 |
|---|---|---|---|
| ReBF2 c2812a39b90cabb5ec883e9582dba9eb21edfc40 | build.sh → build_client.py → emcc / wasm-ld，校验 C++ 与初始化清单 | common.py / export_client.py 默认跨仓库读取 Python 包、kit 和 Ghidra zlib | driver.cpp、静态 arena、多个查找表和 Web Worker，模块地址与图形特例留在项目 |
| ReMaple e5bdb073a7f6a27544e36f16c96f463c32194098 | build.sh → bootstrap --check → emcmake / Ninja，pthread、Wasm exceptions | s2/common.py → s3/startup.py → s6/entry_codegen.py | 导入 env.memory，CMake 修改上游异常与内存实现，WZ 与游戏回调留在项目 |

共享上游 veritr1x/recomp-kit 固定 4a7da07447e59f02491484c17e4b35543f50f3dd，原生实现 MIT，保留 LICENSE 与 NOTICE 限定。Ghidra zlib 由消费端校验。公共仓库不打包原始程序和资源。

在核心目录执行 `node tools/baseline.mjs ../Battlefield2_Recompile ../MapleStory_v083_Recompile`。existing.json 对应工作区已有产物，未假定与当前源码完全匹配。abi 字段只摘要导入导出的名称、种类和顺序，不包含函数类型。Node 编译模块不能替代浏览器执行。

ReBF2 的 files、effect_cache、d3d9、timing、threads 五项 Node 测试通过。ReMaple 的 tools/s6/test_entry_repair.py 在仅含跟踪文件的副本缺少 tools/bin 数据，原工作区使用已有夹具通过 7 项。沙箱 bind(127.0.0.1,0) 被拒绝。浏览器场景、帧时间、峰值内存、启动时间与 GPU 输出未验证，使用计划中的场景和门槛补测。

## 隔离构建复验

isolated.json 为本次独立构建的最终产物摘要。两个项目固定的 Core 实现为 1cd8196。对照对象是启动时导出的跟踪源码，见上表。ReMaple 有并发开发，本次只向隔离副本加入本次工作涉及的适配文件。不能将结果外推到其后其他提交或工作区改动。

| 产物 | 大小（字节） | 接入与对照 |
|---|---:|---|
| bf2fx.wasm | 244209414 | cmp 相同 |
| codec.wasm | 47228 | cmp 相同 |
| vertex.wasm | 239 | cmp 相同 |
| v083-startup.wasm | 474462374 | SHA-256 相同 |

- ReBF2 基线使用 ./build.sh wasm。集成使用 tools/build_client.py --out 和独立对象缓存，链接时使用 emsdk/upstream/bin 的 wasm-ld。三个二进制均逐字节一致。消费端提交 a6d6ac3。
- ReMaple 两次都使用 ./build.sh wasm。第一次接入时解析了 vendor 符号链接，绝对路径改变导致摘要变化。保留同一目录原始路径后重新构建，与隔离基线均为 4651c3c6ac762731bdc11e9b0e24739ffc5dfd84ae909714d3c4dfe463020cb6。消费端提交 d23777b 和路径修正 5bde400。existing.json 对应旧工作区产物，不能用于这一比较。
- 独立克隆运行 tests/check.sh 通过。9 项 Python 单测、CPU Wasm 测试、JS 测试和自建 PE 示例通过。离线安装能拒绝错误版本。tests/consumers.py --staged 通过，含 ReBF2 的 10 个 Node 脚本、5 个 Python 脚本，ReMaple 的 16 项 Node 测试、6 项源码测试、4 项分发表测试和 7 项入口测试。另已验证内存中移除并恢复单个入口后的幂等性。
- 上述一致性针对 Wasm 字节。独立打包的 JS、浏览器输入和渲染行为仍需实际运行。监听端口被拒绝，无头 Chrome 返回 -6。实战、WebGPU 帧对照、启动、内存、平均 FPS、1% Low 及远端 CI 未验收。
