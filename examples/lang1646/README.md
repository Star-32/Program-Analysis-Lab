# Apache Commons Lang 的 LANG-1646

同样是零，`Float` 和 `BigDecimal` 对依赖类型的调用者有不同含义。Apache 的 [LANG-1646 修复提交](https://github.com/apache/commons-lang/commit/a2b2b35ac3b969686c647e57f5ca3bacc63f2c56) 新增了一组覆盖多种零值写法的测试。在旧实现中，输入 `0.e-2345` 时，JUnit 期望 `Float(0.0)`，实际得到 `BigDecimal(0E-2345)`。

## 一条命令复现

在仓库根目录使用 Python 3.9+、JDK 17+ 和 curl 执行以下命令。

```sh
python3 examples/lang1646/run.py
```

首次运行从 GitHub 和 Maven Central 下载三个 Java 源文件和两个 JAR。[prepare.py](prepare.py) 对五个文件逐一核对 SHA-256。后续缓存有效时可离线复跑。脚本使用[真实模型记录](recording.json)，不读取密钥或请求模型。编译和执行上百个候选需要一些时间。

只想验证缺陷和运行环境时，运行 `python3 examples/lang1646/prepare.py` 即可。完整实验结束后可单独重查输出。

```sh
cd examples/lang1646
cat .shrinklab/result/NumberUtilsTest.java
./check.sh .shrinklab/result/NumberUtilsTest.java
```

## 来源与实验范围

- 旧实现来自[修复提交的直接父提交](https://github.com/apache/commons-lang/blob/0cfc31b98778767cb2f8db93bc2f488abe058e2e/src/main/java/org/apache/commons/lang3/math/NumberUtils.java)，新实现来自[修复提交](https://github.com/apache/commons-lang/blob/a2b2b35ac3b969686c647e57f5ca3bacc63f2c56/src/main/java/org/apache/commons/lang3/math/NumberUtils.java)。分别编译两个原始 `NumberUtils.java`，使用同一份 Commons Lang 3.13.0 补足其他类。运行时把指定版本放在类路径前端，并核验实际加载路径。
- 测试来自[修复提交中的 NumberUtilsTest](https://github.com/apache/commons-lang/blob/a2b2b35ac3b969686c647e57f5ca3bacc63f2c56/src/test/java/org/apache/commons/lang3/math/NumberUtilsTest.java#L677-L724)。先编译完整测试类并通过 JUnit Platform 1.10.2 选择 `testCreateNumberZero`。再提取该方法及其辅助方法，保留包名、所需导入、类名和每行可执行代码，去掉空行及整行注释。两个阶段都须通过双版本检查。这里的 38 行只计算提取后的测试，其余测试方法没有计入缩减成果。
- [check.sh](check.sh) 每次编译一次候选，在两个独立 JVM 中运行相同的测试字节码。[Check.java](Check.java) 要求两边都实际执行一个测试。旧版必须在 `assertCreateNumberZero` 触发原 JUnit 断言，消息标明同一输入，期望值和实际值按类型及数值检查。新版必须通过。未发现测试、编译错误、其他异常均不合格。
- Apache 源码依照上游 [Apache License 2.0](https://github.com/apache/commons-lang/blob/a2b2b35ac3b969686c647e57f5ca3bacc63f2c56/LICENSE.txt) 使用。原文件、提取的测试和依赖只保存在本地 `.shrinklab/` 下。

## 实测过程

| 本地目录 | 行数 | 字符数 | 变化 |
| --- | ---: | ---: | --- |
| `input` | 38 | 1839 | 两个方法，四种零值写法、三个指数及正负号、后缀组合 |
| `local` | 20 | 765 | 仅余一个零值写法和一个指数，仍需嵌套循环拼接 |
| `proposal` | 20 | 759 | 以字面量 `"0.e-2345"` 替换 `zero + "e" + exp` |
| `result` | 14 | 559 | 两次去除不再读取迭代变量的循环，切片删除两个数组 |

本地阶段使用 220 次候选预算，实测含初次验证和终验共 167 次检查，未耗尽预算。对 765 字符文件再次运行本地缩减，内容没有变化。取这个文件启用 DeepSeek Flash 一次，消耗 411 个输入 token 和 37 个输出 token。模型看到了测试源码、可编辑表达式和长度限制，未收到检查脚本、运行日志或修复补丁。

模型提出三个字符串。按候选长度从短到长验证时，`0.0`、`0.e0` 被拒绝，`0.e-2345` 通过。模型直接节省 6 个字符，后续本地清理再去掉 200 个字符。回放时先核对本地停滞文件的 SHA-256，避免把过期的节点编号应用到其他代码上。

最终保留了辅助方法及其未使用的负零形参。这个实验展示了如何把循环中的首个失败暴露为具体参数。手写常量传播规则也可能完成该拼接。一次实验无法推断其他项目的成功率，也不能保证全局最小。
