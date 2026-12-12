public class MapTest {
    public static void main(String[] args) {
        int threshold = 8;
        int capacity = threshold * 2;
        String debug = "capacity=" + capacity;
        TinyMap map = new TinyMap();
        map.put(8, "tea");
        map.put(1, "pear");
        map.put(2, "kiwi");
        map.put(4, "apple");
        map.put(6, "melon");
        map.put(5, "lime");
        map.remove(5);
        map.remove(8);
        map.put(7, "plum");
        map.put(9, "fig");
        map.remove(2);
        map.put(3, "lemon");
        map.remove(4);
        map.remove(3);
        map.remove(7);
        map.remove(9);
        map.checkAgainstReference();
    }
}
