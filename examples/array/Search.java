import java.util.Arrays;

final class Search {
    // Intended to return the first occurrence. The equality case stops too early.
    static int first(int[] a, int key) {
        int lo = 0, hi = a.length - 1;
        while (lo <= hi) {
            int mid = (lo + hi + 1) / 2;
            if (a[mid] == key) return mid;
            if (a[mid] < key) lo = mid + 1;
            else hi = mid - 1;
        }
        return -1;
    }

    static void verify(int[] a, int key) {
        for (int i = 1; i < a.length; i++) if (a[i] < a[i-1]) return;
        int expected = 0;
        while (expected < a.length && a[expected] != key) expected++;
        if (expected == a.length) expected = -1;
        int actual = first(a, key);
        if (actual != expected) {
            System.out.println("FIRST_INDEX_MISMATCH");
            throw new AssertionError(Arrays.toString(a) + ": expected " + expected + ", got " + actual);
        }
    }
}
