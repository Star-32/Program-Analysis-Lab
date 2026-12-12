import java.util.Arrays;

public class SearchTest {
    public static void main(String[] args) {
        int[] data = {
            39, 12, 14, 6, 34, 21, 34, 95, 81, 45, 16, 73,
            27, 89, 57, 24, 41, 53, 99, 96, 97, 13, 31, 86,
            71, 8, 51, 32, 65, 42, 42, 72, 36, 21, 35, 62,
            12, 23, 18, 75, 94, 83, 55, 93, 43, 52, 11, 15,
            25, 61, 63, 37, 4, 67, 24, 2, 59, 64, 33, 10,
            74, 26, 58, 79, 46, 38, 82, 85, 17, 28, 49, 3
        };
        Arrays.sort(data);
        Search.verify(data, 42);
    }
}
