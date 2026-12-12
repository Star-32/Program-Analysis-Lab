# ShrinkLab

ShrinkLab 把失败的 Java 测试缩成一个更容易调试的小样例。你提供测试源码和一个判断错误是否重现的脚本，工具负责删掉无关代码、简化输入，并把通过复验的结果写到新文件里。

比如，一个二分查找测试给了你 72 个整数，还要先排序。程序确实找到了目标值，却返回了错误的下标。缩减后，重现错误只需要这两行。

```java
int[] data = {0, 0};
Search.verify(data, 0);
```

现在可以直接看出问题。[查找函数](examples/array/Search.java)向上取整得到中点 1，发现相等就返回了。题目要求返回第一次出现的位置，答案应该是 0。

## 跑一遍这个例子

在 macOS 或 Linux 上准备好 Python 3.9+ 和 JDK 17+，从仓库根目录运行下面两条命令。这个例子完全离线，无需安装 Python 包。

```sh
./shrinklab examples/array/SearchTest.java --oracle examples/array/check.sh
cat examples/array/.shrinklab/SearchTest.java
```

第一条命令先运行原测试，之后每接受一次修改就打印一行。第二条命令显示缩减后的完整 Java 文件。打开[原测试](examples/array/SearchTest.java)对照，可以看到排序和 70 个数组元素都消失了。原文件保持不变。

这里有个容易忽略的细节。数组变短了，正确下标也会跟着变。因此 [检查脚本](examples/array/check.sh)每次都编译候选测试，让线性查找重新计算正确答案。只有数组仍然有序、二分查找仍然答错，才算复现成功。

## 换成自己的测试

```sh
./shrinklab Test.java --oracle ./check.sh
```

`check.sh` 会收到候选 Java 文件的绝对路径。**仅在目标错误重现时返回 0**，编译失败、测试通过或出现其他错误都返回非零。你可以使用参考实现，也可以检查特定断言和调用栈。默认结果写到 `.shrinklab/Test.java`。

[使用指南](docs/usage.md)提供了可改用的脚本、命令行选项和几个完整例子。大模型是可选项。只有显式添加 `--llm` 才会把测试源码发给 DeepSeek。

## 在真实项目里能缩到什么程度？

我们用 Apache Commons Lang 的 [LANG-1646 回归测试](examples/lang1646)做了一次实验。测试原本用两层循环拼接数字，缩减后直接把 `"0.e-2345"` 传给检查函数。提取的测试和辅助方法从 **38 行缩到 14 行**，在修复前仍然得到错误的 `BigDecimal`，在修复后通过。

```sh
python3 examples/lang1646/run.py
```

首次运行需要 curl 和网络来下载并校验上游源码及依赖。实验回放保存的模型建议，不需要 API Key。如果只想确认原始失败，可以先运行 `python3 examples/lang1646/prepare.py`。

[项目报告](REPORT.md)从这个错误讲起，说明程序分析保留了哪些语句、模型在哪一步起了作用，以及如何确认缩减前后触发的是同一个断言。也可以直接阅读 [PDF 版](output/pdf/ShrinkLab.pdf)。
