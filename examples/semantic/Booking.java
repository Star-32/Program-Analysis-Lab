import java.util.regex.Pattern;

final class Booking {
    private static final Pattern FORMAT = Pattern.compile("\\[(0|[1-9][0-9]*),(0|[1-9][0-9]*)\\)");

    private static int[] parse(String text) {
        var m = FORMAT.matcher(text);
        if (!m.matches()) throw new IllegalArgumentException(text);
        int start = Integer.parseInt(m.group(1)), end = Integer.parseInt(m.group(2));
        if (start >= end || end > 24 * 60) throw new IllegalArgumentException(text);
        return new int[]{start, end};
    }

    // The implementation accidentally treats the right endpoint as inclusive.
    private static boolean conflicts(int[] a, int[] b) {
        return a[0] <= b[1] && b[0] <= a[1];
    }

    static void verifyTouchingHalfOpenIntervals(String first, String second) {
        int[] a = parse(first), b = parse(second);
        boolean expected = Math.max(a[0], b[0]) < Math.min(a[1], b[1]);
        boolean actual = conflicts(a, b);
        if (a[1] == b[0] && actual && !expected)
            throw new AssertionError("FALSE_CONFLICT " + first + " " + second);
    }
}
