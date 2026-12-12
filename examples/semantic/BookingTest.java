public class BookingTest {
    public static void main(String[] args) {
        int start = 9 * 60 + 15;
        int setup = 20;
        int meeting = 45;
        int cleanup = 10;
        int handoff = start + setup + meeting + cleanup;
        int finish = handoff + meeting;
        String first = "[" + start + "," + handoff + ")";
        String second = "[" + handoff + "," + finish + ")";
        Booking.verifyTouchingHalfOpenIntervals(first, second);
    }
}
