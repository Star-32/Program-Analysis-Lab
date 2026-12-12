# ShrinkLab

把一个失败的 Java 测试缩成便于调试的小样例。给它一个 Java 文件和一条失败判定脚本，它会逐步删减源码，每次都运行脚本验证。原文件保持不变。

例如，二分查找示例从 72 个整数缩到 `{0, 0}`。查找第一个 0 时，程序返回下标 1，线性查找返回 0。

**[项目报告](REPORT.md)** · [算法对拍](examples/array) · [Map 操作序列](examples/map) · [课程 B1](examples/lab)

## 复现一个真实的 JUnit 缺陷

[Apache Commons Lang 的 LANG-1646 实验](examples/lang1646)从上游回归测试提取一个测试方法和它的辅助方法。ShrinkLab 将 **38 行缩到 14 行**。原先需要跟踪两层循环才能算出传给 `NumberUtils.createNumber` 的参数，现在可以直接看到 `"0.e-2345"`。修复前返回 `BigDecimal`，修复后返回测试期望的 `Float`。

```sh
python3 examples/lang1646/run.py
```

需要 JDK 17+、Python 3.9+ 和 curl。首次运行下载并校验公开源码和依赖。脚本先检查原版 JUnit 测试，再运行缩减器、回放已记录的 DeepSeek 方案，并在修复前后分别复验。无需 API Key。只想快速检查原始失败时可运行 `python3 examples/lang1646/prepare.py`。

## 先看模型能帮上什么忙

[往返路线](examples/semantic/RouteTest.java) 的两个字符串必须恰好互为逆序。只缩短其中一条，错误就消失了。DeepSeek Flash 同时给出 `A>B` 和 `B>A`，仍然能触发方向不同却共用缓存键的错误。

以下命令不联网，不需要 API Key。脚本先确认本地缩减无法继续，再回放保存的真实模型建议，重新编译、运行、切片并检查结果。输出的三个数字分别对应本地停滞时、应用模型建议后和清理后。

```sh
python3 examples/semantic/replay.py RouteTest
# 或一次回放全部四个例子
python3 examples/semantic/replay.py
```

查看 `examples/semantic/.shrinklab/replay/` 中生成的 Java 测试。[报告](REPORT.md#模型能带来哪些额外缩减)列出了各阶段结果和适用范围。

## 先跑一个例子

在 macOS 或 Linux 下使用 Python 3.9+ 和 JDK 17+。确保 `python3`、`java`、`javac` 在 PATH 中。无需安装 Python 包、构建项目或配置 API Key。

```sh
./shrinklab examples/array/SearchTest.java --oracle examples/array/check.sh
cat examples/array/.shrinklab/SearchTest.java
examples/array/check.sh examples/array/.shrinklab/SearchTest.java && echo "已复现"
```

工具输出每次接受的变换、最终行数、字符数降幅和脚本调用次数。默认在输入文件旁的 `.shrinklab/` 目录写入同名文件，保留 Java 公共类要求的文件名。再次运行会替换旧结果。

```sh
# 仅依赖本仓库。把一长串 Map 操作缩成两次 put 和一次 remove
./shrinklab examples/map/MapTest.java --oracle examples/map/check.sh

# 可选。需要已构建的课程 handout，且 B1 采用四层调用深度上限
export SA_HANDOUT=/absolute/path/to/sa-labs/handout
./shrinklab examples/lab/DeepChain.java --oracle examples/lab/check.sh --timeout 30

# 离线单元测试
python3 -m unittest discover -s tests -v

# 端到端回归，真正编译并执行缩减结果。未设置 SA_HANDOUT 时跳过课程示例
python3 tests/check_examples.py
```

## 看一次过程间分析

[BookingCallsTest.java](examples/semantic/BookingCallsTest.java) 用三个辅助方法安排两场会议。第二场恰好在第一场结束时开始，系统却报告冲突。只给三个候选的预算，就能看到缩减器如何消除辅助方法。

```sh
./shrinklab examples/semantic/BookingCallsTest.java --oracle examples/semantic/check.sh --max-checks 3
cat examples/semantic/.shrinklab/BookingCallsTest.java
```

| 日志 | 通过原失败检查的修改 | 剩余字符 |
| --- | --- | ---: |
| 原始输入 | 两次调用同一个 `slot`，分别选择不同的时间 | 891 |
| `specialize` | 算出分钟数，分别将两处调用替换为 `early` 和 `late` | 822 |
| `dead-fn` | 从调用图找出不再使用的 `minutes`、`slot` 和 `select`，一起删除 | 432 |
| `slice` | 删除不再影响失败的备用时间 `backup` | 406 |

去掉预算限制后，本地规则继续缩到 401 字符。运行 `python3 examples/semantic/replay.py BookingCallsTest` 可从这个位置离线回放真实模型建议。最后只剩两个半开区间 `[0,1)`、`[1,2)` 和一次验证调用。完整测试共 7 行，仍触发 `FALSE_CONFLICT`。

## 看一次跨分支和循环的程序切片

[FlowTest.java](examples/array/FlowTest.java) 在准备查找数据的同时统计直方图。两条计算路径交错在同一个分支和循环中。限制工具只验证一个候选，可以单独观察第一轮切片。

```sh
./shrinklab examples/array/FlowTest.java --oracle examples/array/check.sh --max-checks 1
cat examples/array/.shrinklab/FlowTest.java
```

日志中的 `slice` 表示检查脚本接受了静态分析建议的整批删除。本例从 29 行缩到 20 行。工具保留了两个分支里对步长的赋值、循环累加、经由 `alias` 对 `data` 的写入，一次删掉了直方图、校验和及相关分支。去掉 `--max-checks 1` 可以继续缩减。

分析器使用 JDK 语法树构建方法内控制流图，计算到达定义、控制依赖和可能的对象别名。遇到暂不支持的控制结构时，该方法仍可使用常规的结构化缩减。算法和边界见[项目报告](REPORT.md)。

## 为什么有时要一起改几个数

二分查找的数组与查找键必须匹配。只把一个 42 改成 0 会丢失失败，三个位置一起改就可以保留。Map 示例还要求删除的键与另一个键相差 1。把 105、106 同时平移到 0、1，仍能触发同一个断言。

日志中的 `linked` 表示本地算法同步替换了源码写法相同的整数字面量，`shift` 表示本地算法平移了多位十进制整数，`llm` 后跟字符数变化表示模型建议通过了检查。三种编辑都要经过原来的脚本验证。默认离线也能处理这两类联动。

## 接入自己的测试

```sh
chmod +x check.sh
./shrinklab Test.java --oracle ./check.sh --max-checks 120 --timeout 10
```

脚本接收一个参数，即临时目录中的候选源码绝对路径。脚本的工作目录与启动 ShrinkLab 时一致。用 `$1` 编译候选文件，用脚本所在目录定位依赖。

**只有复现指定失败时返回 0**。编译失败、测试通过、另一种异常或环境错误都返回非零。下面的例子假定 Test.java 中的断言使用了唯一消息 `lost-entry`。

```sh
#!/bin/sh
set -eu
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
javac -proc:none -d "$work" "$1"
if java -ea -cp "$work" Test > "$work/log" 2>&1; then
    exit 1
fi
grep -Fq 'java.lang.AssertionError: lost-entry' "$work/log"
```

把编译和运行两行换成自己项目的命令即可接入 JUnit 等环境。请确认运行器加载的是新编译的候选测试。建议先手动检查原样例返回 0、已知通过的样例返回非零。固定期望值可能随输入变化而失效，有可用的参考实现时，建议像 [Search.verify](examples/array/Search.java) 一样根据候选输入重新计算期望值。

脚本拥有当前用户的执行权限，只运行可信的脚本及测试。临时目录用于隔离产物，不提供安全沙箱。

## 可选的 DeepSeek 简化

默认完全离线。加 `--llm` 后，工具会将当前测试源码（包括注释）和可选编辑列表发送到 DeepSeek。请确认源码允许外发。密钥从环境变量读取，无需写进项目。以下命令适用于 zsh 和 bash，输入密钥时不回显。

```sh
read -rs DEEPSEEK_API_KEY
export DEEPSEEK_API_KEY
./shrinklab examples/array/SearchTest.java --oracle examples/array/check.sh --llm
unset DEEPSEEK_API_KEY
```

模型可同时改写显式声明的局部 `String` 初始化值，以及传给同类无重载私有静态方法 `String` 形参的简单拼接表达式。工具将每项数据限制为最多 80 个可打印 ASCII 字符，转义成 Java 字面量，拒绝改写范围之外的操作。日志中的 `llm-text` 表示此类改写通过了测试。可用以下命令发起一次新的在线请求，输出可能与记录不同。

```sh
# 设置密钥后运行
./shrinklab examples/semantic/RouteTest.java --oracle examples/semantic/check.sh --llm
```

默认使用 `deepseek-flash`，可用 `--model` 或 `DEEPSEEK_MODEL` 调整。可修改的位置由本地语法树限定。网络错误或无效回复会回退到本地缩减。单次请求超时为 35 秒，用户提示超过 12,000 字符时跳过。默认最多调用一次，不自动重试，每次最多生成 384 个 token。若服务返回用量，终端会分别显示输入与输出 token 数。密钥不会传给判定脚本。接口参照 [DeepSeek JSON Output](https://api-docs.deepseek.com/zh-cn/guides/json_mode/)。

| 选项 | 默认值 | 用途 |
| --- | --- | --- |
| `-o PATH` | `.shrinklab/原文件名` | 自定义输出位置，建议保持文件名 |
| `--timeout` | 10 | 单次脚本超时秒数 |
| `--max-checks` | 120 | 候选验证次数上限，另有原始检查和最终回放 |
| `--llm-rounds` | 1 | 启用模型后的最大规划轮数 |

若原始检查失败，请用同一命令行环境直接运行脚本查看错误。若最终回放失败，本轮不写入文件。保留相同失败的可靠性取决于判定脚本，输出也可能与原程序一样大。
