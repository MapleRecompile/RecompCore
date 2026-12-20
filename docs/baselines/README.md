# S0 · 2026-12-20 离线对照

| 快照 | 构建链 | 维护链 | 运行时与归属 |
|---|---|---|---|
| ReBF2 c2812a39b90cabb5ec883e9582dba9eb21edfc40 | build.sh → build_client.py → emcc / wasm-ld，校验 C++ 与初始化清单 | common.py / export_client.py 默认跨仓库读取 Python 包、kit 和 Ghidra zlib | driver.cpp、静态 arena、多个查找表和 Web Worker，模块地址与图形特例留在项目 |
| ReMaple e5bdb073a7f6a27544e36f16c96f463c32194098 | build.sh → bootstrap --check → emcmake / Ninja，pthread、Wasm exceptions | s2/common.py → s3/startup.py → s6/entry_codegen.py | 导入 env.memory，CMake 修改上游异常与内存实现，WZ 与游戏回调留在项目 |

共享上游 veritr1x/recomp-kit 固定 4a7da07447e59f02491484c17e4b35543f50f3dd，原生实现 MIT，保留 LICENSE 与 NOTICE 限定。Ghidra zlib 由消费端校验。公共仓库不打包原始程序和资源。

在核心目录执行 `node tools/baseline.mjs ../Battlefield2_Recompile ../MapleStory_v083_Recompile`。existing.json 对应工作区已有产物，未假定与当前源码完全匹配。abi 字段只摘要导入导出的名称、种类和顺序，不包含函数类型。Node 编译模块不能替代浏览器执行。

ReBF2 的 files、effect_cache、d3d9、timing、threads 五项 Node 测试通过。ReMaple 的 tools/s6/test_entry_repair.py 在仅含跟踪文件的副本缺少 tools/bin 数据，原工作区使用已有夹具通过 7 项。沙箱 bind(127.0.0.1,0) 被拒绝。浏览器场景、帧时间、峰值内存、启动时间与 GPU 输出未验证，使用计划中的场景和门槛补测。
