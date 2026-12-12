import java.math.BigDecimal;

public class PriceTest {
    public static void main(String[] args) {
        int cartons = 8;
        int unitsPerCarton = 6;
        int unitPriceCents = 125;
        int totalCents = cartons * unitsPerCarton * unitPriceCents;
        BigDecimal total = BigDecimal.valueOf(totalCents, 2);
        String receipt = total.setScale(2).toPlainString();
        String ledger = total.setScale(4).toPlainString();
        Prices.verifySameAmountWithDifferentScales(receipt, ledger);
    }
}
