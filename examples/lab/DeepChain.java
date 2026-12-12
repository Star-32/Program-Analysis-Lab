package b1;

import benchmark.internal.Benchmark;

public class DeepChain {
    public static void DeepChain(int x) {
        int unused = x + 2;
        int debug = unused * 3;
        int shifted = x - 1;
        if (x < 0) Benchmark.reach(2);
        if (shifted > 3) step1(x);
        if (x == 0) Benchmark.reach(3);
    }

    static void step1(int x) { step2(x); }
    static void step2(int x) { step3(x); }
    static void step3(int x) { step4(x); }
    static void step4(int x) { step5(x); }

    static void step5(int x) {
        int extra = x + 4;
        if (x == 7) Benchmark.reach(1);
    }
}
