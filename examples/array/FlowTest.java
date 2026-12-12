public class FlowTest {
    public static void main(String[] args) {
        int[] data = new int[2];
        int[] histogram = new int[4];
        int[] alias = data;
        int[] stats = histogram;
        int offset = args.length;
        int checksum = 0;
        int step;
        if (offset == 0) {
            step = 3;
            stats[0] = 7;
        } else {
            step = 5;
            stats[1] = 9;
        }
        int key = 0;
        for (int i = 0; i < data.length; i++) {
            checksum += stats[i];
            key += step;
        }
        alias[0] = key;
        if (checksum > 0) {
            stats[2] = checksum;
        }
        alias[1] = key;
        Search.verify(data, key);
    }
}
