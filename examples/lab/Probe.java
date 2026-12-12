package benchmark.internal;

public class Probe {
    public static void main(String[] args) {
        b1.DeepChain.DeepChain(7);
        if (Benchmark.visited.contains(1)) System.out.println("WITNESS");
    }
}
