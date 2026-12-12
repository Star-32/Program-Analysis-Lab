public class BookingCallsTest {
    private static int minutes(int hour, int minute) {
        return hour * 60 + minute;
    }

    private static int select(int index, int normal, int delayed) {
        if (index == 0) return normal;
        return delayed;
    }

    private static int slot(int session, int normal, int delayed) {
        int index = session - 1;
        return select(index, normal, delayed);
    }

    public static void main(String[] args) {
        int early = minutes(9, 15);
        int late = minutes(10, 30);
        int backup = minutes(12, 45);
        int start = slot(1, early, backup);
        int handoff = slot(2, backup, late);
        int finish = handoff + 45;
        String first = "[" + start + "," + handoff + ")";
        String second = "[" + handoff + "," + finish + ")";
        Booking.verifyTouchingHalfOpenIntervals(first, second);
    }
}
