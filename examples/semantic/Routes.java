import java.util.Arrays;
import java.util.Collections;
import java.util.List;

final class Routes {
    private static List<String> parse(String s) {
        if (!s.matches("[A-Z]+(>[A-Z]+)+")) throw new IllegalArgumentException(s);
        return Arrays.asList(s.split(">"));
    }

    // Defect: an undirected cache key was reused for directed trips.
    private static String cacheKey(List<String> trip) {
        String a = trip.get(0), b = trip.get(trip.size() - 1);
        return a.compareTo(b) < 0 ? a + ":" + b : b + ":" + a;
    }

    static void verifyReverseTripsHaveDistinctKeys(String outbound, String inbound) {
        List<String> a = parse(outbound), b = parse(inbound);
        if (a.get(0).equals(a.get(a.size() - 1))) return;
        String key = cacheKey(a);
        Collections.reverse(a);
        if (a.equals(b) && key.equals(cacheKey(b)))
            throw new AssertionError("REVERSED_KEY " + outbound + " " + inbound);
    }
}
