# ShrinkLab 使用指南

从[仓库根目录](../README.md)运行以下命令。需要 macOS 或 Linux、Python 3.9+，以及 PATH 中的 `java` 和 `javac`（JDK 17+）。常规缩减只依赖 Python 标准库和 JDK，一次处理一个 UTF-8 Java 文件。

## 写一个可靠的检查脚本

先单独跑一次失败测试，记下你关心的断言、异常位置或与参考实现的差异。假设 `Test.java` 是一个不带包名的独立程序，且只有目标错误会让它在 `Test` 类中抛出消息恰为 `lost-entry` 的断言。可以把下面的内容保存为 `check.sh`。

```sh
#!/bin/sh
set -eu
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
javac -encoding UTF-8 -proc:none -d "$work" "$1"
if java -ea -cp "$work" Test >"$work/log" 2>&1; then
    exit 1
fi
grep -Fxq 'Exception in thread "main" java.lang.AssertionError: lost-entry' "$work/log"
grep -Fq 'at Test.' "$work/log"
```

```sh
chmod +x check.sh
./check.sh "$PWD/Test.java" && echo '已复现目标错误'
./shrinklab Test.java --oracle ./check.sh
./check.sh "$PWD/.shrinklab/Test.java" && echo '缩减后仍可复现'
```

脚本从启动 ShrinkLab 的目录运行，`$1` 指向独立临时目录中的同名候选文件。请编译这个路径指向的源码。如果脚本始终运行工作区的旧 class，即使候选已经删掉断言，脚本也可能报告成功。建议再用一个已知通过的样例和一份编译失败的代码检查脚本，两者都应返回非零。临时目录用于隔离文件，脚本和候选程序仍有当前用户的执行权限，请只运行可信代码。

若输入会改变正确答案，可以像 [Search.verify](../examples/array/Search.java) 一样重新计算期望值。若有已修复版本，可以参考 [JUnit 双版本检查](../examples/lang1646/Check.java)，要求同一个候选在旧版重现目标失败，在新版通过。相对脚本位置查找依赖的写法见 [check.sh](../examples/lang1646/check.sh)。

## 控制运行时间和输出

| 参数 | 默认值 | 含义 |
| --- | --- | --- |
| `--oracle PATH` | 必填 | 可执行的检查脚本 |
| `-o PATH` | 输入旁的 `.shrinklab/原文件名` | 写入通过最终复验的结果，建议保留公开类的文件名 |
| `--max-checks N` | 120 | 最多验证 N 个候选，另有原始检查和最终复验 |
| `--timeout N` | 10 | 单次检查脚本的超时秒数 |
| `--llm` | 关闭 | 启用在线模型建议 |
| `--model NAME` | `DEEPSEEK_MODEL` 或 `deepseek-flash` | 指定模型 |
| `--llm-rounds N` | 1 | 最多发起 N 次模型请求 |

看到 `Candidate budget reached` 表示还有候选可能没试过。可以把输出作为下一轮输入，或增加预算。原始检查失败时先直接执行脚本排查环境和退出码。若最终复验失败，工具不会写入本轮结果，请留意输出目录中的旧文件。若始终找不到更短的有效候选，输出与原文件相同。

## 观察不同的缩减步骤

下列命令用较小的预算单独观察程序分析产生的修改。第一条只给一次机会，`slice` 在同一个循环里删去直方图统计，留下生成查找键的代码。第二条允许三个候选，依次看到 `specialize` 替换调用、`dead-fn` 删除不可达方法、`slice` 删除备用时间。

```sh
./shrinklab examples/array/FlowTest.java --oracle examples/array/check.sh --max-checks 1
./shrinklab examples/semantic/BookingCallsTest.java --oracle examples/semantic/check.sh --max-checks 3
```

去掉预算限制可继续缩减。`stmt`、`array` 和 `branch` 对应删除语句、删减数组和保留单个分支。`linked` 同步改写拼写相同的整数，`shift` 将多个整数平移相同距离以保留差值。下面的 Map 示例会留下两次插入、一次删除和最终对照检查。

```sh
./shrinklab examples/map/MapTest.java --oracle examples/map/check.sh
```

## 回放模型记录或发起新请求

[四个定向样例](../examples/semantic)保存了本地缩减停下时的源码和当时的模型建议。离线回放会先检查当前规则能否继续缩减，再按节点编号应用建议，编译执行并清理无用代码。结果写入 `examples/semantic/.shrinklab/replay/`。真实 JUnit 实验还会从上游测试重新生成本地输入，详见[复现说明](../examples/lang1646)。

```sh
python3 examples/semantic/replay.py RouteTest
python3 examples/semantic/replay.py
python3 examples/lang1646/run.py
```

只有新请求需要密钥。加上 `--llm` 后，当前测试源码（包括注释）和允许编辑的位置会发送到 DeepSeek，请先确认这些内容可以外发。以下命令适用于 bash 和 zsh，在子 shell 中读取密钥，输入时不回显。检查脚本和 Java 解析器不会继承该密钥。

```sh
(
    read -rs DEEPSEEK_API_KEY
    export DEEPSEEK_API_KEY
    ./shrinklab examples/semantic/RouteTest.java --oracle examples/semantic/check.sh --llm
)
```

`llm` 或 `llm-text` 后跟字符数变化，表示模型建议通过了同一个检查脚本。每轮请求限制输出 384 个 token，网络超时为 35 秒，用户提示超过 12,000 字符时跳过。默认只请求一次。模型不可用或建议无效时，只要还有预算，工具就会继续本地缩减。

## 回归测试与课程 B1

```sh
python3 -m unittest discover -s tests -v
python3 tests/check_examples.py
```

单元测试和端到端回归都不会调用在线模型。后者默认跳过课程 B1。若已有构建好的课程 handout，可将下面的路径改成本地目录，再运行 B1 示例和完整回归。

```sh
export SA_HANDOUT=/absolute/path/to/sa-labs/handout
./shrinklab examples/lab/DeepChain.java --oracle examples/lab/check.sh --timeout 30
python3 tests/check_examples.py
```

[B1 检查脚本](../examples/lab/check.sh)要求 JVM 在输入 7 时实际到达目标 1，而课程分析器将其报告为不可达。本例特意使用五层调用，超出四层展开上限。若你的分析器能处理更深的调用，原始检查就可能无法复现。
