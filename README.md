# ShrinkLab

[课程项目报告（REPORT）](docs/REPORT.md)

### 项目简介

在 OI 比赛中，常出现小样例能通过，但大样例出错的情况。鉴于人类能力有限，无法直接在大样例上调试，常常需要通过「对拍」来获得一组会导致错误的小样例方便查错。类似的功能在软件工程里也有需求。这就是本项目希望解决的问题：如何把失败的 Java 测试自动化缩成一个更容易调试的小样例。具体接口定义如下：

用户提供测试源码和一个判断错误是否发生的脚本，本工具负责删除无关代码、简化输入，并把通过复验的结果写到新文件里。

尽管经典的静态程序分析方法已经可以得到不错的结果，本工具希望借助大语言模型(LLM)做到更好。本工具的具体流程图如下：

![ShrinkLab-architecture](images/ShrinkLab-architecture.png)

### 开始使用

本项目支持 macOS 或 Linux，需要 Python 3.9+，JDK 17+。本地缩减只依赖 Python 标准库和 JDK，一次处理一个 java 文件。LLM 辅助缩减需要额外提供 LLM API。

快速开始：

```sh
git clone https://github.com/Star-32/Program-Analysis-Lab.git
cd Program-Analysis-Lab
make doctor
make demo
```

`make doctor` 会检查环境依赖。`make demo` 会展示如何将触发二分查找错误的输入从 $72$ 个数缩到两个。你应该能看到缩减后的关键代码：

```java
public class SearchTest {
    public static void main(String[] args) {
        int[] data = {
            0, 0
        };
        Search.verify(data, 0);
    }
}
```

### 运行自己的测试

假设测试源码为 `Test.java`，判断错误的脚本 `check.sh`，你应该运行：

```sh
./shrinklab Test.java --oracle ./check.sh
```

其余可选参数包括：

| 参数             | 默认值                                | 含义                                      |
| ---------------- | ------------------------------------- | ----------------------------------------- |
| `-o PATH`        | `/输入文件目录/.shrinklab/输入文件名` | 输出路径，写入通过最终复验的结果          |
| `--max-checks N` | 120                                   | 最多验证 N 个候选，另有原始检查和最终复验 |
| `--timeout N`    | 10                                    | 单次检查脚本的超时秒数                    |
| `--llm`          | 关闭                                  | 启用在线模型辅助缩减                      |
| `--model NAME`   | `DEEPSEEK_MODEL` 或 `deepseek-flash`  | 指定模型                                  |
| `--llm-rounds N` | 1                                     | 最多发起 N 次模型请求                     |

### 配置 LLM API

支持采用 `Authorization: Bearer sk-…` 的 OpenAI 兼容 Chat Completions 服务。准备服务商提供的 **Base URL、模型 ID 和 API Key**。将下例中的地址和模型名替换为实际值，提示输入密钥时粘贴完整的 `sk-…`，不要加 `Bearer` 前缀。

```sh
./shrinklab api set --base-url https://api.example.com/v1 --model your-model
./shrinklab api status
```

其余命令和参数包括：

| 配置命令或参数           | 用途                                                         |
| ------------------------ | ------------------------------------------------------------ |
| `./shrinklab api set`    | 交互添加或更新密钥，默认使用 `https://api.deepseek.com` 和 `deepseek-flash` |
| `--base-url URL`         | API 根地址，可含 `/v1`，工具自动追加 `/chat/completions`。远程服务要求 HTTPS，本机回环地址也允许 HTTP |
| `--model ID`             | 保存服务商的模型 ID。自定义地址时必填                        |
| `--api-key-stdin`        | 从管道读取一行密钥，适合密码管理器或 CI，不能直接传入明文参数 |
| `./shrinklab api status` | 查看当前生效的来源、地址和模型，不显示密钥、不发请求         |
| `./shrinklab api remove` | 删除本机保存的配置，不修改环境变量，也不会撤销服务商的密钥   |
| `./shrinklab api set -h` | 查看配置参数帮助                                             |

### 复现基本测试

##### 经典程序分析方法

| 测试       | 测试内容                                                     | 复现命令      |
| ---------- | ------------------------------------------------------------ | ------------- |
| SearchTest | 二分查找错误地返回了重复元素的非首次出现位置。将 72 个整数缩减到两个 | `make search` |
| FlowTest   | 在循环中混合有效计算和无关统计代码，验证反向切片、控制依赖和指针分析 | `make flow`   |
| MapTest    | 删除一个键时误删相邻键。将复杂操作序列缩减为两次插入和一次删除 | `make map`    |

##### LLM 辅助缩减

模型回放使用之前保存的真实 DeepSeek 响应，不消耗 API 额度。`make llm` 则会对 RouteTest 发起真实请求。

| 测试             | 测试内容                                                     | 本地缩减       | 模型回放              |
| ---------------- | ------------------------------------------------------------ | -------------- | --------------------- |
| BookingTest      | 两个端点相接的半开区间被误判为冲突                           | `make booking` | `make replay-booking` |
| BookingCallsTest | 同样的预约错误，但输入由多层辅助函数构造，额外考察过程间分析 | `make calls`   | `make replay-calls`   |
| PriceTest        | 数值相同、小数位数不同的 BigDecimal 被重复计价               | `make price`   | `make replay-price`   |
| RouteTest        | 正反方向的路线错误地共用缓存键                               | `make route`   | `make replay-route`   |

##### 真实开源项目测试

**Apache Commons Lang LANG-1646**

原程序解析 `"0.e-2345"` 时错误地返回 BigDecimal，正确类型为 Float。

使用 Apache 官方回归测试，在修复前后的两个版本上分别验证，将原始 38 行测试缩减至 14 行。

```sh
make lang1646
```