public class RouteTest {
    public static void main(String[] args) {
        String outbound = "BRIGHTON>OAKWOOD>WATERFRONT";
        String inbound = "WATERFRONT>OAKWOOD>BRIGHTON";
        Routes.verifyReverseTripsHaveDistinctKeys(outbound, inbound);
    }
}
