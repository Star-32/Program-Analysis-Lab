import java.util.HashMap;
import java.util.Map;

final class TinyMap {
    private final Map<Integer, String> expected = new HashMap<>();
    private final Map<Integer, String> actual = new HashMap<>();

    void put(int key, String value) {
        expected.put(key, value);
        actual.put(key, value);
    }

    void remove(int key) {
        expected.remove(key);
        // Injected bug: removing a present key also removes the next one.
        if (actual.remove(key) != null) actual.remove(key + 1);
    }

    void checkAgainstReference() {
        if (!expected.equals(actual)) {
            System.out.println("UNRELATED_KEY_LOST");
            throw new AssertionError("expected " + expected + ", got " + actual);
        }
    }
}
