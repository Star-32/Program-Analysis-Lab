import java.math.BigDecimal;
import java.util.HashSet;

final class Prices {
    private static BigDecimal parse(String s) {
        if (!s.matches("(0|[1-9][0-9]*)([.][0-9]+)?")) throw new IllegalArgumentException(s);
        return new BigDecimal(s);
    }

    // Business rule: numerically equal prices should occupy one entry.
    static void verifySameAmountWithDifferentScales(String receipt, String ledger) {
        BigDecimal a = parse(receipt), b = parse(ledger);
        var distinct = new HashSet<BigDecimal>();
        distinct.add(a);
        distinct.add(b);
        if (a.compareTo(b) == 0 && a.scale() != b.scale() && distinct.size() != 1)
            throw new AssertionError("DUPLICATE_PRICE " + receipt + " " + ledger);
    }
}
